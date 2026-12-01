# Verification

For the current release, see [Smart Culling 1.2.0](smart-culling-release.md). The historical 1.1.0 measurements below document the previous similarity implementation.

## Commands

Run from the repository root. Only the fixture-download and model-install commands require the network.

```sh
./scripts/setup.sh
.venv/bin/python tests/fixtures/fetch_public.py
.venv/bin/python scripts/install_models.py .build/models
MOMENTCULL_TEST_VOLUME=1 MOMENTCULL_TEST_MODELS="$PWD/.build/models" uv run --no-sync pytest -q
cargo test --locked --manifest-path apps/desktop/src-tauri/Cargo.toml
npm run build --prefix apps/desktop
./scripts/package-macos.sh
cargo test --locked --manifest-path apps/desktop/src-tauri/Cargo.toml \
  packaged_engine_end_to_end_offline -- --ignored --nocapture
```

The packaged-runtime test invokes the Rust host's production sidecar launcher with the macOS sandbox denying network and writes outside app data. It uses copies of public photos in a temporary library, validates installed hashes and analysis output, requests a full-size image and comparison, then moves and restores a file using the same Rust and Foundation functions as the app. It compares the restored bytes. The smaller Rust unit tests cover file identity, symlinks, native Trash and destination collision protection.

The optional volume test creates, mounts, detaches, and reattaches a disposable APFS disk image. It uses no external or user-owned volumes.

For browser E2E, start `node tests/e2e/browser-server.mjs` and open `http://127.0.0.1:1421` in Playwright. Run the function in `tests/e2e/workflow.js` against an empty fixture server. This loopback-only test adapter supplies a temporary folder and connects the frontend to an actual isolated Python engine. Native Trash and picker interactions are excluded from the browser test and exercised by separate native verification. The test adapter is excluded from the production build. Use the server's `--large` option for the gallery workload on port 1422 and execute [the performance test](../tests/e2e/gallery-performance.js) in Playwright.

## Reproduce the benchmark

```sh
PYTHONPATH="$PWD" .venv/bin/python benchmarks/run.py > benchmarks/provisional-arm64.json
PYTHONPATH="$PWD" .venv/bin/python benchmarks/run.py --labels /absolute/path/to/labels.csv
```

The CSV columns are `path,label,session,moment,split`. Paths are relative to the CSV. Labels are `sharp` or `blurry`. Assign each moment to either `calibration` or `holdout`. Use independent shoots if available. The command emits aggregate metrics and keeps all images and embeddings local. The provisional benchmark uses two public adult portrait sources and deterministic blur derivatives. It is a runtime and conservative-threshold diagnostic. Representative release acceptance requires 200–500 rights-cleared photographs curated and labeled for the specified capture cases.

Photographic fixture sources are NASA's Eileen Collins portrait as distributed by scikit-image, the U.S. Navy's Grace Hopper portrait as distributed by Matplotlib, and the individual CC0 RAW fixture entries pinned in `tests/fixtures/fetch_public.py`. Generated fixture and model files are stored under the ignored `.build` directory.

Results from the reference Mac are in the [benchmark report](../benchmarks/report.md).

