/// <reference types="vite/client" />

import { invoke, isTauri } from '@tauri-apps/api/core';
import { listen, type UnlistenFn } from '@tauri-apps/api/event';

export type Filter = 'all'|'sharp'|'blurry'|'review'|'unscanned'|'rejected'|'kept'|'error'|'trashed'|'reject_center'|'possible_blur'|'bad'|'needs_review'|'good';
export type Sort = 'time'|'name'|'sharpness'|'softest';
export type View = 'moments'|'photos'|'blurry'|'review'|'rejected'|'reject_center'|'errors'|'trash'|'moment'|'similar'|'duplicates'|'bad';
export const criteriaLabels = {
  global_defocus:'Mất nét toàn ảnh',subject_defocus:'Mất nét chủ thể',eye_defocus:'Mất nét mắt',
  camera_shake:'Nghi rung máy',subject_motion:'Nghi nhòe chuyển động chủ thể',eyes_closed:'Mắt nhắm',suspected_blink:'Nghi chớp mắt',
};
export const weightLabels = {eyes:'Độ nét mắt',subject:'Độ nét chủ thể',global_sharpness:'Độ nét toàn ảnh',
  openness:'Mắt mở',smile:'Nụ cười',aesthetic:'Thẩm mỹ'};
export type Criterion = keyof typeof criteriaLabels;
export const defaultWeights = {eyes:25,subject:20,global_sharpness:10,openness:15,smile:15,aesthetic:15};
export type Settings = {
  criteria: Record<Criterion,number|null>; ranking_weights: typeof defaultWeights; prefer_smile: boolean;
  gap: number; sensitivity: number; thumbnail_size: number; cache_mb: number; workers: number;
  language: 'en'|'vi'; theme: 'dark'|'light'; allow_create: boolean; allow_file: boolean;
  smart: boolean; aesthetic: boolean;
};
export const defaultSettings: Settings = {gap:3,sensitivity:18,thumbnail_size:208,cache_mb:2048,workers:2,
  criteria:Object.fromEntries(Object.keys(criteriaLabels).map(key=>[key,50])) as Settings['criteria'],
  ranking_weights:defaultWeights,prefer_smile:true,language:'vi',theme:'dark',allow_create:false,allow_file:false,smart:false,aesthetic:false};
export type Session = {id:string; name:string;root_path:string; grouping_gap:number; created_at:string;
  config: Pick<Settings,'allow_create'|'allow_file'|'smart'|'aesthetic'> & {cuts:string[];joins:string[][];covers:string[];recursive:boolean}};
export type Moment = {id:string; cover_photo_id:string;cover_name:string;cover_mtime:number|null;start_time:number|null;end_time:number|null;
  similarity_groups?:number;selected?:number;analyzed?:number;bad?:number;
  domain:'camera'|'utc'|null;count:number;blurry:number;review:number;rejected:number;kept:number;manual_override:0|1;timestamp_source:string};
export type MomentList = {items:Moment[]; stats:{photos:number;errors:number|null;missing:number|null;trashed:number|null};
  tabs:{bad:number;photos:number;grouped_photos:number;blurry:number;review:number;rejected:number;reject_center:number;errors:number}; clock_warning:boolean};
export type BadStatus = 'good'|'review'|'bad'|null;
export type BadIssue = {code:Criterion;score:number;confidence:number;status:'review'|'bad'};
export type Photo = {bad_status:BadStatus;bad_issues:BadIssue[];analysis_status:'pending'|'running'|'completed'|'failed';
  ranking_score:number|null;ranking_signals:Partial<Record<keyof typeof weightLabels,number>>;best_shot?:boolean;
  is_export_selected:0|1;id:string;session_id?:string;session_name?:string;filename:string;path:string;moment_id:string|null;asset_id:string|null;size:number;
  width:number;height:number;mtime:number|null;capture_time:number|null;timestamp_source:string;domain:Moment['domain'];score:number|null;
  confidence:number|null;decode_status:string;ai_status:Filter;manual_status:'kept'|'rejected'|'none';locked:0|1;
  availability:'present'|'missing'|'trashed';error?:string;reasons:string[]};
