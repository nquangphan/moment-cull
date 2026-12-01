"""Versioned local stdio worker. The host controls filesystem moves and model downloads."""
import argparse
import fcntl
import json
import os
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
os.environ.setdefault("DO_NOT_TRACK", "1")
os.environ.setdefault("KERAS_BACKEND", "torch")
os.environ.setdefault("OMP_NUM_THREADS", "2")

from engine.analysis import Analyzer
from engine.catalog import Catalog
from engine.export import Export, execute
from engine.file_actions import FileActions
from engine.jobs import Jobs
from engine.model_store import ModelStore
from engine.moments import Moments
from engine.similarity.service import Similarity

VERSION = 1
OUTPUT = threading.Lock()


def send(message):
    with OUTPUT:
        sys.stdout.write(json.dumps(dict(v=VERSION,**message),ensure_ascii=False,allow_nan=False)+"\n")
        sys.stdout.flush()


class Worker:
    def __init__(self,data,emit):
        self.catalog=Catalog(data)
        self.moments=Moments(self.catalog)
        self.models=ModelStore(data/"models")
        analyzer=Analyzer(self.models)
        self.similarity=Similarity(self.catalog,analyzer)
        self.files=FileActions(self.catalog,self.moments,self.similarity)
        self.files.recover_interrupted()
        self.jobs=Jobs(self.catalog,self.moments,analyzer,emit,self.similarity)
        self.export=Export(self.catalog)
        self.emit=emit
        self.write=threading.RLock()
        self.routes = {
          "create_session":("root:s name:s recursive:b?",self.catalog.create_session),
          "import_folder":("root:s name:s recursive:b? scan:b?",self.import_folder),
          "list_sessions":("",self.catalog.list_sessions),
          "rename_session":("sid:s name:s",self.catalog.rename_session),
          "remove_session":("sid:s",self.remove),
          "list_moments":("sid:s query:s?",self.moments.list),
          "list_photos":("sid:s moment:s? filter:s? query:s? sort:s? cursor:s? limit:i? confidence:n? reason:s? ids_only:b? hide_bad:b?",self.catalog.list_photos),
          "get_photo_detail":("pid:s",self.catalog.detail),
          "get_thumbnail":("pid:s full:b?",self.catalog.image),
          "start_scan":("sid:s ids:l?",lambda sid,ids=None:self.jobs.start(sid,"analysis",ids)),
          "pause_scan":("sid:s job_id:s",lambda sid,job_id:self.jobs.control(sid,job_id,"pause")),
          "resume_scan":("sid:s job_id:s",lambda sid,job_id:self.jobs.control(sid,job_id,"resume")),
          "cancel_scan":("sid:s job_id:s",lambda sid,job_id:self.jobs.control(sid,job_id,"cancel")),
          "list_jobs":("sid:s",self.jobs.list),
          "regroup":("sid:s gap:n? reset:b? smart:b? aesthetic:b? allow_create:b? allow_file:b?",self.regroup),
          "split_moment":("sid:s pid:s",lambda sid,pid:self.regroup_action(sid,self.moments.split,pid)),
          "merge_moments":("sid:s left:s right:s",lambda sid,left,right:self.regroup_action(sid,self.moments.merge,left,right)),
          "set_cover":("sid:s pid:s",self.moments.cover),
          "set_decisions":("sid:s ids:l status:s? locked:b?",self.moments.decisions),
          "select_candidates":("sid:s moment:s? confidence:n? reason:s?",self.moments.candidates),
          "compare_photos":("sid:s ids:l library:b?",self.compare),
          "similarity_counts":("sid:s",self.similarity.counts),
          "similarity_settings":("sid:s threshold:i? scope:s? moment:s? ids:l?",self.similarity.settings),
          "refresh_rankings":("sid:s request:s?",lambda sid,request=None:self.similarity.result(sid,request=request)["counts"]),
          "similarity_groups":("sid:s scope:s? moment:s? ids:l? threshold:i? query:s? request:s?",self.similarity.result),
          "similarity_find":("sid:s pid:s scope:s? moment:s? ids:l? threshold:i?",self.similarity.find),
          "similarity_scan":("sid:s scope:s? moment:s? ids:l? retry:b?",self.scan_similarity),
          "similarity_edit":("sid:s action:s ids:l? scope:s? moment:s? scope_ids:l? groups:l? threshold:i?",self.similarity.edit),
          "similarity_select":("sid:s options:o group_ids:l? action:s? top:i? pid:s?",self.similarity.selection),
          "selection_summary":("sid:s",self.selection_summary),
          "export_selection":("sid:s action:s moment:s? group:s? ids:l? top:i? allow_bad:b?",self.export_selection),
          "export_preview":("sid:s destination:s moment:s? group:s? companions:b? source_job:s?",self.export.preview),
          "export_start":("sid:s destination:s token:s moment:s? group:s? companions:b? source_job:s?",self.export.start),
          "export_history":("sid:s",self.export.list),
          "export_items":("sid:s job:s",self.export.items),
          "export_cancel":("sid:s job:s",self.export.cancel),
          "export_failed":("job:s error:s",self.export.failed),
          "preview_trash":("sid:s ids:l include_pairs:b? include_xmp:b? similarity:o?",self.files.preview),
          "trash_take":("token:s ack:b",self.files.take),
          "trash_complete":("operation:s entry:s success:b trash_path:s? error:s? restored_path:s? uncertain:b?",self.files.complete),
          "trash_restore":("operation:s entry:s name:s?",self.files.restore),
          "restore_complete":("operation:s entry:s success:b trash_path:s? error:s? restored_path:s? uncertain:b?",self.files.finish_restore),
          "trash_journal":("sid:s",self.files.journal),
          "trash_finalize":("sid:s operation:s?",self.finish_trash),
          "rescan":("sid:s ids:l? force:b? scan:b?",lambda sid,ids=None,force=False,scan=True:self.jobs.start(sid,"import",ids,scan,force)),
          "relink":("sid:s root:s",self.relink),
          "undo":("sid:s",lambda sid:self.regroup_action(sid,self.moments.undo)),
          "get_settings":("",self.catalog.settings),
          "update_settings":("values:o",self.update_settings),
          "list_models":("",self.models.list),
          "verify_models":("",lambda:self.models.list(True)),
          "clear_cache":("",lambda:self.catalog.trim_cache(True)),
        }
        self.read_only = {"list_sessions","list_moments","list_photos","get_photo_detail","get_thumbnail",
                          "similarity_groups","refresh_rankings","similarity_find","similarity_select","similarity_counts","list_jobs","select_candidates","compare_photos","trash_journal","selection_summary","export_history","export_items","export_preview","get_settings","list_models","verify_models"}

    def import_folder(self,root,name,recursive=True,scan=True):
        session=self.catalog.create_session(root,name,recursive)
        return dict(session=session,job=self.jobs.start(session["id"],"import",scan=scan))

    def remove(self,sid):
        with self.jobs.lock:
            if any(row["status"]=="running" for row in self.export.list(sid)):
                raise ValueError("Cancel the active export before removing this session")
            if sid in self.jobs.active:
                raise ValueError("Cancel the active job before removing this session")
            return self.catalog.remove_session(sid)

    def relink(self,sid,root):
        with self.jobs.lock:
            if sid in self.jobs.active:
                raise ValueError("Cancel the active job before relinking this session")
            return self.files.relink(sid,root)

    def regroup_action(self,sid,action,*args,pair=True):
        with self.jobs.lock:
            if sid in self.jobs.active:
                raise ValueError("Finish or cancel the session scan before changing Moment boundaries")
            result = action(sid,*args)
            if pair and result and len(self.jobs.active)<2 and self.catalog.one("""SELECT f.photo_id FROM similarity_features f
                    JOIN photos p ON p.id=f.photo_id WHERE p.session_id=? AND f.embedding IS NOT NULL LIMIT 1""",(sid,)):
                self.jobs.start(sid,"similarity_pairs",options={"pairs_only": True})
            return result

    def regroup(self,sid,gap=None,reset=False,**config):
        return self.regroup_action(sid,self.moments.update,gap,reset,config,pair=not {"allow_create","allow_file"} & config.keys())

    def update_settings(self,values):
        prefs = self.catalog.update_settings(values)
        if {"criteria","ranking_weights","prefer_smile"} & values.keys():
            self.similarity.invalidate_rankings()
        return prefs

    def selection_summary(self,sid):
        self.catalog.session(sid)
        return [r["id"] for r in self.catalog.rows(
            "SELECT id FROM photos WHERE session_id=? AND is_export_selected=1 AND availability!='trashed'",(sid,))]

    def export_selection(self,sid,action,moment=None,group=None,ids=None,top=1,allow_bad=False):
        self.catalog.session(sid)
        if action not in {"toggle","best","top","good","remove_bad","clear"} or not 1<=top<=100:
            raise ValueError("Invalid selection action")
        if action == "toggle":
            targets, value = ids or [], None
        elif action == "clear" and not group:
            targets = [r["id"] for r in self.catalog.rows("""SELECT p.id FROM photos p
                LEFT JOIN moment_members m ON m.photo_id=p.id
                WHERE p.session_id=? AND (? IS NULL OR m.moment_id=?)""",(sid,moment,moment))]
            value = 0
        else:
            groups = self.similarity.result(sid,"moment" if moment else "session",moment,persist=False)
            photos = {p["id"]:p for p in groups["photos"]}
            targets = []
            for bucket in groups["groups"]+groups["singletons"]:
                if group and bucket["id"]!=group:
                    continue
                if action=="clear":
                    targets.extend(bucket["ranked"])
                elif action in {"good","remove_bad"}:
                    targets.extend(pid for pid in bucket["ranked"] if photos[pid]["bad_status"]==(
                        "good" if action=="good" else "bad"))
                elif bucket["best"] and (not bucket["all_bad"] or allow_bad):
                    eligible = [pid for pid in bucket["ranked"] if photos[pid]["ranking_score"] is not None
                                and photos[pid]["bad_status"] in ({"bad"} if bucket["all_bad"] else {"good","review"})]
                    eligible = [bucket["best"],*(pid for pid in eligible if pid!=bucket["best"])]
                    targets.extend(eligible[:top if action=="top" else 1])
            value = int(action not in {"clear","remove_bad"})
        with self.catalog.write() as db:
            if value is None:
                db.executemany("""UPDATE photos SET is_export_selected=1-is_export_selected
                    WHERE session_id=? AND id=? AND availability!='trashed'""",((sid,pid) for pid in set(targets)))
            else:
                db.executemany("UPDATE photos SET is_export_selected=? WHERE session_id=? AND id=?",
                               ((value,sid,pid) for pid in set(targets)))
        return self.selection_summary(sid)


    def finish_trash(self,sid,operation=None):
        sessions = {sid}
        if operation:
            sessions.update(row["session_id"] for row in self.catalog.rows(
                "SELECT DISTINCT p.session_id FROM trash_journal j JOIN photos p ON p.id=j.photo_id WHERE j.operation_id=?",
                (operation,)))
        for session in sessions:
            self.moments.rebuild(session)
        return len(sessions)

    def scan_similarity(self,sid,scope="session",moment=None,ids=None,retry=False):
        self.similarity.scope(sid,scope,moment,ids)
        return self.jobs.start(sid,"similarity_features",options=dict(scope=scope,moment=moment if scope=="moment" else None,
                                                                     ids=ids if scope=="selected" else None,retry=retry))

    def compare(self,sid,ids,library=False):
        if not 2<=len(set(ids))==len(ids)<=4:
            raise ValueError("Choose two to four distinct photos")
        photos=[self.catalog.detail(pid) for pid in ids]
        if any(p["session_id"]!=sid or p["availability"]!="present" for p in photos):
            raise ValueError("Comparison must use available photos from the same session")
        return photos

    def call(self,op,args):
        if op not in self.routes or not isinstance(args,dict):
            raise ValueError("Unknown command or invalid arguments")
        spec,handler=self.routes[op]
        schema=dict(entry.split(":") for entry in spec.split())
        if set(args)-set(schema):
            raise ValueError("Unsupported request fields")
        for key,field in schema.items():
            if key not in args or args[key] is None:
                if not field.endswith("?"):
                    raise ValueError(f"Missing {key}")
                args.pop(key,None)
                continue
            value=args[key]
            tag=field[0]
            types={"s":(str,),"i":(int,),"n":(int,float),"b":(bool,),"o":(dict,),"l":(list,)}
            if type(value) not in types[tag]:
                raise ValueError(f"Invalid {key} type")
            if tag=="s" and (len(value)>8192 or "\0" in value):
                raise ValueError(f"Invalid {key}")
            if tag=="l" and (len(value)>100000 or any(type(x) is not str or len(x)>64 for x in value)):
                raise ValueError(f"Invalid {key}")
        if op in self.read_only:
            return handler(**args)
        with self.write:
            return handler(**args)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--data",type=Path,required=True)
    parser.add_argument("--install")
    parser.add_argument("--export")
    parser.add_argument("--destination")
    options=parser.parse_args()
    if options.export:
        execute(options.data/"catalog.sqlite3",options.export,options.destination)
        return
    if options.install:
        store=ModelStore(options.data/"models")
        name=options.install
        store.install(name,lambda done,total:send(dict(event="scan_progress",data=dict(stage="model",model=name,done=done,total=total))),lambda:None)
        return
    options.data.mkdir(parents=True,exist_ok=True)
    lock=(options.data/".engine.lock").open("a")
    try:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:
        print("This catalog is already open in another MomentCull instance",file=sys.stderr)
        return
    worker=Worker(options.data,lambda event,data:send(dict(event=event,data=data)))
    def response(message):
        try:
            result=worker.call(message["op"],message["args"])
            send(dict(id=message["id"],ok=True,result=result))
        except Exception as exc:
            send(dict(id=message["id"],ok=False,error=str(exc)))
    print('{"v":1,"event":"engine_ready","data":{}}',flush=True)
    gate=threading.Semaphore(24)
    with ThreadPoolExecutor(max_workers=6) as pool, ThreadPoolExecutor(max_workers=2) as similarity_pool:
        for line in sys.stdin:
            try:
                message=json.loads(line)
                if message.get("v")!=VERSION or type(message.get("id")) is not int:
                    raise ValueError("Invalid protocol envelope")
                if message.get("op")=="get_thumbnail":
                    gate.acquire()
                    future=pool.submit(response,message)
                    future.add_done_callback(lambda _:gate.release())
                elif message.get("op") in {"similarity_groups","refresh_rankings","similarity_find","similarity_select"}:
                    if message.get("op") in {"similarity_groups","refresh_rankings"} and isinstance(message.get("args"),dict):
                        args = message["args"]
                        if type(args.get("sid")) is str and type(args.get("request")) is str:
                            worker.similarity.requests[args["sid"]] = args["request"]
                    similarity_pool.submit(response,message)
                else:
                    # Mutations preserve the order of messages from the host.
                    response(message)
            except Exception as exc:
                send(dict(id=None,ok=False,error=str(exc)))


if __name__ == "__main__":
    main()
