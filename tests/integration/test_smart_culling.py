import hashlib
import shutil
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image, ImageDraw, ImageFilter, ImageOps

from conftest import FIXTURES, wait_job
from engine.culling import DEFAULTS, CRITERIA, ranking, verdict
from engine.export import execute
from engine.worker import Worker


def test_bad_verdict_and_null_weight():
    raw = dict(signals=dict.fromkeys(CRITERIA),face_ready=True,ambiguous=False,eye_uncertain=False)
    assert verdict(None,DEFAULTS)==(None,[])
    raw["signals"]["global_defocus"] = dict(score=20,confidence=.87)
    assert verdict(raw,DEFAULTS)==("good",[])
    raw["signals"]["eyes_closed"] = dict(score=95,confidence=.69)
    assert verdict(raw,DEFAULTS)[0]=="review"  # A single closed-eye frame could be intentional.
    assert verdict(raw,DEFAULTS,adjacent_open=True)[0]=="bad"
    assert verdict(raw,DEFAULTS | dict(criteria=CRITERIA | {"eyes_closed":None}),adjacent_open=True)[0]=="good"
    score,used=ranking(dict(features={"eyes":{"score":80}},bad_data={"smile":100},aesthetic=None),DEFAULTS)
    assert score==87.5 and used=={"eyes":80,"smile":100}
    assert ranking(dict(features={},bad_data={},aesthetic=None),DEFAULTS)==(None,{})


def test_selection_scope_best_and_changed_preferences(model_worker,library):
    worker = model_worker
    sid = worker.call("import_folder",dict(root=str(library),name="Rank and select",scan=True))["session"]["id"]
    wait_job(worker,sid)
    rows = worker.call("list_photos",dict(sid=sid))["items"]
    assert all(row["ranking_score"] is not None for row in rows)
    assert all(row["analysis_status"]=="completed" for row in rows)
    groups = worker.call("similarity_groups",dict(sid=sid))
    assert len(groups["groups"])==2
    first,second = groups["groups"]
    targets = worker.call("export_selection",dict(sid=sid,action="best",moment=first["moment_id"]))
    assert targets==[first["best"]]
    other = next(pid for pid in first["ranked"] if pid != first["best"])
    worker.call("export_selection",dict(sid=sid,ids=[other],action="toggle"))
    selected=worker.call("export_selection",dict(sid=sid,action="best"))
    assert set(selected)=={first["best"],second["best"],other}
    cache=worker.catalog.rows("SELECT * FROM ai_results ORDER BY photo_id")
    worker.call("update_settings",dict(values={"prefer_smile":False}))
    worker.call("similarity_groups",dict(sid=sid,threshold=100))
    assert cache==worker.catalog.rows("SELECT * FROM ai_results ORDER BY photo_id")
    reopened=Worker(worker.catalog.data,lambda *_:None)
    assert set(reopened.call("selection_summary",dict(sid=sid)))==set(selected)
    retained=reopened.call("export_selection",dict(sid=sid,action="clear",moment=first["moment_id"]))
    assert retained==[second["best"]]
    extra = library/"new.jpg"
    Image.open(library/"portrait-0.jpg").filter(ImageFilter.GaussianBlur(8)).save(extra)
    worker.call("rescan",dict(sid=sid))
    wait_job(worker,sid)
    assert worker.catalog.one("SELECT COUNT(*) n FROM ai_results")["n"]==5
    assert worker.call("selection_summary",dict(sid=sid))==retained


