import os
import shutil
import sqlite3
from pathlib import Path

import pytest
from PIL import Image, ImageEnhance, ImageFilter, ImageOps

from conftest import FIXTURES, wait_job
from engine.database import Database
from engine.similarity.index import cluster
from engine.similarity.metrics import describe_image, verify
from engine.worker import Worker


def descriptor(image):
    phash, dhash, structure, aspect = describe_image(image)
    return dict(phash=phash, dhash=dhash, structure=structure, aspect=aspect, roi={}, embedding=None)


def fixture(name):
    path = FIXTURES / name
    if not path.exists():
        pytest.skip(f"Existing public image fixture {name} is unavailable")
    return Image.open(path).convert("RGB")


def test_clustering_checks_all_pairs_and_missing_edges():
    edges = {("a","b"):95, ("b","c"):94, ("a","c"):75}
    assert cluster(edges, 90) == [["a","b"]]
    assert cluster(edges, 75) == [["a","b","c"]]
    del edges["a","c"]
    assert cluster(dict(reversed(list(edges.items()))), 70) == [["a","b"]]


def test_real_structure_variants(tmp_path):
    from engine.thumbnails import decode
    source = fixture("astronaut.png")
    path = tmp_path / "rotated.jpg"
    tags = Image.Exif()
    tags[274] = 6
    source.transpose(Image.Transpose.ROTATE_90).save(path, exif=tags, quality=45)
    same_background = source.copy()
    altered_subject = ImageOps.fit(fixture("hopper.jpg").crop((45,10,390,420)), (94,102))
    same_background.paste(altered_subject, (160,54))
    pairs = [
        (decode(path)[0], True),
        (source.resize((300, 300)), True),
        (ImageEnhance.Brightness(source).enhance(1.18), True),
        (source.filter(ImageFilter.GaussianBlur(8)), True),
        (source.transform(source.size, Image.Transform.AFFINE, (1,0,11,0,1,-7)), True),
        (source.crop((100,110,400,410)), False),
        (same_background, False),
        (fixture("hopper.jpg"), False),
    ]
    for image, similar in pairs:
        score, signals = verify(descriptor(source), descriptor(image))
        assert (score >= 90) == similar, signals


def test_extreme_aspect_ratio_uses_valid_structural_regions():
    source = fixture("astronaut.png").crop((0,64,512,108))
    moved = source.transform(source.size, Image.Transform.AFFINE, (1,0,16,0,1,0))
    score, _ = verify(descriptor(source), descriptor(moved))
    assert 0 <= score <= 100


def prepare(worker, root, name, offset=0, exact=True):
    root.mkdir()
    base = fixture("astronaut.png")
    second = fixture("hopper.jpg")
    photos = [("source.jpg",base,1),("blur.jpg",base.filter(ImageFilter.GaussianBlur(5)),2),
              ("resize.jpg",base.resize((300, 300)),15),("unrelated.jpg",second,16)]
    for filename, photo, sec in photos:
        exif = Image.Exif()
        exif[36867] = f"2024:03:02 10:05:{sec+offset:02}"
        photo.save(root/filename, exif=exif, quality=85)
    if exact:
        shutil.copyfile(root/"source.jpg",root/"copy.jpg")
    response = worker.call("import_folder",dict(root=str(root),name=name,scan=False))
    sid = response["session"]["id"]
    wait_job(worker,sid)
    return sid


