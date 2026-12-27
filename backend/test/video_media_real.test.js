const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const os = require('node:os');
const { createHash } = require('node:crypto');
const { promisify } = require('node:util');
const run = promisify(require('node:child_process').execFile);
const { inspectMedia, assembleContinuation } = require('../video_media');
const { runtime } = require('../video_runtime');
const { VideoProduction } = require('../video_production');

let tools;
try {
  tools = process.env.VIDEO_FFMPEG && process.env.VIDEO_FFPROBE
    ? { ffmpeg: process.env.VIDEO_FFMPEG, ffprobe: process.env.VIDEO_FFPROBE }
    : JSON.parse(fs.readFileSync(path.resolve(__dirname, '../../outputs/video_tools/paths.json'), 'utf8').replace(/^\uFEFF/, ''));
} catch (_) { /* Other developer/CI machines can explicitly supply tool paths. */ }
const available = tools && fs.existsSync(tools.ffmpeg) && fs.existsSync(tools.ffprobe);

test('real media: decode, freeze, corrupt file, overlap/audio assembly and approved HTTP adapter workflow',
  { skip: !available && 'Set VIDEO_FFMPEG and VIDEO_FFPROBE for real local media checks.' }, async t => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'video-real-media-'));
  const output = path.resolve(__dirname, '../../outputs/video_live_setup_' + new Date().toISOString().slice(0, 10).replace(/-/g, ''));
  fs.mkdirSync(output, { recursive: true });
  const full = path.join(dir, 'full.mp4'); const source = path.join(dir, 'source.mp4');
  const continuation = path.join(dir, 'continuation.mp4'); const assembled = path.join(dir, 'assembled.mp4');
  const frozen = path.join(dir, 'frozen.mp4'); const corrupt = path.join(dir, 'corrupt.mp4');
  const initialImage = path.join(dir, 'initial.png');
  const ff = args => run(tools.ffmpeg, ['-nostdin', '-hide_banner', '-loglevel', 'error', '-y', ...args], { timeout: 60000 });
  await ff(['-f', 'lavfi', '-i', 'testsrc2=size=160x96:rate=24:duration=16',
    '-f', 'lavfi', '-i', 'sine=frequency=440:sample_rate=48000:duration=16',
    '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-c:a', 'aac', full]);
  await ff(['-i', full, '-t', '8', '-c:v', 'libx264', '-c:a', 'aac', source]);
  await ff(['-i', source, '-frames:v', '1', initialImage]);
  await ff(['-ss', '6.375', '-i', full, '-t', '9.625', '-c:v', 'libx264', '-c:a', 'aac', continuation]);
  await ff(['-f', 'lavfi', '-i', 'color=black:size=160x96:rate=24:duration=4', '-c:v', 'libx264', frozen]);
  fs.writeFileSync(corrupt, 'not a video');
  const sourceCheck = await inspectMedia(source, tools);
  assert.equal(sourceCheck.decodable, true); assert.equal(sourceCheck.freezeDetected, false);
  assert.equal(sourceCheck.audioChannels, 1); assert.ok(Math.abs(sourceCheck.durationSeconds - 8) < 0.1);
  assert.equal((await inspectMedia(frozen, tools)).freezeDetected, true);
  await assert.rejects(inspectMedia(corrupt, tools));
  await assert.rejects(assembleContinuation(source, frozen, path.join(dir, 'bad-assembly.mp4'), 0, tools), /audio_track_discontinuity/);
  await assembleContinuation(source, continuation, assembled, 1.625, tools);
  const assemblyCheck = await inspectMedia(assembled, tools);
  assert.ok(Math.abs(assemblyCheck.durationSeconds - 16) < 0.15);
  assert.equal(assemblyCheck.audioChannels, sourceCheck.audioChannels);

  const schema = { type: 'object', required: ['prompt', 'duration'], properties: { prompt: { type: 'string', minLength: 1 },
    duration: { type: 'number', minimum: 1, maximum: 10 }, video_url: { type: 'string' }, image_url: { type: 'string' } } };
  const base = { schemaVerifiedAt: Date.now(), fallbackVerifiedAt: Date.now(),
    minSeconds: 1, maxSeconds: 10, maxInputSeconds: 60, outputMode: 'full', durationParameter: 'duration',
    sourceParameter: 'video_url', parameters: {}, schema, resultPath: 'video.url',
    // Test-only rate and fallback confirmation. Does not authorize live profile.
    price: { bounded: true, currency: 'USD', basis: 'addedSeconds', estimateMinorPerUnit: 1,
      ceilingMinorPerUnit: 1, pricedAt: Date.now(), expiresAt: Date.now() + 900000 } };
  const manifest = path.join(dir, 'controlled-manifest.json');
  fs.writeFileSync(manifest, JSON.stringify({ generate: { ...base, endpoint: 'controlled/first' }, extend: { ...base, endpoint: 'controlled/extend' } }));
  const service = new VideoProduction({ directory: dir }); t.after(() => service.close());
  let submits = 0; let latestType; const requestBodies = [];
  const fetchImpl = async (url, options = {}) => {
    const address = String(url);
    if (options.method === 'POST') {
      assert.equal(new URL(address).host, 'queue.fal.run');
      assert.equal(options.headers['X-Fal-No-Retry'], '1');
      assert.equal(options.headers['x-app-fal-disable-fallback'], 'true');
      const body = JSON.parse(options.body); requestBodies.push(body); submits++;
      if (submits === 1) {
        assert.ok(body.image_url.startsWith('data:image/png;base64,'));
        assert.deepEqual(Buffer.from(body.image_url.split(',')[1], 'base64'), fs.readFileSync(initialImage));
      }
      latestType = submits === 1 ? 'first' : 'extend';
      if (submits === 2) {
        assert.ok(body.video_url.startsWith('data:video/mp4;base64,'));
        assert.deepEqual(Buffer.from(body.video_url.split(',')[1], 'base64'), fs.readFileSync(source));
      }
      return Response.json({ request_id: 'controlled-' + submits,
        status_url: 'https://queue.fal.run/controlled/' + latestType + '/status',
        response_url: 'https://queue.fal.run/controlled/' + latestType + '/result' });
    }
    if (address.endsWith('/status')) return Response.json({ status: 'COMPLETED' });
    if (address.endsWith('/result')) return Response.json({ video: { url: 'https://controlled.fal.media/' + latestType + '.mp4' } });
    if (address.startsWith('https://controlled.fal.media/')) return new Response(fs.readFileSync(latestType === 'first' ? source : full));
    throw Error('Unexpected external call; no actual network allowed');
  };
  service.provider = runtime({ VIDEO_PROVIDER: 'fal', VIDEO_EXTERNAL_NETWORK: 'true', FAL_KEY: 'controlled-test-key',
    VIDEO_FAL_MANIFEST: manifest, VIDEO_SOURCE_TRANSPORT: 'inline', VIDEO_FFMPEG: tools.ffmpeg, VIDEO_FFPROBE: tools.ffprobe },
  dir, id => service.findSource(id), { fetchImpl }).provider;
  const p = service.create('local', { context: { scenarioId: 'media-test', planId: 'media-plan', behaviorId: 'test',
    cardVersion: 'test', ageGroup: 'synthetic test chart', characters: 'test pattern', environment: 'test chart' },
    events: [0, 1].map(i => ({ id: 'e' + i, sceneId: 's' + i, clipId: 'c' + i, action: 'Controlled event ' + i, productionPrompt: 'Synthetic test pattern' })),
    budgetMinor: 100, maxAttempts: 2 });
  assert.throws(() => service.quote('local', p.id), /reference_image_required/);
  await service.setReferenceImage('local', p.id, fs.readFileSync(initialImage), tools);
  assert.equal(service.project(p.id, 'local').referenceImage.origin, 'user-upload');
  await assert.rejects(service.setReferenceImage('local', p.id, Buffer.from('<svg></svg>'), tools), /reference_image_format_invalid/);
  const oldImageQuote = service.quote('local', p.id, { seconds: 8 });
  service.approve('local', oldImageQuote.id, oldImageQuote.fingerprint);
  const replacement = path.join(dir, 'replacement.png');
  await ff(['-f', 'lavfi', '-i', 'color=blue:size=160x96', '-frames:v', '1', replacement]);
  await service.setReferenceImage('local', p.id, fs.readFileSync(replacement), tools);
  await assert.rejects(service.submit('local', oldImageQuote.id), /single_use/);
  assert.equal(service.operation(oldImageQuote.id, 'local').data.reason, 'reference_image_changed');
  assert.equal(service.project(p.id, 'local').attempts, 0); assert.equal(submits, 0);
  await service.setReferenceImage('local', p.id, fs.readFileSync(initialImage), tools);
  for (let i = 0; i < 2; i++) {
    const q = service.quote('local', p.id, { seconds: 8 });
    assert.equal(q.type, i ? 'extend' : 'generate');
    await assert.rejects(service.submit('local', q.id), /single_use/);
    assert.equal(submits, i);
    service.approve('local', q.id, q.fingerprint); await service.submit('local', q.id);
    const op = await service.poll('local', q.id);
    assert.equal(op.state, 'REVIEW_REQUIRED'); assert.equal(op.data.inspection.technicalPassed, true);
    assert.throws(() => service.quote('local', p.id), /pending_operation/);
    service.review('local', q.id, { accept: true, inspectionId: op.data.inspection.id,
      note: 'Controlled test pattern, no real behavior or GPU inference.', confidence: 0.95,
      behaviorMatches: true, orderMatches: true, charactersMatch: true, environmentMatches: true, audioRelationMatches: true,
      technicalReview: { noRepetition: true, continuousTimeline: true, transitionMatches: true, sourcePreserved: true },
      observed: { positions: { chart: 'fixed' }, continuity: 'same chart', completedEvents: Array.from({ length: i + 1 }, (_, j) => 'e' + j) },
      timestamps: Array.from({ length: i + 1 }, (_, j) => ({ eventId: 'e' + j, start: j * 8, end: j * 8 + 1, finding: 'Controlled chart' })),
      ...(i ? { transitionEvidence: { start: 7, end: 9, finding: 'Controlled chart transition' } } : {}),
    });
    if (i === 0) {
      const accepted = service.project(p.id, 'local').accepted;
      const bytes = fs.readFileSync(accepted.mediaPath);
      fs.appendFileSync(accepted.mediaPath, 'changed');
      assert.throws(() => service.quote('local', p.id), /source_content_changed/);
      fs.writeFileSync(accepted.mediaPath, bytes);
      const blockedManifest = path.join(dir, 'unbounded-manifest.json');
      fs.writeFileSync(blockedManifest, JSON.stringify({ extend: { ...base, endpoint: 'controlled/extend',
        price: { ...base.price, bounded: false } } }));
      const blocked = runtime({ VIDEO_PROVIDER: 'fal', VIDEO_EXTERNAL_NETWORK: 'true', FAL_KEY: 'controlled-test-key',
        VIDEO_FAL_MANIFEST: blockedManifest, VIDEO_SOURCE_TRANSPORT: 'inline', VIDEO_FFMPEG: tools.ffmpeg, VIDEO_FFPROBE: tools.ffprobe },
      dir, () => accepted, { fetchImpl });
      assert.throws(() => blocked.provider.spec('extend', 8, accepted, 'Next action'), /reliable_price_required/);
      assert.equal(blocked.readiness.extend.priceBounded, false);
      assert.equal(submits, 1);
    }
  }
  assert.equal(submits, 2);
  await assert.rejects(service.setReferenceImage('local', p.id, fs.readFileSync(initialImage), tools), /reference_image_locked/);
  assert.ok(requestBodies.every((body, i) => i === 0 ? body.image_url && !body.video_url : body.video_url && !body.image_url));
  const { createApp } = require('../server');
  const token = 'controlled-image-upload-token-for-test';
  const app = createApp({ env: { VIDEO_PRODUCTION_ENABLED: 'true', VIDEO_PRODUCTION_DIR: path.join(dir, 'http'),
    VIDEO_ACCESS_TOKENS: JSON.stringify({ local: token }), VIDEO_FFMPEG: tools.ffmpeg, VIDEO_FFPROBE: tools.ffprobe } });
  const server = app.listen(0, '127.0.0.1'); await new Promise(r => server.once('listening', r));
  try {
    const api = `http://127.0.0.1:${server.address().port}/api/video-production`;
    const headers = { Authorization: 'Bearer ' + token, 'Content-Type': 'application/json' };
    const created = await (await fetch(api + '/projects', { method: 'POST', headers,
      body: JSON.stringify({ context: p.context, events: p.events, budgetMinor: 0, maxAttempts: 1 }) })).json();
    const blocked = await fetch(`${api}/projects/${created.id}/quotes`, { method: 'POST', headers, body: '{}' });
    assert.equal(blocked.status, 409); assert.equal((await blocked.json()).code, 'reference_image_required');
    const upload = () => { const form = new FormData(); form.append('image', new Blob([fs.readFileSync(initialImage)], { type: 'image/png' }), 'initial.png'); return form; };
    const denied = await fetch(`${api}/projects/${created.id}/reference-image`, { method: 'POST', body: upload() });
    assert.equal(denied.status, 401);
    const uploaded = await fetch(`${api}/projects/${created.id}/reference-image`, {
      method: 'POST', headers: { Authorization: 'Bearer ' + token }, body: upload() });
    assert.equal(uploaded.status, 200);
    const stored = await uploaded.json(); assert.equal(stored.referenceImage.origin, 'user-upload');
    const proposed = await (await fetch(`${api}/projects/${created.id}/quotes`, { method: 'POST', headers, body: '{}' })).json();
    assert.equal(proposed.referenceImageHash, stored.referenceImage.hash);
    assert.equal(proposed.state, 'AWAITING_APPROVAL');
  } finally { await new Promise(r => server.close(r)); app.locals.videoProduction.close(); }
  fs.writeFileSync(path.join(output, 'local-media-evidence.json'), JSON.stringify({
    actualLocalFfmpeg: true, actualProviderCalls: 0, controlledQueuePosts: submits,
    source: sourceCheck, assembled: assemblyCheck,
    acceptedSeconds: service.project(p.id, 'local').accepted.seconds,
    frozenFileRejected: true, corruptFileRejected: true, audioMismatchRejected: true,
    initialImageRequired: true, userImageUploadHttpVerified: true, changedImageRevokesApproval: true,
    sourceSha256: createHash('sha256').update(fs.readFileSync(source)).digest('hex'),
    behaviorValidation: 'Controlled test chart only; no clinical or GPU acceptance.' }, null, 2));
});
