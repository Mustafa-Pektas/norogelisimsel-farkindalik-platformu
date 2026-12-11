'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { execFileSync } = require('node:child_process');
const express = require('express');
const { compilePlan } = require('../guided_video');
const { FakeVideoProvider, installVideoProduction } = require('../video_production');
const { inspectGuidedAudio, extractLastFrame } = require('../video_media');
const { inspectCandidate } = require('../video_inspection');
const { validateManifestInputs } = require('../check_video_live');

const request = { requestVersion: '3.0', behaviors: ['D01', 'D02'].map(behaviorId => ({ behaviorId, cardVersion: '0.2' })),
  ageGroup: { contractVersion: '1.0', id: '24_36' }, sceneContext: 'The child plays with blocks and mother gives two separate cues.' };
const plan = { duration: 32, characters: 'Child on left and mother on right.', environment: 'Quiet room and three cubes.',
  opening: 'Child looks down and both are seated with hands resting.',
  cues: [{ behaviorId: 'D01', start: 3, end: 4, observeUntil: 14, target: 'mother', action: '', dialogue: 'Deniz', response: 'orient' },
    { behaviorId: 'D02', start: 16, end: 17, observeUntil: 27, target: 'navy cube', action: '', dialogue: 'Bak', response: 'remain' }],
};

test('long plan keeps the opening separate and rejects missing or overlapping observation', () => {
  const compiled = compilePlan(plan, request, 32);
  assert.doesNotMatch(compiled.imagePrompt, /Deniz|Bak|16–32/);
  assert.match(compiled.videoPrompt, /16–17 s:.*"Bak"/);
  const invalid = structuredClone(plan);
  invalid.cues[1].start = 12;
  assert.throws(() => compilePlan(invalid, request, null), /guided_cue_invalid/);
  assert.throws(() => compilePlan(plan, request, 31), /guided_duration_invalid/);
  const expanded = { ...request, behaviors: [...request.behaviors, { behaviorId: 'D03', cardVersion: '0.2' }] };
  assert.throws(() => compilePlan(plan, expanded, null), /guided_plan_invalid/);
  const callingTwice = structuredClone(plan);
  callingTwice.cues[0].action = 'Mother says the name again and waves.';
  assert.throws(() => compilePlan(callingTwice, request, null), /guided_cue_invalid/);
  assert.throws(() => compilePlan({ ...plan, beats: [{ visual: 'Mother calls again.' }] }, request, null), /guided_plan_invalid/);
});

function localTools() {
  try {
    const tools = process.env.VIDEO_FFMPEG && process.env.VIDEO_FFPROBE
      ? { ffmpeg: process.env.VIDEO_FFMPEG, ffprobe: process.env.VIDEO_FFPROBE }
      : JSON.parse(fs.readFileSync(path.join(__dirname, '../../outputs/video_tools/paths.json'), 'utf8').replace(/^\uFEFF/, ''));
    if (fs.existsSync(tools.ffmpeg) && fs.existsSync(tools.ffprobe)) return tools;
  } catch (_) { /* Optional local tools for the controlled real-media test. */ }
}

