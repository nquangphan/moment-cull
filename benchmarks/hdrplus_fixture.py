"""Download an enumerated CC BY-SA HDR+ burst sample from Google.

The file list is deterministic and is ordered by the published curated bucket index.
"""
import concurrent.futures
import json
import re
from pathlib import Path
from urllib.parse import quote, urlencode
from urllib.request import urlopen, urlretrieve

BASE = "20171106_subset"
BUCKET = "https://storage.googleapis.com/hdrplusdata"
INDEX = "https://storage.googleapis.com/storage/v1/b/hdrplusdata/o"


def listing(prefix, **options):
    with urlopen(INDEX+"?"+urlencode(dict(prefix=prefix,**options)), timeout=40) as stream:
        return json.load(stream)


def download(root=Path(".build/hdrplus-bursts")):
    root.mkdir(parents=True,exist_ok=True)
    folders = listing(f"{BASE}/bursts/", delimiter="/",maxResults=200)["prefixes"][::12]
    def fetch_burst(prefix):
        label = prefix.rstrip("/").split("/")[-1]
        result_path = f"{BASE}/results_20171023/{label}/reference_frame.txt"
        with urlopen(f"{BUCKET}/{quote(result_path)}",timeout=40) as f:
            reference = int(f.read().strip())
        rows = [item for item in listing(prefix)["items"] if re.search(r"payload_N\d+\.dng$",item["name"])]
        scene = root/label
        scene.mkdir(exist_ok=True)
        rows = [dict(item, path=scene/Path(item["name"]).name) for item in rows]
        for row in rows:
            target = row["path"]
            if not target.is_file() or target.stat().st_size!=int(row["size"]):
                temporary = target.with_suffix(".tmp")
                urlretrieve(f'{BUCKET}/{quote(row["name"])}',temporary)
                if temporary.stat().st_size!=int(row["size"]):
                    raise ValueError(f"Incomplete download: {temporary}")
                temporary.replace(target)
        return [dict(path=str(row["path"].relative_to(root)),label=label,moment=label,
                     technical_reference=int(row["path"].stem.split("N")[-1])==reference)
                for row in rows]
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        items = [item for rows in pool.map(fetch_burst,folders) for item in rows]
    (root/"labels.json").write_text(json.dumps(items,indent=2)+"\n")
    print(f"{len(folders)} original bursts, {len(items)} DNGs")


if __name__ == "__main__":
    download()
