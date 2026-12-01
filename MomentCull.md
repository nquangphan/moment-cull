# MomentCull — Master Product & Engineering Specification

**Release:** 1.0 — Full Feature Release\
**Target:** macOS desktop, Apple Silicon ưu tiên; Intel nếu dependencies tương thích.\
**Nguyên tắc:** Local-first, offline, miễn phí, không tài khoản, không subscription.

## 1. Mục tiêu và phạm vi release

Xây dựng ứng dụng desktop chuyên lọc ảnh sau buổi chụp, đặc biệt là ảnh trẻ em chụp liên tiếp. Hai chức năng cốt lõi: tự động chia toàn bộ buổi chụp thành khoảnh khắc theo thời gian EXIF và phát hiện ảnh mất nét để người dùng review, chọn và xóa hàng loạt an toàn.

Đây là **một release duy nhất chứa toàn bộ tính năng** mô tả dưới đây. Có thể triển khai nội bộ theo thứ tự phụ thuộc kỹ thuật, nhưng không chia tính năng thành V1/V2/V3 hoặc phát hành bản thiếu chức năng. Không đưa tính năng chỉnh màu, retouch, cloud sync hay mạng xã hội vào phạm vi.

## 2. Yêu cầu bắt buộc

- Không sử dụng API AI trả phí, Hugging Face hosted inference, cloud backend hoặc dịch vụ yêu cầu subscription.
- Tải pretrained weights miễn phí về máy; sau khi setup, mọi chức năng phải hoạt động khi ngắt mạng.
- Không gửi ảnh, thumbnail, metadata hoặc embedding ra ngoài; không telemetry mặc định.
- Không giới hạn số lượng ảnh bằng license phần mềm.
- Không chỉnh sửa, ghi đè hay xóa vĩnh viễn ảnh gốc. Mọi thao tác xóa cần xác nhận.
- Hỗ trợ JPEG, PNG, HEIC/HEIF và RAW phổ biến (CR2, CR3, NEF, ARW, RAF, DNG, ORF, RW2) trong phạm vi decoder thực tế; báo lỗi rõ ràng với file không hỗ trợ, không bỏ qua âm thầm.
- Giao diện dark mode, ưu tiên diện tích hiển thị ảnh, thao tác nhanh, hỗ trợ thư viện 10.000+ ảnh.

## 3. UX và màn hình

### 3.1 Workspace

```text
┌──────────────────────────────────────────────────────────────────────┐
│ MomentCull    Import Folder    Search    View    Scan progress       │
├─────────────────┬──────────────────────────────────┬─────────────────┤
│ Sessions        │ All Moments                      │ Inspector       │
│ All Moments     │ [Cover 01] [Cover 02] [Cover 03]  │ Session stats   │
│ All Photos      │ 08:30:12   08:32:05   08:34:21   │ Moment gap      │
│ Blurry Photos   │ 12 photos  18 photos  9 photos   │ Blur sensitivity│
│ Needs Review    │ [Cover 04] [Cover 05] [Cover 06]  │ AI explanation  │
│ Rejected        │                                  │ EXIF / metadata │
│ Timeline        │ Virtualized gallery              │                 │
├─────────────────┴──────────────────────────────────┴─────────────────┤
│ Offline · Progress       Select blurry    Reject    Move to Trash   │
└──────────────────────────────────────────────────────────────────────┘
```

### 3.2 Import và Sessions

Chọn folder hoặc kéo thả; tùy chọn recursive. Mỗi buổi chụp là một session có thể đặt tên, mở lại, rescan và loại bỏ khỏi catalog mà không xóa ảnh. Không copy ảnh gốc. Hiển thị ảnh ngay khi thumbnail và metadata sẵn sàng, không đợi AI hoàn tất. Có progress theo stage, pause/resume/cancel, lỗi từng file, retry. Khi file bị di chuyển, hỗ trợ relink.

### 3.3 All Moments — màn hình mặc định

- Grid toàn bộ khoảnh khắc theo thứ tự thời gian; mỗi card có cover ảnh nét nhất, khoảng thời gian, số ảnh, số ảnh nghi mất nét, cần review, đã reject.
- Sidebar timeline, click để điều hướng; thumbnail size slider; tìm kiếm theo tên file, thời gian, session.
- Điều chỉnh moment gap realtime từ 0.5–60 giây (mặc định 3 giây); không chạy lại AI.
- Gộp các nhóm liền kề, tách nhóm tại ảnh được chọn, đổi cover thủ công. Undo regroup; cảnh báo trước khi reset chỉnh sửa nhóm thủ công.
- Ảnh không có timestamp đáng tin cậy nằm trong nhóm riêng, có nhãn nguồn thời gian.

