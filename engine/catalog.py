"""Persistent session and photo queries. All SQL mutations use the catalog writer."""
import base64
import datetime as dt
import hashlib
import json
import time
import uuid
from collections import OrderedDict, defaultdict
from pathlib import Path
from threading import RLock

from engine.database import Database
from engine.culling import DEFAULTS as CULL_DEFAULTS, CRITERIA, WEIGHTS, ranking, verdict
from engine.grouping import group
from engine.metadata import RAW, identity
from engine.sharpness import classify
from engine.similarity import related
from engine.thumbnails import cache_key, decode, save

DEFAULTS = dict(gap=3, sensitivity=18, thumbnail_size=208, cache_mb=2048, workers=2, language="vi",
                theme="dark", allow_create=False, allow_file=False, smart=False, aesthetic=False) | CULL_DEFAULTS
SESSION_SETTINGS = {"allow_create", "allow_file", "smart", "aesthetic"}
FILTERS = {"all", "sharp", "blurry", "review", "unscanned", "rejected", "kept", "error", "trashed", "reject_center", "possible_blur", "bad", "needs_review", "good"}
POSSIBLE_BLUR = "(ai_status IN ('blurry','possible_blur'))"
REJECT_CENTER = "(ai_status IN ('blurry','possible_blur','review') OR manual_status='rejected')"


def bad_data(raw, settings, adjacent, metadata, state, decode):
    if not raw or state == "error" or decode != "ready":
        return None, []
    tags = read_json(metadata,{})
    shutter = tags.get("ExposureTime")
    return verdict(read_json(raw), read_json(settings), bool(adjacent),
                   shutter if type(shutter) in (int,float) else None)


def adjacent_eye(left, right):
    a, b = read_json(left,{}), read_json(right,{})
    if not a or not b or a["ambiguous"] or b["ambiguous"] or b["eye_uncertain"]:
        return False
    return b["openness"] is not None and b["openness"] >= 85


def photo_search(query):
    term = query.strip()
    if not term:
        return "1", ()
    return """(instr(foldcase(filename),foldcase(?))
            OR instr(foldcase((SELECT name FROM sessions WHERE id=session_id)),foldcase(?))
            OR instr(strftime('%Y-%m-%d %H:%M:%S',capture_time/1000000,'unixepoch'),?)
            OR instr(json_extract(timestamp_json,'$.original'),?))""", (term,)*4



def uid():
    return uuid.uuid4().hex


def now():
    return dt.datetime.now(dt.timezone.utc).isoformat()


