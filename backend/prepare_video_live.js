'use strict';
// Read-only fal requests only. This command never submits an inference job.
const fs = require('node:fs');
const path = require('node:path');
const { randomBytes } = require('node:crypto');
const { execFileSync } = require('node:child_process');
const dotenv = require('dotenv');

async function prepare({ fetchImpl = fetch, env = process.env } = {}) {
  const envFile = path.join(__dirname, '.env');
  const fileConfig = fs.existsSync(envFile) ? dotenv.parse(fs.readFileSync(envFile)) : {};
  const config = { ...fileConfig, ...env };
  if (!config.FAL_KEY) throw Error('fal_key_missing');
  const stamp = new Date().toISOString().slice(0, 10).replace(/-/g, '');
  const output = path.resolve(__dirname, '../outputs/video_live_setup_' + stamp);
  fs.mkdirSync(output, { recursive: true });
  const toolsPathsFile = path.resolve(__dirname, '../outputs/video_tools/paths.json');
  const tools = config.VIDEO_FFMPEG && config.VIDEO_FFPROBE
    ? { ffmpeg: config.VIDEO_FFMPEG, ffprobe: config.VIDEO_FFPROBE }
    : (fs.existsSync(toolsPathsFile)
      ? JSON.parse(fs.readFileSync(toolsPathsFile, 'utf8').replace(/^\uFEFF/, ''))
      : { ffmpeg: 'ffmpeg', ffprobe: 'ffprobe' });
  for (const key of ['ffmpeg', 'ffprobe']) {
    const version = execFileSync(tools[key], ['-version'], { encoding: 'utf8', windowsHide: true }).split(/\r?\n/)[0];
    console.log(version);
  }
  const manifest = {};
  // VIDEO_MODEL=happywan → Alibaba HappyWan (480p, ses açık, tek çağrıda 2–45 sn). Varsayılan: MiniMax H3 Max.
  const model = (config.VIDEO_MODEL || 'minimax').trim().toLowerCase();
  if (!['minimax', 'happywan'].includes(model)) throw Error('unsupported_video_model');
  const happyResolution = config.VIDEO_HAPPYWAN_RESOLUTION || '480p';
  const happyRate = new Map([['480p', 5], ['720p', 10], ['1080p', 20]]).get(happyResolution);
  if (model === 'happywan') {
    if (!happyRate) throw Error('unsupported_happywan_resolution');
    for (const [type, endpoint, schemaName] of [
      ['generate', 'alibaba/happy-wan/image-to-video', 'HappyWanImageToVideoInput'],
      ['extend', 'alibaba/happy-wan/extend-video', 'HappyWanExtendVideoInput'],
    ]) {
      const get = async (url, authenticated = false) => {
        const r = await fetchImpl(url, { method: 'GET', redirect: 'error', signal: AbortSignal.timeout(25000),
          headers: authenticated ? { Authorization: 'Key ' + config.FAL_KEY } : {} });
        if (!r.ok) throw Error('read_only_metadata_failed_' + r.status);
        return r;
      };
      const schema = await (await get('https://fal.ai/api/openapi/queue/openapi.json?endpoint_id=' + encodeURIComponent(endpoint))).json();
      const pricing = await (await get('https://api.fal.ai/v1/models/pricing?endpoint_id=' + encodeURIComponent(endpoint), true)).json();
      const docs = await (await get('https://fal.ai/models/' + endpoint + '/llms.txt')).text();
      const price = pricing.prices?.find(p => p.endpoint_id === endpoint);
      if (!schema.components?.schemas?.[schemaName] || price?.currency !== 'USD') throw Error('unsupported_provider_contract');
      // Match the rate and resolution together in the provider's pricing paragraph.
      const pricingSection = docs.split('## Pricing')[1]?.split('## ')[0] || '';
      const rateLabel = '$' + (happyRate / 100).toFixed(2);
      const documentedTier = pricingSection.replaceAll('**', '').split(',').some(part =>
        part.includes(rateLabel) && part.includes(happyResolution));
      if (!documentedTier || !schema.components.schemas[schemaName].properties.resolution?.enum?.includes(happyResolution)) {
        throw Error('resolution_price_changed');
      }
      const now = Date.now();
      manifest[type] = { endpoint, schemaVerifiedAt: now, fallbackVerifiedAt: null,
        requiresReferenceImage: type === 'generate', imageParameter: type === 'generate' ? 'start_image_url' : undefined,
        fallbackControl: type === 'generate' ? { mode: 'request-disabled', verification: 'documented-request-headers',
          empiricalModelVerification: false, source: 'https://fal.ai/docs/api-reference/inference-api/queue/submit' } : undefined,
        fallbackVerification: 'Header is documented and sent; model-specific behavior has not been confirmed.',
        minSeconds: 2, maxSeconds: 45,
        maxInputSeconds: type === 'extend' ? 45 : undefined,
        maxInputBytes: type === 'extend' ? 50 * 1024 * 1024 : undefined,
        durationToleranceSeconds: type === 'generate' ? 0.75 : 0.5,
        // extend yalnız yeni parçayı döndürür → yerelde kaynakla birleştirilir (örtüşme yok).
        outputMode: type === 'generate' ? 'full' : 'continuation', overlapSeconds: 0,
        sourceParameter: type === 'extend' ? 'video_url' : undefined,
        durationParameter: 'duration', resultPath: 'video.url', schema: schema.components.schemas[schemaName],
        parameters: type === 'generate'
          ? { resolution: happyResolution, audio: true, aspect_ratio: 'adaptive', enable_safety_checker: true }
          : { resolution: happyResolution, audio: true, enable_safety_checker: true },
        // extend: yeni parça + kaynak video saniyesi faturalanır (outputSeconds); görsel/ses referansı ücretsiz.
        price: { bounded: true, currency: 'USD', basis: type === 'generate' ? 'addedSeconds' : 'outputSeconds',
          ceilingExtraSeconds: type === 'generate' ? 0.75 : 0.5,
          estimateMinorPerUnit: happyRate, ceilingMinorPerUnit: happyRate, pricedAt: now, expiresAt: now + 24 * 3600000,
          referencePricing: null, baseApiPriceUsd: price.unit_price, baseApiUnit: price.unit,
          source: 'https://fal.ai/models/' + endpoint + '/llms.txt' } };
      fs.writeFileSync(path.join(output, 'happywan-' + type + '.openapi.json'), JSON.stringify(schema, null, 2));
      fs.writeFileSync(path.join(output, 'happywan-' + type + '.pricing.json'), JSON.stringify({ retrievedAt: now, ...pricing }, null, 2));
      fs.writeFileSync(path.join(output, 'happywan-' + type + '.llms.txt'), docs);
    }
  }
  for (const [type, endpoint, schemaName] of model === 'happywan' ? [] : [
    ['generate', 'minimax/h3-max/image-to-video', 'H3MaxImageToVideoInput'],
    ['extend', 'minimax/h3-max/extend-video', 'H3MaxExtendVideoInput'],
  ]) {
    const get = async (url, authenticated = false) => {
      const r = await fetchImpl(url, { method: 'GET', redirect: 'error', signal: AbortSignal.timeout(25000),
        headers: authenticated ? { Authorization: 'Key ' + config.FAL_KEY } : {} });
      if (!r.ok) throw Error('read_only_metadata_failed_' + r.status);
      return r;
    };
    const schema = await (await get('https://fal.ai/api/openapi/queue/openapi.json?endpoint_id=' + encodeURIComponent(endpoint))).json();
    const pricing = await (await get('https://api.fal.ai/v1/models/pricing?endpoint_id=' + encodeURIComponent(endpoint), true)).json();
    const docs = await (await get('https://fal.ai/models/' + endpoint + '/llms.txt')).text();
    const price = pricing.prices?.find(p => p.endpoint_id === endpoint);
    if (!schema.components?.schemas?.[schemaName] || price?.currency !== 'USD' || price.unit !== 'seconds') throw Error('unsupported_provider_contract');
    // The base pricing API does not describe resolution/reference surcharges.
    // Record the verified 768p output rate separately, and do not invent a
    // bound for packed source-video reference tokens or model fallback.
    if (!docs.includes('$0.08') || !docs.toLowerCase().includes('768p')) throw Error('resolution_price_changed');
    const now = Date.now();
    manifest[type] = { endpoint, schemaVerifiedAt: now, fallbackVerifiedAt: null,
      requiresReferenceImage: type === 'generate',
      fallbackControl: type === 'generate' ? { mode: 'request-disabled', verification: 'documented-request-headers',
        empiricalModelVerification: false, source: 'https://fal.ai/docs/api-reference/inference-api/queue/submit' } : undefined,
      fallbackVerification: 'Header is documented and sent; model-specific behavior has not been confirmed.',
      minSeconds: type === 'generate' ? 0.92 : 0.71, maxSeconds: 15,
      maxInputSeconds: type === 'extend' ? 60 : undefined,
      maxInputBytes: type === 'extend' ? 50 * 1024 * 1024 : undefined,
      durationToleranceSeconds: type === 'generate' ? 0.75 : 1 / 24 + 0.01,
      outputMode: 'full', overlapSeconds: 0, sourceParameter: type === 'extend' ? 'video_url' : undefined,
      durationParameter: 'duration', resultPath: 'video.url', schema: schema.components.schemas[schemaName],
      parameters: type === 'generate'
        ? { resolution: '768P', prompt_expansion_mode: 'disabled', enable_safety_checker: true, sync_mode: false }
        : { resolution: '768P', enable_prompt_expansion: false, aspect_ratio: 'auto', output: 'extended', enable_safety_checker: true },
      price: { bounded: type === 'generate', currency: 'USD', basis: 'addedSeconds',
        ceilingExtraSeconds: type === 'generate' ? 0.75 : 0,
        estimateMinorPerUnit: 8, ceilingMinorPerUnit: 8, pricedAt: now, expiresAt: now + 24 * 3600000,
        referencePricing: type === 'extend' ? { allowanceTokens: 4096, minorPer1000Tokens: 2,
          bounded: false, reason: 'Source video token count depends on aspect ratio and frame packing; no reliable upper bound verified.' } : null,
        baseApiPriceUsd: price.unit_price,
        source: 'https://fal.ai/models/' + endpoint + '/llms.txt' } };
    fs.writeFileSync(path.join(output, type + '.openapi.json'), JSON.stringify(schema, null, 2));
    fs.writeFileSync(path.join(output, type + '.pricing.json'), JSON.stringify({ retrievedAt: now, ...pricing }, null, 2));
    fs.writeFileSync(path.join(output, type + '.llms.txt'), docs);
  }
  const manifestPath = config.VIDEO_FAL_MANIFEST
    ? path.resolve(__dirname, config.VIDEO_FAL_MANIFEST)
    : path.join(__dirname, 'video_fal_manifest.local.json');
  fs.mkdirSync(path.dirname(manifestPath), { recursive: true });
  fs.writeFileSync(manifestPath, JSON.stringify(manifest, null, 2));
  const localEnv = path.join(__dirname, '.env.video.local');
  // Do not replace an existing session identity, selected mode or local config.
  const existing = fs.existsSync(localEnv) ? dotenv.parse(fs.readFileSync(localEnv)) : {};
  const values = { VIDEO_PRODUCTION_ENABLED: 'true', VIDEO_PROVIDER: 'fake', VIDEO_EXTERNAL_NETWORK: 'false',
    VIDEO_SOURCE_TRANSPORT: 'inline', VIDEO_FAL_MANIFEST: manifestPath.replace(/\\/g, '/'),
    VIDEO_PRODUCTION_DIR: path.join(__dirname, 'data/video-production').replace(/\\/g, '/'),
    VIDEO_ACCESS_TOKENS: JSON.stringify({ local: randomBytes(32).toString('hex') }),
    VIDEO_FFMPEG: tools.ffmpeg.replace(/\\/g, '/'), VIDEO_FFPROBE: tools.ffprobe.replace(/\\/g, '/'), ...existing };
  fs.writeFileSync(localEnv, Object.entries(values).map(([k, v]) => `${k}=${v}`).join('\n') + '\n');
  const happy = model === 'happywan';
  const report = { generatedAt: Date.now(), provider: happy ? 'Alibaba HappyWan' : 'MiniMax H3 Max', resolution: happy ? happyResolution : '768P',
    defaultSeconds: 8, generateEndpoint: manifest.generate.endpoint, extendEndpoint: manifest.extend.endpoint,
    sourceTransport: 'user image for first video; accepted local video data URI for extend',
    toolsReady: true, schemasReady: true, outputRateUsdPerSecond: happy ? happyRate / 100 : 0.08,
    paidCalls: 0, initialImageSource: 'user-upload-required', firstGenerateReadyForApproval: false, readyForPaidSubmission: false,
    blockers: happy ? ['extend_model_fallback_unverified'] : ['extend_model_fallback_unverified', 'extend_reference_price_unbounded'],
    nextStep: 'Upload a user-created initial image before preparing the first video proposal. Image generation is not available; extend remains separately gated.' };
  fs.writeFileSync(path.join(output, 'readiness.json'), JSON.stringify(report, null, 2));
  console.log(JSON.stringify(report, null, 2));
  return report;
}
if (require.main === module) prepare().catch(e => { console.error('Video preparation failed: ' + (e.code || e.name)); process.exitCode = 1; });
module.exports = { prepare };