### 3.4 Moment Detail / All Photos

Grid ảnh trong nhóm hoặc toàn session; sort theo thời gian, tên file, độ nét; filter Sharp / Blurry / Needs Review / Unscanned / Rejected / Kept. Hiển thị filename, điểm nét, trạng thái, ảnh đại diện. Multi-select bằng Shift/Cmd; chọn tất cả ảnh đang lọc, bỏ chọn, invert selection. Double click mở viewer; zoom fit/100%, pan, xem EXIF, vùng mặt/mắt và lý do AI đánh dấu.

### 3.5 Compare Mode

So sánh 2–4 ảnh cạnh nhau; đồng bộ zoom/pan, zoom 100% pixel thật, chuyển vùng mắt tự động nếu có landmark đáng tin cậy; fallback zoom thủ công. Cho phép keep/reject ngay tại compare, chọn ảnh cover, chuyển ảnh bằng bàn phím.

### 3.6 Reject Center

Tập hợp ảnh nghi mất nét toàn buổi chụp, vẫn giữ ngữ cảnh moment. Có bộ lọc độ tin cậy, lý do lỗi và trạng thái. AI suggestion khác với manual reject và khác với selection. Cho phép chọn ảnh nghi mất nét trong nhóm hoặc toàn session; không chọn ảnh đã keep/locked, không tự động chọn hết ảnh trong bất kỳ moment nào. Preview danh sách và dung lượng trước khi chuyển Trash; xác nhận rõ phạm vi, số lượng file và cặp RAW/JPEG nếu có. Báo kết quả từng file, hỗ trợ khôi phục khi file còn trong Trash.

### 3.7 Settings và phím tắt

Moment gap, blur sensitivity, thumbnail/cache limit, worker count, model management, ngôn ngữ UI Việt/Anh, dark/light (dark mặc định). Phím tắt: Space preview, mũi tên điều hướng, P keep, X reject, U unflag, C compare, Cmd+A chọn ảnh trong view, Cmd+Z undo thao tác catalog. Delete chỉ mở xác nhận, không xóa ngay. Không dùng shortcut khi đang nhập text.

## 4. Kiến trúc

- Desktop: Tauri + Rust; frontend React + TypeScript + Tailwind CSS + shadcn/ui; virtualized gallery (TanStack Virtual hoặc tương đương).
- Engine: Python sidecar; OpenCV, MediaPipe, Pillow, rawpy/LibRaw, decoder HEIF phù hợp, ExifTool chạy persistent process nếu khả thi.
- AI runtime: PyTorch hoặc ONNX Runtime tùy model thực sự tương thích; CPU fallback bắt buộc, tăng tốc Apple Silicon nếu benchmark chứng minh lợi ích. Không giả định mọi model có bản ONNX chính thức.
- SQLite WAL; một writer được điều phối; thumbnail cache trên disk, memory LRU giới hạn.
- Rust quản lý filesystem permissions, native Trash, lifecycle sidecar, validation IPC. Không mở HTTP server public. IPC có schema, request ID, version, progress events và cancellation.
- Engine không có quyền thực hiện xóa file gốc. Rust chỉ xử lý thao tác file đã được người dùng xác nhận.

## 5. Metadata và Moment Engine

Ưu tiên EXIF DateTimeOriginal + SubSecTimeOriginal + OffsetTimeOriginal. Giữ timestamp gốc, timezone nếu có, độ chính xác và nguồn timestamp. Không tự giả định timezone cho ảnh thiếu offset; cảnh báo khi trộn nhiều camera có clock lệch. Fallback CreateDate rồi file time chỉ khi người dùng cho phép; ảnh không rõ thời gian vào nhóm riêng. Sort ổn định theo timestamp, filename, ID.

```python
def group_moments(photos, gap_seconds=3.0):
    ordered = sorted(photos, key=lambda p: (p.capture_time, p.filename, p.id))
    groups = []
    for p in ordered:
        if not groups or (p.capture_time - groups[-1][-1].capture_time).total_seconds() > gap_seconds:
            groups.append([])
        groups[-1].append(p)
    return groups
```

