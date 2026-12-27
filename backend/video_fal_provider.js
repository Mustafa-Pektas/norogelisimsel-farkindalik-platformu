'use strict';
const fs = require('node:fs');
const path = require('node:path');
const { createHash, randomUUID } = require('node:crypto');
function fallbackControlled(capability, type) {
  const trial = capability?.fallbackControl?.trial;
  const scopedExtend = type === 'extend' && Boolean(trial) && trial.endpoint === capability.endpoint &&
    /^[a-f0-9]{64}$/.test(trial.sourceHash || '') &&
    Number.isFinite(trial.sourceSeconds) && trial.sourceSeconds > 0 &&
    Number.isFinite(trial.requestedSeconds) && trial.requestedSeconds > 0 &&
    typeof trial.resolution === 'string' && trial.resolution.length > 0 &&
    Number.isSafeInteger(trial.ceilingMinor) && trial.ceilingMinor > 0;
  return Boolean(capability?.fallbackVerifiedAt) || ((type === 'generate' || scopedExtend) &&
    (capability?.price?.bounded === true || capability?.boundedPrice === true) &&
    capability?.fallbackControl?.mode === 'request-disabled' && capability.fallbackControl.verification === 'documented-request-headers');
}
function assertTrial(c, type, seconds, sourceHash, parameters, price, sourceSeconds) {
  if (type !== 'extend' || c.fallbackVerifiedAt) return;
  const trial = c.fallbackControl?.trial;
  if (!trial || trial.sourceHash !== sourceHash || trial.requestedSeconds !== seconds ||
      trial.resolution !== parameters.resolution || price.ceilingMinor > trial.ceilingMinor ||
      !Number.isSafeInteger(price.ceilingMinor) || price.ceilingMinor < 0 ||
      parameters[c.durationParameter || 'duration'] !== seconds ||
      (sourceSeconds !== undefined && sourceSeconds !== trial.sourceSeconds)) throw Error('extend_trial_scope_changed');
  // Check the actual bytes as well as the quote's source identifier.
  if (!parameters.video_url?.startsWith('data:video/mp4;base64,') ||
      createHash('sha256').update(Buffer.from(parameters.video_url.split(',')[1], 'base64')).digest('hex') !== trial.sourceHash) {
    throw Error('extend_trial_source_changed');
  }
}
// No model is selected by default. A server-owned capability must supply schema
// validation, a bounded fresh price and measured-media handling before use.
class FalVideoProvider {
  simulated = false;
  requiresReferenceImage = true;
  constructor({ enabled = false, key, billingKey, capabilities = {}, fetchImpl = fetch, ingest }) {
    if (!enabled || !key || typeof ingest !== 'function') throw Error('fal_network_disabled');
    this.key = key; this.capabilities = capabilities; this.fetch = fetchImpl; this.ingest = ingest;
    if (billingKey) this.readCharges = (requests, now) => readCharges(fetchImpl, billingKey, requests, now);
  }
  spec(type, seconds, source, prompt, referenceImage) {
    const c = this.capabilities[type];
    if (!c || !c.schemaVerifiedAt || !fallbackControlled(c, type) || !c.validate || !c.price ||
        !['full', 'continuation'].includes(c.outputMode) || !Number.isFinite(c.minSeconds) || !Number.isFinite(c.maxSeconds) ||
        (source && !Number.isFinite(c.maxInputSeconds)) || seconds < c.minSeconds || seconds > c.maxSeconds ||
        (source && source.seconds > c.maxInputSeconds)) throw Error('unverified_model_capability');
    const parameters = { ...c.parameters(seconds, source, referenceImage), prompt };
    c.validate(parameters);
    const price = c.price(seconds, parameters, source);
    assertTrial(c, type, seconds, source?.hash, parameters, price, source?.seconds);
    return { endpoint: c.endpoint, parameters, capabilityVersion: c.version, outputMode: c.outputMode,
      resultPath: c.resultPath || 'video.url',
      fallbackControl: c.fallbackControl || null,
      durationToleranceSeconds: c.durationToleranceSeconds,
      overlapSeconds: c.overlapSeconds || 0, price };
  }
  assertQuote(q) {
    const c = this.capabilities[q.type];
    if (!c || c.endpoint !== q.endpoint || !fallbackControlled(c, q.type) || c.version !== q.capabilityVersion) throw Error('unverified_model');
    c.validate(q.parameters);
    assertTrial(c, q.type, q.requestedSeconds, q.sourceHash, q.parameters, q);
    const imageField = c.imageParameter || 'image_url';
    if (q.type === 'generate' && (!q.referenceImageHash || !q.parameters[imageField]?.startsWith('data:image/'))) throw Error('reference_image_required');
  }
  async submit(q) {
    this.assertQuote(q);
    // Native fetch has no application POST retry. Redirects are forbidden too.
    const response = await this.fetch('https://queue.fal.run/' + q.endpoint, {
      method: 'POST', redirect: 'error', signal: AbortSignal.timeout(30000),
      headers: { Authorization: 'Key ' + this.key, 'Content-Type': 'application/json',
        'X-Fal-No-Retry': '1', 'x-app-fal-disable-fallback': 'true' }, body: JSON.stringify(q.parameters),
    });
    if (!response.ok) {
      let detail = '';
      try { detail = (await response.text()).slice(0, 240).replace(/\s+/g, ' '); } catch (_) { /* ignore */ }
      throw Object.assign(Error(`submission_unresolved_http_${response.status}`), { httpStatus: response.status, detail });
    }
    const r = await response.json();
    if (!r.request_id || !r.status_url || !r.response_url) throw Error('submission_unresolved_missing_ticket');
    return { requestId: r.request_id, statusUrl: r.status_url, resultUrl: r.response_url };
  }
  async get(url) {
    const u = new URL(url);
    if (u.origin !== 'https://queue.fal.run' || u.username || u.password) throw Error('invalid_queue_url');
    const r = await this.fetch(u, { redirect: 'error', signal: AbortSignal.timeout(30000),
      headers: { Authorization: 'Key ' + this.key } });
    if (!r.ok) throw Error('queue_read_failed');
    return r.json();
  }
  async result(ticket, quote) {
    const status = await this.get(ticket.statusUrl);
    if (['FAILED', 'ERROR', 'CANCELLED'].includes(status.status)) {
      return { providerFailed: true, technical: { passed: false }, findings: ['Sağlayıcı video üretimini tamamlayamadı.'] };
    }
    if (status.status !== 'COMPLETED') return null;
    if (status.error || status.error_type) return { providerFailed: true, technical: { passed: false }, findings: ['Sağlayıcı video üretimini tamamlayamadı.'] };
    const raw = await this.get(ticket.resultUrl);
    // Result interpretation follows the approved output contract even after
    // a manifest refresh; a changed endpoint config cannot reinterpret footage.
    const c = this.capabilities[quote.type];
    if (!quote.resultPath && (!c || c.version !== quote.capabilityVersion)) throw Error('result_capability_changed');
    const mediaUrl = quote.resultPath
      ? quote.resultPath.split('.').reduce((value, field) => value?.[field], raw) : c.mediaUrl(raw);
    return this.ingest(mediaUrl, quote);
  }
}

