import hashlib
import os
import shutil
import subprocess
from pathlib import Path

import pytest
from PIL import Image

from conftest import FIXTURES, wait_job
from engine.analysis import Analyzer
from engine.model_store import ModelStore
from engine.thumbnails import decode
from engine.worker import Worker


def imported(worker,root,scan=False):
    sid=worker.call("import_folder",dict(root=str(root),name="Shoot",scan=scan))["session"]["id"]
    wait_job(worker,sid)
    return sid


def test_import_group_cursor_manual_and_restart(worker,library):
    sid=imported(worker,library)
    moments=worker.call("list_moments",dict(sid=sid))["items"]
    assert [m["count"] for m in moments]==[2,2]
    page=worker.call("list_photos",dict(sid=sid,limit=2))
    assert [p["filename"] for p in page["items"]]==["portrait-0.jpg","portrait-1.jpg"]
    rest=worker.call("list_photos",dict(sid=sid,limit=2,cursor=page["cursor"]))
    assert [p["filename"] for p in rest["items"]]==["portrait-2.jpg","portrait-3.jpg"]
    ids=[p["id"] for p in page["items"]+rest["items"]]
    assert worker.call("get_thumbnail",dict(pid=ids[0],full=False))["url"].startswith("data:image/jpeg")
    assert len(worker.call("compare_photos",dict(sid=sid,ids=ids[:2])))==2
    assert worker.call("merge_moments",dict(sid=sid,left=moments[0]["id"],right=moments[1]["id"]))==1
    assert worker.call("split_moment",dict(sid=sid,pid=ids[1]))==2
    worker.call("set_cover",dict(sid=sid,pid=ids[2]))
    worker.call("set_decisions",dict(sid=sid,ids=ids[2:3],status="kept"))
    worker.call("rescan",dict(sid=sid,scan=False))
    wait_job(worker,sid)
    restarted=Worker(worker.catalog.data,lambda *_:None)
    assert len(restarted.call("list_moments",dict(sid=sid))["items"])==2
    assert restarted.call("list_photos",dict(sid=sid,filter="kept"))["items"][0]["id"]==ids[2]
    assert restarted.call("undo",dict(sid=sid))
    assert not restarted.call("list_photos",dict(sid=sid,filter="kept"))["items"]


def test_errors_relink_and_cancel(worker,library):
    (library/"bad.JPG").write_bytes(b"Invalid JPEG")
    (library/"linked.JPG").symlink_to(library/"portrait-0.jpg")
    (library/"movie.mov").write_bytes(b"Video fixture")
    sid=imported(worker,library)
    assert len(worker.call("list_photos",dict(sid=sid,filter="error"))["items"])==3
    moved=library.with_name("actual-moved-folder")
    library.rename(moved)
    assert worker.call("relink",dict(sid=sid,root=str(moved)))==6
    job=worker.call("rescan",dict(sid=sid,force=True,scan=False))
    worker.call("pause_scan",dict(sid=sid,job_id=job["job"]))
    worker.call("cancel_scan",dict(sid=sid,job_id=job["job"]))
    with pytest.raises(AssertionError,match="cancelled"):
        wait_job(worker,sid)