export type Page = {items:Photo[];cursor:string|null};
export type ImageData = {url:string;width:number;height:number};
export type Box = [number,number,number,number];
export type Face = {box:Box; eyes:{box:Box;reliable:boolean;closed:boolean}[]};
export type Detail = Photo & {analysis:null|{score:number;confidence:number;reasons:string[];roi:{faces?:Face[];subject?:Box};
  smart_error?:string;model_revision:string;ai_status:Filter;quality:number|null;aesthetic:number|null;features:Record<string,unknown>};
  metadata:Record<string,unknown>;timestamp:{original?:string;source?:string;offset?:string;precision?:number};
  related:string[];orientation:number;decode_source:string;decision:{manual_status:Photo['manual_status'];locked:0|1}|null};
export type SimilarityScope = 'session'|'moment'|'selected';
export type SimilarityOptions = {scope:SimilarityScope;moment?:string;ids?:string[];threshold:number;exact?:boolean;pid?:string};
export type SimilarityGroup = {id:string;kind:'exact'|'visual'|'singleton';count:number;representative:string;best:string|null;all_bad:boolean;bad:number;threshold:number;moment_id:string;ranked:string[];
  minimum:number|null;average:number|null;maximum:number|null;start:number|null;end:number|null;blurry:number;sharp:number;
  review:number;closed:number;manual:boolean;provisional:boolean;scores:Record<string,number|null>};
export type SimilarityCounts = {groups:number;grouped:number;ungrouped:number;redundant:number;exact_groups:number;exact_photos:number};
export type SimilarityResult = {groups:SimilarityGroup[];singletons:SimilarityGroup[];exact:SimilarityGroup[];photos:Photo[];matches:string[];ungrouped:string[];
  counts:SimilarityCounts;pending:number;failed:{id:string;filename:string;error:string}[];model_available:boolean};
export type Job = {job:string;session:string;stage:string;status:string;done:number;total:number;error?:string;model?:string;models_ready?:boolean;groups?:number;moment?:string};
export type StoredJob = {id:string; session_id:string; stage:string; status:string; progress:number; total:number; error?:string};
export type TrashEntry = {entry:string;photo:string|null;path:string;identity:{size:number};kind:string;paired:string[];warnings:string[]};
export type TrashPlan = {token:string;session:string;count:number;bytes:number;entries:TrashEntry[];expires_seconds:number};
export type Receipt = {operation_id:string;entry_id:string;original_path:string;trash_path:string|null;status:string;error:string|null};
export type TrashResult = {path:string;status:string;error:string|null};
export type Model = {id:string;name:string;revision:string;license:string;installed:boolean;optional:boolean;source:string;
  files:{bytes:number;sha256:string}[]};
