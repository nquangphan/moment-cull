import {useCallback,useEffect,useMemo,useRef,useState,type MouseEvent} from 'react';
import {useVirtualizer} from '@tanstack/react-virtual';
import {Aperture,Archive,ArrowLeft,Check,ChevronRight,CircleAlert,Clock3,Columns2,Folder,FolderInput,FolderOpen,
  Grid2X2,Image as Picture,Layers,Lock,Pause,Play,Plus,RotateCcw,ScanLine,Search,Settings2,ShieldCheck,
  SlidersHorizontal,Star,Trash2,TriangleAlert,Undo2,Unlock,WifiOff,X} from 'lucide-react';
import {Button,Modal} from '../components/ui';
import {Gallery,MomentCard,PhotoCard,Thumbnail} from '../components/Gallery';
import {Viewer} from './Viewer';
import {clearThumbnailMemory} from '../hooks/usePhotoImage';
import {Settings} from './Settings';
import {ExportDialog,SelectionActions} from './ExportSelection';
import {SimilarityWorkspace} from './Similarity';
import {criteriaLabels,weightLabels,defaultSettings,filteredIds,on,pickFolder,rpc,type Detail,type ExportAction,type ExportScope,type Filter,type Job,type Model,type MomentList,type Photo,
 type PhotoQuery,type Receipt,type Session,type Settings as Preferences,type Sort,type SimilarityOptions,type StoredJob,type TrashPlan,type View} from '../stores/bridge';
import {bytes,date,filters,highConfidenceThreshold,reasons,views,type Translate} from '../stores/strings';
import {captureSourceText,decodeSourceText,errorText,statusText} from '../stores/localization';

const EMPTY:MomentList={items:[],stats:{photos:0,errors:0,missing:0,trashed:0},tabs:{bad:0,photos:0,grouped_photos:0,blurry:0,review:0,rejected:0,reject_center:0,errors:0},clock_warning:false};
const NAV=[['moments',Grid2X2],['photos',Picture],['similar',Layers],['duplicates',Archive],['bad',ScanLine],['review',CircleAlert],['rejected',X],
 ['reject_center',Layers],['errors',TriangleAlert],['trash',Archive]] as const;
const REJECT_FILTERS:Filter[]=['reject_center','possible_blur','blurry','review','rejected','kept'];
const DEFAULT_MOMENT_MODE='groups';
const PHOTO_FILTERS:Filter[]=['all','good','bad','needs_review','sharp','possible_blur','blurry','review','unscanned','rejected','kept','error'];
function useDebounce<T>(value:T,ms:number) {
  const [result,setResult]=useState(value);
  useEffect(()=>{const id=setTimeout(()=>setResult(value),ms);return ()=>clearTimeout(id);},[value,ms]);
  return result;
}
type DialogState={kind:'export';scope:ExportScope;history?:boolean}|{kind:'import';root:string}|{kind:'rename'|'remove'|'reset'|'settings'}|{kind:'trash'; similarity?:SimilarityOptions; ids?:string[]}|{kind:'restore';entry:Receipt};

