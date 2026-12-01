"""Benchmark the local similarity engine with a JSON manifest or bundled public fixtures.

A custom manifest is a JSON array of {"path": "relative/to/manifest.jpg",
"label": "near-duplicate cluster"}. Give unrelated images unique labels.
"""
import argparse
import csv
from collections import defaultdict
from hashlib import sha256
from itertools import combinations
import io
import json
from pathlib import Path
import resource
import statistics
import sys
from time import perf_counter

from PIL import Image, ImageEnhance, ImageFilter
import numpy as np

from engine.model_store import ModelStore
from engine.similarity import EmbeddingModel
from engine.similarity.index import cluster, discover
from engine.similarity.metrics import describe_image, verify
from engine.thumbnails import decode


def variant_inputs(root):
    for path in sorted(root.iterdir()):
        if path.suffix.lower() not in {".png",".jpg",".jpeg"}:
            continue
        image, _ = decode(path)
        image.thumbnail((640,640))
        jpeg = io.BytesIO()
        image.save(jpeg,"JPEG",quality=38)
        yield from ((image,path.stem,"original"), (Image.open(jpeg).convert("RGB"),path.stem,"compression"),
                    (image.resize((max(1,image.width//2),max(1,image.height//2))),path.stem,"resized"),
                    (ImageEnhance.Brightness(image).enhance(1.13),path.stem,"exposure"),
                    (image.filter(ImageFilter.GaussianBlur(max(image.size)*.009)),path.stem,"blur"),
                    (image.transform(image.size,Image.Transform.AFFINE,(1,0,image.width*.018,0,1,-image.height*.012)),
                     path.stem,"minor movement"))


def precision_recall(predicted, positives, total):
    tp=len(predicted & positives)
    fp=len(predicted - positives)
    return dict(precision=tp/max(1,len(predicted)), recall=tp/max(1,len(positives)),
                false_positive_rate=fp/max(1,total-len(positives)), tp=tp, fp=fp,
                false_negatives=len(positives-predicted))


def candidates(rows):
    return {(min(i,j),max(i,j)) for i, neighbors in discover(rows) for j in neighbors}


def scale_test(n):
    rng = np.random.default_rng(501)
    vectors = rng.normal(size=(n,384)).astype("<f4")
    vectors /= np.linalg.norm(vectors,axis=1,keepdims=True)
    hashes = rng.integers(0,2**64-1,size=(n,2),dtype=np.uint64)
    rows=[]
    for i,vector in enumerate(vectors):
        # Index scale fixture. Two independent hash and vector signals with known neighbors.
        label=i//3
        rows.append(dict(embedding=vectors[label*3].tobytes(),phash=f"{hashes[label*3,0] ^ np.uint64(i%3):016x}",
                         dhash=f"{hashes[label*3,1]:016x}",capture_time=i*10_000_000,domain="utc",
                         content_hash=str(i),session_id="library"))
    start=perf_counter()
    found=candidates(rows)
    elapsed=perf_counter()-start
    expected={(i,j) for i in range(n) for j in range(i+1,min(n,3*(i//3+1)))}
    return dict(photos=n,seconds=elapsed,candidates=len(found),
                metrics=precision_recall(found,expected,n*(n-1)//2))


def run(args):
    if args.realblur:
        with (args.realblur/"labels.csv").open() as stream:
            entries = list(csv.DictReader(stream))
        source = [(args.realblur/entry["path"],entry["session"],entry["label"]) for entry in entries]
        images = [(decode(path, preview=True)[0],label,name) for path,label,name in source]
    elif args.manifest:
        entries = json.loads(args.manifest.read_text())
        images = [(decode(args.manifest.parent/entry["path"],preview=True,orientation=entry.get("orientation",1))[0],
                   entry["label"],entry["path"]) for entry in entries]
    else:
        images = list(variant_inputs(args.fixtures))
    if len(images)<2:
        raise ValueError("Provide at least two local labeled images")
    start=perf_counter()
    rows=[]
    for i,(image,label,name) in enumerate(images):
        phash,dhash,structure,aspect=describe_image(image)
        rows.append(dict(id=str(i),label=label,name=name,embedding=None,roi={},phash=phash,dhash=dhash,
                         structure=structure,aspect=aspect,capture_time=None,domain=None,
                         content_hash=sha256(image.tobytes()).hexdigest()+str(i),session_id="library"))
    descriptors=perf_counter()-start
    embedding_time = None
    if args.models:
        store=ModelStore(args.models)
        if not store.check("dino"):
            raise ValueError("A verified local DINOv2 is required for --models")
        encoder=EmbeddingModel(store.path("dino"))
        start=perf_counter()
        for i in range(0,len(rows),8):
            vectors=encoder.encode_batch([image for image,_,_ in images[i:i+8]])
            for row,vector in zip(rows[i:i+8],vectors):
                row["embedding"]=vector
        embedding_time=perf_counter()-start
    start=perf_counter()
    found=candidates(rows)
    search=perf_counter()-start
    start=perf_counter()
    exact={(i,j):verify(rows[i],rows[j])[0] for i,j in combinations(range(len(rows)),2)}
    exhaustive=perf_counter()-start
    start=perf_counter()
    cached={pair:verify(rows[pair[0]],rows[pair[1]])[0] for pair in found}
    verify_time=perf_counter()-start
    truth={pair for pair in exact if rows[pair[0]]["label"]==rows[pair[1]]["label"]}
    visually_similar={pair for pair,score in exact.items() if score>=args.threshold}
    start=perf_counter()
    groups=cluster(cached,args.threshold)
    cluster_time=perf_counter()-start
    final={pair for group in groups for pair in combinations(group,2)}
    latencies=[]
    for threshold in range(70,101):
        start=perf_counter()
        cluster(cached,threshold)
        latencies.append(perf_counter()-start)
    sizes=defaultdict(list)
    for i,j in truth:
        if rows[i]["name"]=="original":
            sizes[rows[j]["name"]].append(exact[i,j])
    result=dict(dataset=str(args.manifest or args.realblur or args.fixtures),photos=len(rows),threshold=args.threshold,
                dino=bool(args.models),device=encoder.device if args.models else None,descriptor_seconds=descriptors,
                embedding_seconds=embedding_time,embedding_photos_per_second=len(rows)/embedding_time if embedding_time else None,
                candidate_seconds=search,verify_seconds=verify_time,exhaustive_verify_seconds=exhaustive,
                clustering_seconds=cluster_time,regroup_median_ms=1000*statistics.median(latencies),
                regroup_max_ms=1000*max(latencies),
                labeled_candidate=precision_recall(found,truth,len(exact)),
                candidate_vs_exhaustive=precision_recall(found,visually_similar,len(exact)),
                final_groups=len(groups),final=precision_recall(final,truth,len(exact)),
                cache_regroup_inferences=0,cache_regroup_structural_comparisons=0,
                minimum_variant_scores={name:round(min(scores),2) for name,scores in sizes.items()})
    if args.realblur:
        paired = {(i,i+1) for i in range(0,len(source)-1,2) if
                  source[i][0].stem.rsplit("-",1)[0] == source[i+1][0].stem.rsplit("-",1)[0]}
        result["realblur_aligned_pairs"] = dict(pairs=len(paired),
            candidates=len(paired & found), passed_threshold=len(paired & visually_similar),
            grouped=len(paired & final))
    if args.scale:
        result["synthetic_index_scale"]=scale_test(args.scale)
    result["peak_rss_mib"]=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/(2**20 if sys.platform=="darwin" else 1024)
    return result


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    sources=parser.add_mutually_exclusive_group()
    sources.add_argument("--manifest",type=Path)
    sources.add_argument("--realblur",type=Path,help="Existing RealBlur-J fixture directory")
    parser.add_argument("--fixtures",type=Path,default=Path(".build/public-fixtures"))
    parser.add_argument("--models",type=Path)
    parser.add_argument("--threshold",type=int,default=90,choices=range(70,101),metavar="70–100")
    parser.add_argument("--scale",type=int,default=0)
    parser.add_argument("--output",type=Path)
    args=parser.parse_args()
    rendered=json.dumps(run(args),indent=2)+"\n"
    if args.output:
        args.output.write_text(rendered)
    print(rendered,end="")
