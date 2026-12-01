# MomentCull

Ứng dụng macOS để duyệt và lọc ảnh theo khoảnh khắc ngay trên máy. [English README](README.en.md) · [Đặc tả sản phẩm](docs/MomentCull_Smart_Culling_Upgrade.md)

## Cài và chạy

1. Mở `artifacts/MomentCull.app` trên máy Mac Apple Silicon. Nếu dùng bản DMG, kéo MomentCull vào Applications. Bản build cục bộ dùng chữ ký ad hoc. macOS có thể yêu cầu xác nhận mở riêng ứng dụng qua Privacy & Security.
2. Trong **Tùy chọn → Mô hình AI cục bộ**, tải MediaPipe Face Landmarker, DINOv2 Small và NIMA Technical. App kiểm tra kích thước và SHA-256. Tải NIMA Aesthetic để xếp hạng Best Shot. Khi thấy **Sẵn sàng ngoại tuyến**, có thể ngắt mạng.
3. Chọn **Nhập thư mục** hoặc thả thư mục ảnh vào cửa sổ. Đặt tên buổi chụp, chọn có duyệt thư mục con và có chạy AI sau khi nhập. Ảnh gốc được đọc tại chỗ. Có thể xem ảnh ngay khi ảnh thu nhỏ sẵn sàng.
4. Mở một khoảnh khắc hoặc **Tất cả ảnh**. Cmd-bấm để chọn nhiều ảnh, Shift-bấm để chọn một dải. Khi mở một ảnh, cuộn con lăn trên ảnh để thu phóng quanh con trỏ và kéo ảnh để di chuyển. Dùng **So sánh** với 2–4 ảnh. Ở 100%, kéo để di chuyển cùng lúc các ảnh. Nếu phát hiện mắt đủ tin cậy, dùng **Đến vùng mắt**.
5. Vào **Ảnh hỏng** để duyệt các dấu hiệu mất nét, rung nhòe và nhắm mắt. **Khu vực lọc ảnh** cho phép lọc thêm theo độ tin cậy và lý do. Quyết định giữ hoặc loại là trạng thái trong thư viện. **Chuyển vào Thùng rác** mở danh sách tệp vật lý và yêu cầu xác nhận. Dùng **Nhật ký Thùng rác** để khôi phục, nhập tên khác nếu tên gốc đã được dùng.

Ảnh không có thời gian đáng tin cậy đi vào nhóm riêng. Có thể cho phép CreateDate hoặc mtime tại tùy chọn buổi chụp. Với thiết bị bị rút, gắn lại thiết bị hoặc dùng **Liên kết lại**. Khi gặp lỗi tệp, chọn ảnh ở **Lỗi tệp** và dùng **Thử lại tệp**. Thao tác bỏ buổi chụp chỉ tác động đến thư viện.

### Phím tắt

| Phím | Thao tác |
|---|---|
| Space, các phím mũi tên | Xem trước, đi qua ảnh |
| P / X / U | Giữ / loại / bỏ cờ |
| C | So sánh 2–4 ảnh đang chọn |
| Cmd+A / Cmd+Z | Chọn ảnh trong bộ lọc / hoàn tác catalog |
| Delete | Mở duyệt và xác nhận chuyển Trash |

## Chọn và xuất ảnh

Trong **Ảnh hỏng**, lọc theo lỗi và xem mức độ tin cậy. Dùng **Nhóm ảnh tương tự** bên trong khoảnh khắc để so sánh và xem Best Shot. Checkbox xuất ảnh lưu theo ảnh. Nút **Xuất ảnh đã chọn** sao chép bản gốc sang thư mục riêng. [Hướng dẫn và kết quả xác minh 1.2.0](docs/smart-culling-release.md)

Bộ cài Apple Silicon nằm tại `artifacts/MomentCull-1.2.0-arm64.dmg`.

## Build trên macOS

Cần Xcode Command Line Tools, Rust/Cargo, Node 20.19+ hoặc 22.12+, uv và ExifTool. Máy tham chiếu dùng Apple M4 Pro, RAM 24 GB, macOS 26.5.2, Node 26.11.1 và Python 3.11.15.

```sh
brew install rust exiftool uv
./scripts/setup.sh
cd apps/desktop && npm run tauri -- dev
```

Tại thư mục gốc, chạy `./scripts/package-macos.sh` để tạo app kèm Python, thư viện và ExifTool, hoặc thêm `--dmg` để tạo DMG. Kiểm thử và ghi chú license nằm trong [hướng dẫn kỹ thuật](docs/verification.md) và [thông báo bên thứ ba](docs/third-party.md).
