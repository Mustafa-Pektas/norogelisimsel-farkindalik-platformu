'use strict';
const fs = require('node:fs');
const path = require('node:path');
const dotenv = require('dotenv');
const { execFileSync } = require('node:child_process');
const { readiness, runtime, validate } = require('./video_runtime');

function validateManifestInputs(manifest) {
  return Object.fromEntries(Object.entries(manifest).map(([type, m]) => {
    try {
      const media = type === 'extend'
        ? { [m.sourceParameter || 'video_url']: 'data:video/mp4;base64,YQ==' }
        : { [m.imageParameter || 'image_url']: 'data:image/png;base64,YQ==' };
      validate({ ...m.parameters, prompt: 'Readiness schema check.', [m.durationParameter || 'duration']: 8, ...media }, m.schema);
      return [type, { valid: true }];
    } catch (error) { return [type, { valid: false, reason: error.message }]; }
  }));
}

function check() {
  const readEnv = file => fs.existsSync(path.join(__dirname, file)) ? dotenv.parse(fs.readFileSync(path.join(__dirname, file))) : {};
  const env = { ...readEnv('.env'), ...readEnv('.env.video.local'), ...process.env };
  const manifest = env.VIDEO_FAL_MANIFEST ? JSON.parse(fs.readFileSync(env.VIDEO_FAL_MANIFEST, 'utf8')) : {};
  const toolsReady = ['VIDEO_FFMPEG', 'VIDEO_FFPROBE'].map(key => {
    if (!env[key]) return false;
    try { execFileSync(env[key], ['-version'], { stdio: 'ignore', windowsHide: true }); return true; }
    catch (_) { return false; }
  }).every(Boolean);
  const inputChecks = validateManifestInputs(manifest);
  // Constructing an adapter makes no network request and cannot spend credits.
  let adapterBlocker;
  if (!env.FAL_KEY?.trim()) adapterBlocker = 'fal_key_missing';
  else if (!env.VIDEO_FAL_MANIFEST) adapterBlocker = 'manifest_missing';
  else if (!toolsReady) adapterBlocker = 'media_tools_required';
  else {
    try { runtime({ ...env, VIDEO_PROVIDER: 'fal', VIDEO_EXTERNAL_NETWORK: 'true' }, env.VIDEO_PRODUCTION_DIR, () => null); }
    catch (error) { adapterBlocker = /^[a-z_]+$/.test(error.message) ? error.message : 'live_adapter_unavailable'; }
  }
  const capabilities = Object.fromEntries(Object.entries(readiness(manifest)).map(([type, c]) => [type, {
    ...c, inputSchemaValid: inputChecks[type].valid,
    blockers: [...c.blockers, ...(!inputChecks[type].valid ? [inputChecks[type].reason] : [])],
  }]));
  const live = env.VIDEO_PROVIDER === 'fal' && env.VIDEO_EXTERNAL_NETWORK === 'true';
  const budget = Number(env.VIDEO_TOTAL_BUDGET_MINOR);
  const guidedBlockers = [!live && 'live_provider_inactive', env.VIDEO_GUIDED_LIVE !== 'true' && 'guided_live_disabled',
    !env.VIDEO_FAL_ACCOUNT_ID?.trim() && 'account_missing',
    !(Number.isSafeInteger(budget) && budget > 0 && budget <= 10000) && 'budget_missing_or_invalid',
    adapterBlocker,
    manifest.generate?.endpoint !== 'alibaba/happy-wan/image-to-video' && 'happywan_required',
    ...(capabilities.generate?.blockers ?? ['generate_missing'])].filter(Boolean);
  const report = { toolsReady, officialInputSchemasValid: Object.keys(inputChecks).length > 0 && Object.values(inputChecks).every(c => c.valid),
    sourceTransport: env.VIDEO_SOURCE_TRANSPORT, defaultProvider: env.VIDEO_PROVIDER,
    readyForPaidSubmission: live && !adapterBlocker && Object.values(capabilities).some(c => c.blockers.length === 0),
    adapterBlocker: adapterBlocker ?? null,
    guided: { ready: guidedBlockers.length === 0, blockers: guidedBlockers },
    capabilities, providerRequests: 0, paidRequests: 0 };
  console.log(JSON.stringify(report, null, 2));
  return report;
}
if (require.main === module) {
  try { check(); } catch (e) { console.error('Video readiness check failed: ' + (e.code || e.name)); process.exitCode = 1; }
}
module.exports = { check, validateManifestInputs };
