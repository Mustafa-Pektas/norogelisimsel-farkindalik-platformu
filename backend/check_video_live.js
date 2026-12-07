'use strict';
const fs = require('node:fs');
const path = require('node:path');
const dotenv = require('dotenv');
const { execFileSync } = require('node:child_process');
const { runtime, validate } = require('./video_runtime');

function check() {
  const env = { ...dotenv.parse(fs.readFileSync(path.join(__dirname, '.env'))),
    ...dotenv.parse(fs.readFileSync(path.join(__dirname, '.env.video.local'))), ...process.env };
  const manifest = JSON.parse(fs.readFileSync(env.VIDEO_FAL_MANIFEST, 'utf8'));
  for (const key of ['VIDEO_FFMPEG', 'VIDEO_FFPROBE']) {
    execFileSync(env[key], ['-version'], { stdio: 'ignore', windowsHide: true });
  }
  for (const [type, m] of Object.entries(manifest)) {
    validate({ ...m.parameters, prompt: 'Readiness schema check. No generation requested.', duration: 8,
      ...(type === 'extend' ? { video_url: 'data:video/mp4;base64,c2NoZW1hLWNoZWNrLW9ubHk=' }
        : { image_url: 'data:image/png;base64,c2NoZW1hLWNoZWNrLW9ubHk=' }) }, m.schema);
  }
  // Constructing an adapter makes no network request and cannot spend credits.
  const configured = runtime({ ...env, VIDEO_PROVIDER: 'fal', VIDEO_EXTERNAL_NETWORK: 'true' },
    env.VIDEO_PRODUCTION_DIR, () => null);
  const report = { toolsReady: true, officialInputSchemasValid: true,
    sourceTransport: env.VIDEO_SOURCE_TRANSPORT, defaultProvider: env.VIDEO_PROVIDER, initialImageSource: 'user-upload-required',
    readyForPaidSubmission: Object.values(configured.readiness).every(c => c.blockers.length === 0),
    capabilities: configured.readiness, providerRequests: 0, paidRequests: 0 };
  console.log(JSON.stringify(report, null, 2));
  return report;
}
if (require.main === module) {
  try { check(); } catch (e) { console.error('Video readiness check failed: ' + (e.code || e.name)); process.exitCode = 1; }
}
module.exports = { check };
