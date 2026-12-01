# MomentCull --- Smart Photo Culling Upgrade

## 1. Mục tiêu và phạm vi release

Nâng cấp app MomentCull đang hoạt động, không xây lại từ đầu. App phục vụ cá nhân, tối ưu quá trình chọn ảnh sau buổi chụp, không phải công cụ quản lý thư viện tổng quát. Bàn giao tất cả tính năng trong một release; các phase chỉ là thứ tự triển khai nội bộ.

Workflow: Import → Moment theo thời gian (hiện có) → Bad Photo Detection → Similarity Groups trong từng Moment → Smile + Aesthetic + Best Shot → Review & Select → Export Selected Photos.

Plan này thay thế các yêu cầu mâu thuẫn trong plan similarity trước: tuyệt đối không gom nhóm xuyên Moment, không tìm similarity toàn thư viện. Giữ các chức năng hiện có không mâu thuẫn, dữ liệu, session, cache và thao tác thủ công. Không thêm face recognition, semantic search, cloud hoặc subscription. Tất cả inference local, không API trả phí; tải model lần đầu khi cần. Kiểm tra license checkpoint và dependency trước khi tích hợp.

## 2. Audit codebase trước khi triển khai

Agent phải đọc code, tài liệu, schema, runtime, model manager, worker, IPC, UI, cache và luồng Trash hiện tại. Xác định các thành phần thực sự hoạt động, tái sử dụng chúng. Không mặc định app đã có mọi model trong tài liệu cũ. Giữ stack hiện tại, chỉ bổ sung dependency cần thiết. Tạo migration tương thích ngược và test hồi quy. Không dừng ở việc lập plan; triển khai, kiểm thử và đóng gói hoàn chỉnh.

## 3. Bad Photo Detection

Mở rộng Blur Detection thành Bad Photos (Ảnh hỏng), giữ kết quả blur hiện có và thêm:

  ------------------------------------------------------------------------------------------------------
  Tiêu chí                            Công nghệ
  ----------------------------------- ------------------------------------------------------------------
  Mất nét toàn ảnh                    Engine hiện tại, OpenCV

  Mất nét mặt/mắt/chủ thể             ROI, MediaPipe, OpenCV

  Rung tay                            FFT, directional blur, phân tích cạnh nhiều vùng

  Nhòe chuyển động chủ thể            Local motion blur analysis

  Nhắm mắt, nghi chớp mắt             MediaPipe Face Landmarker, eyeBlinkLeft/Right, landmark geometry
  ------------------------------------------------------------------------------------------------------

Mỗi ảnh có trạng thái Good / Needs Review / Bad, nhiều issue codes, score và confidence riêng cho từng tiêu chí. Bad khi ít nhất một tiêu chí bật có lỗi đủ tin cậy; Review khi tín hiệu chưa chắc chắn hoặc phân tích chưa đầy đủ; Good khi các tiêu chí áp dụng đã được kiểm tra và không phát hiện lỗi đáng kể. Không gán Good giả cho ảnh lỗi decode hoặc chưa scan. Lưu trạng thái phân tích riêng (pending/running/completed/failed).

Cho phép bật/tắt từng tiêu chí, điều chỉnh sensitivity, lọc theo từng lý do, hiển thị badge và giải thích. Tái phân loại từ cache khi đổi ngưỡng. Không tự động xóa hoặc reject ảnh.

Ảnh tĩnh không luôn phân biệt được nhắm mắt chủ động với chớp mắt, hay rung máy với chuyển động chủ thể. Dùng ảnh liền kề trong cùng Moment và EXIF như tín hiệu bổ trợ, không phải bằng chứng tuyệt đối. Trường hợp không chắc chắn đưa vào Review. Không mặc định ảnh không có mặt, đang ngủ, bokeh, panning hoặc motion blur nghệ thuật là ảnh hỏng. Xử lý mặt nhỏ, nghiêng, che khuất, nhiều người; tín hiệu không áp dụng phải là null, không phải 0. Ưu tiên chủ thể chính theo kích thước/vị trí mặt, cho phép review khi không rõ.

