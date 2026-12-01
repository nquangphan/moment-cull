"""Measure production culling signals, batch inference, and within-Moment grouping.

Custom labels are a JSON array with path, moment, label (expected similarity group),
and optional bad, preferred (human preference) and technical_reference flags.
"""
import argparse
import csv
import io
import json
import platform
import resource
import statistics
import sys
from collections import Counter,defaultdict
from itertools import combinations
from pathlib import Path
from time import perf_counter
from urllib.request import urlopen

from PIL import Image

from benchmarks.similarity import precision_recall
from engine.analysis import Analyzer
from engine.culling import DEFAULTS, order, ranking, verdict
from engine.model_store import ModelStore
from engine.similarity import EmbeddingModel
from engine.similarity.index import cluster, discover
from engine.similarity.metrics import describe_image, verify
from engine.thumbnails import decode


def human_preferences():
    """Crop the six published preference examples for private local analysis."""
    url = "https://gfx.cs.princeton.edu/gfx/pubs/Chang_2016_ATF/Represent.png"
    figure = Path(".build/triage-represent.png")
    if not figure.exists():
        with urlopen(url,timeout=30) as stream:
            figure.write_bytes(stream.read())
    with Image.open(figure) as source:
        rows = [
            (2,((3,6,175,114),(186,6,262,114),(272,6,444,114))),
            (0,((473,6,617,114),(627,6,777,114))),
            (1,((28,152,191,259),(201,152,364,258))),
            (1,((416,152,580,259),(589,152,753,259))),
            (0,((4,298,148,405),(158,298,238,405))),
            (0,((267,298,431,405),(441,298,604,405),(613,298,777,405))),
        ]
        return [(dict(moment=f"figure-{i}",label=f"figure-{i}",preferred=(j==winner)),source.crop(box).convert("RGB"),None)
                for i,(winner,crops) in enumerate(rows) for j,box in enumerate(crops)]


def realblur(data):
    with (data/"labels.csv").open() as stream:
        return [dict(path=r["path"],moment=r["moment"],label=r["session"],bad=r["label"]=="blurry",
                     technical_reference=r["label"]=="sharp")
                for r in csv.DictReader(stream)]


def input_rows(args):
    if args.preferences:
        return human_preferences()
    if args.realblur:
        path = args.realblur
        labels = realblur(path)
    else:
        path = args.manifest.parent
        labels = json.loads(args.manifest.read_text())
    return [(row,None,path/row["path"]) for row in labels]


