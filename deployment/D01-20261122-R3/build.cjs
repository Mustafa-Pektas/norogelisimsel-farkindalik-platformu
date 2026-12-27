'use strict';
// Package only the scenario modules. Never read .env, contact a provider, or deploy.
const fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto'),assert=require('node:assert/strict');
const {execFileSync}=require('node:child_process');
const root=path.resolve(__dirname,'../..'),id='D01-20261122-R3';
const output=path.resolve(process.argv[2] || path.join(root,'outputs',id));
const baseline=path.resolve(process.argv[3] || path.join(root,'outputs/D01-20261121-R2/backend-D01-20261121-R2.tar.gz'));
const hash=p=>crypto.createHash('sha256').update(fs.readFileSync(p)).digest('hex');
const codeHash=p=>crypto.createHash('sha256').update(fs.readFileSync(p,'utf8').replace(/\r\n/g,'\n')).digest('hex');
assert.equal(hash(baseline),'6c90e3886ef5984b9026ffadf2860f870801c7388626cec1329583f7e57f2f4c','Wrong R2 baseline archive');
fs.mkdirSync(output,{recursive:true});
const unpack=fs.mkdtempSync(path.join(output,'baseline-'));
execFileSync('tar',['-xzf',baseline,'-C',unpack]);
const previous=path.join(unpack,'D01-20261121-R2');
const previousManifest=JSON.parse(fs.readFileSync(path.join(previous,'manifest.json')));
assert.equal(previousManifest.deliveryId,'D01-20261121-R2');
const stage=path.join(output,id);assert(!fs.existsSync(stage),'Package stage already exists; choose a fresh output directory');
fs.mkdirSync(path.join(stage,'payload'),{recursive:true});fs.mkdirSync(path.join(stage,'checks/test/fixtures'),{recursive:true});
const modules=['scenario_clip_generation.js','scenario_input_generation.js','scenario_duration_draft.js'];
const manifest={deliveryId:id,baselineDelivery:'D01-20261121-R2',baselineArchiveSha256:hash(baseline),
  target:'/opt/norogelisim/app/backend',service:'norogelisim.service',files:{},dependencies:{},
  tests:['scenario_clip_generation.test.js','scenario_duration_draft.test.js','scenario_input_generation.test.js']};
for(const name of modules){
  const source=path.join(root,'backend',name),dest=path.join(stage,'payload',name);
  fs.writeFileSync(dest,fs.readFileSync(source,'utf8').replace(/\r\n/g,'\n'));
  const old=path.join(previous,name==='scenario_clip_generation.js'?'payload':'checks',name);
  const before=fs.existsSync(old)?codeHash(old):null;
  if(before===hash(dest)) {
    manifest.dependencies[name]=before;
    fs.renameSync(dest,path.join(stage,'checks',name));
  } else manifest.files[name]={before,after:hash(dest)};
}
for(const name of ['scenario_age_group.js','generation_measurement.js','gemini_text.js']){
  const file=path.join(root,'backend',name);
  // R2 checks already pin these retained modules where included.
  if(previousManifest.dependencies[name]) assert.equal(codeHash(file),previousManifest.dependencies[name]);
  manifest.dependencies[name]=codeHash(file);
  fs.writeFileSync(path.join(stage,'checks',name),fs.readFileSync(file,'utf8').replace(/\r\n/g,'\n'));
}
for(const name of manifest.tests) fs.writeFileSync(path.join(stage,'checks/test',name),fs.readFileSync(path.join(root,'backend/test',name),'utf8').replace(/\r\n/g,'\n'));
for(const name of ['duration_draft_existing_d01.json','d01_timeline_regression.json','reported_shared_call_1795342168250066.json'])
  fs.copyFileSync(path.join(root,'backend/test/fixtures',name),path.join(stage,'checks/test/fixtures',name));
for(const name of ['deploy.cjs','rollback.test.cjs','README.md']) fs.writeFileSync(path.join(stage,name),fs.readFileSync(path.join(__dirname,name),'utf8').replace(/\r\n/g,'\n'));
fs.writeFileSync(path.join(stage,'DELIVERY_ID'),id+'\n');
fs.writeFileSync(path.join(stage,'manifest.json'),JSON.stringify(manifest,null,2)+'\n');
const trackedSources={};for(const name of modules)trackedSources[name]=manifest.files[name]?.after ?? manifest.dependencies[name];
fs.writeFileSync(path.join(stage,'SOURCE.json'),JSON.stringify({deliveryId:id,gitHead:execFileSync('git',['rev-parse','HEAD'],{cwd:root,encoding:'utf8'}).trim(),sourceHashes:trackedSources},null,2)+'\n');
const listing=[];function walk(dir){for(const entry of fs.readdirSync(dir,{withFileTypes:true})){const p=path.join(dir,entry.name);if(entry.isDirectory())walk(p);else listing.push(p);}}walk(stage);
fs.writeFileSync(path.join(stage,'PACKAGE_SHA256SUMS'),listing.map(p=>hash(p)+'  '+path.relative(stage,p).replace(/\\/g,'/')).join('\n')+'\n');
execFileSync(process.execPath,[path.join(stage,'deploy.cjs'),'check',path.join(root,'backend')],{stdio:'inherit'});
execFileSync(process.execPath,['--test',path.join(stage,'rollback.test.cjs')],{stdio:'inherit'});
const archive=path.join(output,`backend-${id}.tar.gz`);execFileSync('tar',['-czf',archive,'-C',output,id]);
fs.writeFileSync(path.join(output,`backend-${id}.sha256`),hash(archive)+`  backend-${id}.tar.gz\n`);
fs.copyFileSync(path.join(stage,'README.md'),path.join(output,'README.md'));
console.log('Package ready: '+archive+'; baseline R2 verified, no deployment.');