def test_trash_confirmation_failure_and_recovery(worker,library):
    sid=imported(worker,library)
    photos=worker.call("list_photos",dict(sid=sid))["items"]
    pid=photos[0]["id"]
    worker.call("set_decisions",dict(sid=sid,ids=[pid],locked=True))
    with pytest.raises(ValueError,match="locked"):
        worker.call("preview_trash",dict(sid=sid,ids=[pid]))
    worker.call("set_decisions",dict(sid=sid,ids=[pid],locked=False))
    plan=worker.call("preview_trash",dict(sid=sid,ids=[p["id"] for p in photos[:2]]))
    assert len(plan["entries"])==2
    assert any("cover" in e["warnings"] for e in plan["entries"])
    assert all("last" in e["warnings"] for e in plan["entries"])
    assert Path(photos[0]["path"]).exists()
    worker.files.tokens[plan["token"]]=(0,*worker.files.tokens[plan["token"]][1:])
    with pytest.raises(ValueError,match="expired"):
        worker.call("trash_take",dict(token=plan["token"],ack=True))
    plan=worker.call("preview_trash",dict(sid=sid,ids=[pid]))
    taken=worker.call("trash_take",dict(token=plan["token"],ack=True))
    assert taken["entries"][0]["photo"]==pid
    restarted=Worker(worker.catalog.data,lambda *_:None)
    assert restarted.call("trash_journal",dict(sid=sid))[0]["status"]=="failed"
    plan=restarted.call("preview_trash",dict(sid=sid,ids=[pid]))
    target=Path(photos[0]["path"])
    target.write_bytes(target.read_bytes()+b"x")
    with pytest.raises(ValueError,match="changed"):
        restarted.call("trash_take",dict(token=plan["token"],ack=True))


@pytest.mark.skipif(not (FIXTURES/"canon.CR2").exists(),reason="fetch CC0 RAW fixtures with tests/fixtures/fetch_public.py")
def test_raw_jpeg_pair_and_xmp_preview(worker,tmp_path):
    root=tmp_path/"raw"
    root.mkdir()
    source=root/"same.CR2"
    shutil.copy(FIXTURES/"canon.CR2",source)
    image,_=decode(source,preview=True)
    image.save(root/"same.jpg")
    subprocess.run(["exiftool","-overwrite_original","-DateTimeOriginal=2025:01:01 10:10:10","-Make=Canon","-Model=Test DSLR",
                    str(source),str(root/"same.jpg")],capture_output=True,check=True)
    (root/"same.xmp").write_text("<xmp:Packet />")
    sid=imported(worker,root)
    photos=worker.call("list_photos",dict(sid=sid))["items"]
    assert len(photos)==2
    assert photos[0]["asset_id"] and photos[0]["asset_id"]==photos[1]["asset_id"]
    plan=worker.call("preview_trash",dict(sid=sid,ids=[photos[0]["id"]],include_pairs=True,include_xmp=True))
    assert len(plan["entries"])==3
    destination=tmp_path/"Selected_Photos"
    destination.mkdir()
    worker.call("export_selection",dict(sid=sid,ids=[photos[0]["id"]],action="toggle"))
    args=dict(sid=sid,destination=str(destination))
    assert worker.call("export_preview",dict(args))["count"]==1
    args["companions"]=True
    preview=worker.call("export_preview",dict(args))
    assert preview["count"]==2
    job=worker.call("export_start",dict(args,token=preview["token"]))
    from engine.export import execute
    execute(worker.catalog.data/"catalog.sqlite3",job,str(destination))
    assert {p.name for p in destination.iterdir()}=={"same.CR2","same.jpg"}
    assert all((destination/p.name).read_bytes()==p.read_bytes() for p in (source,root/"same.jpg"))


@pytest.mark.skipif(not os.environ.get("MOMENTCULL_TEST_MODELS"),reason="set MOMENTCULL_TEST_MODELS to a verified local model directory")
def test_actual_ai_inference_and_missing_models(tmp_path):
    image=Image.open(FIXTURES/"astronaut.png").convert("RGB")
    empty=Analyzer(ModelStore(tmp_path/"empty"))
    assert empty.analyze(image,"PNG")["state"]=="unscanned"
    model_store=ModelStore(Path(os.environ["MOMENTCULL_TEST_MODELS"]))
    assert all(m["installed"] for m in model_store.list(True))
    result=Analyzer(model_store).analyze(image,"PNG",aesthetic=True)
    assert result["state"]=="ready"
    assert len(result["embedding"])==384*4
    assert result["roi"]["faces"]
    assert 1<=result["quality"]<=10
    assert 1<=result["aesthetic"]<=10
    blink=FIXTURES/"eyes-closed-self-portrait.jpg"
    if blink.is_file():
        from engine.sharpness import classify
        photo,source=decode(blink)
        result=Analyzer(model_store).analyze(photo,source)
        assert "eyes_closed" in result["reasons"]
        assert classify(result["score"],result["confidence"],18,result["state"])!="blurry"