## 4. Similarity Engine --- chỉ trong từng Moment

Cấu trúc: Session → Moment → Similarity Group → Photo. Ảnh riêng lẻ vẫn hiển thị và được xử lý như nhóm một ảnh khi chọn Best Shot. Mỗi ảnh thuộc tối đa một nhóm tự động trong Moment hiện tại. Không có cross-moment grouping, global similarity search hoặc global vector index bắt buộc.

-   Model bắt buộc: `facebook/dinov2-small`, pretrained, inference local; tái sử dụng instance hiện có nếu có.
-   Chuẩn hóa EXIF orientation, màu và kích thước phù hợp, giữ tỷ lệ ảnh.
-   Tạo normalized embedding, cosine similarity; bổ sung pHash/dHash (ImageHash), SSIM (scikit-image), alignment nhẹ nếu đáng tin cậy.
-   Kết hợp tín hiệu thành metric 0--100 có version, hiệu chỉnh bằng ảnh burst thực tế. Không gọi cosine × 100 là xác suất hoặc phần trăm giống nhau đã được xác thực.
-   Default threshold \>=90, slider 70--100, bước 1; cache embedding và pairwise signals.
-   Complete-linkage hoặc thuật toán tương đương bảo đảm mọi cặp trong nhóm tự động đạt ngưỡng. A-B=95, B-C=94, A-C=75 không được gom cả ba ở ngưỡng 90. Cặp chưa tính không được giả định đạt ngưỡng.
-   Ảnh nét và ảnh mờ cùng bố cục vẫn có thể cùng nhóm. Không loại ảnh Bad trước khi grouping. Không dùng hash làm điều kiện loại cứng gây mất recall.
-   Manual merge/split nếu app hỗ trợ; chỉ trong cùng Moment, ghi rõ nhóm override không đạt ngưỡng.
-   Khi đổi Moment gap, chỉ regroup các Moment bị ảnh hưởng, tính thêm cặp mới nếu cần, không chạy lại embedding. Khi đổi threshold, debounce/cancel job cũ và tái dùng cache.

Với 2.000 ảnh chia đều 100 Moment × 20 ảnh, số cặp lý thuyết giảm từ 1.999.000 xuống 19.000 (99,05%); không phải benchmark tốc độ. Với Moment rất lớn, dùng candidate discovery theo hash/vector, bounded batches và kiểm chứng recall; không bỏ qua cặp cần thiết để bảo đảm constraint.

## 5. Smile Detection

Dùng MediaPipe Face Landmarker, tái sử dụng inference từ Bad Photo Engine. Kết hợp mouthSmileLeft/Right và landmark confidence thành Smile Score 0--100. Lưu kết quả từng mặt, tổng hợp theo chủ thể chính; hỗ trợ nhiều mặt. Không suy diễn cảm xúc bên trong. Không cười không phải lỗi; không có mặt thì score null. Cho phép bật/tắt ưu tiên nụ cười trong ranking. Chỉ dùng kết quả để xếp hạng bên trong từng nhóm.

## 6. Aesthetic Score

Ưu tiên NIMA pretrained backbone MobileNet, chạy local CPU/GPU theo runtime hiện có. Agent xác minh checkpoint cụ thể, license, preprocessing, output và benchmark; nếu không khả dụng, chọn checkpoint aesthetic nhẹ tương đương có lý do và ghi rõ thay đổi. Với NIMA output phân phối rating 1--10, tính kỳ vọng và chuẩn hóa nhất quán về 0--100 (ví dụ (mean-1)/9\*100). Cache theo model/version. Không bịa điểm bố cục, màu sắc riêng nếu model chỉ cung cấp điểm tổng. Điểm thẩm mỹ chủ quan, chỉ dùng ranking, không đánh dấu ảnh hỏng. Chạy theo từng nhóm, có thể batch các ảnh để tối ưu; không cần inference lại khi regroup.

## 7. Best Shot Ranking