def test_similarity_end_to_end(model_worker,tmp_path):
    worker=model_worker
    root = tmp_path/"shoot-a"
    sid = prepare(worker,root,"A")
    args = dict(sid=sid)
    exact = worker.call("similarity_groups",args.copy())["exact"]
    assert len(exact) == 1 and exact[0]["count"] == 2
    worker.call("similarity_scan",args.copy())
    wait_job(worker,sid)
    result = worker.call("similarity_groups",args.copy())
    ids = {p["filename"]:p["id"] for p in result["photos"]}
    assert result["counts"]["exact_groups"] == 1
    source = ids["source.jpg"]
    blur = ids["blur.jpg"]
    resized = ids["resize.jpg"]
    found = worker.call("similarity_find",dict(sid=sid,pid=source))
    assert {item["photo"]["id"] for item in found} == {ids["copy.jpg"],blur}
    assert all(group["minimum"] >= 90 for group in result["groups"])
    group = next(group for group in result["groups"] if source in group["ranked"])
    assert len({p["moment_id"] for p in result["photos"] if p["id"] in group["ranked"]}) == 1
    assert resized not in group["ranked"] and group["provisional"]
    worker.call("set_decisions",dict(sid=sid,ids=[resized],status="kept"))
    worker.call("export_selection",dict(sid=sid,ids=[resized,source],action="toggle"))
    before = worker.catalog.rows("SELECT rowid,* FROM similarity_pairs ORDER BY rowid")
    vectors = worker.catalog.rows("SELECT photo_id,embedding FROM similarity_features ORDER BY photo_id")
    worker.call("similarity_settings",dict(sid=sid,threshold=100))
    assert all(g["minimum"]==100 for g in worker.call("similarity_groups",args.copy())["groups"])
    assert worker.catalog.rows("SELECT rowid,* FROM similarity_pairs ORDER BY rowid") == before
    worker.call("similarity_settings",dict(sid=sid,threshold=90))
    worker.call("regroup",dict(sid=sid,gap=19))
    wait_job(worker,sid)
    assert worker.catalog.rows("SELECT photo_id,embedding FROM similarity_features ORDER BY photo_id")==vectors
    assert worker.catalog.one("SELECT 1 FROM similarity_pairs WHERE left_id=? AND right_id=?",tuple(sorted((source,resized))))
    worker.call("similarity_settings",dict(sid=sid,threshold=91,scope="selected",ids=[source,blur]))
    worker.call("undo",dict(sid=sid))
    wait_job(worker,sid)
    restarted = Worker(worker.catalog.data,lambda *_:None)
    persisted = restarted.call("similarity_settings",args.copy())
    assert persisted["threshold"] == 91 and persisted["ids"] == [source,blur]
    assert set(restarted.call("selection_summary",args.copy())) == {resized,source}
    restarted_found = restarted.call("similarity_find",dict(sid=sid,pid=source))
    assert [(r["photo"]["id"],r["score"]) for r in restarted_found] == [(r["photo"]["id"],r["score"]) for r in found]

    # Associate exact copies with possible companion files without assuming EXIF pairing.
    (root/"copy.mov").write_bytes(b"companion")
    worker.call("rescan",dict(sid=sid,scan=False))
    wait_job(worker,sid)
    assert not worker.call("similarity_groups",args.copy())["exact"]
    (root/"copy.mov").unlink()
    shutil.copyfile(FIXTURES/"canon.CR2",root/"copy.CR2")
    worker.call("rescan",dict(sid=sid,scan=False))
    wait_job(worker,sid)
    assert not worker.call("similarity_groups",args.copy())["exact"]
    assert len(worker.catalog.rows("SELECT * FROM similarity_features")) == 5
    worker.call("similarity_scan",args.copy())
    wait_job(worker,sid)
    assert len(worker.catalog.rows("SELECT * FROM similarity_features")) == 6
    assert worker.catalog.rows("SELECT rowid,* FROM similarity_pairs ORDER BY rowid")[:len(before)] == before

    sid_b = prepare(worker,tmp_path/"shoot-b","B",offset=24,exact=False)
    worker.call("similarity_scan",dict(sid=sid_b))
    wait_job(worker,sid_b)
    with pytest.raises(ValueError,match="scope"):
        worker.call("similarity_find",dict(sid=sid,pid=source,scope="library"))
    subset = worker.call("similarity_groups",dict(sid=sid,scope="selected",ids=[source,blur]))
    assert subset["groups"][0]["id"] == group["id"]
    other = worker.call("similarity_groups",dict(sid=sid_b))["photos"][0]["id"]
    with pytest.raises(ValueError,match="same session"):
        worker.call("compare_photos",dict(sid=sid,library=True,ids=[source,other]))


