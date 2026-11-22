const test=require('node:test'),assert=require('node:assert/strict'),crypto=require('node:crypto');
const vm=require('node:vm'),realFs=require('node:fs'),path=require('node:path').posix;
const code=realFs.readFileSync(require('node:path').join(__dirname,'deploy.cjs'),'utf8');
const digest=value=>crypto.createHash('sha256').update(value).digest('hex');
async function rollback({introduced=true,modifiedOld=false,modifiedNew=false,modifiedProtected=false}={}) {
  const target='/opt/norogelisim/app/backend',backup='/var/backups/norogelisim-scenario-test',pkg='/package';
  const files=new Map(),events=[];
  const put=(p,v)=>files.set(p,Buffer.from(v));
  const manifest={target,service:'norogelisim.service',files:{
    'scenario_clip_generation.js':{before:digest('R2'),after:digest('R3')},
    'scenario_duration_draft.js':{before:null,after:digest('DRAFT')},
  },dependencies:{}};
  put(pkg+'/manifest.json',JSON.stringify(manifest));
  put(target+'/scenario_clip_generation.js',modifiedOld?'TEAM CHANGE':'R3');
  if(introduced) put(target+'/scenario_duration_draft.js',modifiedNew?'TEAM DRAFT CHANGE':'DRAFT');
  put(target+'/server.js',modifiedProtected?'TEAM SERVER CHANGE':'UNCHANGED SERVER');
  put(backup+'/scenario_clip_generation.js','R2');
  put(backup+'/state.json',JSON.stringify({target,unit:manifest.service,
    protected:{'server.js':digest('UNCHANGED SERVER')},files:{
      'scenario_clip_generation.js':{existed:true,mode:0o640,uid:1000,gid:1000,hash:digest('R2')},
      'scenario_duration_draft.js':{existed:false,mode:0o640,uid:1000,gid:1000,hash:null},
    }}));
  const read=(p,encoding)=>{assert(files.has(p),'Missing in simulated filesystem: '+p);return encoding?files.get(p).toString():files.get(p);};
  const fakeFs={readFileSync:read,existsSync:p=>files.has(p),
    readdirSync:p=>[...files.keys()].filter(n=>path.dirname(n)===p).map(n=>path.basename(n)),
    lstatSync:()=>({isSymbolicLink:()=>false,isDirectory:()=>false,isFile:()=>true}),
    constants:{COPYFILE_EXCL:1},copyFileSync:(from,to)=>{assert(!files.has(to));put(to,read(from));events.push('copy:'+to);},
    chmodSync:(p,mode)=>events.push('mode:'+mode),chownSync:(p,uid,gid)=>events.push('owner:'+uid+':'+gid),
    renameSync:(from,to)=>{put(to,read(from));files.delete(from);},unlinkSync:p=>{files.delete(p);events.push('remove:'+p);}};
  const fakeProcess={platform:'linux',getuid:()=>0,argv:['node','deploy','rollback',backup],exitCode:0};
  const errors=[];
  await vm.runInNewContext(code,{__dirname:pkg,process:fakeProcess,Buffer,
    require:name=>({'node:fs':fakeFs,'node:path':path,'node:os':{},'node:crypto':crypto,
      'node:child_process':{execFileSync:(_command,args)=>{events.push('service:'+args[0]);return 'active';}}}[name]),
    console:{log:()=>{},error:e=>errors.push(String(e))},setTimeout});
  return {files,events,errors,exitCode:fakeProcess.exitCode,target};
}
test('R2 rollback restores old bytes/permissions and removes only introduced duration module',async()=>{
  const r=await rollback();assert.equal(r.exitCode,0);assert.equal(r.files.get(r.target+'/scenario_clip_generation.js').toString(),'R2');
  assert(!r.files.has(r.target+'/scenario_duration_draft.js'));assert(r.events.includes('mode:416'));assert(r.events.includes('owner:1000:1000'));
  assert.deepEqual(r.events.filter(e=>e.startsWith('service:')),['service:stop','service:start','service:is-active']);
});
test('Partial install rollback works when new module was not yet installed',async()=>{
  const r=await rollback({introduced:false});assert.equal(r.exitCode,0);assert.equal(r.files.get(r.target+'/scenario_clip_generation.js').toString(),'R2');
});
test('Later team changes to installed old/new module block rollback before service stop',async()=>{
  for(const options of [{modifiedOld:true},{modifiedNew:true}]){
    const r=await rollback(options);assert.equal(r.exitCode,1);assert(r.errors[0].includes('changed since install'));assert.equal(r.events.length,0);
  }
});
test('Protected server changes block rollback before any service/filesystem mutation',async()=>{
  const r=await rollback({modifiedProtected:true});assert.equal(r.exitCode,1);assert(r.errors[0].includes('Protected files changed'));assert.equal(r.events.length,0);
});
