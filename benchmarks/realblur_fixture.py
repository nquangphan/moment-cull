"""Extract 100 complete real capture pairs from the publisher tar.gz prefix."""
import argparse
import csv
import json
import re
import tarfile
from pathlib import Path

SCENES={"scene012":"calibration","scene026":"calibration","scene085":"holdout","scene178":"holdout","scene210":"holdout"}
PATTERN=re.compile(r"RealBlur-J_ECC_IMCORR_centroid_itensity_ref/(scene\d+)/(gt|blur)/(gt|blur)_(\d+)\.png")


def prepare(archive,destination):
    pairs={}
    destination.mkdir(parents=True,exist_ok=True)
    with tarfile.open(archive,mode="r|gz") as source:
        try:
            for member in source:
                match=PATTERN.fullmatch(member.name)
                if not match or not member.isfile():
                    continue
                scene,kind,_,count=match.groups()
                if scene not in SCENES or not 1<=int(count)<=20:
                    continue
                out=destination/f"{scene}-{int(count):02}-{kind}.png"
                out.write_bytes(source.extractfile(member).read())
                pairs.setdefault((scene,count),{})[kind]=out.name
                if len(pairs)==100 and all(len(files)==2 for files in pairs.values()):
                    break
        except (EOFError,tarfile.ReadError):
            pass
    if len(pairs)!=100 or not all(len(files)==2 for files in pairs.values()):
        raise RuntimeError("Input did not contain all 100 selected RealBlur-J capture pairs")
    with (destination/"labels.csv").open("w",newline="") as labels:
        writer=csv.DictWriter(labels,fieldnames=["path","label","session","moment","split"])
        writer.writeheader()
        for (scene,count),pair in sorted(pairs.items()):
            for kind,label in (("gt","sharp"),("blur","blurry")):
                writer.writerow(dict(path=pair[kind],label=label,session=scene,moment=count,split=SCENES[scene]))
    return dict(photos=200,pairs=100,scenes=SCENES)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("archive",type=Path)
    parser.add_argument("destination",type=Path)
    args=parser.parse_args()
    print(json.dumps(prepare(args.archive,args.destination),indent=2))