def test_export_originals_collisions_dedup_and_retry(worker,library,tmp_path):
    root = library.resolve()
    duplicate=root/"sub"
    duplicate.mkdir()
    shutil.copyfile(root/"portrait-1.jpg",duplicate/"portrait-0.jpg")
    sid=worker.call("import_folder",dict(root=str(root),name="Export",scan=False))["session"]["id"]
    wait_job(worker,sid)
    destination=root/"Selected_Photos"
    destination.mkdir()
    original=destination/"portrait-0.jpg"
    original.write_bytes(b"existing")
    aliases=destination/"other-name.jpg"
    shutil.copyfile(root/"portrait-2.jpg",aliases)
    rows=worker.call("list_photos",dict(sid=sid))["items"]
    worker.call("export_selection",dict(sid=sid,action="toggle",ids=[p["id"] for p in rows]))
    missing=root/"portrait-3.jpg"
    hidden=root/"temporary-missing.jpg"
    missing.rename(hidden)
    opts=dict(sid=sid,destination=str(destination))
    plan=worker.call("export_preview",dict(opts))
    assert plan["count"]==5 and plan["bytes"]>0
    job=worker.call("export_start",dict(opts,token=plan["token"]))
    execute(worker.catalog.data/"catalog.sqlite3",job,str(destination))
    result=worker.call("export_history",dict(sid=sid))[0]
    assert (result["copied"],result["skipped"],result["failed"])==(2,2,1)
    assert original.read_bytes()==b"existing"
    reports=worker.call("export_items",dict(sid=sid,job=job))
    for item in reports:
        if item["destination"]:
            source,end=map(Path,(item["source"],item["destination"]))
            assert hashlib.sha256(end.read_bytes()).digest()==hashlib.sha256(source.read_bytes()).digest()
            assert Image.open(end).getexif()==Image.open(source).getexif()
    hidden.rename(missing)
    retry=dict(opts,source_job=job)
    plan=worker.call("export_preview",dict(retry))
    assert plan["count"]==1
    job=worker.call("export_start",dict(retry,token=plan["token"]))
    execute(worker.catalog.data/"catalog.sqlite3",job,str(destination))
    assert worker.call("export_history",dict(sid=sid))[0]["copied"]==1
    assert len(worker.call("selection_summary",dict(sid=sid)))==5
    worker.call("rescan",dict(sid=sid,scan=False))
    wait_job(worker,sid)
    assert len(worker.call("list_photos",dict(sid=sid))["items"])==5
    plan=worker.call("export_preview",dict(opts))
    job=worker.call("export_start",dict(opts,token=plan["token"]))
    execute(worker.catalog.data/"catalog.sqlite3",job,str(destination))
    assert worker.call("export_history",dict(sid=sid))[0]["skipped"]==5
    assert not list(destination.glob(".momentcull-*"))


def test_export_disk_full_cancel_and_plan_race(worker,library,tmp_path,monkeypatch):
    sid=worker.call("import_folder",dict(root=str(library),name="Export",scan=False))["session"]["id"]
    wait_job(worker,sid)
    ids=[p["id"] for p in worker.call("list_photos",dict(sid=sid))["items"]]
    worker.call("export_selection",dict(sid=sid,action="toggle",ids=ids))
    destination=tmp_path/"destination"
    destination.mkdir()
    args=dict(sid=sid,destination=str(destination))
    plan=worker.call("export_preview",dict(args))
    worker.call("export_selection",dict(sid=sid,action="toggle",ids=ids[:1]))
    with pytest.raises(ValueError,match="Selection changed"):
        worker.call("export_start",dict(args,token=plan["token"]))
    plan=worker.call("export_preview",dict(args))
    job=worker.call("export_start",dict(args,token=plan["token"]))
    with monkeypatch.context() as mock:
        mock.setattr(shutil,"disk_usage",lambda *_:SimpleNamespace(free=1))
        execute(worker.catalog.data/"catalog.sqlite3",job,str(destination))
    assert all("space" in p["error"] for p in worker.call("export_items",dict(sid=sid,job=job)))
    plan=worker.call("export_preview",dict(args))
    job=worker.call("export_start",dict(args,token=plan["token"]))
    assert worker.call("export_cancel",dict(sid=sid,job=job))
    execute(worker.catalog.data/"catalog.sqlite3",job,str(destination))
    assert worker.call("export_history",dict(sid=sid))[0]["status"]=="cancelled"
    assert not list(destination.iterdir())


def test_corrupt_missing_models_and_distinct_analysis_states(worker,library):
    (library/"corrupted.jpg").write_bytes(b"not an image")
    sid=worker.call("import_folder",dict(root=str(library),name="Status",scan=True))["session"]["id"]
    wait_job(worker,sid)
    rows=worker.call("list_photos",dict(sid=sid))["items"]
    corrupt=next(p for p in rows if p["filename"]=="corrupted.jpg")
    assert corrupt["analysis_status"]=="failed" and corrupt["bad_status"] is None
    assert all(p["analysis_status"]=="pending" and p["bad_status"]=="review" for p in rows if p!=corrupt)
    assert not worker.call("similarity_groups",dict(sid=sid))["groups"]