Hàm trên chỉ nhận ảnh đã có timestamp hợp lệ và cùng hệ thời gian so sánh. Thuật toán O(n log n) do sort; regroup O(n) khi đã sort. DINOv2 Small bổ trợ phát hiện chuyển cảnh hoặc ảnh gần trùng, không thay thế quy tắc thời gian mặc định. Có tùy chọn smart grouping; người dùng kiểm soát việc tách/gộp. Lưu manual overrides riêng và không làm mất khi rescan.

## 6. AI Engine — hybrid, miễn phí

| Thành phần | Vai trò | Nguồn |
|---|---|---|
| OpenCV | Laplacian, Tenengrad, edge spread, đặc trưng rung nhòe | https://github.com/opencv/opencv |
| MediaPipe | Face detection, face landmarks, mắt | https://github.com/google-ai-edge/mediapipe |
| TOPIQ-Face | Chất lượng vùng mặt, tín hiệu bổ trợ | https://github.com/chaofengc/IQA-PyTorch |
| LIQE | Chất lượng và distortion, phân tích ảnh khó | https://github.com/zwx8981/LIQE |
| DINOv2 Small | Embedding, similarity, near-duplicate, chuyển cảnh | https://huggingface.co/facebook/dinov2-small |
| NIMA hoặc IQA tương đương | Thẩm mỹ tùy chọn, không quyết định xóa | Chọn checkpoint sau kiểm tra license |

Các model trên là ứng viên, chưa được benchmark hay xác minh license từng checkpoint trong đặc tả này. Kiểm tra model card, code license, weights license, quyền redistribution, dependency license trước khi đóng gói. Pin version/revision và SHA-256; ưu tiên safetensors, không bật trust_remote_code mặc định. Nếu model không đáp ứng miễn phí/local/license hoặc không cải thiện benchmark, thay bằng model tương đương đã kiểm chứng; ghi lại lý do. Không yêu cầu LLM/VLM lớn chỉ vì đang thịnh hành.

### 6.1 Pipeline

1. Decode ảnh, chuẩn hóa EXIF orientation, color space, tạo thumbnail. RAW preview dùng để duyệt; khi cần đánh giá nét, dùng decode/crop đủ độ phân giải và ghi nguồn.
2. Fast scan: tính đặc trưng sharpness đa tỷ lệ; kiểm soát ảnh nhiễu, thiếu sáng, độ phân giải khác nhau.
3. Detect face và landmarks; crop vùng mắt, mặt ở độ phân giải phù hợp; đo độ nét từng ROI. Không lấy background làm tín hiệu quyết định cho chân dung.
4. Với nhiều mặt, đánh giá từng mặt, dùng chủ thể chính nếu xác định đáng tin cậy; nếu không chắc, đưa vào Review. Không nhận dạng danh tính trẻ em.
5. Không có mặt: dùng subject ROI hoặc vùng chi tiết có ý nghĩa; nếu chủ thể không xác định, không kết luận mất nét chỉ từ điểm toàn ảnh.
6. Deep scan ảnh khó bằng TOPIQ-Face/LIQE hoặc model thay thế đã benchmark. Chất lượng tổng thể không đồng nghĩa với độ nét.
7. So sánh ảnh tương đồng trong moment; kết hợp điểm tuyệt đối và tương đối. Không coi ảnh nét nhất trong nhóm toàn ảnh mờ là Sharp một cách máy móc.
8. Xuất score, confidence, ROI, reason codes, model version. Tách Sharp / Blurry / Needs Review / Unscanned / Error.

### 6.2 Scoring

Trọng số thử nghiệm cho chân dung: mắt 40%, mặt 30%, chủ thể 20%, toàn ảnh 10%. Chuẩn hóa từng đặc trưng bằng calibration dataset, không cộng trực tiếp raw Laplacian với điểm model. Khi thiếu ROI, điều chỉnh trọng số và giảm confidence. Điểm 0–100 chỉ là score đã hiệu chỉnh, không phải xác suất nếu chưa calibration.

Blur sensitivity thay đổi ngưỡng phân loại từ kết quả đã cache; chế độ Conservative mặc định. Lý do hiển thị: eye blur, face blur, motion blur suspected, missed focus suspected, low confidence, no reliable subject, low resolution. Nhãn lỗi là dự đoán, không khẳng định nguyên nhân quang học khi thiếu bằng chứng.

### 6.3 Tính năng AI đầy đủ trong release

