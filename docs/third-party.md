# Third-party components

Model sources, revisions, exact hashes, sizes, and weights terms are in models/manifest.json and models/NOTICE.md. MomentCull’s intended use here is personal. Noncommercial terms are eligible for local model evaluation. The exact checkpoint terms and upstream provenance still apply. TOPIQ-Face and LIQE were evaluated in an isolated runtime. [Personal-use IQA benchmark](../benchmarks/personal-iqa.md) NIMA Technical is the independently installed IQA component. NIMA Aesthetic contributes to photo ranking.

Runtime distributions retain the license files shipped with their pinned wheels. Main component terms:

| Component | License |
|---|---|
| CPython | PSF-2.0 and bundled notices |
| Tauri, Tauri JS and Rust plugins | Apache-2.0 OR MIT |
| React, Radix UI, Tailwind CSS, TanStack Virtual, shadcn/ui | MIT |
| Lucide | ISC |
| OpenCV and contributed modules | Apache-2.0 with bundled notices |
| MediaPipe | Apache-2.0 |
| Pillow | MIT-CMU, HPND and bundled notices |
| macOS ImageIO for HEIC/HEIF | Apple system framework supplied by macOS |
| rawpy and LibRaw | MIT for rawpy, LibRaw distributed under LGPL-2.1 or CDDL-1.0 |
| PyTorch | BSD-3-Clause and bundled notices |
| Transformers, Keras | Apache-2.0 |
| h5py and HDF5 | BSD-3-Clause, HDF5 license and bundled notices |
| ExifTool | Same terms as Perl, Artistic License or GPL |
| SQLite | Public domain |

MomentCull adapts the MIT-licensed shadcn/ui Radix dialog registry to its desktop styles. [Source revision](https://github.com/shadcn-ui/ui/blob/c257f688cf4de7ec10cc1be84cad29cd4631182c/apps/v4/registry/bases/radix/ui/dialog.tsx) · [License](LICENSE-shadcn-ui.txt)

## Similarity groups in 1.1.0

The upgrade introduced zero dependencies and zero model checkpoints. It reuses Apache-2.0 DINOv2 Small and MediaPipe model weights, the existing PyTorch and Transformers runtime, OpenCV, NumPy, Pillow and SQLite. The local grouping and scoring are implemented in the MomentCull engine.

## Smart Culling in 1.2.0

The upgrade adds ImageHash 4.3.2 (BSD-2-Clause) and scikit-image 0.25.2 (BSD and bundled notices). The locked runtime includes their required scipy, PyWavelets, imageio, lazy-loader, NetworkX and tifffile wheels. The package includes distribution notices. [ImageHash license](https://github.com/JohannesBuchner/imagehash/blob/master/LICENSE) · [scikit-image license](https://github.com/scikit-image/scikit-image/blob/v0.25.2/LICENSE.txt)
