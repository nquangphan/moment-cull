const errorMessages: Record<string,string> = {
  'Select or drop a folder': 'Hãy chọn hoặc kéo thả một thư mục.',
  'Choose a folder first': 'Hãy chọn thư mục trước.',
  'Authorize an existing, canonical folder first': 'Hãy chọn một thư mục hiện có và cấp quyền truy cập.',
  'Choose the session folder through the native picker or drop it on the workspace': 'Hãy dùng hộp thoại chọn thư mục hoặc kéo thả thư mục vào cửa sổ.',
  'Choose a photo folder outside MomentCull data': 'Hãy chọn thư mục ảnh nằm ngoài thư mục dữ liệu của MomentCull.',
  'Unsupported request version or command': 'Phiên bản hoặc lệnh được yêu cầu chưa được hỗ trợ.',
  'Request exceeded the maximum size': 'Yêu cầu vượt quá kích thước cho phép.',
  'Session no longer exists': 'Buổi chụp không còn trong thư viện.',
  'Enter a session name': 'Hãy nhập tên buổi chụp.',
  'Photo no longer exists': 'Ảnh không còn trong thư viện.',
  'Photo is no longer present in the session': 'Ảnh không còn ở vị trí đã ghi nhận.',
  'Photo has changed. Rescan before continuing.': 'Ảnh đã thay đổi. Hãy quét lại trước khi tiếp tục.',
  'The session volume is unavailable. Reconnect or relink it.': 'Ổ đĩa của buổi chụp đang mất kết nối. Hãy kết nối hoặc liên kết lại.',
  'No files matched in this folder. Choose the moved session folder.': 'Không tìm thấy tệp trùng khớp. Hãy chọn thư mục buổi chụp vừa chuyển.',
  'Manual groups must belong to the same Moment': 'Chỉ có thể gộp nhóm trong cùng một khoảnh khắc.',
  'Selection changed. Review the export preview again.': 'Lựa chọn đã thay đổi. Hãy xem lại danh sách xuất.',
  'Source changed. Rescan and create a new export.': 'Tệp nguồn đã thay đổi. Hãy quét lại và tạo lần xuất mới.',
  'The destination folder is not writable': 'Không có quyền ghi vào thư mục đích.',
  'Choose a separate folder that does not contain a session root': 'Hãy chọn thư mục riêng bên ngoài ảnh gốc.',
  'The destination already contains an original in this export': 'Thư mục đích đang chứa ảnh gốc trong lựa chọn xuất này.',
  'Identical content already exists': 'Đã có tệp cùng nội dung.',
  'Export cancelled': 'Lần xuất đã bị hủy.',
  'Export interrupted': 'Lần xuất bị gián đoạn.',
  'A job is already running for this session': 'Buổi chụp này đang có tác vụ chạy.',
  'Finish or cancel an active job before starting another': 'Hãy đợi hoặc hủy tác vụ đang chạy trước khi bắt đầu tác vụ khác.',
  'The selected job cannot be controlled in its current state': 'Tác vụ hiện không hỗ trợ thao tác này.',
  'Cancel the active job before removing this session': 'Hãy hủy tác vụ đang chạy trước khi bỏ buổi chụp.',
  'Cancel the active job before relinking this session': 'Hãy hủy tác vụ đang chạy trước khi liên kết lại thư mục.',
  'Choose two to four distinct photos': 'Hãy chọn từ hai đến bốn ảnh khác nhau.',
  'Comparison must use available photos from the same session': 'Hãy chọn các ảnh còn truy cập được trong cùng một buổi chụp.',
  'Select a photo after the first photo in the moment': 'Hãy chọn một ảnh sau ảnh đầu tiên của khoảnh khắc.',
  'Select adjacent moments in the same timestamp domain': 'Hãy chọn các khoảnh khắc liền kề có cùng nguồn giờ chụp.',
  'Choose an available photo in this moment': 'Hãy chọn một ảnh còn truy cập được trong khoảnh khắc này.',
  'Selection includes an unavailable or unrelated photo': 'Lựa chọn có ảnh không truy cập được hoặc thuộc buổi chụp khác.',
  'Unlock selected photos before rejecting them': 'Hãy mở khóa các ảnh đã chọn trước khi loại.',
  'Select photos before opening the Trash preview': 'Hãy chọn ảnh trước khi mở danh sách chuyển vào Thùng rác.',
  'All selected files must belong to the current session': 'Các tệp đã chọn phải thuộc buổi chụp đang mở.',
  'Trash confirmation expired. Preview the selection again.': 'Xác nhận đã hết hạn. Hãy kiểm tra lại danh sách tệp.',
  'Explicit confirmation is required': 'Hãy xác nhận trước khi chuyển tệp.',
  'Files or moment protections changed. Preview the selection again.': 'Tệp hoặc trạng thái bảo vệ đã thay đổi. Hãy kiểm tra lại danh sách.',
  'There is no recorded Trash location for this file': 'Không tìm thấy vị trí của tệp này trong Thùng rác.',
  'Enter a filename without a directory': 'Hãy nhập tên tệp, không kèm đường dẫn thư mục.',
  'Restore destination already exists. Enter another filename.': 'Tên tệp đã tồn tại. Hãy nhập tên khác.',
  'Destination exists. Choose another filename.': 'Tên tệp đã tồn tại. Hãy chọn tên khác.',
  'The original folder is no longer available': 'Không còn truy cập được thư mục gốc.',
  'File identity could not be verified': 'Không xác minh được tệp có khớp với bản gốc.',
  'File identity changed since it was authorized': 'Tệp đã thay đổi kể từ lúc xác nhận.',
  'Interrupted before moving this file': 'Thao tác bị gián đoạn trước khi tệp được chuyển.',
  'Interrupted during a file operation. Check the original folder and macOS Trash.': 'Thao tác bị gián đoạn. Hãy kiểm tra thư mục gốc và Thùng rác.',
  'Video or Live Photo companion detected. Video is outside the image decoder.': 'Đây là video hoặc tệp đi kèm Live Photo. Bộ giải mã ảnh không đọc được video.',
  'Video and Live Photo companions are outside the supported photo actions': 'Thao tác này chưa hỗ trợ video và tệp đi kèm Live Photo.',
  'Unknown model ID': 'Không nhận diện được mô hình đã chọn.',
  'Unknown model': 'Không nhận diện được mô hình đã chọn.',
  'Select a model': 'Hãy chọn một mô hình.',
  'A model download is already active': 'Đang tải một mô hình khác.',
  'Download was cancelled': 'Đã hủy tải mô hình.',
  'Download size or SHA-256 did not match the manifest': 'Kích thước hoặc mã SHA-256 của mô hình không khớp.',
  'The local engine did not respond. Check its progress before retrying.': 'Bộ xử lý ảnh không phản hồi. Hãy kiểm tra tác vụ đang chạy rồi thử lại.',
  "MomentCull's embedded engine runtime is missing. Reinstall the app bundle.": 'Thiếu bộ xử lý ảnh trong MomentCull. Hãy cài lại ứng dụng.',
};