export function App() {
  const [settings,setSettings]=useState<Preferences>(defaultSettings);
  const [sessions,setSessions]=useState<Session[]>([]);
  const [sid,setSid]=useState<string>();
  const [view,setView]=useState<View>('moments');
  const [mid,setMid]=useState<string>();
  const [momentMode,setMomentMode]=useState<'time'|'groups'|'ungrouped'|'blurry'|'best'>(DEFAULT_MOMENT_MODE);
  const [similarQuery,setSimilarQuery]=useState<string>();
  const [scopeIds,setScopeIds]=useState<string[]>([]);
  const [similarCounts,setSimilarCounts]=useState<Partial<Record<'visual'|'exact',{groups:number;photos:number}>>>({});
  const [photoMenu,setPhotoMenu]=useState<{pid:string;x:number;y:number}>();
  const similarOptions=useRef<SimilarityOptions|undefined>(undefined);
  const visibleSimilar=useRef<string[]>([]);
  const similarOwners=useRef(new Map<string,string>());
  const similarityView=view==='similar'||view==='duplicates'||view==='moment'&&['groups','ungrouped','best'].includes(momentMode);
  const [moments,setMoments]=useState(EMPTY);
  const [momentSelected,setMomentSelected]=useState<string[]>([]);
  const [photos,setPhotos]=useState<Photo[]>([]);
  const [cursor,setCursor]=useState<string|null>(null);
  const [selected,setSelected]=useState<string[]>([]);
  const [exportIds,setExportIds]=useState<string[]>([]);
  const [hideBad,setHideBad]=useState(false);
  const exportSet=useMemo(()=>new Set(exportIds),[exportIds]);
  const [autoSelecting,setAutoSelecting]=useState(false);
  const autoSelection=useRef<string[]>(undefined);
  const autoSelected=selected.length>0&&selected===autoSelection.current;
  const [focused,setFocused]=useState<string>();
  const [details,setDetails]=useState<Detail>();
  const [viewer,setViewer]=useState<string[]>([]);
  const [viewerDetails,setViewerDetails]=useState<Detail[]>([]);
  const [query,setQuery]=useState('');
  const search=useDebounce(query,180);
  const [filter,setFilter]=useState<Filter>();
  const [sort,setSort]=useState<Sort>('time');
  const [confidence,setConfidence]=useState(0);
  const [reason,setReason]=useState('');
  const [modal,setModal]=useState<DialogState>();
  const [models,setModels]=useState<Model[]>([]);
  const [download,setDownload]=useState<Job|null>(null);
  const [jobs,setJobs]=useState<StoredJob[]>([]);
  const [job,setJob]=useState<Job>();
  const [journal,setJournal]=useState<Receipt[]>([]);
  const [revision,advance]=useState(0);
  const [message,setMessage]=useState<{text:string;error:boolean}>();
  const [jump,setJump]=useState<{index:number;version:number}>();
  const [gap,setGap]=useState(3);
  const [sensitivity,setSensitivity]=useState(18);
  const gapSaved=useDebounce(gap,220);
  const sensitivitySaved=useDebounce(sensitivity,220);
  const active=sessions.find(x=>x.id===sid);
  const viewScope=useRef({view,mid});
  viewScope.current={view,mid};
  const sessionRef=useRef(sid);
  sessionRef.current=sid;
  const initialSession=useRef(false);
  const started=useRef(false);
  const loading=useRef(false);
  const anchor=useRef<string>(undefined);
  const version=useRef(0);
  const language='vi-VN';
  const t:Translate=useCallback((_en,vi)=>vi,[]);
  useEffect(()=>{document.documentElement.dataset.theme=settings.theme;},[settings.theme]);
  const notify=useCallback((text:string,error=false)=>setMessage({text,error}),[]);
  useEffect(()=>{if(!message)return;const id=setTimeout(()=>setMessage(undefined),message.error?10000:5000);return ()=>clearTimeout(id);},[message]);
  const run=useCallback(async <T,>(work:()=>Promise<T>):Promise<T|undefined>=>{
    try{return await work();}catch(error){notify(errorText(error),true);}
  },[notify]);
  const refresh=useCallback(()=>advance(r=>r+1),[]);
  const reload=useCallback(async ()=>{
    const rows=await rpc('list_sessions',{});
    setSessions(rows);
    if(!initialSession.current){
      initialSession.current=true;
      const prior=localStorage.getItem('momentcull.session');
      setSid((prior&&rows.find(x=>x.id===prior)?.id)||rows[0]?.id);
    }
  },[]);
  useEffect(()=>{
    void run(async ()=>{await reload();const next=await rpc('get_settings',{});setSettings(next);setSensitivity(next.sensitivity);started.current=true;
      setModels(await rpc('list_models',{}));});
  },[reload,run]);
  useEffect(()=>{
    let alive=true;let timer:ReturnType<typeof setTimeout>|undefined;
    const update=()=>{if(!timer)timer=setTimeout(()=>{timer=undefined;if(alive)refresh();},350);};
    const listeners=[
      ...['import_progress','scan_progress','job_error','job_completed','photo_ready','moment_updated','trash_result'].map(event=>on<Job>(event,payload=>{
        if(!alive)return;
        if(payload.stage==='model'){setDownload(payload);return;}
        if(payload.session===sessionRef.current&&payload.job){
          setJob(payload);
          if(event==='job_error'&&payload.error&&payload.status==='error')notify(errorText(payload.error),true);
          update();
        } else if(payload.session===sessionRef.current||event==='trash_result')update();
      })),
      on<string[]>('folders_dropped',paths=>{if(alive&&paths.length)setModal({kind:'import',root:paths[0]});})
    ];
    return ()=>{alive=false; if(timer)clearTimeout(timer);void Promise.all(listeners).then(functions=>functions.forEach(f=>f()));};
  },[notify,refresh]);
  useEffect(()=>{
    if(sid){localStorage.setItem('momentcull.session',sid);setJobs([]);}
    setJob(undefined);setExportIds([]);setHideBad(false);setSelected([]);setMomentSelected([]);setFocused(undefined);setViewer([]);setMoments(EMPTY);
    setView('moments');setMid(undefined);setMomentMode(DEFAULT_MOMENT_MODE);setSimilarQuery(undefined);setScopeIds([]);setSimilarCounts({});setFilter(undefined);setSort('time');anchor.current=undefined;setGap(active?.grouping_gap||settings.gap);
  },[sid]);
  useEffect(()=>{
    if(!sid)return;
    let live=true;
    void run(async ()=>{
      const data=await rpc('list_moments',{sid,query:search});
      if(live)setMoments(data);
    });
    void run(async ()=>{
      const records=await rpc('list_jobs',{sid});
      if(live)setJobs(records);
    });
    void run(async ()=>{
      const totals=await rpc('similarity_counts',{sid});
      if(live)setSimilarCounts(totals);
    });
    void run(async ()=>{
      const ids=await rpc('selection_summary',{sid});
      if(live)setExportIds(ids);
    });
    if(view==='trash')void run(async ()=>{
      const entries=await rpc('trash_journal',{sid});
      if(live)setJournal(entries);
    });
    return ()=>{live=false;};
  },[sid,revision,search,view,run]);
  const viewingReject=view==='reject_center';
  const defaultFilter:Filter=view==='bad'?'bad':view==='blurry'||view==='moment'&&momentMode==='blurry'?'possible_blur':view==='review'?'review':view==='rejected'?'rejected':view==='errors'?'error':viewingReject?'reject_center':'all';
  const selectedFilter=filter??defaultFilter;
  const request=useMemo<PhotoQuery|undefined>(()=>sid?{sid,moment:view==='moment'?mid:undefined,filter:selectedFilter,query:search,sort,hide_bad:hideBad&&view!=='bad',
    confidence:viewingReject?confidence:0,reason:viewingReject||view==='bad'||view==='moment'?reason:''}:undefined,[sid,view,mid,selectedFilter,search,sort,viewingReject,confidence,reason,hideBad]);
  const photoView=view!=='moments'&&view!=='trash'&&!similarityView;
  useEffect(()=>{
    if(!request||!photoView){setPhotos([]);setCursor(null);return;}
    let live=true; const current=++version.current;
    loading.current=true;
    void run(async ()=>{
      try{
        const total=Math.min(480,Math.max(120,photoCount.current));
        const page=await rpc('list_photos',{...request,limit:total});
        if(live){setPhotos(page.items);setCursor(page.cursor);}
      }finally{if(current===version.current)loading.current=false;}
    });
    return ()=>{live=false;};
  },[request,revision,photoView,run]);
  const photoCount=useRef(0);
  photoCount.current=photos.length;
  useEffect(()=>{photoCount.current=0;},[request]);
  const loadMore=useCallback(()=>{
    if(!request||!cursor||loading.current)return;
    loading.current=true;const current=version.current;
    void run(async ()=>{
      try{
        const page=await rpc('list_photos',{...request,cursor});
        if(current===version.current){
          setPhotos(existing=>{const ids=new Set(existing.map(p=>p.id));return [...existing,...page.items.filter(p=>!ids.has(p.id))];});
          setCursor(page.cursor);
        }
      }finally{if(current===version.current)loading.current=false;}
    });
  },[request,cursor,run]);
  useEffect(()=>{
    if(!focused||!photoView&&!similarityView){setDetails(undefined);return;}
    let live=true;
    void run(async ()=>{const value=await rpc('get_photo_detail',{pid:focused});if(live)setDetails(value);});
    return ()=>{live=false;};
  },[focused,photoView,similarityView,revision,run]);
  useEffect(()=>{
    if(!sid||!viewer.length){setViewerDetails([]);return;}
    let live=true;
    void run(async ()=>{
      const items=viewer.length>1?await rpc('compare_photos',{sid,ids:viewer,library:similarityView}):[await rpc('get_photo_detail',{pid:viewer[0]})];
      if(live)setViewerDetails(items);
    });
    return ()=>{live=false;};
  },[sid,viewer,revision,run,similarityView]);
  const focusedMoment=moments.items.find(x=>x.id===(mid||momentSelected[0]));
  const navigate=(next:View,moment?:string)=> {
    setScopeIds(selected);setSimilarQuery(undefined);setMomentMode(DEFAULT_MOMENT_MODE);setView(next);setMid(moment);setFilter(undefined);setReason('');setSelected([]);setFocused(undefined);
    setMomentSelected([]);setJump(undefined);anchor.current=undefined;
    setSort(next==='blurry'?'softest':'time');
  };
  const nav=(next:View)=>navigate(next);
  const openMoment=(id:string)=>navigate('moment',id);
  const findSimilar=(pid:string)=>{
    setPhotoMenu(undefined);setViewer([]);setViewerDetails([]);
    if(view!=='similar')navigate('similar');
    setSelected([]);setSimilarQuery(pid);
  };
  const openPhotoMenu=(pid:string,event:MouseEvent)=>{
    event.preventDefault();
    setPhotoMenu({pid,x:Math.max(8,Math.min(event.clientX,window.innerWidth-225)),
      y:Math.max(8,Math.min(event.clientY,window.innerHeight-45))});
  };
  useEffect(()=>{
    if(!photoMenu)return;
    const close=()=>setPhotoMenu(undefined);
    const key=(e:KeyboardEvent)=>{if(e.key==='Escape')close();};
    window.addEventListener('click',close);window.addEventListener('keydown',key);
    return ()=>{window.removeEventListener('click',close);window.removeEventListener('keydown',key);};
  },[photoMenu]);
  const browse=()=>void run(async()=>{const root=await pickFolder();if(root)setModal({kind:'import',root});});
  const rerank=()=>void run(async()=>{
    if(sid)await rpc('refresh_rankings',{sid,request:crypto.randomUUID()});
    refresh();
  });
  const settingsRankTimer=useRef<ReturnType<typeof setTimeout>>(undefined);
  const update=useCallback((values:Partial<Preferences>)=>void run(async ()=>{
    setSettings(await rpc('update_settings',{values}));
    if(values.criteria||values.ranking_weights||values.prefer_smile!==undefined){
      clearTimeout(settingsRankTimer.current);
      settingsRankTimer.current=setTimeout(()=>{
        const id=sessionRef.current;
        if(id)void run(async()=>{await rpc('refresh_rankings',{sid:id,request:crypto.randomUUID()});refresh();});
      },220);
    } else refresh();
  }),[refresh,run]);
  useEffect(()=>{
    if(started.current&&sensitivitySaved===sensitivity&&sensitivitySaved!==settings.sensitivity)update({sensitivity:sensitivitySaved});
  },[sensitivitySaved,sensitivity,settings.sensitivity,update]);
  useEffect(()=>{
    if(!sid||gapSaved!==gap||!active||active.grouping_gap===gapSaved)return;
    void run(async()=>{await rpc('regroup',{sid,gap:gapSaved});await reload();refresh();});
  },[gapSaved]);
  const openViewer=useCallback((ids:string[])=>{
    if(!ids.length)return;
    setViewer(ids);
  },[]);
  const decide=useCallback((status:Photo['manual_status'],ids=selected)=>void run(async()=>{
    if(!sid||!ids.length)return;
    const bySession=new Map<string,string[]>();
    for(const id of ids){
      const owner=similarityView?similarOwners.current.get(id)||sid:sid;
      bySession.set(owner,[...(bySession.get(owner)||[]),id]);
    }
    for(const [owner,members] of bySession)await rpc('set_decisions',{sid:owner,ids:members,status});
    refresh();
  }),[selected,sid,run,refresh,similarityView]);
  const cover=(id:string)=>void run(async()=>{
    if(!sid)return;await rpc('set_cover',{sid:similarityView?similarOwners.current.get(id)||sid:sid,pid:id});refresh();await reload();
  });
  const go=(direction:number,forViewer=false)=>{
    const ids=similarityView?visibleSimilar.current:photos.map(p=>p.id);
    if(!ids.length)return;
    const current=ids.indexOf(forViewer?viewer[0]:focused||'');
    const head=Math.min(ids.length-1,Math.max(0,current+direction));
    if(forViewer){
      const start=Math.min(head,ids.length-viewer.length);
      if(start>=0)setViewer(ids.slice(start,start+viewer.length));
    }else{
      const id=ids[head];setFocused(id);setSelected([id]);anchor.current=id;
      setJump(j=>({index:head,version:(j?.version||0)+1}));
    }
  };
  const all=(invert=false)=>void run(async()=>{
    if(!request)return;
    const ids=similarityView?visibleSimilar.current:await filteredIds(request);
    const previous=new Set(selected);
    setSelected(invert?ids.filter(id=>!previous.has(id)):ids);
  });
  const undo=()=>void run(async()=>{
    if(!sid)return;
    if(await rpc('undo',{sid})){await reload();const session=(await rpc('list_sessions',{})).find(item=>item.id===sid);
      if(session)setGap(session.grouping_gap);refresh();notify(t('Catalog change undone','Đã hoàn tác thay đổi'));}
  });
  const compare=()=>{if(selected.length>=2&&selected.length<=4)openViewer(selected);else notify(t('Select two to four photos to compare.','Chọn từ hai đến bốn ảnh để so sánh.'),true);};
  const exportQueue=useRef<Promise<unknown>>(Promise.resolve());
  const exportRevision=useRef(0);
  const applyExport=(action:ExportAction,scope:ExportScope={},top?:number,allow_bad?:boolean,ids?:string[])=>{
    if(!sid)return;
    const version=++exportRevision.current;
    if(action==='toggle'&&ids?.length===1){
      const id=ids[0];
      setExportIds(previous=>previous.includes(id)?previous.filter(value=>value!==id):[...previous,id]);
    }
    exportQueue.current=exportQueue.current.then(async()=>{
      try {
        const updated=await rpc('export_selection',{sid,action,...scope,top,allow_bad,ids});
        if(sessionRef.current!==sid||version!==exportRevision.current)return;
        setExportIds(updated);
        const listing=await rpc('list_moments',{sid,query:search});
        if(sessionRef.current===sid&&version===exportRevision.current)setMoments(listing);
      } catch(error) {
        notify(errorText(error),true);
        if(sessionRef.current===sid&&version===exportRevision.current){
          const updated=await run(()=>rpc('selection_summary',{sid}));
          if(updated&&sessionRef.current===sid&&version===exportRevision.current)setExportIds(updated);
        }
      }
    });
  };
  const toggleExport=(id:string)=>applyExport('toggle',{},undefined,undefined,[id]);
  const openExport=(scope:ExportScope={})=>setModal({kind:'export',scope});
  const openTrash=(options?:SimilarityOptions)=>{
    if(similarityView&&!(options||similarOptions.current))return;
    setModal({kind:'trash',similarity:options||(similarityView?similarOptions.current:undefined),ids:[...selected]});
  };
  useEffect(()=>{
    const keyboard=(e:KeyboardEvent)=>{
      if(modal||viewer.length||e.defaultPrevented||e.target instanceof HTMLElement&&e.target.closest('input,textarea,select,[contenteditable],[role=dialog]'))return;
      const key=e.key.toLowerCase();
      if((e.metaKey||e.ctrlKey)&&key==='a'&&(photoView||similarityView)){e.preventDefault();all();return;}
      if((e.metaKey||e.ctrlKey)&&key==='z'){e.preventDefault();undo();return;}
      if(!e.metaKey&&!e.ctrlKey&&!e.altKey&&sid){
        if(key==='e'){e.preventDefault();openExport();return;}
        if(key==='b'){e.preventDefault();applyExport('best',view==='moment'?{moment:mid}:{});return;}
        if(key==='s'&&focused){e.preventDefault();toggleExport(focused);return;}
        if(key==='k'&&focused){e.preventDefault();void run(async()=>{
          const photo=await rpc('get_photo_detail',{pid:focused});
          await rpc('set_decisions',{sid,ids:[focused],locked:!photo.decision?.locked});refresh();
        });return;}
      }
      if(!photoView&&!similarityView||e.metaKey||e.ctrlKey||e.altKey)return;
      if(key==='escape'){setSelected([]);setFocused(undefined);}
      if(e.key===' '&&focused){e.preventDefault();openViewer([focused]);}
      if(e.key==='ArrowLeft'||e.key==='ArrowRight'||e.key==='ArrowUp'||e.key==='ArrowDown'){
        e.preventDefault();go(e.key==='ArrowLeft'||e.key==='ArrowUp'?-1:1);
      }
      if(key==='p')decide('kept');
      if(key==='x'||key==='r')decide('rejected');
      if(key==='u')decide('none');
      if(key==='c')compare();
      if((key==='delete'||key==='backspace')&&selected.length){e.preventDefault();openTrash();}
    };
    window.addEventListener('keydown',keyboard);
    return ()=>window.removeEventListener('keydown',keyboard);
  });
  const select=(photo:Photo,event:MouseEvent)=>{
    setFocused(photo.id);
    if(event.shiftKey&&anchor.current){
      const start=photos.findIndex(p=>p.id===anchor.current);const end=photos.findIndex(p=>p.id===photo.id);
      if(start>=0)setSelected(photos.slice(Math.min(start,end),Math.max(start,end)+1).map(p=>p.id));
    }else if(event.metaKey||event.ctrlKey){
      setSelected(values=>values.includes(photo.id)?values.filter(id=>id!==photo.id):[...values,photo.id]);anchor.current=photo.id;
    }else{setSelected([photo.id]);anchor.current=photo.id;}
  };
  const autoSelect=()=>{
    if(autoSelected){
      autoSelection.current=undefined;
      setSelected([]);
      notify('Đã bỏ chọn ảnh mờ');
      return;
    }
    if(!sid)return;
    setAutoSelecting(true);
    void run(async()=>{
      try{
        const moment=view==='moment'?mid:undefined;
        const candidates=await rpc('select_candidates',{sid,moment,confidence:viewingReject?confidence:0,reason:viewingReject?reason:''});
        if(sessionRef.current!==sid||viewScope.current.view!==view||viewScope.current.mid!==mid)return;
        navigate(moment?'moment':'blurry',moment);
        setQuery('');
        setSort('softest');
        setFilter(candidates.length?'blurry':'possible_blur');
        autoSelection.current=candidates;
        setSelected(candidates);
        notify(candidates.length
          ?`Đã chọn ${candidates.length} ảnh hợp lệ`
          :'Chưa có ảnh đủ điều kiện chọn tự động. Bạn có thể duyệt ảnh nghi mất nét tại đây.');
      }finally{
        setAutoSelecting(false);
      }
    });
  };
  const latest=jobs[0];
  const activeJob=job&&['running','paused'].includes(job.status)?job:latest&&['running','paused'].includes(latest.status)?
    {job:latest.id,status:latest.status,stage:latest.stage,done:latest.progress,total:latest.total}:null;
  const ready=models.length>0&&models.filter(m=>!m.optional).every(m=>m.installed);
  const stage=activeJob?.stage;
  const heading=view==='moment'&&focusedMoment?date(focusedMoment.start_time,language,true):t(...views[view]);
  const selectedSet=useMemo(()=>new Set(selected),[selected]);
  const momentMap=useMemo(()=>new Map(moments.items.map(item=>[item.id,item])),[moments.items]);
  const empty=<div className="empty-state">
    <div className="empty-mark"><span/><Aperture size={49} strokeWidth={1.15}/></div>
    <h2>{!sid?t('Bring a shoot into focus','Đưa buổi chụp vào tiêu điểm'):view==='moments'?t('No moments to display','Chưa có khoảnh khắc để hiển thị'):t('No photos match this view','Không có ảnh phù hợp')}</h2>
    <p>{!sid?t('Choose a folder or drop it anywhere in the workspace. MomentCull reads your photos in place and keeps the catalog on this Mac.','Chọn hoặc thả thư mục vào cửa sổ. MomentCull đọc ảnh tại chỗ và lưu thư viện trên máy Mac này.'):
      search?t('Try a different filename, time, or session name.','Thử tên tệp, thời gian hoặc tên buổi khác.'):
      activeJob?t('Photos appear as their previews become available.','Ảnh xuất hiện ngay khi có bản xem trước.'):
      t('Try a different filter or check the session for file issues.','Thử bộ lọc khác hoặc kiểm tra lỗi tệp trong buổi.')}</p>
    {!sid?<Button className="primary" onClick={browse}><FolderPlus/>{t('Import folder','Nhập thư mục')}</Button>:
      search?<Button onClick={()=>setQuery('')}>{t('Clear search','Xóa tìm kiếm')}</Button>:null}
  </div>;

  return <div className="app-shell">
    <header className="topbar">
      <div className="wordmark"><div className="brand-icon"><Aperture size={19}/></div><div>Moment<span>Cull</span></div></div>
      <Button className="primary import" onClick={browse}><Plus size={16}/>{t('Import folder','Nhập thư mục')}</Button>
      <label className="searchbox"><Search size={16}/><input aria-label={t('Search catalog','Tìm trong thư viện')} value={query} onChange={e=>setQuery(e.target.value)}
        placeholder={t('Search filename, time, session…','Tìm tên ảnh, thời gian, buổi…')}/>{query&&<button className="bare" onClick={()=>setQuery('')} aria-label={t('Clear search','Xóa tìm kiếm')}><X size={14}/></button>}</label>
      <div className="top-spacer"/>
      {activeJob&&sid&&<div className="job-controls"><span>{stage==='similarity_features'?'Trích đặc trưng':stage==='similarity_pairs'?'Đối chiếu ảnh':stage==='analysis'?'Đang phân tích':'Đang nhập'} {activeJob.done}/{activeJob.total||'—'}{activeJob.total>0&&' · '+Math.round(100*activeJob.done/activeJob.total)+'%'}{job?.groups!==undefined&&' · '+job.groups+' nhóm'}{job?.moment&&' · '+date(momentMap.get(job.moment)?.start_time??null,language,true)}</span>
        <progress max={activeJob.total||1} value={activeJob.done}/>
        <Button className="icon-button" aria-label={activeJob.status==='paused'?t('Resume','Tiếp tục'):t('Pause','Tạm dừng')}
          onClick={()=>void run(async()=>{await rpc(activeJob.status==='paused'?'resume_scan':'pause_scan',{sid,job_id:activeJob.job});refresh();})}>{activeJob.status==='paused'?<Play size={14}/>:<Pause size={14}/>}</Button>
        <Button className="icon-button" aria-label={t('Cancel job','Hủy tác vụ')} onClick={()=>void run(async()=>{await rpc('cancel_scan',{sid,job_id:activeJob.job});refresh();})}><X size={15}/></Button></div>}
      <Button className="icon-button settings-btn" aria-label={t('Preferences','Tùy chọn')} title={t('Preferences','Tùy chọn')} onClick={()=>setModal({kind:'settings'})}><Settings2 size={19}/></Button>
    </header>
    <div className="workspace">
      <aside className="left-panel">
        <div className="panel-heading"><span>{t('Sessions','Buổi chụp')}</span><button className="bare" onClick={browse} aria-label={t('Add session','Thêm buổi chụp')}><Plus size={16}/></button></div>
        <div className="session-list">{sessions.length?sessions.map(session=><button key={session.id} className={'nav-button '+(sid===session.id?'active':'')} onClick={()=>setSid(session.id)} title={session.root_path}>
          <Folder size={15}/><span>{session.name}</span>{sid===session.id&&<ChevronRight size={13}/>}</button>):<p>{t('No sessions yet','Chưa có buổi chụp')}</p>}</div>
        <div className="panel-heading workspace-label">{t('Workspace','Không gian làm việc')}</div>
        <nav aria-label={t('Workspace','Không gian làm việc')}>{NAV.map(([key,Icon])=>{
          const similarityCount=key==='similar'?similarCounts.visual:key==='duplicates'?similarCounts.exact:undefined;
          const count=key==='similar'||key==='duplicates'?similarityCount?.photos||0:key==='moments'?moments.items.length:key==='trash'?(moments.stats.trashed||0):moments.tabs[key];
          const countLabel=similarityCount?`${similarityCount.groups} nhóm · ${similarityCount.photos} ảnh`:key==='moments'?`${count.toLocaleString(language)} khoảnh khắc`:
            key==='trash'?`${count} ảnh trong Thùng rác`:`${count} ảnh`;
          const label=t(...views[key]);
          return <button key={key} className={'nav-button '+(view===key||view==='moment'&&key==='moments'?'active':'')}
            aria-label={label} aria-description={sid?countLabel:undefined} title={sid?countLabel:undefined}
            disabled={!sid} onClick={()=>nav(key)}><Icon size={16}/><span>{label}</span>
            {sid&&<small aria-hidden="true">{count.toLocaleString(language)}</small>}</button>;
        })}</nav>
        <div className="panel-heading timeline-heading"><Clock3 size={14}/>{t('Timeline','Dòng thời gian')}</div>
        <Timeline moments={moments.items} language={language} t={t} active={focusedMoment?.id} select={(index)=>{
          nav('moments');setMomentSelected([moments.items[index].id]);setJump(j=>({index,version:(j?.version||0)+1}));}}/>
      </aside>
      <main className="main-panel">
        <div className="gallery-header">
          <div><div className="breadcrumb">{active?.name||t('Catalog','Thư viện')}{view==='moment'&&<> <ChevronRight size={12}/> {t('Moments','Khoảnh khắc')}</>}</div>
            <div className="gallery-title">{view==='moment'&&<Button className="icon-button" aria-label={t('Back to moments','Về danh sách khoảnh khắc')} onClick={()=>nav('moments')}><ArrowLeft size={18}/></Button>}<h1>{heading}</h1></div>
            <p>{view==='moments'?t(`${moments.items.length.toLocaleString(language)} moments`,`${moments.items.length.toLocaleString(language)} khoảnh khắc`):
              view==='trash'?t(`${journal.length} journal entries`,`${journal.length} mục nhật ký`):
              similarityView?null:t(`${photos.length}${cursor?'+':''} photos`,`${photos.length}${cursor?'+':''} ảnh`)}</p></div>
          <div className="gallery-settings"><Grid2X2 size={15}/><input type="range" aria-label={t('Thumbnail size','Kích thước ảnh thu nhỏ')} min="112" max="360" value={settings.thumbnail_size}
            onChange={e=>{const value=Number(e.target.value);setSettings(s=>({...s,thumbnail_size:value}));}}
            onPointerUp={e=>update({thumbnail_size:Number(e.currentTarget.value)})} onKeyUp={e=>update({thumbnail_size:Number(e.currentTarget.value)})}/></div>
        </div>
        {sid&&view!=='trash'&&<SelectionActions label={view==='moment'?'Khoảnh khắc':'Toàn buổi'} scope={view==='moment'?{moment:mid}:{}}
          apply={applyExport} open={openExport} hide={hideBad} toggleHide={()=>setHideBad(!hideBad)}/>}
        {view==='moment'&&<div className="filters">
          <select aria-label="Chế độ khoảnh khắc" value={momentMode} onChange={e=>{
            setMomentMode(e.target.value as typeof momentMode);setFilter(undefined);setReason('');setSelected([]);setFocused(undefined);
          }}><option value="time">Thứ tự thời gian</option><option value="groups">Nhóm ảnh tương tự</option>
            <option value="ungrouped">Ảnh riêng</option><option value="blurry">Ảnh mờ</option><option value="best">Ảnh tốt nhất</option></select>
        </div>}
        {photoView&&<div className="filters">
          {selectedFilter==='possible_blur'&&<p className="muted w-full">{t('Review blur signals here. Automatic selection uses the high-confidence filter.',
            'Xem các dấu hiệu mất nét tại đây. Nút Chọn ảnh mờ chỉ chọn ảnh đủ độ tin cậy.')}</p>}
          {selectedFilter==='review'&&<p className="muted w-full">{t('These photos have been analyzed. The result was inconclusive, so check them by eye.',
            'App đã phân tích các ảnh này nhưng kết quả chưa rõ. Hãy mở ảnh để tự kiểm tra độ nét.')}</p>}
          <label className="sr-only" htmlFor="photo-filter">{t('Filter photos','Lọc ảnh')}</label>
          <select id="photo-filter" value={selectedFilter} onChange={e=>{setFilter(e.target.value as Filter);setSelected([]);setFocused(undefined);anchor.current=undefined;}}>
            {[...new Set([defaultFilter,...(viewingReject?REJECT_FILTERS:PHOTO_FILTERS)])].map(k=><option key={k} value={k}>{t(...filters[k])}</option>)}
          </select>
          <label className="sr-only" htmlFor="sort">{t('Sort photos','Sắp xếp ảnh')}</label>
          <select id="sort" value={sort} onChange={e=>setSort(e.target.value as Sort)}>
            <option value="softest">{t('Lowest sharpness first','Ít nét nhất trước')}</option><option value="time">{t('Capture time','Giờ chụp')}</option><option value="name">{t('Filename','Tên tệp')}</option><option value="sharpness">{t('Sharpness score','Điểm độ nét')}</option>
          </select>
          {viewingReject&&<select aria-label={t('Minimum confidence','Độ tin cậy tối thiểu')} value={confidence} onChange={e=>setConfidence(Number(e.target.value))}><option value="0">{t('Any confidence','Mọi mức tin cậy')}</option><option value={highConfidenceThreshold}>≥ {Math.round(highConfidenceThreshold*100)}%</option><option value=".8">≥ 80%</option></select>}
          {(viewingReject||view==='bad'||view==='moment')&&<select aria-label={t('Filter by reason','Lọc theo lý do')} value={reason} onChange={e=>setReason(e.target.value)}><option value="">{t('All reasons','Mọi lý do')}</option>
                        {Object.entries(criteriaLabels).map(([key,label])=><option key={key} value={key}>{label}</option>)}
              {viewingReject&&Object.entries(reasons).map(([key,labels])=><option key={key} value={key}>{t(...labels)}</option>)}</select>}
          <div className="top-spacer"/>
          <Button onClick={()=>all()}>{t('Select all','Chọn tất cả')}</Button><Button disabled={!selected.length} onClick={()=>setSelected([])}>{t('Deselect','Bỏ chọn')}</Button>
          <Button onClick={()=>all(true)}>{t('Invert','Đảo lựa chọn')}</Button>
        </div>}
        {view==='moments'?<Gallery items={moments.items} size={settings.thumbnail_size} jump={jump} empty={empty}
          render={(item,index)=><MomentCard key={item.id} item={item} index={index} language={language} t={t} selected={momentSelected.includes(item.id)} revision={item.cover_mtime||0}
            choose={event=>{if(event.metaKey||event.ctrlKey||event.shiftKey)setMomentSelected(values=>values.includes(item.id)?values.filter(id=>id!==item.id):[...values,item.id]);
              else openMoment(item.id);}} open={()=>openMoment(item.id)}/>}/>:
          view==='trash'?<div className="journal-page">{journal.length?journal.map(record=><div className="journal-row" key={record.entry_id}>
            <div><strong>{record.original_path.split('/').at(-1)}</strong><small>{record.original_path}</small>{record.error&&<small className="error-text">{errorText(record.error)}</small>}</div>
            <span className="tag">{statusText(record.status)}</span>
            {record.status==='trashed'&&record.trash_path&&<Button onClick={()=>setModal({kind:'restore',entry:record})}><RotateCcw size={14}/>{t('Restore','Khôi phục')}</Button>}</div>):<div className="empty-state"><Archive size={42}/><h2>{t('Trash journal is empty','Nhật ký Thùng rác trống')}</h2></div>}</div>:
          similarityView&&sid?<SimilarityWorkspace key={sid+view+(mid||'')} sid={sid} mid={view==='moment'?mid:undefined}
            exact={view==='duplicates'} pid={view==='similar'?similarQuery:undefined} initialIds={scopeIds}
            moments={moments.items} revision={revision} search={search} size={settings.thumbnail_size} t={t} busy={!!activeJob}
            selected={selected} setSelected={setSelected} keep={ids=>decide('kept',ids)} open={openViewer} focus={setFocused} setJob={setJob}
            exportSet={exportSet} toggleExport={toggleExport} applyExport={applyExport} openExport={openExport} hideBad={hideBad} toggleHide={()=>setHideBad(!hideBad)}
            trash={openTrash} context={openPhotoMenu} endFind={()=>{setSimilarQuery(undefined);setSelected([]);}} changed={refresh}
            publish={(options,ids,owners)=>{similarOptions.current=options;visibleSimilar.current=ids;similarOwners.current=owners;}}
            updateCounts={counts=>setSimilarCounts({visual:{groups:counts.groups,photos:counts.grouped},
              exact:{groups:counts.exact_groups,photos:counts.exact_photos}})}
            mode={view==='moment'&&momentMode!=='time'&&momentMode!=='blurry'?momentMode:undefined}/>:
          <Gallery key={view+':'+mid} items={photos} size={settings.thumbnail_size} loadMore={loadMore} jump={jump} empty={empty}
            render={item=><PhotoCard key={item.id} item={item} t={t} selected={selectedSet.has(item.id)} cover={momentMap.get(item.moment_id||'')?.cover_photo_id===item.id}
              exportChecked={exportSet.has(item.id)} toggleExport={()=>toggleExport(item.id)}
              revision={item.mtime||0} select={e=>select(item,e)} findSimilar={e=>openPhotoMenu(item.id,e)} open={()=>item.availability==='present'&&item.decode_status!=='error'&&openViewer([item.id])}
              momentText={viewingReject?date(momentMap.get(item.moment_id||'')?.start_time??null,language,true):undefined}/>}/>}
      </main>
      <aside className="inspector">
        <div className="inspector-heading"><SlidersHorizontal size={16}/><strong>{t('Inspector','Chi tiết')}</strong></div>
        <div className="inspector-scroll">
          <section><div className="section-title">{t('Session overview','Tổng quan buổi chụp')}</div>
            <div className="stats"><div><strong>{moments.stats.photos}</strong><small>{t('Files','Tệp')}</small></div><div><strong>{moments.items.length}</strong><small>{t('Moments','Khoảnh khắc')}</small></div>
              <div><strong>{moments.items.reduce((a,b)=>a+(b.review||0),0)}</strong><small>{t('Review','Xem lại')}</small></div></div></section>
          {moments.clock_warning&&<div className="inline-alert"><TriangleAlert size={16}/>{t('Multiple camera clocks or time sources. Check alignment before merging.','Có nhiều đồng hồ máy ảnh hoặc nguồn thời gian. Kiểm tra trước khi gộp.')}</div>}
          {!!moments.stats.missing&&<div className="inline-alert"><CircleAlert size={15}/>{moments.stats.missing} {t('missing files. Relink the folder or reconnect the volume.','tệp bị thiếu. Liên kết lại hoặc gắn lại ổ đĩa.')}</div>}
          <section><div className="section-title">{t('Analysis controls','Điều khiển phân tích')}</div>
            <label className="slider-label" htmlFor="gap">{t('Moment gap','Khoảng cách khoảnh khắc')}<b>{gap.toFixed(1)} s</b></label>
            <input id="gap" type="range" min=".5" max="60" step=".5" disabled={!sid} value={gap} onChange={e=>setGap(Number(e.target.value))}/><div className="slider-range"><span>0.5 s</span><span>60 s</span></div>
            <label className="slider-label spaced" htmlFor="sensitivity">{t('Blur sensitivity','Độ nhạy mất nét')}<b>{sensitivity}</b></label>
            <input id="sensitivity" type="range" min="0" max="100" value={sensitivity} onChange={e=>setSensitivity(Number(e.target.value))}/><div className="slider-range"><span>{t('Conservative','Thận trọng')}</span><span>{t('Sensitive','Nhạy')}</span></div>
            <label className="inspector-toggle"><input type="checkbox" checked={!!active?.config.smart} disabled={!active} onChange={e=>{const smart=e.target.checked;
              if(sid)void run(async()=>{await rpc('regroup',{sid,smart});await reload();refresh();});}}/>{t('Smart grouping','Nhóm thông minh')}</label>
          </section>
          {view==='moment'&&focusedMoment&&<section><div className="section-title">{t('Moment tools','Công cụ khoảnh khắc')}</div>
            <p className="muted">{captureSourceText(focusedMoment.timestamp_source)} · {focusedMoment.domain==='camera'?t('Camera clock','Đồng hồ máy ảnh'):focusedMoment.domain==='utc'?'UTC':'—'}</p>
            <Button disabled={selected.length!==1} onClick={()=>void run(async()=>{if(sid){await rpc('split_moment',{sid,pid:selected[0]});await reload();refresh();}})}>{t('Split at selected photo','Tách tại ảnh đã chọn')}</Button>
            <Button disabled={selected.length!==1} onClick={()=>cover(selected[0])}><Star size={14}/>{t('Set cover','Đặt ảnh bìa')}</Button>
          </section>}
          {view==='moments'&&sid&&<section><div className="section-title">{t('Grouping tools','Công cụ gộp nhóm')}</div>
            <p className="muted">{t('⌘-click two adjacent moments to merge them.','⌘-bấm hai khoảnh khắc liền kề để gộp.')}</p>
            <Button disabled={momentSelected.length!==2} onClick={()=>void run(async()=>{await rpc('merge_moments',{sid,left:momentSelected[0],right:momentSelected[1]});setMomentSelected([]);await reload();refresh();})}>{t('Merge selected','Gộp đã chọn')}</Button>
            <Button disabled={!active||!active.config.cuts.length&&!active.config.joins.length&&!active.config.covers.length} onClick={()=>setModal({kind:'reset'})}>{t('Reset manual grouping','Đặt lại nhóm thủ công')}</Button>
          </section>}
          {details&&(photoView||similarityView)&&<PhotoInspector detail={details} find={()=>findSimilar(details.id)} t={t} openRelated={()=>{
            const group=[details.id,...details.related].slice(0,4);
            if(group.length>=2)openViewer(group);
          }} lock={()=>void run(async()=>{if(sid){await rpc('set_decisions',{sid:details.session_id||sid,ids:[details.id],locked:details.decision?.locked!==1});refresh();}})}
            retry={()=>void run(async()=>{if(sid)setJob(await rpc('rescan',{sid:details.session_id||sid,ids:[details.id],force:true}));})}/>}
          {active&&sid&&<section><div className="section-title">{t('Session tools','Công cụ buổi chụp')}</div>
            <div className="inspector-tools">
              <Button disabled={!!activeJob} onClick={()=>void run(async()=>setJob(await rpc('rescan',{sid})))}><RotateCcw size={14}/>{t('Rescan','Quét lại')}</Button>
              <Button disabled={!!activeJob} onClick={()=>void run(async()=>setJob(await rpc('start_scan',{sid})))}><ScanLine size={14}/>{t('Scan AI','Phân tích AI')}</Button>
              <Button disabled={!!activeJob} onClick={()=>void run(async()=>{const root=await pickFolder();if(root){await rpc('relink',{sid,root});await reload();refresh();}})}><FolderInput size={14}/>{t('Relink','Liên kết lại')}</Button>
              <Button onClick={()=>setModal({kind:'rename'})}>{t('Rename','Đổi tên')}</Button>
              <Button disabled={!!activeJob} onClick={()=>setModal({kind:'remove'})}>{t('Remove','Bỏ khỏi thư viện')}</Button>
              {latest&&['cancelled','interrupted','error'].includes(latest.status)&&!activeJob&&<Button onClick={()=>void run(async()=>{const next=await rpc('resume_scan',{sid,job_id:latest.id});if(typeof next==='object')setJob(next);refresh();})}><Play size={14}/>{t('Resume job','Tiếp tục tác vụ')}</Button>}
            </div>
            <details className="session-options"><summary>{t('Capture time and ranking','Giờ chụp và xếp hạng')}</summary>
              {([['allow_create','Allow EXIF CreateDate','Cho phép EXIF CreateDate'],['allow_file','Allow file modification time','Cho phép thời điểm sửa tệp'],['aesthetic','Use aesthetic ranking','Dùng xếp hạng thẩm mỹ']] as const)
                .map(([key,en,vi])=><label key={key}><input type="checkbox" checked={active.config[key]} disabled={!!activeJob} onChange={e=>{const enabled=e.target.checked;
                  void run(async()=>{await rpc('regroup',{sid,[key]:enabled});await reload();if(key!=='aesthetic')setJob(await rpc('rescan',{sid,force:true,scan:false}));refresh();});}}/>{t(en,vi)}</label>)}
            </details>
          </section>}
        </div>
      </aside>
    </div>
    <footer className="bottombar">
      <div className="offline"><WifiOff size={14}/>{t('On-device','Trên thiết bị')}</div><span className="foot-divider"/>
      <button className={'bare model-status '+(ready?'ready':'')} onClick={()=>setModal({kind:'settings'})}>
        {ready?<ShieldCheck size={14}/>:<CircleAlert size={14}/>} {ready?t('Offline-ready','Sẵn sàng ngoại tuyến'):t('Models need setup','Cần cài mô hình')}</button>
      <div className="top-spacer"/>
      <span aria-live="polite" className="selection-count">{exportIds.length} đã chọn xuất</span>
      <Button className="primary" disabled={!sid||!exportIds.length} onClick={()=>openExport()}>Xuất ảnh đã chọn</Button>
      <Button disabled={!sid} onClick={()=>setModal({kind:'export',scope:{},history:true})}>Lịch sử xuất</Button>
      <span className="selection-count">{selected.length? t(`${selected.length} selected`,`${selected.length} đã chọn`):''}</span>
      <Button className="icon-button" aria-label={t('Undo catalog change','Hoàn tác trong thư viện')} onClick={undo} disabled={!sid}><Undo2 size={17}/></Button>
      {!similarityView&&<Button className={autoSelected?'pressed':''} onClick={autoSelect} disabled={!sid||autoSelecting||(!autoSelected&&sensitivity!==settings.sensitivity)}>
        <ScanLine size={15}/>{autoSelected?'Bỏ chọn ảnh mờ':'Chọn ảnh mờ'}
      </Button>}
      <Button onClick={compare} disabled={selected.length<2||selected.length>4}><Columns2 size={15}/>{t('Compare','So sánh')}</Button>
      <Button onClick={()=>decide('kept')} disabled={!selected.length}><Check size={15}/>{t('Keep','Giữ')}</Button>
      <Button onClick={()=>decide('rejected')} disabled={!selected.length}><X size={15}/>{t('Reject','Loại')}</Button>
      <Button className="danger" disabled={!selected.length} onClick={()=>openTrash()}><Trash2 size={15}/>{t('Move to Trash','Chuyển vào Thùng rác')}</Button>
    </footer>
    {message&&<div className={'toast '+(message.error?'is-error':'')} role={message.error?'alert':'status'}>{message.error?<CircleAlert size={16}/>:<Check size={16}/>}<span>{message.text}</span><button className="bare" onClick={()=>setMessage(undefined)} aria-label={t('Dismiss','Đóng')}><X size={15}/></button></div>}
    {photoMenu&&<div className="photo-context" role="menu" style={{left:photoMenu.x,top:photoMenu.y}}>
      <Button role="menuitem" autoFocus onClick={()=>findSimilar(photoMenu.pid)}><Search size={14}/> Tìm ảnh tương tự</Button>
    </div>}
    {viewer.length>0&&viewerDetails.length>0&&<Viewer details={viewerDetails} t={t} close={()=>{setViewer([]);setViewerDetails([]);}}
      change={direction=>go(direction,true)} exportSet={exportSet} toggleExport={toggleExport} find={findSimilar} decide={(id,status)=>decide(status,[id])} cover={cover}/>}
    {sid&&modal?.kind==='export'&&<ExportDialog sid={sid} scope={modal.scope} history={!!modal.history} close={()=>setModal(undefined)}/>}
    {modal?.kind==='settings'&&<Settings sid={sid} changed={rerank} t={t} values={settings} models={models} download={download} update={update}
      installMissing={()=>void run(async()=>{
        for(const {id:model} of models.filter(item=>!item.installed)){
          setDownload({job:'download',session:'',stage:'model',total:1,done:0,status:'running',model});
          try {setModels(await rpc('install_model',{model}));} finally {setDownload(null);}
        }
      })}
      install={model=>{setDownload({job:'download',session:'',stage:'model',total:1,done:0,status:'running',model});
        void run(async()=>{try{setModels(await rpc('install_model',{model}));}finally{setDownload(null);}});}}
      verify={()=>void run(async()=>{setModels(await rpc('verify_models',{}));notify(t('Model checksums refreshed','Đã kiểm tra mã xác minh'));})}
      cancel={()=>void run(async()=>{await rpc('cancel_model',{});})}
      clear={()=>void run(async()=>{await rpc('clear_cache',{});clearThumbnailMemory();notify(t('Thumbnail cache cleared','Đã xóa bộ nhớ đệm ảnh thu nhỏ'));})} close={()=>setModal(undefined)}/>}
    {modal?.kind==='import'&&<ImportDialog root={modal.root} t={t} close={()=>setModal(undefined)}
      save={(name,recursive,scan)=>void run(async()=>{const result=await rpc('import_folder',{root:modal.root,name,recursive,scan});
        await reload();setSid(result.session.id);setModal(undefined);refresh();})}/>}
    {modal?.kind==='trash'&&sid&&<TrashDialog sid={sid} ids={modal.ids||selected} similarity={modal.similarity} session={active?.name||''} t={t} close={()=>setModal(undefined)} done={()=>{setSelected([]);refresh();}}/>}
    {modal?.kind==='rename'&&sid&&active&&<TextDialog title={t('Rename session','Đổi tên buổi chụp')} label={t('Session name','Tên buổi chụp')} initial={active.name} t={t}
      close={()=>setModal(undefined)} save={async name=>{await rpc('rename_session',{sid,name});await reload();setModal(undefined);}}/>}
    {modal?.kind==='restore'&&<TextDialog title={t('Restore photo','Khôi phục tệp')} label={t('Destination filename','Tên tệp đích')} initial={modal.entry.original_path.split('/').at(-1)||''}
      t={t} close={()=>setModal(undefined)} save={async name=>{const receipt=await rpc('restore_files',{operation:modal.entry.operation_id,entry:modal.entry.entry_id,name});
        if(receipt.error)throw new Error(receipt.error);setModal(undefined);refresh();notify(t('File restored','Đã khôi phục tệp'));}}/>}
    {(modal?.kind==='remove'||modal?.kind==='reset')&&sid&&<Modal title={modal.kind==='remove'?t('Remove this session?','Bỏ buổi chụp này?'):t('Reset manual grouping?','Đặt lại nhóm thủ công?')} close={()=>setModal(undefined)}>
      <div className="modal-body"><p>{modal.kind==='remove'?t('This removes the session and its catalog decisions. Original files stay in their folders.','Thao tác này bỏ buổi chụp và các quyết định khỏi thư viện. Ảnh gốc vẫn ở thư mục.'):
        t('Manual splits, merges, and cover choices will be reset. You can undo this in the catalog.','Các lựa chọn tách, gộp và ảnh bìa thủ công sẽ được đặt lại. Bạn có thể hoàn tác trong thư viện.')}</p></div>
      <div className="modal-footer"><Button onClick={()=>setModal(undefined)}>{t('Cancel','Hủy')}</Button><Button className="danger" onClick={()=>void run(async()=>{
        if(modal.kind==='remove'){await rpc('remove_session',{sid});setSid(sessions.find(s=>s.id!==sid)?.id);}else await rpc('regroup',{sid,reset:true});
        await reload();refresh();setModal(undefined);
      })}>{t('Confirm','Xác nhận')}</Button></div></Modal>}
  </div>;
}

