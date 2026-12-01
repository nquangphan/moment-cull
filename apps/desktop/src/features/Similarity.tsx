import {useEffect,useMemo,useRef,useState,type MouseEvent} from 'react';
import {Layers,RotateCcw,Search,Trash2} from 'lucide-react';
import {Gallery,PhotoCard,Thumbnail} from '../components/Gallery';
import {SelectionActions} from './ExportSelection';
import {Button} from '../components/ui';
import {criteriaLabels,rpc,type ExportAction,type ExportScope,type Filter,type Job,type Moment,type Photo,type SimilarityCounts,type SimilarityGroup,
  type SimilarityOptions,type SimilarityResult,type SimilarityScope} from '../stores/bridge';
import {date,filters,type Translate} from '../stores/strings';
import {errorText} from '../stores/localization';

type Cell = {id:string;group:SimilarityGroup;header:true}|{id:string;photo:Photo;group?:SimilarityGroup;score?:number|null};
type Props = {sid:string;mid?:string;exact:boolean;pid?:string;initialIds:string[];moments:Moment[];
  revision:number;search:string;size:number;t:Translate;busy:boolean;selected:string[];
  setSelected:(ids:string[])=>void;keep:(ids:string[])=>void;open:(ids:string[])=>void;focus:(pid:string)=>void;setJob:(job:Job)=>void;
  trash:(options:SimilarityOptions)=>void;context:(pid:string,event:MouseEvent)=>void;
  publish:(options:SimilarityOptions|undefined,ids:string[],owners:Map<string,string>)=>void;
  exportSet:Set<string>;toggleExport:(id:string)=>void;
  applyExport:(action:ExportAction,scope:ExportScope,top?:number,allowBad?:boolean)=>void;
  openExport:(scope:ExportScope)=>void;hideBad:boolean;toggleHide:()=>void;
  updateCounts:(counts:SimilarityCounts)=>void;endFind:()=>void;changed:()=>void;mode?:'groups'|'ungrouped'|'best'};

const scoreText=(score:number|null|undefined)=>score==null?'—':`${Number(score.toFixed(2))}/100`;

