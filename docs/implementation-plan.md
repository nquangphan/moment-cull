# MomentCull 1.0 implementation plan

MomentCull.md owns all release requirements. These phases are internal and lead to one release.

## Environment and interfaces

Reference system is an Apple M4 Pro, 24 GB RAM, macOS 26.5.2 arm64, Xcode 26.4, Node 26.11.1 and CPython 3.11.15. Install the missing Rust toolchain and ExifTool using Homebrew. Resolve and lock the actual React/Tauri and Python dependency graph. Intel is conditional on dependency compatibility and access to a reference Mac.

- Use the request and event APIs in [Tauri Calling Rust](https://v2.tauri.app/develop/calling-rust/) and [Tauri Events](https://v2.tauri.app/develop/calling-frontend/), native folder dialogs, and Rust window drop events. Use local, versioned JSON lines for the child process. Grant scope through native user actions, with no frontend shell access.
- Follow [Apple FileManager Trash](https://developer.apple.com/documentation/foundation/filemanager/trashitem(at:resultingitemurl:)) and the [objc2 Rust bindings](https://docs.rs/objc2-foundation/latest/objc2_foundation/struct.NSFileManager.html). Journal intent and the returned URL independently. Never guess a Trash path or fall back to deletion.
- Check separately the [DINOv2 Small release](https://huggingface.co/facebook/dinov2-small), [MediaPipe Face Landmarker](https://ai.google.dev/edge/mediapipe/solutions/vision/face_landmarker/python), [IQA-PyTorch model terms](https://github.com/chaofengc/IQA-PyTorch) and candidate alternative quality models. Record exact artifact hashes and terms before enabling installation or redistribution.

## 1. Catalog and desktop shell

Create WAL migrations and a catalog writer. Connect native folder authorize and drag/drop to resumable import, orientation-normalized thumbnails, EXIF with provenance, file errors and session management. Use ImageCms and Pillow decoder registration, LibRaw RAW preview/full decode, and ExifTool stay-open. Add typed, versioned process framing and restart-safe job states. Verify with real file fixtures and unit tests for timezone/subseconds, cache identity and decoder errors.

## 2. Photo workspace and moments

Implement stable time-domain grouping, cursor list operations and persisted manual cuts, joins and covers. Connect the virtualized gallery, timeline, search, filters, session tools and undo. Verify session reload and test maximum gallery and regroup workload with 10,000 metadata entries.

## 3. Local analysis and calibration

Verify deterministic artifact installation and smoke-test offline. Implement multi-scale and ROI signals, face/eye and blink inference, difficult-image quality analysis, embedding/similarity, optional aesthetic ranking, cached sensitivity and smart grouping. Implement calibration/holdout benchmarking by session or moment. Report precision, false rejects, review rate, interval estimates and model latency/RAM using real labeled photos. Keep limited fixtures and their measurements clearly identified when the full rights-cleared target corpus is unavailable.

## 4. Compare and file safety

Connect the viewer, 100% synchronized pixel zoom, landmarks, selection/decisions and rejection filters. Protect kept/locked, covers and last photos from automatic selection. Implement versioned preview tokens, full physical-file preview, Rust native Trash, restore collision handling, identity validation and recovery journal. Test stale and changed files, path/symlink scope, partial failures and restore against temporary fixture copies only.

## 5. Package and verify the single release

Run unit, integration and Playwright workflows, disconnected complete workflow, 10,000-entry benchmark and native bundle launch. Document dependency and model licenses, setup, install, limitations and use in Vietnamese and English. Do not mark release complete until all Definition of Done evidence exists.

## 1.1.0 Similarity upgrade

The audit identified the existing SHA-256 and thumbnail caches in `Jobs` and `Catalog`, the DINOv2 runtime shared with `Analyzer`, the timestamp-only Moment Engine, and the Rust file journal preflight and restore. The release integrates these components in four steps.

1. Add migration 003 and persist descriptors, model revisions, sparse signal caches, scope settings, group snapshots and overrides.
2. Add bounded candidate search, contrast-normalized structure verification and deterministic all-pairs eligibility. Connect the background job stages to import, retry and restart.
3. Add the virtualized Similar Photos and Exact Duplicates workspaces, scoped search, moment views, ranked selection and existing full-resolution comparison. Route every similarity Trash request through the existing journal with group and moment survivor checks.
4. Run fixture, migration, native, browser and offline packaging verification. Record representative fixture and scale results alongside reproducible local benchmark commands.

The implementation and observed limitations are in [the verification report](verification.md#similarity-engine-110).
