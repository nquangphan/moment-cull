import { spawn, spawnSync } from 'node:child_process';
import { cpSync, mkdirSync, mkdtempSync, realpathSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { createInterface } from 'node:readline';
import { fileURLToPath } from 'node:url';
import { createServer } from '../../apps/desktop/node_modules/vite/dist/node/index.js';

const repo = fileURLToPath(new URL('../../',import.meta.url));
const home = realpathSync(mkdtempSync(path.join(tmpdir(),'momentcull-playwright-')));
const root = path.join(home,'photo-fixtures');
const data = path.join(home,'app-data');
const large = process.argv.includes('--large');
const blur = process.argv.includes('--blur');
const similarity = process.argv.includes('--similarity');
const smart = process.argv.includes('--smart');
const destination=path.join(home,'Selected_Photos');
mkdirSync(destination);
if(smart||similarity)cpSync(path.join(repo,'.build/models'),path.join(data,'models'),{recursive:true});
const port = smart ? 1425 : large ? 1422 : blur ? 1423 : similarity ? 1424 : 1421;
const python = path.join(repo,'.venv/bin/python');
const fixture = spawnSync(python,[path.join(repo,'tests/e2e/prepare_library.py'),root],{stdio:'inherit'});
if(fixture.status!==0)throw new Error('Fixture preparation failed. Run tests/fixtures/fetch_public.py.');
if(large || blur || similarity){
  const scriptName=large?'seed_large_gallery.py':blur?'seed_blur_review.py':'seed_similarity.py';
  const seeded=spawnSync(python,[path.join(repo,'tests/e2e',scriptName),data,root],
    {cwd:repo,env:{...process.env,PYTHONPATH:repo},stdio:'inherit'});
  if(seeded.status!==0)throw new Error('Fixture catalog preparation failed');
}
const child = spawn('/usr/bin/sandbox-exec',['-p','(version 1) (allow default) (deny network*)',python,
  path.join(repo,'engine/worker.py'),'--data',data],{cwd:repo,stdio:['pipe','pipe','inherit']});
let id=0,eventId=0;
const calls=new Map(), events=[];
createInterface({input:child.stdout}).on('line',line=>{
  const message=JSON.parse(line);
  if(message.event){events.push({id:++eventId,...message});if(events.length>300)events.shift();}
  else if(calls.has(message.id)){calls.get(message.id)(message);calls.delete(message.id);}
});
function rpc(request){
  const envelope={...request,id:++id};
  return new Promise(resolve=>{calls.set(envelope.id,resolve);child.stdin.write(JSON.stringify(envelope)+'\n');});
}
const script=`let cursor=0, timer;
  const callbacks=new Map();
  window.momentCullTest={
   rpc:async (value)=>{
       const res=await fetch('/__qa/rpc',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify(value)});
       const msg=await res.json(); if(!msg.ok)throw new Error(msg.error);return msg.result;
   },
   pick:async (exportFolder)=> (await (await fetch('/__qa/pick'+(exportFolder?'?export=1':''))).json()).root,
   listen:async (event,callback)=>{
       if(!callbacks.has(event))callbacks.set(event,new Set());
       callbacks.get(event).add(callback);
       if(!timer)timer=setInterval(async ()=>{try{
           const values=await (await fetch('/__qa/events?after='+cursor)).json();
           for(const item of values){cursor=Math.max(cursor,item.id);for(const cb of callbacks.get(item.event)||[])cb(item.data);}
       }catch{}},120);
       return ()=>callbacks.get(event)?.delete(callback);
   }
  };`;
const app=await createServer({
  root:path.join(repo,'apps/desktop'),
  server:{host:'127.0.0.1',port,strictPort:true},
  plugins:[{
    name:'momentcull-local-ui-test',
    transformIndexHtml(html){return html.replace('</head>','<script>'+script+'</script></head>');},
    configureServer(server){
      server.middlewares.use(async (req,res,next)=>{
        const url=new URL(req.url,'http://127.0.0.1:'+port);
        if(!url.pathname.startsWith('/__qa/'))return next();
        const json=result=>{res.setHeader('Content-Type','application/json');res.end(JSON.stringify(result));};
        if(url.pathname==='/__qa/pick')return json({root:url.searchParams.has('export')?destination:root});
        if(url.pathname==='/__qa/events')return json(events.filter(e=>e.id>Number(url.searchParams.get('after'))));
        if(url.pathname!=='/__qa/rpc'||req.method!=='POST')return json({ok:false,error:'QA route unavailable'});
        let payload='';
        for await (const chunk of req){payload+=chunk;if(payload.length>200000){res.statusCode=413;return res.end();}}
        try{
          const request=JSON.parse(payload);
          if(['create_session','import_folder','relink'].includes(request.op)&&request.args.root!==root)
            return json({ok:false,error:'Only the temporary QA fixture folder is allowed'});
          if(['trash_take','trash_complete','trash_restore','trash_finalize','confirm_trash','restore_files','install_model'].includes(request.op))
            return json({ok:false,error:'Use the native app for the filesystem action'});
          if(request.op.startsWith('export_')&&request.args.destination&&request.args.destination!==destination)
            return json({ok:false,error:'Only the temporary QA export folder is allowed'});
          const response=await rpc(request);
          if(response.ok&&request.op==='export_start') {
            const exporter=spawn('/usr/bin/sandbox-exec',['-p','(version 1) (allow default) (deny network*)',python,
              path.join(repo,'engine/worker.py'),'--data',data,'--export',response.result,'--destination',destination],
              {cwd:repo,stdio:['ignore','ignore','inherit']});
            exporter.on('exit', code=>{if(code!==0)void rpc({v:1,op:'export_failed',args:{job:response.result,error:'QA export worker failed'}});});
          }
          return json(response);
        }catch(e){return json({ok:false,error:String(e)});}
      });
    }
  }]
});
await app.listen();
console.log('MomentCull Playwright QA http://127.0.0.1:'+port,root);
for(const signal of ['SIGINT','SIGTERM']) process.on(signal,async()=>{child.kill();await app.close();process.exit();});
