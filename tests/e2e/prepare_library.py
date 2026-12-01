"""Re-encode public portraits into a deterministic EXIF test session."""
from pathlib import Path
import sys

from PIL import Image

fixtures=Path(__file__).resolve().parents[2]/".build"/"public-fixtures"
root=Path(sys.argv[1]).resolve()
root.mkdir(parents=True,exist_ok=True)
for i,(src,sec) in enumerate([("astronaut.png",1),("astronaut.png",2),("hopper.jpg",7),("hopper.jpg",8),("astronaut.png",17)]):
    with Image.open(fixtures/src) as image:
        exif=Image.Exif()
        exif[36867]=f"2025:10:11 12:00:{sec:02}"
        exif[37521]="020"
        exif[36881]="+07:00"
        exif[271]="Fixture Camera"
        exif[272]="MomentCull test session"
        image.convert("RGB").save(root/f"portrait-{i+1:02}.jpg",quality=95,exif=exif)