Xếp hạng trong mỗi Similarity Group, kể cả singleton. Trọng số mặc định đề xuất:

  Tín hiệu            Trọng số
  ----------------- ----------
  Độ nét mắt                25
  Độ nét chủ thể            20
  Độ nét toàn ảnh           10
  Mắt mở                    15
  Nụ cười                   15
  Thẩm mỹ                   15

Score = tổng(score × weight) / tổng weight của tín hiệu áp dụng và hợp lệ. Chuẩn hóa các tín hiệu về cùng thang đo, không dùng raw score không tương thích. Cho phép chỉnh trọng số, reset mặc định, tắt ưu tiên nụ cười; nếu không còn tín hiệu hợp lệ thì chưa xếp hạng. Không coi null là 0.

Ưu tiên Good \> Needs Review \> Bad; trong cùng lớp xếp theo score, tie-break ổn định theo capture time và photo ID. Không chọn Bad nếu còn ảnh không Bad. Nếu toàn bộ ảnh Bad, đánh dấu ảnh ít lỗi nhất là đề xuất có cảnh báo, không tự chọn export hàng loạt mặc định. Nhóm một ảnh vẫn có đề xuất nếu đủ dữ liệu. Nếu scan chưa hoàn tất, đánh dấu provisional. Hiển thị một Best Shot mỗi nhóm đã phân tích thành công, score và lý do. Không ghi đè lựa chọn thủ công khi model, ngưỡng hoặc grouping thay đổi.

## 8. UI/UX

Giữ Moment Overview và Moment Detail làm trung tâm. Tái sử dụng design system, thumbnail, compare và preview hiện có. Sidebar Bad Photos thay cho bộ lọc chỉ ảnh mờ, vẫn có filter riêng từng lỗi.

Moment Overview hiển thị số ảnh, số nhóm tương đồng, số ảnh hỏng, số ảnh đã chọn và tiến độ scan. Moment Detail có chế độ chronological grid và similarity-grouped grid; nhóm hiển thị cover, count, minimum pairwise similarity, Best Shot, số ảnh hỏng. Có expand/collapse, hide bad, filter theo lỗi, sort theo ranking/time. Ảnh riêng lẻ không bị ẩn mất.

Mỗi thumbnail có checkbox chọn export, badge BEST, badge BAD/REVIEW kèm lý do, điểm ranking, preview full resolution và compare. Checkbox độc lập với AI recommendation, reject, protect. Cho phép chọn nhiều ảnh trong cùng nhóm, bỏ chọn Best Shot và chọn ảnh khác, kể cả ảnh Bad. Persist selection theo photo ID, không theo group ID.

Quick actions cấp Group/Moment/Session: Select Best Shots, Select Top N (N mỗi nhóm), Select All Good Photos, Deselect Bad Photos, Hide Bad Photos, Clear Selection, Export Selected. Mặc định thao tác chọn hàng loạt cộng thêm lựa chọn hợp lệ, không âm thầm bỏ lựa chọn thủ công; thao tác thay thế/clear phải rõ phạm vi. Không tự chọn nhóm toàn Bad nếu chưa xác nhận. Hiển thị tổng selected trong toàn session kể cả ảnh bị filter ẩn. Giữ Compare View, zoom đồng bộ nếu đã có.

Shortcut đề xuất (kiểm tra xung đột): Space preview, S toggle export selection, B chọn Best Shot, R reject, K protect, arrows chuyển ảnh/nhóm, C compare, E export. Settings gồm threshold similarity, tiêu chí lỗi/sensitivity, ranking weights, model status.

## 9. Export Selected Photos

Nút Export Selection xuất tất cả ảnh đã chọn trong session mặc định; có thể chọn scope Moment/Group rõ ràng. Native folder picker, folder đích riêng, mặc định gợi ý Selected_Photos. Copy file gốc, không move, không resize, không nén lại, không sửa EXIF. Giữ định dạng và tên gốc mặc định. Cho phép tùy chọn RAW/JPEG companion; không tự xuất thêm companion khi chưa bật.

