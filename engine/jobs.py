import hashlib
import os
import threading
import time as clock
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from engine.catalog import dumped, read_json, uid
from engine.metadata import ExifReader, FORMATS, OTHER_IMAGES, RAW, VIDEO, capture, identity
from engine.thumbnails import cache_key, decode


class Cancelled(Exception):
    pass


class Job:
    def __init__(self, manager, sid, stage):
        self.manager, self.sid, self.stage = manager, sid, stage
        self.id = uid()
        self.cv = threading.Condition()
        self.status = "running"
        self.done = 0
        self.total = 0

    def checkpoint(self):
        with self.cv:
            self.cv.wait_for(lambda: self.status != "paused")
            if self.status == "cancelled":
                raise Cancelled()

    def control(self, action):
        with self.cv:
            self.status = {"pause":"paused","resume":"running","cancel":"cancelled"}[action]
            self.cv.notify_all()
        self.report()

    def report(self, event=None, error=None, **info):
        with self.manager.c.write() as db:
            db.execute("UPDATE jobs SET stage=?,status=?,progress=?,total=?,error=? WHERE id=?",
                       (self.stage,self.status,self.done,self.total,error,self.id))
        payload = dict(job=self.id, session=self.sid, stage=self.stage, status=self.status, done=self.done, total=self.total)
        self.manager.emit(event or ("scan_progress" if self.stage=="analysis" or self.stage.startswith("similarity") else "import_progress"),
                          payload | info | (dict(error=str(error)) if error else {}))

    def parallel(self, values, work):
        count = self.manager.c.settings()["workers"]
        values = iter(values)
        with ThreadPoolExecutor(max_workers=count,thread_name_prefix=self.stage) as pool:
            pending=deque()
            for _ in range(count):
                item=next(values,None)
                if item is not None:
                    pending.append(pool.submit(work,item))
            while pending:
                self.checkpoint()
                yield pending.popleft().result()
                self.checkpoint()
                item=next(values,None)
                if item is not None:
                    pending.append(pool.submit(work,item))


