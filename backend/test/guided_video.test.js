'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { execFileSync } = require('node:child_process');
const express = require('express');
const { compilePlan, buildSegments, normalizeBehaviorProfiles, CARD_PROFILE_GUIDANCE, violatesAtypicalOutcome } = require('../guided_video');
const { FakeVideoProvider, installVideoProduction } = require('../video_production');
const { inspectGuidedAudio, summarizeTranscriptWords, extractLastFrame } = require('../video_media');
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
  assert.match(compiled.videoPrompt, /Observation window 4–14 s/);
  assert.match(compiled.videoPrompt, /ends as soon as the movement is complete/);
  assert.match(compiled.videoPrompt, /grasp it, carry it along a continuous path/);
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

test('guided prompts keep a third participant visible and identify the only D01 speaker', () => {
  const threePersonPlan = {
    ...plan,
    characters: 'Child seated on the left, mother in a navy sweater in the center, aunt in green on the right.',
    opening: 'The child looks down at the blocks. The mother and aunt rest their hands on their knees.',
    ambientBeats: [
      { start: 14, end: 16, action: 'The aunt briefly looks down to adjust her cuff.' },
      { start: 5, end: 10, action: 'This overlaps the name response.' },
    ],
  };
  const { imagePrompt, segments } = compilePlan(threePersonPlan, request, 32);
  for (const prompt of [imagePrompt, segments[0].videoPrompt]) {
    assert.match(prompt, /aunt in green on the right/);
    assert.match(prompt, /every face and pair of hands fully visible and separate/);
    assert.doesNotMatch(prompt, /two-person shot|both faces/);
  }
  assert.match(segments[0].videoPrompt, /Only the designated caregiver \(mother\) says the name once/);
  assert.match(segments[0].videoPrompt, /Other adults continue their quiet activity naturally/);
  assert.match(segments[0].videoPrompt, /without reacting to the call or cueing the child/);
  assert.match(segments[0].videoPrompt, /Quiet play at 14–16 s: The aunt briefly looks down to adjust her cuff/);
  assert.doesNotMatch(segments[0].videoPrompt, /This overlaps the name response/);
  assert.doesNotMatch(imagePrompt, /adjust her cuff/);
});

test('solo clips preserve authored props and start sequels from the last frame poses', () => {
  const ids = ['D04', 'D09', 'D10'];
  const soloRequest = { ...request, sceneContext: 'Only one child plays on the rug.',
    behaviors: ids.map(behaviorId => ({ behaviorId, cardVersion: '0.2' })) };
  const soloPlan = {
    duration: 135, characters: 'One child on the rug.',
    environment: 'Toy doll, yellow cup, plain wood cubes, open box, blank paper, and a thick red crayon.',
    opening: 'Both hands rest on the rug near the doll.',
    cues: ids.map((behaviorId, i) => ({ behaviorId, start: 10 + 45 * i, end: 14 + 45 * i, observeUntil: 25 + 45 * i,
      target: ['toy doll', 'open box', 'blank paper'][i], action: 'The child moves one object.', dialogue: '', response: 'The child finishes the action.' })),
  };
  const result = compilePlan(soloPlan, soloRequest, 135);
  assert.deepEqual(result.segments.map(s => s.duration), [45, 45, 45]);
  assert.match(result.imagePrompt, /yellow cup/);
  for (const s of result.segments) assert.doesNotMatch(s.videoPrompt, /adult|caregiver|toy spoon|woven basket/i);
  assert.match(result.segments[0].videoPrompt, /Both hands rest on the rug near the doll/);
  for (const s of result.segments.slice(1)) {
    assert.doesNotMatch(s.videoPrompt, /Initial pose and objects|Both hands rest on the rug near the doll/);
    assert.match(s.videoPrompt, /exact poses, gaze directions, and current object positions/);
  }
});

