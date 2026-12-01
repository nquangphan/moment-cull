import {useRef,useState,useLayoutEffect,useEffect,useId, type MouseEvent} from 'react';
import {useVirtualizer} from '@tanstack/react-virtual';
import {Aperture,Check,ImageOff,Lock,Star} from 'lucide-react';
import {criteriaLabels,type Moment,type Photo} from '../stores/bridge';
import {date,filters,type Translate} from '../stores/strings';
import {errorText} from '../stores/localization';
import {usePhotoImage} from '../hooks/usePhotoImage';
import {ConfidenceBadge} from './ui';

export function Gallery<T extends {id:string}>({items,size,render,loadMore,jump,empty}:{items:T[];size:number;render:(item:T,index:number)=>React.ReactNode;loadMore?:()=>void;jump?:{index:number;version:number};empty:React.ReactNode}) {
  const root=useRef<HTMLDivElement>(null);
  const [width,setWidth]=useState(720);
  const columns=Math.max(1,Math.floor((width-28+14)/(size+14)));
  const track=(width-28-(columns-1)*14)/columns;
  const estimatedHeight=Math.max(134,track*2/3+84);
  useLayoutEffect(()=>{
    const element=root.current!;
    const resize=new ResizeObserver(()=>setWidth(element.clientWidth));
    resize.observe(element); setWidth(element.clientWidth);
    return ()=>resize.disconnect();
  },[]);
  const virtual=useVirtualizer({count:Math.ceil(items.length/columns),getScrollElement:()=>root.current,
    estimateSize:()=>estimatedHeight,overscan:3});
  useLayoutEffect(()=>virtual.measure(),[virtual,estimatedHeight]);
  useEffect(()=>{if(jump&&jump.index>=0) virtual.scrollToIndex(Math.floor(jump.index/columns));},[jump,virtual,columns]);
  const rows=virtual.getVirtualItems();
  const tail=rows.at(-1)?.index??-1;
  useEffect(()=>{if(loadMore&&tail>=Math.ceil(items.length/columns)-3)loadMore();},[tail,columns,items.length,loadMore]);
  return <div className="gallery-scroll" ref={root} tabIndex={0} aria-label="Lưới ảnh">
    {!items.length?empty:<div className="grid-virtual" style={{height:virtual.getTotalSize()}}>
      {rows.map(row=><div key={row.key} data-index={row.index} ref={virtual.measureElement} className="gallery-row" style={{transform:`translateY(${row.start}px)`,gridTemplateColumns:`repeat(${columns},minmax(0,1fr))`}}>
        {items.slice(row.index*columns,(row.index+1)*columns).map((item,i)=>render(item,row.index*columns+i))}
      </div>)}
    </div>}
  </div>;
}
export function Thumbnail({pid,alt,revision}:{pid?:string;alt:string;revision:number}) {
  const {image,error}=usePhotoImage(pid,false,revision);
  return image?<img src={image.url} alt={alt} draggable={false}/>:<div className="thumb-empty" title={error?errorText(error,'Không tải được ảnh thu nhỏ.'):undefined}>{error?<ImageOff size={23}/>:<Aperture size={24}/>}</div>;
}
export function MomentCard({item,index,language,t,selected,revision,open,choose}:{item:Moment;index:number;language:string;t:Translate;selected:boolean;revision:number;open:()=>void;choose:(event:MouseEvent)=>void}) {
  const label=item.start_time===null?t('Unknown capture time','Không rõ giờ chụp'):date(item.start_time,language,true);
  return <button className={'photo-card moment-card '+(selected?'selected':'')} onClick={choose} onDoubleClick={open} onKeyDown={e=>{if(e.key==='Enter'){e.preventDefault();open();}}} aria-label={label} aria-pressed={selected}>
    <div className="thumb"><Thumbnail pid={item.cover_photo_id} alt={item.cover_name||label} revision={revision}/>{item.manual_override===1&&<span className="cover-flag"><Star size={13}/></span>}</div>
    <div className="card-caption"><div className="card-line"><strong>{label}</strong><span>{item.count} {t('photos','ảnh')}</span></div>
    <div className="card-metadata">
      {item.start_time!==null&&<small>{date(item.end_time,language,true)}</small>}
      <small>{item.similarity_groups??0} nhóm</small><small>{item.bad??0} ảnh hỏng</small>
      <small>{item.selected??0} đã chọn xuất</small><small>{item.analyzed??0}/{item.count} đã quét</small>
    </div></div>
  </button>;
}
export function PhotoCard({item,t,selected,cover,revision,select,open,momentText,extra,findSimilar,exportChecked,toggleExport,best}:{item:Photo;t:Translate;selected:boolean;cover:boolean;revision:number;select:(event:MouseEvent)=>void;open:()=>void;momentText?:string;extra?:React.ReactNode;findSimilar?:(event:MouseEvent)=>void;exportChecked?:boolean;toggleExport?:()=>void;best?:boolean}) {
  const metadataId=useId();
  const analyzed=['sharp','blurry','possible_blur','review'].includes(item.ai_status);
  const status=item.manual_status==='none'?item.ai_status:item.manual_status;
  return <div className="export-photo-card"><button className={'photo-card '+(selected?'selected':'')} onClick={select} onContextMenu={findSimilar} onDoubleClick={open} onKeyDown={e=>{if(e.key==='Enter'){e.preventDefault();open();}}} aria-label={item.filename} aria-describedby={metadataId} aria-pressed={selected}>
    <div className="thumb"><Thumbnail pid={item.decode_status==='error'||item.availability!=='present'?undefined:item.id} alt={item.filename} revision={revision}/>
      {cover&&<span className="cover-flag" title={t('Moment cover','Ảnh bìa')}><Star size={13}/></span>}
      {(best||item.best_shot)&&<span className="best-badge">BEST</span>}
      {selected&&<span className="selected-flag"><Check size={14}/></span>}</div>
    <div className="card-caption">
      <strong className="card-filename">{item.filename}</strong>
      <div id={metadataId} className="card-details">
        <div className="card-metadata">
          <small className={'status '+status}>{item.availability==='missing'?t('Missing','Thiếu tệp'):t(...filters[status])}{item.locked===1&&<Lock size={11} aria-label="Đã khóa"/>}</small>
          {item.score!==null&&<small className="mono">Nét {Math.round(item.score)}/100</small>}
          {momentText&&<small className="mono">{momentText}</small>}
        </div>
        <div className="card-metadata">
          {item.bad_status&&item.bad_status!=='good'&&<small className={'status '+(item.bad_status==='bad'?'blurry':'review')}
            title={(item.bad_issues||[]).map(issue=>`${criteriaLabels[issue.code]} · ${Math.round(issue.confidence*100)}% tin cậy`).join(', ')||'Tín hiệu chủ thể chưa đủ'}>
            {item.bad_status==='bad'?'BAD':'REVIEW'}{item.bad_issues?.[0]&&` · ${criteriaLabels[item.bad_issues[0].code]}`}</small>}
          {item.ranking_score!=null&&<small className="mono" title="Điểm xếp hạng">{Math.round(item.ranking_score)}/100</small>}
        </div>
        {analyzed&&<ConfidenceBadge value={item.confidence}/>}
        {extra}
      </div>
    </div>
  </button>
  {toggleExport&&<label className="export-check" title="Chọn xuất ảnh"><input type="checkbox"
    aria-label={`Chọn xuất ${item.filename}`} checked={!!exportChecked} onChange={toggleExport}/></label>}
  </div>;
}
