'use strict';
const fs = require('node:fs');
const path = require('node:path');
const { createHmac } = require('node:crypto');
const { FalVideoProvider, downloadMedia, fallbackControlled } = require('./video_fal_provider');
const { inspectMedia, inspectGuidedAudio, assembleContinuation } = require('./video_media');

// Manifest is a server administrator's configuration, never a request body.
// No real model/schema/price is assumed by the application.
function validate(value, schema) {
  if (schema?.anyOf) {
    if (!schema.anyOf.some(branch => { try { validate(value, branch); return true; } catch (_) { return false; } })) {
      throw Error('invalid_model_parameter');
    }
    return;
  }
  if (!schema || !schema.type) throw Error('model_schema_required');
  const types = { string: x => typeof x === 'string', number: Number.isFinite,
    integer: Number.isSafeInteger, boolean: x => typeof x === 'boolean',
    object: x => x && typeof x === 'object' && !Array.isArray(x), array: Array.isArray, null: x => x === null };
  if (!types[schema.type]?.(value)) throw Error('invalid_model_parameter');
  if (schema.enum && !schema.enum.includes(value)) throw Error('invalid_model_enum');
  if (schema.type === 'object') {
    for (const key of schema.required || []) if (!(key in value)) throw Error('missing_model_parameter');
    for (const [key, item] of Object.entries(value)) {
      if (!schema.properties?.[key]) throw Error('unsupported_model_parameter');
      validate(item, schema.properties[key]);
    }
  }
  if (schema.type === 'array') for (const item of value) validate(item, schema.items);
  if (schema.type === 'array' && ((schema.maxItems !== undefined && value.length > schema.maxItems) ||
      (schema.minItems !== undefined && value.length < schema.minItems))) throw Error('model_array_bounds');
  if (schema.type === 'string' && ((schema.minLength !== undefined && value.length < schema.minLength) ||
      (schema.maxLength !== undefined && value.length > schema.maxLength) ||
      (schema.pattern && !new RegExp(schema.pattern).test(value)))) throw Error('model_string_bounds');
  if (typeof value === 'number' && ((schema.minimum !== undefined && value < schema.minimum) ||
      (schema.maximum !== undefined && value > schema.maximum))) throw Error('model_parameter_bounds');
}
function readiness(manifest) {
  return Object.fromEntries(Object.entries(manifest).map(([type, m]) => [type, {
    endpoint: m.endpoint, schemaVerified: Boolean(m.schemaVerifiedAt),
    priceBounded: m.price?.bounded === true && m.price.expiresAt > Date.now(),
    fallbackVerified: Boolean(m.fallbackVerifiedAt),
    fallbackControl: m.fallbackControl || null,
    blockers: [!m.schemaVerifiedAt && 'schema_unverified', !fallbackControlled(m, type) && 'model_fallback_unverified',
      !m.price?.bounded && 'reference_price_unbounded',
      !(m.price?.expiresAt > Date.now()) && 'price_expired'].filter(Boolean),
  }]));
}
function runtime(env, directory, findSource, { fetchImpl = fetch } = {}) {
  if (!env.VIDEO_PROVIDER || env.VIDEO_PROVIDER === 'fake') {
    return env.VIDEO_FAL_MANIFEST ? { readiness: readiness(JSON.parse(fs.readFileSync(env.VIDEO_FAL_MANIFEST, 'utf8'))) } : {};
  }
  const inlineSource = env.VIDEO_SOURCE_TRANSPORT === 'inline';
  if (env.VIDEO_PROVIDER !== 'fal' || env.VIDEO_EXTERNAL_NETWORK !== 'true' || !env.VIDEO_FAL_MANIFEST ||
      (!inlineSource && (!env.VIDEO_PUBLIC_BASE_URL || (env.VIDEO_MEDIA_SIGNING_KEY || '').length < 32))) throw Error('fal_network_disabled');
  if (!env.VIDEO_FFMPEG || !env.VIDEO_FFPROBE || !fs.existsSync(env.VIDEO_FFMPEG) || !fs.existsSync(env.VIDEO_FFPROBE)) {
    throw Error('media_tools_required_before_live_generation');
  }
  const base = inlineSource ? null : new URL(env.VIDEO_PUBLIC_BASE_URL);
  if (base && (base.protocol !== 'https:' || base.username || base.password || base.search || base.hash)) throw Error('https_media_origin_required');
  const manifest = JSON.parse(fs.readFileSync(env.VIDEO_FAL_MANIFEST, 'utf8'));
  const mediaDir = path.join(directory, 'media');
  const sign = (id, expires) => createHmac('sha256', env.VIDEO_MEDIA_SIGNING_KEY).update(id + ':' + expires).digest('hex');
  const sourceUrl = source => {
    if (inlineSource) {
      const stat = fs.statSync(source.mediaPath);
      if (stat.size > 50 * 1024 * 1024) throw Error('model_input_media_too_large');
      const bytes = fs.readFileSync(source.mediaPath);
      if (require('node:crypto').createHash('sha256').update(bytes).digest('hex') !== source.hash) throw Error('source_content_changed');
      return 'data:video/mp4;base64,' + bytes.toString('base64');
    }
    const expires = Date.now() + 3600000;
    return new URL(`/api/video-production/source/${source.operationId}?expires=${expires}&signature=${sign(source.operationId, expires)}`, base).href;
  };
  const capabilities = {};
  for (const type of ['generate', 'extend']) {
    const m = manifest[type];
    if (!m) continue;
    if (!/^[a-zA-Z0-9_-]+\/[a-zA-Z0-9_/-]+$/.test(m.endpoint || '') || !m.schemaVerifiedAt ||
        !m.price || m.price.currency !== 'USD' ||
        !['addedSeconds', 'outputSeconds', 'request'].includes(m.price.basis)) throw Error('unverified_manifest');
    capabilities[type] = { ...m, boundedPrice: m.price.bounded,
      version: require('node:crypto').createHash('sha256').update(JSON.stringify(m))
        .update(env.VIDEO_FAL_ACCOUNT_ID ? createHmac('sha256', env.FAL_KEY || '').update(env.VIDEO_FAL_ACCOUNT_ID).digest('hex') : '').digest('hex'),
      validate: params => validate(params, m.schema),
      parameters: (seconds, source, referenceImage) => {
        let image;
        if (type === 'generate') {
          if (!referenceImage?.mediaPath || !['user-upload', 'gemini-generated', 'openai-generated', 'fal-generated', 'last-frame-extracted'].includes(referenceImage.origin)) throw Error('reference_image_required');
          const bytes = fs.readFileSync(referenceImage.mediaPath);
          if (require('node:crypto').createHash('sha256').update(bytes).digest('hex') !== referenceImage.hash) throw Error('reference_image_changed');
          image = 'data:' + referenceImage.mimeType + ';base64,' + bytes.toString('base64');
        }
        // Görsel alan adı modele göre değişir (MiniMax: image_url, HappyWan: start_image_url).
        return { ...m.parameters, [m.durationParameter]: seconds,
          ...(source ? { [m.sourceParameter]: sourceUrl(source) } : {}),
          ...(image ? { [m.imageParameter || 'image_url']: image } : {}) };
      },
      price: (seconds, params, source) => {
        if (!m.price.bounded) throw Error('reliable_price_required');
        const units = m.price.basis === 'request' ? 1 : seconds + (m.price.basis === 'outputSeconds' ? source?.seconds || 0 : 0);
        return { estimateMinor: Math.ceil(units * m.price.estimateMinorPerUnit),
          ceilingMinor: Math.ceil((units + (m.price.ceilingExtraSeconds || 0)) * m.price.ceilingMinorPerUnit), currency: 'USD',
          pricedAt: m.price.pricedAt, expiresAt: m.price.expiresAt };
      },
      mediaUrl: raw => m.resultPath.split('.').reduce((v, key) => v?.[key], raw),
    };
  }
  const provider = new FalVideoProvider({ enabled: true, key: env.FAL_KEY,
    billingKey: env.VIDEO_FAL_BILLING_KEY?.trim(), capabilities, fetchImpl,
    ingest: async (url, q) => {
      const downloaded = await downloadMedia(url, mediaDir, q.id, fetchImpl);
      let mediaPath = downloaded.mediaPath;
      let technical;
      try {
        if (q.type === 'extend' && q.outputMode === 'continuation') {
          const source = findSource(q.sourceVersion);
          if (!source || source.hash !== q.sourceHash) throw Error('source_changed');
          const assembledPath = path.join(mediaDir, q.id + '-assembled.mp4');
          await assembleContinuation(source.mediaPath, downloaded.mediaPath, assembledPath, q.overlapSeconds,
            { ffmpeg: env.VIDEO_FFMPEG, ffprobe: env.VIDEO_FFPROBE });
          mediaPath = assembledPath;
        } else if (q.type === 'generate' && q.context?.guided?.continuationOf?.mediaPath) {
          const parent = q.context.guided.continuationOf;
          if (!fs.existsSync(parent.mediaPath) ||
              require('node:crypto').createHash('sha256').update(fs.readFileSync(parent.mediaPath)).digest('hex') !== parent.hash) {
            throw Error('source_changed');
          }
          const stitchedPath = path.join(mediaDir, q.id + '-stitched.mp4');
          await assembleContinuation(parent.mediaPath, downloaded.mediaPath, stitchedPath, 0,
            { ffmpeg: env.VIDEO_FFMPEG, ffprobe: env.VIDEO_FFPROBE, seamlessJoin: true });
          mediaPath = stitchedPath;
        }
        technical = await inspectMedia(mediaPath, { ffmpeg: env.VIDEO_FFMPEG, ffprobe: env.VIDEO_FFPROBE });
      } catch (_) {
        technical = { passed: false, decodable: false,
          findings: ['Video çözümlenemedi veya devam parçası birleştirilemedi. Son kabul edilmiş video korundu.'] };
      }
      const guidedPlan = q.context?.guided?.plan;
      const activeCues = !Array.isArray(guidedPlan?.cues) ? [] : (
        Array.isArray(guidedPlan.segments) && guidedPlan.segments.length > 1 && !q.context?.guided?.continuationOf
          ? guidedPlan.cues.filter(c => c.observeUntil <= guidedPlan.segments[0].endS)
          : guidedPlan.cues
      );
      const audioEvidence = guidedPlan && technical.audioChannels > 0
        ? await inspectGuidedAudio(mediaPath, activeCues, { ffmpeg: env.VIDEO_FFMPEG,
          python: env.VIDEO_ASR_PYTHON, model: env.VIDEO_ASR_MODEL }) : null;
      return { mediaPath, hash: require('node:crypto').createHash('sha256').update(fs.readFileSync(mediaPath)).digest('hex'),
        integrityHash: require('node:crypto').createHash('sha256').update(fs.readFileSync(mediaPath).toString('base64')).digest('hex'),
        technical: { ...technical, uniqueSeconds: technical.durationSeconds },
        findings: technical.findings, simulated: false, audioEvidence };
    } });
  if (env.VIDEO_FAL_ACCOUNT_ID) {
    provider.accountRef = createHmac('sha256', env.FAL_KEY).update('video-account:' + env.VIDEO_FAL_ACCOUNT_ID).digest('hex');
  }
  return { provider, sourceUrl, sign: inlineSource ? undefined : sign, mediaDir,
    readiness: readiness(manifest) };
}
module.exports = { runtime, validate, readiness };