export function SimilarityWorkspace(props:Props) {
  const {exportSet,toggleExport,applyExport,openExport,hideBad,toggleHide,sid,mid,exact,pid,moments,revision,search,size,t,busy,selected,setSelected,keep,open,focus,setJob,trash,context,endFind,changed,mode}=props;
  const [scope,setScope]=useState<SimilarityScope>(mid?'moment':'session');
  const [moment,setMoment]=useState(mid||'');
  const [scopeIds,setScopeIds]=useState(props.initialIds);
  const [threshold,setThreshold]=useState(90);
  const [userThreshold,setUserThreshold]=useState<number>();
  const [ready,setReady]=useState(false);
  const [pending,setPending]=useState(true);
  const [result,setResult]=useState<SimilarityResult>();
  const [matches,setMatches]=useState<{photo:Photo;score:number}[]>([]);
  const [error,setError]=useState('');
  const [detail,setDetail]=useState<string>();
  const [expanded,setExpanded]=useState<Set<string>>(new Set());
  const [picked,setPicked]=useState<Set<string>>(new Set());
  const [layout,setLayout]=useState<'grouped'|'grid'>('grouped');
  const [sort,setSort]=useState('similarity');
  const [filterMoment,setFilterMoment]=useState('');
  const [momentSearch,setMomentSearch]=useState('');
  const [quality,setQuality]=useState<Filter>('all');
  const [minSize,setMinSize]=useState(2);
  const [showSingles,setShowSingles]=useState(true);
  const [issue,setIssue]=useState('');
  const [top,setTop]=useState(1);
  const [actionBusy,setActionBusy]=useState(false);
  const autoScans=useRef(new Set<string>());
  const request=useMemo(()=>({sid,scope,moment:scope==='moment'?moment:undefined,
    ids:scope==='selected'?scopeIds:undefined,threshold}),[sid,scope,moment,scopeIds,threshold]);

  useEffect(()=>{
    let live=true;
    rpc('similarity_settings',{sid}).then(cfg=>{
      if(!live)return;
      if(userThreshold===undefined)setThreshold(cfg.threshold);
      if(!mid&&!pid&&(cfg.scope!=='selected'||cfg.ids.length)&&(cfg.scope!=='moment'||cfg.moment||moments.length)){
        setScope(cfg.scope);
        if(cfg.scope==='moment')setMoment(cfg.moment||moments[0]?.id||'');
        if(cfg.scope==='selected')setScopeIds(props.initialIds.length?props.initialIds:cfg.ids);
      }
      setReady(true);
    },e=>{if(live)setError(errorText(e));});
    return ()=>{live=false;};
  },[sid,mid,revision]);

  useEffect(()=>{
    if(!ready||userThreshold===undefined)return;
    const timer=setTimeout(()=>{
      rpc('similarity_settings',{sid,threshold:userThreshold})
        .then(()=>{setUserThreshold(current=>current===userThreshold?undefined:current);
          if(scope!=='session')return rpc('refresh_rankings',{sid}).then(()=>{});})
        .catch(e=>setError(errorText(e)));
    },140);
    return ()=>clearTimeout(timer);
  },[ready,sid,userThreshold]);

  useEffect(()=>{
    if(!ready)return;
    let live=true;
    setPending(true);
    const timer=setTimeout(async()=>{
      try {
        if(!live)return;
        const [groups,found]=await Promise.all([
          rpc('similarity_groups',{...request,query:search,request:crypto.randomUUID()}),
          pid?rpc('similarity_find',{...request,pid}):Promise.resolve([])
        ]);
        if(live){
          setResult(groups);setMatches(found);setError('');
          if(scope==='session')props.updateCounts(groups.counts);
        }
      } catch(e) {if(live)setError(errorText(e));}
      finally {if(live)setPending(false);}
    },200);
    return ()=>{live=false;clearTimeout(timer);};
  },[request,revision,search,pid,ready]);

  const photoById=useMemo(()=>new Map(result?.photos.map(photo=>[photo.id,photo])),[result]);
  const matched=useMemo(()=>new Set(result?.matches),[result]);
  const selectedSet=useMemo(()=>new Set(selected),[selected]);
  const filterMoments=useMemo(()=>{
    const groups=new Map<string,{id:string;session:string;start:number|null;count:number}>();
    for(const photo of result?.photos||[]){
      if(!photo.moment_id)continue;
      const entry=groups.get(photo.moment_id);
      if(entry){
        entry.count++;
        if(photo.capture_time!==null)entry.start=Math.min(entry.start??Infinity,photo.capture_time);
      }else groups.set(photo.moment_id,{id:photo.moment_id,session:photo.session_name||'',
        start:photo.capture_time,count:1});
    }
    return [...groups.values()].sort((a,b)=>(a.start??Infinity)-(b.start??Infinity)||a.id.localeCompare(b.id));
  },[result]);
  const momentOptions=useMemo(()=>{
    const term=momentSearch.trim().toLocaleLowerCase('vi-VN');
    const formatter=new Intl.DateTimeFormat('vi-VN',{timeZone:'UTC',dateStyle:'short',timeStyle:'medium'});
    const chosen=filterMoments.find(entry=>entry.id===filterMoment);
    const results=filterMoments.filter(entry=>!term||entry.session.toLocaleLowerCase('vi-VN').includes(term)
      ||entry.start!==null&&formatter.format(new Date(entry.start/1000)).includes(term)).slice(0,150);
    return chosen&&!results.includes(chosen)?[chosen,...results]:results;
  },[filterMoments,momentSearch,filterMoment]);
  const eligible=(photo:Photo)=>matched.has(photo.id)&&(!filterMoment||photo.moment_id===filterMoment)
    &&(!hideBad||photo.bad_status!=='bad')&&(!issue||photo.bad_issues?.some(i=>i.code===issue))
    &&(quality==='all'||photo.ai_status===quality||photo.manual_status===quality||
      (quality==='needs_review'?'review':quality)===photo.bad_status);
  const groups=useMemo(()=>{
    const sorted=[...(exact?result?.exact||[]:result?.groups||[])].filter(group=>
      group.count>=minSize&&group.ranked.some(id=>{const photo=photoById.get(id);return photo&&eligible(photo);}));
    const value=(group:SimilarityGroup)=>sort==='size'?group.count:sort==='time'?group.start??0:
      sort==='blurry'?group.bad:sort==='ranking'?(photoById.get(group.best||'')?.ranking_score??-1):group.minimum??-1;
    return sorted.sort((a,b)=>value(b)-value(a)||a.id.localeCompare(b.id));
  },[result,exact,minSize,sort,photoById,filterMoment,quality,matched,hideBad,issue]);
  const current=groups.find(group=>group.id===detail);
  const cells=useMemo<Cell[]>(()=>{
    if(pid)return matches.filter(row=>(!hideBad||row.photo.bad_status!=='bad')&&(!issue||row.photo.bad_issues?.some(i=>i.code===issue))).map(row=>({id:row.photo.id,photo:row.photo,score:row.score}));
    const member=(id:string,group?:SimilarityGroup):Cell[]=>{
      const photo=photoById.get(id);
      return photo&&eligible(photo)?[{id,photo,group,score:group?.scores[id]}]:[];
    };
    if(current){
      const ids=sort==='time'?[...current.ranked].sort((a,b)=>(photoById.get(a)?.capture_time??Infinity)-
        (photoById.get(b)?.capture_time??Infinity)||a.localeCompare(b)):current.ranked;
      return ids.flatMap(id=>member(id,current));
    }
    if(mode==='best')return [...groups,...(result?.singletons||[])].flatMap(group=>
      group.best?member(group.best,group):[]);
    const singles=(showSingles||mode==='ungrouped')&&!exact?(result?.singletons||[]).flatMap(group=>
      member(group.ranked[0],group)):[];
    if(mode==='ungrouped')return singles;
    return [...groups.flatMap((group):Cell[]=>layout==='grid'
      ?group.ranked.flatMap(id=>member(id,group)).filter(cell=>'photo' in cell&&eligible(cell.photo))
      :[{id:group.id,group,header:true},...(expanded.has(group.id)?group.ranked.flatMap(id=>member(id,group)):[])]),...singles];
  },[pid,matches,photoById,current,mode,groups,showSingles,exact,result,layout,expanded,matched,filterMoment,quality,hideBad,issue,sort]);
  const toggleGroup=(id:string,set:(value:Set<string>)=>void,values:Set<string>)=>{
    const next=new Set(values);
    if(next.has(id))next.delete(id);else next.add(id);
    set(next);
  };
  const options:SimilarityOptions={scope,ids:request.ids,moment:request.moment,threshold,exact,pid};
  const owners=useMemo(()=>new Map(result?.photos.flatMap(photo=>photo.session_id?[[photo.id,photo.session_id]]:[])),[result]);
  useEffect(()=>{
    props.publish(pending?undefined:options,cells.flatMap(cell=>'photo' in cell?[cell.id]:[]),owners);
    return ()=>props.publish(undefined,[],new Map());
  },[pending,request,pid,exact,cells,owners]);
  const act=async(work:()=>Promise<unknown>)=>{
    setActionBusy(true);setError('');
    try{await work();}catch(e){setError(errorText(e));}finally{setActionBusy(false);}
  };
  const targets=current?[current]:picked.size?groups.filter(g=>picked.has(g.id)):groups;
  const auto=(action:string,count=1)=>void act(async()=>{
    const ids=await rpc('similarity_select',{sid,options,group_ids:targets.map(g=>g.id),action,top:count,pid});
    const visible=new Set(cells.flatMap(cell=>'photo' in cell?[cell.photo.id]:[]));
    setSelected(ids.filter(id=>pid?visible.has(id):!!photoById.get(id)&&eligible(photoById.get(id)!)));
  });
  const edit=(action:string)=>void act(async()=>{
    await rpc('similarity_edit',{sid,action,scope,moment:request.moment,scope_ids:request.ids,
      groups:current?[current.id]:[...picked],ids:selected,threshold});
    setDetail(undefined);setPicked(new Set());setSelected([]);changed();
  });
  const scan=(retry=false)=>void act(async()=>{
    setJob(await rpc('similarity_scan',{sid,scope,moment:request.moment,ids:request.ids,retry}));
  });
  useEffect(()=>{
    if(!pid||!result?.pending||pending||busy||actionBusy)return;
    const key=JSON.stringify([scope,request.moment,request.ids]);
    if(autoScans.current.has(key))return;
    autoScans.current.add(key);
    scan();
  },[pid,result?.pending,pending,busy,actionBusy,scope,request.moment,request.ids]);
  const counts=result?.counts;
  return <section className="similarity-workspace" aria-label={exact?'Ảnh trùng tệp':'Ảnh tương tự'}>
    <div className="filters similarity-filters">
      {!exact&&<><label>Ngưỡng tương tự <strong>{threshold}/100</strong>
        <input aria-label="Ngưỡng tương tự" type="range" min={70} max={100} step={1} value={threshold}
          onChange={e=>{setPending(true);setThreshold(+e.target.value);setUserThreshold(+e.target.value);setSelected([]);setDetail(undefined);setPicked(new Set());}}/>
      </label><Button aria-label="Đặt lại ngưỡng 90" title="Đặt lại ngưỡng 90" onClick={()=>{setThreshold(90);setUserThreshold(90);setSelected([]);setDetail(undefined);setPicked(new Set());}}><RotateCcw size={14}/></Button></>}
      <label className="sr-only" htmlFor="similarity-scope">Phạm vi tương tự</label>
      <select id="similarity-scope" value={scope} disabled={!!mid} onChange={e=>{
        const next=e.target.value as SimilarityScope;
        if(next==='moment'&&!moment)setMoment(mid||moments[0]?.id||'');
        if(next==='selected'&&selected.length)setScopeIds(selected);
        void act(()=>rpc('similarity_settings',{sid,scope:next,moment:next==='moment'?(moment||mid||moments[0]?.id):undefined,
          ids:next==='selected'?(selected.length?selected:scopeIds):undefined}));
        setScope(next);setFilterMoment('');setMomentSearch('');setPending(true);setDetail(undefined);setPicked(new Set());setSelected([]);
      }}>
        <option value="session">Toàn buổi chụp</option><option value="moment" disabled={!moments.length&&!mid}>Khoảnh khắc hiện tại</option>
        <option value="selected" disabled={!scopeIds.length&&!selected.length}>Ảnh đã chọn</option>
      </select>
      {scope!=='moment'&&filterMoments.length>150&&<input type="search" aria-label="Tìm khoảnh khắc theo buổi hoặc giờ chụp"
        placeholder="Tìm khoảnh khắc" value={momentSearch} onChange={e=>setMomentSearch(e.target.value)}/>}
      {scope==='moment'?<select disabled={!!mid} aria-label="Chọn khoảnh khắc" value={moment} onChange={e=>{
        const value=e.target.value;setMoment(value);if(!mid)void act(()=>rpc('similarity_settings',{sid,scope:'moment',moment:value}));setSelected([]);setDetail(undefined);
      }}>{moments.map(m=><option key={m.id} value={m.id}>{date(m.start_time,'vi-VN')} · {m.count} ảnh</option>)}</select>:
        <select aria-label="Lọc theo khoảnh khắc" value={filterMoment} onChange={e=>{
          setFilterMoment(e.target.value);setSelected([]);setDetail(undefined);
        }}><option value="">Mọi khoảnh khắc</option>
          {momentOptions.map(m=><option key={m.id} value={m.id}>{''}{date(m.start,'vi-VN')} · {m.count} ảnh</option>)}</select>}
      {!exact&&<Button disabled={busy||actionBusy||!ready} onClick={()=>scan()}>Phân tích tương tự</Button>}
      {!exact&&!!result?.failed.length&&<Button disabled={busy||actionBusy} onClick={()=>scan(true)}>Thử lại {result.failed.length} ảnh lỗi</Button>}
    </div>
    <div className="similarity-summary" role="status">
      {pending?'Đang cập nhật nhóm…':counts&&(exact?`${counts.exact_groups} nhóm · ${counts.exact_photos} ảnh trùng tệp`:
        `${counts.groups} nhóm · ${counts.grouped} ảnh trong nhóm · ${counts.ungrouped} ảnh riêng · ${counts.redundant} ảnh có thể dư`)}
      {!exact&&!!result?.pending&&<> · {result.pending} ảnh chờ phân tích</>}
      {!exact&&result&&!result.model_available&&<> · DINOv2 chưa cài · Cài mô hình trong Tùy chọn</>}
    </div>
    {!!error&&<p className="similarity-summary error-text" role="alert">{error}</p>}
    {!exact&&!!result?.failed.length&&<details className="similarity-summary"><summary>{result.failed.length} ảnh gặp lỗi khi phân tích</summary>
      <ul>{result.failed.slice(0,50).map(failure=><li key={failure.id}>{failure.filename} · {errorText(failure.error)}</li>)}</ul></details>}
    <div className="filters">
      {pid?<><Button onClick={endFind}>Về danh sách nhóm</Button><Button onClick={()=>open([pid])}><Search size={14}/> Mở ảnh truy vấn</Button></>:
       current?<><SelectionActions label="Nhóm hiện tại" scope={{moment:current.moment_id,group:current.id}}
         apply={applyExport} open={openExport} hide={hideBad} toggleHide={toggleHide}/><Button onClick={()=>{setDetail(undefined);setSelected([]);}}>Về danh sách nhóm</Button>
        <span>Nhóm {current.id.slice(0,7)} · thấp nhất {scoreText(current.minimum)} · trung bình {scoreText(current.average)}
          {' · cao nhất '}{scoreText(current.maximum)}{current.manual?' · Nhóm thủ công':''}{current.manual&&(current.minimum==null||current.minimum<current.threshold)?' · Dưới ngưỡng hoặc thiếu điểm cặp':''}{current.all_bad?' · Toàn ảnh hỏng':''}{current.provisional?' · Đề xuất tạm thời':''}</span>
        <select aria-label="Sắp xếp ảnh trong nhóm" value={sort==='time'?'time':'ranking'} onChange={e=>setSort(e.target.value)}>
          <option value="ranking">Điểm xếp hạng</option><option value="time">Giờ chụp</option></select>
        <span className="muted">{current.sharp} nét · {current.bad} ảnh hỏng · {current.review} cần xem lại · {current.closed} mắt nhắm</span></>:
       <>
        {<><select aria-label="Bố cục tương tự" value={layout} onChange={e=>setLayout(e.target.value as typeof layout)}>
          <option value="grouped">Lưới nhóm</option><option value="grid">Lưới ảnh</option></select>
          {layout==='grouped'&&<Button onClick={()=>setExpanded(expanded.size?new Set():new Set(groups.map(g=>g.id)))}>
            {expanded.size?'Thu gọn tất cả':'Mở rộng tất cả'}</Button>}</>}
        <select aria-label="Sắp xếp nhóm" value={sort} onChange={e=>setSort(e.target.value)}>
          <option value="similarity">Điểm tương tự</option><option value="size">Kích thước nhóm</option>
          <option value="time">Giờ chụp</option><option value="ranking">Điểm Best Shot</option><option value="blurry">Số ảnh hỏng</option></select>
        <label>Số ảnh tối thiểu <input aria-label="Kích thước nhóm tối thiểu" type="number" min={2} max={10000} value={minSize}
          onChange={e=>setMinSize(Math.max(2,+e.target.value))}/></label>
        {!exact&&(!mode||mode==='groups')&&<label><input type="checkbox" checked={showSingles} onChange={e=>setShowSingles(e.target.checked)}/> Ảnh riêng</label>}
      </>}
      <select aria-label="Lọc chất lượng tương tự" value={quality} onChange={e=>{setQuality(e.target.value as Filter);setSelected([]);}}>
        {(['all','good','bad','needs_review','sharp','blurry','possible_blur','review','unscanned','kept','rejected'] as Filter[]).map(value=>
          <option key={value} value={value}>{t(...filters[value])}</option>)}</select>
      {!exact&&<select aria-label="Lọc lỗi ảnh trong nhóm" value={issue} onChange={e=>setIssue(e.target.value)}>
        <option value="">Mọi lý do</option>{Object.entries(criteriaLabels).map(([key,value])=><option key={key} value={key}>{value}</option>)}</select>}
    </div>
    <div className="filters">
      <Button disabled={pending||actionBusy||!groups.length&&!pid} onClick={()=>auto(exact?'exact':'best')}>{exact?'Chọn ảnh trùng tệp':'Chọn tất cả trừ ảnh tốt nhất'}</Button>
      {!exact&&<><select aria-label="Số ảnh tốt nhất cần giữ" value={top} onChange={e=>setTop(+e.target.value)}>
        {[1,2,3].map(n=><option key={n} value={n}>Giữ {n} ảnh tốt nhất</option>)}</select>
        <Button disabled={!targets.length||pending||actionBusy||!!pid} onClick={()=>keep(targets.flatMap(g=>
          g.ranked.filter(id=>photoById.get(id)?.manual_status!=='rejected').slice(0,top)))}>Đánh dấu giữ</Button>
        <Button disabled={!targets.length||pending||actionBusy||!!pid} onClick={()=>auto('best',top)}>Chọn phần còn lại</Button>
        <Button disabled={pending||actionBusy||!groups.length&&!pid} onClick={()=>auto('blurry')}>Chọn ảnh mờ</Button>
        <Button disabled={pending||actionBusy||!groups.length||!!pid} onClick={()=>auto('lower',top)}>Chọn ảnh chất lượng thấp hơn</Button></>}
      <Button disabled={!selected.length} onClick={()=>setSelected([])}>Bỏ chọn</Button>
      <Button disabled={selected.length+(pid?1:0)<2||selected.length+(pid?1:0)>4} onClick={()=>open(pid?[pid,...selected]:selected)}>So sánh</Button>
      <Button className="danger" disabled={!selected.length||pending||actionBusy} onClick={()=>trash(options)}><Trash2 size={14}/> Thùng rác ({selected.length})</Button>
      {!exact&&!pid&&<><Button disabled={pending||actionBusy||picked.size<2||!!current} onClick={()=>edit('merge')}>Gộp nhóm đã chọn</Button>
        {current&&<><Button disabled={!selected.length||selected.length>=current.count||actionBusy} onClick={()=>edit('split')}>Tách nhóm</Button>
          <Button disabled={!selected.length||selected.length>=current.count||actionBusy} onClick={()=>edit('remove')}>Bỏ ảnh khỏi nhóm</Button></>}
        <Button disabled={pending||actionBusy} onClick={()=>edit('restore')}>Khôi phục nhóm tự động</Button></>}
    </div>
    <Gallery key={`${pid||detail||mode||layout}`} size={size} items={cells} empty={<div className="empty-state">
      <Layers size={36}/><h2>{pending?'Đang cập nhật…':pid?'Chưa tìm thấy ảnh đủ tương tự':'Chưa có ảnh phù hợp'}</h2>
    </div>} render={cell=>{
      if('header' in cell){
        const group=cell.group, cover=photoById.get(group.representative);
        return <article className={'photo-card similarity-card '+(picked.has(group.id)?'selected':'')} key={cell.id}>
          <button className="bare similarity-cover" onClick={()=>{setSelected([]);setDetail(group.id);}} aria-label={`Mở nhóm ${group.id.slice(0,7)}`}>
            <span className="thumb"><Thumbnail pid={group.representative} alt={cover?.filename||''} revision={cover?.mtime||0}/>
              {group.best&&<span className="best-badge">BEST</span>}</span>
          </button>
          <div className="card-caption"><strong>Nhóm {group.id.slice(0,7)} · {group.count} ảnh</strong>
            <div className="card-metadata">Thấp nhất {scoreText(group.minimum)} · {group.bad} ảnh hỏng{group.manual?' · Nhóm thủ công':''}
              {group.manual&&(group.minimum==null||group.minimum<group.threshold)?' · Dưới ngưỡng hoặc thiếu điểm cặp':''}
              {group.all_bad?' · Toàn ảnh hỏng':''}{group.provisional?' · Đề xuất tạm thời':''}</div>
            <small>{date(group.start,'vi-VN')} – {date(group.end,'vi-VN')}</small>
            <div className="similarity-card-actions"><label><input type="checkbox" checked={picked.has(group.id)}
              onChange={()=>toggleGroup(group.id,setPicked,picked)}/> Chọn nhóm</label>
              <Button aria-expanded={expanded.has(group.id)} onClick={()=>toggleGroup(group.id,setExpanded,expanded)}>
                {expanded.has(group.id)?'Thu gọn':'Mở rộng'}</Button></div>
            {group.ranked.some(id=>selectedSet.has(id))&&<small>{group.ranked.filter(id=>selectedSet.has(id)).length} ảnh đã chọn</small>}
          </div>
        </article>;
      }
      const {photo,group,score}=cell;
      const toggle=()=>{focus(photo.id);setSelected(selectedSet.has(photo.id)?selected.filter(id=>id!==photo.id):[...selected,photo.id]);};
      return <div className="similarity-member" key={cell.id}>
        <PhotoCard item={photo} t={t} selected={selectedSet.has(photo.id)} cover={false} best={group?.best===photo.id} exportChecked={exportSet.has(photo.id)} toggleExport={()=>toggleExport(photo.id)}
          revision={photo.mtime||0} select={toggle} open={()=>open([photo.id])}
          findSimilar={e=>context(photo.id,e)}
          extra={<small>{pid?'So với ảnh truy vấn':group?'So với ảnh đại diện':''} {(pid||group)&&scoreText(score)}
            {group?.best===photo.id&&' · Ảnh tốt nhất'}</small>}/>
        <label className="similarity-photo-check"><input type="checkbox" checked={selectedSet.has(photo.id)} onChange={toggle}/> So sánh {photo.filename}</label>
      </div>;
    }}/>
  </section>;
}