-   Preview số file, dung lượng, folder đích; xác nhận trước khi copy.
-   Không ghi đè file khác nội dung: đổi tên an toàn hoặc hỏi; bỏ qua file đã tồn tại nếu hash giống nhau. Không chỉ dựa vào tên file.
-   Kiểm tra file nguồn còn tồn tại, quyền ghi, dung lượng, đường dẫn nguồn/đích; không copy đè chính nguồn. Tránh tự import lại folder export nếu nằm trong thư mục scan.
-   Copy qua temporary file rồi finalize an toàn; xác minh kích thước/hash khi cần, dọn file tạm khi lỗi/hủy. Không xóa file export thành công trước đó khi cancel.
-   Background job, progress, cancel, retry failed; report thành công/bỏ qua/lỗi và lý do; nút Open Export Folder. Persist export history.
-   Export lại không tạo bản trùng nội dung không cần thiết; không tự bỏ chọn ảnh sau export. Không thay đổi file nguồn. Giữ luồng Trash/Undo/Restore hiện có, không gắn export với xóa ảnh.

## 10. Kiến trúc, model và cache

  -----------------------------------------------------------------------------------------
  Thành phần                          Nhiệm vụ
  ----------------------------------- -----------------------------------------------------
  OpenCV + quality engine hiện tại    Sharpness, directional blur

  MediaPipe Face Landmarker           Face, eyes, blink, smile (một inference dùng chung)

  DINOv2 Small                        Similarity embeddings

  ImageHash, scikit-image             Hash, SSIM

  NIMA MobileNet                      Aesthetic

  TOPIQ                               Giữ nếu đã tích hợp

  NumPy/SciPy                         Scoring, clustering

  SQLite hoặc storage hiện tại        Cache, group, selection, export jobs
  -----------------------------------------------------------------------------------------

Dùng worker background, batch inference, bounded concurrency/cache, lazy model loading, không block UI. Hiển thị progress theo stage/Moment, pause/resume/cancel/retry, cho browse trong khi scan. Model thiếu hoặc inference lỗi phải có trạng thái rõ, không fake score. Cache theo file fingerprint, preprocessing version, model version, algorithm version. Import incremental, chỉ chạy ảnh mới/thay đổi. Đổi trọng số, selection, export không inference; đổi threshold/gap chỉ tính lại group và các cặp thiếu. Decode ảnh một lần khi khả thi, giữ chất lượng đủ để kiểm tra nét vùng mắt.

## 11. Database migration (schema logic đề xuất)

Điều chỉnh theo schema thực tế, không tạo database thay thế làm mất dữ liệu.

-   `photos`: existing fields, bad_photo_status, is_export_selected, is_protected, manual_selection_override; selection độc lập group.
-   `photo_analysis`: photo_id, sharpness/face_sharpness/eye_sharpness, motion_blur, eye_openness, blink, smile, aesthetic, per-face results, issues, confidence, analysis status, model versions, fingerprint.
-   `photo_embeddings`: photo_id, vector, model/preprocessing version, fingerprint.
-   `pair_similarity`: canonical photo pair, component signals, final score, algorithm version; không lưu full-library matrix.
-   `similarity_groups`: id, moment_id, representative_photo_id, best_photo_id, min/avg_similarity, threshold, algorithm_version, manual override, status.
-   `similarity_group_members`: group_id, photo_id, similarity_to_representative, ranking_score, ranking_position.
-   `export_jobs`: id, session_id, destination_path, created_at, counts, status.
-   `export_job_items`: job_id, photo_id, source_path, destination_path, status, error.

Transactional migration, backup/rollback phù hợp, foreign keys/indexes, dọn stale references, giữ manual selection qua regroup/restart. Enforce membership cùng Moment, không có group xuyên Moment. Persist settings và version.

## 12. Implementation phases --- một release

1.  Audit: inventory code/model/cache/UI, xác định migration và regression baseline.
2.  Bad Photo Engine: mở rộng blur, motion blur, eyes/blink, trạng thái và filter.
3.  Similarity Engine: DINOv2, hash, SSIM, within-Moment complete-linkage, cache, slider.
4.  Best Shot: smile, aesthetic, ranking, weights, badges.
5.  Review UI: grouped grid, checkbox, quick actions, persistent selection, compare/shortcuts.
6.  Export: folder picker, original copy, collision handling, progress/cancel/retry/history.
7.  Test, benchmark, regression, cập nhật tài liệu và build một release đầy đủ.

