"""Compare the exact DINOv2 graph on CPU and Apple Metal."""
import argparse
import json
import statistics
import time
from pathlib import Path

import numpy as np
from PIL import Image
import torch
from transformers import Dinov2Model


def measure(model_dir, public, samples=20):
    torch.set_num_threads(4)
    model=Dinov2Model.from_pretrained(model_dir,local_files_only=True,use_safetensors=True).eval()
    pictures=[Image.open(public/filename).convert("RGB").resize((224,224)) for filename in ("astronaut.png","hopper.jpg")]
    batches=[torch.from_numpy((np.asarray(picture,dtype=np.float32)/255-np.array([.485,.456,.406],dtype=np.float32))/
                              np.array([.229,.224,.225],dtype=np.float32)).permute(2,0,1).unsqueeze(0)
             for picture in pictures]
    report={}
    reference=[]
    for device in ["cpu"]+(["mps"] if torch.backends.mps.is_available() else []):
        moved=model.to(device)
        timings=[]
        similarities=[]
        with torch.inference_mode():
            for step in range(samples+4):
                begin=time.perf_counter()
                output=moved(pixel_values=batches[step%len(batches)].to(device)).last_hidden_state[0,0].cpu()
                elapsed=time.perf_counter()-begin
                if step>=4:
                    timings.append(elapsed*1000)
                    if device=="cpu":
                        reference.append(output)
                    else:
                        similarities.append(float(torch.nn.functional.cosine_similarity(reference[step-4],output,dim=0)))
        report[device]=dict(median_ms=round(statistics.median(timings),2),p95_ms=round(float(np.percentile(timings,95)),2),
                            min_cpu_cosine=round(min(similarities),7) if similarities else None,pictures=len(pictures),timed_samples=samples)
    return report


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--models",type=Path,default=Path(".build/models/dino"))
    parser.add_argument("--public",type=Path,default=Path(".build/public-fixtures"))
    options=parser.parse_args()
    print(json.dumps(measure(options.models,options.public),indent=2))
