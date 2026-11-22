const express = require('express');
const fs = require('node:fs');
const path = require('node:path');
const {randomUUID,createHash,timingSafeEqual}=require('node:crypto');
function createTransport({env,activeJob,now,save,finish,dirOf,mainResult,write,hash}) {
  const key=env.PILOT_D01_WORKER_KEY;
  if (!key || key===env.TEAM_ACCESS_KEY || !/^[\x21-\x7e]{32,}$/.test(key)) throw new Error('Separate worker key (32+ characters) required');
  const leaseMs=Number(env.PILOT_D01_LEASE_MS ?? 30000);
  if (!Number.isInteger(leaseMs) || leaseMs<1000 || leaseMs>300000) throw new Error('Invalid worker lease');
  const digest=v=>createHash('sha256').update(v).digest();
  function expire() {
    const j=activeJob();
    if (!j || j.status!=='running') return;
    if (now()>=j.deadline) return finish(j,'interrupted','analysis_timeout');
    if (j.lease && now()>=j.lease.until) { delete j.lease; delete j.workerProgress; save(j); }
  }
  function install(app) {
    const router=express.Router();
    router.use((req,res,next)=>{
      if(env.BACKEND_MODE!=='development' && !req.secure) return res.status(403).json({code:'https_required'});
      const token=/^Bearer ([^\s]+)$/i.exec(req.get('authorization')||'')?.[1]||'';
      if(!timingSafeEqual(digest(token),digest(key))) return res.status(401).json({code:'worker_access_required'});
      next();
    });
    router.use(express.json({limit:'48mb'}));
    router.post('/claim',(req,res)=>{
      expire();const j=activeJob();const workerId=req.body.workerId;
      if(typeof workerId!=='string'||! /^[a-zA-Z0-9_.-]{1,80}$/.test(workerId)) return res.status(400).json({code:'invalid_worker'});
      if(!j || j.status!=='running'||j.lease) return res.sendStatus(204);
      j.lease={token:randomUUID(),workerId,until:now()+leaseMs};delete j.workerProgress;save(j);
      res.json({jobId:j.jobId,videoHash:j.videoHash,fields:j.workerFields,lease:j.lease,leaseMs});
    });
    router.use('/:id',(req,res,next)=>{
      expire();const j=activeJob();
      if(!j || j.jobId!==req.params.id || j.lease?.token!==req.get('x-d01-lease') || j.lease?.workerId!==req.get('x-d01-worker')) return res.status(409).json({code:'stale_attempt'});
      req.workerJob=j;next();
    });
    router.post('/:id/heartbeat',(req,res)=>{
      const j=req.workerJob,p=req.body.progress;
      // Optional for older workers. Only bounded public progress fields cross this boundary.
      if(p!==undefined) {
        if(!p || !['running','input_download','preflight','automatic_call','model_load','tracking','candidates','finished','reporting'].includes(p.stage) ||
          ['processedFrames','totalFrames'].some(k=>p[k]!==undefined && (!Number.isSafeInteger(p[k])||p[k]<0||p[k]>14400)) ||
          (p.processedFrames!==undefined && p.totalFrames!==undefined && p.processedFrames>p.totalFrames)) return res.status(400).json({code:'invalid_progress'});
        j.workerProgress={stage:p.stage,...(p.processedFrames!==undefined?{processedFrames:p.processedFrames}:{}),...(p.totalFrames!==undefined?{totalFrames:p.totalFrames}:{})};
      }
      j.lease.until=now()+leaseMs;save(j);res.json({leaseMs});
    });
    router.get('/:id/input',(req,res)=>res.sendFile(path.join(dirOf(req.workerJob.jobId),'upload.mp4')));
    router.post('/:id/report',(req,res)=>{
      const j=req.workerJob;
      if(req.body.error) {finish(j,'failed','worker_analysis_failed');return res.json({accepted:true});}
      try {
        const files=req.body.files;
        if(!Array.isArray(files)||files.length<2||files.length>34) throw Error();
        const run=path.join(dirOf(j.jobId),'run');fs.mkdirSync(path.join(run,'details'),{recursive:true});
        const names=new Set();
        for(const f of files) {
          if(!/^(state\.json|result\.json|details\/[a-zA-Z0-9_.-]+)$/.test(f.name)||names.has(f.name)) throw Error();
          names.add(f.name);const bytes=Buffer.from(f.data,'base64');if(hash(bytes)!==f.sha256) throw Error();
          fs.writeFileSync(path.join(run,f.name),bytes);
        }
        if(!names.has('state.json')||!names.has('result.json')) throw Error();
        const result=mainResult(j);
        if(env.PILOT_D01_REQUIRE_CUDA==='true') {
          const e=req.body.gpuEvidence;
          if(!Number.isInteger(e?.repnetCalls)||e.repnetCalls<=0||!Number.isInteger(e?.cudaNodes)||e.cudaNodes<=0) throw Error();
          result.gpuEvidence={repnetCalls:e.repnetCalls,cudaNodes:e.cudaNodes};
        }
        write(path.join(dirOf(j.jobId),'api_result.json'),result);finish(j,'completed',null);res.json({accepted:true});
      } catch {finish(j,'failed','invalid_cli_result');res.status(422).json({code:'invalid_cli_result'});}
    });
    router.use((err,req,res,next)=>res.status(400).json({code:'invalid_worker_request'}));
    app.use('/api/d01-worker',router);
  }
  return {install,expire};
}
module.exports={createTransport};
