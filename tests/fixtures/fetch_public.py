"""Fetch rights-cleared photographic fixtures into ignored local storage."""
import hashlib
import re
import sys
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEST = ROOT / ".build" / "public-fixtures"
IMAGES = [
    ("astronaut.png", "https://raw.githubusercontent.com/scikit-image/scikit-image/v0.25.2/skimage/data/astronaut.png", None),
    ("hopper.jpg", "https://raw.githubusercontent.com/matplotlib/matplotlib/v3.10.0/lib/matplotlib/mpl-data/sample_data/grace_hopper.jpg", None),
    ("canon.CR2", "https://raw.pixls.us/getfile.php/2102/nice/Canon - EOS 40D - sRAW2 (sRAW) (3:2).CR2", "ba644e7dd2abe74eca260e67f0206ff113bf0f62e710f8130611e964d6be5bf1"),
    ("canon.CR3", "https://raw.pixls.us/getfile.php/4659/nice/Canon - EOS R6 - 3:2.CR3", "74abb0a113d075ad9887a058082f40dd2a938c4813a08474d82356f11a027778"),
    ("nikon.nef", "https://raw.pixls.us/getfile.php/4282/nice/Nikon - Nikon COOLSCAN IV ED - uncompressed (4:3).nef", "268d9a98920a9f3ea3ebf6a2b9ff68b956df74ac0e46b980bee69e7ef3ebc172"),
    ("sony.ARW", "https://raw.pixls.us/getfile.php/1582/nice/Sony - ILCE-7S - 14bit 14bit compressed (3:2).ARW", "a35ebb2fbec929daa5beb20d1ce5c15a8aac7b1a7a231455387f3df8a7442e07"),
    ("fuji.RAF", "https://raw.pixls.us/getfile.php/2726/nice/Fujifilm - FinePix S5000 - 4:3.RAF", "dabd5e74521a6980156be9fd4b88d0c37b0fe4d0e0e6f5c12db8cffff1b76297"),
    ("blackmagic.dng", "https://raw.pixls.us/getfile.php/7317/nice/Blackmagic - Micro Cinema Camera - 12bit (16:9).dng", "4c65b8cda205087cfb94d8931811e53e15eb4df538ad67c1b4a3e76c1185b277"),
    ("olympus.ORF", "https://raw.pixls.us/getfile.php/5424/nice/Olympus - E-10 - 16bit (4:3).ORF", "2bfdade72439017a60a47aad1e5bbcb1aca36f2be7a21e94a4257a678fb6f4da"),
    ("eyes-closed-self-portrait.jpg", "https://upload.wikimedia.org/wikipedia/commons/f/ff/Self_Portrait_-_Eyes_Shut_(5329756763).jpg", "f70ca53c714f70780c718876aff6d9a674f988b968022a594411310536932bb7"),
    ("eyes-closed-portrait.jpg", "https://upload.wikimedia.org/wikipedia/commons/1/1e/Will_Burgdorf_-_84a41db8e1.jpg", "5f9b90110c4ada9133a9c0f2314c1be4f49950975cc73b03eb1e20fd53bc9764"),
    ("panasonic.RW2", "https://raw.pixls.us/getfile.php/7008/nice/Panasonic - DMC-LX7 - 1:1.RW2", "d142a23aca836053ed53e9ce3cb3ed2d434541d734d71a94a6eefadcd08bd31b"),
]


def fetch(item):
    name, url, expected = item
    path = DEST / name
    if not path.exists():
        request=urllib.request.Request(urllib.parse.quote(url,safe=":/-."),headers={"User-Agent":"MomentCullFixtureValidation/1.0 (local desktop tests)"})
        with urllib.request.urlopen(request,timeout=60) as stream:
            data=stream.read()
        if expected and hashlib.sha256(data).hexdigest()!=expected:
            raise ValueError(f"Unexpected checksum for {name}")
        path.write_bytes(data)
    print(name,hashlib.sha256(path.read_bytes()).hexdigest())


if __name__=="__main__":
    DEST.mkdir(parents=True,exist_ok=True)
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(fetch,IMAGES[:2] if "--portraits" in sys.argv else IMAGES))