@pytest.mark.skipif(not (FIXTURES/"canon.CR2").exists(),reason="fetch CC0 RAW fixtures")
@pytest.mark.parametrize("name",["canon.CR2","canon.CR3","nikon.nef","sony.ARW","fuji.RAF","blackmagic.dng","olympus.ORF","panasonic.RW2"])
def test_raw_preview_and_full_decode(name):
    preview,pipeline=decode(FIXTURES/name,preview=True)
    full,source=decode(FIXTURES/name)
    assert preview.mode==full.mode=="RGB"
    assert min(preview.size)>0 and min(full.size)>0
    assert source=="LibRaw full sRGB"


@pytest.mark.skipif(not (FIXTURES/"astronaut.png").exists(),reason="fetch public portrait fixtures")
def test_heif_native_decoder_orientation_and_resolution(tmp_path):
    target=tmp_path/"portrait.heic"
    subprocess.run(["/usr/bin/sips","-s","format","heic",str(FIXTURES/"astronaut.png"),"--out",str(target)],
                   capture_output=True,check=True)
    full, source = decode(target)
    assert source=="macOS ImageIO HEIF"
    assert full.mode=="RGB" and full.size==(512,512)
    target.rename(target.with_suffix(".heif"))
    assert decode(target.with_suffix(".heif"))[0].size==(512,512)


def test_relink_on_new_inode_checks_hash(worker,library,tmp_path):
    sid=imported(worker,library)
    copies=tmp_path/"copies"
    shutil.copytree(library,copies,copy_function=shutil.copy2)
    changed=copies/"portrait-0.jpg"
    stat=changed.stat()
    content=changed.read_bytes()
    changed.write_bytes(bytes([content[0]^1])+content[1:])
    os.utime(changed,ns=(stat.st_atime_ns,stat.st_mtime_ns))
    assert worker.call("relink",dict(sid=sid,root=str(copies)))==3
    photos=worker.call("list_photos",dict(sid=sid))["items"]
    assert [p["availability"] for p in photos].count("missing")==1


def test_partial_trash_is_journaled_per_file(worker,library):
    sid=imported(worker,library)
    rows=worker.call("list_photos",dict(sid=sid))["items"]
    ids=[row["id"] for row in rows[:2]]
    plan=worker.call("preview_trash",dict(sid=sid,ids=ids))
    prepared=worker.call("trash_take",dict(token=plan["token"],ack=True))
    first,second=prepared["entries"]
    worker.call("trash_complete",dict(operation=prepared["operation"],entry=first["entry"],success=False,error="native permission denied"))
    # Journal status simulation belongs only to this isolated fixture. Native moves are covered in Rust.
    worker.call("trash_complete",dict(operation=prepared["operation"],entry=second["entry"],success=True,
                                      trash_path=str(library.parent/"receipt.jpg")))
    journal=worker.call("trash_journal",dict(sid=sid))
    assert {row["status"] for row in journal}=={"trashed","failed"}
    assert worker.catalog.photo(ids[0])["availability"]=="present"
    assert worker.catalog.photo(ids[1])["availability"]=="trashed"


