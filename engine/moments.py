from collections import defaultdict

from engine.catalog import POSSIBLE_BLUR, REJECT_CENTER, dumped, now, photo_search, read_json
from engine.similarity import related


class Moments:
    def __init__(self, catalog):
        self.c = catalog

    def rebuild(self, sid):
        from engine.grouping import group
        with self.c.write() as db:
            session = self.c.session(sid)
            config = session["config"]
            prefs = self.c.settings()
            ordered = self.c.rows("""
              SELECT p.id,p.capture_time,p.domain,a.embedding_ref embedding,a.score,a.quality,a.aesthetic,
                  a.reason_codes,a.phash,a.context_delta,p.availability,COALESCE(d.manual_status,'none') manual_status
              FROM photos p LEFT JOIN ai_results a ON a.photo_id=p.id
              LEFT JOIN decisions d ON d.photo_id=p.id
              WHERE p.session_id=? AND p.availability!='trashed' AND p.decode_status='ready'
              ORDER BY COALESCE(p.domain,'z'),p.capture_time,p.filename,p.id
            """, (sid,))
            groups = group(ordered, session["grouping_gap"], config["cuts"], config["joins"], config["smart"])
            rows, members, context = [], [], []
            for members_list in groups:
                first, last = members_list[0], members_list[-1]
                available = {row["id"] for row in members_list if row["availability"]=="present"}
                manual = next((pid for pid in reversed(config["covers"]) if pid in available), None)
                for index,photo in enumerate(members_list):
                    if not photo["embedding"] or photo["score"] is None:
                        continue
                    neighbors = [next_photo["score"] for next_photo in members_list[max(0,index-5):index+6]
                                 if photo["id"] != next_photo["id"] and next_photo["score"] is not None
                                 and related(photo,next_photo)]
                    delta = max(-5,min(5,(photo["score"]-max(neighbors))*.35)) if neighbors else 0
                    photo["relative"] = delta
                    if delta != photo["context_delta"]:
                        context.append((delta,photo["id"]))
                def rank(photo):
                    score=photo["score"] if photo["score"] is not None else -1
                    reasons=read_json(photo["reason_codes"],[])
                    aesthetic=(photo["aesthetic"] or 0)*1.2 if config["aesthetic"] else 0
                    quality=(photo["quality"] or 0)*.6
                    return (photo["availability"]=="present",photo["manual_status"]!="rejected", photo["manual_status"]=="kept",
                            score+photo.get("relative",0)+quality+aesthetic-14*("eyes_closed" in reasons))
                best = manual or max(members_list,key=rank)["id"]
                mid = first["id"]
                rows.append((mid,sid,first["capture_time"],last["capture_time"],first["domain"],best,int(bool(manual))))
                members.extend((mid,p["id"],i) for i,p in enumerate(members_list))
            db.executemany("UPDATE ai_results SET context_delta=? WHERE photo_id=?",context)
            old = dict(db.execute("SELECT mm.photo_id,mm.moment_id FROM moment_members mm JOIN moments m ON m.id=mm.moment_id WHERE m.session_id=?", (sid,)))
            new = {pid:mid for mid,pid,_ in members}
            changed = {pid for pid in old.keys() | new.keys() if old.get(pid)!=new.get(pid)}
            affected = {mid for pid in changed for mid in (old.get(pid),new.get(pid)) if mid}
            db.executemany("DELETE FROM similarity_groups WHERE moment_id=?", ((mid,) for mid in affected))
            db.executemany("DELETE FROM similarity_index_state WHERE scope_key=?", ((f"moment:{sid}:{mid}",) for mid in affected))
            db.execute("DELETE FROM moments WHERE session_id=?",(sid,))
            db.executemany("INSERT INTO moments VALUES(?,?,?,?,?,?,?)",rows)
            db.executemany("INSERT INTO moment_members VALUES(?,?,?)",members)
            db.executemany("""DELETE FROM similarity_pairs WHERE (left_id=? OR right_id=?) AND NOT EXISTS
                (SELECT 1 FROM moment_members a JOIN moment_members b USING(moment_id)
                 WHERE a.photo_id=left_id AND b.photo_id=right_id)""", ((pid,pid) for pid in changed))
        return len(rows)

    def list(self, sid, query=""):
        sensitivity=self.c.settings()["sensitivity"]
        sql,args=self.c._query(sid,sensitivity)
        counts=self.c.rows(sql+f"""
          SELECT moment_id,COUNT(*) count,COUNT(*) FILTER (WHERE {POSSIBLE_BLUR}) blurry,SUM(ai_status='review') review,
                 SUM(manual_status='rejected') rejected,SUM(manual_status='kept') kept
          FROM listing WHERE availability!='trashed' AND moment_id IS NOT NULL GROUP BY moment_id
        """,args)
        counts = {row["moment_id"]:row for row in counts}
        search, search_args = photo_search(query)
        matches = None
        if query.strip():
            matches = {row["moment_id"] for row in self.c.rows(
                sql+f" SELECT DISTINCT moment_id FROM listing WHERE availability!='trashed' AND {search}",
                (*args,*search_args))}
        tabs = self.c.one(sql+f"""
          SELECT COUNT(*) photos,COUNT(*) FILTER (WHERE moment_id IS NOT NULL) grouped_photos,
                 COUNT(*) FILTER (WHERE {POSSIBLE_BLUR}) blurry,
                 COUNT(*) FILTER (WHERE ai_status='review') review,
                 COUNT(*) FILTER (WHERE manual_status='rejected') rejected,
                 COUNT(*) FILTER (WHERE {REJECT_CENTER}) reject_center,
                 COUNT(*) FILTER (WHERE ai_status='error') errors
          FROM listing WHERE availability!='trashed' AND {search}
        """,(*args,*search_args))
        items=[m|counts.get(m["id"],{}) for m in self.c.rows("""
          SELECT m.*,p.filename cover_name,p.mtime cover_mtime,p.timestamp_source FROM moments m
          LEFT JOIN photos p ON p.id=m.cover_photo_id WHERE m.session_id=?
          ORDER BY COALESCE(m.domain,'z'),m.start_time,m.id
        """,(sid,)) if matches is None or m["id"] in matches]
        prefs = dumped(self.c.settings())
        progress = self.c.rows(sql+""" SELECT moment_id, SUM(is_export_selected) selected,
             COUNT(*) FILTER(WHERE bad_signals IS NOT NULL) analyzed,
             COUNT(*) FILTER(WHERE json_extract(cull_verdict(bad_signals,?,adjacent_open,metadata_json,state,decode_status),'$[0]')='bad') bad
             FROM listing WHERE availability='present' GROUP BY moment_id""",(*args,prefs))
        summaries = {r["moment_id"]:r for r in progress}
        grouped = {r["moment_id"]:r["n"] for r in self.c.rows(
            "SELECT moment_id,COUNT(*) n FROM similarity_groups WHERE scope_key=? AND kind='visual' GROUP BY moment_id",
            (f"session:{sid}",))}
        for item in items:
            item.update(summaries.get(item["id"],{}), similarity_groups=grouped.get(item["id"],0))
        tabs["bad"] = sum(r["bad"] for r in progress)
        cameras = self.c.one("""SELECT COUNT(DISTINCT camera) cameras,COUNT(DISTINCT domain) domains
                                 FROM photos WHERE session_id=? AND capture_time IS NOT NULL""",(sid,))
        stats = self.c.one("""SELECT COUNT(*) photos,SUM(decode_status='error') errors,SUM(availability='missing') missing,
                              SUM(availability='trashed') trashed FROM photos WHERE session_id=?""",(sid,))
        return dict(items=items, stats=stats, tabs=tabs, clock_warning=cameras["cameras"]>1 or cameras["domains"]>1)

    def update(self, sid, gap=None, reset=False, config_values=None, remember=True):
        with self.c.write() as db:
            session=self.c.session(sid)
            cfg=session["config"]
            if remember:
                self.remember(db, sid, "group", dict(gap=session["grouping_gap"],config=cfg))
            gap = session["grouping_gap"] if gap is None else gap
            if type(gap) not in (int,float) or not .5<=gap<=60:
                raise ValueError("Moment gap must be 0.5–60 seconds")
            if reset:
                cfg |= dict(joins=[],cuts=[],covers=[])
            if config_values:
                cfg |= config_values
            db.execute("UPDATE sessions SET grouping_gap=?,settings_json=? WHERE id=?",(gap,dumped(cfg),sid))
        return self.rebuild(sid)

    def remember(self,db,sid,kind,payload):
        db.execute("INSERT INTO undo_log(session_id,kind,payload) VALUES(?,?,?)",(sid,kind,dumped(payload)))
        db.execute("DELETE FROM undo_log WHERE session_id=? AND id NOT IN (SELECT id FROM undo_log WHERE session_id=? ORDER BY id DESC LIMIT 75)",(sid,sid))

    def split(self, sid, pid):
        row=self.c.one("""SELECT m.ordinal FROM moment_members m JOIN photos p ON p.id=m.photo_id
                          WHERE p.session_id=? AND p.id=?""",(sid,pid))
        if not row or row["ordinal"]==0:
            raise ValueError("Select a photo after the first photo in the moment")
        cfg=self.c.session(sid)["config"]
        return self.update(sid,config_values=dict(cuts=list(dict.fromkeys(cfg["cuts"]+[pid])),
                                                  joins=[edge for edge in cfg["joins"] if edge[1]!=pid]))

    def merge(self,sid,left,right):
        moments=self.list(sid)["items"]
        pairs={(a["id"],b["id"]):(a,b) for a,b in zip(moments,moments[1:])}
        pair=pairs.get((left,right)) or pairs.get((right,left))
        if not pair or pair[0]["domain"]!=pair[1]["domain"]:
            raise ValueError("Select adjacent moments in the same timestamp domain")
        a,b=pair
        tail=self.c.one("SELECT photo_id FROM moment_members WHERE moment_id=? ORDER BY ordinal DESC LIMIT 1",(a["id"],))
        cfg=self.c.session(sid)["config"]
        return self.update(sid,config_values=dict(cuts=[pid for pid in cfg["cuts"] if pid!=b["id"]],
                                                  joins=cfg["joins"]+[[tail["photo_id"],b["id"]]]))

    def cover(self,sid,pid):
        row=self.c.one("""SELECT m.moment_id FROM moment_members m JOIN photos p ON p.id=m.photo_id
                          WHERE p.session_id=? AND p.availability='present' AND p.id=?""",(sid,pid))
        if not row:
            raise ValueError("Choose an available photo in this moment")
        cfg=self.c.session(sid)["config"]
        return self.update(sid,config_values=dict(covers=[x for x in cfg["covers"] if x!=pid]+[pid]))

    def decisions(self,sid,ids,status=None,locked=None):
        if status not in (None,"none","kept","rejected") or (locked is not None and type(locked) is not bool):
            raise ValueError("Invalid decision")
        with self.c.write() as db:
            rows=self.c.rows("""SELECT p.id,d.manual_status,d.locked FROM photos p LEFT JOIN decisions d ON d.photo_id=p.id
                               WHERE p.session_id=? AND p.availability='present' AND p.id IN (SELECT value FROM json_each(?))""",
                            (sid,dumped(ids)))
            if len(set(ids))!=len(rows):
                raise ValueError("Selection includes an unavailable or unrelated photo")
            if status=="rejected" and any(row["locked"] for row in rows):
                raise ValueError("Unlock selected photos before rejecting them")
            self.remember(db,sid,"decisions",rows)
            db.executemany("INSERT OR REPLACE INTO decisions VALUES(?,?,?,?)",
                           ((row["id"],status if status is not None else row["manual_status"] or "none",
                             int(locked) if locked is not None else row["locked"] or 0,now()) for row in rows))
        self.rebuild(sid)
        return len(rows)

    def undo(self,sid):
        with self.c.write() as db:
            row=self.c.one("SELECT * FROM undo_log WHERE session_id=? ORDER BY id DESC LIMIT 1",(sid,))
            if not row:
                return False
            payload=read_json(row["payload"])
            if row["kind"]=="group":
                db.execute("UPDATE sessions SET grouping_gap=?,settings_json=? WHERE id=?",
                           (payload["gap"],dumped(payload["config"]),sid))
            elif row["kind"]=="similarity":
                key=payload["key"]
                db.execute("DELETE FROM similarity_overrides WHERE scope_key=?", (key,))
                db.executemany("""INSERT INTO similarity_overrides
                               SELECT ?,?,?,? WHERE EXISTS(SELECT 1 FROM photos WHERE id=? AND content_hash=?)""",
                               ((key,entry["photo_id"],entry["content_hash"],entry["group_id"],
                                 entry["photo_id"],entry["content_hash"]) for entry in payload["rows"]))
            elif row["kind"]=="decisions":
                for decision in payload:
                    if decision["manual_status"] is None:
                        db.execute("DELETE FROM decisions WHERE photo_id=?",(decision["id"],))
                    else:
                        db.execute("INSERT OR REPLACE INTO decisions VALUES(?,?,?,?)",
                                   (decision["id"],decision["manual_status"],decision["locked"],now()))
            db.execute("DELETE FROM undo_log WHERE id=?",(row["id"],))
        self.rebuild(sid)
        return True

    def candidates(self,sid,moment=None,confidence=0,reason=""):
        sql,args=self.c._query(sid,self.c.settings()["sensitivity"])
        items=self.c.rows(sql+"""
          SELECT l.id,l.moment_id,m.cover_photo_id FROM listing l JOIN moments m ON m.id=l.moment_id
          WHERE l.availability='present' AND l.ai_status='blurry' AND l.locked=0
            AND l.manual_status!='kept' AND l.id!=m.cover_photo_id
            AND EXISTS(SELECT 1 FROM moment_members mm JOIN photos p ON p.id=mm.photo_id
                       WHERE mm.moment_id=m.id AND p.id!=l.id AND p.availability='present')
            AND (? IS NULL OR l.moment_id=?) AND l.confidence>=?
            AND (?='' OR EXISTS(SELECT 1 FROM json_each(l.reason_codes) WHERE value=?))
          ORDER BY l.moment_id,l.ordinal
        """,(*args,moment,moment,confidence,reason,reason))
        covers={}
        for row in items:
            mid=row["moment_id"]
            if mid not in covers:
                try:
                    self.c.validate_photo(self.c.photo(row["cover_photo_id"]))
                    covers[mid]=True
                except (OSError,ValueError):
                    covers[mid]=False
        return [row["id"] for row in items if covers[row["moment_id"]]]
