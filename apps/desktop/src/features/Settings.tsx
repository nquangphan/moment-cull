import {useEffect,useState} from 'react';
import {Check,Download,Shield,SlidersHorizontal} from 'lucide-react';
import {Button,Modal} from '../components/ui';
import {criteriaLabels,defaultWeights,rpc,weightLabels,type Criterion,type Model,type Settings as Values,type Job} from '../stores/bridge';
import type {Translate} from '../stores/strings';
import {errorText,modelNameText} from '../stores/localization';

export function Settings({t,values,models,download,update,install,installMissing,verify,clear,close,cancel,sid,changed}:{t:Translate;values:Values;models:Model[];
  sid?:string;changed:()=>void;download:Job|null;update:(values:Partial<Values>)=>void;install:(id:string)=>void;installMissing:()=>void;verify:()=>void;clear:()=>void;close:()=>void;cancel:()=>void}) {
  const [threshold,setThreshold]=useState<number>();
  const [error,setError]=useState('');
  useEffect(()=>{
    let live=true;
    if(sid)rpc('similarity_settings',{sid}).then(next=>{if(live)setThreshold(next.threshold);},
      e=>{if(live)setError(errorText(e));});
    return ()=>{live=false;};
  },[sid]);
  const saveThreshold=(value:number)=>{if(sid)rpc('similarity_settings',{sid,threshold:value})
    .then(changed,e=>setError(errorText(e)));};
  return <Modal title={t('Preferences','Tùy chọn')} subtitle={t('Workspace defaults and local model files','Tùy chọn mặc định và tệp mô hình cục bộ')} close={close}>
    <div className="modal-body settings">
      <h3><SlidersHorizontal size={17}/>{t('Workspace','Không gian làm việc')}</h3>
      <div className="form-grid">
        <label>{t('Appearance','Giao diện')}<select value={values.theme} onChange={e=>update({theme:e.target.value as Values['theme']})}><option value="dark">{t('Dark','Tối')}</option><option value="light">{t('Light','Sáng')}</option></select></label>
        <label>{t('Default moment gap (s)','Khoảng cách mặc định (giây)')}<input key={values.gap} type="number" min=".5" max="60" step=".5" defaultValue={values.gap} onBlur={e=>e.target.validity.valid&&e.target.value&&update({gap:Number(e.target.value)})}/></label>
        <label>{t('Cache limit (MB)','Giới hạn bộ nhớ đệm (MB)')}<input key={values.cache_mb} type="number" min="64" max="32768" defaultValue={values.cache_mb} onBlur={e=>e.target.validity.valid&&e.target.value&&update({cache_mb:Number(e.target.value)})}/></label>
        <label>{t('Decode workers','Luồng giải mã')}<input type="number" min="1" max="6" value={values.workers} onChange={e=>e.target.validity.valid&&e.target.value&&update({workers:Number(e.target.value)})}/></label>
        <label>{t('Thumbnail size','Kích thước ảnh thu nhỏ')}<input type="range" min="112" max="360" value={values.thumbnail_size} onChange={e=>update({thumbnail_size:Number(e.target.value)})}/></label>
        <label>{t('Blur sensitivity','Độ nhạy mất nét')}<input type="range" min="0" max="100" value={values.sensitivity} onChange={e=>update({sensitivity:Number(e.target.value)})}/></label>
      </div>
      <div className="check-grid">
        {([['allow_create','Use EXIF CreateDate as fallback','Dùng EXIF CreateDate dự phòng'],['allow_file','Use file modification time as fallback','Dùng thời điểm sửa tệp dự phòng'],
          ['smart','Enable smart grouping for new sessions','Bật nhóm thông minh cho buổi mới'],['aesthetic','Include aesthetic rating in cover ranking','Dùng điểm thẩm mỹ khi chọn ảnh bìa']] as const)
          .map(([key,en,vi])=><label key={key}><input type="checkbox" checked={values[key]} onChange={e=>update({[key]:e.target.checked})}/>{t(en,vi)}</label>)}
      </div>
      <h3>Ảnh hỏng</h3>
      <div className="form-grid">
        {(Object.keys(criteriaLabels) as Criterion[]).map(key=><div key={key} className="criterion-setting">
          <label><input type="checkbox" checked={values.criteria[key]!==null}
            onChange={e=>update({criteria:{...values.criteria,[key]:e.target.checked?50:null}})}/>{criteriaLabels[key]}</label>
          <input type="range" min={0} max={100} aria-label={`Độ nhạy · ${criteriaLabels[key]}`}
            disabled={values.criteria[key]===null} value={values.criteria[key]??50}
            onChange={e=>update({criteria:{...values.criteria,[key]:+e.target.value}})}/>
        </div>)}
      </div>
      {error&&<p role="alert" className="error-text">{error}</p>}
      {sid&&threshold!==undefined&&<label>Ngưỡng tương tự · {threshold}/100
        <input type="range" min={70} max={100} step={1} value={threshold} aria-label="Ngưỡng tương tự của buổi"
          onChange={e=>setThreshold(+e.target.value)} onPointerUp={e=>saveThreshold(+e.currentTarget.value)}
          onKeyUp={e=>saveThreshold(+e.currentTarget.value)}/></label>}
      <h3>Trọng số Best Shot</h3>
      <label><input type="checkbox" checked={values.prefer_smile} onChange={e=>update({prefer_smile:e.target.checked})}/> Ưu tiên nụ cười</label>
      <div className="form-grid">
        {(Object.keys(defaultWeights) as (keyof typeof defaultWeights)[]).map(key=><label key={key}>{weightLabels[key]}
          <input type="number" min={0} max={100} value={values.ranking_weights[key]} onChange={e=>{
            if(e.target.validity.valid)update({ranking_weights:{...values.ranking_weights,[key]:+e.target.value}});
          }}/></label>)}
      </div>
      <Button onClick={()=>update({ranking_weights:defaultWeights,prefer_smile:true})}>Khôi phục trọng số mặc định</Button>
      <Button onClick={clear}>{t('Clear thumbnail cache','Xóa bộ nhớ đệm ảnh thu nhỏ')}</Button>
      <div className="settings-heading"><h3><Shield size={17}/>{t('Local AI models','Mô hình AI cục bộ')}</h3><Button onClick={verify}>{t('Verify checksums','Kiểm tra mã xác minh')}</Button></div>
      {models.some(model=>!model.installed)&&<Button disabled={!!download} onClick={installMissing}>
        <Download size={15}/>Tải mô hình còn thiếu</Button>}
      <p>{t('Downloads start only when requested. Verified models run offline.','Chỉ tải khi bạn yêu cầu. Mô hình đã xác minh chạy ngoại tuyến.')}</p>
      {models.map(model=><div className="model-row" key={model.id}>
        <div><strong>{modelNameText(model.id,model.name)}{model.optional&&<small> · {t('Optional','Tùy chọn')}</small>}</strong>
          <small title={model.revision}>{model.license} · {model.revision.slice(0,12)} · {Math.round(model.files.reduce((sum,a)=>sum+a.bytes,0)/1024/1024)} MB</small>
          {download?.model===model.id&&<progress max={download.total||1} value={download.done}/>}</div>
        {model.installed?<span className="local-pill"><Check size={14}/>{t('Verified','Đã xác minh')}</span>:
          download?.model===model.id?<Button onClick={cancel}>{t('Cancel','Hủy')}</Button>:
          <Button disabled={!!download} onClick={()=>install(model.id)}><Download size={15}/>{t('Download','Tải xuống')}</Button>}
      </div>)}
    </div>
  </Modal>;
}