Closed-eye diagnostics use Jen B / Jennifer Bohmbach’s *Self Portrait – Eyes Shut* (CC BY 2.0) and Will Burgdorf’s *Portrait of a young woman with eyes closed* (public domain via Commons). The first fixture triggered the separate closure flag. The second was a false negative for closure detection. [Jen B source and license](https://commons.wikimedia.org/wiki/File:Self_Portrait_-_Eyes_Shut_(5329756763).jpg) · [Will Burgdorf source](https://commons.wikimedia.org/wiki/File:Will_Burgdorf_-_84a41db8e1.jpg)

## Similarity Engine 1.1.0

The release retains catalog data and app identity. SQLite migration 003 adds per-session similarity settings, versioned image features, cached pair signals and scores, persisted group membership, manual overrides, scan signatures and job options. Foreign keys and invalidation triggers clean up membership and affected pair results. The migration integration test loads a v2 catalog with a kept, locked photo and verifies the v3 data and foreign-key integrity.

### Reproduce locally

```sh
MOMENTCULL_TEST_VOLUME=1 MOMENTCULL_TEST_MODELS="$PWD/.build/models" .venv/bin/python -m pytest -q
CARGO_NET_OFFLINE=true cargo test --locked --manifest-path apps/desktop/src-tauri/Cargo.toml
UV_OFFLINE=1 CARGO_NET_OFFLINE=true ./scripts/package-macos.sh --dmg
CARGO_NET_OFFLINE=true cargo test --locked --manifest-path apps/desktop/src-tauri/Cargo.toml \
  packaged_engine_end_to_end_offline -- --ignored --nocapture
HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 .venv/bin/python -m benchmarks.similarity \
  --models .build/models --scale 10000
HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 .venv/bin/python -m benchmarks.similarity \
  --models .build/models --realblur .build/realblur-benchmark
HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 .venv/bin/python -m benchmarks.similarity \
  --models .build/models --manifest /absolute/path/to/labels.json
```

For Playwright, use `node tests/e2e/browser-server.mjs --similarity` and run [the similarity flow](../tests/e2e/similarity.js) on port 1424. Use `--large` and run [the similarity performance flow](../tests/e2e/similarity-performance.js) on port 1422. Both exercise the local engine. The packaged Rust test exercises local inference, exact and visual groups, guarded native Trash and byte-for-byte restore under the production sidecar sandbox.

For a custom benchmark, supply a JSON array of `{"path":"burst/frame-1.jpg","label":"burst-01"}` objects with paths relative to the manifest. Assign the same label to photos you expect the app to group and separate labels for meaningful composition or pose changes. The local benchmark computes exhaustive structural scores for the fixture set to measure candidate recall. Use a labeled subset for that comparison and `--scale 10000` for the larger index-only workload.

Python passed 31 tests with verified models and the disposable volume test enabled. Rust passed all three native tests, including the packaged offline sidecar, verified Trash and exact-byte restore. Playwright MCP passed the similarity workspace, 10,000-photo scrolling and existing desktop regression flows. The sandboxed Metal runtime emitted cache-write diagnostics during native verification and completed inference.

### Main source changes

| Area | Files |
|---|---|
| Similarity verification and grouping | `engine/similarity/{__init__,metrics,index,service}.py` |
| Storage, ingestion and quality integration | `engine/database/{003_similarity.sql,__init__.py}`, `engine/{catalog,jobs,analysis,moments,worker,file_actions}.py`, `engine/face_detection/__init__.py` |
| Desktop workspace and IPC | `apps/desktop/src/features/{Similarity,App,Viewer}.tsx`, `components/Gallery.tsx`, `stores/{bridge,strings}.ts`, `style.css`, and the Tauri `main.rs`, `native_files.rs` and `sidecar.rs` |
| Release and verification | Release manifests and lockfiles, `scripts/package-macos.sh`, `tests/integration/test_similarity.py`, the Playwright fixture and flows under `tests/e2e`, and `benchmarks/similarity.py` |

### Measured results on Apple M4 Pro

| Workload at 90% | Result |
|---|---|
| 24 public-photo fixtures, four source images with controlled compression, resolution, exposure, translation and blur variants | Candidate and final pair precision and recall each 100% on this fixture. All 60 labeled pairs within final groups. DINOv2 MPS 56.4 images/s and 557 MiB process peak with scale test included. |
| 200 RealBlur-J images, five scenes and 100 aligned sharp/blur pairs | Candidate recall 96.30% against exhaustive verification. All 100 aligned sharp/blur pairs found and scored at least 90. Final groups retained 93 of those pairs. |
| RealBlur-J pairs labeled by scene | Candidate precision 99.91% and recall 90.38%. Final precision 100%, recall 31.08% and zero cross-scene pairs grouped. Scene-level labels include broad same-scene comparisons. The all-pairs rule divides visually less consistent scenes into multiple groups. |
| RealBlur-J performance | 77.7 DINOv2 images/s, 73 ms candidate search, 1.78 s verification versus 11.22 s exhaustive verification, 1.79 ms median clustering during threshold sweeps, and 775 MiB process peak. |
| 10,000 synthetic hash/vector records | Index search 7.94 s with 54,657 candidates and all 9,999 injected neighbor pairs found. |
| 10,000 catalog records in Similar Photos | 0.95 s to the count in an isolated Playwright browser, 36 cards mounted at peak and 16.8 ms frame-interval p95 during scroll. Hard links to one permitted image back this fixture. |
| Seven-photo Playwright fixture | Threshold change to completed repaint in 303 ms, including the 200 ms debounce. |

The threshold sweeps used cached pair scores. The integration tests confirm that regrouping keeps the embedding and pair tables intact. [Public fixture and index results](../benchmarks/similarity-arm64.json) · [RealBlur-J results](../benchmarks/similarity-realblur-arm64.json)

The data covers controlled transforms and real sharp/motion-blur pairs. It contains limited independent burst, portrait-pose and expression labels. Large-library measurements cover index search and virtualized browsing. End-to-end initial scan time for 10,000 unique RAW or full-resolution images depends on file format, model availability and disk speed. Bounded candidate sets can miss eligible pairs, especially in dense bursts. All unknown pairs remain ineligible for automatic grouping. The benchmark tool measures this tradeoff against a local labeled shoot.