function FolderPlus(){return <FolderOpen size={17}/>;}

function Timeline({moments,language,t,active,select}:{moments:MomentList['items'];language:string;t:Translate;active?:string;select:(index:number)=>void}) {
  const list=useRef<HTMLDivElement>(null);
  const virtual=useVirtualizer({count:moments.length,getScrollElement:()=>list.current,estimateSize:()=>29,overscan:4});
  return <div className="timeline" ref={list}>
    {!moments.length?<p>{t('Capture times appear here.','Giờ chụp xuất hiện ở đây.')}</p>:<div style={{height:virtual.getTotalSize(),position:'relative'}}>
      {virtual.getVirtualItems().map(row=>{const m=moments[row.index];return <button className={'timeline-item '+(active===m.id?'active':'')}
        key={m.id} style={{transform:`translateY(${row.start}px)`}} onClick={()=>select(row.index)}>
        <span className="timeline-dot"/><span>{m.start_time===null?t('Unknown time','Không rõ thời gian'):date(m.start_time,language,true)}</span><small>{m.count}</small></button>;})}
    </div>}
  </div>;
}

function PhotoInspector({detail,t,lock,retry,openRelated,find}:{detail:Detail;t:Translate;lock:()=>void;retry:()=>void;openRelated:()=>void;find:()=>void}) {
  const result=detail.analysis;
  return <section className="photo-inspector"><div className="section-title">{t('Photo analysis','Phân tích ảnh')}</div><strong className="file-name" title={detail.filename}>{detail.filename}</strong>
    {(detail.error||result?.smart_error||typeof result?.features.error==='string')&&<p className="error-text">{errorText(detail.error||result?.smart_error||result?.features.error,'Không đọc hoặc phân tích được ảnh này.')}</p>}
    <div className="detail-list">
      <div><span>{t('Capture time','Giờ chụp')}</span><b>{detail.timestamp.original||t('Unknown','Không rõ')}</b></div>
      <div><span>{t('Time source','Nguồn giờ')}</span><b>{captureSourceText(detail.timestamp.source)} {detail.timestamp.offset||''}</b></div>
      <div><span>{t('Decode source','Nguồn giải mã')}</span><b>{decodeSourceText(detail.decode_source)}</b></div>
      <div><span>{t('Sharpness score','Điểm độ nét')}</span><b>{result?.score===null||result?.score===undefined?'—':Math.round(result.score)+'/100'}</b></div>
      <div><span>{t('Confidence','Độ tin cậy')}</span><b>{result?Math.round(result.confidence*100)+'%':'—'}</b></div>
      {result?.quality!=null&&<div><span>{t('Technical quality','Chất lượng kỹ thuật')}</span><b>{result.quality.toFixed(1)}/10</b></div>}
      {result?.aesthetic!=null&&<div><span>{t('Aesthetic score','Điểm thẩm mỹ')}</span><b>{result.aesthetic.toFixed(1)}/10</b></div>}
    </div>
    {!!result?.reasons.length&&<div className="tags">{result.reasons.map(reason=><span key={reason} className="tag">{reasons[reason]?t(...reasons[reason]):'Chưa rõ lý do'}</span>)}</div>}
    <p>Trạng thái: {statusText(detail.analysis_status)}</p>
    {detail.bad_issues?.map(issue=><p key={issue.code} className="muted">
      {criteriaLabels[issue.code]} · {Math.round(issue.score)}/100 · {Math.round(issue.confidence*100)}% tin cậy</p>)}
    {detail.ranking_score!=null&&<><p>Điểm xếp hạng {detail.ranking_score.toFixed(1)}/100</p>
      <p className="muted">{Object.entries(detail.ranking_signals).map(([key,value])=>`${weightLabels[key as keyof typeof weightLabels]} ${Math.round(value)}`).join(' · ')}</p></>}
    {!!detail.asset_id&&<small className="muted">{t('Linked RAW/JPEG asset','Bộ RAW/JPEG đã liên kết')}</small>}
    {detail.availability==='present'&&detail.decode_status==='ready'&&<Button onClick={find}><Search size={14}/> Tìm ảnh tương tự</Button>}
    {!!detail.related.length&&<Button onClick={openRelated}><Columns2 size={14}/>{t('Compare similar photos','So sánh ảnh tương tự')} ({detail.related.length})</Button>}
    {detail.availability==='present'&&<Button onClick={lock}>{detail.decision?.locked?<Unlock size={14}/>:<Lock size={14}/>}
      {detail.decision?.locked?t('Unlock photo','Mở khóa ảnh'):t('Lock photo','Khóa ảnh')}</Button>}
    {(detail.analysis_status==='failed'||detail.availability==='missing')&&<Button onClick={retry}><RotateCcw size={14}/>{t('Retry file','Thử lại tệp')}</Button>}
    <details className="session-options"><summary>EXIF</summary><pre>{JSON.stringify(detail.metadata,null,2)}</pre></details>
  </section>;
}