def test_manual_groups_and_guarded_trash(model_worker,tmp_path):
    worker=model_worker
    root=tmp_path/"shoot"
    sid=prepare(worker,root,"Safety",exact=False)
    # Create a second genuine visual group with a different subject/composition.
    image=fixture("hopper.jpg")
    for number, variant in enumerate((image.resize((300,300)),image.filter(ImageFilter.GaussianBlur(2)))):
        exif=Image.Exif()
        exif[36867]=f"2024:03:02 10:05:{17+number}"
        variant.save(root/f"unrelated-variant-{number}.jpg",exif=exif)
    worker.call("rescan",dict(sid=sid,scan=False))
    wait_job(worker,sid)
    worker.call("similarity_scan",dict(sid=sid))
    wait_job(worker,sid)
    args=dict(sid=sid)
    result=worker.call("similarity_groups",args.copy())
    groups=result["groups"]
    assert len(groups)==2
    ids=[g["id"] for g in groups]
    with pytest.raises(ValueError,match="same Moment"):
        worker.call("similarity_edit",dict(sid=sid,action="merge",groups=ids))
    worker.call("regroup",dict(sid=sid,gap=20))
    wait_job(worker,sid)
    groups=worker.call("similarity_groups",args.copy())["groups"]
    ids=[g["id"] for g in groups]
    worker.call("similarity_edit",dict(sid=sid,action="merge",groups=ids))
    merged=worker.call("similarity_groups",args.copy())["groups"][0]
    assert merged["manual"] and merged["count"]==sum(g["count"] for g in groups)
    worker.call("similarity_edit",dict(sid=sid,action="split",groups=[merged["id"]],ids=groups[0]["ranked"]))
    assert all(g["manual"] for g in worker.call("similarity_groups",args.copy())["groups"])
    worker.call("similarity_edit",dict(sid=sid,action="remove",
                groups=[worker.call("similarity_groups",args.copy())["groups"][0]["id"]],
                ids=worker.call("similarity_groups",args.copy())["groups"][0]["ranked"][:1]))
    worker.call("similarity_edit",dict(sid=sid,action="restore"))
    current=worker.call("similarity_groups",args.copy())
    assert set(ids)=={g["id"] for g in current["groups"]}
    options=dict(scope="session",threshold=90)
    chosen=worker.call("similarity_select",dict(sid=sid,options=options))
    assert chosen
    assert set(chosen).isdisjoint(g["representative"] for g in groups)
    for moment in {p["moment_id"] for p in current["photos"]}:
        assert any(p["moment_id"]==moment and p["id"] not in chosen for p in current["photos"])
    victim=chosen[0]
    planned=worker.call("preview_trash",dict(sid=sid,ids=[victim],similarity=options))
    worker.call("similarity_settings",dict(sid=sid,threshold=95))
    with pytest.raises(ValueError,match="settings changed"):
        worker.call("trash_take",dict(token=planned["token"],ack=True))
    worker.call("similarity_settings",dict(sid=sid,threshold=90))
    planned=worker.call("preview_trash",dict(sid=sid,ids=[victim],similarity=options))
    worker.call("set_decisions",dict(sid=sid,ids=[victim],status="kept"))
    with pytest.raises(ValueError,match="protected"):
        worker.call("trash_take",dict(token=planned["token"],ack=True))
    worker.call("set_decisions",dict(sid=sid,ids=[victim],status="none"))
    planned=worker.call("preview_trash",dict(sid=sid,ids=[victim],similarity=options))
    with pytest.raises(ValueError,match="confirmation"):
        worker.call("trash_take",dict(token=planned["token"],ack=False))
    planned=worker.call("preview_trash",dict(sid=sid,ids=[victim],similarity=options))
    taken=worker.call("trash_take",dict(token=planned["token"],ack=True))
    entry=taken["entries"][0]
    trash=tmp_path/"trash"
    trash.mkdir()
    dest=trash/Path(entry["path"]).name
    os.rename(entry["path"],dest)
    worker.call("trash_complete",dict(operation=taken["operation"],entry=entry["entry"],success=True,trash_path=str(dest)))
    worker.call("trash_finalize",dict(sid=sid,operation=taken["operation"]))
    assert victim not in [p["id"] for p in worker.call("similarity_groups",args.copy())["photos"]]
    restore=worker.call("trash_restore",dict(operation=taken["operation"],entry=entry["entry"]))
    os.rename(restore["path"],restore["dst"])
    worker.call("restore_complete",dict(operation=restore["operation"],entry=restore["entry"],success=True,
                                      restored_path=restore["dst"]))
    assert victim in [p["id"] for p in worker.call("similarity_groups",args.copy())["photos"]]


