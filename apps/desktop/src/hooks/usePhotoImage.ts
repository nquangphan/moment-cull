import { useEffect, useState } from 'react';
import { rpc, type ImageData } from '../stores/bridge';

const MAX_BYTES=32*1024*1024;
const thumbnails=new Map<string,ImageData>();
let cacheBytes=0;
let active=0;
type Pending={start:()=>void};
const pending=new Set<Pending>();

export function clearThumbnailMemory() {
  thumbnails.clear();cacheBytes=0;
}

function dispatch() {
  while(active<5&&pending.size){
    const item=pending.values().next().value!;
    pending.delete(item);
    item.start();
  }
}
function remember(key:string,image:ImageData) {
  if(thumbnails.has(key))return;
  thumbnails.set(key,image);
  cacheBytes+=image.url.length*2;
  while(cacheBytes>MAX_BYTES){
    const [expired,value]=thumbnails.entries().next().value!;
    thumbnails.delete(expired);cacheBytes-=value.url.length*2;
  }
}

export function usePhotoImage(id:string|undefined,full=false,revision=0):{image?:ImageData;error?:string} {
  const key=id&&`${id}:${full?1:0}:${revision}`;
  const [state,setState]=useState<{key?:string;image?:ImageData;error?:string}>({});
  useEffect(()=>{
    if(!id||!key)return;
    if(!full){
      const cached=thumbnails.get(key);
      if(cached){thumbnails.delete(key);thumbnails.set(key,cached);setState({key,image:cached});return;}
    }
    let live=true;
    const read=()=>rpc('get_thumbnail',{pid:id,full}).then(image=>{
      if(!full)remember(key,image);
      if(live)setState({key,image});
    },error=>{if(live)setState({key,error:String(error)});});
    if(full){
      void read();
      return ()=>{live=false;};
    }
    const item={start:()=>{
      active++;
      void read().finally(()=>{active--;dispatch();});
    }};
    pending.add(item);dispatch();
    return ()=>{live=false;pending.delete(item);};
  },[id,full,key]);
  return state.key===key?state:{};
}
