import type {Filter,View} from './bridge';

export type Translate=(english:string,vietnamese:string)=>string;
export const filters:Record<Filter,[string,string]>={
  bad:['Bad photos','Ảnh hỏng'],needs_review:['Needs review','Ảnh cần xem lại'],good:['Good photos','Ảnh tốt'],
  all:['All photos','Tất cả ảnh'],sharp:['Sharp','Nét'],blurry:['Blurry','Ảnh mờ'],possible_blur:['Suspected blur','Nghi mất nét'],review:['Needs review','Cần xem lại'],
  unscanned:['Unscanned','Chưa phân tích'],rejected:['Rejected','Đã loại'],kept:['Kept','Đã giữ'],
  error:['Errors','Lỗi'],trashed:['In Trash','Trong Thùng rác'],reject_center:['Reject center','Khu vực lọc ảnh']
};
export const views:Record<View,[string,string]>={moments:['All moments','Mọi khoảnh khắc'],photos:filters.all,bad:filters.bad,blurry:['Suspected blur','Ảnh nghi mất nét'],
  review:filters.review,rejected:filters.rejected,reject_center:filters.reject_center,moment:['Moment','Khoảnh khắc'],
  similar:['Similar Photos','Ảnh tương tự'],duplicates:['Exact Duplicates','Ảnh trùng tệp'],
  errors:['File issues','Lỗi tệp'],trash:['Trash journal','Nhật ký Thùng rác']};
export const reasons:Record<string,[string,string]>={
  eye_blur:['Eye blur suspected','Mắt nghi bị mờ'],face_blur:['Face blur suspected','Mặt nghi bị mờ'],
  motion_suspected:['Motion blur suspected','Nghi rung nhòe'],missed_focus_suspected:['Missed focus suspected','Nghi lệch vùng lấy nét'],
  no_reliable_subject:['No reliable subject','Chưa xác định được chủ thể'],low_resolution:['Low resolution','Độ phân giải thấp'],
  multiple_subjects:['Multiple possible subjects','Nhiều chủ thể có thể đúng'],eyes_closed:['Eyes closed','Mắt nhắm'],
  low_confidence:['Low confidence','Độ tin cậy thấp'],missing_models:['Models missing','Thiếu mô hình'],
  analysis_error:['Analysis error','Lỗi phân tích']
};
export const date=(time:number|null,language:string,short=false)=>time===null?'—':new Intl.DateTimeFormat(language,
  {timeZone:'UTC',hour:'2-digit',minute:'2-digit',second:'2-digit',hourCycle:'h23',
   ...(short?{}:{year:'numeric',month:'short',day:'numeric'})}).format(new Date(time/1000));
export const bytes=(size:number)=>new Intl.NumberFormat('vi-VN',{maximumFractionDigits:1}).format(size/(1024*1024))+' MB';

export const highConfidenceThreshold=.71;
