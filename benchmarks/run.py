"""Local-only benchmark. Never exports image paths or per-image embeddings."""
import argparse
import csv
import json
import math
import platform
import resource
import statistics
import subprocess
import tempfile
import time
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageFilter

from engine.analysis import Analyzer
from engine.catalog import Catalog, now
from engine.model_store import ModelStore
from engine.moments import Moments
from engine.sharpness import classify, gray
from engine.thumbnails import decode


def interval(hits,n):
    if not n:
        return None
    mean=hits/n
    z=1.96
    denominator=1+z*z/n
    band=z*math.sqrt(mean*(1-mean)/n+z*z/(4*n*n))/denominator
    mid=(mean+z*z/(2*n))/denominator
    return dict(value=mean,n=n,numerator=hits,ci95=[max(0,mid-band),min(1,mid+band)])


def stats(predictions):
    count=lambda f:sum(f(label,pred) for label,pred in predictions)
    true=count(lambda label,pred:label=="blurry" and pred=="blurry")
    false=count(lambda label,pred:label=="sharp" and pred=="blurry")
    return dict(n=len(predictions),precision=interval(true,true+false),
                recall=interval(true,count(lambda label,_:label=="blurry")),
                false_reject=interval(false,count(lambda label,_:label=="sharp")),
                false_sharp=interval(count(lambda label,pred:label=="blurry" and pred=="sharp"),
                                     count(lambda label,_:label=="blurry")),
                review=interval(count(lambda _,pred:pred=="review"),len(predictions)),
                possible_blur=interval(count(lambda _,pred:pred=="possible_blur"),len(predictions)))


def local_set(index):
    seen={}
    with index.open(newline="") as fh:
        for row in list(csv.DictReader(fh)):
            key=(row["session"],row["moment"])
            partition=row["split"]
            if partition not in ("calibration","holdout") or seen.setdefault(key,partition)!=partition:
                raise ValueError("Splits must be calibration/holdout and must keep each moment intact")
            if row["label"] not in ("sharp","blurry"):
                raise ValueError("Labels must be manually checked sharp/blurry")
            image,source=decode(index.parent/row["path"])
            yield partition,row["label"],image,source


def provisional(folder):
    for part,name in (("calibration","astronaut.png"),("holdout","hopper.jpg")):
        image,source=decode(folder/name)
        yield part,"sharp",image,source
        for r in (1.7,2.8,4.4,7.5,12,18):
            yield part,"blurry",image.filter(ImageFilter.GaussianBlur(r)),source
        matrix=np.zeros((19,19),dtype=np.float32)
        matrix[9,:]=1/19
        yield part,"blurry",Image.fromarray(cv2.filter2D(np.asarray(image),-1,matrix)),source


def metadata_perf():
    with tempfile.TemporaryDirectory() as tmp:
        folder=Path(tmp).resolve()
        library=folder/"library"
        library.mkdir()
        c=Catalog(folder/"catalog")
        m=Moments(c)
        sid=c.create_session(str(library),"10,000 EXIF rows")["id"]
        with c.write() as db:
            db.executemany("""INSERT INTO photos(id,session_id,path,filename,capture_time,domain,decode_status,availability)
                              VALUES(?,?,?,?,?,'utc','ready','present')""",
                           ((f"photo{i:05}",sid,str(library/f"{i:05}.jpg"),f"{i:05}.jpg",
                             1700000000000000+i*750000+(i//5)*4200000) for i in range(10000)))
        times=[]
        for gap in (3,.5,3,60,3,8,3,1,3,4):
            begin=time.perf_counter()
            m.update(sid,gap,remember=False)
            times.append((time.perf_counter()-begin)*1000)
        begin=time.perf_counter()
        page=c.list_photos(sid,limit=120)
        rows=0
        while page["cursor"]:
            rows+=len(page["items"])
            page=c.list_photos(sid,cursor=page["cursor"],limit=120)
        rows+=len(page["items"])
        return dict(photos=rows,moments=len(m.list(sid)["items"]),regroup_ms=dict(
                    median=round(statistics.median(times),2),max=round(max(times),2)),
                    keyset_full_walk_ms=round((time.perf_counter()-begin)*1000,2))


def run(args):
    samples=(local_set(args.labels) if args.labels else provisional(args.public))
    modeldir=ModelStore(args.models)
    if not all(m["installed"] for m in modeldir.list(True) if not m["optional"]):
        raise ValueError("Benchmark requires all mandatory model files with valid hashes")
    analyzer=Analyzer(modeldir)
    results={"calibration":[], "holdout":[]}
    warm=[]
    for split,label,image,source in samples:
        pixels=gray(image)
        start=time.perf_counter()
        lap=float(cv2.Laplacian(pixels,cv2.CV_32F).var())
        baseline_ms=(time.perf_counter()-start)*1000
        start=time.perf_counter()
        result=analyzer.analyze(image,source)
        elapsed=(time.perf_counter()-start)*1000
        warm.append(elapsed)
        results[split].append(dict(label=label,lap=lap,score=result["score"],confidence=result["confidence"],
                                   quality=result["quality"],reasons=result["reasons"],baseline_ms=baseline_ms))
    if not all(results.values()):
        raise ValueError("Provide at least one sample in each split")
    # Baseline threshold uses the calibration split only.
    cutoffs=sorted({row["lap"] for row in results["calibration"]})
    cutoff=max(cutoffs,key=lambda v:(sum((r["lap"]<v)==(r["label"]=="blurry") for r in results["calibration"]),-v))
    evaluated={}
    for partition,records in results.items():
        evaluated[partition]={
          "opencv_global":stats([(r["label"],"blurry" if r["lap"]<cutoff else "sharp") for r in records]),
          "roi_without_iqa":stats([(r["label"],classify(r["score"],
             r["confidence"]/.9 if r["quality"] is not None and r["quality"]<3.1 and r["score"]>=42 else r["confidence"],
             18,reasons=r["reasons"])) for r in records]),
          "hybrid":stats([(r["label"],classify(r["score"],r["confidence"],18,reasons=r["reasons"])) for r in records]),
        }
    hot=warm[1:] or warm
    report=dict(
      dataset=args.dataset_name or ("local labeled photos" if args.labels else
                                   "provisional public-pair fixture; derivative blur, two adult photos"),
      system=dict(machine=platform.machine(),macos=platform.mac_ver()[0],
                  hardware=subprocess.check_output(["/usr/sbin/sysctl","-n","hw.model"],text=True).strip()),
      metrics=evaluated,global_opencv_calibration_threshold=cutoff,
      hybrid_latency_ms=dict(cold=round(warm[0],2),median_warm=round(statistics.median(hot),2),p95_warm=round(float(np.percentile(hot,95)),2)),
      peak_rss_mib=round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024**2,1),
      metadata=metadata_perf(),
    )
    print(json.dumps(report,indent=2))
    return report


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--models",type=Path,default=Path(".build/models"))
    parser.add_argument("--public",type=Path,default=Path(".build/public-fixtures"))
    parser.add_argument("--labels",type=Path,help="CSV with path,label,session,moment,split.")
    parser.add_argument("--dataset-name")
    run(parser.parse_args())