def test_v3_upgrade_preserves_same_moment_cache_and_cleans_cross_pairs(tmp_path):
    import sqlite3
    from engine.database import Database

    path=tmp_path/"catalog.sqlite3"
    db=sqlite3.connect(path)
    migrations=Path("engine/database")
    for name in ("001_initial.sql","002_file_and_context.sql","003_similarity.sql"):
        db.executescript((migrations/name).read_text())
    db.execute("INSERT INTO sessions VALUES('session','Existing','/fixture','date',3,'{}')")
    db.executemany("INSERT INTO photos(id,session_id,path,filename,decode_status) VALUES(?,'session',?,?,'ready')",
                   [(pid,f"/fixture/{pid}.jpg",pid+".jpg") for pid in "abc"])
    db.executemany("INSERT INTO moments VALUES(?,'session',?,?, 'utc',?,0)",[("a",1,2,"a"),("c",5,5,"c")])
    db.executemany("INSERT INTO moment_members VALUES(?,?,?)",[("a","a",0),("a","b",1),("c","c",0)])
    db.execute("INSERT INTO decisions VALUES('a','kept',1,'date')")
    db.execute("INSERT INTO similarity_settings VALUES('session',92,'library',NULL,NULL)")
    db.executemany("INSERT INTO similarity_features VALUES(?,'hash','visual-1','verified',NULL,NULL,NULL,NULL,NULL,NULL)",
                   [(pid,) for pid in "abc"])
    db.executemany("INSERT INTO similarity_pairs VALUES(?,?,'legacy',95,'{}')",[("a","b"),("a","c")])
    db.commit()
    db.close()
    catalog=Database(tmp_path)
    assert catalog.rows("SELECT left_id,right_id FROM similarity_pairs")==[{"left_id":"a","right_id":"b"}]
    assert catalog.one("SELECT threshold,scope FROM similarity_settings")=={"threshold":92,"scope":"session"}
    assert catalog.one("SELECT manual_status,locked FROM decisions")=={"manual_status":"kept","locked":1}
    assert catalog.one("SELECT COUNT(*) n FROM similarity_features")=={"n":3}
    assert not catalog.rows("PRAGMA foreign_key_check")
    with sqlite3.connect(tmp_path/"catalog-before-v4-v3.sqlite3") as backup:
        assert backup.execute("PRAGMA user_version").fetchone()==(3,)
        assert backup.execute("SELECT COUNT(*) FROM similarity_pairs").fetchone()==(2,)
    with pytest.raises(sqlite3.IntegrityError,match="one Moment"),catalog.write() as transaction:
        transaction.execute("INSERT INTO similarity_pairs VALUES('a','c','next',100,'{}')")


def test_export_permission_and_cancel_after_committed_file(monkeypatch,worker,library,tmp_path):
    from engine import export as exporter

    sid=worker.call("import_folder",dict(root=str(library),name="Export",scan=False))["session"]["id"]
    wait_job(worker,sid)
    worker.call("export_selection",dict(sid=sid,action="toggle",ids=[
        p["id"] for p in worker.call("list_photos",dict(sid=sid))["items"]]))
    dest=tmp_path/"destination"
    dest.mkdir()
    args=dict(sid=sid,destination=str(dest))
    plan=worker.call("export_preview",dict(args))
    database=worker.catalog.data/"catalog.sqlite3"
    job=worker.call("export_start",dict(args,token=plan["token"]))
    with monkeypatch.context() as patch:
        patch.setattr(exporter.os,"access",lambda *_:False)
        with pytest.raises(PermissionError,match="not writable"):
            execute(database,job,str(dest))
    worker.call("export_failed",dict(job=job,error="Export folder is not writable"))
    assert worker.call("export_history",dict(sid=sid))[0]["failed"]==4
    job=worker.call("export_start",dict(args,token=plan["token"]))
    originals={path.name:path.read_bytes() for path in library.glob("*.jpg")}
    finish=exporter.finalize

    def finalize_and_cancel(*call):
        finish(*call)
        worker.call("export_cancel",dict(sid=sid,job=job))

    with monkeypatch.context() as patch:
        patch.setattr(exporter,"finalize",finalize_and_cancel)
        execute(database,job,str(dest))
    current=worker.call("export_history",dict(sid=sid))[0]
    assert current["status"]=="cancelled" and current["copied"]==1 and current["failed"]==3
    only=list(dest.iterdir())
    assert len(only)==1 and only[0].read_bytes()==originals[only[0].name]
    assert originals=={path.name:path.read_bytes() for path in library.glob("*.jpg")}


