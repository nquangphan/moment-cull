# MomentCull 1.2.0 — Smart Culling

The [Smart Culling specification](MomentCull_Smart_Culling_Upgrade.md) governs this release. The existing Tauri/React desktop app still uses the Python worker and the original SQLite catalog. Files stay in the folders where they were imported.

## Use

1. Open **Tùy chọn → Mô hình AI cục bộ** and download missing models once. MomentCull verifies their pinned SHA-256 hashes and performs inference offline.
2. Import a folder with analysis enabled, or run **Phân tích AI** on an existing session. The session remains browsable while the worker runs. Pause, resume, cancel or retry from the job controls.
3. Use **Ảnh hỏng** to review the specific defects and confidence. In a Moment, switch between the chronological grid and similarity groups. The group header shows the minimum score across its pairs, the Best Shot and any manual or provisional status.
4. Use the export checkbox on each photo. **Lựa chọn xuất** offers additive Best Shot, Top N and Good actions. It also offers deselect Bad, hide Bad and clear actions. The checkbox persists across restarts, filtering, and regrouping. It is independent of the photo selection used for comparison and of the keep, reject, and lock decisions.
5. **Xuất ảnh đã chọn** defaults to the entire session. Use **Lựa chọn xuất** inside a Moment or an open group for narrower scope. Choose a separate destination such as `Selected_Photos`, review the count and size, then confirm. RAW/JPEG companions are opt-in. The export dialog and history show item outcomes, support cancellation and retry, and link to the destination folder.

Space opens a preview. The arrow keys navigate photos and compare panes. S toggles export selection. B adds Best Shots in the active session or Moment. R or X rejects, P keeps, K toggles protection in the grid and C compares. E opens session export. Cmd+Z still undoes catalog edits.

## Analysis and persistence

| Component | Release behavior |
| --- | --- |
| Bad Photos | The existing OpenCV ROI and sharpness engine supplies eye, subject and global detail. The new pass measures directional blur using FFT and gradients in multiple regions. Eye geometry and blendshapes combine with adjacent frames within the same Moment and EXIF where available. Uncertain causes surface as Review. |
| Smile | MediaPipe returns per-face eye geometry and smile evidence in the same inference. The score uses both mouth smile coefficients, weighted by geometric reliability. Larger, central faces take precedence. Smile affects ranking only. |
| Similarity | DINOv2 Small uses aspect-preserving input and L2-normalized embeddings. ImageHash supplies pHash/dHash. scikit-image supplies SSIM with bounded translation alignment, weighted texture and composition signals. Scores use an internal 0–100 metric. Complete-linkage checks every pair. Moments of up to 64 photos verify every available pair. Larger Moments use bounded DINO, hash and time-assisted candidate batches. |
| Best Shot | The score normalizes the weights over applicable signals. Good outranks Review, which outranks Bad. Capture time and photo ID break ties. Singletons are eligible. A recommendation from an all-Bad group carries a warning and requires an explicit opt-in for additive bulk selection. |
| Export | A destination-scoped macOS worker validates catalogued identity and the output hash. It copies bytes through a temporary file, then finalizes with an exclusive atomic rename. Existing identical content is skipped, and a distinct collision gets a numbered name. Cancellation retains committed files. The export history also excludes selected export folders during future recursive imports. |

SQLite migration 004 backs up older catalogs before a transactional migration. It retains sessions, photo IDs, existing analysis, keep/reject/protect decisions, same-Moment similarity data and valid manual overrides. The migration removes stale cross-Moment pair records and invalidates derived groups. It adds fingerprinted diagnostics, scoped membership checks, persistent export selections, and a job/item journal. The new preprocessing invalidates v1.1 visual vectors. After the first upgrade scan, ranking or threshold changes use cached signals and vectors. Changing Moment boundaries invalidates only affected pair indexes and recomputes missing pairs for those Moments.

The app reuses the verified MediaPipe Face Landmarker float16/1, Meta `facebook/dinov2-small` revision `ed25f3a31f01632728cabb09d1542f84ab7b0056`, and idealo NIMA MobileNet checkpoints at revision `dceaf7c2d218bc6e80b21d6e147e3b56a21b7f31`. The pinned checkpoints use Apache 2.0. NIMA Aesthetic uses `weights_mobilenet_aesthetic_0.07.hdf5`, 224×224 RGB in [-1,1], and 10 rating probabilities. The expected rating maps to 0–100 via `(mean - 1) × 100 / 9`. NIMA Technical remains available to the original quality engine. [Model manifest](../models/manifest.json) · [Licenses and notices](third-party.md)

### Changed files

| Area | Files |
| --- | --- |
| Analysis, ranking and models | `engine/analysis.py`, `engine/culling.py`, `engine/sharpness/`, `engine/face_detection/`, `engine/quality_assessment/`, `models/manifest.json` |
| Similarity, jobs and storage | `engine/similarity/`, `engine/moments.py`, `engine/jobs.py`, `engine/catalog.py`, `engine/database/004_smart_culling.sql`, `engine/database/__init__.py` |
| Export and IPC | `engine/export.py`, `engine/worker.py`, `apps/desktop/src-tauri/src/main.rs`, `apps/desktop/src-tauri/src/sidecar.rs` |
| Review and export UI | `apps/desktop/src/features/{App,Settings,Similarity,Viewer,ExportSelection}.tsx`, `apps/desktop/src/components/Gallery.tsx`, `apps/desktop/src/stores/`, `apps/desktop/src/style.css` |
| Verification and packaging | `tests/integration/`, `tests/e2e/`, `benchmarks/smart_culling.py`, `benchmarks/hdrplus_fixture.py`, release manifests and locks, both READMEs, and the third-party notices |