@pytest.mark.skipif(not os.environ.get("MOMENTCULL_TEST_VOLUME"),reason="opt in to mounting an isolated macOS disk-image fixture")
def test_real_volume_detach_and_reconnect(worker,library,tmp_path):
    image_path=tmp_path/"fixture.dmg"
    mount=tmp_path/"volume-mount"
    mount.mkdir()
    subprocess.run(["/usr/bin/hdiutil","create","-size","96m","-fs","APFS","-volname","MomentCull isolated fixture",
                    str(image_path)],check=True,capture_output=True)

    def attach():
        subprocess.run(["/usr/bin/hdiutil","attach","-nobrowse","-mountpoint",str(mount),str(image_path)],
                       check=True,capture_output=True)
    def detach():
        subprocess.run(["/usr/bin/hdiutil","detach",str(mount)],check=True,capture_output=True)

    attach()
    try:
        root=mount/"shoot"
        shutil.copytree(library,root)
        sid=imported(worker,root)
        assert worker.call("list_moments",dict(sid=sid))["stats"]["photos"]==4
    finally:
        detach()
    worker.call("rescan",dict(sid=sid,scan=False))
    with pytest.raises(AssertionError,match="session volume is unavailable"):
        wait_job(worker,sid)
    assert worker.call("list_moments",dict(sid=sid))["stats"]["missing"]==4
    attach()
    try:
        worker.call("rescan",dict(sid=sid,scan=False))
        wait_job(worker,sid)
        assert worker.call("list_moments",dict(sid=sid))["stats"]["missing"]==0
    finally:
        detach()


def test_suspected_blur_is_visible_without_widening_automatic_selection(worker, library):
    sid = imported(worker, library)
    photos = worker.catalog.list_photos(sid)["items"]
    with worker.catalog.write() as db:
        db.executemany("""INSERT INTO ai_results(photo_id,pipeline_version,model_revision,features_json,
                       score,confidence,reason_codes,roi_json,state)
                       VALUES(?,'test','test','{}',?,?,?,'{}','ready')""", [
            (photos[0]["id"], 80, .84, '[]'),
            (photos[1]["id"], 31, .84, '["eye_blur"]'),
            (photos[2]["id"], 20, .60, '["motion_suspected"]'),
            (photos[3]["id"], 15, .50, '["eyes_closed"]'),
        ])
    worker.moments.rebuild(sid)
    first = worker.call("list_photos",dict(sid=sid,filter="possible_blur",sort="softest",limit=1))
    assert [(p["id"],p["ai_status"]) for p in first["items"]] == [(photos[2]["id"],"possible_blur")]
    rest = worker.call("list_photos",dict(sid=sid,filter="possible_blur",sort="softest",cursor=first["cursor"]))
    assert [(p["id"],p["ai_status"]) for p in rest["items"]] == [(photos[1]["id"],"possible_blur")]
    assert worker.catalog.detail(photos[1]["id"])["analysis"]["ai_status"] == "possible_blur"
    assert worker.catalog.list_photos(sid,filter="review",ids_only=True) == [photos[3]["id"]]
    assert photos[1]["id"] in worker.catalog.list_photos(sid,filter="reject_center",ids_only=True)
    assert worker.call("select_candidates",dict(sid=sid)) == []
    worker.call("update_settings",dict(values={"sensitivity": 66}))
    assert worker.call("select_candidates",dict(sid=sid)) == [photos[1]["id"]]
    for query in ("", "PORTRAIT-2"):
        tabs = worker.call("list_moments",dict(sid=sid,query=query))["tabs"]
        for tab, photo_filter in (("photos","all"),("blurry","possible_blur"),("review","review"),
                                  ("rejected","rejected"),("reject_center","reject_center"),("errors","error")):
            ids = worker.call("list_photos",dict(sid=sid,filter=photo_filter,query=query,ids_only=True))
            assert tabs[tab] == len(ids)



def test_preferences_use_vietnamese_with_legacy_catalog(worker):
    with worker.catalog.write() as db:
        db.execute("INSERT OR REPLACE INTO preferences VALUES(1,?)", ('{"language":"en","sensitivity":66,"theme":"light"}',))
    prefs = worker.call("get_settings",{})
    assert (prefs["language"], prefs["sensitivity"], prefs["theme"]) == ("vi", 66, "light")