- Phát hiện mất nét, rung nhòe, sai vùng focus; hỗ trợ kiểm tra mắt và mặt.
- Phát hiện nhắm/chớp mắt dựa trên landmark hoặc classifier đã kiểm chứng; tách nhãn khỏi blur, không tự reject.
- Near-duplicate detection bằng embedding và perceptual hash; không tự xóa ảnh gần giống.
- Đề xuất ảnh tốt nhất mỗi moment theo độ nét, mắt mở, chất lượng tổng thể và tùy chọn thẩm mỹ; cho phép override.
- Smart grouping dựa trên thời gian + similarity, tùy chọn bật/tắt.
- Model management: tải một lần, checksum, progress, retry, trạng thái offline-ready, phiên bản và license. Không tải model âm thầm.

## 7. File safety và RAW/JPEG

Catalog chỉ tham chiếu ảnh. Nhóm RAW+JPEG có cùng stem/thời gian/camera thành asset liên kết khi đủ bằng chứng; không tự suy đoán cặp mơ hồ. Hiển thị từng file vật lý sẽ bị chuyển Trash, bao gồm sidecar XMP nếu người dùng chọn rõ. Không xử lý video Live Photo như ảnh độc lập; nếu hỗ trợ cặp Live Photo, phải hiển thị và bảo vệ cả cặp, nếu chưa decode được thì báo rõ.

Dùng native macOS Trash API phù hợp và lưu URL đích trả về nếu có. Không fallback sang permanent delete. Nếu volume không hỗ trợ Trash, báo lỗi hoặc cho người dùng chọn thư mục quarantine riêng trên cùng volume. Kiểm tra file identity, symlink, path scope, size/mtime trước thao tác; không đi theo symlink ra ngoài thư mục đã cấp quyền. Không overwrite khi restore; hỏi tên đích nếu trùng. Restore chỉ khả thi khi file còn tồn tại, volume truy cập được và OS cho phép. Ghi journal trước/sau từng thao tác để phục hồi trạng thái khi crash; không tuyên bố filesystem batch atomic. Không xóa cover hoặc ảnh cuối moment qua auto-select; thao tác thủ công cần cảnh báo riêng.

## 8. Data model

| Table | Fields chính |
|---|---|
| sessions | id, name, root_path, created_at, grouping_gap, settings_json |
| photos | id, session_id, asset_id, path, file_identity, size, mtime, capture_time, timestamp_source, orientation, dimensions, decode_status |
| assets | id, session_id, pairing_confidence |
| moments | id, session_id, start_time, end_time, cover_photo_id, manual_override |
| moment_members | moment_id, photo_id, ordinal |
| ai_results | photo_id, pipeline_version, model_revision, features_json, score, confidence, reason_codes, roi_json, embedding_ref |
| decisions | photo_id, manual_status, locked, updated_at |
| thumbnails | photo_id, cache_key, path, dimensions, last_access |
| jobs | id, session_id, stage, status, progress, error |
| trash_journal | operation_id, photo_id, original_path, trash_path, status, error, timestamps |

Foreign keys, migrations, indexes trên session/time/status; unique path theo session. Cache key dựa trên file identity, size/mtime, decoder/pipeline version; hash khi cần xác minh. Thay đổi model hoặc file chỉ invalidate phần liên quan. Regroup không xóa AI results hoặc manual decisions.

## 9. IPC contract

Các command tối thiểu: create_session, import_folder, list_sessions, list_moments, list_photos (cursor pagination), get_photo_detail, get_thumbnail, start_scan, pause_scan, resume_scan, cancel_scan, regroup, split_moment, merge_moments, set_cover, set_decisions, select_candidates, compare_photos, preview_trash, confirm_trash, restore_files, rescan, relink, get_settings, update_settings, list_models, install_model, verify_models, clear_cache.

Events: import_progress, scan_progress, photo_ready, moment_updated, job_error, job_completed, trash_result. Dùng typed schemas; validate cả frontend và Rust/engine; không truyền shell command tùy ý. Thao tác Trash dùng confirmation token ngắn hạn gắn với danh sách file đã preview; revalidate trước khi thực hiện.

## 10. Performance và reliability

Mục tiêu (chưa benchmark): 10.000+ ảnh/session; scroll hướng tới 60 FPS; regroup 10.000 metadata dưới 1 giây trên máy tham chiếu; UI không block khi scan. Không cam kết tốc độ inference khi chưa biết cấu hình Mac. Bounded worker pool, backpressure, lazy thumbnail, disk cache quota, ưu tiên ảnh đang xem, không decode full-resolution toàn thư viện vào RAM. Pause/resume và restart không làm mất kết quả đã commit. Xử lý disk full, permission denied, corrupt image, missing model, external drive disconnect. Hiển thị trạng thái degraded rõ ràng, không giả vờ AI đã scan.

