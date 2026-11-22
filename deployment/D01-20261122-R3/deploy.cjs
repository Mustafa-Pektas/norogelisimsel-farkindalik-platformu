'use strict';
// No secrets are read into process environment or printed. No provider is instantiated.
const fs = require('node:fs');
const path = require('node:path');
const os = require('node:os');
const crypto = require('node:crypto');
const { execFileSync } = require('node:child_process');
const pkg = __dirname;
const manifest = JSON.parse(fs.readFileSync(path.join(pkg, 'manifest.json')));
const target = manifest.target, unit = manifest.service;
const names = Object.keys(manifest.files);
const hash = file => crypto.createHash('sha256').update(fs.readFileSync(file)).digest('hex');
const codeHash = file => crypto.createHash('sha256').update(fs.readFileSync(file, 'utf8').replace(/\r\n/g, '\n')).digest('hex');
const assert = (ok, message) => { if (!ok) throw Error(message); };
const systemctl = (...args) => execFileSync('systemctl', [...args, unit], { encoding: 'utf8' }).trim();
function protectedHashes() {
  const result = {};
  function visit(relative) {
    const file = path.join(target, relative);
    if (!fs.existsSync(file)) return;
    const stat = fs.lstatSync(file);
    if (stat.isSymbolicLink()) result[relative] = 'symlink:' + fs.readlinkSync(file);
    else if (stat.isDirectory()) for (const name of fs.readdirSync(file).sort()) visit(path.join(relative, name));
    else if (stat.isFile()) result[relative] = hash(file);
  }
  for (const name of ['server.js', '.env', 'package.json', 'package-lock.json', 'scenario_comparison.js',
    'scenario_age_group.js', 'generation_measurement.js', 'generation_capacity.js', 'resources', 'rag']) visit(name);
  for (const name of fs.readdirSync(target).filter(n => /^(d01_|start_d01)/.test(n))) visit(name);
  for (const name of Object.keys(manifest.dependencies)) if (!(name in result)) visit(name);
  return result;
}
function sameProtected(before) {
  assert(JSON.stringify(protectedHashes()) === JSON.stringify(before), 'Protected files changed; stop and review.');
}
function payloadCheck() {
  for (const name of names) assert(hash(path.join(pkg, 'payload', name)) === manifest.files[name].after, 'Payload hash mismatch: ' + name);
}
function preflight() {
  assert(process.platform === 'linux' && process.getuid() === 0, 'Run on server with sudo node.');
  assert(Number(process.versions.node.split('.')[0]) >= 20, 'Node >=20 required; do not install automatically.');
  assert(fs.realpathSync(target) === target, 'Unexpected target symlink/directory.');
  assert(systemctl('show', '--property=WorkingDirectory', '--value') === target, 'WorkingDirectory differs from recorded target.');
  assert(['root', ''].includes(systemctl('show', '--property=User', '--value')), 'Unexpected service user.');
  const start = systemctl('show', '--property=ExecStart', '--value');
  assert(/node/.test(start) && /server\.js/.test(start) && !/docker|pm2/.test(start), 'ExecStart is not recorded direct Node server.js mode.');
  // Never print complete ExecStart (may contain sensitive arguments).
  const executable = /path=([^ ;]+)/.exec(start)?.[1];
  assert(executable && fs.realpathSync(executable) === fs.realpathSync(process.execPath), 'Use the service Node executable to run this script.');
  assert(systemctl('is-active') === 'active', 'Scenario service is not active.');
  assert(names.every(name => manifest.files[name].before === null ? !fs.existsSync(path.join(target,name)) :
    codeHash(path.join(target, name)) === manifest.files[name].before),
    'Live scenario files differ from installed previous-package baseline. Stop; review against review.patch, never force-copy.');
  for (const [name, expected] of Object.entries(manifest.dependencies)) {
    assert(codeHash(path.join(target, name)) === expected, 'Dependency differs; no automatic replacement: ' + name);
  }
  assert(fs.readFileSync(path.join(target, 'server.js'), 'utf8').includes("'/api/generate-clip-plan'"), 'Scenario endpoint wiring missing.');
  payloadCheck();
  console.log('Delivery ' + manifest.deliveryId + ' verified: ' + unit + ', ' + target + ', direct Node server.js, active; dependencies match.');
}
function stageCheck(live) {
  payloadCheck();
  const stage = fs.mkdtempSync(path.join(os.tmpdir(), 'scenario-update-check-'));
  try {
    fs.mkdirSync(path.join(stage, 'test'));
    for (const name of names) fs.copyFileSync(path.join(pkg, 'payload', name), path.join(stage, name));
    for (const [name, expected] of Object.entries(manifest.dependencies)) {
      const source = path.join(live, name);
      assert(codeHash(source) === expected, 'Dependency mismatch: ' + name);
      fs.copyFileSync(source, path.join(stage, name));
    }
    for (const name of manifest.tests) fs.copyFileSync(path.join(pkg, 'checks/test',name), path.join(stage,'test',name));
    fs.cpSync(path.join(pkg, 'checks/test/fixtures'), path.join(stage, 'test/fixtures'), { recursive: true });
    fs.symlinkSync(path.join(live, 'resources'), path.join(stage, 'resources'), process.platform === 'win32' ? 'junction' : 'dir');
    for (const name of names) execFileSync(process.execPath, ['--check', path.join(stage, name)], { stdio: 'inherit' });
    execFileSync(process.execPath, ['--test', ...manifest.tests.map(n => path.join(stage,'test',n))], { stdio: 'inherit' });
  } finally {
    assert(path.basename(stage).startsWith('scenario-update-check-'), 'Unexpected temporary path.');
    fs.rmSync(stage, { recursive: true });
  }
}
function backupPath(value) {
  assert(value && path.isAbsolute(value) && value.startsWith('/var/backups/norogelisim-scenario-'), 'Use /var/backups/norogelisim-scenario-TIMESTAMP.');
  return value;
}
function restore(backup) {
  const state = JSON.parse(fs.readFileSync(path.join(backupPath(backup), 'state.json')));
  assert(state.target === target && state.unit === unit, 'Wrong backup target.');
  sameProtected(state.protected);
  for (const name of names) {
    if (state.files[name].existed) {
      assert(hash(path.join(backup, name)) === state.files[name].hash, 'Backup hash mismatch.');
      const current = hash(path.join(target,name));
      assert(current === manifest.files[name].after || current === state.files[name].hash,
        'Scenario module changed since install; review before rollback.');
    }
    else assert(!fs.existsSync(path.join(target,name)) || hash(path.join(target,name)) === manifest.files[name].after, 'New module changed since install; review before removal.');
  }
  systemctl('stop');
  for (const name of names) {
    if (state.files[name].existed) replace(name, path.join(backup, name), state.files[name]);
    else if (fs.existsSync(path.join(target,name))) fs.unlinkSync(path.join(target,name)); // Only the manifest's previously absent new module.
  }
  systemctl('start');
  assert(systemctl('is-active') === 'active', 'Rollback service inactive.');
  sameProtected(state.protected);
  console.log('Rollback complete: only ' + unit);
}
function replace(name, source, stat) {
  const dest = path.join(target, name), tmp = dest + '.scenario-update-' + process.pid;
  fs.copyFileSync(source, tmp, fs.constants.COPYFILE_EXCL);
  fs.chmodSync(tmp, stat.mode & 0o777);
  fs.chownSync(tmp, stat.uid, stat.gid);
  fs.renameSync(tmp, dest);
}
async function verify(backup) {
  const state = JSON.parse(fs.readFileSync(path.join(backupPath(backup), 'state.json')));
  sameProtected(state.protected);
  for (const name of names) assert(hash(path.join(target, name)) === manifest.files[name].after, 'Installed hash differs.');
  assert(systemctl('is-active') === 'active', 'Scenario service inactive.');
  const r = await fetch('http://127.0.0.1/health');
  assert(r.ok, 'Health failed.');
  const probe = { request: { requestVersion: '3.0', behaviors: [{ behaviorId: 'D01', cardVersion: '0.2' }],
    ageGroup: { contractVersion: '1.0', id: '12_18' }, sceneContext: 'Validation only',
    production: { structure: 'branched', targetDurationS: 150, maxClipDurationS: 8, acceptedDurationRangeS: { min: 151, max: 180 } } },
    graph: {}, planId: 'generated-deploy-check' };
  const response = await fetch('http://127.0.0.1/api/generate-clip-plan', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(probe) });
  const body = await response.json();
  assert(response.status === 400 && /acceptedDurationRangeS/.test(body.error) && body.measurement?.providerStarted === false,
    'Range probe failed; do not send real generation.');
  console.log('Health 200; invalid-range probe 400, providerStarted=false; protected hashes unchanged.');
}
(async () => {
  const [mode, arg] = process.argv.slice(2);
  if (mode === 'check') { stageCheck(path.resolve(arg)); return; }
  if (mode === 'preflight') { preflight(); stageCheck(target); return; }
  assert(process.platform === 'linux' && process.getuid() === 0, 'Use sudo node.');
  if (mode === 'rollback') { restore(arg); return; }
  if (mode === 'verify') { await verify(arg); return; }
  assert(mode === 'apply', 'Modes: check BACKEND | preflight | apply BACKUP | verify BACKUP | rollback BACKUP');
  preflight(); stageCheck(target);
  const backup = backupPath(arg);
  assert(!fs.existsSync(backup), 'Backup exists; choose a new timestamp.');
  fs.mkdirSync(backup, { mode: 0o700 });
  const state = { target, unit, protected: protectedHashes(), files: {} };
  for (const name of names) {
    const file = path.join(target, name), existed = fs.existsSync(file);
    const stat = fs.statSync(existed ? file : path.join(target,'scenario_clip_generation.js'));
    state.files[name] = { existed, mode: stat.mode, uid: stat.uid, gid: stat.gid, hash: existed ? hash(file) : null };
    if (existed) fs.copyFileSync(file, path.join(backup, name));
  }
  fs.writeFileSync(path.join(backup, 'state.json'), JSON.stringify(state, null, 2), { mode: 0o600 });
  try {
    systemctl('stop');
    for (const name of names) replace(name, path.join(pkg, 'payload', name), state.files[name]);
    systemctl('start');
    for (let i = 0; i < 10; i++) {
      try { await verify(backup); console.log('Update complete. Backup: ' + backup); return; }
      catch (e) { if (i === 9) throw e; await new Promise(resolve => setTimeout(resolve, 1000)); }
    }
  } catch (e) { console.error('Update failed; restoring original scenario modules.'); restore(backup); throw e; }
})().catch(error => { console.error(error.message); process.exitCode = 1; });
