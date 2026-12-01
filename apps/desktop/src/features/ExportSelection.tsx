import {useEffect,useState} from 'react';
import {Button,Modal} from '../components/ui';
import {pickFolder,rpc,type ExportAction,type ExportItem,type ExportJob,type ExportOptions,
  type ExportPreview,type ExportScope} from '../stores/bridge';
import {bytes} from '../stores/strings';
import {errorText} from '../stores/localization';

export function SelectionActions({label,scope,apply,open,hide,toggleHide}:{
  label:string;scope:ExportScope;apply:(action:ExportAction,scope:ExportScope,top?:number,allowBad?:boolean)=>void;
  open:(scope:ExportScope)=>void;hide:boolean;toggleHide:()=>void;
}) {
  const [top,setTop]=useState(2);
  const [confirm,setConfirm]=useState(false);
  const [allowBad,setAllowBad]=useState(false);
  return <details className="selection-actions">
    <summary>Lựa chọn xuất · {label}</summary>
    <div className="filters">
      <Button onClick={()=>apply('best',scope,1,allowBad)}>Chọn ảnh tốt nhất</Button>
      <label>Số ảnh mỗi nhóm <input aria-label={`Số ảnh mỗi nhóm · ${label}`} type="number" min={1} max={100}
        value={top} onChange={e=>setTop(Math.max(1,Math.min(100,Number(e.target.value))))}/></label>
      <Button onClick={()=>apply('top',scope,top,allowBad)}>Chọn Top {top}</Button>
      <Button onClick={()=>apply('good',scope)}>Chọn tất cả ảnh tốt</Button>
      <Button onClick={()=>apply('remove_bad',scope)}>Bỏ chọn ảnh hỏng</Button>
      <label><input checked={hide} type="checkbox" onChange={toggleHide}/> Ẩn ảnh hỏng</label>
      <Button onClick={()=>setConfirm(true)}>Xóa lựa chọn · {label}</Button>
      <Button onClick={()=>open(scope)}>Xuất ảnh · {label}</Button>
      <label><input type="checkbox" checked={allowBad} onChange={e=>setAllowBad(e.target.checked)}/> Cho phép chọn từ nhóm toàn ảnh hỏng</label>
    </div>
    {confirm&&<Modal title={`Xóa lựa chọn xuất · ${label}`} close={()=>setConfirm(false)}>
      <div className="modal-footer"><Button onClick={()=>setConfirm(false)}>Hủy</Button>
        <Button className="danger" onClick={()=>{apply('clear',scope);setConfirm(false);}}>Xóa lựa chọn</Button></div>
    </Modal>}
  </details>;
}

const status:Record<string,string>={running:'Đang xuất',completed:'Hoàn tất',failed:'Có lỗi',cancelled:'Đã hủy',
  interrupted:'Gián đoạn',copied:'Đã sao chép',skipped:'Bỏ qua',pending:'Đang chờ'};