def test_real_faces_smile_and_contextual_defocus(model_worker):
    required=("astronaut.png","hopper.jpg","eyes-closed-self-portrait.jpg")
    if any(not (FIXTURES/name).exists() for name in required):
        pytest.skip("The rights-cleared portrait fixtures are missing")
    astronaut,neutral,closed = [Image.open(FIXTURES/name).convert("RGB") for name in required]
    engine=model_worker.jobs.ai

    def analyze(image):
        result=engine.analyze(image,"fixture",aesthetic=True,defer_embedding=True)
        assert 1<=result["aesthetic"]<=10
        return result["bad_signals"],result["roi"]["faces"]

    smiling,_=analyze(astronaut)
    stationary,_=analyze(neutral)
    shut,_=analyze(closed)
    assert smiling["smile"]>stationary["smile"]
    assert smiling["openness"]>shut["openness"]
    assert verdict(stationary,DEFAULTS)[0]=="good"
    assert verdict(shut,DEFAULTS)[0]=="review"
    assert verdict(shut,DEFAULTS,adjacent_open=True)[0]=="bad"
    blur,_=analyze(astronaut.filter(ImageFilter.GaussianBlur(7)))
    assert any(issue["code"]=="global_defocus" for issue in verdict(blur,DEFAULTS)[1])
    mask=Image.new("L",astronaut.size)
    ImageDraw.Draw(mask).ellipse((130,35,298,230),fill=255)
    bokeh,_=analyze(Image.composite(astronaut,astronaut.filter(ImageFilter.GaussianBlur(14)),mask))
    assert verdict(bokeh,DEFAULTS)[0]!="bad"
    tiny=Image.new("RGB",(700,700),"gray")
    tiny.paste(astronaut.resize((115,115)),(330,330))
    small,_=analyze(tiny)
    assert small["smile"] is None or small["eye_uncertain"]
    empty,faces=analyze(Image.new("RGB",(600,400),"lightgray"))
    assert not faces and empty["smile"] is None and empty["openness"] is None
    assert verdict(empty,DEFAULTS)[0]!="bad"
    multiple=Image.new("RGB",(840,420))
    multiple.paste(ImageOps.fit(neutral,(420,420)),(0,0))
    multiple.paste(ImageOps.fit(closed,(420,420)),(420,0))
    _,faces=analyze(multiple)
    assert len(faces)==2 and all(face["smile"] is not None for face in faces)


def test_all_bad_group_requires_bulk_opt_in_and_manual_export_remains_available(model_worker,tmp_path):
    if not (FIXTURES/"astronaut.png").exists():
        pytest.skip("The rights-cleared astronaut fixture is missing")
    worker=model_worker
    root=tmp_path/"burst"
    root.mkdir()
    frame=Image.open(FIXTURES/"astronaut.png").convert("RGB").filter(ImageFilter.GaussianBlur(8))
    exif=Image.Exif()
    exif[36867]="2024:10:11 12:00:01"
    frame.save(root/"frame-1.jpg",exif=exif)
    shutil.copyfile(root/"frame-1.jpg",root/"frame-2.jpg")
    sid=worker.call("import_folder",dict(root=str(root),name="All bad",scan=True))["session"]["id"]
    wait_job(worker,sid)
    groups=worker.call("similarity_groups",dict(sid=sid))["groups"]
    assert len(groups)==1 and groups[0]["all_bad"] and groups[0]["best"]
    assert worker.call("export_selection",dict(sid=sid,action="best"))==[]
    picked=worker.call("export_selection",dict(sid=sid,action="best",allow_bad=True))
    assert picked==[groups[0]["best"]]
    other=next(pid for pid in groups[0]["ranked"] if pid not in picked)
    assert set(worker.call("export_selection",dict(sid=sid,action="toggle",ids=[other])))==set(groups[0]["ranked"])
    assert worker.call("list_photos",dict(sid=sid,hide_bad=True))["items"]==[]
    assert len(worker.call("selection_summary",dict(sid=sid)))==2