def test_migrate_catalog_v2(tmp_path):
    migrations=Path("engine/database")
    db=sqlite3.connect(tmp_path/"catalog.sqlite3")
    for migration in ["001_initial.sql","002_file_and_context.sql"]:
        db.executescript((migrations/migration).read_text())
    db.execute("INSERT INTO sessions VALUES('session','Existing','/example','date',3,'{}')")
    db.execute("INSERT INTO photos(id,session_id,path,filename,decode_status) VALUES('photo','session','/example/a.jpg','a.jpg','ready')")
    db.execute("INSERT INTO decisions VALUES('photo','kept',1,'date')")
    db.commit()
    db.close()
    migrated=Database(tmp_path)
    assert migrated.one("PRAGMA user_version")["user_version"]==4
    assert migrated.one("SELECT manual_status,locked FROM decisions")==dict(manual_status="kept",locked=1)
    assert not migrated.rows("PRAGMA foreign_key_check")


def test_scoped_job_pause_cancel_and_restart(worker,tmp_path):
    sid=prepare(worker,tmp_path/"shoot","Recovery",exact=False)
    ids=[p["id"] for p in worker.call("similarity_groups",dict(sid=sid))["photos"][:2]]
    with worker.similarity.index_lock:
        job=worker.call("similarity_scan",dict(sid=sid,scope="selected",ids=ids))
        args=dict(sid=sid,job_id=job["job"])
        worker.call("pause_scan",args.copy())
        assert worker.call("list_jobs",dict(sid=sid))[0]["status"]=="paused"
        worker.call("cancel_scan",args.copy())
    with pytest.raises(AssertionError,match="cancelled"):
        wait_job(worker,sid)
    reopened=Worker(worker.catalog.data,lambda *_:None)
    resumed=reopened.call("resume_scan",args.copy())
    assert resumed["job"]!=job["job"]
    wait_job(reopened,sid)
    cached={row["photo_id"] for row in reopened.catalog.rows("SELECT photo_id FROM similarity_features")}
    assert cached==set(ids)


def test_identical_bytes_do_not_cross_manually_split_moments(model_worker,tmp_path):
    worker=model_worker
    sid=prepare(worker,tmp_path/"burst","Split identical")
    worker.call("start_scan",dict(sid=sid))
    wait_job(worker,sid)
    result=worker.call("similarity_groups",dict(sid=sid))
    photos={p["filename"]:p for p in result["photos"]}
    source,copy=(photos[name] for name in ("source.jpg","copy.jpg"))
    assert source["moment_id"]==copy["moment_id"]
    ordered=worker.call("list_photos",dict(sid=sid,moment=source["moment_id"]))["items"]
    first,second=sorted((source["id"],copy["id"]),key=lambda pid:next(i for i,r in enumerate(ordered) if r["id"]==pid))
    worker.call("split_moment",dict(sid=sid,pid=second))
    wait_job(worker,sid)
    result=worker.call("similarity_groups",dict(sid=sid))
    assert all(not {first,second} <= set(group["ranked"]) for group in result["groups"]+result["exact"])
    assert not worker.catalog.one("SELECT 1 FROM similarity_pairs WHERE left_id=? AND right_id=?",tuple(sorted((first,second))))
