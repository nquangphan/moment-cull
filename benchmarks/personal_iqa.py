"""Compare personal-use IQA signals without changing production classification."""
import argparse
import csv
import contextlib
import hashlib
import json
import os
import statistics
import time
import sys
from unittest.mock import patch
from pathlib import Path

from PIL import Image, ImageFilter

CHECKPOINTS = {
    "liqe": ("liqe_koniq.pt", "404c1a20ccfa75658b01f6a36ae0cc004b0a0ca8f950f5335b9e9f6d9bf186a3"),
    "topiq": ("topiq_nr_cgfiqa_res50-0a8b8e4f.pth", "0a8b8e4f458c782301b9940e15699d2b5b8919252c973f52e7060d8070997898"),
}


def prepare_faces(output):
    from engine.face_detection import FaceModel
    model = FaceModel(Path(".build/models/face/face_landmarker.task"))
    output.mkdir(parents=True, exist_ok=True)
    with (output / "labels.csv").open("w", newline="") as labels:
        fields = ("path", "label", "session", "moment", "split")
        writer = csv.DictWriter(labels, fieldnames=fields)
        writer.writeheader()
        for split, name in (("calibration", "astronaut.png"), ("holdout", "hopper.jpg")):
            with Image.open(Path(".build/public-fixtures") / name) as source:
                image = source.convert("RGB")
            x1, y1, x2, y2 = model.analyze(image)[0]["box"]
            w, h = image.size
            for i, radius in enumerate((0, 1.7, 2.8, 4.4, 7.5, 12, 18)):
                frame = image.filter(ImageFilter.GaussianBlur(radius)) if radius else image
                crop = frame.crop((int(x1*w), int(y1*h), int(x2*w), int(y2*h)))
                filename = f"{split}-{i}.png"
                crop.resize((512, 512), Image.Resampling.BICUBIC).save(output / filename)
                writer.writerow(dict(path=filename, label="blurry" if i else "sharp",
                                     session=split, moment="portrait", split=split))


def scorer(model, weights, device):
    os.environ["TORCH_FORCE_WEIGHTS_ONLY_LOAD"] = "1"
    import torch
    torch.set_num_threads(4)
    if model == "nima":
        from engine.quality_assessment import NimaModel
        return NimaModel(next(Path(".build/models/quality").glob("*.hdf5"))).evaluate
    import numpy as np
    import pyiqa
    filename, expected = CHECKPOINTS[model]
    path = weights / filename
    with path.open("rb") as handle:
        if hashlib.file_digest(handle, "sha256").hexdigest() != expected:
            raise ValueError(f"Unexpected checkpoint hash for {path.name}")
    with contextlib.redirect_stdout(sys.stderr):
        if model == "liqe":
            from pyiqa.archs import liqe_arch
            from pyiqa.archs.clip_model import build_model
            params = torch.load(path, map_location="cpu", weights_only=True)["params"]
            backbone = {key.removeprefix("clip_model."): value for key, value in params.items()
                        if key.startswith("clip_model.")}
            # Initialize from the fine-tuned checkpoint itself, without a base CLIP download.
            def load_backbone(*_args, **_kwargs):
                return build_model(backbone).float()
            with patch.object(liqe_arch, "load", load_backbone):
                metric = pyiqa.create_metric("liqe", device=device, pretrained_model_path=str(path))
        else:
            metric = pyiqa.create_metric("topiq_nr-face", device=device, pretrained_model_path=str(path),
                                         model_name="external_face_crop", align_crop_face=False, backbone_pretrain=False)
    def predict(image):
        data = torch.from_numpy(np.array(image)).permute(2, 0, 1).float().div(255).unsqueeze(0)
        return float(metric(data).item())
    return predict


def measure(predict, labels):
    with labels.open(newline="") as handle:
        rows = list(csv.DictReader(handle))
    for row in rows:
        with Image.open(labels.parent / row["path"]) as image:
            frame = image.convert("RGB")
        start = time.perf_counter()
        row["score"] = predict(frame)
        row["ms"] = (time.perf_counter() - start) * 1000
    calibration = [row for row in rows if row["split"] == "calibration"]
    holdout = [row for row in rows if row["split"] == "holdout"]
    threshold = min(row["score"] for row in calibration if row["label"] == "sharp")
    sharp = [row for row in holdout if row["label"] == "sharp"]
    blurry = [row for row in holdout if row["label"] == "blurry"]
    true = sum(row["score"] < threshold for row in blurry)
    false = sum(row["score"] < threshold for row in sharp)
    auc = sum((a["score"] > b["score"]) + .5*(a["score"] == b["score"])
              for a in sharp for b in blurry) / (len(sharp)*len(blurry))
    pair_count = pair_wins = 0
    for a in sharp:
        for b in blurry:
            if (a["session"], a["moment"]) == (b["session"], b["moment"]):
                pair_count += 1
                pair_wins += a["score"] > b["score"]
    return dict(calibration=len(calibration), holdout=len(holdout), threshold=threshold,
                true_blurry=true, blurry_count=len(blurry), false_rejects=false, sharp_count=len(sharp),
                auc=auc, matched_comparisons=pair_count, matched_wins=pair_wins, median_warm_ms=statistics.median(row["ms"] for row in rows[1:]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--prepare-faces", type=Path)
    parser.add_argument("--weights", type=Path, default=Path(".build/iqa-weights"))
    parser.add_argument("--model", choices=("nima", "liqe", "topiq"))
    parser.add_argument("--device", default="cpu")
    parser.add_argument("--labels", type=Path)
    args = parser.parse_args()
    if args.prepare_faces:
        prepare_faces(args.prepare_faces)
    else:
        result = measure(scorer(args.model, args.weights, args.device), args.labels)
        print(json.dumps(dict(model=args.model, device=args.device, **result), indent=2))