async function readCharges(fetchImpl, billingKey, requests, now) {
  const url = new URL('https://api.fal.ai/v1/models/billing-events');
  url.searchParams.set('start', new Date(Math.min(...requests.map(request => request.submittedAt)) - 60000).toISOString());
  url.searchParams.set('end', new Date(now + 60000).toISOString());
  url.searchParams.set('limit', '500');
  const endpoints = new Map();
  for (const { requestId, endpoint } of requests) {
    endpoints.set(requestId, endpoint);
    url.searchParams.append('request_id', requestId);
  }
  const response = await fetchImpl(url, { redirect: 'error', signal: AbortSignal.timeout(15000),
    headers: { Authorization: 'Key ' + billingKey } });
  if (!response.ok) throw Error('fal_billing_read_failed');
  const data = await response.json();
  if (!Array.isArray(data.billing_events) || data.has_more || data.next_cursor) throw Error('fal_billing_incomplete');
  const charges = new Map();
  for (const event of data.billing_events) {
    if (endpoints.get(event.request_id) !== event.endpoint_id || !endpoints.has(event.request_id)) continue;
    const amount = event.cost_estimate_nano_usd;
    if (!Number.isSafeInteger(amount) || amount < 0) throw Error('fal_billing_amount_invalid');
    const total = (charges.get(event.request_id) || 0) + amount;
    if (!Number.isSafeInteger(total)) throw Error('fal_billing_amount_invalid');
    charges.set(event.request_id, total);
  }
  return charges;
}

async function downloadMedia(url, directory, operationId, fetchImpl = fetch) {
  const u = new URL(url);
  // Prevent a model result from turning the server into an arbitrary URL reader.
  if (u.protocol !== 'https:' || u.username || u.password ||
      !(u.hostname === 'fal.media' || u.hostname.endsWith('.fal.media'))) throw Error('untrusted_media_host');
  const response = await fetchImpl(u, { redirect: 'error', signal: AbortSignal.timeout(120000) });
  if (!response.ok || !response.body) throw Error('download_failed');
  fs.mkdirSync(directory, { recursive: true });
  const final = path.join(directory, operationId + '.mp4');
  const temporary = final + '.' + randomUUID() + '.partial';
  const fd = fs.openSync(temporary, 'w'); let bytes = 0;
  const hash = createHash('sha256');
  let closed = false;
  try {
    for await (const chunk of response.body) {
      bytes += chunk.length;
      if (bytes > 1024 * 1024 * 1024) throw Error('media_too_large');
      fs.writeSync(fd, chunk); hash.update(chunk);
    }
    fs.closeSync(fd); closed = true;
    fs.renameSync(temporary, final);
  } catch (err) {
    if (!closed) { try { fs.closeSync(fd); } catch (_) { /* ignore */ } }
    try { fs.rmSync(temporary, { force: true }); } catch (_) { /* ignore */ }
    throw err;
  }
  return { mediaPath: final, hash: hash.digest('hex'), bytes };
}
module.exports = { FalVideoProvider, downloadMedia, fallbackControlled };