export type ExportScope = {moment?:string;group?:string};
export type ExportAction = 'toggle'|'best'|'top'|'good'|'remove_bad'|'clear';
export type ExportOptions = ExportScope & {sid:string;destination:string;companions?:boolean;source_job?:string};
export type ExportPreview = {count:number;bytes:number;free:number;destination:string;paths:string[];token:string};
export type ExportJob = {id:string;destination:string;status:string;created_at:string;total:number;copied:number;skipped:number;failed:number};
export type ExportItem = {source:string;destination:string|null;status:string;error:string|null};
export type PhotoQuery = {sid:string;moment?:string;filter:Filter;query:string;sort:Sort;confidence:number;reason:string;hide_bad?:boolean;cursor?:string;limit?:number};
type Operations = {
  list_sessions: [{},Session[]]; import_folder:[{root:string; name:string;recursive:boolean;scan:boolean},{session:Session;job:Job}];
  rename_session:[{sid:string;name:string},Session]; remove_session:[{sid:string},boolean];
  list_moments:[{sid:string;query:string},MomentList]; list_photos:[PhotoQuery,Page];
  select_candidates:[{sid:string;moment?:string;confidence?:number;reason?:string},string[]];
  get_photo_detail:[{pid:string},Detail]; get_thumbnail:[{pid:string;full:boolean},ImageData];
  compare_photos:[{sid:string;ids:string[];library?:boolean},Detail[]]; set_decisions:[{sid:string;ids:string[];status?:Photo['manual_status'];locked?:boolean},number];
  regroup:[{sid:string;gap?:number;reset?:boolean;smart?:boolean;aesthetic?:boolean;allow_create?:boolean;allow_file?:boolean},number];
  split_moment:[{sid:string;pid:string},number]; merge_moments:[{sid:string;left:string;right:string},number];
  set_cover:[{sid:string;pid:string},number]; undo:[{sid:string},boolean];
  refresh_rankings:[{sid:string;request?:string},SimilarityCounts];
  similarity_counts:[{sid:string},Partial<Record<'visual'|'exact',{groups:number;photos:number}>>];
  similarity_settings:[{sid:string;threshold?:number;scope?:SimilarityScope;moment?:string;ids?:string[]},{threshold:number;scope:SimilarityScope;moment:string|null;ids:string[]}];
  similarity_groups:[Omit<SimilarityOptions,'exact'|'pid'>&{sid:string;query?:string;request?:string},SimilarityResult];
  similarity_find:[Omit<SimilarityOptions,'exact'|'pid'>&{sid:string;pid:string},{photo:Photo;score:number}[]];
  similarity_scan:[{sid:string;scope:SimilarityScope;moment?:string;ids?:string[];retry?:boolean},Job];
  similarity_edit:[{sid:string;scope:SimilarityScope;moment?:string;scope_ids?:string[];action:string;ids?:string[];groups?:string[];threshold?:number},boolean];
  similarity_select:[{sid:string;options:SimilarityOptions;group_ids?:string[];action:string;top:number;pid?:string},string[]];
  selection_summary:[{sid:string},string[]];
  export_selection:[ExportScope & {sid:string;action:ExportAction;ids?:string[];top?:number;allow_bad?:boolean},string[]];
  export_preview:[ExportOptions,ExportPreview];export_start:[ExportOptions & {token:string},string];
  export_history:[{sid:string},ExportJob[]];export_items:[{sid:string;job:string},ExportItem[]];
  export_cancel:[{sid:string;job:string},boolean];export_open:[{sid:string;job:string},boolean];
  preview_trash:[{sid:string;ids:string[];include_pairs:boolean;include_xmp:boolean;similarity?:SimilarityOptions},TrashPlan];
  confirm_trash:[{token:string;ack:boolean},TrashResult[]]; restore_files:[{operation:string;entry:string;name?:string},TrashResult];
  trash_journal:[{sid:string},Receipt[]]; list_jobs:[{sid:string},StoredJob[]];
  start_scan:[{sid:string;ids?:string[]},Job]; rescan:[{sid:string;ids?:string[];force?:boolean;scan?:boolean},Job];
  pause_scan:[{sid:string;job_id:string},boolean];resume_scan:[{sid:string;job_id:string},boolean|Job];cancel_scan:[{sid:string;job_id:string},boolean];
  relink:[{sid:string;root:string},number]; get_settings:[{},Settings];update_settings:[{values:Partial<Settings>},Settings];
  list_models:[{},Model[]];install_model:[{model:string},Model[]];verify_models:[{},Model[]];clear_cache:[{},number];cancel_model:[{},boolean];
};

type Request = {v:1;op:string;args:object};
type TestBridge = {rpc:(request:Request)=>Promise<unknown>;pick:(exportFolder?:boolean)=>Promise<string|null>;
  listen:<T>(event:string,handler:(value:T)=>void)=>Promise<UnlistenFn>};

function testBridge(): TestBridge | undefined {
  return import.meta.env.DEV ? (window as Window & {momentCullTest?:TestBridge}).momentCullTest : undefined;
}
async function send<T>(op:string,args:object):Promise<T> {
  if (!op || args===null || Array.isArray(args)) throw new Error('Invalid engine request');
  const request = {v:1 as const,op,args};
  if (isTauri()) return invoke<T>('rpc',{request});
  const test=testBridge();
  if (test) return await test.rpc(request) as T;
  throw new Error('Hãy mở ứng dụng MomentCull trên macOS để kết nối bộ xử lý ảnh.');
}
export function rpc<K extends keyof Operations>(op:K,args:Operations[K][0]):Promise<Operations[K][1]> {
  return send(op,args);
}
export function filteredIds(query:PhotoQuery):Promise<string[]> {
  return send('list_photos',{...query,ids_only:true});
}
export function pickFolder(exportFolder=false):Promise<string|null> {
  if (isTauri()) return invoke('choose_folder',{export:exportFolder});
  const test=testBridge();
  if (test) return test.pick(exportFolder);
  return Promise.resolve(null);
}
export async function on<T>(event:string,handler:(payload:T)=>void):Promise<UnlistenFn> {
  if (isTauri()) return listen<T>(event,(eventInfo)=>handler(eventInfo.payload));
  return testBridge()?.listen(event,handler) || (()=>{});
}