## 11. Benchmark và acceptance tests

Dùng 200–500 ảnh thực tế có nhãn thủ công, bao gồm burst trẻ chuyển động, bokeh, mặt mờ nền nét, thiếu sáng, nhiễu, nhiều mặt, quay lưng, RAW/JPEG. Chia train/calibration và holdout theo moment/session để tránh leakage. Không upload ảnh test. So sánh OpenCV baseline, ROI baseline và hybrid models; đo precision/recall của Blurry, false-reject rate, review rate, latency, RAM. Mục tiêu ban đầu precision đề xuất xóa >=98% và false-reject ảnh tốt <=1% trên holdout; báo confidence interval và số mẫu; nếu chưa đạt, tăng Review thay vì nới an toàn. Không dùng số liệu giả hoặc tuyên bố đạt khi chưa test.

- Unit: EXIF subseconds/timezone/missing time, boundary gap, stable sort, manual grouping, score normalization, cache invalidation.
- Integration: import/rescan/restart, RAW+JPEG pairing, model offline, IPC cancel, file errors, restore, external drive.
- UI/E2E: toàn bộ moment hiển thị, slider regroup, compare zoom, filter, multi-select, keep/reject, confirmation, undo, relink, keyboard shortcuts.
- Safety: ảnh cuối moment, locked photos, stale confirmation, symlink, path traversal, collision restore, partial failure, crash recovery; chỉ test xóa trên fixture tạm.
- Offline: sau setup ngắt mạng và chạy import → grouping → AI → compare → Trash → restore.
- Performance: 10.000 ảnh metadata, gallery scroll, cache quota, RAM và throughput trên cấu hình được ghi rõ.

## 12. Repository và deliverables

```text
momentcull/
  apps/desktop/src/{components,features,stores,hooks}/
  apps/desktop/src-tauri/
  engine/{metadata,grouping,sharpness,face_detection,quality_assessment,similarity,thumbnails,database}/
  engine/worker.py
  models/manifest.json
  tests/{unit,integration,e2e,fixtures}/
  benchmarks/
  scripts/
  docs/
```

Deliverables: source code đầy đủ, lockfiles, setup script, model manifest và license notices, database migrations, test suite, benchmark report, README tiếng Việt/Anh, hướng dẫn build/install, macOS app bundle hoặc DMG cho kiến trúc đã test. Có thể phân phối local build không trả phí; Apple Developer signing/notarization chính thức có thể cần tài khoản trả phí, không bắt buộc cho mục tiêu cá nhân. Không hướng dẫn tắt bảo mật hệ thống toàn cục.

## 13. Chỉ dẫn cho coding agent

Dùng tài liệu này làm source of truth. Triển khai tất cả tính năng trong một release. Thứ tự nội bộ: foundation + metadata + gallery; moment grouping + UI; AI benchmark + integration; compare/reject/safety; packaging + full tests. Đây là thứ tự công việc, không phải roadmap nhiều release.

Trước khi code, kiểm tra môi trường macOS, CPU/RAM, dependencies và license. Nếu chưa có ảnh thật, dùng fixture có quyền sử dụng và đánh dấu benchmark provisional. Không tạo UI giả, placeholder chức năng, nút không hoạt động, model score random hoặc hardcode kết quả demo trong production. Mọi chức năng phải kết nối engine thật. Không tự ý dùng API trả phí hay mở rộng phạm vi. Khi gặp blocker, ghi rõ nguyên nhân, lựa chọn thay thế và ảnh hưởng; không âm thầm bỏ tính năng. Chạy test sau từng nhóm thay đổi; không báo release hoàn thành nếu còn test bắt buộc fail hoặc model chưa được kiểm chứng.

**Definition of Done:** tất cả màn hình và tính năng trên hoạt động với file thật; offline test pass; thao tác Trash/restore được kiểm tra an toàn; license audit hoàn tất; benchmark có số liệu thật; app build và chạy trên cấu hình macOS mục tiêu; tài liệu cài đặt và sử dụng đầy đủ. Không phát hành nhiều version thiếu tính năng.

## 14. Ảnh tương tự và ảnh trùng tệp · 1.1.0

