"""Persist controlled analysis scores on imported photos in a disposable catalog."""
import sys
import time
from pathlib import Path

from engine.worker import Worker

data, root = map(Path, sys.argv[1:])
(root / "portrait-03.jpg").rename(root / "portrait-03-Ảnh-chụp-dài-để-kiểm-tra-phần-thông-tin-dưới-ảnh.jpg")
worker = Worker(data, lambda *_: None)
sid = worker.import_folder(str(root), "Blur review fixture", scan=False)["session"]["id"]
for _ in range(400):
    jobs = worker.jobs.list(sid)
    if jobs and jobs[0]["status"] == "completed":
        break
    time.sleep(.025)
else:
    raise RuntimeError("Fixture import did not finish")
photos = worker.catalog.list_photos(sid)["items"]
with worker.catalog.write() as db:
    db.execute("INSERT OR REPLACE INTO preferences VALUES(1,?)", ('{"language":"en","theme":"light"}',))
    db.executemany("""INSERT INTO ai_results(photo_id,pipeline_version,model_revision,features_json,
                   score,confidence,reason_codes,roi_json,state)
                   VALUES(?,'test','test','{}',?,?,?,'{}','ready')""", [
        (photos[0]["id"], 80, .84, '[]'),
        (photos[1]["id"], 31, .84, '["eye_blur"]'),
        (photos[2]["id"], 20, .60, '["motion_suspected"]'),
        (photos[3]["id"], 15, .50, '["eyes_closed"]'),
        (photos[4]["id"], 60, .46, '["no_reliable_subject","low_confidence"]'),
    ])
worker.moments.rebuild(sid)
