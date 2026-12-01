"""Confirmation planning and persistent journal. Only the Rust host moves files."""
import hashlib
import secrets
import time
from collections import defaultdict
from pathlib import Path
from threading import RLock

from engine.catalog import dumped, now, read_json, scope, uid
from engine.metadata import identity, VIDEO


class FileActions:
    def __init__(self, catalog, moments, similarity=None):
        self.c,self.m=catalog,moments
        self.similarity=similarity
        self.tokens={}
        self.lock=RLock()

    def recover_interrupted(self):
        def matches(path, root, expected):
            try:
                if not path:
                    return False
                return identity(path, root)==expected
            except (OSError, ValueError):
                return False

        for row in self.c.rows("SELECT * FROM trash_journal WHERE status IN ('pending','restoring')"):
            expected=read_json(row["identity_json"])
            if row["status"]=="pending" and matches(row["original_path"],row["root_path"],expected):
                self.complete(row["operation_id"],row["entry_id"],False,error="Interrupted before moving this file")
            elif row["status"]=="restoring" and matches(row["restore_path"],row["root_path"],expected):
                self.finish_restore(row["operation_id"],row["entry_id"],True,restored_path=row["restore_path"])
            else:
                source=Path(row["trash_path"]) if row["trash_path"] else None
                still_in_trash=bool(source and matches(source,source.parent,expected))
                self.complete(row["operation_id"],row["entry_id"],False,uncertain=not still_in_trash,
                              error="Interrupted during a file operation. Check the original folder and macOS Trash.")

    def describe(self,sid,ids,include_pairs,include_xmp,similarity=None):
        if not ids:
            raise ValueError("Select photos before opening the Trash preview")
        if similarity is not None:
            if not self.similarity or include_pairs or include_xmp:
                raise ValueError("Similarity trash protects linked assets and sidecars")
            query_photo = similarity.get("pid")
            self.similarity.selection(sid,similarity,pid=query_photo,ids=ids,validate=True)
        rows=[]
        selected=set(ids)
        for pid in ids:
            p=self.c.photo(pid)
            if p["session_id"]!=sid and (similarity is None or similarity.get("scope")!="library"):
                raise ValueError("All selected files must belong to the current session")
            rows.append(p)
            if p["asset_id"]:
                for mate in self.c.rows("SELECT id FROM photos WHERE asset_id=? AND id!=? AND availability='present'",(p["asset_id"],pid)):
                    if include_pairs and mate["id"] not in selected:
                        rows.append(self.c.photo(mate["id"]))
                        selected.add(mate["id"])
        selected_paths=set()
        entries=[]
        impacted=defaultdict(set)
        for p in rows:
            if p["path"] in selected_paths:
                continue
            photo=Path(p["path"])
            if photo.suffix.lower() in VIDEO:
                raise ValueError("Video and Live Photo companions are outside the supported photo actions")
            if any(other.stem.casefold()==photo.stem.casefold() and other.suffix.lower() in VIDEO
                   for other in photo.parent.iterdir()):
                raise ValueError(f"{photo.name} may have a Live Photo video companion. Both files are protected.")
            self.c.validate_photo(p)
            dec=self.c.one("SELECT locked,manual_status FROM decisions WHERE photo_id=?",(p["id"],))
            if dec and dec["locked"]:
                raise ValueError(f"{p['filename']} is locked")
            if dec and dec["manual_status"]=="kept":
                raise ValueError(f"Unflag {p['filename']} before moving it to Trash")
            cover=self.c.one("""SELECT m.id,m.cover_photo_id FROM moments m JOIN moment_members mm ON m.id=mm.moment_id
                              WHERE mm.photo_id=?""",(p["id"],))
            if cover:
                impacted[cover["id"]].add(p["id"])
            mate_names=[]
            if p["asset_id"]:
                mate_names=[item["filename"] for item in self.c.rows(
                    "SELECT filename FROM photos WHERE asset_id=? AND id!=? AND availability='present'",(p["asset_id"],p["id"]))]
            warnings=["cover"] if cover and cover["cover_photo_id"]==p["id"] else []
            if mate_names:
                warnings.append("pair")
            entries.append(dict(entry=uid(),photo=p["id"],path=p["path"],root=p["root_path"],
                                identity=self.c.current_identity(p),kind="photo",paired=mate_names,warnings=warnings,
                                moment=cover["id"] if cover else None))
            selected_paths.add(p["path"])
            if include_xmp:
                siblings=[candidate for candidate in photo.parent.iterdir()
                          if candidate.suffix.lower()==".xmp" and candidate.stem.casefold() in
                          {photo.stem.casefold(),photo.name.casefold()}]
                for sidecar in siblings:
                    if str(sidecar) not in selected_paths:
                        entries.append(dict(entry=uid(),photo=None,path=str(sidecar),root=p["root_path"],
                                            identity=identity(sidecar,p["root_path"]),kind="xmp",paired=[],warnings=[],moment=None))
                        selected_paths.add(str(sidecar))
        for mid,pids in impacted.items():
            count=self.c.one("""SELECT COUNT(*) n FROM moment_members mm JOIN photos p ON p.id=mm.photo_id
                               WHERE mm.moment_id=? AND p.availability='present'""",(mid,))["n"]
            if len(pids)>=count:
                for entry in entries:
                    if entry["moment"]==mid:
                        entry["warnings"].append("last")
        return entries

    def preview(self,sid,ids,include_pairs=False,include_xmp=False,similarity=None):
        entries=self.describe(sid,ids,include_pairs,include_xmp,similarity)
        similarity_preferences = self.similarity.settings(sid) if similarity is not None else None
        token=secrets.token_urlsafe(28)
        with self.lock:
            current=time.monotonic()
            self.tokens={k:v for k,v in self.tokens.items() if v[0]>current}
            self.tokens[token]=(current+90,sid,entries,tuple(ids),include_pairs,include_xmp,similarity,similarity_preferences)
        return dict(token=token,session=sid,entries=entries,count=len(entries),
                    bytes=sum(row["identity"]["size"] for row in entries),expires_seconds=90)

    def take(self,token,ack):
        with self.lock:
            record=self.tokens.pop(token,None)
        if not record or record[0] <= time.monotonic():
            raise ValueError("Trash confirmation expired. Preview the selection again.")
        _,sid,entries,ids,include_pairs,include_xmp,similarity,similarity_preferences=record
        if not ack:
            raise ValueError("Explicit confirmation is required")
        if similarity is not None and self.similarity.settings(sid) != similarity_preferences:
            raise ValueError("Similarity settings changed. Preview the selection again.")
        try:
            current=self.describe(sid,ids,include_pairs,include_xmp,similarity)
        except (OSError, ValueError) as exc:
            raise ValueError(f"The selection changed since preview: {exc}") from exc
        def payload(rows):
            return {e["path"]:{k:v for k,v in e.items() if k!="entry"} for e in rows}
        if payload(current)!=payload(entries):
            raise ValueError("Files or moment protections changed. Preview the selection again.")
        operation=uid()
        with self.c.write() as db:
            db.executemany("""INSERT INTO trash_journal(operation_id,entry_id,photo_id,original_path,root_path,
                              identity_json,status,created_at,updated_at) VALUES(?,?,?,?,?,?,'pending',?,?)""",
                           ((operation,e["entry"],e["photo"],e["path"],e["root"],dumped(e["identity"]),now(),now()) for e in entries))
        return dict(operation=operation,session=sid,entries=entries)

    def complete(self,operation,entry,success,trash_path=None,error=None,restored_path=None,uncertain=False):
        with self.c.write() as db:
            row=self.c.one("SELECT * FROM trash_journal WHERE operation_id=? AND entry_id=?",(operation,entry))
            if not row or row["status"] not in ("pending","restoring"):
                raise ValueError("Journal record no longer allows this transition")
            restore=row["status"]=="restoring"
            status=("restored" if restore else "trashed") if success else (
                "uncertain" if uncertain else ("trashed" if restore else "failed"))
            db.execute("""UPDATE trash_journal SET status=?,trash_path=COALESCE(?,trash_path),
                          error=?,updated_at=? WHERE operation_id=? AND entry_id=?""",
                       (status,trash_path,error,now(),operation,entry))
            if success and row["photo_id"]:
                if restore:
                    db.execute("UPDATE photos SET path=?,filename=?,availability='present' WHERE id=?",
                               (restored_path,Path(restored_path).name,row["photo_id"]))
                else:
                    db.execute("UPDATE photos SET availability='trashed' WHERE id=?",(row["photo_id"],))
        return dict(operation=operation,entry=entry,path=row["original_path"],status=status,error=error)

    def finish_restore(self,operation,entry,success,trash_path=None,error=None,restored_path=None,uncertain=False):
        result=self.complete(operation,entry,success,trash_path,error,restored_path,uncertain)
        if success:
            photo=self.c.one("""SELECT p.session_id FROM trash_journal j JOIN photos p ON p.id=j.photo_id
                              WHERE j.operation_id=? AND j.entry_id=?""",(operation,entry))
            if photo:
                self.m.rebuild(photo["session_id"])
        return result

    def restore(self,operation,entry,name=None):
        with self.c.write() as db:
            row=self.c.one("SELECT * FROM trash_journal WHERE operation_id=? AND entry_id=?",(operation,entry))
            if not row or row["status"]!="trashed" or not row["trash_path"]:
                raise ValueError("There is no recorded Trash location for this file")
            dst=Path(row["original_path"])
            if name is not None:
                if Path(name).name!=name or name in ("",".",".."):
                    raise ValueError("Enter a filename without a directory")
                dst=dst.with_name(name)
            if dst.is_symlink() or dst.exists() or self.c.one(
                    "SELECT id FROM photos WHERE path=? AND id IS NOT ? AND availability='present'",(str(dst),row["photo_id"])):
                raise ValueError("Restore destination already exists. Enter another filename.")
            if dst.parent.resolve(strict=True)!=dst.parent or not dst.is_relative_to(row["root_path"]):
                raise ValueError("The original folder is no longer available")
            db.execute("UPDATE trash_journal SET status='restoring',restore_path=?,updated_at=? WHERE operation_id=? AND entry_id=?",
                       (str(dst),now(),operation,entry))
        return dict(path=row["trash_path"],dst=str(dst),root=row["root_path"],identity=read_json(row["identity_json"]),
                    operation=operation,entry=entry)

    def journal(self,sid):
        return self.c.rows("""SELECT j.operation_id,j.entry_id,j.original_path,j.trash_path,j.status,j.error,j.updated_at
                           FROM trash_journal j JOIN photos p ON p.id=j.photo_id WHERE p.session_id=?
                           UNION ALL
                           SELECT j.operation_id,j.entry_id,j.original_path,j.trash_path,j.status,j.error,j.updated_at
                           FROM trash_journal j WHERE j.photo_id IS NULL AND j.root_path=(SELECT root_path FROM sessions WHERE id=?)
                           ORDER BY updated_at DESC""",(sid,sid))

    def relink(self,sid,new_root):
        new=scope(new_root)
        session=self.c.session(sid)
        old=Path(session["root_path"])
        if new.is_relative_to(self.c.data):
            raise ValueError("Choose a photo folder outside MomentCull data")
        rows=self.c.rows("SELECT * FROM photos WHERE session_id=? AND availability!='trashed'",(sid,))
        successes=[]
        for p in rows:
            dst=new/Path(p["path"]).relative_to(old)
            try:
                ident=identity(dst,new)
                if ident["size"]!=p["size"] or ident["mtime"]!=p["mtime"]:
                    raise ValueError("File identity could not be verified")
                if (ident["device"],ident["inode"])!=(p["device"],p["inode"]):
                    with dst.open("rb") as stream:
                        if not p["content_hash"] or hashlib.file_digest(stream,"sha256").hexdigest()!=p["content_hash"]:
                            raise ValueError("File identity could not be verified")
                successes.append((str(dst),dst.name,ident["device"],ident["inode"],"present",p["id"]))
            except (OSError,ValueError):
                successes.append((str(dst),dst.name,p["device"],p["inode"],"missing",p["id"]))
        if rows and not any(item[4]=="present" for item in successes):
            raise ValueError("No files matched in this folder. Choose the moved session folder.")
        with self.c.write() as db:
            db.execute("UPDATE sessions SET root_path=? WHERE id=?",(str(new),sid))
            db.executemany("UPDATE photos SET path=?,filename=?,device=?,inode=?,availability=? WHERE id=?",successes)
        self.m.rebuild(sid)
        return sum(item[4]=="present" for item in successes)
