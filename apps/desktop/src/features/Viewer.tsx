import {useEffect,useLayoutEffect,useRef,useState} from 'react';
import {Crosshair,Eye,Focus,ImageOff,Move,Star,X} from 'lucide-react';
import {Button,ConfidenceBadge,Modal} from '../components/ui';
import {usePhotoImage} from '../hooks/usePhotoImage';
import type {Box,Detail,ImageData} from '../stores/bridge';
import {filters,reasons,type Translate} from '../stores/strings';
import {decodeSourceText,errorText} from '../stores/localization';

type Viewport={mode:'fit'|'pixels'|'zoom';x:number;y:number;scale:number};
const FIT:Viewport={mode:'fit',x:.5,y:.5,scale:1};
export function Viewer({details,t,close,change,decide,cover,find,exportSet,toggleExport}:{details:Detail[];t:Translate;close:()=>void;change:(direction:number)=>void;
  exportSet:Set<string>;toggleExport:(id:string)=>void;decide:(id:string,status:'kept'|'rejected'|'none')=>void;cover:(id:string)=>void;find:(id:string)=>void}) {
  const [viewport,setViewport]=useState<Viewport>(FIT);
  const [roi,setRoi]=useState(true);
  const [eye,setEye]=useState<number|null>(null);
  const [active,setActive]=useState(0);
  const [exif,setExif]=useState(false);
  const [context,setContext]=useState<{id:string;x:number;y:number}>();
  const comparison=details.length>1;
  const current=details[Math.min(active,details.length-1)];
  useEffect(()=>{
    const key=(e:KeyboardEvent)=>{
      if(e.target instanceof HTMLElement&&e.target.closest('input,textarea,select,[contenteditable]'))return;
      if(e.key==='Escape'&&context){e.preventDefault();e.stopPropagation();setContext(undefined);return;}
      if(e.key==='ArrowLeft'||e.key==='ArrowRight'){
        e.preventDefault();e.stopPropagation();
        const direction=e.key==='ArrowLeft'?-1:1;
        if(comparison&&!e.altKey)setActive(i=>(i+details.length+direction)%details.length);
        else change(direction);
      }
      if(e.key.toLowerCase()==='s'&&!e.metaKey&&!e.ctrlKey&&!e.altKey){e.preventDefault();toggleExport(current.id);return;}
      const status=({p:'kept',r:'rejected',x:'rejected',u:'none'} as const)[e.key.toLowerCase() as 'p'|'r'|'x'|'u'];
      if(status&&!e.metaKey&&!e.ctrlKey){e.stopPropagation();decide(current.id,status);}
    };
    window.addEventListener('keydown',key,true);
    return ()=>window.removeEventListener('keydown',key,true);
  },[comparison,details.length,change,current.id,decide,context,toggleExport]);
  const eyes=details.some(photo=>photo.analysis?.roi.faces?.[0]?.eyes.some(e=>e.reliable));
  return <Modal title={comparison?t('Compare photos','So sánh ảnh'):current.filename}
    subtitle={comparison?t('Use arrow keys to focus a pane. Option + arrow swaps the comparison set.','Dùng phím mũi tên để chọn khung. phím ⌥ + mũi tên để đổi nhóm ảnh.'):undefined}
    close={close} wide>
    <div className="viewer-tools">
      <Button className={viewport.mode==='fit'?'pressed':''} onClick={()=>{setViewport(FIT);setEye(null);}}><Focus size={15}/>{t('Fit','Vừa khung')}</Button>
      <Button className={viewport.mode==='pixels'?'pressed':''} onClick={()=>{setViewport({...viewport,mode:'pixels'});setEye(null);}}>100%</Button>
      <Button disabled={!eyes} className={eye!==null?'pressed':''} onClick={()=>{setEye(eye===null?0:1-eye);setViewport({...viewport,mode:'pixels'});}}><Eye size={15}/>{t('Find eyes','Đến vùng mắt')}</Button>
      <Button className={roi?'pressed':''} onClick={()=>setRoi(!roi)}><Crosshair size={15}/>{t('Regions','Vùng phân tích')}</Button>
      <Button className={exif?'pressed':''} onClick={()=>setExif(!exif)}>EXIF</Button>
      <Button onClick={()=>find(current.id)}>Tìm ảnh tương tự</Button>
      <span className="muted"><Move size={14}/> {comparison?t('Drag at 100% to pan','Kéo ở 100% để di chuyển'):
        t('Scroll to zoom · drag to pan','Cuộn để thu phóng · kéo để di chuyển')}</span>
    </div>
    <div className={'viewer-grid '+(details.length>=3?'many':'')} style={{gridTemplateColumns:`repeat(${Math.min(details.length,2)},minmax(0,1fr))`}}>
      {details.map((photo,i)=><section key={photo.id} className={'viewer-pane '+(i===active?'active':'')} onContextMenu={e=>{
        e.preventDefault();
        const bounds=e.currentTarget.closest('[role="dialog"]')?.getBoundingClientRect();
        if(bounds)setContext({id:photo.id,x:Math.max(4,Math.min(e.clientX-bounds.left,bounds.width-200)),
          y:Math.max(4,Math.min(e.clientY-bounds.top,bounds.height-44))});
      }} onClick={()=>setContext(undefined)} onFocus={()=>setActive(i)} onPointerDown={()=>setActive(i)}>
        <ZoomImage photo={photo} viewport={viewport} choose={setViewport} eye={eye} clearEye={()=>setEye(null)} roi={roi} wheelZoom={!comparison}/>
        <div className="viewer-caption"><div className="viewer-identity"><strong>{photo.filename}</strong>
          <small>{photo.decision?.manual_status==='kept'?t('Kept','Đã giữ'):photo.decision?.manual_status==='rejected'?t('Rejected','Đã loại'):decodeSourceText(photo.decode_source)}</small></div>
          <div className="viewer-actions"><label><input type="checkbox" checked={exportSet.has(photo.id)} onChange={()=>toggleExport(photo.id)}/> Chọn xuất</label><Button onClick={()=>decide(photo.id,'kept')}>{t('Keep','Giữ')}</Button>
          <Button onClick={()=>decide(photo.id,'rejected')} disabled={photo.decision?.locked===1}><X size={14}/>{t('Reject','Loại')}</Button>
          <Button className="icon-button" aria-label={t('Set as cover','Đặt làm ảnh bìa')} onClick={()=>cover(photo.id)}><Star size={16}/></Button></div></div>
      </section>)}
    </div>
    {context&&<div className="photo-context" role="menu" style={{left:context.x,top:context.y}}>
      <Button role="menuitem" autoFocus onClick={()=>find(context.id)}>Tìm ảnh tương tự</Button>
    </div>}
    {(current.analysis||exif)&&<div className="viewer-info">
    {current.analysis&&<div className="viewer-analysis">
      <strong>{t(...filters[current.analysis.ai_status])}</strong>
      {current.analysis.score!=null&&<span>Nét {Math.round(current.analysis.score)}/100</span>}
      {['sharp','blurry','possible_blur','review'].includes(current.analysis.ai_status)&&<ConfidenceBadge value={current.analysis.confidence}/>}
      {current.analysis.reasons.map(reason=><span className="tag" key={reason}>{reasons[reason]?t(...reasons[reason]):'Chưa rõ lý do'}</span>)}
    </div>}
    {exif&&<details className="viewer-exif" open><summary>{current.filename} · EXIF</summary><pre>{JSON.stringify(current.metadata,null,2)}</pre></details>}
    </div>}
  </Modal>;
}
function useDecodedPhoto(source:ImageData|undefined) {
  const url=source?.url;
  const [loaded,setLoaded]=useState<{url:string;image?:HTMLImageElement;failed?:boolean}>();
  useEffect(()=>{
    if(!url)return;
    let live=true;
    const image=new Image();
    image.onload=()=>{if(live)setLoaded({url,image});};
    image.onerror=()=>{if(live)setLoaded({url,failed:true});};
    image.src=url;
    return ()=>{live=false;};
  },[url]);
  return loaded?.url===url?loaded:undefined;
}