const tools = localTools();
test('guided HTTP path uses the generated image and one long quote, then enforces shared remaining budget', { skip: !tools }, async t => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'guided-video-'));
  const frame = path.join(dir, 'frame.png');
  const movie = path.join(dir, 'output.mp4');
  const ff = (...args) => execFileSync(tools.ffmpeg, ['-nostdin', '-v', 'error', '-y', ...args], { windowsHide: true });
  ff('-f', 'lavfi', '-i', 'testsrc2=s=320x180:r=24:d=32', '-f', 'lavfi', '-i', 'sine=frequency=440:sample_rate=48000',
    '-c:v', 'libx264', '-preset', 'ultrafast', '-c:a', 'aac', '-t', '32', movie);
  const silentMovie = path.join(dir, 'silent.mp4');
  ff('-i', movie, '-f', 'lavfi', '-i', 'anullsrc=r=48000', '-map', '0:v:0', '-map', '1:a:0', '-c:v', 'copy', '-c:a', 'aac', '-shortest', silentMovie);
  assert.equal((await inspectGuidedAudio(silentMovie, plan.cues, tools)).silent, true);
  ff('-i', movie, '-frames:v', '1', frame);
  const app = express(); app.use(express.json());
  const manifest = path.join(dir, 'manifest.json');
  const now = Date.now();
  fs.writeFileSync(manifest, JSON.stringify({ generate: {
    endpoint: 'alibaba/happy-wan/image-to-video', schemaVerifiedAt: now, fallbackVerifiedAt: now,
    outputMode: 'full', imageParameter: 'start_image_url', minSeconds: 2, maxSeconds: 45,
    durationParameter: 'duration', resultPath: 'video.url', parameters: {},
    schema: { type: 'object', required: ['duration', 'prompt', 'start_image_url'], properties: {
      duration: { type: 'integer', minimum: 2, maximum: 45 }, prompt: { type: 'string' }, start_image_url: { type: 'string' },
    } }, price: { bounded: true, currency: 'USD', basis: 'addedSeconds', estimateMinorPerUnit: 5,
      ceilingMinorPerUnit: 5, pricedAt: now, expiresAt: now + 180000 },
  } }));
  const configured = JSON.parse(fs.readFileSync(manifest, 'utf8'));
  assert.equal(validateManifestInputs(configured).generate.valid, true);
  configured.generate.imageParameter = 'image_url';
  assert.equal(validateManifestInputs(configured).generate.valid, false);
  const token = 'fixture-authentication-token-574';
  let falPosts = 0, geminiCalls = 0, billingReads = 0, failPlan = false, providerFailure = false;
  const service = installVideoProduction(app, {
    VIDEO_ACCESS_TOKENS: JSON.stringify({ fixture: token }), VIDEO_PRODUCTION_DIR: dir, VIDEO_FAL_MANIFEST: manifest,
    VIDEO_FFMPEG: tools.ffmpeg, VIDEO_FFPROBE: tools.ffprobe, VIDEO_GUIDED_GEMINI_ENABLED: 'true',
    VIDEO_GUIDED_LIVE: 'true', VIDEO_TOTAL_BUDGET_MINOR: '250', VIDEO_FAL_ACCOUNT_ID: 'fixture',
    VIDEO_PROVIDER: 'fal', VIDEO_SOURCE_TRANSPORT: 'inline', VIDEO_EXTERNAL_NETWORK: 'true',
    GEMINI_API_KEY: 'gemini-test-token-unused-123', FAL_KEY: 'fal-test-token-unused',
    VIDEO_FAL_BILLING_KEY: 'billing-test-token-unused',
  }, {
    geminiFetch: async (url, options) => {
      geminiCalls++;
      assert.equal(new URL(url).host, 'generativelanguage.googleapis.com');
      const body = JSON.parse(options.body);
      if (url.includes('flash-image:')) {
        assert.equal(body.generationConfig.imageConfig.aspectRatio, '16:9');
        assert.doesNotMatch(body.contents[0].parts[0].text, /Deniz|Bak/);
        return Response.json({ candidates: [{ finishReason: 'STOP', content: { parts: [
          { inlineData: { mimeType: 'image/png', data: fs.readFileSync(frame).toString('base64') } },
        ] } }] });
      }
      assert.match(body.contents[0].parts[0].text, /D02/);
      return Response.json({ usageMetadata: { promptTokenCount: 150, candidatesTokenCount: 80 },
        candidates: [{ finishReason: 'STOP', content: { parts: [{ text: failPlan ? '{}' : JSON.stringify(plan) }] } }] });
    },
    falFetch: async (url, options = {}) => {
      const target = new URL(url);
      if (target.host === 'api.fal.ai') {
        billingReads++;
        assert.equal(target.pathname, '/v1/models/billing-events');
        assert.deepEqual(target.searchParams.getAll('request_id'), ['fixture-1']);
        assert.equal(options.headers.Authorization, 'Key billing-test-token-unused');
        return Response.json({ billing_events: [{ request_id: 'fixture-1',
          endpoint_id: 'alibaba/happy-wan/image-to-video', cost_estimate_nano_usd: 768000000 },
        { request_id: 'some-other-request', endpoint_id: 'alibaba/happy-wan/image-to-video', cost_estimate_nano_usd: 1 }] });
      }
      if (options.method === 'POST') {
        falPosts++;
        const body = JSON.parse(options.body);
        assert.equal(body.duration, 32);
        assert.match(body.prompt, /17 s.*Bak/);
        assert.equal(body.start_image_url, 'data:image/png;base64,' + fs.readFileSync(frame).toString('base64'));
        return Response.json({ request_id: 'fixture-' + falPosts,
          status_url: 'https://queue.fal.run/fixture/status', response_url: 'https://queue.fal.run/fixture/result' });
      }
      if (target.pathname.endsWith('/status')) return Response.json(providerFailure
        ? { status: 'COMPLETED', error: 'runner failed' } : { status: 'COMPLETED' });
      if (target.pathname.endsWith('/result')) return Response.json({ video: { url: 'https://fixture.fal.media/clip.mp4' } });
      assert.equal(target.host, 'fixture.fal.media');
      return new Response(fs.readFileSync(movie));
    },
  });
  const server = app.listen(0, '127.0.0.1');
  await new Promise(resolve => server.once('listening', resolve));
  t.after(() => { server.close(); service.close(); });
  const url = `http://127.0.0.1:${server.address().port}/api/video-production`;
  async function call(route, body, status = 200) {
    const response = await fetch(url + route, { method: body === undefined ? 'GET' : 'POST',
      headers: { Authorization: 'Bearer ' + token, 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
    assert.equal(response.status, status);
    return response.json();
  }
  async function prepare() {
    const p = await call('/guided/projects', { request, seconds: null, budgetMinor: 200 });
    await call(`/guided/projects/${p.id}/plan`, {});
    const generated = await call(`/guided/projects/${p.id}/image`, {});
    assert.equal(generated.referenceImage.origin, 'gemini-generated');
    return p.id;
  }
  const id = await prepare();
  assert.equal((await call(`/guided/projects/${id}/image`, {}, 409)).code, 'guided_stage_unavailable');
  assert.equal(geminiCalls, 2);
  const q = await call(`/projects/${id}/quotes`, { seconds: 32 });
  assert.equal(falPosts, 0);
  const live = service.provider;
  service.provider = new FakeVideoProvider();
  assert.equal((await call(`/operations/${q.id}/approve`, { fingerprint: q.fingerprint }, 409)).code, 'video_provider_changed');
  const simulated = await prepare();
  service.provider = live;
  assert.equal((await call(`/projects/${simulated}/quotes`, { seconds: 32 }, 409)).code, 'video_provider_changed');
  assert.equal((await call(`/operations/${q.id}/submit`, {}, 409)).code, 'single_use_approval_required');
  await call(`/operations/${q.id}/approve`, { fingerprint: q.fingerprint });
  // Both quotes fit before either one is charged. Consumption rechecks the shared limit.
  const other = await prepare();
  const q2 = await call(`/projects/${other}/quotes`, { seconds: 32 });
  await call(`/operations/${q2.id}/approve`, { fingerprint: q2.fingerprint });
  await call(`/operations/${q.id}/submit`, {});
  assert.equal((await call(`/operations/${q2.id}/submit`, {}, 409)).code, 'video_total_budget_limit');
  let snapshot = await call(`/projects/${id}`);
  const deadline = Date.now() + 12000;
  while (snapshot.operations.at(-1).state === 'RUNNING' && Date.now() < deadline) {
    await new Promise(resolve => setTimeout(resolve, 300));
    snapshot = await call(`/projects/${id}`);
  }
  const op = snapshot.operations.at(-1);
  assert.equal(op.state, 'REVIEW_REQUIRED');
  assert.equal(op.data.inspection.technicalPassed, true);
  assert.equal(op.data.result.technical.durationSeconds, 32);
  const result = structuredClone(op.data.result);
  result.technical.durationSeconds = 31.99;
  result.technical.uniqueSeconds = 31.99;
  const project = await call(`/projects/${id}`);
  assert.equal(project.sharedBudget.reservedMinor, 160);
  assert.equal(project.sharedBudget.remainingMinor, 90);
  assert.equal(project.sharedBudget.confirmedOperations, 0);
  assert.equal(project.context.guided.promptUsage.promptTokenCount, 150);
  assert.equal(inspectCandidate(project, op.quote, result, now).technicalPassed, true);
  result.audioEvidence.silent = true;
  assert.equal(inspectCandidate(project, op.quote, result, now).technicalPassed, false);
  const playback = await call(`/operations/${q.id}/playback`);
  const part = await fetch(`http://127.0.0.1:${server.address().port}${playback.path}`, { headers: { Range: 'bytes=0-127' } });
  assert.equal(part.status, 206);
  assert.equal((await part.arrayBuffer()).byteLength, 128);
  const invalidPath = playback.path.replace('signature=', 'signature=0');
  assert.equal((await fetch(`http://127.0.0.1:${server.address().port}${invalidPath}`)).status, 404);
  assert.equal(falPosts, 1);

  const evidence = { accept: true, inspectionId: op.data.inspection.id, note: 'Controlled fixture',
    confidence: 0.9, behaviorMatches: true, orderMatches: true, charactersMatch: true,
    environmentMatches: true, audioRelationMatches: true,
    technicalReview: { noRepetition: true, continuousTimeline: true, transitionMatches: true },
    observed: { positions: { description: 'fixture' }, continuity: 'fixture', completedEvents: [op.quote.eventId] },
    timestamps: [{ eventId: op.quote.eventId, start: 3, end: 27, finding: 'fixture' }] };
  assert.equal((await call(`/operations/${q.id}/review`, evidence, 409)).code, 'guided_behavior_evidence_required');
  evidence.behaviorFindings = plan.cues.map(c => ({ behaviorId: c.behaviorId, decision: 'matches',
    start: c.start, end: c.observeUntil, note: 'Controlled review fixture' }));
  assert.equal((await call(`/operations/${q.id}/review`, evidence)).state, 'COMPLETED');
  await service.reconcileBilling();
  await service.reconcileBilling();
  const billed = await call(`/projects/${id}`);
  assert.equal(billingReads, 1);
  assert.equal(billed.sharedBudget.confirmedMinor, 76.8);
  assert.equal(billed.sharedBudget.confirmedOperations, 1);

  // Extend the fixture caps to exercise a fresh approval after a definite failure.
  service.totalBudgetMinor = 600;
  const retryProject = service.project(other, 'fixture');
  retryProject.budgetMinor = 320;
  service.save(retryProject);
  providerFailure = true;
  await call(`/operations/${q2.id}/submit`, {});
  assert.equal((await call(`/operations/${q2.id}/poll`, {})).state, 'FAILED');
  assert.equal((await call(`/projects/${other}/quotes`, { seconds: 32 }, 409)).code, 'attempt_limit');
  const retry = await call(`/projects/${other}/quotes`, { seconds: 32, retry: true });
  assert.notEqual(retry.id, q2.id);
  assert.equal(retry.prompt, q2.prompt);
  assert.equal(retry.referenceImageHash, q2.referenceImageHash);
  assert.equal((await call(`/operations/${retry.id}/submit`, {}, 409)).code, 'single_use_approval_required');

  const interrupted = await call('/guided/projects', { request, budgetMinor: 250 });
  const saved = service.project(interrupted.id, 'fixture');
  saved.context.guided.planState = 'running';
  saved.context.guided.stageAttempts = { planState: { count: 1, startedAt: Date.now() - 151000, token: 'interrupted' } };
  service.save(saved);
  assert.equal((await call(`/guided/projects/${interrupted.id}/plan`, {}, 409)).code, 'guided_stage_unavailable');
  const resumed = await call(`/guided/projects/${interrupted.id}/plan`, { retry: true });
  assert.equal(resumed.context.guided.stageAttempts.planState.count, 2);
  const failed = await call('/guided/projects', { request, budgetMinor: 250 });
  failPlan = true;
  assert.equal((await call(`/guided/projects/${failed.id}/plan`, {}, 409)).code, 'guided_duration_invalid');
  failPlan = false;
  const recovered = await call(`/guided/projects/${failed.id}/plan`, { retry: true });
  assert.equal(recovered.context.guided.planState, 'ready');
});

test('compilePlan includes open-V staging lock and room object map without leaking cues into opening still', () => {
  const compiled = compilePlan(plan, request, 32);
  assert.match(compiled.imagePrompt, /three-quarter view/i);
  assert.match(compiled.imagePrompt, /15 percent clear space/i);
  assert.match(compiled.imagePrompt, /Room layout, unchanged in every frame/i);
  assert.match(compiled.videoPrompt, /Room layout, unchanged in every frame/i);
  assert.doesNotMatch(compiled.imagePrompt, /Deniz|Bak|16–32/);
});

test('guided OpenAI provider, image regeneration with note, one-click produce, and last-frame stitched continuation', { skip: !tools }, async t => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'guided-continue-'));
  const frame1 = path.join(dir, 'frame1.png');
  const frame2 = path.join(dir, 'frame2.png');
  const clipA = path.join(dir, 'clipA.mp4');
  const clipB = path.join(dir, 'clipB.mp4');
  const ff = (...args) => execFileSync(tools.ffmpeg, ['-nostdin', '-v', 'error', '-y', ...args], { windowsHide: true });
  ff('-f', 'lavfi', '-i', 'testsrc2=s=320x180:r=24:d=4', '-f', 'lavfi', '-i', 'sine=frequency=440:sample_rate=48000',
    '-c:v', 'libx264', '-preset', 'ultrafast', '-c:a', 'aac', '-t', '4', clipA);
  ff('-f', 'lavfi', '-i', 'testsrc=s=320x180:r=24:d=4', '-f', 'lavfi', '-i', 'sine=frequency=520:sample_rate=48000',
    '-c:v', 'libx264', '-preset', 'ultrafast', '-c:a', 'aac', '-t', '4', clipB);
  ff('-i', clipA, '-frames:v', '1', frame1);
  ff('-i', clipB, '-frames:v', '1', frame2);

  const shortRequest = { requestVersion: '3.0', behaviors: [{ behaviorId: 'D03', cardVersion: '0.2' }],
    ageGroup: { contractVersion: '1.0', id: '24_36' }, sceneContext: 'Child notices a toy in a closed clear box.' };
  const shortPlan = { duration: 4, characters: 'Child on left, mother on right.', environment: 'Quiet room with clear box on shelf.',
    opening: 'Child sits calmly looking down at rug.',
    cues: [{ behaviorId: 'D03', start: 2, end: 3, observeUntil: 4, target: 'clear toy box',
      action: 'Child looks toward the clear box and reaches out.', dialogue: '', response: 'Child glances toward mother.' }] };

  const app = express(); app.use(express.json());
  const manifest = path.join(dir, 'manifest.json');
  const now = Date.now();
  fs.writeFileSync(manifest, JSON.stringify({ generate: {
    endpoint: 'alibaba/happy-wan/image-to-video', schemaVerifiedAt: now, fallbackVerifiedAt: now,
    outputMode: 'full', imageParameter: 'start_image_url', minSeconds: 2, maxSeconds: 45,
    durationParameter: 'duration', resultPath: 'video.url', parameters: {},
    schema: { type: 'object', required: ['duration', 'prompt', 'start_image_url'], properties: {
      duration: { type: 'integer', minimum: 2, maximum: 45 }, prompt: { type: 'string' }, start_image_url: { type: 'string' },
    } }, price: { bounded: true, currency: 'USD', basis: 'addedSeconds', estimateMinorPerUnit: 5,
      ceilingMinorPerUnit: 5, pricedAt: now, expiresAt: now + 180000 },
  } }));
  const token = 'fixture-openai-token-999';
  let imageCalls = 0, falPosts = 0, failProvider = false;
  const seenImagePrompts = [];
  const service = installVideoProduction(app, {
    VIDEO_ACCESS_TOKENS: JSON.stringify({ fixture: token }), VIDEO_PRODUCTION_DIR: dir, VIDEO_FAL_MANIFEST: manifest,
    VIDEO_FFMPEG: tools.ffmpeg, VIDEO_FFPROBE: tools.ffprobe, VIDEO_GUIDED_GEMINI_ENABLED: 'true',
    VIDEO_PROMPT_PROVIDER: 'openai', VIDEO_IMAGE_PROVIDER: 'openai',
    VIDEO_PROMPT_MODEL: 'gpt-4.1', VIDEO_IMAGE_MODEL: 'gpt-image-1',
    OPENAI_API_KEY: 'openai-test-fixture-key-unused-12345',
    VIDEO_GUIDED_LIVE: 'true', VIDEO_TOTAL_BUDGET_MINOR: '500', VIDEO_FAL_ACCOUNT_ID: 'fixture-oai',
    VIDEO_PROVIDER: 'fal', VIDEO_SOURCE_TRANSPORT: 'inline', VIDEO_EXTERNAL_NETWORK: 'true',
    FAL_KEY: 'fal-test-token-unused',
  }, {
    geminiFetch: async (url, options) => {
      assert.equal(new URL(url).host, 'api.openai.com');
      const body = JSON.parse(options.body);
      if (url.endsWith('/chat/completions')) {
        assert.equal(body.model, 'gpt-4.1');
        assert.equal(body.response_format.type, 'json_schema');
        return Response.json({ choices: [{ message: { content: JSON.stringify(shortPlan) } }],
          usage: { prompt_tokens: 120, completion_tokens: 60 } });
      }
      assert.ok(url.endsWith('/images/generations'));
      imageCalls++;
      seenImagePrompts.push(body.prompt);
      const imgFile = imageCalls === 1 ? frame1 : frame2;
      return Response.json({ data: [{ b64_json: fs.readFileSync(imgFile).toString('base64') }],
        usage: { input_tokens: 50, output_tokens: 100 } });
    },
    falFetch: async (url, options = {}) => {
      const target = new URL(url);
      if (options.method === 'POST') {
        falPosts++;
        const body = JSON.parse(options.body);
        assert.equal(body.duration, 4);
        assert.ok(body.start_image_url.startsWith('data:image/png;base64,'));
        return Response.json({ request_id: 'oai-' + falPosts,
          status_url: `https://queue.fal.run/oai-${falPosts}/status`,
          response_url: `https://queue.fal.run/oai-${falPosts}/result` });
      }
      if (target.pathname.endsWith('/status')) return Response.json(
        failProvider ? { status: 'COMPLETED', error: 'forced_failure' } : { status: 'COMPLETED' });
      if (target.pathname.endsWith('/result')) {
        const clipName = target.pathname.includes('oai-1') ? 'clipA.mp4' : 'clipB.mp4';
        return Response.json({ video: { url: `https://fixture.fal.media/${clipName}` } });
      }
      return new Response(fs.readFileSync(target.pathname.endsWith('clipA.mp4') ? clipA : clipB));
    },
  });
  const server = app.listen(0, '127.0.0.1');
  await new Promise(resolve => server.once('listening', resolve));
  t.after(() => { server.close(); service.close(); });
  const base = `http://127.0.0.1:${server.address().port}/api/video-production`;
  async function call(route, body, status = 200) {
    const response = await fetch(base + route, { method: body === undefined ? 'GET' : 'POST',
      headers: { Authorization: 'Bearer ' + token, 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
    assert.equal(response.status, status);
    return response.json();
  }

  const cfg = await call('/guided/config');
  assert.equal(cfg.promptProvider, 'openai');
  assert.equal(cfg.imageProvider, 'openai');
  assert.equal(cfg.aiReady, true);

  // Silent default project budget when client omits budgetMinor.
  const created = await call('/guided/projects', { request: shortRequest, seconds: 4 });
  assert.equal(created.budgetMinor, 1500);
  await call(`/guided/projects/${created.id}/plan`, {});
  const img1 = await call(`/guided/projects/${created.id}/image`, {});
  assert.equal(img1.referenceImage.origin, 'openai-generated');
  const hash1 = img1.referenceImage.hash;

  // Regenerate opening image with revision note replaces reference image cleanly.
  const img2 = await call(`/guided/projects/${created.id}/image`, {
    regenerate: true, revisionNote: 'Move mother slightly farther back with full face visible',
  });
  assert.notEqual(img2.referenceImage.hash, hash1);
  assert.match(seenImagePrompts[1], /Move mother slightly farther back/);

  // One-click produce submits without separate quote/approve calls.
  const produced = await call(`/guided/projects/${created.id}/produce`, {});
  assert.equal(falPosts, 1);
  let snap = produced;
  const deadline = Date.now() + 12000;
  while (snap.operations.at(-1).state === 'RUNNING' && Date.now() < deadline) {
    await new Promise(resolve => setTimeout(resolve, 250));
    snap = await call(`/projects/${created.id}`);
  }
  const parentOp = snap.operations.at(-1);
  assert.equal(parentOp.state, 'REVIEW_REQUIRED');
  assert.equal(parentOp.data.inspection.technicalPassed, true);

  // Exact last frame check: extractLastFrame must match the literal final decodable frame of moving clipA.
  const allFramesDir = path.join(dir, 'all-frames');
  fs.mkdirSync(allFramesDir);
  ff('-i', clipA, '-fps_mode', 'passthrough', path.join(allFramesDir, 'f_%04d.png'));
  const frameFiles = fs.readdirSync(allFramesDir).sort();
  const trueLastBytes = fs.readFileSync(path.join(allFramesDir, frameFiles.at(-1)));
  const extractedBytes = await extractLastFrame(clipA, path.join(dir, 'extracted-last.png'), tools);
  assert.equal(Buffer.compare(extractedBytes, trueLastBytes), 0, 'extractLastFrame must match the exact final decoded frame');

  // Audio 2s longer than video stream: extractLastFrame must still extract the exact final video frame.
  const longAudioClip = path.join(dir, 'long-audio.mp4');
  ff('-i', clipA, '-f', 'lavfi', '-i', 'sine=frequency=440:sample_rate=48000:duration=6',
    '-map', '0:v:0', '-map', '1:a:0', '-c:v', 'copy', '-c:a', 'aac', longAudioClip);
  const extractedLongAudioBytes = await extractLastFrame(longAudioClip, path.join(dir, 'extracted-long-audio.png'), tools);
  assert.equal(Buffer.compare(extractedLongAudioBytes, trueLastBytes), 0, 'extractLastFrame must handle audio longer than video');

  // Continuation must be blocked while parent video is still awaiting human review.
  assert.equal((await call(`/guided/projects/${created.id}/continue`, {
    continuationPrompt: 'The child calmly lowers hand and keeps playing.', seconds: 4,
  }, 409)).code, 'guided_continuation_review_required');
  assert.equal(falPosts, 1);

  // Accept parent video via human review first.
  const parentReview = {
    accept: true, inspectionId: parentOp.data.inspection.id, note: 'Parent clip reviewed',
    confidence: 0.9, behaviorMatches: true, orderMatches: true, charactersMatch: true,
    environmentMatches: true, audioRelationMatches: true,
    technicalReview: { noRepetition: true, continuousTimeline: true, transitionMatches: true },
    observed: { positions: { description: 'child seated' }, continuity: 'steady', completedEvents: [parentOp.quote.eventId] },
    timestamps: [{ eventId: parentOp.quote.eventId, start: 2, end: 4, finding: 'D03 observed' }],
    behaviorFindings: [{ behaviorId: 'D03', decision: 'matches', start: 2, end: 4, note: 'clear reach' }],
  };
  assert.equal((await call(`/operations/${parentOp.id}/review`, parentReview)).state, 'COMPLETED');

  // Continue from last frame: extracts final frame, runs linear I2V, and stitches 4s + 4s = 8s.
  const child = await call(`/guided/projects/${created.id}/continue`, {
    continuationPrompt: 'The child calmly lowers hand and keeps playing.', seconds: 4,
  });
  assert.equal(child.referenceImage.origin, 'last-frame-extracted');
  assert.equal(child.context.guided.continuationOf.projectId, created.id);
  assert.equal(falPosts, 2);

  // Duplicate identical continuation request must be idempotent: same child ID, zero extra Fal POSTs.
  const duplicateChild = await call(`/guided/projects/${created.id}/continue`, {
    continuationPrompt: 'The child calmly lowers hand and keeps playing.', seconds: 4,
  });
  assert.equal(duplicateChild.id, child.id);
  assert.equal(falPosts, 2);

  let childSnap = child;
  const deadline2 = Date.now() + 12000;
  while (childSnap.operations.at(-1).state === 'RUNNING' && Date.now() < deadline2) {
    await new Promise(resolve => setTimeout(resolve, 250));
    childSnap = await call(`/projects/${child.id}`);
  }
  const childOp = childSnap.operations.at(-1);
  assert.equal(childOp.state, 'REVIEW_REQUIRED');
  assert.equal(childOp.data.inspection.technicalPassed, true);
  assert.ok(childOp.data.result.technical.durationSeconds >= 7.8, 'Stitched continuation should combine 4s + 4s');

  // Stitched continuation (8s total = 4s parent + 4s added) must be acceptable through review.
  const childReview = {
    accept: true, inspectionId: childOp.data.inspection.id, note: 'Stitched continuation reviewed',
    confidence: 0.9, behaviorMatches: true, orderMatches: true, charactersMatch: true,
    environmentMatches: true, audioRelationMatches: true,
    technicalReview: { noRepetition: true, continuousTimeline: true, transitionMatches: true },
    observed: { positions: { description: 'child plays calmly' }, continuity: 'seamless', completedEvents: [childOp.quote.eventId] },
    timestamps: [{ eventId: childOp.quote.eventId, start: 4.2, end: 7.8, finding: 'continuation observed' }],
  };
  assert.equal((await call(`/operations/${childOp.id}/review`, childReview)).state, 'COMPLETED');

  // Tampered parent video must be rejected BEFORE any paid Fal submission on continuation.
  const postsBeforeTamper = falPosts;
  const acceptedFile = service.project(created.id, 'fixture').accepted.mediaPath;
  const backupBytes = fs.readFileSync(acceptedFile);
  fs.writeFileSync(acceptedFile, Buffer.concat([backupBytes, Buffer.from('x')]));
  assert.equal((await call(`/guided/projects/${created.id}/continue`, {
    continuationPrompt: 'Another continuation after tamper.', seconds: 4,
  }, 409)).code, 'source_content_changed');
  assert.equal(falPosts, postsBeforeTamper, 'Tampered parent file must never trigger a paid Fal POST');
  fs.writeFileSync(acceptedFile, backupBytes);

  // Failed /produce must NEVER auto-retry without explicit retry: true.
  const failingProj = await call('/guided/projects', { request: shortRequest, seconds: 4 });
  await call(`/guided/projects/${failingProj.id}/plan`, {});
  await call(`/guided/projects/${failingProj.id}/image`, {});
  failProvider = true;
  const postsBeforeFail = falPosts;
  await call(`/guided/projects/${failingProj.id}/produce`, {});
  assert.equal(falPosts, postsBeforeFail + 1);
  let failSnap = await call(`/projects/${failingProj.id}`);
  const failDeadline = Date.now() + 12000;
  while (failSnap.operations.at(-1).state === 'RUNNING' && Date.now() < failDeadline) {
    await new Promise(resolve => setTimeout(resolve, 250));
    failSnap = await call(`/projects/${failingProj.id}`);
  }
  assert.equal(failSnap.operations.at(-1).state, 'FAILED');
  failProvider = false;
  assert.equal((await call(`/guided/projects/${failingProj.id}/produce`, {}, 409)).code, 'attempt_limit');
  assert.equal(falPosts, postsBeforeFail + 1, 'Duplicate /produce without retry:true must not send a second Fal POST');
  await call(`/guided/projects/${failingProj.id}/produce`, { retry: true });
  assert.equal(falPosts, postsBeforeFail + 2, 'Explicit retry:true should submit once');

  // Continuation blocked by temporary budget cap must queue cleanly when budget is raised and retried.
  const prevTotalBudget = service.totalBudgetMinor;
  const postsBeforeBudgetBlock = falPosts;
  service.totalBudgetMinor = 0;
  assert.equal((await call(`/guided/projects/${created.id}/continue`, {
    continuationPrompt: 'Child stacks another cube after budget resumes.', seconds: 4,
  }, 409)).code, 'video_total_budget_limit');
  assert.equal(falPosts, postsBeforeBudgetBlock);
  service.totalBudgetMinor = prevTotalBudget + 500;
  const resumedCont = await call(`/guided/projects/${created.id}/continue`, {
    continuationPrompt: 'Child stacks another cube after budget resumes.', seconds: 4,
  });
  assert.equal(falPosts, postsBeforeBudgetBlock + 1, 'Resumed continuation after budget recovery must submit once');
  assert.equal(resumedCont.operations.length, 1);
  const repeatResumedCont = await call(`/guided/projects/${created.id}/continue`, {
    continuationPrompt: 'Child stacks another cube after budget resumes.', seconds: 4,
  });
  assert.equal(repeatResumedCont.id, resumedCont.id);
  assert.equal(falPosts, postsBeforeBudgetBlock + 1, 'Subsequent repeat after queuing must remain idempotent');
});