export function errorText(error:unknown, fallback='Không thể thực hiện thao tác. Vui lòng thử lại.'):string {
  const message=(error instanceof Error?error.message:String(error)).trim();
  if(Object.hasOwn(errorMessages,message))return errorMessages[message];
  const locked=message.match(/^(.+) is locked$/s);
  if(locked)return `Tệp ${locked[1]} đang bị khóa.`;
  const kept=message.match(/^Unflag (.+) before moving it to Trash$/s);
  if(kept)return `Hãy bỏ đánh dấu Giữ cho ${kept[1]} trước khi chuyển vào Thùng rác.`;
  const format=message.match(/^Unsupported photo format: (\.[\w-]+)$/);
  if(format)return `Chưa hỗ trợ định dạng ảnh ${format[1]}.`;
  if(/^The selection changed since preview:/.test(message))return 'Lựa chọn đã thay đổi. Hãy kiểm tra lại danh sách tệp.';
  if(/permission denied|operation not permitted|access denied/i.test(message))return 'Không có quyền truy cập tệp hoặc thư mục.';
  if(/no such file|file not found/i.test(message))return 'Không tìm thấy tệp hoặc thư mục.';
  if(/no space left|disk full|insufficient space/i.test(message))return 'Ổ đĩa đã hết dung lượng.';
  if(/failed to download|model download failed/i.test(message))return 'Không tải được mô hình. Hãy kiểm tra kết nối rồi thử lại.';
  if(message)console.warn('MomentCull:',message);
  return fallback;
}

const statuses:Record<string,string>={
  pending:'Đang chờ',restoring:'Đang khôi phục',restored:'Đã khôi phục',trashed:'Đã chuyển vào Thùng rác',
  failed:'Thất bại',uncertain:'Cần kiểm tra',error:'Lỗi',interrupted:'Đã gián đoạn',
  running:'Đang chạy',paused:'Đã tạm dừng',cancelled:'Đã hủy',completed:'Hoàn tất',
};
const captureSources:Record<string,string>={
  DateTimeOriginal:'Giờ chụp gốc từ EXIF',CreateDate:'Ngày tạo từ EXIF',
  FileModifyDate:'Thời điểm sửa tệp',Unknown:'Không rõ',
};
const decodeSources:Record<string,string>={
  'RAW embedded preview':'Bản xem trước nhúng trong tệp RAW',
  'LibRaw full sRGB':'Ảnh RAW đầy đủ qua LibRaw (sRGB)',
  'macOS ImageIO HEIF':'Ảnh HEIF qua ImageIO của macOS',
};
const modelNames:Record<string,string>={
  face:'MediaPipe xác định vùng mặt',dino:'DINOv2 Small',quality:'NIMA đánh giá chất lượng',
  aesthetic:'NIMA đánh giá thẩm mỹ',
};
export const statusText=(status:string)=>statuses[status]||'Không rõ';
export const captureSourceText=(source?:string)=>source?captureSources[source]||'Không rõ':'—';
export const decodeSourceText=(source?:string)=>source?decodeSources[source]||source:'—';
export const modelNameText=(id:string,name:string)=>modelNames[id]||name;
