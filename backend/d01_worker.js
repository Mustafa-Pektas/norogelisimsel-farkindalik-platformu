const fs=require('node:fs');
const path=require('node:path');
const {createHash}=require('node:crypto');
const {Readable}=require('node:stream');
const {createPilotJobs}=require('./d01_pilot_jobs');
const hash=b=>createHash('sha256').update(b).digest('hex');

async function streamResponseToFileWithHash(response, destPath) {
  const hasher = createHash('sha256');
  if (response.body && typeof response.body.getReader === 'function') {
    await new Promise((resolve, reject) => {
      const ws = fs.createWriteStream(destPath);
      const rs = Readable.fromWeb(response.body);
      rs.on('data', (chunk) => hasher.update(chunk));
      rs.on('error', (err) => { ws.destroy(); reject(err); });
      ws.on('error', (err) => { rs.destroy(); reject(err); });
      ws.on('finish', resolve);
      rs.pipe(ws);
    });
    return hasher.digest('hex');
  }
  const bytes = Buffer.from(await response.arrayBuffer());
  fs.writeFileSync(destPath, bytes);
  return hasher.update(bytes).digest('hex');
}
async function main(env=process.env) {
  const url=new URL(env.D01_API_URL);
  if(url.username||url.password||url.search||url.hash) throw Error('Invalid API URL');
  if(url.protocol!=='https:' && !(env.BACKEND_MODE==='development' && url.protocol==='http:' && ['127.0.0.1','localhost','[::1]'].includes(url.hostname))) throw Error('HTTPS required');
  if(!env.PILOT_D01_WORKER_KEY||! /^[a-zA-Z0-9_.-]{1,80}$/.test(env.D01_WORKER_ID||'')) throw Error('Worker credentials required');
  const request=async(route,method='POST',body,task,timeoutMs=15000)=>{
    const r=await fetch(new URL('/api/d01-worker'+route,url),{method,redirect:'error',signal:AbortSignal.timeout(timeoutMs),headers:{authorization:'Bearer '+env.PILOT_D01_WORKER_KEY,'content-type':'application/json',...(task?{'x-d01-worker':env.D01_WORKER_ID,'x-d01-lease':task.lease.token}:{})},body:body===undefined?undefined:JSON.stringify(body)});
    if(!r.ok) throw Error('worker_http_'+r.status);return r;
  };
  let stopping=false;let local;
  for(const signal of ['SIGINT','SIGTERM']) process.once(signal,()=>{stopping=true;});
  while(!stopping) {
    let task;
    try {
      const r=await request('/claim','POST',{workerId:env.D01_WORKER_ID});
      if(r.status===204) {await new Promise(r=>setTimeout(r,1000));continue;}
      task=await r.json();
      // Each attempt uses its own marked local store; no paths come from the API.
      const work=path.resolve(env.D01_WORK_DIR||'');
      if(!env.D01_WORK_DIR||!path.isAbsolute(env.D01_WORK_DIR)) throw Error('Absolute work directory required');
      const jobsDir=path.join(work,task.jobId+'_'+task.lease.token);
      let runner;
      if(env.D01_CONTROLLED_RUNNER) {
        if(env.BACKEND_MODE!=='development') throw Error('Controlled runner requires development');
        runner=require(path.resolve(env.D01_CONTROLLED_RUNNER));
      }
      local=createPilotJobs({...env,PILOT_D01_EXECUTOR:'local',PILOT_D01_JOBS_DIR:jobsDir},{...(runner?{runner}:{})});
      const manager=local;const j=local.reserve();let lost=false;let beating=false;
      const progress=()=>{
        const state=manager.status(j.jobId);
        const stage=({raw:'tracking',postprocess:'candidates',posthoc_manual_report:'candidates'})[state.stage] ?? (state.stage?.startsWith('motion_') ? 'candidates' : state.stage);
        return {stage:['preflight','automatic_call','model_load','tracking','candidates','finished'].includes(stage) ? stage : state.status==='uploading' ? 'input_download' : 'running',
          ...(state.processedFrames!==undefined?{processedFrames:state.processedFrames}:{}),
          ...(state.totalFrames!==undefined?{totalFrames:state.totalFrames}:{})};
      };
      const timer=setInterval(async()=>{
        if(beating)return;beating=true;
        try {await request('/'+task.jobId+'/heartbeat','POST',{progress:progress()},task);}
        catch {lost=true;manager.interrupt(j.jobId,'worker_lease_lost');}
        finally {beating=false;}
      },Math.max(100,Math.min(2000,Math.floor(task.leaseMs/3))));
      try {
        await request('/'+task.jobId+'/heartbeat','POST',{progress:progress()},task);
        const input=await request('/'+task.jobId+'/input','GET',undefined,task,120000);
        const dir=path.join(jobsDir,j.jobId);
        const uploadPath=path.join(dir,'upload.mp4');
        const downloadedHash=await streamResponseToFileWithHash(input,uploadPath);
        if(downloadedHash!==task.videoHash) throw Error('input_hash_mismatch');
        const failure=local.start(j,task.fields);if(failure)throw Error('runtime_not_configured');
        while(!['completed','failed','interrupted'].includes(local.status(j.jobId).status)) {
          if(stopping)local.interrupt(j.jobId,'worker_shutdown');
          await new Promise(r=>setTimeout(r,100));
        }
        if(lost)continue;
        if(local.status(j.jobId).status!=='completed') throw Error('analysis_failed');
        const run=path.join(dir,'run');const result=JSON.parse(fs.readFileSync(path.join(run,'result.json')));
        const names=['state.json','result.json',...Object.values(result.detail_files).map(f=>f.path)];
        const files=[...new Set(names)].map(name=>{const data=fs.readFileSync(path.join(run,name));return {name,sha256:hash(data),data:data.toString('base64')};});
        const safe=JSON.parse(fs.readFileSync(path.join(dir,'api_result.json')));
        await request('/'+task.jobId+'/heartbeat','POST',{progress:{...progress(),stage:'reporting'}},task);
        await request('/'+task.jobId+'/report','POST',{files,gpuEvidence:safe.gpuEvidence},task,60000);
        console.log('[d01-worker] completed '+task.jobId);
      } finally {
        clearInterval(timer);
        await local.shutdown();
        local=null;
        try { fs.rmSync(jobsDir,{recursive:true,force:true}); } catch {}
      }
    } catch {
      console.error('[d01-worker] attempt_failed; credentials and process errors omitted');
      if(task) {try{await request('/'+task.jobId+'/report','POST',{error:true},task);}catch{}}
      await new Promise(r=>setTimeout(r,1000));
    }
    if(env.D01_WORKER_ONCE==='true')break;
  }
}
if(require.main===module) main().catch(()=>{console.error('[d01-worker] configuration_failed');process.exitCode=1;});
module.exports={main};