class Jobs:
    def __init__(self,catalog,moments,analyzer,emit,similarity=None):
        self.c,self.m,self.ai,self.emit=catalog,moments,analyzer,emit
        self.similarity=similarity
        self.exif=ExifReader()
        self.lock=threading.RLock()
        self.active={}

    def list(self,sid):
        return self.c.rows("SELECT * FROM jobs WHERE session_id=? ORDER BY rowid DESC LIMIT 25",(sid,))

    def start(self,sid,stage,ids=None,scan=True,force=False,options=None):
        self.c.session(sid)
        with self.lock:
            if sid in self.active:
                raise ValueError("A job is already running for this session")
            if len(self.active)>=2:
                raise ValueError("Finish or cancel an active job before starting another")
            job=Job(self,sid,stage)
            self.active[sid]=job
            with self.c.write() as db:
                db.execute("INSERT INTO jobs(id,session_id,stage,status,options_json) VALUES(?,?,?,?,?)",(job.id,sid,stage,"running",dumped(options)))
        threading.Thread(target=self.run,args=(job,ids,scan,force,options),daemon=True).start()
        return dict(job=job.id,session=sid,status=job.status,stage=stage)

    def run(self,job,ids,scan,force,options):
        try:
            if job.stage=="import":
                self.import_files(job,ids,force)
            if job.stage=="analysis" or (job.stage=="import" and scan):
                job.stage="analysis"
                self.scan(job,ids)
            if self.similarity and (job.stage.startswith("similarity") or job.stage == "analysis"):
                self.similarity.analyze(job,options)
            elif self.similarity and job.stage == "import":
                self.similarity.result(job.sid)
            job.checkpoint()
            job.status="completed"
            job.report("job_completed")
        except Cancelled:
            job.status="cancelled"
            self.m.rebuild(job.sid)
            job.report("job_completed")
        except Exception as exc:
            job.status="error"
            try:
                job.report("job_error",str(exc))
            except Exception as journal_error:
                self.emit("job_error",dict(job=job.id,session=job.sid,stage=job.stage,status="error",
                                          done=job.done,total=job.total,
                                          error=f"{exc}; catalog could not save job state: {journal_error}"))
        finally:
            with self.c.write() as db:
                db.execute("DELETE FROM photo_analysis_running WHERE job_id=?",(job.id,))
            with self.lock:
                if self.active.get(job.sid) is job:
                    self.active.pop(job.sid,None)

    def control(self,sid,job_id,action):
        with self.lock:
            job=self.active.get(sid)
            if job and job.id==job_id and job.status in ("running","paused"):
                job.control(action)
                return True
        row=self.c.one("SELECT stage,status,options_json FROM jobs WHERE id=? AND session_id=?",(job_id,sid))
        if action=="resume" and row and row["status"] in ("interrupted","cancelled","error"):
            return self.start(sid,row["stage"],options=read_json(row["options_json"]) if row["options_json"] else None)
        raise ValueError("The selected job cannot be controlled in its current state")

    def paths(self,root,recursive,job):
        def fail(exc):
            raise exc
        excluded = {Path(r["destination"]) for r in self.c.rows("SELECT destination FROM export_destinations")}
        for directory,folders,files in os.walk(root,followlinks=False,onerror=fail):
            job.checkpoint()
            folders[:] = [f for f in folders if not (Path(directory)/f).is_symlink() and not f.startswith(".") and Path(directory)/f != self.c.data and Path(directory)/f not in excluded] if recursive else []
            for name in files:
                path=Path(directory)/name
                if not name.startswith(".") and (path.suffix.lower() in FORMATS|VIDEO|OTHER_IMAGES or path.is_symlink()):
                    yield path

    def import_files(self,job,ids,force):
        session=self.c.session(job.sid)
        cfg=session["config"]
        root=Path(session["root_path"])
        if not root.is_dir() or root.resolve(strict=True)!=root:
            with self.c.write() as db:
                db.execute("UPDATE photos SET availability='missing' WHERE session_id=? AND availability='present'",(job.sid,))
            self.m.rebuild(job.sid)
            raise ValueError("The session volume is unavailable. Reconnect or relink it.")
        old_by_path={row["path"]:row for row in self.c.rows("SELECT * FROM photos WHERE session_id=?",(job.sid,))}
        if ids:
            paths=[Path(row["path"]) for row in old_by_path.values() if row["id"] in ids]
        else:
            paths=sorted(self.paths(root,cfg["recursive"],job))
        job.total=len(paths)
        job.report()
        seen=set()
        last_refresh=0

        def metadata(path):
            old=old_by_path.get(str(path))
            if old and old["availability"]=="trashed":
                return path,None,None,None
            pid=old["id"] if old else uid()
            ident={}
            try:
                ident=identity(path,root)
                if old and not force and old["decode_status"]=="ready" and old["content_hash"] and self.c.current_identity(old)==ident and old["availability"]=="present":
                    return path,None,None,None
                if path.suffix.lower() in VIDEO:
                    raise ValueError("Video or Live Photo companion detected. Video is outside the image decoder.")
                if path.suffix.lower() not in FORMATS:
                    raise ValueError(f"Unsupported photo format: {path.suffix or '(no extension)'}")
                tags=self.exif.read(path)
                time=capture(tags,ident["mtime"],cfg["allow_create"],cfg["allow_file"])
                with path.open("rb") as body:
                    content_hash=hashlib.file_digest(body,"sha256").hexdigest()
                orientation=int(tags.get("Orientation") or 1)
                image,source=decode(path,preview=True,orientation=orientation)
                if identity(path,root)!=ident:
                    raise ValueError("File changed while decoding")
                keys = ("Make","Model","SerialNumber","InternalSerialNumber")
                camera=" ".join(str(tags[k]) for k in keys if tags.get(k))
                values=dict(id=pid,session_id=job.sid,path=str(path),filename=path.name,**ident,
                            capture_time=time["value"],timestamp_source=time["source"],domain=time["domain"],
                            timestamp_json=dumped(time),orientation=orientation,width=image.width,height=image.height,
                            decode_source=source,decode_status="ready",error=None,metadata_json=dumped(tags),camera=camera,content_hash=content_hash)
                image.thumbnail((640,640))
                return path,values,image,None
            except Exception as exc:
                values=dict(id=pid,session_id=job.sid,path=str(path),filename=path.name,**ident,
                            decode_status="error",error=str(exc))
                return path,values,None,str(exc)

        for path,values,image,error in job.parallel(paths,metadata):
            seen.add(str(path))
            if values:
                fields=",".join(values)
                updates=",".join(f"{key}=excluded.{key}" for key in values if key not in {"id","session_id"})
                old=old_by_path.get(str(path))
                with self.c.write() as db:
                    db.execute(f"""INSERT INTO photos({fields}) VALUES({','.join('?' for _ in values)})
                                   ON CONFLICT(session_id,path) DO UPDATE SET {updates},availability='present'""",tuple(values.values()))
                    if old and (error or self.c.current_identity(old)!=self.c.current_identity(values)):
                        db.execute("DELETE FROM ai_results WHERE photo_id=?",(values["id"],))
                        db.execute("DELETE FROM thumbnails WHERE photo_id=?",(values["id"],))
                if image:
                    self.c.register_thumbnail(values["id"],cache_key(self.c.current_identity(values),640),image)
                    self.emit("photo_ready",dict(session=job.sid,photo=values["id"]))
                if error:
                    job.report("job_error",error,photo=values["id"],path=str(path))
            job.done+=1
            if clock.monotonic()-last_refresh>=.45 or job.done==job.total:
                self.m.rebuild(job.sid)
                job.report()
                last_refresh=clock.monotonic()
            if job.done%64==0:
                self.c.trim_cache()
        if not ids:
            with self.c.write() as db:
                db.executemany("UPDATE photos SET availability='missing' WHERE id=? AND availability!='trashed'",
                               ((row["id"],) for path,row in old_by_path.items() if path not in seen))
        self.pair(job.sid)
        self.m.rebuild(job.sid)
        self.c.trim_cache()
        self.emit("moment_updated",dict(session=job.sid))

    def pair(self,sid):
        from collections import defaultdict
        grouped=defaultdict(list)
        rows=self.c.rows("""SELECT id,path,metadata_json,capture_time,domain FROM photos WHERE session_id=?
                            AND decode_status='ready' AND availability='present' AND timestamp_source='DateTimeOriginal'""",(sid,))
        for row in rows:
            path=Path(row["path"])
            tags=read_json(row.pop("metadata_json"),{})
            make,model=tags.get("Make"),tags.get("Model")
            if make and model and path.suffix.lower() in RAW|{".jpg",".jpeg"}:
                row["serials"]={key:str(tags[key]) for key in ("SerialNumber","InternalSerialNumber") if tags.get(key)}
                grouped[(path.parent,path.stem.casefold(),str(make).strip().casefold(),
                         str(model).strip().casefold(),row["domain"])].append(row)
        with self.c.write() as db:
            db.execute("DELETE FROM assets WHERE session_id=?",(sid,))
            for members in grouped.values():
                if len(members)!=2:
                    continue
                a,b=members
                if (Path(a["path"]).suffix.lower() in RAW)==(Path(b["path"]).suffix.lower() in RAW):
                    continue
                if any(a["serials"][key]!=b["serials"][key] for key in a["serials"].keys()&b["serials"].keys()):
                    continue
                if abs(a["capture_time"]-b["capture_time"])>1_000_000:
                    continue
                asset=min(a["id"],b["id"])
                db.execute("INSERT INTO assets VALUES(?,?,?)",(asset,sid,.97))
                db.execute("UPDATE photos SET asset_id=? WHERE id IN (?,?)",(asset,a["id"],b["id"]))

    def scan(self,job,ids):
        revision=self.ai.revisions(True)
        from engine.sharpness import PIPELINE
        rows=self.c.rows("""SELECT p.*,s.root_path FROM photos p JOIN sessions s ON s.id=p.session_id
                            LEFT JOIN ai_results a ON a.photo_id=p.id WHERE p.session_id=?
                            AND p.availability='present' AND p.decode_status='ready'
                            AND (a.photo_id IS NULL OR a.model_revision!=? OR a.pipeline_version!=? OR a.state='error' OR a.smart_error IS NOT NULL OR a.bad_signals IS NULL OR a.fingerprint IS NOT p.content_hash)""",
                         (job.sid,revision,PIPELINE))
        if ids:
            ids=set(ids)
            rows=[row for row in rows if row["id"] in ids]
        job.done,job.total=0,len(rows)
        job.report(models_ready=all(self.ai.store.check(key) for key in ("face","dino","quality","aesthetic")))

        def analyze(photo):
            with self.c.write() as db:
                db.execute("INSERT OR REPLACE INTO photo_analysis_running VALUES(?,?)",(photo["id"],job.id))
            try:
                self.c.validate_photo(photo)
                img,source=decode(photo["path"],preview=False,orientation=photo["orientation"])
                self.c.validate_photo(photo)
                cached = self.similarity.cached_embedding(photo["id"]) if self.similarity else None
                result=self.ai.analyze(img,source,True,embedding=cached,defer_embedding=True)
                return photo,result,None
            except Exception as exc:
                return photo,dict(pipeline_version=PIPELINE,model_revision=revision,features={"error":str(exc)},score=None,
                                  confidence=0,reasons=["analysis_error"],roi={},embedding=None,phash=None,quality=None,
                                  aesthetic=None,state="error"),str(exc)

        last_refresh=0
        for photo,result,error in job.parallel(rows,analyze):
            with self.c.write() as db:
                db.execute("DELETE FROM photo_analysis_running WHERE photo_id=?",(photo["id"],))
                if error and db.execute("UPDATE ai_results SET smart_error=? WHERE photo_id=? AND state='ready'",
                                        (error,photo["id"])).rowcount:
                    saved_previous = True
                else:
                    saved_previous = False
                prior = db.execute("SELECT roi_json FROM ai_results WHERE photo_id=?", (photo["id"],)).fetchone()
                if not saved_previous:
                    roi = dumped(result["roi"])
                    if not prior or prior[0] != roi:
                        db.execute("DELETE FROM similarity_pairs WHERE left_id=? OR right_id=?", (photo["id"],photo["id"]))
                    db.execute("""INSERT OR REPLACE INTO ai_results(photo_id,pipeline_version,model_revision,features_json,score,confidence,
                                   reason_codes,roi_json,embedding_ref,phash,quality,aesthetic,state,bad_signals,fingerprint) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",(
                        photo["id"],result["pipeline_version"],result["model_revision"],dumped(result["features"]),
                        result["score"],result["confidence"],dumped(result["reasons"]),roi,
                        result["embedding"],result["phash"],result["quality"],result["aesthetic"],result["state"],
                        dumped(result.get("bad_signals")) if not error else None,photo["content_hash"]))
            job.done+=1
            if error:
                job.report("job_error",error,photo=photo["id"],path=photo["path"])
            if clock.monotonic()-last_refresh>=.72 or job.done==job.total:
                self.m.rebuild(job.sid)
                job.report()
                last_refresh=clock.monotonic()
        self.m.rebuild(job.sid)
        self.emit("moment_updated",dict(session=job.sid))
