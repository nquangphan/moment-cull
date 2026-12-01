# MomentCull benchmark report

Run on Mac16,8, Apple M4 Pro with 24 GB RAM, macOS 26.5.2, arm64. Model artifacts were verified against the manifest. The results are diagnostic and leave the 1.0 accuracy gate open.

## RealBlur-J holdout

The benchmark used 200 genuine sharp and motion-blurred photographs, 100 matched pairs in five scenes. Two scenes supplied 80 calibration images and three different scenes supplied 120 holdout images. The publisher supplied the long-exposure and synchronized sharp ground truth labels. The selected scenes primarily test real camera motion blur. Representative children's shoots require separate manual subject-focus labels. [Publisher dataset and CC BY 4.0 designation](https://huggingface.co/datasets/rimchang/RealBlur/tree/afdb28d4aeb7739bc326b181ded390d4e2ac21a3) · [Capture methodology](https://github.com/rimchang/RealBlur)

| Variant | Blurry precision, 95% CI | Blurry recall | Sharp false-reject rate, 95% CI | Review rate |
|---|---|---|---|---|
| Global OpenCV Laplacian | 46/66, 69.7% [57.8%, 79.4%] | 46/60, 76.7% | 20/60, 33.3% [22.7%, 45.9%] | 0/120 |
| ROI, no IQA | Undefined, zero suggestions | 0/60 | 0/60 [0%, 6.0%] | 104/120, 86.7% |
| Hybrid, Conservative default | Undefined, zero suggestions | 0/60 | 0/60 [0%, 6.0%] | 104/120, 86.7% |

This run provides no evidence that the default hybrid reaches the 98% suggestion-precision goal, the 1% false-reject goal, or adequate recall. NIMA ran with the original checkpoint. Its addition changed no decisions in this holdout. More representative and manually labeled focus cases are needed to calibrate and measure the ROI pipeline. [Full RealBlur-J measurements](realblur-arm64.json)

The two public adult portrait sources and their deterministic blur derivatives add a separate diagnostic, with one original identity in calibration and the other in holdout. The hybrid sent all eight holdout inputs to Review. [Portrait diagnostic](provisional-arm64.json)

## Reference-machine performance

| Workload | Result |
|---|---|
| 10,000 cached EXIF rows, persisted regroup | 57.57 ms median, 82.16 ms max over ten runs |
| 10,000 entries walked by 120-row cursor pages | 264.00 ms |
| Gallery sweep over 10,000 moment cards | 30 cards mounted at peak. 9.01 ms average frame interval and 16.7 ms p95 over 110 Chromium callbacks |
| RealBlur-J hybrid decode excluded | 5.99 s cold, 173.16 ms warm median, 191.82 ms p95 |
| Hybrid benchmark process peak RSS | 793.7 MiB |
| DINOv2, 20 timed samples over two public images | 14.73 ms median on CPU, 6.26 ms on Apple Metal. Minimum CPU-to-Metal embedding cosine 0.9999999 |

The gallery run used the loopback Chromium renderer through Playwright. The per-image 95% intervals use the Wilson method. Frames within a scene are correlated, so the intervals do not measure scene-level uncertainty. DINOv2 uses Apple Metal when available and falls back to CPU on unsupported operations. MediaPipe and NIMA run on CPU. [Device comparison](dino-device-arm64.json) · [Gallery measurement](gallery-arm64.json)

## Reproduction

Use the verified model directory and public fixture loader described in [verification](../docs/verification.md). These commands fetch only the publisher tarball prefix. Images stay in the ignored build directory.

```sh
mkdir -p .build
curl --fail --location --range 0-201326591 --max-filesize 201326592 \
  'https://huggingface.co/datasets/rimchang/RealBlur/resolve/afdb28d4aeb7739bc326b181ded390d4e2ac21a3/RealBlur.tar.gz?download=true' \
  -o .build/realblur-benchmark-prefix.tgz
.venv/bin/python benchmarks/realblur_fixture.py .build/realblur-benchmark-prefix.tgz .build/realblur-benchmark
PYTHONPATH="$PWD" .venv/bin/python benchmarks/run.py \
  --labels .build/realblur-benchmark/labels.csv --dataset-name 'RealBlur-J camera capture subset'
.venv/bin/python benchmarks/device.py
```

The SHA-256 of the downloaded 192 MiB prefix was `a692d17825bf613c9e243a4b930ef89b8f809ac854444f2104aedf3fdfc2b2fa`. The full archive is larger. The extractor accepts only the expected regular files from five named scenes.