## Build and verify

```sh
./scripts/setup.sh
.venv/bin/python tests/fixtures/fetch_public.py
.venv/bin/python scripts/install_models.py .build/models
MOMENTCULL_TEST_VOLUME=1 MOMENTCULL_TEST_MODELS="$PWD/.build/models" .venv/bin/python -m pytest -q
npm run build --prefix apps/desktop
./scripts/package-macos.sh --dmg
CARGO_NET_OFFLINE=true cargo test --locked --manifest-path apps/desktop/src-tauri/Cargo.toml -- --include-ignored
cd artifacts && shasum -a 256 -c MomentCull-1.2.0-arm64.dmg.sha256
```

From the root, run the Playwright servers with `node tests/e2e/browser-server.mjs` and optional `--smart`, `--similarity`, `--blur` or `--large`. The flows in `tests/e2e` use isolated catalogs and the real local engine. The native test exercises the production sandbox, verified checkpoints, original-copy export and Trash/Restore.

The release passed 41 Python tests, 3 Rust tests including the packaged offline test, and Playwright MCP flows for smart culling, similarity, the existing gallery and preview workflow, blur review and 10,000-photo browsing. The native test emitted Metal cache write warnings under the sandbox and completed inference.

### Benchmarks

Run the following from the root. Downloaded benchmark images stay under `.build` and are excluded from the app and installer.

```sh
.venv/bin/python -m benchmarks.hdrplus_fixture
.venv/bin/python -m benchmarks.smart_culling --manifest .build/hdrplus-bursts/labels.json
.venv/bin/python -m benchmarks.smart_culling --realblur .build/realblur-benchmark
.venv/bin/python -m benchmarks.smart_culling --preferences
.venv/bin/python -m benchmarks.similarity --models .build/models --realblur .build/realblur-benchmark
```

Apple M4 Pro, 24 GB RAM, macOS 26.5.2, DINOv2 MPS and NIMA CPU. Defaults were similarity 90/100, per-criterion sensitivity 50 and the six weights in the specification.

| Workload | Measured result |
| --- | --- |
| 110 DNG originals across 13 HDR+ bursts | 431 of 458 same-burst pairs were in an automatic group, yielding 94.1% recall. Since the benchmark supplied one label per Moment, it has no negative pairs. |
| 200 RealBlur-J images across five scenes | Bad precision 100%, recall 43%, with no false Bad flags on 100 sharp references. Including Review gives 80.6% precision, 83% recall, and 20 false positives. This cohort measures real captured blur in aggregate. |
| RealBlur-J grouping and ranking | Grouped 98 of 100 reference/blur pairs without mixing scenes. Best Shot agreed with the sharp reference for 97 of 98 grouped pairs. |
| Six published human-choice examples | Ranking agreed with 1 of 6 voted favorites when the series boundaries were supplied. The small, cropped publication images did not form automatic groups at 90. This measures a limited, pessimistic proxy for preference agreement. |
| 200 images placed into one dense Moment | Bounded discovery found 97.1% of pairs that scored at least 90 in the exhaustive run. Verification took 2.88 s versus 16.30 s exhaustive. Cached regroup median was 1.90 ms. |
| 10,000 catalog rows in Playwright | Similarity workspace reached the count in 982 ms, mounted 36 cards at peak and had a 17.6 ms scroll-frame p95. The browser workload uses hard-linked fixture images and measures browsing. |
| Seven-photo Playwright fixture | Threshold change to updated group count in 293 ms including debounce. |
| Runtime on fixtures | RealBlur-J analysis excluding decode and DINO warmed to a 301 ms p95. DINO batch inference averaged 6.61 ms per photo. Peak process RSS was approximately 1,303 MiB. |

[HDR+ result](../benchmarks/smart-hdrplus-arm64.json) · [RealBlur-J result](../benchmarks/smart-realblur-arm64.json) · [Human preference sample](../benchmarks/smart-preferences-arm64.json) · [Dense Moment result](../benchmarks/smart-dense-arm64.json) · [10,000-row browsing result](../benchmarks/smart-gallery-arm64.json)

Sources are the HDR+ Burst Photography Dataset (Hasinoff et al., CC BY-SA), RealBlur-J (Rim et al., CC BY 4.0), and Chang et al.’s six examples with published crowd preferences. The photo fixtures are attributed in [verification.md](verification.md). [HDR+ dataset](https://hdrplusdata.org/dataset.html) · [RealBlur](https://github.com/rimchang/RealBlur) · [Automatic Triage for a Photo Series](https://gfx.cs.princeton.edu/gfx/pubs/Chang_2016_ATF/)

### Limits

Static photos cannot establish intent or identify the cause of every blur. Low-light scenes, panning, intentional closures, oblique faces, and weak texture may yield Review or missed detections. The public samples do not establish per-criterion accuracy for sleeps, blinks, or candid group portraits. Best Shot agreement has not been measured against this catalog owner’s selections. The benchmark accepts a local JSON manifest with labels and optional `preferred` flags to measure that agreement offline. Dense candidate search trades recall for bounded work, with unknown pairs ineligible for automatic clustering. The 10,000-row test does not estimate ingestion time for 10,000 distinct full-resolution files.

The release is a native Apple Silicon app with an ad hoc signature. The local installer and SHA-256 receipt are in `artifacts/`. The migration and file-side effects were tested in isolated catalogs and fixture folders.