test('compilePlan separates roomBackground in continuations, rejects frozen poses, enforces brisk real-time pacing and analysis-ready framing', () => {
  const twoAdultPlan = {
    duration: 90,
    characters: 'Toddler Deniz center-front, mother on right in navy, father on left in yellow holding an open picture book.',
    roomBackground: 'Bright matte neutral living room wall with soft frontal daylight, neutral carpet, and a single tidy low wooden shelf.',
    environment: 'Yellow teddy bear inside closed clear box on the low shelf; wooden blocks, open box, doll and empty cup right in front of Deniz.',
    opening: 'Deniz sits upright playing with wooden blocks; father reads the picture book while mother watches calmly.',
    cues: [
      { behaviorId: 'D01', start: 6, end: 7, observeUntil: 17, target: 'mother', action: '', dialogue: 'Deniz', response: 'orient' },
      { behaviorId: 'D02', start: 52, end: 53, observeUntil: 63, target: 'yellow duck', action: '', dialogue: 'Bak', response: 'orient' },
    ],
    ambientBeats: [
      { start: 22, end: 25, action: 'Father turns one page of the picture book and shifts his shoulders comfortably.' },
      { start: 68, end: 71, action: 'Father closes the book gently on his lap and watches Deniz resume play.' },
    ],
  };
  const compiled = compilePlan(twoAdultPlan, request, 90);
  assert.equal(compiled.segments.length, 2);
  // Segment 1 & opening still include initial prop placements + unobstructed reachability + matte non-backlit framing.
  assert.match(compiled.imagePrompt, /closed clear box on the low shelf/);
  assert.match(compiled.imagePrompt, /unobstructed foreground right in front of the child/);
  assert.match(compiled.imagePrompt, /palm-sized \(5–6 cm\) pieces smaller than the child's hand/);
  assert.match(compiled.imagePrompt, /solid matte rear wall/);
  assert.doesNotMatch(compiled.imagePrompt, /\bwindow\b/i);
  assert.match(compiled.segments[0].videoPrompt, /stays firmly resting in its fixed spot under gravity/i);
  assert.match(compiled.segments[0].videoPrompt, /never flip any prop upside down/i);
  assert.match(compiled.segments[0].videoPrompt, /0–6 s: Natural everyday play begins right from the opening frame/);
  assert.match(compiled.segments[0].videoPrompt, /25–45 s: Calm, steady natural play continues/);
  assert.match(compiled.segments[0].videoPrompt, /never freezing hands motionless on knees/i);
  assert.match(compiled.segments[0].videoPrompt, /never picking up a different cue's untouched prop ahead of schedule/i);
  assert.match(compiled.segments[0].videoPrompt, /Never clone, duplicate, split, merge, warp, or erase any prop/i);
  assert.match(compiled.segments[0].videoPrompt, /strictly no background music, no intro chords/i);
  assert.doesNotMatch(compiled.segments[0].videoPrompt, /\bbreathing\b/i);
  assert.doesNotMatch(compiled.imagePrompt, /\bbreathing\b/i);
  assert.match(compiled.segments[0].videoPrompt, /closed clear box on the low shelf/);
  // Segment 2 uses immutable roomBackground only, preventing moved props from resetting/teleporting back to shelf.
  assert.match(compiled.segments[1].videoPrompt, /Bright matte neutral living room wall/);
  assert.doesNotMatch(compiled.segments[1].videoPrompt, /closed clear box on the low shelf/);
  // Brisk real-time pacing prevents slow-motion stretching without hard-coding onset latency or object eye contact,
  // and keeps per-segment video prompts lean (~<=580 words) so HappyWan & FLUX stay sharp without prompt saturation.
  assert.match(compiled.segments[0].videoPrompt, /never slow motion/i);
  assert.match(compiled.segments[0].videoPrompt, /finishes crisply in 1–2 seconds/);
  assert.match(compiled.segments[0].videoPrompt, /holds brief visual focus/);
  assert.doesNotMatch(compiled.segments[0].videoPrompt, /eye contact/i);
  assert.ok(compiled.imagePrompt.split(/\s+/).length <= 240, `imagePrompt too long: ${compiled.imagePrompt.split(/\s+/).length} words`);
  assert.ok(compiled.segments[0].videoPrompt.split(/\s+/).length <= 580, `seg0 too long: ${compiled.segments[0].videoPrompt.split(/\s+/).length} words`);
  assert.ok(compiled.segments[1].videoPrompt.split(/\s+/).length <= 580, `seg1 too long: ${compiled.segments[1].videoPrompt.split(/\s+/).length} words`);
  assert.match(compiled.segments[0].videoPrompt, /Quiet play at 22–25 s: Father turns one page/);
  assert.match(compiled.segments[1].videoPrompt, /Quiet play at 23–26 s: Father closes the book/);
  // Frozen/robotic pose wording and opposite-table 90-degree side-profile seating are rejected at plan compile time.
  assert.throws(
    () => compilePlan({ ...twoAdultPlan, opening: 'Father sits motionless like a statue on the left.' }, request, 90),
    /guided_plan_invalid/,
  );
  assert.throws(
    () => compilePlan({ ...twoAdultPlan, characters: 'Father sits opposite his toddler son across the oak table.' }, request, 90),
    /guided_plan_invalid/,
  );
  assert.match(compiled.imagePrompt, /open-V three-quarter seating angled forward toward the camera/i);
  // Non-D01/D02 cards cannot leak shorthand response codes ('orient'/'remain'/'unclear').
  assert.throws(
    () => compilePlan({
      ...twoAdultPlan,
      cues: [{ behaviorId: 'D06', start: 5, end: 7, observeUntil: 18, target: 'father',
        action: 'Father claps twice.', dialogue: '', response: 'orient' }],
    }, { ...request, behaviors: [{ behaviorId: 'D06', cardVersion: '0.2' }] }, 90),
    /guided_cue_invalid/,
  );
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
    const p = await call('/guided/projects', { request, seconds: null, budgetMinor: 200, deferImage: true });
    assert.equal(p.context.guided.deferImage, true);
    await call(`/guided/projects/${p.id}/plan`, {});
    const generated = await call(`/guided/projects/${p.id}/image`, {});
    assert.equal(generated.referenceImage.origin, 'gemini-generated');
    return p.id;
  }
  const id = await prepare();
  assert.equal((await call(`/guided/projects/${id}/image`, {}, 409)).code, 'guided_stage_unavailable');
  assert.equal(geminiCalls, 2);
  assert.deepEqual(await call(`/guided/projects/${id}/estimate`), {
    estimateMinor: 160, ceilingMinor: 160, projectRemainingMinor: 200,
    sharedRemainingMinor: 250, simulated: false, fitsBudget: true,
  });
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
  assert.equal((await call(`/guided/projects/${other}/estimate`)).fitsBudget, false);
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
  // Camera distance & margins MUST lead imagePrompt (Token #1) so FLUX pulls back on Try #1 instead of tight-cropping.
  assert.ok(compiled.imagePrompt.startsWith('Wide 16:9 candid photo stepped well back'), compiled.imagePrompt.slice(0, 80));
  // Distant D02/D03 targets are pinned explicitly so FLUX never drops them, without leaking D01 speaker or dialogue.
  assert.match(compiled.imagePrompt, /Must stay clearly visible in background: navy cube\./);
  assert.match(compiled.imagePrompt, /three-quarter view/i);
  assert.match(compiled.imagePrompt, /12–15 percent clear space/i);
  assert.match(compiled.imagePrompt, /8–10 percent clear margin on left and right/i);
  assert.match(compiled.imagePrompt, /deep-focus 35mm/i);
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

test('guided fal.ai image provider generates 16:9 opening photograph with strict host check', { skip: !tools }, async t => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'guided-fal-img-'));
  const frame = path.join(dir, 'frame.png');
  execFileSync(tools.ffmpeg, ['-nostdin', '-v', 'error', '-y', '-f', 'lavfi', '-i', 'testsrc2=s=320x180:r=24:d=1',
    '-frames:v', '1', frame], { windowsHide: true });
  const frameBytes = fs.readFileSync(frame);
  const app = express(); app.use(express.json());
  const token = 'fixture-fal-img-token-555';
  const shortReq = { requestVersion: '3.0', behaviors: [{ behaviorId: 'D03', cardVersion: '0.2' }],
    ageGroup: { contractVersion: '1.0', id: '24_36' }, sceneContext: 'Child notices a toy in a closed clear box.' };
  const shortPlan = { duration: 4, characters: 'Child on left, mother on right.', environment: 'Quiet room.',
    opening: 'Child sits calmly looking down at rug.',
    cues: [{ behaviorId: 'D03', start: 2, end: 3, observeUntil: 4, target: 'clear box',
      action: 'Child looks at box.', dialogue: '', response: 'Child glances at mother.' }] };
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
  // First verify simulated/trial mode NEVER calls paid fal.run image endpoint.
  const simApp = express(); simApp.use(express.json());
  let simFalCalls = 0;
  const simSvc = installVideoProduction(simApp, {
    VIDEO_ACCESS_TOKENS: JSON.stringify({ fixture: token }), VIDEO_PRODUCTION_DIR: path.join(dir, 'sim'),
    VIDEO_FFMPEG: tools.ffmpeg, VIDEO_FFPROBE: tools.ffprobe, VIDEO_GUIDED_GEMINI_ENABLED: 'true',
    VIDEO_PROMPT_PROVIDER: 'gemini', VIDEO_PROMPT_MODEL: 'gemini-3.6-flash',
    VIDEO_IMAGE_PROVIDER: 'fal', VIDEO_IMAGE_MODEL: 'fal-ai/flux-2-pro',
    GEMINI_API_KEY: 'gemini-test-fixture-key-123456', FAL_KEY: 'fal-test-fixture-key-123456',
  }, {
    geminiFetch: async (url) => {
      if (new URL(url).host === 'fal.run') { simFalCalls++; throw Error('must_not_call_fal_in_sim'); }
      return Response.json({ candidates: [{ finishReason: 'STOP', content: { parts: [{ text: JSON.stringify(shortPlan) }] } }] });
    },
  });
  const simSrv = simApp.listen(0, '127.0.0.1');
  await new Promise(resolve => simSrv.once('listening', resolve));
  t.after(() => { simSrv.close(); simSvc.close(); });
  const simBase = `http://127.0.0.1:${simSrv.address().port}/api/video-production`;
  const simProj = await (await fetch(simBase + '/guided/projects', { method: 'POST',
    headers: { Authorization: 'Bearer ' + token, 'Content-Type': 'application/json' }, body: JSON.stringify({ request: shortReq, seconds: 4 }) })).json();
  await fetch(simBase + `/guided/projects/${simProj.id}/plan`, { method: 'POST',
    headers: { Authorization: 'Bearer ' + token, 'Content-Type': 'application/json' }, body: '{}' });
  const simImgRes = await fetch(simBase + `/guided/projects/${simProj.id}/image`, { method: 'POST',
    headers: { Authorization: 'Bearer ' + token, 'Content-Type': 'application/json' }, body: '{}' });
  assert.notEqual(simImgRes.status, 200);
  assert.equal(simFalCalls, 0);

  let falImgPost = 0, falImgGet = 0;
  const service = installVideoProduction(app, {
    VIDEO_ACCESS_TOKENS: JSON.stringify({ fixture: token }), VIDEO_PRODUCTION_DIR: dir, VIDEO_FAL_MANIFEST: manifest,
    VIDEO_FFMPEG: tools.ffmpeg, VIDEO_FFPROBE: tools.ffprobe, VIDEO_GUIDED_GEMINI_ENABLED: 'true',
    VIDEO_PROVIDER: 'fal', VIDEO_SOURCE_TRANSPORT: 'inline', VIDEO_EXTERNAL_NETWORK: 'true', VIDEO_GUIDED_LIVE: 'true',
    VIDEO_FAL_ACCOUNT_ID: 'fixture-fal-img', VIDEO_TOTAL_BUDGET_MINOR: '10', VIDEO_IMAGE_COST_MINOR: '5',
    VIDEO_PROMPT_PROVIDER: 'gemini', VIDEO_PROMPT_MODEL: 'gemini-3.8-flash',
    VIDEO_PROMPT_FALLBACK_MODELS: 'gemini-3.6-flash',
    VIDEO_IMAGE_PROVIDER: 'fal', VIDEO_IMAGE_MODEL: 'fal-ai/flux-2-pro',
    GEMINI_API_KEY: 'gemini-test-fixture-key-123456', FAL_KEY: 'fal-test-fixture-key-123456',
  }, {
    falFetch: async () => new Response('{}'),
    geminiFetch: async (url, options = {}) => {
      const target = new URL(url);
      if (target.host === 'generativelanguage.googleapis.com') {
        if (target.pathname.includes('gemini-3.8-flash')) {
          return new Response(JSON.stringify({ error: { code: 503 } }), { status: 503 });
        }
        assert.ok(target.pathname.includes('gemini-3.6-flash'));
        return Response.json({ candidates: [{ finishReason: 'STOP', content: { parts: [{ text: JSON.stringify(shortPlan) }] } }] });
      }
      if (target.host === 'fal.run') {
        falImgPost++;
        assert.equal(target.pathname, '/fal-ai/flux-2-pro');
        assert.equal(options.headers.Authorization, 'Key fal-test-fixture-key-123456');
        const body = JSON.parse(options.body);
        assert.equal(body.image_size, 'landscape_16_9');
        assert.equal(body.output_format, 'png');
        return Response.json({ images: [{ url: 'https://v3.fal.media/files/opening.png' }] });
      }
      assert.equal(target.host, 'v3.fal.media');
      falImgGet++;
      return new Response(frameBytes, { headers: { 'content-type': 'image/png' } });
    },
  });
  const server = app.listen(0, '127.0.0.1');
  await new Promise(resolve => server.once('listening', resolve));
  t.after(() => { server.close(); service.close(); });
  const base = `http://127.0.0.1:${server.address().port}/api/video-production`;
  const call = async (route, body) => {
    const r = await fetch(base + route, { method: body === undefined ? 'GET' : 'POST',
      headers: { Authorization: 'Bearer ' + token, 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
    assert.equal(r.status, 200);
    return r.json();
  };
  const cfg = await call('/guided/config');
  assert.equal(cfg.imageProvider, 'fal');
  assert.equal(cfg.imageModel, 'fal-ai/flux-2-pro');
  assert.equal(cfg.aiReady, true);
  const proj = await call('/guided/projects', { request: shortReq, seconds: 4 });
  await call(`/guided/projects/${proj.id}/plan`, {});
  const withImg = await call(`/guided/projects/${proj.id}/image`, {});
  assert.equal(withImg.referenceImage.origin, 'fal-generated');
  assert.equal(withImg.reservedMinor, 5);
  assert.equal(falImgPost, 1);
  assert.equal(falImgGet, 1);
  // 1st regeneration consumes remaining 5 cents (total 10/10); 2nd regeneration must be blocked by budget!
  const regen = await call(`/guided/projects/${proj.id}/image`, { regenerate: true, revisionNote: 'wider frame' });
  assert.equal(regen.reservedMinor, 10);
  assert.equal(falImgPost, 2);
  const blocked = await fetch(base + `/guided/projects/${proj.id}/image`, { method: 'POST',
    headers: { Authorization: 'Bearer ' + token, 'Content-Type': 'application/json' },
    body: JSON.stringify({ regenerate: true, revisionNote: 'one more' }) });
  assert.notEqual(blocked.status, 200);
  assert.equal(falImgPost, 2);
});

test('180s multi-segment compilePlan splits cleanly without cutting cues and preserves user toy', () => {
  const longReq = { requestVersion: '3.0', behaviors: ['D01', 'D02'].map(behaviorId => ({ behaviorId, cardVersion: '0.2' })),
    ageGroup: { contractVersion: '1.0', id: '24_36' }, sceneContext: 'Deniz plays with wooden cube blocks on the rug.' };
  const longPlan = { duration: 180, characters: 'Deniz on left, mother on right.',
    environment: 'Bright living room with wooden cube blocks on grey rug.',
    opening: 'Deniz looks down at wooden cube blocks with hands resting.',
    cues: [
      { behaviorId: 'D01', start: 40, end: 41, observeUntil: 52, target: 'mother', action: '', dialogue: 'Deniz', response: 'orient' },
      { behaviorId: 'D02', start: 95, end: 96, observeUntil: 108, target: 'blue ball', action: '', dialogue: 'Bak', response: 'orient' },
    ] };
  const compiled = compilePlan(longPlan, longReq, 180);
  // 0..40 + 40..75 + 75..110 + 110..145 + 145..180 because D01 (40..52) straddles 45s.
  assert.equal(compiled.segments.length, 5);
  assert.equal(compiled.segments.reduce((s, seg) => s + seg.duration, 0), 180);
  assert.ok(compiled.segments.every(seg => seg.duration >= 2 && seg.duration <= 45));
  const d01Seg = compiled.segments.find(seg => seg.cues.some(c => c.behaviorId === 'D01'));
  assert.ok(d01Seg && d01Seg.startS <= 40 && d01Seg.endS >= 52);
  assert.doesNotMatch(compiled.imagePrompt, /wooden toy boat/i);
  // Boundary edge case: cue ending at 49 in 50s video must never be sliced by tail-avoidance.
  const tailSegs = buildSegments(50, [{ behaviorId: 'D03', start: 35, end: 36, observeUntil: 49,
    target: 'box', action: 'look', dialogue: '', response: 'orient' }], 'Setup');
  const tailOwner = tailSegs.find(seg => seg.cues.length === 1);
  assert.ok(tailOwner && tailOwner.startS <= 35 && tailOwner.endS >= 49);
  assert.equal(buildSegments(180, [], 'Setup').length, 4);
  assert.equal(buildSegments(90, [], 'Setup').map(s => s.duration).reduce((a, b) => a + b, 0), 90);
});

test('guided archive, segment review, quick accept, timing, and multi-segment chain', { skip: !tools }, async t => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'guided-chain-'));
  const segA = path.join(dir, 'segA.mp4');
  const segB = path.join(dir, 'segB.mp4');
  const frame = path.join(dir, 'frame.png');
  const ff = (...args) => execFileSync(tools.ffmpeg, ['-nostdin', '-v', 'error', '-y', ...args], { windowsHide: true });
  // 25s + 25s = 50s multi-segment auto-chain (fast ultrafast tiny 160x90 video).
  ff('-f', 'lavfi', '-i', 'testsrc2=s=160x90:r=12:d=25', '-f', 'lavfi', '-i', 'sine=frequency=440:sample_rate=48000',
    '-c:v', 'libx264', '-preset', 'ultrafast', '-c:a', 'aac', '-t', '25', segA);
  ff('-f', 'lavfi', '-i', 'testsrc=s=160x90:r=12:d=25', '-f', 'lavfi', '-i', 'sine=frequency=520:sample_rate=48000',
    '-c:v', 'libx264', '-preset', 'ultrafast', '-c:a', 'aac', '-t', '25', segB);
  ff('-i', segA, '-frames:v', '1', frame);

  const req50 = { requestVersion: '3.0', behaviors: [{ behaviorId: 'D03', cardVersion: '0.2' }],
    ageGroup: { contractVersion: '1.0', id: '24_36' }, sceneContext: 'Child plays with wooden cubes and notices clear box.' };
  const plan50 = { duration: 50, characters: 'Child on left, mother on right.', environment: 'Quiet room with cubes.',
    opening: 'Child looks down at cubes.',
    cues: [{ behaviorId: 'D03', start: 30, end: 31, observeUntil: 35, target: 'clear box',
      action: 'Child reaches toward clear box.', dialogue: '', response: 'Child looks at mother.' }] };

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
  const token = 'fixture-chain-token-77777';
  let falPosts = 0;
  const service = installVideoProduction(app, {
    VIDEO_ACCESS_TOKENS: JSON.stringify({ fixture: token }), VIDEO_PRODUCTION_DIR: dir, VIDEO_FAL_MANIFEST: manifest,
    VIDEO_FFMPEG: tools.ffmpeg, VIDEO_FFPROBE: tools.ffprobe, VIDEO_GUIDED_GEMINI_ENABLED: 'true',
    VIDEO_GUIDED_LIVE: 'true', VIDEO_TOTAL_BUDGET_MINOR: '1000', VIDEO_FAL_ACCOUNT_ID: 'fixture-chain',
    VIDEO_PROVIDER: 'fal', VIDEO_SOURCE_TRANSPORT: 'inline', VIDEO_EXTERNAL_NETWORK: 'true',
    GEMINI_API_KEY: 'gemini-test-fixture-key-123456', FAL_KEY: 'fal-test-fixture-key-123456',
  }, {
    geminiFetch: async (url) => {
      if (url.includes('flash-image:')) {
        return Response.json({ candidates: [{ finishReason: 'STOP', content: { parts: [
          { inlineData: { mimeType: 'image/png', data: fs.readFileSync(frame).toString('base64') } },
        ] } }] });
      }
      return Response.json({ candidates: [{ finishReason: 'STOP', content: { parts: [{ text: JSON.stringify(plan50) }] } }] });
    },
    falFetch: async (url, options = {}) => {
      const target = new URL(url);
      if (options.method === 'POST') {
        falPosts++;
        return Response.json({ request_id: 'chain-' + falPosts,
          status_url: `https://queue.fal.run/chain-${falPosts}/status`,
          response_url: `https://queue.fal.run/chain-${falPosts}/result` });
      }
      if (target.pathname.endsWith('/status')) return Response.json({ status: 'COMPLETED' });
      if (target.pathname.endsWith('/result')) {
        return Response.json({ video: { url: `https://fixture.fal.media/${target.pathname.includes('chain-1') ? 'segA' : 'segB'}.mp4` } });
      }
      return new Response(fs.readFileSync(target.pathname.includes('segA') ? segA : segB));
    },
  });
  const server = app.listen(0, '127.0.0.1');
  await new Promise(resolve => server.once('listening', resolve));
  t.after(() => { server.close(); service.close(); });
  const base = `http://127.0.0.1:${server.address().port}/api/video-production`;
  const call = async (route, body) => {
    const r = await fetch(base + route, { method: body === undefined ? 'GET' : 'POST',
      headers: { Authorization: 'Bearer ' + token, 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
    assert.equal(r.status, 200);
    return r.json();
  };

  const proj = await call('/guided/projects', { request: req50, seconds: 50 });
  await call(`/guided/projects/${proj.id}/plan`, {});
  await call(`/guided/projects/${proj.id}/image`, {});
  await call(`/guided/projects/${proj.id}/produce`, { reviewBetweenSegments: true });

  // The first result becomes visible before the next paid submission.
  let rootSnap = await call(`/projects/${proj.id}`);
  let deadline = Date.now() + 25000;
  while (rootSnap.context.guided.autoChain.status === 'running' && Date.now() < deadline) {
    await new Promise(resolve => setTimeout(resolve, 350));
    rootSnap = await call(`/projects/${proj.id}`);
  }
  assert.equal(rootSnap.context.guided.autoChain.status, 'reviewing');
  assert.equal(falPosts, 1);
  const reviewId = rootSnap.operations.at(-1).id;
  assert.equal(rootSnap.context.guided.autoChain.pendingReviewOperationId, reviewId);
  await call(`/guided/projects/${proj.id}/segment-review`, { operationId: reviewId, decision: 'continue' });
  rootSnap = await call(`/projects/${proj.id}`);
  deadline = Date.now() + 25000;
  while (rootSnap.context.guided.autoChain.status === 'running' && Date.now() < deadline) {
    await new Promise(resolve => setTimeout(resolve, 350));
    rootSnap = await call(`/projects/${proj.id}`);
  }
  assert.equal(rootSnap.context.guided.autoChain.status, 'completed');
  assert.equal(falPosts, 2);
  const finalId = rootSnap.context.guided.autoChain.latestProjectId;
  const finalSnap = await call(`/projects/${finalId}`);
  // Final child project itself must reflect completed chain state so mobile unlocks play/accept/download.
  assert.equal(finalSnap.context.guided.autoChain.status, 'completed');
  // Stitched video keeps global cue timestamps (30..35s), NOT segment-local (5..10s).
  assert.equal(finalSnap.context.guided.plan.cues[0].start, 30);
  assert.equal(finalSnap.context.guided.plan.cues[0].observeUntil, 35);
  const finalOp = finalSnap.operations.at(-1);
  assert.equal(finalOp.state, 'REVIEW_REQUIRED');
  assert.equal(finalOp.data.inspection.technicalPassed, true);
  assert.equal(finalOp.data.inspection.behaviorTargets[0].start, 30);
  assert.equal(finalOp.data.inspection.behaviorTargets[0].observeUntil, 35);
  assert.ok(finalOp.data.result.technical.durationSeconds >= 49.5);
  assert.ok(Number.isFinite(finalOp.data.elapsedMs) && finalOp.data.elapsedMs >= 0);

  // Archive returns the single logical entry pointing to the final stitched project.
  const archive = await call('/guided/projects');
  assert.equal(archive.projects.length, 1);
  assert.equal(archive.projects[0].id, finalId);
  assert.equal(archive.projects[0].totalSegments, 2);

  // 1-click quick accept works cleanly on a reviewed guided segment.
  const quickAccepted = await call(`/guided/projects/${proj.id}/accept`, {});
  assert.equal(quickAccepted.operations.at(-1).state, 'ACCEPTED');

  // Detailed clinical review with global timestamps (30..35s) succeeds on the stitched video.
  const reviewed = await call(`/operations/${finalOp.id}/review`, {
    accept: true, inspectionId: finalOp.data.inspection.id, note: 'Global stitched timing verified',
    confidence: 0.9, behaviorMatches: true, orderMatches: true, charactersMatch: true,
    environmentMatches: true, audioRelationMatches: true,
    technicalReview: { noRepetition: true, continuousTimeline: true, transitionMatches: true },
    behaviorFindings: [{ behaviorId: 'D03', decision: 'matches', start: 30, end: 35, note: 'Reached clear box' }],
    observed: { positions: { description: 'child sits on rug' }, continuity: 'seamless', completedEvents: [finalOp.quote.eventId] },
    timestamps: [{ eventId: finalOp.quote.eventId, start: 30, end: 35, finding: 'D03 observed in stitched 50s video' }],
  });
  assert.equal(reviewed.state, 'COMPLETED');
  assert.equal(reviewed.accepted.operationId, finalOp.id);

  const rejected = await call('/guided/projects', { request: req50, seconds: 50 });
  await call(`/guided/projects/${rejected.id}/plan`, {});
  await call(`/guided/projects/${rejected.id}/image`, {});
  const started = await call(`/guided/projects/${rejected.id}/produce`, { reviewBetweenSegments: true });
  await call(`/operations/${started.operations[0].id}/poll`, {});
  let rejectedSnapshot = await call(`/projects/${rejected.id}`);
  deadline = Date.now() + 12000;
  while (rejectedSnapshot.context.guided.autoChain.status === 'running' && Date.now() < deadline) {
    await new Promise(resolve => setTimeout(resolve, 250));
    rejectedSnapshot = await call(`/projects/${rejected.id}`);
  }
  assert.equal(rejectedSnapshot.context.guided.autoChain.status, 'reviewing');
  const rejectionBody = { operationId: rejectedSnapshot.operations[0].id, decision: 'stop' };
  const stopped = await call(`/guided/projects/${rejected.id}/segment-review`, rejectionBody);
  assert.equal(stopped.context.guided.autoChain.stopReason, 'segment_quality_rejected');
  assert.equal(falPosts, 3);
  const stale = await fetch(base + `/guided/projects/${rejected.id}/segment-review`, {
    method: 'POST', headers: { Authorization: 'Bearer ' + token, 'Content-Type': 'application/json' },
    body: JSON.stringify({ ...rejectionBody, decision: 'continue' }),
  });
  assert.equal(stale.status, 409);
  assert.equal(falPosts, 3);
});

test('simulated project cannot trigger live Fal image, provider failure stops auto-chain, and DP/audio handle 90s and silent first segment', { skip: !tools }, async t => {
  // 1. DP buildSegments never creates a <2s tail (e.g. 44+45+1 on 90s).
  const segs90a = buildSegments(90, [
    { behaviorId: 'D01', start: 44, end: 45, observeUntil: 56, target: 'mother', action: '', dialogue: 'Deniz', response: 'orient' },
  ], 'Setup');
  assert.ok(segs90a.every(s => s.duration >= 2 && s.duration <= 45));
  assert.equal(segs90a.reduce((a, b) => a + b.duration, 0), 90);
  const segs90b = buildSegments(90, [
    { behaviorId: 'D03', start: 45, end: 46, observeUntil: 89, target: 'box', action: 'look', dialogue: '', response: 'orient' },
  ], 'Setup');
  assert.deepEqual(segs90b.map(s => s.duration), [45, 45]);

  // 2. Silent first segment passes inspection when dialogue is only scheduled in segment 2.
  const { inspectCandidate } = require('../video_inspection');
  const d01Req50 = { requestVersion: '3.0', behaviors: [{ behaviorId: 'D01', cardVersion: '0.2' }],
    ageGroup: { contractVersion: '1.0', id: '24_36' }, sceneContext: 'Deniz plays calmly then hears name in second half.' };
  const d01Plan50 = compilePlan({
    duration: 50, characters: 'Deniz on left, mother on right.', environment: 'Quiet room.', opening: 'Deniz looks at blocks.',
    cues: [{ behaviorId: 'D01', start: 30, end: 31, observeUntil: 42, target: 'mother', action: '', dialogue: 'Deniz', response: 'orient' }],
  }, d01Req50, 50);
  const seg1Insp = inspectCandidate(
    { simulated: true, events: [{ id: 'e1', action: 'seg1' }] },
    { id: 'q1', type: 'generate', eventId: 'e1', requestedSeconds: d01Plan50.segments[0].duration,
      context: { guided: { plan: d01Plan50 } } },
    { mediaPath: 'x.mp4', hash: 'h1', audioEvidence: { silent: true, peakDb: -90 },
      technical: { decodable: true, durationSeconds: d01Plan50.segments[0].duration,
        uniqueSeconds: d01Plan50.segments[0].duration, fps: 24, width: 854, height: 480, audioChannels: 2,
        freezeChecked: true, freezeDetected: false } },
  );
  assert.equal(seg1Insp.technicalPassed, true);
  assert.equal(seg1Insp.behaviorTargets.length, 0);

  // 3. Old simulated project CANNOT call paid Fal FLUX image after server switches to live Fal mode.
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'guided-audit3-'));
  const token = 'fixture-audit3-token-99999';
  const shortReq = { requestVersion: '3.0', behaviors: [{ behaviorId: 'D03', cardVersion: '0.2' }],
    ageGroup: { contractVersion: '1.0', id: '24_36' }, sceneContext: 'Child plays with wooden cubes.' };
  const shortPlan = { duration: 4, characters: 'Child on left, mother on right.', environment: 'Quiet room.',
    opening: 'Child looks down at cubes.',
    cues: [{ behaviorId: 'D03', start: 2, end: 3, observeUntil: 4, target: 'clear box',
      action: 'Child looks at box.', dialogue: '', response: 'Child glances at mother.' }] };
  const simApp = express(); simApp.use(express.json());
  const simSvc = installVideoProduction(simApp, {
    VIDEO_ACCESS_TOKENS: JSON.stringify({ fixture: token }), VIDEO_PRODUCTION_DIR: dir,
    VIDEO_FFMPEG: tools.ffmpeg, VIDEO_FFPROBE: tools.ffprobe, VIDEO_GUIDED_GEMINI_ENABLED: 'true',
    GEMINI_API_KEY: 'gemini-test-fixture-key-123456',
  }, {
    geminiFetch: async () => Response.json({ candidates: [{ finishReason: 'STOP', content: { parts: [{ text: JSON.stringify(shortPlan) }] } }] }),
  });
  const simSrv = simApp.listen(0, '127.0.0.1');
  await new Promise(resolve => simSrv.once('listening', resolve));
  const simBase = `http://127.0.0.1:${simSrv.address().port}/api/video-production`;
  const simProj = await (await fetch(simBase + '/guided/projects', { method: 'POST',
    headers: { Authorization: 'Bearer ' + token, 'Content-Type': 'application/json' },
    body: JSON.stringify({ request: shortReq, seconds: 4 }) })).json();
  await fetch(simBase + `/guided/projects/${simProj.id}/plan`, { method: 'POST',
    headers: { Authorization: 'Bearer ' + token, 'Content-Type': 'application/json' }, body: '{}' });
  simSrv.close(); simSvc.close();

  // Reopen the SAME storage directory in LIVE Fal mode + run segment-2 provider failure chain test.
  const segA = path.join(dir, 'segA.mp4');
  const frame = path.join(dir, 'frame.png');
  const ff = (...args) => execFileSync(tools.ffmpeg, ['-nostdin', '-v', 'error', '-y', ...args], { windowsHide: true });
  ff('-f', 'lavfi', '-i', 'testsrc2=s=160x90:r=12:d=25', '-f', 'lavfi', '-i', 'sine=frequency=440:sample_rate=48000',
    '-c:v', 'libx264', '-preset', 'ultrafast', '-c:a', 'aac', '-t', '25', segA);
  ff('-i', segA, '-frames:v', '1', frame);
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
  const plan50 = { duration: 50, characters: 'Child on left, mother on right.', environment: 'Quiet room.',
    opening: 'Child looks at cubes.',
    cues: [{ behaviorId: 'D03', start: 30, end: 31, observeUntil: 35, target: 'clear box',
      action: 'Child reaches toward clear box.', dialogue: '', response: 'Child looks at mother.' }] };
  let falImgCalls = 0, falVideoPosts = 0;
  const liveApp = express(); liveApp.use(express.json());
  const liveSvc = installVideoProduction(liveApp, {
    VIDEO_ACCESS_TOKENS: JSON.stringify({ fixture: token }), VIDEO_PRODUCTION_DIR: dir, VIDEO_FAL_MANIFEST: manifest,
    VIDEO_FFMPEG: tools.ffmpeg, VIDEO_FFPROBE: tools.ffprobe, VIDEO_GUIDED_GEMINI_ENABLED: 'true',
    VIDEO_PROVIDER: 'fal', VIDEO_SOURCE_TRANSPORT: 'inline', VIDEO_EXTERNAL_NETWORK: 'true', VIDEO_GUIDED_LIVE: 'true',
    VIDEO_FAL_ACCOUNT_ID: 'live-audit3', VIDEO_TOTAL_BUDGET_MINOR: '1000', VIDEO_IMAGE_COST_MINOR: '5',
    VIDEO_IMAGE_PROVIDER: 'fal', VIDEO_IMAGE_MODEL: 'fal-ai/flux-2-pro',
    GEMINI_API_KEY: 'gemini-test-fixture-key-123456', FAL_KEY: 'fal-test-fixture-key-123456',
  }, {
    geminiFetch: async (url) => {
      const target = new URL(url);
      if (target.host === 'fal.run') {
        falImgCalls++;
        return Response.json({ images: [{ url: 'https://v3.fal.media/files/opening.png' }] });
      }
      if (target.host === 'v3.fal.media') return new Response(fs.readFileSync(frame), { headers: { 'content-type': 'image/png' } });
      return Response.json({ candidates: [{ finishReason: 'STOP', content: { parts: [{ text: JSON.stringify(plan50) }] } }] });
    },
    falFetch: async (url, options = {}) => {
      const target = new URL(url);
      if (options.method === 'POST') {
        falVideoPosts++;
        return Response.json({ request_id: 'fail2-' + falVideoPosts,
          status_url: `https://queue.fal.run/fail2-${falVideoPosts}/status`,
          response_url: `https://queue.fal.run/fail2-${falVideoPosts}/result` });
      }
      if (target.pathname.endsWith('/status')) {
        return Response.json({ status: target.pathname.includes('fail2-2') ? 'FAILED' : 'COMPLETED' });
      }
      if (target.pathname.endsWith('/result')) return Response.json({ video: { url: 'https://fixture.fal.media/segA.mp4' } });
      return new Response(fs.readFileSync(segA));
    },
  });
  const liveSrv = liveApp.listen(0, '127.0.0.1');
  await new Promise(resolve => liveSrv.once('listening', resolve));
  t.after(() => { liveSrv.close(); liveSvc.close(); });
  const liveBase = `http://127.0.0.1:${liveSrv.address().port}/api/video-production`;

  // Old simulated project MUST fail closed with video_provider_changed and 0 Fal image calls.
  const oldImgRes = await fetch(liveBase + `/guided/projects/${simProj.id}/image`, { method: 'POST',
    headers: { Authorization: 'Bearer ' + token, 'Content-Type': 'application/json' }, body: '{}' });
  assert.notEqual(oldImgRes.status, 200);
  assert.equal((await oldImgRes.json()).code, 'video_provider_changed');
  assert.equal(falImgCalls, 0);

  // 4. Provider terminal FAILED on segment 2 MUST stop autoChain on BOTH root and segment-2 child project.
  const call = async (route, body) => {
    const r = await fetch(liveBase + route, { method: body === undefined ? 'GET' : 'POST',
      headers: { Authorization: 'Bearer ' + token, 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
    assert.equal(r.status, 200);
    return r.json();
  };
  const liveProj = await call('/guided/projects', { request: shortReq, seconds: 50 });
  await call(`/guided/projects/${liveProj.id}/plan`, {});
  await call(`/guided/projects/${liveProj.id}/image`, {});
  await call(`/guided/projects/${liveProj.id}/produce`, {});
  let rootSnap = await call(`/projects/${liveProj.id}`);
  const deadline = Date.now() + 20000;
  while (rootSnap.context.guided.autoChain.status === 'running' && Date.now() < deadline) {
    await new Promise(resolve => setTimeout(resolve, 300));
    rootSnap = await call(`/projects/${liveProj.id}`);
  }
  assert.equal(rootSnap.context.guided.autoChain.status, 'stopped');
  assert.equal(rootSnap.context.guided.autoChain.stopReason, 'segment_provider_failed');
  const childId = rootSnap.context.guided.autoChain.latestProjectId;
  const childSnap = await call(`/projects/${childId}`);
  assert.equal(childSnap.context.guided.autoChain.status, 'stopped');
  assert.equal(childSnap.operations.at(-1).state, 'FAILED');

  // 5. Lost Fal response (SUBMISSION_UNKNOWN) during segment-2 auto-submission MUST ALSO stop autoChain on both root and child.
  const dir2 = fs.mkdtempSync(path.join(os.tmpdir(), 'guided-subunk-'));
  let postCount2 = 0;
  const unkApp = express(); unkApp.use(express.json());
  const unkSvc = installVideoProduction(unkApp, {
    VIDEO_ACCESS_TOKENS: JSON.stringify({ fixture: token }), VIDEO_PRODUCTION_DIR: dir2, VIDEO_FAL_MANIFEST: manifest,
    VIDEO_FFMPEG: tools.ffmpeg, VIDEO_FFPROBE: tools.ffprobe, VIDEO_GUIDED_GEMINI_ENABLED: 'true',
    VIDEO_PROVIDER: 'fal', VIDEO_SOURCE_TRANSPORT: 'inline', VIDEO_EXTERNAL_NETWORK: 'true', VIDEO_GUIDED_LIVE: 'true',
    VIDEO_FAL_ACCOUNT_ID: 'live-subunk', VIDEO_TOTAL_BUDGET_MINOR: '1000', VIDEO_IMAGE_COST_MINOR: '5',
    VIDEO_IMAGE_PROVIDER: 'fal', VIDEO_IMAGE_MODEL: 'fal-ai/flux-2-pro',
    GEMINI_API_KEY: 'gemini-test-fixture-key-123456', FAL_KEY: 'fal-test-fixture-key-123456',
  }, {
    geminiFetch: async (url) => {
      const target = new URL(url);
      if (target.host === 'fal.run') return Response.json({ images: [{ url: 'https://v3.fal.media/files/opening.png' }] });
      if (target.host === 'v3.fal.media') return new Response(fs.readFileSync(frame), { headers: { 'content-type': 'image/png' } });
      return Response.json({ candidates: [{ finishReason: 'STOP', content: { parts: [{ text: JSON.stringify(plan50) }] } }] });
    },
    falFetch: async (url, options = {}) => {
      const target = new URL(url);
      if (options.method === 'POST') {
        postCount2++;
        if (postCount2 === 2) throw new Error('network_response_lost');
        return Response.json({ request_id: 'unk-1',
          status_url: 'https://queue.fal.run/unk-1/status',
          response_url: 'https://queue.fal.run/unk-1/result' });
      }
      if (target.pathname.endsWith('/status')) return Response.json({ status: 'COMPLETED' });
      if (target.pathname.endsWith('/result')) return Response.json({ video: { url: 'https://fixture.fal.media/segA.mp4' } });
      return new Response(fs.readFileSync(segA));
    },
  });
  const unkSrv = unkApp.listen(0, '127.0.0.1');
  await new Promise(resolve => unkSrv.once('listening', resolve));
  t.after(() => { unkSrv.close(); unkSvc.close(); });
  const unkBase = `http://127.0.0.1:${unkSrv.address().port}/api/video-production`;
  const callUnk = async (route, body) => {
    const r = await fetch(unkBase + route, { method: body === undefined ? 'GET' : 'POST',
      headers: { Authorization: 'Bearer ' + token, 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
    assert.equal(r.status, 200);
    return r.json();
  };
  const unkProj = await callUnk('/guided/projects', { request: shortReq, seconds: 50 });
  await callUnk(`/guided/projects/${unkProj.id}/plan`, {});
  await callUnk(`/guided/projects/${unkProj.id}/image`, {});
  await callUnk(`/guided/projects/${unkProj.id}/produce`, {});
  let unkRoot = await callUnk(`/projects/${unkProj.id}`);
  const deadline2 = Date.now() + 20000;
  while (unkRoot.context.guided.autoChain.status === 'running' && Date.now() < deadline2) {
    await new Promise(resolve => setTimeout(resolve, 300));
    unkRoot = await callUnk(`/projects/${unkProj.id}`);
  }
  assert.equal(unkRoot.context.guided.autoChain.status, 'stopped');
  assert.equal(unkRoot.context.guided.autoChain.stopReason, 'segment_submission_unknown');
  const unkChild = await callUnk(`/projects/${unkRoot.context.guided.autoChain.latestProjectId}`);
  assert.equal(unkChild.context.guided.autoChain.status, 'stopped');
  assert.equal(unkChild.operations.at(-1).state, 'SUBMISSION_UNKNOWN');
});

test('compilePlan requires spoken Turkish dialogue for D08, enforces stepped-back wide framing, and summarizeTranscriptWords filters low-confidence ASR noise', () => {
  const d08Req = {
    requestVersion: '3.0',
    behaviors: [{ behaviorId: 'D08', cardVersion: '0.2' }],
    ageGroup: { contractVersion: '1.0', id: '24_36' },
    sceneContext: 'Child and aunt play with a toy car at a low table.',
  };
  const baseD08Plan = {
    duration: 20,
    characters: 'Child at center-front, aunt seated to the right.',
    roomBackground: 'Bright playroom corner with low wooden kids table.',
    environment: 'One small blue toy car directly in front of the child.',
    opening: 'Child sits upright looking at the blue toy car while aunt rests hands on table.',
    cues: [{
      behaviorId: 'D08', start: 4, end: 6, observeUntil: 17, target: 'blue toy car',
      action: 'Aunt keeps both hands still on the table and speaks calmly.',
      dialogue: 'Arabayı bana ver',
      response: 'Child picks up the blue toy car upright and hands it to the aunt.',
    }],
  };
  const compiled = compilePlan(baseD08Plan, d08Req, 20);
  assert.match(compiled.imagePrompt, /Wide 16:9 candid photo stepped well back/);
  assert.match(compiled.segments[0].videoPrompt, /Fixed wide 16:9 candid shot stepped well back/);
  assert.match(compiled.segments[0].videoPrompt, /"Arabayı bana ver"/);
  assert.ok(compiled.imagePrompt.split(/\s+/).length <= 220, `imagePrompt words: ${compiled.imagePrompt.split(/\s+/).length}`);
  assert.ok(compiled.segments[0].videoPrompt.split(/\s+/).length <= 520, `seg0 words: ${compiled.segments[0].videoPrompt.split(/\s+/).length}`);
  assert.throws(
    () => compilePlan({ ...baseD08Plan, cues: [{ ...baseD08Plan.cues[0], dialogue: '' }] }, d08Req, 20),
    /guided_instruction_call_invalid/,
  );
  assert.throws(
    () => compilePlan({ ...baseD08Plan, cues: [{ ...baseD08Plan.cues[0], dialogue: '   ... ' }] }, d08Req, 20),
    /guided_instruction_call_invalid/,
  );

  // Whisper silence-hallucination filter: keep soft expected cues, drop ultra-low-confidence noise and zero-duration silence tails, keep real unexpected speech.
  const audio = summarizeTranscriptWords([
    { text: '1 .5', start: 1.0, end: 1.4, confidence: 0.037 },
    { text: 'cm', start: 1.4, end: 1.6, confidence: 0.04 },
    { text: 'Zeynep', start: 5.1, end: 5.7, confidence: 0.15 },
    { text: 'abone', start: 12.0, end: 12.5, confidence: 0.14 },
    { text: 'Bak', start: 23.2, end: 23.6, confidence: 0.82 },
    { text: 'hayır', start: 30.0, end: 30.5, confidence: 0.88 },
    { text: 'kek,', start: 89.78, end: 89.78, confidence: 0.96 },
    { text: 'kek.', start: 89.78, end: 89.82, confidence: 0.97 },
    { text: '-5 adet', start: 130.66, end: 130.66, confidence: 0.91 },
  ], [
    { behaviorId: 'D01', start: 5, end: 6, dialogue: 'Zeynep' },
    { behaviorId: 'D02', start: 23, end: 25, dialogue: 'Bak' },
  ]);
  assert.equal(audio.transcript, 'Zeynep Bak hayır');
  assert.deepEqual(audio.unexpectedWords.map(w => w.text), ['hayır']);
  assert.equal(audio.cues[0].occurrences.length, 1);
  assert.equal(audio.cues[0].inWindow, 1);
  assert.equal(audio.cues[1].occurrences.length, 1);
  assert.equal(audio.cues[1].inWindow, 1);

  // Stitched continuation tolerance: 0.20s xfade + 0.25s clip jitter (89.55s vs 90s) passes; 1.0s short (89.0s) fails.
  const simProj = { simulated: true, accepted: null, events: [{ id: 'ev1', action: 'test' }] };
  const stitchedQuote = {
    id: 'q1', type: 'generate', eventId: 'ev1', requestedSeconds: 45, durationToleranceSeconds: 0.25,
    sourceHash: null, sourceVersion: null,
    context: { guided: { continuationOf: { seconds: 45 }, plan: { contractVersion: 2, cues: [] } } },
  };
  const makeRes = dur => ({
    mediaPath: 'virtual.mp4', hash: 'abc',
    technical: { decodable: true, fps: 24, width: 1024, height: 576, audioChannels: 2,
      durationSeconds: dur, uniqueSeconds: dur, freezeChecked: true, freezeDetected: false },
  });
  assert.equal(inspectCandidate(simProj, stitchedQuote, makeRes(89.55)).technicalPassed, true);
  assert.equal(inspectCandidate(simProj, stitchedQuote, makeRes(89.0)).technicalPassed, false);

  // Boundary-straddling ambientBeat (44–47s across 45s boundary) is clamped once into its majority segment (seg 1: 0–2s), never dropped or duplicated.
  const boundarySegs = buildSegments(90, [], 'setup', 'cont', [
    { start: 44, end: 47, action: 'Aunt takes a calm sip of tea.' },
  ]);
  assert.equal(boundarySegs.length, 2);
  assert.doesNotMatch(boundarySegs[0].videoPrompt, /calm sip of tea/);
  assert.match(boundarySegs[1].videoPrompt, /Quiet play at 0–2 s: Aunt takes a calm sip of tea\./);

  // D02 immovable-target lock, lively everyday ambience (no imaginary water sounds), and >12 ambientBeats across 180s.
  const lively180 = compilePlan({
    duration: 180,
    characters: 'Toddler at center-front, father on left, mother on right.',
    roomBackground: 'Warm kitchen nook with wooden shelf on far wall.',
    environment: 'Red toy car in front of child; yellow duck on right corner of kitchen shelf.',
    opening: 'Child sits upright playing with the red toy car while father and mother watch warmly.',
    cues: [
      { behaviorId: 'D01', start: 5, end: 6, observeUntil: 16, target: 'father', action: '', dialogue: 'Kaan', response: 'orient' },
      { behaviorId: 'D02', start: 50, end: 52, observeUntil: 63, target: 'yellow duck on the right corner of the kitchen shelf', action: '', dialogue: 'Bak', response: 'orient' },
    ],
    ambientBeats: Array.from({ length: 14 }, (_, i) => {
      const start = i < 2 ? 20 + i * 8 : 70 + (i - 2) * 8;
      return { start, end: start + 3, action: `Beat ${i + 1}: parent shifts posture and follows play warmly.` };
    }),
  }, request, 180);
  assert.equal(lively180.segments.length, 4);
  assert.equal(lively180.ambientBeats.length, 14);
  assert.match(lively180.segments[1].videoPrompt, /firmly resting, immovable yellow duck on the right corner of the kitchen shelf/);
  assert.match(lively180.segments[1].videoPrompt, /never rolls, wobbles, or shifts on its own/i);
  assert.match(lively180.segments[0].videoPrompt, /genuinely alive and expressive/i);
  assert.match(lively180.segments[0].videoPrompt, /natural everyday room acoustics/i);
  assert.match(lively180.segments[0].videoPrompt, /One continuous static camera shot: no cuts/i);
  assert.doesNotMatch(lively180.segments[0].videoPrompt, /water|pouring/i);
  assert.match(lively180.segments[0].videoPrompt, /warm, clear everyday Turkish/i);
  assert.match(lively180.segments[3].videoPrompt, /Beat 14:/);
});

test('downloadMedia removes partial temp file when stream fails mid-download', async () => {
  const { downloadMedia } = require('../video_fal_provider');
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'download-partial-'));
  try {
    const brokenFetch = async () => ({
      ok: true,
      body: {
        async *[Symbol.asyncIterator]() {
          yield Buffer.from('partial-bytes');
          throw new Error('stream_reset');
        },
      },
    });
    await assert.rejects(() => downloadMedia('https://v3.fal.media/clip.mp4', dir, 'op-abort', brokenFetch), /stream_reset/);
    assert.deepEqual(fs.readdirSync(dir), []);
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test('guided /plan falls back on transient Gemini 429 and /image auto-translates Turkish revision notes while skipping English notes', { skip: !tools }, async t => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'guided-tr-note-'));
  const frame = path.join(dir, 'frame.png');
  execFileSync(tools.ffmpeg, ['-nostdin', '-v', 'error', '-y', '-f', 'lavfi', '-i', 'color=c=skyblue:s=320x180:d=1',
    '-frames:v', '1', frame], { windowsHide: true });
  const app = express(); app.use(express.json());
  const token = 'fixture-tr-fallback-token-777';
  const geminiUrls = [];
  const falImagePrompts = [];
  let translateCalls = 0;
  const service = installVideoProduction(app, {
    VIDEO_ACCESS_TOKENS: JSON.stringify({ fixture: token }), VIDEO_PRODUCTION_DIR: dir,
    VIDEO_FFMPEG: tools.ffmpeg, VIDEO_FFPROBE: tools.ffprobe, VIDEO_GUIDED_GEMINI_ENABLED: 'true',
    VIDEO_PROMPT_PROVIDER: 'gemini', VIDEO_PROMPT_MODEL: 'gemini-primary-test',
    VIDEO_PROMPT_FALLBACK_MODELS: 'gemini-fallback-test',
    VIDEO_IMAGE_PROVIDER: 'gemini', VIDEO_IMAGE_MODEL: 'gemini-image-test',
    GEMINI_API_KEY: 'gemini-test-fixture-key-123456',
  }, {
    geminiFetch: async (url, options) => {
      geminiUrls.push(url);
      const body = JSON.parse(options.body);
      if (url.includes('gemini-primary-test:')) {
        const sysText = body.systemInstruction?.parts?.[0]?.text || '';
        if (sysText.includes('Translate this short Turkish')) translateCalls++;
        return new Response('rate limited', { status: 429 });
      }
      if (url.includes('gemini-fallback-test:')) {
        const sysText = body.systemInstruction?.parts?.[0]?.text || '';
        if (sysText.includes('Translate this short Turkish')) {
          return Response.json({ candidates: [{ finishReason: 'STOP', content: { parts: [
            { text: 'Pull camera back and move the blue bucket in front of the child.' },
          ] } }] });
        }
        return Response.json({ candidates: [{ finishReason: 'STOP', content: { parts: [{ text: JSON.stringify(plan) }] } }] });
      }
      falImagePrompts.push(body.contents[0].parts[0].text);
      return Response.json({ candidates: [{ finishReason: 'STOP', content: { parts: [
        { inlineData: { mimeType: 'image/png', data: fs.readFileSync(frame).toString('base64') } },
      ] } }] });
    },
  });
  const server = app.listen(0, '127.0.0.1');
  await new Promise(resolve => server.once('listening', resolve));
  t.after(() => { server.close(); service.close(); });
  const base = `http://127.0.0.1:${server.address().port}/api/video-production`;
  const call = async (route, body) => {
    const r = await fetch(base + route, { method: 'POST',
      headers: { Authorization: 'Bearer ' + token, 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
    assert.equal(r.status, 200);
    return r.json();
  };
  const proj = await call('/guided/projects', { request, seconds: 32 });
  const planned = await call(`/guided/projects/${proj.id}/plan`, {});
  assert.equal(planned.context.guided.promptModel, 'gemini-fallback-test');
  assert.ok(geminiUrls.some(u => u.includes('gemini-primary-test:')));
  assert.ok(geminiUrls.some(u => u.includes('gemini-fallback-test:')));

  await call(`/guided/projects/${proj.id}/image`, {});
  assert.equal(translateCalls, 0);

  // Turkish revision note falls back from 429 primary to fallback model cleanly, front-loads in FLUX prompt, and stores user note.
  const trImg = await call(`/guided/projects/${proj.id}/image`, {
    regenerate: true, revisionNote: 'Kamerayı biraz geri çek, mavi kova çocuğun önünde olsun.',
  });
  assert.equal(translateCalls, 1);
  assert.ok(falImagePrompts[1].startsWith('Visual framing refinement'), falImagePrompts[1].slice(0, 80));
  assert.match(falImagePrompts[1], /Pull camera back and move the blue bucket in front of the child/);
  assert.equal(trImg.context.guided.imageRevisions[0], 'Kamerayı biraz geri çek, mavi kova çocuğun önünde olsun.');

  // English revision note (including name "Al") skips translation (zero extra LLM call).
  await call(`/guided/projects/${proj.id}/image`, {
    regenerate: true, revisionNote: 'Step camera slightly wider so Al stays inside the right edge.',
  });
  assert.equal(translateCalls, 1);
  assert.match(falImagePrompts[2], /Step camera slightly wider so Al stays inside/);
});

test('retrying a provider-failed segment resumes multi-segment autoChain and repeated behaviorIds pass researcher review', { skip: !tools }, async t => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'guided-chain-retry-'));
  const frame = path.join(dir, 'frame.png');
  const segA = path.join(dir, 'segA.mp4');
  const segB = path.join(dir, 'segB.mp4');
  const ff = (...args) => execFileSync(tools.ffmpeg, ['-nostdin', '-v', 'error', '-y', ...args], { windowsHide: true });
  ff('-f', 'lavfi', '-i', 'testsrc2=s=320x180:r=24:d=25', '-f', 'lavfi', '-i', 'sine=frequency=440:sample_rate=48000',
    '-c:v', 'libx264', '-preset', 'ultrafast', '-c:a', 'aac', '-t', '25', segA);
  ff('-f', 'lavfi', '-i', 'testsrc=s=320x180:r=24:d=25', '-f', 'lavfi', '-i', 'sine=frequency=520:sample_rate=48000',
    '-c:v', 'libx264', '-preset', 'ultrafast', '-c:a', 'aac', '-t', '25', segB);
  ff('-i', segA, '-frames:v', '1', frame);
  const manifest = path.join(dir, 'manifest.json');
  const now = Date.now();
  fs.writeFileSync(manifest, JSON.stringify({ generate: {
    endpoint: 'alibaba/happy-wan/image-to-video', schemaVerifiedAt: now, fallbackVerifiedAt: now,
    outputMode: 'full', imageParameter: 'start_image_url', minSeconds: 2, maxSeconds: 45,
    durationParameter: 'duration', resultPath: 'video.url', parameters: {},
    schema: { type: 'object', required: ['duration', 'prompt', 'start_image_url'], properties: {
      duration: { type: 'integer', minimum: 2, maximum: 45 }, prompt: { type: 'string' }, start_image_url: { type: 'string' },
    } }, price: { bounded: true, currency: 'USD', basis: 'addedSeconds', estimateMinorPerUnit: 2,
      ceilingMinorPerUnit: 2, pricedAt: now, expiresAt: now + 180000 },
  } }));
  const plan50 = {
    duration: 50,
    characters: 'Child at center, mother on right.',
    roomBackground: 'Bright living room with rug.',
    environment: 'Wooden blocks in front of child.',
    opening: 'Child sits upright looking at blocks.',
    cues: [
      { behaviorId: 'D01', start: 4, end: 5, observeUntil: 16, target: 'mother', action: '', dialogue: 'Deniz', response: 'orient' },
      { behaviorId: 'D02', start: 30, end: 31, observeUntil: 43, target: 'red ball', action: '', dialogue: 'Bak', response: 'orient' },
    ],
  };
  const token = 'fixture-chain-retry-token-888';
  let postCount = 0;
  const app = express(); app.use(express.json());
  const service = installVideoProduction(app, {
    VIDEO_ACCESS_TOKENS: JSON.stringify({ fixture: token }), VIDEO_PRODUCTION_DIR: dir, VIDEO_FAL_MANIFEST: manifest,
    VIDEO_FFMPEG: tools.ffmpeg, VIDEO_FFPROBE: tools.ffprobe, VIDEO_GUIDED_GEMINI_ENABLED: 'true',
    VIDEO_PROVIDER: 'fal', VIDEO_SOURCE_TRANSPORT: 'inline', VIDEO_EXTERNAL_NETWORK: 'true', VIDEO_GUIDED_LIVE: 'true',
    VIDEO_FAL_ACCOUNT_ID: 'live-retry-chain', VIDEO_TOTAL_BUDGET_MINOR: '1000', VIDEO_IMAGE_COST_MINOR: '5',
    VIDEO_IMAGE_PROVIDER: 'fal', VIDEO_IMAGE_MODEL: 'fal-ai/flux-2-pro',
    GEMINI_API_KEY: 'gemini-test-fixture-key-123456', FAL_KEY: 'fal-test-fixture-key-123456',
  }, {
    geminiFetch: async (url) => {
      const target = new URL(url);
      if (target.host === 'fal.run') return Response.json({ images: [{ url: 'https://v3.fal.media/files/opening.png' }] });
      if (target.host === 'v3.fal.media') return new Response(fs.readFileSync(frame), { headers: { 'content-type': 'image/png' } });
      return Response.json({ candidates: [{ finishReason: 'STOP', content: { parts: [{ text: JSON.stringify(plan50) }] } }] });
    },
    falFetch: async (url, options = {}) => {
      const target = new URL(url);
      if (options.method === 'POST') {
        postCount++;
        return Response.json({ request_id: 'cr-' + postCount,
          status_url: `https://queue.fal.run/cr-${postCount}/status`,
          response_url: `https://queue.fal.run/cr-${postCount}/result` });
      }
      if (target.pathname.endsWith('/status')) {
        // First attempt of segment 1 fails definitively; retry (cr-2) and segment 2 (cr-3) succeed.
        return Response.json(target.pathname.includes('cr-1')
          ? { status: 'COMPLETED', error: 'transient_runner_fail' }
          : { status: 'COMPLETED' });
      }
      if (target.pathname.endsWith('/result')) {
        const clip = target.pathname.includes('cr-3') ? 'segB.mp4' : 'segA.mp4';
        return Response.json({ video: { url: `https://fixture.fal.media/${clip}` } });
      }
      return new Response(fs.readFileSync(target.pathname.endsWith('segB.mp4') ? segB : segA));
    },
  });
  const srv = app.listen(0, '127.0.0.1');
  await new Promise(resolve => srv.once('listening', resolve));
  t.after(() => { srv.close(); service.close(); });
  const base = `http://127.0.0.1:${srv.address().port}/api/video-production`;
  const call = async (route, body) => {
    const r = await fetch(base + route, { method: body === undefined ? 'GET' : 'POST',
      headers: { Authorization: 'Bearer ' + token, 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
    assert.equal(r.status, 200, `Expected 200 for ${route}, got ${r.status}`);
    return r.json();
  };
  const proj = await call('/guided/projects', { request, seconds: 50, budgetMinor: 500 });
  await call(`/guided/projects/${proj.id}/plan`, {});
  await call(`/guided/projects/${proj.id}/image`, {});
  await call(`/guided/projects/${proj.id}/produce`, {});
  let snap = await call(`/projects/${proj.id}`);
  const d1 = Date.now() + 20000;
  while (snap.context.guided.autoChain.status === 'running' && Date.now() < d1) {
    await new Promise(r => setTimeout(r, 300));
    snap = await call(`/projects/${proj.id}`);
  }
  assert.equal(snap.context.guided.autoChain.status, 'stopped');
  assert.equal(snap.context.guided.autoChain.stopReason, 'segment_provider_failed');

  // Explicit retry reactivates autoChain so BOTH segment 1 and segment 2 complete cleanly.
  await call(`/guided/projects/${proj.id}/produce`, { retry: true });
  const d2 = Date.now() + 25000;
  while (Date.now() < d2) {
    snap = await call(`/projects/${proj.id}`);
    if (snap.context.guided.autoChain.status === 'completed') break;
    await new Promise(r => setTimeout(r, 300));
  }
  assert.equal(snap.context.guided.autoChain.status, 'completed');
  assert.equal(snap.context.guided.autoChain.segmentIds.length, 2);
  assert.equal(postCount, 3);

  // Repeated behaviorIds (as in 3x45 template mode) accept two distinct ordered behaviorFindings in researcher review.
  const finalId = snap.context.guided.autoChain.latestProjectId;
  const finalSnap = await call(`/projects/${finalId}`);
  const finalOp = finalSnap.operations.at(-1);
  // Simulate repeated D01 targets on the quote (as in template mode's two D01 trials).
  const row = service.db.prepare('SELECT quote FROM operations WHERE id=?').get(finalOp.id);
  const patchedQuote = JSON.parse(row.quote);
  patchedQuote.context.guided.plan.cues = [
    { behaviorId: 'D01', start: 4, end: 5, observeUntil: 16, target: 'mother', dialogue: 'Deniz' },
    { behaviorId: 'D01', start: 30, end: 31, observeUntil: 43, target: 'mother', dialogue: 'Deniz' },
  ];
  service.db.exec('DROP TRIGGER IF EXISTS immutable_quote');
  service.db.prepare('UPDATE operations SET quote=? WHERE id=?').run(JSON.stringify(patchedQuote), finalOp.id);
  // Flutter VideoProductionReview computes timestamps from min(start)..max(end) across ALL stitched cues (e.g. 5..36s).
  // Stitched autoChain review must accept start=5s while still rejecting end <= previous (e.g. 5..20s).
  const badRangeRes = await fetch(base + `/operations/${finalOp.id}/review`, {
    method: 'POST',
    headers: { Authorization: 'Bearer ' + token, 'Content-Type': 'application/json' },
    body: JSON.stringify({
      accept: true, inspectionId: finalOp.data.inspection.id, note: 'Missing segment 2 coverage',
      confidence: 0.9, behaviorMatches: true, orderMatches: true, charactersMatch: true,
      environmentMatches: true, audioRelationMatches: true,
      technicalReview: { noRepetition: true, continuousTimeline: true, transitionMatches: true },
      observed: { positions: { description: 'ok' }, continuity: 'ok', completedEvents: [finalOp.quote.eventId] },
      timestamps: [{ eventId: finalOp.quote.eventId, start: 5, end: 20, finding: 'only seg 1' }],
      behaviorFindings: [
        { behaviorId: 'D01', decision: 'matches', start: 5, end: 10, note: 'First call orient' },
        { behaviorId: 'D01', decision: 'matches', start: 31, end: 36, note: 'Second call orient' },
      ],
    }),
  });
  assert.equal(badRangeRes.status, 409);
  assert.equal((await badRangeRes.json()).code, 'event_evidence_required');

  const reviewed = await call(`/operations/${finalOp.id}/review`, {
    accept: true, inspectionId: finalOp.data.inspection.id, note: 'Repeated D01 verified',
    confidence: 0.9, behaviorMatches: true, orderMatches: true, charactersMatch: true,
    environmentMatches: true, audioRelationMatches: true,
    technicalReview: { noRepetition: true, continuousTimeline: true, transitionMatches: true },
    observed: { positions: { description: 'ok' }, continuity: 'ok', completedEvents: [finalOp.quote.eventId] },
    timestamps: [{ eventId: finalOp.quote.eventId, start: 5, end: 36, finding: 'ok' }],
    behaviorFindings: [
      { behaviorId: 'D01', decision: 'matches', start: 5, end: 10, note: 'First call orient' },
      { behaviorId: 'D01', decision: 'matches', start: 31, end: 36, note: 'Second call orient' },
    ],
  });
  assert.equal(reviewed.state, 'COMPLETED');
});

test('behaviorProfiles enforce atypical/uncertain D01-D10 outcomes without clinical labels and recover from Gemini fetch TypeError', async t => {
  // 1. All 10 cards (D01-D10) cover tipik/atipik/belirsiz with zero diagnostic labels; D07 atipik requires child looking at adult.
  for (let i = 1; i <= 10; i++) {
    const id = `D${String(i).padStart(2, '0')}`;
    assert.ok(CARD_PROFILE_GUIDANCE[id], `missing guidance for ${id}`);
    for (const prof of ['tipik', 'atipik', 'belirsiz']) {
      const txt = CARD_PROFILE_GUIDANCE[id][prof];
      assert.ok(typeof txt === 'string' && txt.length > 20, `missing ${id}:${prof}`);
      assert.doesNotMatch(txt, /\b(autis\w*|atypical|neurodivergent|developmental delay|disorder|diagnos\w*|unhealthy|impaired)\b/i);
    }
  }
  assert.match(CARD_PROFILE_GUIDANCE.D07.atipik, /looks directly toward the adult's face/i);
  assert.match(CARD_PROFILE_GUIDANCE.D07.atipik, /neutral, unsmiling expression/i);

  // 2. normalizeBehaviorProfiles validates keys/values and defaults omitted selected cards to tipik.
  assert.deepEqual(normalizeBehaviorProfiles({ D01: 'atipik' }, ['D01', 'D02']), { D01: 'atipik', D02: 'tipik' });
  assert.throws(() => normalizeBehaviorProfiles({ D09: 'atipik' }, ['D01', 'D02']), /guided_behavior_profiles_invalid/);
  assert.throws(() => normalizeBehaviorProfiles({ D01: 'unknown' }, ['D01', 'D02']), /guided_behavior_profiles_invalid/);

  // 3. compilePlan attaches cue.profile, enforces D01/D02 response match, uses positive-anchored remain/unclear, and blocks diagnostic labels.
  const atypicalPlan = {
    duration: 32,
    characters: 'Child seated center-front on the rug and mother seated to the right in an open-V.',
    environment: 'Wooden cubes in front of child and yellow duck on the far left shelf.',
    opening: 'Child looks down turning a wooden cube while mother watches warmly.',
    cues: [
      { behaviorId: 'D01', start: 3, end: 4, observeUntil: 14, target: 'mother', action: '', dialogue: 'Deniz', response: 'remain' },
      { behaviorId: 'D02', start: 16, end: 17, observeUntil: 27, target: 'yellow duck on the left shelf', action: '', dialogue: 'Bak', response: 'unclear' },
    ],
  };
  const compiled = compilePlan(atypicalPlan, request, 32, { D01: 'atipik', D02: 'belirsiz' });
  assert.equal(compiled.cues[0].profile, 'atipik');
  assert.equal(compiled.cues[1].profile, 'belirsiz');
  assert.match(compiled.segments[0].videoPrompt, /remains deeply absorbed looking steadily down/i);
  assert.match(compiled.segments[0].videoPrompt, /first 6 seconds without reacting/i);

  // Mismatch: requesting D01 atipik but Gemini returning orient must fail deterministically.
  assert.throws(
    () => compilePlan({ ...atypicalPlan, cues: [{ ...atypicalPlan.cues[0], response: 'orient' }, atypicalPlan.cues[1]] }, request, 32, { D01: 'atipik', D02: 'belirsiz' }),
    /guided_profile_mismatch/,
  );

  // Diagnostic terms anywhere in plan must be rejected before reaching FLUX/HappyWan.
  assert.throws(
    () => compilePlan({ ...atypicalPlan, characters: 'An autistic toddler on the rug with mother.' }, request, 32, { D01: 'atipik', D02: 'belirsiz' }),
    /guided_plan_invalid/,
  );

  // 4. HTTP: /guided/projects stores behaviorProfiles, /plan forwards targetBehaviorProfiles & profileGuidance,
  // and transient TypeError('fetch failed') fails over cleanly to fallback Gemini model.
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'guided-atypical-'));
  const app = express(); app.use(express.json());
  const token = 'fixture-atypical-token-1234';
  let seenUserPayload = null;
  let primaryCalls = 0;
  const service = installVideoProduction(app, {
    VIDEO_ACCESS_TOKENS: JSON.stringify({ fixture: token }), VIDEO_PRODUCTION_DIR: dir,
    VIDEO_GUIDED_GEMINI_ENABLED: 'true',
    VIDEO_PROMPT_PROVIDER: 'gemini', VIDEO_PROMPT_MODEL: 'gemini-primary-drop',
    VIDEO_PROMPT_FALLBACK_MODELS: 'gemini-fallback-ok',
    GEMINI_API_KEY: 'gemini-test-fixture-key-123456',
  }, {
    geminiFetch: async (url, options) => {
      if (url.includes('gemini-primary-drop:')) {
        primaryCalls++;
        throw new TypeError('fetch failed');
      }
      const body = JSON.parse(options.body);
      seenUserPayload = JSON.parse(body.contents[0].parts[0].text);
      return Response.json({ candidates: [{ finishReason: 'STOP', content: { parts: [{ text: JSON.stringify(atypicalPlan) }] } }] });
    },
  });
  const srv = app.listen(0, '127.0.0.1');
  await new Promise(resolve => srv.once('listening', resolve));
  t.after(() => { srv.close(); service.close(); });
  const base = `http://127.0.0.1:${srv.address().port}/api/video-production`;
  const post = async (route, body) => {
    const r = await fetch(base + route, { method: body === undefined ? 'GET' : 'POST',
      headers: { Authorization: 'Bearer ' + token, 'Content-Type': 'application/json' },
      ...(body === undefined ? {} : { body: JSON.stringify(body) }) });
    return { status: r.status, body: await r.json() };
  };

  // Invalid profile map rejected at creation.
  const bad = await post('/guided/projects', { request, seconds: 32, behaviorProfiles: { D09: 'atipik' } });
  assert.equal(bad.status, 409);
  assert.equal(bad.body.code, 'guided_behavior_profiles_invalid');

  // Valid atypical/uncertain profiles created, planned via fallback after socket TypeError, and surfaced in archive.
  const created = await post('/guided/projects', { request, seconds: 32, behaviorProfiles: { D01: 'atipik', D02: 'belirsiz' } });
  assert.equal(created.status, 200);
  assert.deepEqual(created.body.context.guided.behaviorProfiles, { D01: 'atipik', D02: 'belirsiz' });

  const planned = await post(`/guided/projects/${created.body.id}/plan`, {});
  assert.equal(planned.status, 200);
  assert.equal(primaryCalls, 1);
  assert.equal(planned.body.context.guided.promptModel, 'gemini-fallback-ok');
  assert.deepEqual(seenUserPayload.targetBehaviorProfiles, { D01: 'atipik', D02: 'belirsiz' });
  assert.ok(seenUserPayload.profileGuidance.some(line => line.startsWith('D01 [atipik]:')));
  assert.ok(seenUserPayload.profileGuidance.some(line => line.startsWith('D02 [belirsiz]:')));

  const archive = await post('/guided/projects');
  assert.equal(archive.status, 200);
  assert.deepEqual(archive.body.projects[0].behaviorProfiles, { D01: 'atipik', D02: 'belirsiz' });

  // 5. Non-D01/D02 atypical safeguard: every card's own atipik guidance passes (0 false positives),
  // while accidental typical completion ("smiles back", "claps back", "hands the car to the father", etc.) is rejected.
  for (const id of ['D03', 'D04', 'D05', 'D06', 'D07', 'D08', 'D09', 'D10']) {
    assert.equal(violatesAtypicalOutcome(id, CARD_PROFILE_GUIDANCE[id].atipik), false, `${id} own atipik guidance must pass`);
  }
  assert.equal(violatesAtypicalOutcome('D06', 'The child notices the adult and claps back cheerfully.'), true);
  assert.equal(violatesAtypicalOutcome('D07', 'The child looks at the father and smiles back warmly.'), true);
  assert.equal(violatesAtypicalOutcome('D08', 'The child picks up the red car and hands it to the father.'), true);
  assert.equal(violatesAtypicalOutcome('D09', 'The child carries the cube and drops it inside the box.'), true);
  assert.equal(violatesAtypicalOutcome('D10', 'The child scribbles across the white paper leaving colored lines.'), true);
  // compilePlan rejects non-D01/D02 accidental typical completion when profile is atipik.
  const d07Req = {
    requestVersion: '3.0',
    behaviors: [{ behaviorId: 'D07', cardVersion: '0.2' }],
    ageGroup: { contractVersion: '1.0', id: '24_36' },
    sceneContext: 'Mother smiles warmly at child on the rug.',
  };
  const d07BadPlan = {
    duration: 24,
    characters: 'Child seated center-front on the rug and mother seated to the right in an open-V.',
    environment: 'Wooden cubes in front of the child on the rug.',
    opening: 'Child looks toward the mother while holding a cube.',
    cues: [{
      behaviorId: 'D07', start: 4, end: 6, observeUntil: 17, target: 'mother',
      action: 'Mother gives a broad warm silent smile without speaking.', dialogue: '',
      response: 'The child looks at the mother and smiles back warmly before playing.',
    }],
  };
  assert.throws(() => compilePlan(d07BadPlan, d07Req, 24, { D07: 'atipik' }), /guided_profile_mismatch/);
  const d07GoodPlan = {
    ...d07BadPlan,
    cues: [{
      ...d07BadPlan.cues[0],
      response: 'While looking directly at the mother\'s face, the child holds a calm neutral expression without smiling back and returns to the cube.',
    }],
  };
  assert.equal(compilePlan(d07GoodPlan, d07Req, 24, { D07: 'atipik' }).cues[0].profile, 'atipik');

  // 6. Blank duration with 4+ timed cards (minimum > 45s) sends a valid duration range (maximum >= minimum, preferred = 90).
  const fourTimedReq = {
    requestVersion: '3.0',
    behaviors: ['D01', 'D02', 'D07', 'D08'].map(behaviorId => ({ behaviorId, cardVersion: '0.2' })),
    ageGroup: { contractVersion: '1.0', id: '24_36' },
    sceneContext: 'Child and father play at a low table with a red car and a yellow duck on the right shelf.',
  };
  const createdFour = await post('/guided/projects', { request: fourTimedReq, behaviorProfiles: { D01: 'atipik', D02: 'atipik', D07: 'atipik', D08: 'atipik' } });
  assert.equal(createdFour.status, 200);
  // Expect Gemini to receive minimum=46, maximum=90, preferred=90 (not maximum=45 < minimum!).
  await post(`/guided/projects/${createdFour.body.id}/plan`, {});
  assert.equal(seenUserPayload.duration.minimum, 46);
  assert.equal(seenUserPayload.duration.maximum, 90);
  assert.equal(seenUserPayload.duration.preferred, 90);

  // 7. Template projects expose their per-card profiles in GET /guided/projects archive.
  const tplBehaviors = ['D01', 'D02', 'D05', 'D06', 'D07', 'D09', 'D10'];
  const tplReq = {
    requestVersion: '3.0',
    behaviors: tplBehaviors.map(behaviorId => ({ behaviorId, cardVersion: '0.2' })),
    ageGroup: { contractVersion: '1.0', id: '24_36' },
    sceneContext: 'Child and father on the rug.',
  };
  const tplCreated = await post('/guided/projects', {
    request: tplReq,
    template: {
      childName: 'Deniz', pronoun: 'she', adult: 'father',
      cards: tplBehaviors.map(id => [id, 'atipik']),
    },
  });
  assert.equal(tplCreated.status, 200);
  const archiveWithTpl = await post('/guided/projects');
  const tplEntry = archiveWithTpl.body.projects.find(item => item.rootProjectId === tplCreated.body.id);
  assert.ok(tplEntry);
  assert.equal(tplEntry.behaviorProfiles.D01, 'atipik');
  assert.equal(tplEntry.behaviorProfiles.D10, 'atipik');
});

test('conditional sound rule omits hand claps when D06 is absent and includes them only in D06 segments', () => {
  const twoSegReq = {
    requestVersion: '3.0',
    behaviors: [
      { behaviorId: 'D01', cardVersion: '0.2' },
      { behaviorId: 'D06', cardVersion: '0.2' },
    ],
    ageGroup: { contractVersion: '1.0', id: '24_36' },
    sceneContext: 'Child and aunt play on a rug with a bead maze and a red wooden bus on the left shelf.',
  };
  const twoSegPlan = {
    duration: 90,
    characters: 'Child seated center-front and aunt seated to the right in an open-V.',
    environment: 'Wooden bead maze on the rug and red wooden bus on the left shelf.',
    opening: 'Child looks down sliding wooden beads while aunt watches calmly.',
    cues: [
      { behaviorId: 'D01', start: 5, end: 6, observeUntil: 16, target: 'aunt', action: '', dialogue: 'Asya', response: 'remain' },
      { behaviorId: 'D06', start: 52, end: 55, observeUntil: 65, target: 'aunt',
        action: 'Aunt raises both hands at chest height and claps cheerfully three times without speaking.',
        dialogue: '', response: 'Child watches the aunt clapping and returns to the bead maze without clapping back.' },
    ],
  };
  const compiled = compilePlan(twoSegPlan, twoSegReq, 90, { D01: 'atipik', D06: 'atipik' });
  assert.equal(compiled.segments.length, 2);
  // Segment 1 has only D01 -> must NOT mention hand claps and must explicitly say "(no clapping sounds)".
  assert.match(compiled.segments[0].videoPrompt, /\(no clapping sounds\)/i);
  assert.doesNotMatch(compiled.segments[0].videoPrompt, /natural hand claps/i);
  // Segment 2 has D06 -> must explicitly restrict clapping to the D06 cue.
  assert.match(compiled.segments[1].videoPrompt, /natural hand claps ONLY during the explicit D06 clapping cue/i);
  // Opening photo prompt enforces calm/unsmiling unposed side-by-side seating.
  assert.match(compiled.imagePrompt, /side-by-side behind any table, never opposite ends, unposed, adults calm\/unsmiling, neither looking at camera/i);
});
