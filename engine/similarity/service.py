"""Similarity analysis, persistent review groups and conservative bulk selection."""
from collections import Counter, defaultdict
from hashlib import file_digest, sha256
from itertools import combinations
from pathlib import Path

from PIL import Image
import threading
import time

from engine.catalog import dumped, read_json, uid
from engine.culling import order as rank
from engine.metadata import FORMATS, RAW, VIDEO
from engine.sharpness import classify
from engine.similarity import EmbeddingModel
from engine.similarity.index import cluster, discover
from engine.similarity.metrics import ALGORITHM, FEATURE_VERSION, FLOOR, describe_image, verify
from engine.thumbnails import DECODER_VERSION, cache_key, decode

VERSION = f"{FEATURE_VERSION}/{DECODER_VERSION}"
SCOPES = {"session", "moment", "selected"}


def group_id(kind, members):
    return sha256((kind + ":" + ",".join(sorted(members))).encode()).hexdigest()[:20]


class Similarity:
    def __init__(self, catalog, analyzer):
        self.c, self.ai = catalog, analyzer
        self.requests = {}
        self.lock = threading.RLock()
        self.index_lock = threading.Lock()
        self.ranking_generation = 0

    def invalidate_rankings(self):
        with self.lock, self.c.write() as db:
            self.ranking_generation += 1
            # Group membership remains valid. Presentation recomputes rankings against preferences.
            db.execute("UPDATE similarity_groups SET metadata=json_remove(metadata,'$.best')")

    def scope(self, sid, scope="session", moment=None, ids=None):
        self.c.session(sid)
        if scope not in SCOPES or (scope == "moment" and not moment):
            raise ValueError("Choose a similarity scope and a moment")
        ids = sorted(set(ids or []))
        if scope == "selected" and not ids:
            raise ValueError("Choose photos before selecting this scope")
        key = f"{scope}:{sid}"
        if scope == "moment":
            key += f":{moment}"
        if scope == "selected":
            key += ":" + group_id("selected", ids)
        return key, ids

    def rows(self, sid=None, moment=None, ids=None, scan=False):
        where = ["p.availability='present'", "p.decode_status='ready'"]
        args = []
        if sid:
            where.append("p.session_id=?")
            args.append(sid)
        if moment:
            where.append("m.moment_id=?")
            args.append(moment)
        sensitivity = self.c.settings()["sensitivity"]
        rows = self.c.rows(f"""SELECT p.id,p.path,p.session_id,p.filename,p.mtime,p.size,p.content_hash,p.asset_id,
                   p.orientation,p.width,p.height,p.domain,p.capture_time,p.timestamp_source,p.timestamp_json,p.availability,p.decode_status,
                   p.device,p.inode,s.root_path,s.name session_name,m.moment_id,p.is_export_selected,p.metadata_json,COALESCE(d.locked,0) locked,
                   COALESCE(d.manual_status,'none') manual_status,a.score,a.confidence,a.quality,a.aesthetic,
                   a.state,a.bad_signals,a.fingerprint,a.smart_error,r.job_id IS NOT NULL analysis_running,a.features_json,a.roi_json,a.reason_codes,a.context_delta,
                   f.content_hash feature_hash,f.version,f.model_revision,f.phash,f.dhash,f.aspect,f.error
                   {',f.embedding,f.structure,a.embedding_ref existing_embedding,a.model_revision existing_revision' if scan else ''}
                FROM photos p JOIN sessions s ON s.id=p.session_id LEFT JOIN moment_members m ON m.photo_id=p.id
                LEFT JOIN decisions d ON d.photo_id=p.id LEFT JOIN ai_results a ON a.photo_id=p.id
                LEFT JOIN similarity_features f ON f.photo_id=p.id
                LEFT JOIN photo_analysis_running r ON r.photo_id=p.id
                WHERE {' AND '.join(where)} ORDER BY p.id""", args)
        wanted = set(ids) if ids is not None else None
        for row in rows:
            reasons = read_json(row.pop("reason_codes"), [])
            row["reasons"] = reasons
            row["closed"] = "eyes_closed" in reasons
            row["features"] = read_json(row.pop("features_json"), {})
            row["roi"] = read_json(row.pop("roi_json"), {})
            row["ai_status"] = classify(row["score"], row["confidence"] or 0, sensitivity,
                                        row["state"] or "unscanned", row["context_delta"] or 0, reasons)
        self.c.annotate(rows)
        return rows if wanted is None else [row for row in rows if row["id"] in wanted]

    def settings(self, sid, threshold=None, scope=None, moment=None, ids=None):
        self.c.session(sid)
        if threshold is not None and not FLOOR <= threshold <= 100:
            raise ValueError("Similarity threshold must be between 70 and 100")
        if scope is not None and scope not in SCOPES:
            raise ValueError("Unknown similarity scope")
        with self.c.write() as db:
            previous = self.c.one("SELECT * FROM similarity_settings WHERE session_id=?", (sid,))
            values = dict(threshold=previous["threshold"], scope=previous["scope"], moment=previous["moment_id"],
                          ids=read_json(previous["selected_json"], [])) if previous else dict(threshold=90, scope="session",
                                                                                             moment=None, ids=[])
            values.update({k:v for k,v in dict(threshold=threshold, scope=scope, moment=moment, ids=ids).items() if v is not None})
            if threshold is not None or scope is not None:
                db.execute("INSERT OR REPLACE INTO similarity_settings VALUES(?,?,?,?,?)",
                           (sid,values["threshold"],values["scope"],values["moment"],dumped(values["ids"])))
        return values

    def model_revision(self):
        return self.ai.store.entries["dino"]["revision"] if self.ai.store.check("dino") else "missing"

    def cached_embedding(self, pid):
        row = self.c.one("SELECT embedding FROM similarity_features WHERE photo_id=? AND version=? AND model_revision=?",
                         (pid, VERSION, self.model_revision()))
        return row["embedding"] if row else None

    def counts(self, sid):
        rows = self.c.rows("""SELECT kind,COUNT(*) groups,COALESCE(SUM(json_array_length(metadata,'$.ranked')),0) photos
                              FROM similarity_groups WHERE scope_key=? AND kind!='singleton' GROUP BY kind""", (f"session:{sid}",))
        return {r["kind"]:dict(groups=r["groups"],photos=r["photos"]) for r in rows}

    def analyze(self, job, options=None):
        options = options or {}
        with self.index_lock:
            job.checkpoint()
            self._analyze(job, options)

    def _analyze(self, job, options):
        rows = self.rows(job.sid, options.get("moment"), options.get("ids"), scan=True)
        revision = self.model_revision()
        pending = [row for row in rows if not row["content_hash"] or
                   (row["feature_hash"], row["version"], row["model_revision"]) != (row["content_hash"], VERSION, revision)
                   or (row["error"] and options.get("retry"))]
        if options.get("pairs_only"):
            pending = []
        job.stage = "similarity_features"
        job.done, job.total = 0, len(pending)
        job.report()
        last_report = time.monotonic()

        def prepare(row):
            try:
                self.c.validate_photo(row)
                if not row["content_hash"]:
                    with open(row["path"], "rb") as stream:
                        row["content_hash"] = file_digest(stream, "sha256").hexdigest()
                thumbnail = self.c.cache / (cache_key(self.c.current_identity(row), 640) + ".jpg")
                try:
                    with Image.open(thumbnail) as source:
                        image = source.convert("RGB")
                except OSError:
                    image, _ = decode(row["path"], preview=True, orientation=row["orientation"] or 1)
                    image.thumbnail((640, 640))
                self.c.validate_photo(row)
                phash, dhash, structure, aspect = describe_image(image)
                existing = row["existing_embedding"] if (
                    f"dino={revision}" in (row["existing_revision"] or "").split("|")
                    and row["features"].get("embedding_preprocessing") == FEATURE_VERSION) else None
                return row, image, (existing, phash, dhash, structure, aspect, None)
            except Exception as exc:
                return row, None, (None, None, None, None, None, str(exc))

        def save(batch):
            missing = [i for i, (_, image, values) in enumerate(batch) if image and not values[0]]
            vectors = {}
            if missing and revision != "missing":
                with self.ai.lock:
                    try:
                        encoder = self.ai.model("dino", lambda: EmbeddingModel(self.ai.store.path("dino")))
                    except Exception as exc:
                        for i in missing:
                            row, image, values = batch[i]
                            batch[i] = row, image, (*values[:5], str(exc))
                    else:
                        try:
                            vectors = dict(zip(missing, encoder.encode_batch([batch[i][1] for i in missing])))
                        except Exception:
                            for i in missing:
                                try:
                                    vectors[i] = encoder.encode(batch[i][1])
                                except Exception as exc:
                                    row, image, values = batch[i]
                                    batch[i] = row, image, (*values[:5], str(exc))
            with self.c.write() as db:
                for i, (row, _, values) in enumerate(batch):
                    current = self.c.one("SELECT * FROM photos WHERE id=?", (row["id"],))
                    if not current or self.c.current_identity(current) != self.c.current_identity(row) or current["availability"] != "present":
                        continue
                    if not current["content_hash"] and row["content_hash"]:
                        db.execute("UPDATE photos SET content_hash=? WHERE id=?", (row["content_hash"], row["id"]))
                    db.execute("DELETE FROM similarity_features WHERE photo_id=?", (row["id"],))
                    vector = vectors.get(i, values[0])
                    db.execute("INSERT INTO similarity_features VALUES(?,?,?,?,?,?,?,?,?,?)",
                               (row["id"], row["content_hash"] or "", VERSION, revision, vector, *values[1:]))
                    if vector:
                        db.execute("""UPDATE ai_results SET embedding_ref=?,
                            features_json=json_set(features_json,'$.embedding_preprocessing',?) WHERE photo_id=?""",
                            (vector,FEATURE_VERSION,row["id"]))

        batch = []
        for item in job.parallel(pending, prepare):
            batch.append(item)
            if len(batch) == 8 or job.done + len(batch) == job.total:
                save(batch)
                job.done += len(batch)
                batch.clear()
                if time.monotonic()-last_report >= .5 or job.done == job.total:
                    job.report()
                    last_report = time.monotonic()
        # Pair discovery and verification use one current Moment at a time.
        if pending and self.c.session(job.sid)["config"].get("smart"):
            job.manager.m.rebuild(job.sid)
        by_moment = defaultdict(list)
        for row in self.rows(job.sid, options.get("moment"), scan=True):
            if row["moment_id"] and row["version"] == VERSION and row["embedding"] and row["model_revision"] == revision:
                by_moment[row["moment_id"]].append(row)
        job.stage = "similarity_pairs"
        job.done, job.total = 0, sum(map(len,by_moment.values()))
        job.report()
        affected = set()
        for mid, table in by_moment.items():
            job.checkpoint()
            key = f"moment:{job.sid}:{mid}"
            signature_hash = sha256(f"{ALGORITHM}/{VERSION}/{revision}".encode())
            for row in table:
                signature_hash.update(dumped([row["id"],row["content_hash"],row["roi"]]).encode())
            signature = signature_hash.hexdigest()
            previous = self.c.one("SELECT signature FROM similarity_index_state WHERE scope_key=?", (key,))
            if previous and previous["signature"] == signature:
                job.done += len(table)
                continue
            affected.add(mid)
            seen = set(self.edges({row["id"] for row in table}, threshold=0))
            candidates = ((i,range(i+1,len(table))) for i in range(len(table))) if len(table) <= 64 else discover(table, job.checkpoint)
            writes = []

            def flush():
                with self.c.write() as db:
                    db.executemany("""INSERT OR REPLACE INTO similarity_pairs
                        SELECT ?,?,?,?,? WHERE EXISTS(
                            SELECT 1 FROM moment_members a JOIN moment_members b USING(moment_id)
                            JOIN similarity_features x ON x.photo_id=a.photo_id
                            JOIN similarity_features y ON y.photo_id=b.photo_id
                            WHERE a.photo_id=? AND b.photo_id=? AND a.moment_id=?
                              AND x.content_hash=? AND y.content_hash=?)""", writes)
                writes.clear()

            for i, neighbors in candidates:
                job.checkpoint()
                for j in neighbors:
                    job.checkpoint()
                    if i == j:
                        continue
                    a, b = sorted((table[i],table[j]),key=lambda p:p["id"])
                    pair = (a["id"],b["id"])
                    if pair in seen:
                        continue
                    seen.add(pair)
                    score, signals = (100., {"identical": 1}) if a["content_hash"] == b["content_hash"] else verify(a,b)
                    writes.append((*pair,ALGORITHM,score,dumped(signals),*pair,mid,a["content_hash"],b["content_hash"]))
                    if len(writes) >= 256:
                        flush()
                job.done += 1
                if time.monotonic()-last_report >= .5:
                    job.report(moment=mid)
                    last_report = time.monotonic()
            if writes:
                flush()
            with self.c.write() as db:
                current = {row[0] for row in db.execute("SELECT photo_id FROM moment_members WHERE moment_id=?", (mid,))}
                if all(row["id"] in current for row in table):
                    db.execute("INSERT OR REPLACE INTO similarity_index_state VALUES(?,?)", (key,signature))
        job.checkpoint()
        if options.get("pairs_only"):
            if affected:
                self.result(job.sid,affected=affected)
            groups = self.counts(job.sid).get("visual",{}).get("groups",0)
        else:
            groups = self.result(job.sid)["counts"]["groups"]
        job.report(groups=groups)

    def group_rows(self, sid, scope, moment, ids):
        return self.rows(sid, moment if scope == "moment" else None,
                         ids if scope == "selected" else None)

    def edges(self, ids, threshold=FLOOR):
        result = {}
        values = sorted(ids)
        for start in range(0,len(values),500):
            batch = values[start:start+500]
            for row in self.c.rows(f"""SELECT left_id,right_id,score FROM similarity_pairs
                WHERE left_id IN ({','.join('?' for _ in batch)}) AND version=? AND score>=?""", (*batch,ALGORITHM,threshold)):
                if row["right_id"] in ids:
                    result[row["left_id"],row["right_id"]] = row["score"]
        return result

    def exact_members(self, rows):
        hashes = defaultdict(dict)
        # Protect possible companions even when metadata was insufficient to pair them.
        rows = list(rows)
        stems = self.companions(rows[0]["session_id"]) if rows else set()
        for row in rows:
            path = Path(row["path"])
            if row["moment_id"] and row["content_hash"] and not row["asset_id"] and (path.parent, path.stem.casefold()) not in stems:
                hashes[row["moment_id"],row["content_hash"]].setdefault(row["path"], row["id"])
        return [list(members.values()) for members in hashes.values() if len(members)>=2]

    def companions(self,sid=None):
        types = defaultdict(set)
        for row in self.c.rows("SELECT path FROM photos WHERE availability='present' AND (? IS NULL OR session_id=?)",(sid,sid)):
            path = Path(row["path"])
            kind = "raw" if path.suffix.lower() in RAW else "video" if path.suffix.lower() in VIDEO else "image"
            types[path.parent, path.stem.casefold()].add(kind)
        return {key for key, values in types.items() if "video" in values or {"raw", "image"} <= values}

    def describe(self, key, scope, kind, members, scores, rows, threshold, manual_id=None, manual_scores=None):
        ranked = sorted((rows[pid] for pid in members), key=rank)
        eligible = [p for p in ranked if p["ranking_score"] is not None and p["bad_status"] is not None]
        best = eligible[0] if eligible and (
            eligible[0]["bad_status"] != "bad" or all(p["bad_status"] == "bad" for p in ranked)) else None
        if best and all(p["bad_status"]=="bad" for p in ranked):
            best = min(eligible,key=lambda p:(len(p["bad_issues"]),rank(p)))
        rep = (best or ranked[0])["id"]
        if kind == "exact":
            known, total = [100.], 1
        else:
            total = len(members)*(len(members)-1)//2
            known = manual_scores if manual_id else [scores[(a,b)] for a,b in combinations(sorted(members), 2)]
        dates = [p["capture_time"] for p in ranked if p["capture_time"] is not None]
        quality = Counter(p["ai_status"] for p in ranked)
        return dict(id=manual_id or group_id(kind, members), scope_key=key, kind=kind, scope=scope,
                    threshold=threshold, algorithm=ALGORITHM, manual=bool(manual_id),
                    count=len(members), representative=rep, best=best["id"] if best else None,
                    all_bad=all(p["bad_status"]=="bad" for p in ranked), moment_id=ranked[0]["moment_id"],
                    bad=sum(p["bad_status"]=="bad" for p in ranked), ranked=[p["id"] for p in ranked],
                    provisional=any(p["analysis_status"] != "completed" or not p["embedding_ready"] for p in ranked),
                    minimum=min(known) if len(known)==total and known else None,
                    average=sum(known)/len(known) if known else None, maximum=max(known) if known else None,
                    start=min(dates) if dates else None, end=max(dates) if dates else None,
                    sharp=quality["sharp"], blurry=quality["blurry"]+quality["possible_blur"],
                    review=quality["review"], closed=sum(p["closed"] for p in ranked),
                    scores={pid: 100 if kind == "exact" or pid == rep else scores.get(tuple(sorted((rep,pid))))
                            for pid in members})

    def result(self, sid, scope="session", moment=None, ids=None, threshold=None, query="", request=None, persist=True, affected=None):
        key, ids = self.scope(sid, scope, moment, ids)
        if threshold is None:
            threshold = self.settings(sid)["threshold"]
        if not FLOOR <= threshold <= 100:
            raise ValueError("Invalid similarity threshold")
        def checkpoint():
            if request and self.requests.get(sid, request) != request:
                raise ValueError("Similarity request replaced")
        checkpoint()
        generation = self.ranking_generation
        if scope == "selected":
            canonical = self.result(sid,threshold=threshold,persist=False)
            wanted = set(ids)
            visual = [group for group in canonical["groups"] if wanted.intersection(group["ranked"])]
            exact = [group for group in canonical["exact"] if wanted.intersection(group["ranked"])]
            singles = [group for group in canonical["singletons"] if wanted.intersection(group["ranked"])]
            included = {pid for group in visual+exact+singles for pid in group["ranked"]}
            result = self.result_summary(visual,exact,singles,[p for p in canonical["photos"] if p["id"] in included])
            return canonical | result | {"matches": [p["id"] for p in canonical["photos"]
                if p["id"] in included and all(term in (p["path"]+" "+p["session_name"]).casefold()
                    for term in query.casefold().split())]}
        rows = {row["id"]:row for row in self.group_rows(sid, scope, moment, ids)
                if affected is None or row["moment_id"] in affected}
        revision = self.model_revision()
        for row in rows.values():
            row["embedding_ready"] = bool(revision != "missing" and row["model_revision"] == revision
                                          and row["version"] == VERSION and not row["error"])
        edges = {pair: score for pair,score in self.edges(
            {pid for pid,row in rows.items() if row["embedding_ready"]}, threshold=0).items()
            if rows[pair[0]]["moment_id"] and rows[pair[0]]["moment_id"] == rows[pair[1]]["moment_id"]}
        overrides = {row["photo_id"]:row["group_id"] for row in self.c.rows(
            "SELECT * FROM similarity_overrides WHERE scope_key=?", (f"session:{sid}",))
            if row["photo_id"] in rows and row["content_hash"] == rows[row["photo_id"]]["content_hash"]}
        manual = defaultdict(list)
        for pid, label in overrides.items():
            if label and rows[pid]["moment_id"]:
                manual[(label,rows[pid]["moment_id"])].append(pid)
        exact = [self.describe(key, scope, "exact", members, edges, rows, 100)
                 for members in self.exact_members(rows.values())]
        auto_edges = {pair:score for pair,score in edges.items() if not any(pid in overrides for pid in pair)}
        groups = [self.describe(key, scope, "visual", members, edges, rows, threshold)
                  for members in cluster(auto_edges, threshold, checkpoint)]
        for (label, mid), members in manual.items():
            if len(members) >= 2:
                known = [edges[pair] for pair in combinations(sorted(members),2) if pair in edges]
                groups.append(self.describe(key, scope, "visual", members, edges, rows, threshold,
                                            group_id(label+mid,members), known))
        checkpoint()
        partial_moments = {p["moment_id"] for p in rows.values() if not p["embedding_ready"]
                           or p["analysis_status"]!="completed"}
        for group in groups:
            group["provisional"] |= group["moment_id"] in partial_moments
        grouped = {pid for group in groups for pid in group["ranked"]}
        singles = [self.describe(key,scope,"visual",[pid],edges,rows,threshold)
                   for pid in sorted(rows.keys()-grouped)]
        for group in singles:
            group["kind"] = "singleton"
            group["provisional"] |= group["moment_id"] in partial_moments
        persisted = groups+exact+[group for group in singles if group["best"] and group["moment_id"]]
        if persist:
            with self.lock, self.c.write() as db:
                checkpoint()
                if generation != self.ranking_generation:
                    raise ValueError("Ranking settings changed. Refresh the groups.")
                available = {row[0]:(row[1],row[2]) for row in db.execute(
                    "SELECT p.id,p.content_hash,m.moment_id FROM photos p LEFT JOIN moment_members m ON m.photo_id=p.id WHERE availability='present' AND decode_status='ready' AND p.session_id=?", (sid,))}
                if any(pid not in available or available[pid] != (row["content_hash"],row["moment_id"]) for pid,row in rows.items()):
                    raise ValueError("Catalog changed during grouping. Refresh to try again.")
                if affected is None:
                    db.execute("DELETE FROM similarity_groups WHERE scope_key=?", (key,))
                else:
                    db.executemany("DELETE FROM similarity_groups WHERE scope_key=? AND moment_id=?",
                                   ((key,mid) for mid in affected))
                db.executemany("INSERT INTO similarity_groups VALUES(?,?,?,?,?)",
                               ((key,g["kind"],g["id"],dumped(g),g["moment_id"]) for g in persisted))
                db.executemany("INSERT INTO similarity_members VALUES(?,?,?,?)",
                               ((key,g["kind"],g["id"],pid) for g in persisted for pid in g["ranked"]
                                if pid in available and g["moment_id"]))
        terms = query.casefold().split()
        photos = [self.public(row) for row in rows.values()]
        matches = [row["id"] for row in rows.values() if all(term in self.search_text(row) for term in terms)]
        return self.result_summary(groups,exact,singles,photos) | dict(matches=matches,
                    pending=sum(not row["embedding_ready"] for row in rows.values()),
                    failed=[dict(id=row["id"], filename=row["filename"], error=row["error"])
                            for row in rows.values() if row["error"]],
                    model_available=revision != "missing")

    @staticmethod
    def result_summary(groups,exact,singles,photos):
        grouped = sum(g["count"] for g in groups)
        return dict(groups=groups, singletons=singles, exact=exact, photos=photos,
                    ungrouped=[g["ranked"][0] for g in singles],
                    counts=dict(groups=len(groups), grouped=grouped, ungrouped=len(singles),
                                redundant=sum(g["count"]-1 for g in groups), exact_groups=len(exact),
                                exact_photos=sum(g["count"] for g in exact)))

    @staticmethod
    def search_text(row):
        timestamp = read_json(row["timestamp_json"], {})
        return f"{row['filename']} {row['path']} {row['session_name']} {timestamp.get('original', '')}".casefold()

    @staticmethod
    def public(row):
        data = {k:row[k] for k in ("id","path","filename","session_id","session_name","moment_id","asset_id","size",
                                  "width","height","mtime","capture_time","domain","score","confidence","decode_status",
                                  "ai_status","manual_status","locked","availability","reasons","timestamp_source",
                                  "bad_status","bad_issues","analysis_status","ranking_score","ranking_signals","is_export_selected")}
        return data | {"error": row["error"]}

    def find(self, sid, pid, scope="session", moment=None, ids=None, threshold=90):
        _, ids = self.scope(sid, scope, moment, ids)
        if not FLOOR <= threshold <= 100:
            raise ValueError("Invalid similarity threshold")
        location = self.c.one("""SELECT m.moment_id FROM photos p JOIN moment_members m ON m.photo_id=p.id
            WHERE p.session_id=? AND p.id=? AND p.availability='present'""",(sid,pid))
        if not location:
            raise ValueError("The query photo is unavailable")
        rows = {row["id"]:row for row in self.rows(sid,location["moment_id"])}
        origin = rows.get(pid)
        if origin is None:
            raise ValueError("The query photo is unavailable")
        if origin["availability"] != "present" or origin["decode_status"] != "ready":
            raise ValueError("The query photo is unavailable")
        revision = self.model_revision()
        candidates = self.c.rows("""SELECT left_id,right_id,score FROM similarity_pairs
                                    WHERE version=? AND score>=? AND (left_id=? OR right_id=?)""",
                                 (ALGORITHM, threshold, pid, pid)) if origin["model_revision"] == revision and origin["version"] == VERSION else []
        scores = {key:r["score"] for r in candidates
                  if (key := r["right_id"] if r["left_id"] == pid else r["left_id"]) in rows
                  and rows[key]["model_revision"] == revision and rows[key]["version"] == VERSION}
        for members in self.exact_members([origin, *(row for row in rows.values() if row["id"] != pid)]):
            if pid in members:
                scores.update((member, 100) for member in members if member != pid)
        return [dict(photo=self.public(rows[member]), score=score) for member, score in
                sorted(scores.items(), key=lambda item:(-item[1],item[0])) if member in rows and member != pid]

    def remember_edit(self, db, sid, key):
        original = self.c.rows("SELECT photo_id,content_hash,group_id FROM similarity_overrides WHERE scope_key=?", (key,))
        db.execute("INSERT INTO undo_log(session_id,kind,payload) VALUES(?,'similarity',?)",
                   (sid,dumped(dict(key=key,rows=original))))
        db.execute("DELETE FROM undo_log WHERE session_id=? AND id NOT IN "
                   "(SELECT id FROM undo_log WHERE session_id=? ORDER BY id DESC LIMIT 100)", (sid,sid))

    def edit(self, sid, action, ids=None, scope="session", moment=None, scope_ids=None, groups=None, threshold=None):
        _, scope_ids = self.scope(sid, scope, moment, scope_ids)
        key = f"session:{sid}"
        if action == "restore":
            with self.c.write() as db:
                self.remember_edit(db,sid,key)
                db.execute("DELETE FROM similarity_overrides WHERE scope_key=?", (key,))
            return True
        rows = {row["id"]:row for row in self.group_rows(sid, scope, moment, scope_ids)}
        if scope == "selected":
            rows = {row["id"]: row for row in self.rows(sid)}
        current = self.result(sid, scope, moment, scope_ids, threshold, persist=False)
        members = {group["id"]:set(group["ranked"]) for group in current["groups"]}
        ids = set(ids or [])
        chosen = [members[group] for group in dict.fromkeys(groups or []) if group in members]
        if action == "merge" and len(chosen)>=2:
            changes = dict.fromkeys(set.union(*chosen), uid())
        elif action in {"split", "remove"} and len(chosen)==1 and ids and ids < chosen[0]:
            label = uid()
            changes = dict.fromkeys(chosen[0]-ids, label)
            changes.update(dict.fromkeys(ids, uid() if action=="split" and len(ids)>1 else None))
        else:
            raise ValueError("Choose two groups to merge or a subset of one group to split or remove")
        if len({rows[pid]["moment_id"] for pid in changes}) != 1:
            raise ValueError("Manual groups must belong to the same Moment")
        with self.c.write() as db:
            self.remember_edit(db,sid,key)
            db.executemany("INSERT OR REPLACE INTO similarity_overrides VALUES(?,?,?,?)",
                           ((key,pid,rows[pid]["content_hash"],label) for pid,label in changes.items()))
        return True

    def selection(self, sid, options, group_ids=None, action="best", top=1, pid=None, ids=None, validate=False):
        scope = options.get("scope", "session")
        result = self.result(sid, scope, options.get("moment"), options.get("ids"), options.get("threshold"), persist=False)
        photos = {p["id"]:p for p in result["photos"]}
        groups = result["exact"] if options.get("exact") else result["groups"]
        targets = [group for group in groups if group_ids is None or group["id"] in group_ids]
        if not 1 <= top <= 3 or action not in {"best", "blurry", "lower", "exact"}:
            raise ValueError("Invalid bulk selection action")
        candidates = list(dict.fromkeys(ids or []))
        if ids is None:
            if not pid:
                for group in targets:
                    best = photos[group["representative"]]
                    candidates.extend(p for p in group["ranked"][top:] if
                        (action != "blurry" or photos[p]["ai_status"] in {"blurry","possible_blur"}) and
                        (action != "lower" or (best["score"] is not None and photos[p]["score"] is not None and
                                             photos[p]["score"] < best["score"])))
            if pid and action != "exact":
                results = self.find(sid, pid, scope, options.get("moment"), options.get("ids"),
                                    options.get("threshold", 90))
                candidates.extend(r["photo"]["id"] for r in results if action != "blurry" or
                                  r["photo"]["ai_status"] in {"blurry","possible_blur"})
        # Protect catalog aliases as a single physical source and keep survivors
        # from both grouping dimensions and from the current time-based moments.
        all_photos = {p["id"]:p for p in self.c.rows("""SELECT p.id,p.path,p.device,p.inode,p.asset_id,p.session_id,
                 p.availability,p.size,p.mtime,s.root_path,m.moment_id,COALESCE(d.locked,0) locked,
                 COALESCE(d.manual_status,'none') manual_status FROM photos p JOIN sessions s ON s.id=p.session_id
                 LEFT JOIN moment_members m ON m.photo_id=p.id LEFT JOIN decisions d ON d.photo_id=p.id
                 WHERE p.availability='present'""")}
        aliases = Counter((p["device"],p["inode"]) for p in all_photos.values())
        companions = self.companions()
        protected = {g["representative"] for g in result["groups"]+result["exact"]}
        if pid:
            protected.add(pid)
        buckets = defaultdict(list)
        remaining = Counter()
        for g in result["groups"]+result["exact"]:
            label = ("group",g["kind"],g["id"])
            for member in g["ranked"]:
                buckets[member].append(label)
            remaining[label] = len(g["ranked"])
        for photo in all_photos.values():
            if photo["moment_id"]:
                label = ("moment",photo["moment_id"])
                remaining[label] += 1
                buckets[photo["id"]].append(label)
        chosen = []
        survivor_checks = set()
        for member in dict.fromkeys(candidates):
            p = all_photos.get(member)
            if not p or member not in photos or member in protected or p["manual_status"] == "kept" or p["locked"] or p["asset_id"]:
                continue
            path = Path(p["path"])
            if (path.parent, path.stem.casefold()) in companions or aliases[p["device"],p["inode"]] > 1:
                continue
            labels = buckets[member]
            if any(remaining[label] <= 1 for label in labels):
                continue
            if validate:
                self.c.validate_photo(p)
                suffix = path.suffix.lower()
                other_types = (FORMATS - RAW if suffix in RAW else RAW) | VIDEO
                if any(other.stem.casefold()==path.stem.casefold() and other.suffix.lower() in other_types
                       for other in path.parent.iterdir()):
                    continue
                survivor_checks.update(labels)
            chosen.append(member)
            remaining.subtract(labels)
        if ids is not None and set(chosen) != set(ids):
            raise ValueError("Similarity selection changed or contains a protected photo. Review the current groups.")
        if validate:
            needed = set(survivor_checks)
            excluded = set(chosen)
            for p in all_photos.values():
                if p["id"] in excluded or not needed.intersection(buckets[p["id"]]):
                    continue
                try:
                    self.c.validate_photo(p)
                except (OSError,ValueError):
                    continue
                needed.difference_update(buckets[p["id"]])
                if not needed:
                    break
            if needed:
                raise ValueError("A similarity group or moment has no verified surviving file. Rescan the folder.")
        return chosen