function ImportDialog({root,t,close,save}:{root:string;t:Translate;close:()=>void;save:(name:string,recursive:boolean,scan:boolean)=>void}) {
  const [name,setName]=useState(root.split('/').filter(Boolean).at(-1)||'');
  const [recursive,setRecursive]=useState(true);
  const [scan,setScan]=useState(true);
  return <Modal title={t('Import a photo session','Nhập buổi chụp')} subtitle={root} close={close}>
    <form onSubmit={e=>{e.preventDefault();save(name,recursive,scan);}}>
      <div className="modal-body form-stack">
        <label>{t('Session name','Tên buổi chụp')}<input value={name} onChange={e=>setName(e.target.value)} maxLength={160} autoFocus/></label>
        <label><input checked={recursive} onChange={e=>setRecursive(e.target.checked)} type="checkbox"/>{t('Include subfolders','Bao gồm thư mục con')}</label>
        <label><input checked={scan} onChange={e=>setScan(e.target.checked)} type="checkbox"/>{t('Analyze after importing','Phân tích sau khi nhập')}</label>
      </div>
      <div className="modal-footer"><Button onClick={close}>{t('Cancel','Hủy')}</Button><Button type="submit" className="primary"><FolderOpen size={16}/>{t('Import','Nhập')}</Button></div>
    </form>
  </Modal>;
}