function constrainOffset(pane:number,image:number,offset:number) {
  const remainder=pane-image;
  return Math.max(Math.min(0,remainder),Math.min(Math.max(0,remainder),offset));
}

function ZoomImage({photo,viewport,choose,eye,clearEye,roi,wheelZoom}:{photo:Detail;viewport:Viewport;choose:(v:Viewport)=>void;eye:number|null;
  clearEye:()=>void;roi:boolean;wheelZoom:boolean}) {
  const thumb=usePhotoImage(photo.id,false,photo.mtime||0);
  const zoomed=viewport.mode!=='fit';
  const full=usePhotoImage(zoomed?photo.id:undefined,true,photo.mtime||0);
  const decodedThumb=useDecodedPhoto(thumb.image);
  const decodedFull=useDecodedPhoto(full.image);
  const thumbImage=decodedThumb?.image;
  const fullImage=decodedFull?.image;
  const image=fullImage||thumbImage;
  const ref=useRef<HTMLDivElement>(null);
  const canvasRef=useRef<HTMLCanvasElement>(null);
  const drag=useRef<{pointerId:number;x:number;y:number;vx:number;vy:number}>(null);
  const [size,setSize]=useState({w:300,h:250});
  useEffect(()=>{
    const element=ref.current;
    if(!element)return;
    const observer=new ResizeObserver(()=>setSize({w:element.clientWidth,h:element.clientHeight}));
    observer.observe(element);
    return ()=>observer.disconnect();
  },[]);

  const pixel=viewport.mode==='pixels'&&!!fullImage;
  const pannable=pixel||(viewport.mode==='zoom'&&!!image);
  const dpr=window.devicePixelRatio||1;
  const ratio=image?Math.min(size.w/image.naturalWidth,size.h/image.naturalHeight):1;
  const fitWidth=image?image.naturalWidth*ratio:size.w;
  const fitHeight=image?image.naturalHeight*ratio:size.h;
  const scale=pixel&&ratio>0?1/(dpr*ratio):viewport.mode==='zoom'?viewport.scale:1;
  const width=fitWidth*scale;
  const height=fitHeight*scale;
  const target=eye===null?null:photo.analysis?.roi.faces?.[0]?.eyes[eye];
  const candidateX=target?.reliable?(target.box[0]+target.box[2])/2:viewport.x;
  const candidateY=target?.reliable?(target.box[1]+target.box[3])/2:viewport.y;
  const offsetX=constrainOffset(size.w,width,size.w/2-width*candidateX);
  const offsetY=constrainOffset(size.h,height,size.h/2-height*candidateY);
  const left=pixel?Math.round(offsetX*dpr)/dpr:offsetX;
  const top=pixel?Math.round(offsetY*dpr)/dpr:offsetY;

  useLayoutEffect(()=>{
    const canvas=canvasRef.current;
    const context=canvas?.getContext('2d');
    if(!context||!image||width<=0||height<=0||size.w<=0||size.h<=0)return;
    // Draw only the crop on screen. The canvas stays the size of the viewer at every zoom level.
    const x=Math.max(0,left);
    const y=Math.max(0,top);
    const visibleWidth=Math.min(size.w,left+width)-x;
    const visibleHeight=Math.min(size.h,top+height)-y;
    const sourceScaleX=image.naturalWidth/width;
    const sourceScaleY=image.naturalHeight/height;
    context.setTransform(dpr,0,0,dpr,0,0);
    context.clearRect(0,0,size.w,size.h);
    if(visibleWidth<=0||visibleHeight<=0)return;
    context.drawImage(image,(x-left)*sourceScaleX,(y-top)*sourceScaleY,
      visibleWidth*sourceScaleX,visibleHeight*sourceScaleY,x,y,visibleWidth,visibleHeight);
  },[image,size,width,height,left,top,dpr]);

  useEffect(()=>{
    const element=ref.current;
    if(!wheelZoom||!element||!image||width<=0||height<=0)return;
    function zoom(event:WheelEvent) {
      if(!event.deltaY||event.ctrlKey||event.metaKey)return;
      event.preventDefault();
      const bounds=(event.currentTarget as HTMLDivElement).getBoundingClientRect();
      const offsetX=Math.max(left,Math.min(left+width,event.clientX-bounds.left));
      const offsetY=Math.max(top,Math.min(top+height,event.clientY-bounds.top));
      const imageX=(offsetX-left)/width;
      const imageY=(offsetY-top)/height;
      const delta=event.deltaY*(event.deltaMode===1?16:event.deltaMode===2?size.h:1);
      const maximum=Math.max(8,1/(dpr*ratio));
      const nextScale=Math.min(maximum,Math.max(1,scale*Math.exp(-delta*.002)));
      clearEye();
      if(nextScale===1){
        choose(FIT);
        return;
      }
      choose({mode:'zoom',scale:nextScale,
        x:imageX+(size.w/2-offsetX)/(fitWidth*nextScale),
        y:imageY+(size.h/2-offsetY)/(fitHeight*nextScale)});
    }
    element.addEventListener('wheel',zoom,{passive:false});
    return ()=>element.removeEventListener('wheel',zoom);
  },[wheelZoom,image,width,height,left,top,size,scale,fitWidth,fitHeight,ratio,dpr,clearEye,choose]);

  const boxes: {box:Box;kind:string}[]=[];
  if(roi) for(const face of photo.analysis?.roi.faces||[]){
    boxes.push({box:face.box,kind:'face'});
    for(const e of face.eyes) if(e.reliable)boxes.push({box:e.box,kind:'eye'});
  }
  return <div ref={ref} className={'viewport '+(pannable?'pannable':'')} tabIndex={0} aria-label={photo.filename}
    onPointerDown={event=>{
      if(!pannable||event.button!==0||width<=0||height<=0)return;
      event.currentTarget.setPointerCapture(event.pointerId);
      const vx=(size.w/2-left)/width,vy=(size.h/2-top)/height;
      drag.current={pointerId:event.pointerId,x:event.clientX,y:event.clientY,vx,vy};
      choose({...viewport,x:vx,y:vy});
      clearEye();
    }}
    onPointerMove={event=>{
      const start=drag.current;
      if(!start||start.pointerId!==event.pointerId||width<=0||height<=0)return;
      choose({...viewport,x:start.vx+(start.x-event.clientX)/width,y:start.vy+(start.y-event.clientY)/height});
    }}
    onLostPointerCapture={()=>{drag.current=null;}}
    onDoubleClick={()=>choose(viewport.mode==='fit'?{...FIT,mode:'pixels'}:FIT)}>
    {image?<><canvas ref={canvasRef} className="viewer-image" role="img" aria-label={photo.filename}
      width={Math.ceil(size.w*dpr)} height={Math.ceil(size.h*dpr)}
      data-resolution={fullImage?'full':'thumbnail'}/>
      {boxes.map(({box:[x1,y1,x2,y2],kind},i)=><span key={i} className={'roi '+kind}
        style={{left:left+x1*width,top:top+y1*height,width:(x2-x1)*width,height:(y2-y1)*height}}/>)}</>:
      <div className="thumb-empty"><ImageOff size={24}/><small>{(full.error||thumb.error||decodedThumb?.failed)&&errorText(full.error||thumb.error||'','Không tải được ảnh.')}</small></div>}
    {zoomed&&!fullImage&&<span className="loading-full">{(full.error||decodedFull?.failed)?errorText(full.error||'','Không tải được ảnh gốc.'):(viewport.mode==='pixels'?'100%…':'Đang tải ảnh gốc…')}</span>}
  </div>;
}