**Ảnh tương tự** phân tích theo toàn buổi chụp mặc định. Người dùng có thể chuyển sang khoảnh khắc hiện tại, toàn thư viện hoặc tập ảnh đã chọn. Một ảnh đại diện theo nội dung vẫn thuộc khoảnh khắc dựa trên thời gian. Chi tiết khoảnh khắc có các chế độ thời gian, nhóm tương tự, ảnh riêng, ảnh mờ và ảnh tốt nhất.

**Ảnh trùng tệp** dùng SHA-256 đã lưu khi nhập. Các bản sao có cùng byte xuất hiện ở nhóm trùng tệp. Bản xếp hạng cao nhất đại diện cho nội dung đó khi gom theo hình ảnh. Bản RAW/JPEG đi kèm, Live Photo và các đường dẫn trỏ đến cùng tệp vật lý được bảo vệ trong luồng loại ảnh.

**Điểm tương tự** dùng thang 0–100 của ứng dụng. DINOv2 Small tại chỗ, pHash, dHash và thời gian đề xuất ứng viên. SSIM có chuẩn hóa độ sáng, kiểm tra các vùng chi tiết, tỷ lệ khung hình, màu và dịch chuyển nhỏ. Hệ thống tận dụng dữ liệu chủ thể và hình học khuôn mặt nếu có. Các tín hiệu thiếu được bỏ khỏi mẫu số trọng số. Ngưỡng mặc định là 90, có thể chỉnh từng điểm từ 70 đến 100. Mỗi cặp trong nhóm tự động phải có điểm đã xác minh và đạt ngưỡng. Nhóm thủ công có nhãn riêng và hiển thị dấu gạch ở điểm thấp nhất nếu còn cặp chưa được xác minh.

**Đọc và chọn ảnh** dùng thumbnail, bộ so sánh và xem toàn độ phân giải hiện có. Thẻ nhóm hiển thị độ tương tự thấp nhất, giờ chụp, ảnh tốt nhất, số ảnh mờ và trạng thái chọn. Điểm trên từng ảnh dùng ảnh đại diện làm mốc. Người dùng có thể giữ 1–3 ảnh, lọc hoặc chọn ảnh mờ, chọn ảnh điểm nét thấp hơn, gộp/tách/bỏ ảnh khỏi nhóm và hoàn tác các chỉnh nhóm. Tìm ảnh tương tự từ menu ngữ cảnh hoặc màn xem ảnh hiện kết quả xếp theo điểm và bảo vệ ảnh truy vấn.

**An toàn tệp** dùng bản xem trước có số tệp và dung lượng, xác nhận riêng rồi chuyển vào Trash native. Trước khi tạo thao tác, engine xác minh lại lựa chọn, thiết lập tương tự, trạng thái keep/lock, tệp đi kèm, danh tính tệp và ít nhất một tệp còn đọc được trong mỗi nhóm/khoảnh khắc bị tác động. Rust kiểm tra lại đường dẫn và danh tính khi chuyển. Nhật ký xử lý từng tệp và hỗ trợ khôi phục nếu macOS vẫn giữ tệp trong Trash.

**Lưu trữ và xử lý nền** dùng migration SQLite v3 cho thiết lập theo buổi, đặc trưng theo ảnh, điểm và tín hiệu cặp dạng thưa, ảnh trong nhóm, ghi đè thủ công, chữ ký lần quét và tùy chọn khôi phục job. DINOv2 dùng lại cùng một đối tượng inference và embedding tương thích từ Smart Grouping. Embedding, hash và điểm cặp được dùng lại khi đổi ngưỡng hoặc khoảng cách khoảnh khắc. Quét mặc định đi sau phân tích nhập ảnh, có thể chạy riêng, tạm dừng, hủy, chạy lại sau khi mở lại app và thử lại ảnh lỗi. Các thư viện nhỏ xác minh toàn bộ cặp khác byte. Ở thư viện lớn, bộ tìm kiếm quét cosine theo block và chỉ xác minh hợp ứng viên có giới hạn từ hash, vector và giờ chụp.

Xem [báo cáo xác minh và lệnh tái lập](docs/verification.md#similarity-engine-110) để biết phạm vi benchmark.

## 15. Giả định ban đầu của đặc tả 1.0

macOS là nền tảng ưu tiên theo trao đổi; chưa biết chip/RAM, loại camera và định dạng ảnh chủ yếu. Tên MomentCull, dark mode, stack Tauri/Python, gap 3 giây và các ngưỡng là quyết định thiết kế đề xuất, có thể hiệu chỉnh. Các kết quả build, benchmark, điều kiện giấy phép và phạm vi định dạng đã thử nằm trong tài liệu xác minh của từng release.
