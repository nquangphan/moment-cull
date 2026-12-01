"""Persist export plans and copy originals in a destination-scoped process."""
import ctypes
import errno
import hashlib
import os
import shutil
import stat
import sys
from pathlib import Path

from engine.catalog import dumped, now, read_json, scope, uid
from engine.metadata import identity


def fingerprint(info):
    return dict(device=str(info.st_dev),inode=str(info.st_ino),size=info.st_size,mtime=info.st_mtime_ns//1000)


def selected(catalog, sid, moment=None, group=None, ids=None):
    catalog.session(sid)
    if group:
        row = catalog.one("""SELECT metadata FROM similarity_groups
            WHERE scope_key IN (?,?) AND id=? AND kind='visual'""",
                          (f"session:{sid}",f"moment:{sid}:{moment}",group))
        if not row:
            raise ValueError("Similarity group changed. Refresh before exporting.")
        members = set(read_json(row["metadata"])["ranked"])
    else:
        members = None
    requested = set(ids) if ids is not None else None
    return [r for r in catalog.rows("""SELECT p.*,s.root_path,m.moment_id FROM photos p
        JOIN sessions s ON s.id=p.session_id LEFT JOIN moment_members m ON m.photo_id=p.id
        WHERE p.session_id=? AND p.is_export_selected=1 AND p.availability!='trashed'
          AND (? IS NULL OR m.moment_id=?) ORDER BY p.path""",(sid,moment,moment))
        if (members is None or r["id"] in members) and (requested is None or r["id"] in requested)]


class Export:
    def __init__(self, catalog):
        self.c = catalog

    def plan(self, sid, destination, moment=None, group=None, companions=False, source_job=None):
        folder = scope(destination)
        if folder.is_relative_to(self.c.data):
            raise ValueError("Choose a destination outside the MomentCull catalog")
        for session in self.c.list_sessions():
            if Path(session["root_path"]).is_relative_to(folder):
                raise ValueError("Choose a separate folder that does not contain a session root")
        if source_job:
            original = self.c.one("SELECT * FROM export_jobs WHERE id=? AND session_id=?",(source_job,sid))
            if not original or original["destination"]!=destination or original["status"]=="running":
                raise ValueError("Export is unavailable for retry")
            items = self.c.rows("""SELECT photo_id id,source path,bytes size,identity FROM export_job_items
                WHERE job_id=? AND status IN ('failed','cancelled','interrupted','pending')""",(source_job,))
        else:
            photos = selected(self.c,sid,moment,group)
            if companions:
                assets = {p["asset_id"] for p in photos if p["asset_id"]}
                photos += [r for r in self.c.rows("SELECT * FROM photos WHERE session_id=? AND availability!='trashed'",(sid,))
                           if r["asset_id"] in assets]
            by_path = {r["path"]:r for r in photos}
            items = [dict(id=p["id"],path=p["path"],size=p["size"] or 0,
                          identity=dumped({key:p[key] for key in ("device","inode","size","mtime")}))
                     for p in by_path.values()]
        for item in items:
            if Path(item["path"]).is_relative_to(folder):
                raise ValueError("The destination already contains an original in this export")
        return items

    def preview(self, sid, destination, **options):
        items = self.plan(sid,destination,**options)
        return dict(count=len(items),bytes=sum(item["size"] for item in items),destination=destination,
                    free=shutil.disk_usage(destination).free,
                    paths=[item["path"] for item in items][:100], token=self.token(items))

    @staticmethod
    def token(items):
        return hashlib.sha256(dumped(items).encode()).hexdigest()

    def start(self,sid,destination,token,**options):
        items = self.plan(sid,destination,**options)
        if not items or self.token(items)!=token:
            raise ValueError("Selection changed. Review the export preview again.")
        job = uid()
        with self.c.write() as db:
            if db.execute("SELECT 1 FROM export_jobs WHERE status='running'").fetchone():
                raise ValueError("Wait for the current export to finish")
            db.execute("INSERT OR IGNORE INTO export_destinations VALUES(?)",(destination,))
            db.execute("INSERT INTO export_jobs VALUES(?,?,?,?,'running',0)",(job,sid,destination,now()))
            db.executemany("INSERT INTO export_job_items VALUES(?,?,?,?,?,NULL,'pending',NULL)",
                           ((job,i["id"],i["path"],i["identity"],i["size"]) for i in items))
        return job

    def list(self,sid):
        return self.c.rows("""SELECT j.id,j.destination,j.status,j.created_at,COUNT(*) total,
            SUM(i.status='copied') copied,SUM(i.status='skipped') skipped,
            SUM(i.status IN ('failed','interrupted','cancelled')) failed
            FROM export_jobs j JOIN export_job_items i ON j.id=i.job_id
            WHERE j.session_id=? GROUP BY j.id ORDER BY j.created_at DESC LIMIT 50""",(sid,))

    def items(self,sid,job):
        return self.c.rows("""SELECT i.source,i.destination,i.status,i.error FROM export_job_items i
             JOIN export_jobs j ON j.id=i.job_id WHERE j.id=? AND j.session_id=? ORDER BY i.source""",(job,sid))

    def cancel(self,sid,job):
        with self.c.write() as db:
            return bool(db.execute("UPDATE export_jobs SET cancel_requested=1 WHERE id=? AND session_id=? AND status='running'",
                                   (job,sid)).rowcount)

    def failed(self,job,error):
        with self.c.write() as db:
            db.execute("UPDATE export_jobs SET status='failed' WHERE id=? AND status='running'",(job,))
            db.execute("UPDATE export_job_items SET status='failed',error=? WHERE job_id=? AND status='pending'",(error,job))


class CopyCancelled(Exception):
    pass


def digest(stream, checkpoint, output=None):
    result = hashlib.sha256()
    while chunk := stream.read(1024*1024):
        checkpoint()
        result.update(chunk)
        if output is not None:
            output.write(chunk)
    return result.hexdigest()


def finalize(fd, temporary, name):
    if sys.platform == "darwin":
        rename = ctypes.CDLL(None,use_errno=True).renameatx_np
        rename.argtypes = [ctypes.c_int,ctypes.c_char_p,ctypes.c_int,ctypes.c_char_p,ctypes.c_uint]
        if rename(fd,os.fsencode(temporary),fd,os.fsencode(name),0x00000004) != 0:
            error = ctypes.get_errno()
            raise OSError(error,os.strerror(error),name)
    else:
        os.link(temporary,name,src_dir_fd=fd,dst_dir_fd=fd,follow_symlinks=False)
        os.unlink(temporary,dir_fd=fd)


def execute(database, job, destination):
    """Run with the native host's app-data and folder write grants."""
    import sqlite3
    db = sqlite3.connect(database,timeout=10)
    db.row_factory = sqlite3.Row
    folder = scope(destination)
    flags = os.O_RDONLY | os.O_NOFOLLOW
    fd = os.open(folder,flags | os.O_DIRECTORY)
    own_temp = f".momentcull-{job}.tmp"
    try:
        job_row = db.execute("SELECT * FROM export_jobs WHERE id=? AND status='running'",(job,)).fetchone()
        if not job_row or job_row["destination"]!=destination:
            raise ValueError("Export folder grant does not match the plan")
        if not os.access(folder,os.W_OK | os.X_OK):
            raise PermissionError("The destination folder is not writable")
        for row in db.execute("""SELECT id FROM export_jobs WHERE destination=? AND status IN ('failed','interrupted')
                                  AND id!=?""",(destination,job)):
            if len(row[0])==32 and all(ch in "0123456789abcdef" for ch in row[0]):
                try:
                    os.unlink(f".momentcull-{row[0]}.tmp",dir_fd=fd)
                except FileNotFoundError:
                    pass

        def checkpoint():
            row = db.execute("SELECT cancel_requested FROM export_jobs WHERE id=? AND status='running'",(job,)).fetchone()
            if not row or row[0]:
                raise CopyCancelled()

        def record(item,status,path=None,error=None):
            with db:
                db.execute("UPDATE export_job_items SET status=?,destination=?,error=? WHERE job_id=? AND source=?",
                           (status,path,error,job,item["source"]))

        def existing_hash(name):
            with os.fdopen(os.open(name,flags | os.O_NONBLOCK,dir_fd=fd),"rb") as stream:
                before = os.fstat(stream.fileno())
                if not stat.S_ISREG(before.st_mode):
                    raise ValueError("Not a regular file")
                value = digest(stream,checkpoint)
                if fingerprint(before)!=fingerprint(os.fstat(stream.fileno())):
                    raise ValueError("Destination file changed during hashing")
                return value

        items = db.execute("""SELECT i.*,s.root_path FROM export_job_items i JOIN export_jobs j ON j.id=i.job_id
            JOIN sessions s ON s.id=j.session_id WHERE i.job_id=? ORDER BY i.source""",(job,)).fetchall()
        by_size = {}
        for name in os.listdir(fd):
            if name.startswith(".momentcull-"):
                continue
            try:
                info = os.stat(name,dir_fd=fd,follow_symlinks=False)
            except FileNotFoundError:
                continue
            if stat.S_ISREG(info.st_mode):
                by_size.setdefault(info.st_size,[]).append(name)

        for item in items:
            temporary = False
            try:
                checkpoint()
                source = Path(item["source"])
                expected = read_json(item["identity"])
                if identity(source,Path(item["root_path"])) != expected:
                    raise ValueError("Source changed. Rescan and create a new export.")
                with os.fdopen(os.open(source,flags | os.O_NONBLOCK),"rb") as original:
                    if fingerprint(os.fstat(original.fileno())) != expected:
                        raise ValueError("Source changed before copying")
                    wanted = digest(original,checkpoint)
                    found = None
                    for candidate in by_size.get(item["bytes"],[]):
                        try:
                            if existing_hash(candidate) == wanted:
                                found = candidate
                                break
                        except (OSError,ValueError):
                            continue
                    if found:
                        record(item,"skipped",str(folder/found),"Identical content already exists")
                        continue
                    if shutil.disk_usage(folder).free < item["bytes"]:
                        raise OSError(errno.ENOSPC,"Insufficient space at destination")
                    original.seek(0)
                    with os.fdopen(os.open(own_temp,os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW,
                                           0o644,dir_fd=fd),"wb") as out:
                        temporary = True
                        copied = digest(original,checkpoint,out)
                        out.flush()
                        os.fsync(out.fileno())
                        if (copied!=wanted or os.fstat(out.fileno()).st_size!=item["bytes"]
                                or fingerprint(os.fstat(original.fileno()))!=expected):
                            raise ValueError("Source changed during export or the copy was incomplete")
                name = source.name
                for n in range(1,10001):
                    checkpoint()
                    try:
                        finalize(fd,own_temp,name)
                        temporary = False
                        by_size.setdefault(item["bytes"],[]).append(name)
                        record(item,"copied",str(folder/name))
                        break
                    except FileExistsError:
                        try:
                            if existing_hash(name)==wanted:
                                record(item,"skipped",str(folder/name),"Identical content already exists")
                                break
                        except (OSError,ValueError):
                            pass
                        name = f"{source.stem} ({n+1}){source.suffix}"
                else:
                    raise ValueError("Could not choose an unused destination name")
            except CopyCancelled:
                break
            except (OSError,ValueError) as exc:
                record(item,"failed",error=str(exc))
            finally:
                if temporary:
                    os.unlink(own_temp,dir_fd=fd)
        with db:
            active = db.execute("SELECT cancel_requested FROM export_jobs WHERE id=? AND status='running'",(job,)).fetchone()
            if not active:
                return
            cancelled = active[0]
            status = "cancelled" if cancelled else "completed"
            if cancelled:
                db.execute("UPDATE export_job_items SET status='cancelled',error='Export cancelled' WHERE job_id=? AND status='pending'",(job,))
            elif db.execute("SELECT 1 FROM export_job_items WHERE job_id=? AND status='failed'",(job,)).fetchone():
                status = "failed"
            db.execute("UPDATE export_jobs SET status=? WHERE id=?",(status,job))
    finally:
        os.close(fd)
        db.close()
