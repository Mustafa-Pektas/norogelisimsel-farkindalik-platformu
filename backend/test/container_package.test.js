const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { spawnSync } = require('node:child_process');

test('Docker COPY paketi sunucunun tüm runtime modüllerini ve kaynaklarını içerir', () => {
  const backend = path.resolve(__dirname, '..');
  const stage = fs.mkdtempSync(path.join(os.tmpdir(), 'backend-package-'));
  try {
    const dockerfile = fs.readFileSync(path.join(backend, 'Dockerfile'), 'utf8').replace(/\\\r?\n/g, ' ');
    for (const line of dockerfile.split(/\r?\n/)) {
      if (!line.startsWith('COPY ')) continue;
      const parts = line.split(/\s+/).filter(Boolean).slice(1).filter(p => !p.startsWith('--'));
      const destination = parts.pop();
      const directory = path.join(stage, destination);
      fs.mkdirSync(directory, { recursive: true });
      for (const source of parts) {
        const dest = fs.statSync(path.join(backend, source)).isDirectory()
          ? directory : path.join(directory, path.basename(source));
        fs.cpSync(path.join(backend, source), dest, { recursive: true });
      }
    }
    const loaded = spawnSync(process.execPath, ['-e',
      'const { createApp } = require(process.argv[1]); createApp({env:{BACKEND_MODE:"deployment",TEAM_ACCESS_KEY:"controlled-package-test"}}); process.stdout.write("loaded");',
      path.join(stage, 'server.js')], {
      env: { ...process.env, NODE_PATH: path.join(backend, 'node_modules') }, encoding: 'utf8', timeout: 10000,
    });
    assert.equal(loaded.status, 0, loaded.stderr);
    assert.equal(loaded.stdout, 'loaded');
    assert.ok(fs.existsSync(path.join(stage, 'resources', 'Davranis_Kartlari_v02.md')));
    assert.ok(fs.existsSync(path.join(stage, 'rag', 'clinical_knowledge_base.json')));
  } finally {
    fs.rmSync(stage, { recursive: true, force: true });
  }
});