def measure(args):
    analyzer=Analyzer(ModelStore(args.models))
    if not all(item["installed"] for item in analyzer.store.list(True)):
        raise ValueError("Install and verify all four models first.")
    items=input_rows(args)
    timings=[]
    prepared=[]
    rows=[]
    decoded=[]
    per_moment=defaultdict(list)
    for index,(truth,supplied,path) in enumerate(items):
        start=perf_counter()
        image,source = (supplied,"PNG") if path is None else decode(path, preview=False)
        decoded.append(perf_counter()-start)
        start=perf_counter()
        analysis=analyzer.analyze(image,source,aesthetic=True,defer_embedding=True)
        timings.append(perf_counter()-start)
        view=image.copy()
        view.thumbnail((640,640))
        prepared.append(view)
        phash,dhash,structure,aspect=describe_image(view)
        status,issues=verdict(analysis["bad_signals"],DEFAULTS)
        row=dict(id=index, phash=phash,dhash=dhash,structure=structure,aspect=aspect,roi=analysis["roi"],
                 capture_time=index*40000,domain="camera",content_hash=str(index), session_id="sample",
                 features=analysis["features"],bad_data=analysis["bad_signals"],bad_status=status,bad_issues=issues,
                 aesthetic=(analysis["aesthetic"]-1)*100/9,
                 truth=truth)
        row["ranking_score"],_=ranking(row,DEFAULTS)
        rows.append(row)
        per_moment[truth["moment"]].append(index)
    start=perf_counter()
    encoder=EmbeddingModel(analyzer.store.path("dino"))
    cold_dino=perf_counter()-start
    start=perf_counter()
    for offset in range(0,len(rows),8):
        for row,embedding in zip(rows[offset:offset+8],encoder.encode_batch(prepared[offset:offset+8])):
            row["embedding"]=embedding
    embedding_time=perf_counter()-start
    exhaustive={}
    candidate=set()
    all_true=set()
    calls=0
    discovery_ms=0.
    start=perf_counter()
    for members in per_moment.values():
        table=[rows[i] for i in members]
        begin=perf_counter()
        candidate.update(combinations(members,2) if len(members)<=64 else
                         {tuple(sorted((members[i],members[j]))) for i,hits in discover(table) for j in hits})
        discovery_ms+=(perf_counter()-begin)*1000
        for i,j in combinations(members,2):
            exhaustive[i,j]=verify(rows[i],rows[j])[0]
            calls+=1
            if rows[i]["truth"]["label"]==rows[j]["truth"]["label"]:
                all_true.add((i,j))
    verify_ms=(perf_counter()-start)*1000-discovery_ms
    edges={pair:exhaustive[pair] for pair in candidate}
    hits={pair for pair,score in exhaustive.items() if score >= args.threshold}
    latencies=[]
    for threshold in range(70,101):
        start=perf_counter()
        cluster(edges,threshold)
        latencies.append((perf_counter()-start)*1000)
    groups=cluster(edges,args.threshold)
    group_sets=groups+[[i] for i in sorted(set(range(len(rows)))-{i for g in groups for i in g})]
    grouped={pair for group in groups for pair in combinations(group,2)}
    scores={}
    for key in ("preferred","technical_reference"):
        labels={i for i,p in enumerate(rows) if p["truth"].get(key)}
        if not labels:
            continue
        labeled=[g for g in group_sets if len(g)>1 and set(g)&labels]
        winner=lambda g: min((rows[i] for i in g),key=order)["id"]
        labeled_moments=[g for g in per_moment.values() if set(g)&labels]
        scores[key]=dict(group_comparisons=len(labeled),group_agreement=sum(winner(g) in labels for g in labeled),
                         supplied_moments=len(labeled_moments),supplied_agreement=sum(winner(g) in labels for g in labeled_moments))
    bad_metrics={}
    if any("bad" in row["truth"] for row in rows):
        labeled={i for i,p in enumerate(rows) if "bad" in p["truth"]}
        positives={i for i in labeled if rows[i]["truth"]["bad"]}
        for statuses in ({"bad"},{"bad","review"}):
            chosen={i for i in labeled if rows[i]["bad_status"] in statuses}
            bad_metrics["+".join(sorted(statuses))]=precision_recall(chosen,positives,len(labeled))
    p95=lambda xs: round(sorted(xs)[int(.95*(len(xs)-1))]*1000,2)
    return dict(hardware=platform.platform(),photos=len(rows),moments=len(per_moment),threshold=args.threshold,
                face_nima_opencv_cold_ms=round(timings[0]*1000,2),
                face_nima_opencv_warm_p95_ms=p95(timings[1:] or timings),decode_p95_ms=p95(decoded),
                dino=dict(device=encoder.device,load_ms=round(cold_dino*1000,2),batch_ms_per_photo=round(embedding_time*1000/len(rows),2)),
                peak_rss_mib=round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/(2**20 if sys.platform=="darwin" else 1024),2),
                status=dict(Counter(row["bad_status"] for row in rows)),bad_metrics=bad_metrics,
                face_photos=sum(bool(row["roi"]["faces"]) for row in rows),similarity=dict(
                    scored_pairs=calls,groups=len(groups),candidate_recall=precision_recall(candidate,hits,calls),
                    groups_vs_labels=precision_recall(grouped,all_true,calls),discovery_ms=round(discovery_ms,2),
                    verification_ms=round(verify_ms,2),cached_regroup_median_ms=round(statistics.median(latencies),3),
                    cached_regroup_max_ms=round(max(latencies),3)),
                best_shot=scores)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    source=parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--manifest",type=Path)
    source.add_argument("--realblur",type=Path)
    source.add_argument("--preferences",action="store_true")
    parser.add_argument("--models",default=Path(".build/models"),type=Path)
    parser.add_argument("--threshold",default=90,type=int,choices=range(70,101))
    args=parser.parse_args()
    print(json.dumps(measure(args),indent=2))
