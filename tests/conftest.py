import os
import shutil
import subprocess
import time
from pathlib import Path

import pytest
from PIL import Image

from engine.worker import Worker

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT/".build"/"public-fixtures"


def wait_job(worker, sid, timeout=45):
    end = time.monotonic()+timeout
    while time.monotonic()<end:
        jobs=worker.call("list_jobs",dict(sid=sid))
        if jobs and jobs[0]["status"] not in ("running","paused"):
            assert jobs[0]["status"]=="completed", jobs[0]
            return jobs[0]
        time.sleep(.03)
    raise AssertionError("Job did not finish")


@pytest.fixture
def library(tmp_path):
    root=tmp_path/"shoot"
    root.mkdir()
    for number,sec in enumerate([1,2,7,8]):
        path=root/f"portrait-{number}.jpg"
        public=FIXTURES/"astronaut.png"
        if public.exists():
            with Image.open(public) as img:
                image=img.convert("RGB")
        else:
            image=Image.new("RGB",(510,450),"#547098")
        exif=Image.Exif()
        exif[36867]=f"2024:10:11 12:00:{sec:02}"
        exif[271]="Test Camera"
        exif[272]="Model A"
        exif[37521]="125"
        exif[36881]="+07:00"
        image.save(path,exif=exif)
    return root


@pytest.fixture
def worker(tmp_path):
    events=[]
    worker=Worker(tmp_path/"app-data",lambda name,data:events.append((name,data)))
    worker.events=events
    return worker

@pytest.fixture
def model_worker(worker):
    models = os.environ.get("MOMENTCULL_TEST_MODELS")
    if not models:
        pytest.skip("Verified local DINOv2 is required")
    shutil.copytree(models,worker.catalog.data/"models",copy_function=os.link)
    return worker