function TextDialog({title,label,initial,t,save,close}:{title:string;label:string;initial:string;t:Translate;save:(name:string)=>Promise<void>;close:()=>void}) {
  const [name,setName]=useState(initial);
  const [error,setError]=useState('');
  const [busy,setBusy]=useState(false);
  return <Modal title={title} close={close}><form onSubmit={e=>{e.preventDefault();setBusy(true);setError('');save(name)
    .catch(error=>setError(errorText(error))).finally(()=>setBusy(false));}}><div className="modal-body form-stack">
    <label>{label}<input autoFocus value={name} required onChange={e=>setName(e.target.value)}/></label>
    {error&&<p role="alert" className="error-text">{error}</p>}</div><div className="modal-footer"><Button onClick={close}>{t('Cancel','Hủy')}</Button><Button type="submit" disabled={busy} className="primary">{t('Save','Lưu')}</Button></div></form></Modal>;
}

function TrashDialog({sid,ids,session,t,close,done,similarity}:{sid:string;similarity?:SimilarityOptions;ids:string[];session:string;t:Translate;close:()=>void;done:()=>void}) {
  const [pairs,setPairs]=useState(false);
  const [xmp,setXmp]=useState(false);
  const [plan,setPlan]=useState<TrashPlan>();
  const [ack,setAck]=useState(false);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState('');
  const [results,setResults]=useState<{path:string;status:string;error:string|null}[]>();
  const [retry,setRetry]=useState(0);
  useEffect(()=>{
    let live=true;
    setPlan(undefined);setError('');setAck(false);
    rpc('preview_trash',{sid,ids,include_pairs:pairs,include_xmp:xmp,similarity}).then(p=>{if(live)setPlan(p);},e=>{if(live)setError(errorText(e));});
    return ()=>{live=false;};
  },[sid,ids,pairs,xmp,retry,similarity]);
  return <Modal title={results?t('Trash results','Kết quả chuyển Thùng rác'):t('Move files to Trash?','Chuyển tệp vào Thùng rác?')} subtitle={session} close={()=>!busy&&close()}>
    <div className="modal-body trash-body">
      {!results&&!similarity&&<div className="check-grid"><label><input type="checkbox" checked={pairs} disabled={busy} onChange={e=>setPairs(e.target.checked)}/>{t('Include linked RAW/JPEG companions','Bao gồm tệp RAW/JPEG đi kèm')}</label>
        <label><input type="checkbox" checked={xmp} disabled={busy} onChange={e=>setXmp(e.target.checked)}/>{t('Include matching XMP sidecars','Bao gồm tệp XMP đi kèm')}</label></div>}
      {error&&<p role="alert" className="error-text">{error}</p>}
      {results?<div className="trash-list">{results.map(entry=><div key={entry.path}><strong>{entry.path}</strong><small>{statusText(entry.status)}{entry.error?' · '+errorText(entry.error):''}</small></div>)}</div>:
       plan?<><div className="plan-summary"><Trash2 size={17}/>{plan.count} {t('physical files','tệp sẽ chuyển')} · {bytes(plan.bytes)}</div>
        <div className="trash-list">{plan.entries.map(entry=><div key={entry.entry}><strong title={entry.path}>{entry.path}</strong><small>{entry.kind==='xmp'?'XMP':bytes(entry.identity.size)}
          {entry.warnings.includes('cover')?' · '+t('Moment cover','Ảnh bìa'):''}
          {entry.warnings.includes('last')?' · '+t('Last photo(s) in moment','Ảnh cuối khoảnh khắc'):''}
          {entry.paired.length?' · '+t('Linked to','Liên kết với')+' '+entry.paired.join(', '):''}</small></div>)}</div>
        <label className="confirm-check"><input type="checkbox" checked={ack} disabled={busy} onChange={e=>setAck(e.target.checked)}/>
          {t('I reviewed these files, including any covers and last photos.','Tôi đã kiểm tra các tệp, gồm ảnh bìa và ảnh cuối nếu có.')}</label></>:
        !error&&<p role="status">{t('Checking selected files…','Đang kiểm tra các tệp…')}</p>}
    </div>
    <div className="modal-footer"><Button disabled={busy} onClick={close}>{results?t('Done','Xong'):t('Cancel','Hủy')}</Button>
      {error&&!results&&<Button onClick={()=>setRetry(retry+1)}>{t('Refresh preview','Làm mới bản xem trước')}</Button>}
      {!results&&<Button disabled={busy||!ack||!plan||!!error} className="danger" onClick={()=>{
        if(!plan)return;setBusy(true);rpc('confirm_trash',{token:plan.token,ack}).then(value=>{setResults(value);done();},
          e=>setError(errorText(e))).finally(()=>setBusy(false));}}><Trash2 size={15}/>{t('Move to Trash','Chuyển vào Thùng rác')}</Button>}
    </div>
  </Modal>;
}
