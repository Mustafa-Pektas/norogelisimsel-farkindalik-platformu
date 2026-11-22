// D01-only API process. Supply configuration and separate secrets through environment.
const http=require('node:http');
const {createApp}=require('./server');
const env={...process.env,PILOT_D01_ENABLED:'true'};
if(env.BACKEND_MODE!=='development' && env.D01_TLS_PROXY!=='loopback') throw Error('Configure loopback TLS proxy');
const app=createApp({env,generate:async()=>{throw Error('provider_disabled');}});
// Trust only a local TLS terminator; bind to loopback in both modes.
if(env.D01_TLS_PROXY==='loopback')app.set('trust proxy','loopback');
const server=http.createServer((req,res)=>{
  if(!['/health','/api/pilot-d01/','/api/d01-worker/'].some(p=>req.url===p||req.url.startsWith(p))) {res.writeHead(404);return res.end();}
  if(env.BACKEND_MODE!=='development' && req.headers['x-forwarded-proto']!=='https'){res.writeHead(403);return res.end();}
  app(req,res);
});
server.listen(Number(env.PORT||8000),'127.0.0.1',()=>console.log('[d01-api] ready '+server.address().port));
for(const signal of ['SIGINT','SIGTERM'])process.once(signal,()=>{server.close();void app.locals.pilotD01.shutdown();});
