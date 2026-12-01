# MomentCull

An on-device macOS workspace for sorting and culling photo shoots by moment. [Tiếng Việt](README.md) · [Product specification](docs/MomentCull_Smart_Culling_Upgrade.md)

## Install and use

1. Open `artifacts/MomentCull.app` on an Apple Silicon Mac. From the DMG, drag MomentCull into Applications. The local build uses an ad hoc signature. macOS may require approving this individual app in Privacy & Security.
2. Open **Tùy chọn → Mô hình AI cục bộ** and download Face Landmarker, DINOv2 Small, and NIMA Technical. Each file is checked against a pinned SHA-256. Download NIMA Aesthetic for Best Shot ranking. The **Sẵn sàng ngoại tuyến** status means the required weights are verified. All analysis runs on-device.
3. Choose **Nhập thư mục** or drop a folder into the workspace. Name your session and choose whether to recurse and run analysis. The app catalogs the originals in place. Review thumbnails as soon as they appear.
4. Open a moment or switch to **Tất cả ảnh**. Cmd-click adds to the selection and Shift-click selects a range. On a single photo, scroll to zoom around the pointer and drag to pan. Open **So sánh** with two to four photos. At 100%, drag to pan all panes, or center on reliable eye landmarks.
5. Use **Khu vực lọc ảnh** to review suggestions in context. Keep, reject, and lock are catalog decisions. **Chuyển vào Thùng rác** lists the physical files and requires confirmation. **Nhật ký Thùng rác** can restore a file when macOS still has it in Trash. Choose a different filename if the destination exists.

Unknown capture times are kept together and identified in the inspector. Opt in to the CreateDate or file-modification fallback per session. If a library was moved or disconnected, use **Liên kết lại** or reconnect the volume. Select a problem file under **Lỗi tệp** to retry it. Removing a session affects catalog entries.

### Shortcuts

| Key | Action |
|---|---|
| Space and arrows | Preview and navigate |
| P / X / U | Keep / reject / unflag |
| C | Compare two to four selected photos |
| Cmd+A / Cmd+Z | Select filtered photos / undo catalog change |
| Delete | Open the Trash confirmation |

## Select and export photos

Use **Ảnh hỏng** for defect review and **Nhóm ảnh tương tự** inside a Moment for visual groups and Best Shots. Use export checkboxes for the originals to copy, then choose **Xuất ảnh đã chọn**. [Smart Culling workflow and verification](docs/smart-culling-release.md)

The Apple Silicon installer is `artifacts/MomentCull-1.2.0-arm64.dmg`.

## Build on macOS

Requires Xcode command-line tools, Rust/Cargo, Node 20.19+ or 22.12+, uv, and ExifTool. The reference machine is an Apple M4 Pro with 24 GB RAM and macOS 26.5.2. The reference toolchain uses Node 26.11.1 and Python 3.11.15.

```sh
brew install rust exiftool uv
./scripts/setup.sh
cd apps/desktop && npm run tauri -- dev
```

From the repository root, run `./scripts/package-macos.sh` to assemble the app with the embedded Python dependencies and ExifTool. Add `--dmg` for a disk image. See [verification and benchmark reproduction](docs/verification.md), [dependency notices](docs/third-party.md), and [model provenance](models/NOTICE.md).