def dumped(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def read_json(value, default=None):
    return json.loads(value) if value is not None else default


def scope(path):
    path = Path(path)
    if not path.is_absolute() or not path.is_dir() or path.resolve(strict=True) != path:
        raise ValueError("Authorize an existing, canonical folder first")
    return path


class Catalog:
    def __init__(self, data):
        self.data = data
        self.cache = data / "cache"
        self.database = Database(data)
        self.database.db.create_function(
            "classify_sharpness", 5,
            lambda score, confidence, sensitivity, delta, reasons: classify(
                score, confidence, sensitivity, context_delta=delta, reasons=read_json(reasons, [])),
            deterministic=True,
        )
        self.database.db.create_function("cull_verdict",6,lambda *values:dumped(bad_data(*values)), deterministic=True)
        self.database.db.create_function("adjacent_eye",2,adjacent_eye,deterministic=True)
        self.database.db.create_function("close_hash",2,
            lambda a,b: int(bool(a and b and (int(a,16)^int(b,16)).bit_count() <= 9)),deterministic=True)
        self.rows = self.database.rows
        self.one = self.database.one
        self.write = self.database.write
        self.images = OrderedDict()
        self.image_lock = RLock()
        self.image_bytes = 0
        self.disk_bytes = self.one("SELECT COALESCE(SUM(bytes),0) n FROM (SELECT MAX(bytes) bytes FROM thumbnails GROUP BY path)")["n"]
        with self.write() as db:
            db.execute("UPDATE export_jobs SET status='interrupted' WHERE status='running'")
            db.execute("UPDATE export_job_items SET status='interrupted',error='Export interrupted' WHERE status='pending' AND job_id IN (SELECT id FROM export_jobs WHERE status='interrupted')")
            db.execute("DELETE FROM photo_analysis_running")
            db.execute("UPDATE jobs SET status='interrupted' WHERE status IN ('running','paused')")

    def settings(self):
        row = self.one("SELECT payload FROM preferences WHERE id=1")
        return DEFAULTS | read_json(row["payload"] if row else None, {}) | {"language": "vi"}

    def update_settings(self, values):
        enums = dict(language={"en","vi"}, theme={"dark","light"})
        limits = dict(gap=(.5,60), sensitivity=(0,100), thumbnail_size=(112,360),
                      cache_mb=(64,32768), workers=(1,6))
        for key, val in values.items():
            if key not in DEFAULTS:
                raise ValueError(f"Unknown setting {key}")
            if key in enums and val not in enums[key]:
                raise ValueError(f"Unsupported {key}")
            if key in limits and (type(val) not in (int,float) or not limits[key][0] <= val <= limits[key][1]):
                raise ValueError(f"Invalid {key}")
            if key in ("workers","thumbnail_size","cache_mb") and type(val) is not int:
                raise ValueError(f"{key} must be an integer")
            if type(DEFAULTS[key]) is bool and type(val) is not bool:
                raise ValueError(f"{key} must be true or false")
            if key in ("criteria","ranking_weights"):
                expected = CRITERIA if key=="criteria" else WEIGHTS
                if type(val) is not dict or val.keys()!=expected.keys() or any(
                    not (key=="criteria" and v is None) and (type(v) not in (int,float) or not 0<=v<=100)
                    for v in val.values()):
                    raise ValueError(f"Invalid {key}")
        with self.write() as db:
            current = self.settings() | values | {"language": "vi"}
            db.execute("INSERT OR REPLACE INTO preferences VALUES(1,?)", (dumped(current),))
        if "cache_mb" in values:
            self.trim_cache()
        return current

    def create_session(self, root, name, recursive=True):
        path = scope(root)
        if path.is_relative_to(self.data):
            raise ValueError("Choose a photo folder outside MomentCull data")
        session = uid()
        prefs = self.settings()
        config = {key:prefs[key] for key in SESSION_SETTINGS} | {"recursive": recursive, "cuts": [], "joins": [], "covers": []}
        with self.write() as db:
            db.execute("INSERT INTO sessions VALUES(?,?,?,?,?,?)",
                       (session, name.strip()[:160] or path.name or str(path), str(path), now(), prefs["gap"], dumped(config)))
        return self.session(session)

    def session(self, sid):
        row = self.one("SELECT * FROM sessions WHERE id=?", (sid,))
        if not row:
            raise ValueError("Session no longer exists")
        row["config"] = read_json(row.pop("settings_json"))
        return row

    def list_sessions(self):
        return [self.session(row["id"]) for row in self.rows("SELECT id FROM sessions ORDER BY created_at DESC")]

    def rename_session(self, sid, name):
        self.session(sid)
        if not name.strip():
            raise ValueError("Enter a session name")
        with self.write() as db:
            db.execute("UPDATE sessions SET name=? WHERE id=?", (name.strip()[:160],sid))
        return self.session(sid)

    def remove_session(self, sid):
        with self.write() as db:
            for table in ("similarity_groups", "similarity_overrides", "similarity_index_state"):
                db.execute(f"DELETE FROM {table} WHERE scope_key=? OR scope_key LIKE ? OR scope_key LIKE ?",
                           (f"session:{sid}",f"moment:{sid}:%",f"selected:{sid}:%"))
            db.execute("DELETE FROM sessions WHERE id=?", (sid,))
        self.trim_cache()
        return True

    def photo(self, photo_id):
        row = self.one("SELECT p.*, s.root_path FROM photos p JOIN sessions s ON s.id=p.session_id WHERE p.id=?", (photo_id,))
        if not row:
            raise ValueError("Photo no longer exists")
        return row

    @staticmethod
    def current_identity(photo):
        return {key:photo[key] for key in ("device","inode","size","mtime")}

    def validate_photo(self, photo):
        if photo["availability"] != "present":
            raise ValueError("Photo is no longer present in the session")
        if identity(photo["path"], photo["root_path"]) != self.current_identity(photo):
            raise ValueError("Photo has changed. Rescan before continuing.")

    ADJACENT_OPEN = """EXISTS(SELECT 1 FROM moment_members n
        JOIN photos np ON np.id=n.photo_id JOIN ai_results na ON na.photo_id=n.photo_id
        WHERE n.moment_id=m.moment_id AND n.ordinal BETWEEN m.ordinal-2 AND m.ordinal+2
          AND n.ordinal!=m.ordinal AND ABS(np.capture_time-p.capture_time)<=1500000
          AND np.availability='present' AND close_hash(a.phash,na.phash)
          AND adjacent_eye(a.bad_signals,na.bad_signals))"""

    def annotate(self, rows):
        prefs = self.settings()
        settings = dumped(prefs)
        for row in rows:
            raw = row.get("bad_signals") if (not row.get("smart_error")
                  and row.get("fingerprint") == row.get("content_hash")) else None
            row["bad_data"] = read_json(raw)
            row["analysis_status"] = ("running" if row.get("analysis_running") else
                                      "failed" if row.get("state")=="error" or row["decode_status"]=="error" or row.get("smart_error") else
                                      "pending" if not raw or "missing_models" in row.get("reasons",[]) else "completed")
            openings = bool(row["bad_data"] and any(
                (row["bad_data"]["signals"].get(key) or {}).get("score",0) >= 56
                for key in ("eyes_closed","suspected_blink")))
            if "adjacent_open" in row:
                adjacent = row["adjacent_open"]
            elif openings:
                adjacent = self.one(f"""SELECT {self.ADJACENT_OPEN} open FROM photos p
                    LEFT JOIN moment_members m ON m.photo_id=p.id LEFT JOIN ai_results a ON a.photo_id=p.id
                    WHERE p.id=?""",(row["id"],))["open"]
            else:
                adjacent = False
            row["bad_status"],row["bad_issues"] = bad_data(raw,settings,adjacent,row.get("metadata_json"),
                                                         row.get("state"),row["decode_status"])
            row["aesthetic"] = (row["aesthetic"]-1)*100/9 if row.get("aesthetic") is not None else None
            row["ranking_score"],row["ranking_signals"] = ranking(row,prefs) if raw else (None,{})
        return rows

    def _query(self, sid, sensitivity):
        return f"""
        WITH listing AS (
          SELECT p.id,p.session_id,p.asset_id,p.path,p.filename,p.size,p.width,p.height,p.domain,
            p.capture_time,p.mtime,p.timestamp_source,p.timestamp_json,p.decode_status,p.error,p.availability,p.camera,
            m.moment_id,m.ordinal,COALESCE(d.manual_status,'none') manual_status,COALESCE(d.locked,0) locked,
            a.score,a.context_delta,a.confidence,a.reason_codes,a.quality,a.aesthetic,a.state,
            p.content_hash,p.is_export_selected,p.metadata_json,a.features_json,CASE WHEN a.smart_error IS NULL THEN a.bad_signals END bad_signals,
            a.fingerprint,a.smart_error,
            r.job_id IS NOT NULL analysis_running,
            CASE WHEN MAX(COALESCE(json_extract(a.bad_signals,'$.signals.eyes_closed.score'),0),
                          COALESCE(json_extract(a.bad_signals,'$.signals.suspected_blink.score'),0))>=56
                 THEN {self.ADJACENT_OPEN} ELSE 0 END adjacent_open,
            CASE WHEN p.decode_status='error' OR a.state='error' THEN 'error'
                 WHEN COALESCE(a.state,'unscanned')!='ready' THEN 'unscanned'
                 ELSE classify_sharpness(a.score,a.confidence,?,a.context_delta,a.reason_codes) END ai_status
          FROM photos p LEFT JOIN moment_members m ON m.photo_id=p.id
            LEFT JOIN ai_results a ON a.photo_id=p.id LEFT JOIN decisions d ON d.photo_id=p.id
            LEFT JOIN photo_analysis_running r ON r.photo_id=p.id
          WHERE p.session_id=?
        )
        """, [sensitivity, sid]

    def list_photos(self, sid, moment=None, filter="all", query="", sort="time", cursor=None,
                    limit=120, confidence=0, reason="", ids_only=False, hide_bad=False):
        if filter not in FILTERS or sort not in {"time","name","sharpness","softest"}:
            raise ValueError("Unknown filter or sort")
        if not 0 <= confidence <= 1 or not 1 <= limit <= 500:
            raise ValueError("Invalid confidence or page size")
        sql, args = self._query(sid, self.settings()["sensitivity"])
        conditions = ["availability!='trashed'" if filter != "trashed" else "availability='trashed'"]
        if moment:
            conditions.append("moment_id=?")
            args.append(moment)
        if query.strip():
            search, search_args = photo_search(query)
            conditions.append(search)
            args.extend(search_args)
        if filter in {"kept","rejected"}:
            conditions.append("manual_status=?")
            args.append(filter)
        elif filter == "possible_blur":
            conditions.append(POSSIBLE_BLUR)
        elif filter == "reject_center":
            conditions.append(REJECT_CENTER)
        elif filter in {"bad","needs_review","good"}:
            conditions.append("json_extract(cull_verdict(bad_signals,?,adjacent_open,metadata_json,state,decode_status),'$[0]')=?")
            args.extend((dumped(self.settings()),"review" if filter=="needs_review" else filter))
        elif filter not in {"all","trashed"}:
            conditions.append("ai_status=?")
            args.append(filter)
        if hide_bad:
            conditions.append("COALESCE(json_extract(cull_verdict(bad_signals,?,adjacent_open,metadata_json,state,decode_status),'$[0]'),'')!='bad'")
            args.append(dumped(self.settings()))
        if confidence:
            conditions.append("confidence>=?")
            args.append(confidence)
        if reason:
            if reason in CRITERIA:
                conditions.append("EXISTS(SELECT 1 FROM json_each(cull_verdict(bad_signals,?,adjacent_open,metadata_json,state,decode_status),'$[1]') WHERE json_extract(value,'$.code')=?)")
                args.extend((dumped(self.settings()),reason))
            else:
                conditions.append("EXISTS(SELECT 1 FROM json_each(reason_codes) WHERE value=?)")
                args.append(reason)
        ordering = {"time":"(COALESCE(domain,'z'),COALESCE(capture_time,0),filename,id)",
                    "name":"(foldcase(filename), id)", "sharpness":"(-COALESCE(score,-1),filename,id)",
                    "softest":"(COALESCE(score,101),filename,id)"}[sort]
        if cursor:
            pieces = json.loads(base64.urlsafe_b64decode(cursor))
            if not isinstance(pieces,list) or len(pieces) != {"time":4,"name":2,"sharpness":3,"softest":3}[sort]:
                raise ValueError("Invalid cursor")
            conditions.append(f"{ordering}>({','.join('?' for _ in pieces)})")
            args.extend(pieces)
        order = ordering[1:-1]
        sql += f" SELECT {'id' if ids_only else '*'} FROM listing WHERE {' AND '.join(conditions)} ORDER BY {order}"
        if ids_only:
            return [item["id"] for item in self.rows(sql,args)]
        rows = self.rows(sql + " LIMIT ?", (*args,limit+1))
        next_cursor = None
        if len(rows) > limit:
            rows.pop()
            p=rows[-1]
            pieces = {"time":[p["domain"] or "z", p["capture_time"] or 0, p["filename"],p["id"]],
                      "name":[p["filename"].casefold(),p["id"]],
                      "sharpness":[-(p["score"] if p["score"] is not None else -1),p["filename"],p["id"]],
                      "softest":[p["score"] if p["score"] is not None else 101,p["filename"],p["id"]]}[sort]
            next_cursor = base64.urlsafe_b64encode(dumped(pieces).encode()).decode()
        for p in rows:
            p["features"] = read_json(p.pop("features_json"),{})
            p["reasons"] = read_json(p.pop("reason_codes"),[])
        self.annotate(rows)
        for p in rows:
            for key in ("features","metadata_json","bad_signals","bad_data","adjacent_open","fingerprint","content_hash"):
                p.pop(key,None)
            p.pop("timestamp_json")
        best_ids = {row["id"] for row in self.rows("""SELECT json_extract(metadata,'$.best') id FROM similarity_groups
                  WHERE scope_key=? AND kind IN ('visual','singleton')""",(f"session:{sid}",))}
        for p in rows:
            p["best_shot"] = p["id"] in best_ids
        return dict(items=rows,cursor=next_cursor)

    def detail(self, pid):
        p = self.photo(pid)
        result = self.one("SELECT * FROM ai_results WHERE photo_id=?", (pid,))
        if result:
            result.pop("embedding_ref")
            for dest, key in (("features","features_json"),("reasons","reason_codes"),("roi","roi_json")):
                result[dest] = read_json(result.pop(key))
            state = "error" if p["decode_status"] == "error" else result["state"]
            result["ai_status"] = classify(result["score"], result["confidence"], self.settings()["sensitivity"],
                                           state, result["context_delta"], result["reasons"])
        p["analysis"] = result
        summary = p | (result or {})
        summary["analysis_running"] = self.one("SELECT 1 running FROM photo_analysis_running WHERE photo_id=?",(pid,))
        summary["features"] = (result or {}).get("features",{})
        self.annotate([summary])
        for key in ("bad_status","bad_issues","analysis_status","ranking_score","ranking_signals","bad_data"):
            p[key] = summary[key]
        p["timestamp"] = read_json(p.pop("timestamp_json"), {})
        p["metadata"] = read_json(p.pop("metadata_json"), {})
        p["decision"] = self.one("SELECT manual_status,locked FROM decisions WHERE photo_id=?", (pid,))
        p["related"] = self.near_duplicates(pid)
        return p

    def near_duplicates(self, pid):
        origin = self.one("""SELECT a.embedding_ref embedding,a.phash,m.moment_id,m.ordinal FROM ai_results a
                            LEFT JOIN moment_members m ON m.photo_id=a.photo_id WHERE a.photo_id=?""", (pid,))
        if not origin or not origin["embedding"] or not origin["moment_id"]:
            return []
        candidates = self.rows("""SELECT a.photo_id,a.embedding_ref embedding,a.phash
                                FROM moment_members m JOIN ai_results a ON a.photo_id=m.photo_id
                                WHERE m.moment_id=? AND ABS(m.ordinal-?)<=40 AND a.photo_id!=?""",
                               (origin["moment_id"],origin["ordinal"],pid))
        return [p["photo_id"] for p in candidates if related(origin,p)]

    def image(self, pid, full=False):
        from engine.metadata import identity
        photo = self.photo(pid)
        self.validate_photo(photo)
        variant = 0 if full else 640
        key = cache_key(self.current_identity(photo), variant)
        if not full:
            with self.image_lock:
                if key in self.images:
                    self.images.move_to_end(key)
                    return self.images[key]
        path = self.cache / (key + ".jpg")
        row = self.one("SELECT * FROM thumbnails WHERE photo_id=? AND variant=? AND cache_key=?",(pid,variant,key))
        if not row or not path.is_file():
            image, _ = decode(photo["path"], preview=not full, orientation=photo["orientation"] or 1)
            if identity(photo["path"],photo["root_path"]) != self.current_identity(photo):
                raise ValueError("File changed during decode")
            if not full:
                self.register_thumbnail(pid, key, image, variant)
                row = self.one("SELECT * FROM thumbnails WHERE photo_id=? AND variant=?",(pid,variant))
            else:
                import io
                stream = io.BytesIO()
                image.save(stream,format="PNG",compress_level=1)
                return dict(url="data:image/png;base64,"+base64.b64encode(stream.getvalue()).decode(),
                            width=image.width,height=image.height)
        with self.image_lock:
            if not path.is_file():
                image, _ = decode(photo["path"], preview=True, orientation=photo["orientation"] or 1)
                self.validate_photo(photo)
                self.register_thumbnail(pid,key,image,variant)
            data = path.read_bytes()
        result = dict(url="data:image/jpeg;base64,"+base64.b64encode(data).decode(),width=row["width"],height=row["height"])
        with self.write() as db:
            db.execute("UPDATE thumbnails SET last_access=? WHERE photo_id=? AND variant=?", (time.time(),pid,variant))
        with self.image_lock:
            size=len(result["url"])
            if key not in self.images:
                self.images[key]=result
                self.image_bytes+=size
            while self.image_bytes > 32*1024*1024:
                self.image_bytes-=len(self.images.popitem(last=False)[1]["url"])
        return result

    def register_thumbnail(self, pid, key, image, variant=640):
        dest=self.cache/(key+".jpg")
        with self.image_lock:
            old_size=dest.stat().st_size if dest.is_file() else 0
            w,h=save(image,dest,variant)
            size=dest.stat().st_size
            with self.write() as db:
                db.execute("INSERT OR REPLACE INTO thumbnails VALUES(?,?,?,?,?,?,?,?)",
                           (pid,key,variant,str(dest),w,h,size,time.time()))
            self.disk_bytes+=size-old_size
            if self.disk_bytes>self.settings()["cache_mb"]*1024*1024:
                self.trim_cache()

    def trim_cache(self, clear=False):
        with self.image_lock, self.write() as db:
            self.images.clear()
            self.image_bytes=0
            rows=list(db.execute("SELECT path,MAX(bytes),MAX(last_access) FROM thumbnails GROUP BY path ORDER BY 3"))
            tracked={path for path,_,_ in rows}
            if self.cache.is_dir():
                for path in self.cache.glob("*.jpg"):
                    if str(path) not in tracked:
                        path.unlink(missing_ok=True)
            limit=0 if clear else self.settings()["cache_mb"]*1024*1024
            size=sum(row[1] for row in rows)
            for path,used,_ in rows:
                if size<=limit:
                    break
                local=Path(path)
                if local.parent==self.cache and local.suffix==".jpg":
                    local.unlink(missing_ok=True)
                db.execute("DELETE FROM thumbnails WHERE path=?",(path,))
                size-=used
            self.disk_bytes=size
            return size