export function ExportDialog({sid,scope,history,close}:{sid:string;scope:ExportScope;history:boolean;close:()=>void}) {
  const [folder,setFolder]=useState('');
  const [companions,setCompanions]=useState(false);
  const [sourceJob,setSourceJob]=useState<string>();
  const [plan,setPlan]=useState<ExportPreview>();
  const [jobs,setJobs]=useState<ExportJob[]>([]);
  const [job,setJob]=useState<string>();
  const [items,setItems]=useState<ExportItem[]>([]);
  const [error,setError]=useState('');
  const [busy,setBusy]=useState(false);
  const [cancelled,setCancelled]=useState(false);
  const current=jobs.find(row=>row.id===job);
  const options:ExportOptions={sid,destination:folder,...scope,companions,source_job:sourceJob};

  async function act(work:()=>Promise<void>) {
    setBusy(true);setError('');
    try {await work();} catch(e) {setError(errorText(e));} finally {setBusy(false);}
  }
  useEffect(()=>{
    let live=true;
    const refresh=async()=>{
      try {
        const next=await rpc('export_history',{sid});
        const active=next.find(row=>row.id===job);
        const result=active&&active.status!=='running'?await rpc('export_items',{sid,job:active.id}):[];
        if(live){setJobs(next);setItems(result);}
      } catch(e) {if(live)setError(errorText(e));}
    };
    void refresh();
    const timer=setInterval(refresh,350);
    return ()=>{live=false;clearInterval(timer);};
  },[sid,job]);

  useEffect(()=>{
    let live=true;
    setPlan(undefined);
    if(folder&&!job)rpc('export_preview',options).then(
      p=>{if(live)setPlan(p);},e=>{if(live)setError(errorText(e));});
    return ()=>{live=false;};
  },[sid,folder,companions,sourceJob,job,scope.moment,scope.group]);

  return <Modal title={history&&!folder?'Lịch sử xuất ảnh':'Xuất ảnh đã chọn'}
    subtitle={scope.group?'Nhóm tương tự':scope.moment?'Khoảnh khắc hiện tại':'Toàn bộ buổi chụp'} close={close}>
    <div className="modal-body export-dialog">
      {error&&<p role="alert" className="error-text">{error}</p>}
      {!job&&(!history||!!sourceJob)&&<>
        <Button disabled={busy} onClick={()=>void act(async()=>{const path=await pickFolder(true);if(path)setFolder(path);})}>
          Chọn thư mục đích</Button>
        <p className="muted">{folder||'Thư mục gợi ý: Selected_Photos'}</p>
        {!sourceJob&&<label><input type="checkbox" checked={companions} onChange={e=>{setError('');setCompanions(e.target.checked);}}/> Kèm bản RAW/JPEG đã liên kết</label>}
        {plan&&<><p role="status">{plan.count} tệp · {bytes(plan.bytes)} · Còn trống {bytes(plan.free)}</p>
          {plan.bytes>plan.free&&<p className="error-text">Dung lượng đã chọn vượt dung lượng trống. Các bản trùng sẽ được bỏ qua.</p>}
          <details><summary>Tệp nguồn</summary><ul>{plan.paths.map(path=><li key={path}>{path}</li>)}</ul></details></>}
      </>}
      {job&&<section aria-label="Tiến độ xuất ảnh">
        <p role="status">{current?status[current.status]||current.status:'Đang chuẩn bị'}</p>
        {current&&<><progress max={current.total} value={current.copied+current.skipped+current.failed}/>
          <p>{current.copied}/{current.total} đã sao chép · {current.skipped} bỏ qua · {current.failed} chưa xuất</p>
          <p className="muted">{current.destination}</p></>}
        {!!items.length&&<ul>{items.map(item=><li key={item.source}>{item.source.split('/').at(-1)} ·
          {' '}{status[item.status]||item.status}{item.error&&` · ${errorText(item.error)}`}</li>)}</ul>}
      </section>}
      {!job&&history&&!sourceJob&&<div>{jobs.length?jobs.map(row=><button className="nav-button" key={row.id}
        onClick={()=>{setCancelled(false);setJob(row.id);}}><span>{row.destination}</span><small>{status[row.status]} · {row.copied}/{row.total}</small></button>):
        <p>Chưa có lần xuất ảnh nào.</p>}</div>}
    </div>
    <div className="modal-footer">
      {job&&current?.status==='running'&&<Button disabled={busy||cancelled} onClick={()=>void act(async()=>{
        await rpc('export_cancel',{sid,job});setCancelled(true);})}>Hủy xuất</Button>}
      {job&&current&&current.status!=='running'&&<>
        <Button onClick={()=>void act(async()=>{await rpc('export_open',{sid,job});})}>Mở thư mục xuất</Button>
        {!!current.failed&&<Button onClick={()=>void act(async()=>{
          const path=await pickFolder(true);
          if(!path)return;
          if(path!==current.destination)throw new Error('Chọn lại thư mục của lần xuất trước.');
          setSourceJob(job);setFolder(path);setJob(undefined);setCancelled(false);
        })}>Thử lại tệp chưa xuất</Button>}
      </>}
      {history&&job&&<Button onClick={()=>{setJob(undefined);setSourceJob(undefined);setFolder('');}}>Về lịch sử</Button>}
      <Button onClick={close}>Đóng</Button>
      {!job&&(!history||sourceJob)&&<Button className="primary" disabled={busy||!plan?.count} onClick={()=>void act(async()=>{
        if(plan)setJob(await rpc('export_start',{...options,token:plan.token}));
      })}>Xác nhận sao chép</Button>}
    </div>
  </Modal>;
}
