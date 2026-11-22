const test=require('node:test');const assert=require('node:assert/strict');
const fs=require('node:fs'),os=require('node:os'),path=require('node:path');
const {spawn}=require('node:child_process');const {randomBytes}=require('node:crypto');
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
test('HTTP API + separate worker: auth, lease race/expiry, stale report, cancellation, fixture completion',async t=>{
  const root=fs.mkdtempSync(path.join(os.tmpdir(),'d01-worker-'));const fake=path.join(root,'python');fs.writeFileSync(fake,'fixture');
  const team=randomBytes(32).toString('hex'),key=randomBytes(32).toString('hex');
  const env={...process.env,BACKEND_MODE:'development',TEAM_ACCESS_KEY:team,PILOT_D01_WORKER_KEY:key,PILOT_D01_EXECUTOR:'worker',PILOT_D01_JOBS_DIR:path.join(root,'api'),PILOT_D01_LEASE_MS:'1000',PILOT_D01_TIMEOUT_MS:'3000',PORT:'0'};
  const api=spawn(process.execPath,[path.resolve(__dirname,'../start_d01_api.js')],{env,stdio:['ignore','pipe','pipe']});
  t.after(async()=>{api.kill();await sleep(300);});
  const port=await new Promise((resolve,reject)=>{api.stdout.on('data',b=>{const m=/ready (\d+)/.exec(b.toString());if(m)resolve(m[1]);});api.on('exit',()=>reject(Error('api exited')));setTimeout(()=>reject(Error('startup timeout')),10000).unref();});
  const base='http://127.0.0.1:'+port;
  const req=(route,method='POST',body,auth=key,task)=>fetch(base+route,{method,headers:{authorization:'Bearer '+auth,...(body instanceof FormData?{}:{'content-type':'application/json'}),...(task?{'x-d01-worker':task.lease.workerId,'x-d01-lease':task.lease.token}:{})},body:body===undefined?undefined:body instanceof FormData?body:JSON.stringify(body)});
  const upload=async()=>{const form=new FormData();form.set('video',new Blob(['controlled fake video, never decoded']),'video.mp4');form.set('method','mediapipe_pnp_flow');const r=await req('/api/pilot-d01/jobs','POST',form,team);assert.equal(r.status,202);return r.json();};
  const claim=async id=>{const r=await req('/api/d01-worker/claim','POST',{workerId:id});assert.equal(r.status,200);return r.json();};
  assert.equal((await req('/api/d01-worker/claim','POST',{workerId:'a'},team)).status,401);
  assert.equal((await req('/api/pilot-d01/jobs/no','GET',undefined,key)).status,401);
  const job=await upload();const a=await claim('a');
  assert.equal((await req('/api/d01-worker/'+job.jobId+'/heartbeat','POST',{},key,a)).status,200); // Older worker.
  assert.equal((await req('/api/d01-worker/'+job.jobId+'/heartbeat','POST',{progress:{stage:'tracking',processedFrames:6,totalFrames:5}},key,a)).status,400);
  assert.equal((await req('/api/d01-worker/'+job.jobId+'/heartbeat','POST',{progress:{stage:'tracking',processedFrames:2,totalFrames:5,privatePath:'must not escape'}},key,a)).status,200);
  const progress=await (await req('/api/pilot-d01/jobs/'+job.jobId,'GET',undefined,team)).json();
  assert.equal(progress.stage,'tracking');assert.equal(progress.processedFrames,2);assert.equal(progress.totalFrames,5);assert.equal(JSON.stringify(progress).includes('must not escape'),false);
  assert.equal((await req('/api/d01-worker/claim','POST',{workerId:'b'})).status,204);
  assert.equal((await req('/api/d01-worker/'+job.jobId+'/input','GET',undefined,key,a)).status,200);
  await sleep(1150);const b=await claim('b');assert.notEqual(a.lease.token,b.lease.token);
  const retry=await (await req('/api/pilot-d01/jobs/'+job.jobId,'GET',undefined,team)).json();
  assert.equal(retry.stage,'running');assert.equal(retry.processedFrames,undefined);
  assert.equal((await req('/api/d01-worker/'+job.jobId+'/report','POST',{error:true},key,a)).status,409);
  assert.equal((await req('/api/pilot-d01/jobs/'+job.jobId,'DELETE',undefined,team)).status,202);
  assert.equal((await req('/api/d01-worker/'+job.jobId+'/heartbeat','POST',{},key,b)).status,409);
  const failed=await upload();const c=await claim('c');
  assert.equal((await req('/api/d01-worker/'+failed.jobId+'/report','POST',{error:true},key,c)).status,200);
  assert.equal((await (await req('/api/pilot-d01/jobs/'+failed.jobId,'GET',undefined,team)).json()).status,'failed');
  const corrupt=await upload();const d=await claim('d');
  assert.equal((await req('/api/d01-worker/'+corrupt.jobId+'/report','POST',{files:[{name:'state.json',data:'e30=',sha256:'bad'},{name:'result.json',data:'e30=',sha256:'bad'}]},key,d)).status,422);
  const timed=await upload();const e=await claim('e');await sleep(3150);
  assert.equal((await req('/api/d01-worker/'+timed.jobId+'/report','POST',{error:true},key,e)).status,409);
  assert.equal((await (await req('/api/pilot-d01/jobs/'+timed.jobId,'GET',undefined,team)).json()).code,'analysis_timeout');
  const delayedJob=await upload();
  assert.equal((await (await req('/api/pilot-d01/jobs/'+delayedJob.jobId,'GET',undefined,team)).json()).stage,'queued');
  const worker=spawn(process.execPath,[path.resolve(__dirname,'../d01_worker.js')],{env:{...env,D01_API_URL:base,D01_WORKER_ID:'acceptance',D01_WORK_DIR:path.join(root,'worker'),D01_WORKER_ONCE:'true',D01_CONTROLLED_RUNNER:path.resolve(__dirname,'delayed_d01_runner.js'),PILOT_D01_PYTHON:fake,PILOT_D01_WEIGHTS:fake,PILOT_D01_FACE_MODEL:fake,PILOT_D01_FAST_PYTHON:fake,PILOT_D01_OFFICIAL_SOURCE:root},stdio:['ignore','pipe','pipe']});
  t.after(()=>worker.kill());let output='';worker.stdout.on('data',b=>output+=b);worker.stderr.on('data',b=>output+=b);
  const snapshots=[];
  await Promise.all([
    new Promise((resolve,reject)=>{worker.on('exit',c=>c===0?resolve():reject(Error('worker failed')));setTimeout(()=>{worker.kill();reject(Error('worker timeout'));},15000).unref();}),
    (async()=>{for(let i=0;i<60;i++){const s=await (await req('/api/pilot-d01/jobs/'+delayedJob.jobId,'GET',undefined,team)).json();snapshots.push(s);if(['completed','failed','interrupted'].includes(s.status))return;await sleep(100);}})(),
  ]);
  assert.ok(snapshots.some(s=>s.stage==='automatic_call'&&s.processedFrames===0));
  assert.ok(snapshots.some(s=>s.stage==='tracking'&&s.processedFrames===2&&s.totalFrames===5));
  assert.equal(snapshots.at(-1).status,'completed');
  console.log('Delayed worker progress: queued -> automatic_call -> tracking 2/5 -> completed');
  assert.match(output,/completed/);assert.ok(!output.includes(key)&&!output.includes(team));
  const id=/completed ([a-f0-9-]+)/.exec(output)[1];const result=await req('/api/pilot-d01/jobs/'+id+'/result','GET',undefined,team);
  assert.equal(result.status,200);assert.equal((await result.json()).schemaVersion,'d01-pilot-api-1.2');
  console.log('HTTP fixture acceptance passed: separate API/worker processes; no model calls');
});