## 13. Tests và benchmark bắt buộc

-   Blur/defocus, camera shake, subject motion, bokeh/panning; mắt mở/nhắm/nửa nhắm, ngủ, nhiều mặt, không mặt, mặt nhỏ; smile neutral/soft/big. Không đánh dấu lỗi chỉ vì không cười hoặc không có mặt.
-   Similarity: burst, ảnh nét/mờ cùng bố cục, exposure/compression/orientation khác nhau, cùng background khác pose, unrelated; A-B-C transitive case; hai ảnh giống hệt ở hai Moment không cùng nhóm; singleton; threshold/gap changes; manual override.
-   Ranking: Good \> Review \> Bad, all-bad warning, null signals, ties, incomplete analysis, weight changes, manual selection preservation.
-   Selection: nhiều ảnh một nhóm, scope actions, hidden selections, restart, regroup, import incremental.
-   Export: hash nguồn/đích giống nhau, EXIF giữ nguyên, trùng tên khác nội dung, file giống nội dung, RAW/JPEG, missing source, permission/disk full, cancel, retry, không sửa nguồn.
-   Migration từ database hiện tại, interrupted scans, model missing, corrupted image, regression các tính năng cũ.
-   Benchmark trên ảnh burst đại diện: precision/recall lỗi và grouping, false positives, mức đồng thuận Best Shot với lựa chọn người dùng, inference latency, regroup latency, memory, UI responsiveness với thư viện tới 10.000 ảnh. Báo cáo phần cứng, dataset, threshold và kết quả đo thực tế. Nếu thiếu ảnh cá nhân, dùng fixture hợp lệ và cung cấp benchmark local; không tuyên bố độ chính xác chưa đo.

## 14. Definition of Done

-   [ ] App hiện tại hoạt động, dữ liệu cũ không mất.
-   [ ] Bad Photos gộp mất nét, rung/nhòe, nhắm mắt và nghi chớp mắt; có lý do, confidence, Review.
-   [ ] DINOv2 grouping mặc định \>=90 chỉ trong Moment; không cross-moment; constraint mọi cặp.
-   [ ] Smile và aesthetic inference thật; ranking và Best Shot từng nhóm, singleton và all-bad xử lý đúng.
-   [ ] Chọn/bỏ chọn từng ảnh, chọn Best Shots toàn session, giữ lựa chọn qua restart/regroup.
-   [ ] Export folder riêng, copy nguyên bản, progress, cancel, lỗi và history.
-   [ ] Không tự xóa ảnh, không ghi đè nguồn, không paid API/cloud.
-   [ ] Cache/incremental/background hoạt động; test và regression pass.
-   [ ] Không mock data, fake scores, placeholder hay deferred feature.
-   [ ] Cập nhật tài liệu và build một release đầy đủ.

## 15. Báo cáo bàn giao của agent

Liệt kê tính năng thực hiện, files thay đổi, model/checkpoint và license, dependency mới, migration, test results, benchmark thật, known limitations, cách build/run và vị trí release artifact. Nêu rõ blocker thay vì tuyên bố hoàn thành giả. Không yêu cầu duyệt các quyết định routine có thể giải quyết bằng audit; hỏi khi cần quyết định ảnh hưởng dữ liệu hoặc yêu cầu không thể đáp ứng.

Các lựa chọn NIMA MobileNet, trọng số ranking, threshold phân loại lỗi, shortcut và chi tiết schema là đề xuất kỹ thuật chưa được xác minh trên codebase hoặc ảnh thực tế. Agent phải kiểm chứng và ghi lại thay đổi. Ngưỡng similarity 90 là metric nội bộ cần calibration, không phải xác suất. Mục tiêu cuối cùng: Import → AI Scan → Select Best Shots → Review → Export.
