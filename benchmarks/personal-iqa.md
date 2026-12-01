# IQA evaluation for personal use

Both published checkpoints ran on the Apple M4 Pro while the benchmark process was denied network access. The IQA-PyTorch runtime was 0.1.16 in a separate environment. The checkpoint repository identifies CC BY-NC-SA 4.0 and notes the need to check original sources. The IQA-PyTorch runtime terms permit personal noncommercial experiments. [Runtime terms](https://github.com/chaofengc/IQA-PyTorch/blob/main/LICENSE) · [Pinned checkpoints](https://huggingface.co/chaofengc/IQA-PyTorch-Weights/tree/f480f1d8f73dfa374670097cb4098d4a13704165) · [LIQE upstream implementation](https://github.com/zwx8981/LIQE)

## Results

These are standalone quality scores. The score cutoff is the lowest sharp score in the calibration partition. The holdout is scored as-is. The columns show how a simple threshold would behave if used for rejection. The packaged app uses its separate hybrid logic.

| Model | Holdout | ROC AUC | Correct pair order | Blurry found | Sharp flagged | Warm median |
|---|---|---:|---:|---:|---:|---:|
| LIQE | RealBlur-J | 0.976 | 60/60 | 58/60 | 21/60 | 47.8 ms (mps) |
| NIMA | RealBlur-J | 0.597 | 36/60 | 15/60 | 12/60 | 106.2 ms (cpu) |
| TOPIQ | Adult portrait diagnostic | 1.000 | 6/6 | 6/6 | 0/1 | 84.8 ms (cpu) |
| NIMA | Adult portrait diagnostic | 0.833 | 5/6 | 6/6 | 1/1 | 112.0 ms (cpu) |

RealBlur-J compares genuine motion-blur captures with synchronized sharp frames, with whole scenes held out. LIQE is the stronger candidate for ordering matched photos for review. The absolute LIQE cutoff flags too many sharp photos for automated selection. The TOPIQ-Face diagnostic has one held-out adult portrait and six blur derivatives of that same image. It supports further portrait testing but gives no reliable estimate of false rejects in children's shoots. The local app bundle still uses the existing NIMA pipeline. [Raw measurements](personal-iqa-arm64.json)

## Reproduction

Use the verified fixture and model directories from the [main benchmark](report.md). In a separate Python 3.11 environment, install the benchmark dependencies with `uv pip install --python .build/iqa-eval/bin/python -r benchmarks/personal-iqa-requirements.txt`. Download `liqe_koniq.pt` and `topiq_nr_cgfiqa_res50-0a8b8e4f.pth` from the pinned weights revision into `.build/iqa-weights/`. The [benchmark runner](personal_iqa.py) verifies both hashes and uses weights-only loading.

Generate face crops with `PYTHONPATH="$PWD" .venv/bin/python benchmarks/personal_iqa.py --prepare-faces .build/personal-iqa-faces`. The TOPIQ-Face experiment uses MediaPipe crops directly, so the benchmark does not fetch a second face detector. LIQE initializes its CLIP graph from the fine-tuned local checkpoint.

Run the following commands at the repository root to reproduce the two challenger measurements while blocking network access. The NIMA baseline uses the same inputs with the app’s `.venv/bin/python`, `PYTHONPATH="$PWD"`, and `--model nima`.

```sh
export TORCH_HOME="$PWD/.build/iqa-cache"
export HF_HUB_OFFLINE=1
/usr/bin/sandbox-exec -p '(version 1) (allow default) (deny network*)' \
  .build/iqa-eval/bin/python benchmarks/personal_iqa.py \
  --model liqe --device mps --labels .build/realblur-benchmark/labels.csv
/usr/bin/sandbox-exec -p '(version 1) (allow default) (deny network*)' \
  .build/iqa-eval/bin/python benchmarks/personal_iqa.py \
  --model topiq --labels .build/personal-iqa-faces/labels.csv
```
