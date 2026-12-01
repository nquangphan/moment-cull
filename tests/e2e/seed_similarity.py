"""Prepare a real fixture catalog with near matches, byte copies, and two unrelated scenes."""
import shutil
import sys
import time
from pathlib import Path

from PIL import Image, ImageFilter

from engine.worker import Worker

data, root = map(Path, sys.argv[1:])
fixtures = Path(__file__).resolve().parents[2]/".build"/"public-fixtures"
for path in root.iterdir():
    if path.is_file():
        path.unlink()
for section, name in enumerate(("astronaut.png","hopper.jpg")):
    with Image.open(fixtures/name) as source:
        variants = [source.convert("RGB"), source.convert("RGB").filter(ImageFilter.GaussianBlur(3)),
                    source.convert("RGB").resize((350, round(350*source.height/source.width)))]
    for i, image in enumerate(variants):
        exif = Image.Exif()
        exif[36867] = f"2024:10:11 12:00:{1+section*16+i:02}"
        image.save(root/f"scene-{section+1}-{i+1}.jpg", exif=exif)
shutil.copyfile(root/"scene-1-1.jpg",root/"scene-1-copy.jpg")
worker = Worker(data,lambda *_:None)
sid = worker.call("import_folder",dict(root=str(root),name="Similarity fixtures",scan=True))["session"]["id"]

def wait():
    deadline = time.monotonic()+30
    while time.monotonic()<deadline:
        job = worker.jobs.list(sid)[0]
        if job["status"] not in ("running","paused"):
            if job["status"]!="completed":
                raise RuntimeError(job)
            return
        time.sleep(.03)
    raise TimeoutError("Fixture job did not finish")

wait()
