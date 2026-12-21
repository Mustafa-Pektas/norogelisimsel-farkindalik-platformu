const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { VideoProduction, FakeVideoProvider } = require('../video_production');
const { FalVideoProvider } = require('../video_fal_provider');
const { uniqueDuration } = require('../video_media');
const input = () => ({ context: { scenarioId: 'scenario', planId: 'plan', behaviorId: 'D01', cardVersion: '0.2',
  ageGroup: '24-36', characters: 'Deniz and mother', environment: 'Playroom' },
  events: Array.from({ length: 8 }, (_, i) => ({ id: 'e' + i, clipId: 'c' + i, sceneId: 's' + i,
    action: 'action ' + i, productionPrompt: 'first prompt ' + i })), budgetMinor: 100, maxAttempts: 12 });
function setup(t, provider, directory) {
  const dir = directory || fs.mkdtempSync(path.join(os.tmpdir(), 'video-bridge-'));
  const service = new VideoProduction({ directory: dir, provider });
  // These controlled state-machine tests isolate approval logic from image IO.
  service.provider.requiresReferenceImage = false;
  t.after(() => service.close()); return { service, dir };
}
function approved(service, project) {
  const q = service.quote('alice', project.id);
  service.approve('alice', q.id, q.fingerprint); return q;
}
const technical = seconds => ({ passed: true, decodable: true, uniqueSeconds: seconds, durationSeconds: seconds,
  fps: 24, width: 1280, height: 720, audioChannels: 2, freezeChecked: true, repeatChecked: true, transitionChecked: true });
const evidence = count => ({ accept: true, note: 'Controlled simulated evidence; no real inference.', confidence: 0.95,
  behaviorMatches: true, orderMatches: true, charactersMatch: true, environmentMatches: true, audioRelationMatches: true,
  timestamps: Array.from({ length: count }, (_, i) => ({ eventId: 'e' + i, start: i * 8, end: i * 8 + 1, finding: 'controlled event evidence' })),
  technicalReview: { sourcePreserved: true },
  ...(count > 1 ? { transitionEvidence: { start: (count - 1) * 8 - 1, end: (count - 1) * 8 + 1, finding: 'Controlled join evidence' } } : {}),
  observed: { completedEvents: Array.from({ length: count }, (_, i) => 'e' + i),
    positions: { child: 'on rug', mother: 'right' }, continuity: 'same room and camera' } });
function review(service, id, value) {
  return service.review('alice', id, { ...value, inspectionId: service.operation(id, 'alice').data.inspection?.id });
}
class ControlledProvider extends FakeVideoProvider {
  calls = 0;
  async submit(q) { this.calls++; return super.submit(q); }
  async result(ticket, q) {
    // Synthetic media measurements exercise orchestration only, not video accuracy.
    const seconds = (Number(q.eventId.slice(1)) + 1) * 8;
    return { technical: technical(seconds), hash: 'fixture-' + q.id, mediaPath: 'controlled-fixture', confirmedMinor: 0 };
  }
}

test('planning and approval never submit, even with key configured', async t => {
  const provider = new ControlledProvider(); const { service } = setup(t, provider);
  const p = service.create('alice', input()); const q = service.quote('alice', p.id);
  await assert.rejects(service.submit('alice', q.id), /single_use/);
  service.approve('alice', q.id, q.fingerprint);
  assert.equal(provider.calls, 0);
});

test('four reviewed eight-second clips complete a 32-second project without a one-minute floor', async t => {
  const { service } = setup(t, new ControlledProvider());
  const source = input();
  const p = service.create('alice', { ...source, events: source.events.slice(0, 4), targetSeconds: 32 });
  assert.equal(p.targetSeconds, 32);
  for (let count = 1; count <= 4; count++) {
    const q = approved(service, p);
    await service.submit('alice', q.id); await service.poll('alice', q.id);
    const reviewed = review(service, q.id, evidence(count));
    assert.equal(reviewed.state, count === 4 ? 'COMPLETED' : 'ACCEPTED');
  }
  assert.equal(service.project(p.id, 'alice').accepted.seconds, 32);
  assert.throws(() => service.quote('alice', p.id), /project_stopped/);
});

test('explicit observed-state continuation preserves behavior failures and still requires technical and boundary evidence', async t => {
  const { service } = setup(t, new ControlledProvider());
  const p = service.create('alice', input());
  const first = approved(service, p); await service.submit('alice', first.id); await service.poll('alice', first.id);
  review(service, first.id, evidence(1));
  const q = approved(service, p); await service.submit('alice', q.id); await service.poll('alice', q.id);
  const outputHash = service.operation(q.id, 'alice').data.result.hash;
  const value = { ...evidence(2), behaviorMatches: false, orderMatches: false };
  assert.throws(() => review(service, q.id, value), /human_review_required/);
  const approval = { mode: 'user-approved-observed-state', scope: 'production-only', sourceHash: outputHash,
    clinicalGroundTruth: false, userInstruction: 'Continue from the actual last scene.', acceptedDeviations: ['Pointing ended early.'],
    behaviorMatches: true, orderMatches: true }; // Extra fields cannot overwrite the actual failed findings.
  for (const change of [{ userInstruction: '' }, { sourceHash: 'changed' }, { acceptedDeviations: [] }, { clinicalGroundTruth: true }]) {
    assert.throws(() => review(service, q.id, { ...value, continuationAcceptance: { ...approval, ...change } }), /human_review_required/);
  }
  assert.throws(() => review(service, q.id, { ...value, continuationAcceptance: approval, transitionEvidence: undefined }), /transition_evidence_required/);
  const op = service.operation(q.id, 'alice'); op.data.inspection.technicalPassed = false; service.update(op);
  assert.throws(() => review(service, q.id, { ...value, continuationAcceptance: approval }), /technical_review_failed/);
  op.data.inspection.technicalPassed = true; service.update(op);
  const accepted = review(service, q.id, { ...value, continuationAcceptance: approval });
  assert.equal(accepted.accepted.acceptance.behaviorMatches, false);
  assert.equal(accepted.accepted.acceptance.orderMatches, false);
  assert.equal(accepted.accepted.acceptance.clinicalGroundTruth, false);
  assert.equal(service.operation(q.id, 'alice').data.review.behaviorMatches, false);
  const next = service.quote('alice', p.id);
  assert.equal(next.type, 'extend'); assert.equal(next.sourceHash, outputHash);
});
test('foreign, expired and modified quotes cannot consume approval', async t => {
  const { service } = setup(t); const p = service.create('alice', input()); const q = service.quote('alice', p.id);
  assert.throws(() => service.approve('bob', q.id, q.fingerprint), /access_denied/);
  assert.throws(() => service.approve('alice', q.id, 'changed'), /quote_changed/);
  assert.throws(() => service.db.prepare('UPDATE operations SET quote=? WHERE id=?').run('{}', q.id), /immutable_quote/);
  service.now = () => Date.now() + 1000000;
  assert.throws(() => service.approve('alice', q.id, q.fingerprint), /expired/);
});
test('two service connections and double-click result in one submission', async t => {
  const provider = new ControlledProvider(); const { service, dir } = setup(t, provider);
  const other = setup(t, provider, dir).service;
  const p = service.create('alice', input()); const q = approved(service, p);
  const results = await Promise.allSettled([service.submit('alice', q.id), other.submit('alice', q.id)]);
  assert.equal(results.filter(r => r.status === 'fulfilled').length, 1); assert.equal(provider.calls, 1);
  await Promise.all([service.poll('alice', q.id), other.poll('alice', q.id)]);
  assert.equal(service.project(p.id, 'alice').confirmedOperations, 1);
});
test('lost submission response persists across restart without retry or releasing reservation', async t => {
  const provider = new ControlledProvider();
  provider.submit = async () => { provider.calls++; throw Error('timeout'); };
  const { service, dir } = setup(t, provider); const p = service.create('alice', input()); const q = approved(service, p);
  assert.equal((await service.submit('alice', q.id)).state, 'SUBMISSION_UNKNOWN');
  const restarted = setup(t, provider, dir).service;
  await assert.rejects(restarted.submit('alice', q.id), /single_use/);
  assert.throws(() => restarted.quote('alice', p.id), /pending_operation/); assert.equal(provider.calls, 1);
});
test('crash after durable claim is unresolved and not eligible for resubmission', async t => {
  const { service, dir } = setup(t); const p = service.create('alice', input()); const q = approved(service, p);
  service.db.prepare("UPDATE operations SET state='SUBMITTING' WHERE id=?").run(q.id);
  const restarted = setup(t, undefined, dir).service;
  assert.equal(restarted.snapshot('alice', p.id).operations[0].state, 'SUBMISSION_UNKNOWN');
  await assert.rejects(restarted.submit('alice', q.id), /single_use/);
});
test('rejected extension and uncertain review preserve accepted version and need new approval', async t => {
  const provider = new ControlledProvider(); const { service } = setup(t, provider);
  const p = service.create('alice', input()); const first = approved(service, p);
  await service.submit('alice', first.id); await service.poll('alice', first.id);
  review(service, first.id, evidence(1));
  const before = service.project(p.id, 'alice').accepted;
  const ext = service.quote('alice', p.id);
  assert.equal(ext.type, 'extend'); assert.equal(ext.sourceHash, before.hash);
  assert.match(ext.prompt, /action 1/);
  assert.ok(ext.prompt.startsWith(p.events[1].productionPrompt));
  assert.doesNotMatch(ext.prompt, /first prompt 0/);
  assert.match(ext.prompt, /Observed state:/);
  await assert.rejects(service.submit('alice', ext.id), /single_use/);
  service.approve('alice', ext.id, ext.fingerprint); await service.submit('alice', ext.id); await service.poll('alice', ext.id);
  assert.throws(() => review(service, ext.id, { ...evidence(2), confidence: 0.2 }), /human_review/);
  assert.equal(service.operation(ext.id, 'alice').state, 'REVIEW_REQUIRED');
  review(service, ext.id, { accept: false, note: 'behavior deviation' });
  assert.deepEqual(service.project(p.id, 'alice').accepted, before);
});
test('persisted budget and attempt limits prevent concurrent new submissions', async t => {
  const provider = new ControlledProvider(); const base = provider.spec.bind(provider);
  provider.spec = (...args) => { const s = base(...args); s.price.estimateMinor = 6; s.price.ceilingMinor = 10; return s; };
  const { service, dir } = setup(t, provider); const p = service.create('alice', { ...input(), budgetMinor: 10, maxAttempts: 1 });
  const q = approved(service, p); await service.submit('alice', q.id); await service.poll('alice', q.id);
  review(service, q.id, { accept: false, note: 'rejected output may still be charged' });
  const restarted = setup(t, provider, dir).service;
  assert.throws(() => restarted.quote('alice', p.id), /attempt_limit/);
  const state = restarted.project(p.id, 'alice'); assert.equal(state.reservedMinor, 10); assert.equal(state.estimatedMinor, 6);
  assert.equal(provider.calls, 1);
});
test('full-video and overlapping continuation durations do not double count source', () => {
  assert.equal(uniqueDuration({ mode: 'full', measuredSeconds: 64, previousSeconds: 56 }), 64);
  assert.equal(uniqueDuration({ mode: 'continuation', measuredSeconds: 9.625, previousSeconds: 56, overlapSeconds: 1.625 }), 64);
  assert.throws(() => uniqueDuration({ mode: 'continuation', measuredSeconds: 1, overlapSeconds: 2 }));
});
test('server capability schema rejects unknown parameters and invalid duration', () => {
  const { validate, runtime } = require('../video_runtime');
  const schema = { type: 'object', required: ['seconds'], properties: { seconds: { type: 'number', minimum: 2, maximum: 20 } } };
  validate({ seconds: 8 }, schema);
  assert.throws(() => validate({ seconds: 21 }, schema), /bounds/);
  assert.throws(() => validate({ seconds: 8, approved: true }, schema), /unsupported/);
  assert.deepEqual(runtime({ FAL_KEY: 'present-but-disabled' }), {});
  assert.throws(() => runtime({ VIDEO_PROVIDER: 'fal', FAL_KEY: 'key' }), /disabled/);
  validate(null, { anyOf: [{ type: 'integer' }, { type: 'null' }] });
  validate('data:video/mp4;base64,AA==', { type: 'string', minLength: 1 });
  assert.throws(() => validate('', { type: 'string', minLength: 1 }), /string_bounds/);
  assert.throws(() => validate('too long', { type: 'string', maxLength: 2 }), /string_bounds/);
  assert.throws(() => validate(1.5, { anyOf: [{ type: 'integer' }, { type: 'null' }] }), /invalid_model/);
});
test('a replaced expired offer cannot reuse approval and a new operation requires fresh approval', async t => {
  const { service } = setup(t); const p = service.create('alice', input()); const q = approved(service, p);
  const future = Date.now() + 1000000; service.now = () => future;
  service.provider.spec = () => ({ endpoint: 'fake/video/generate', parameters: {}, outputMode: 'full',
    price: { estimateMinor: 0, ceilingMinor: 0, currency: 'USD', pricedAt: future, expiresAt: future + 900000 } });
  const next = service.quote('alice', p.id);
  assert.notEqual(next.id, q.id);
  await assert.rejects(service.submit('alice', next.id), /single_use/);
  await assert.rejects(service.submit('alice', q.id), /expired/);
});
test('controlled behavior workflow reaches 64 simulated seconds with eight separate approvals', async t => {
  const provider = new ControlledProvider(); const { service } = setup(t, provider); const p = service.create('alice', input());
  for (let i = 1; i <= 8; i++) {
    const q = approved(service, p); await service.submit('alice', q.id); await service.poll('alice', q.id);
    const state = review(service, q.id, evidence(i));
    assert.equal(state.accepted.seconds, i * 8);
    assert.equal(state.state, i === 8 ? 'COMPLETED' : 'ACCEPTED');
  }
  const state = service.snapshot('alice', p.id);
  assert.equal(state.versions.length, 8); assert.equal(state.simulated, true); assert.equal(provider.calls, 8);
});
test('default fake never represents invented media as accepted footage', async t => {
  const { service } = setup(t); const p = service.create('alice', input()); const q = approved(service, p);
  await service.submit('alice', q.id); await service.poll('alice', q.id);
  assert.throws(() => review(service, q.id, evidence(1)), /technical_review_failed/);
  assert.equal(service.project(p.id, 'alice').accepted, null);
});
test('cancel blocks subsequent sends and does not promise provider refund', async t => {
  const provider = new ControlledProvider(); const { service } = setup(t, provider); const p = service.create('alice', input());
  const q = approved(service, p); service.cancel('alice', p.id);
  await assert.rejects(service.submit('alice', q.id), /cancelled/); assert.equal(provider.calls, 0);
});
test('changed live contract fails preflight before consuming approval or reserving money', async t => {
  const provider = new ControlledProvider(); const { service } = setup(t, provider);
  const p = service.create('alice', input()); const q = approved(service, p);
  provider.assertQuote = () => { throw Error('changed_contract'); };
  await assert.rejects(service.submit('alice', q.id), /changed_contract/);
  const op = service.operation(q.id, 'alice');
  assert.equal(op.state, 'APPROVED'); assert.equal(op.approval.consumed, false);
  assert.equal(service.project(p.id, 'alice').attempts, 0); assert.equal(provider.calls, 0);
});
test('every generated candidate blocks the next quote until its own inspection and acceptance', async t => {
  const provider = new ControlledProvider(); const { service } = setup(t, provider);
  const p = service.create('alice', input());
  for (let i = 1; i <= 3; i++) {
    const q = approved(service, p); await service.submit('alice', q.id);
    const op = await service.poll('alice', q.id);
    assert.equal(op.state, 'REVIEW_REQUIRED'); assert.equal(op.data.inspection.technicalPassed, true);
    assert.equal(op.data.inspection.outputHash, op.data.result.hash);
    assert.equal(op.data.inspection.operationId, q.id);
    assert.throws(() => service.quote('alice', p.id), /pending_operation/);
    assert.equal(provider.calls, i);
    assert.throws(() => service.review('alice', q.id, { ...evidence(i), inspectionId: 'stale-other-video' }), /current_inspection/);
    assert.equal(service.project(p.id, 'alice').accepted?.seconds || 0, (i - 1) * 8);
    review(service, q.id, evidence(i));
  }
});
test('inspection resumes from persisted media after restart without provider fetch or generation', async t => {
  const provider = new ControlledProvider(); const { service, dir } = setup(t, provider);
  const p = service.create('alice', input()); const q = approved(service, p); await service.submit('alice', q.id);
  service.inspector = () => { throw Error('local_process_interrupted'); };
  await assert.rejects(service.poll('alice', q.id), /interrupted/);
  assert.equal(service.operation(q.id, 'alice').state, 'CHECKING');
  assert.throws(() => service.quote('alice', p.id), /pending_operation/);
  provider.result = () => { throw Error('should_not_fetch_result_again'); };
  const restarted = setup(t, provider, dir).service;
  assert.equal((await restarted.poll('alice', q.id)).state, 'REVIEW_REQUIRED');
  assert.equal(provider.calls, 1);
});
test('failed technical checks cannot be waived and retain last accepted source', async t => {
  const provider = new ControlledProvider(); const { service } = setup(t, provider);
  const p = service.create('alice', input()); const first = approved(service, p);
  await service.submit('alice', first.id); await service.poll('alice', first.id); review(service, first.id, evidence(1));
  const accepted = service.project(p.id, 'alice').accepted;
  const result = provider.result.bind(provider);
  provider.result = async (...args) => { const r = await result(...args); r.technical.freezeDetected = true; return r; };
  const q = approved(service, p); await service.submit('alice', q.id); const op = await service.poll('alice', q.id);
  assert.equal(op.data.inspection.status, 'BLOCKED');
  assert.throws(() => review(service, q.id, evidence(2)), /technical_review_failed/);
  assert.deepEqual(service.project(p.id, 'alice').accepted, accepted);
  review(service, q.id, { accept: false, note: 'Frozen extension rejected' });
  const next = service.quote('alice', p.id); assert.equal(next.sourceHash, accepted.hash);
  assert.equal(next.type, 'extend'); assert.equal(next.eventId, 'e1');
});
test('uncertainty and saved review notes survive restart without unlocking extend', async t => {
  const provider = new ControlledProvider(); const { service, dir } = setup(t, provider);
  const p = service.create('alice', input()); const q = approved(service, p);
  await service.submit('alice', q.id); await service.poll('alice', q.id);
  assert.throws(() => review(service, q.id, { ...evidence(1), confidence: 0.3 }), /human_review/);
  review(service, q.id, { ...evidence(1), decision: 'defer', accept: undefined, note: 'Audio timing uncertain', confidence: 0.3 });
  const restarted = setup(t, provider, dir).service; const op = restarted.operation(q.id, 'alice');
  assert.equal(op.data.reviewHistory.length, 2); assert.equal(op.data.review.note, 'Audio timing uncertain');
  assert.equal(op.state, 'REVIEW_REQUIRED'); assert.throws(() => restarted.quote('alice', p.id), /pending_operation/);
});
test('extend requires boundary evidence and cannot claim missing later events as completed', async t => {
  const provider = new ControlledProvider(); const { service } = setup(t, provider);
  const p = service.create('alice', input()); const q = approved(service, p);
  await service.submit('alice', q.id); await service.poll('alice', q.id);
  assert.throws(() => review(service, q.id, evidence(2)), /invalid_evidence_times|event_order_invalid/);
  review(service, q.id, evidence(1)); const ext = approved(service, p);
  await service.submit('alice', ext.id); await service.poll('alice', ext.id);
  assert.throws(() => review(service, ext.id, { ...evidence(2), transitionEvidence: undefined }), /transition_evidence/);
  assert.throws(() => review(service, ext.id, { ...evidence(2), technicalReview: { sourcePreserved: false } }), /transition_evidence/);
  review(service, ext.id, evidence(2));
  assert.equal(service.project(p.id, 'alice').accepted.seconds, 16);
});
test('fal validates the exact prompt-bearing quote before submit without a network call', () => {
  let validated;
  const provider = new FalVideoProvider({ enabled: true, key: 'unused', ingest() {}, capabilities: {
    generate: { endpoint: 'verified/test', schemaVerifiedAt: 1, fallbackVerifiedAt: 1,
      outputMode: 'full', minSeconds: 2, maxSeconds: 10, parameters: seconds => ({ duration: seconds }),
      price: () => ({}), validate: params => { assert.equal(typeof params.prompt, 'string'); validated = params; } },
  }, fetchImpl: () => { throw Error('network_forbidden_in_planning'); } });
  const spec = provider.spec('generate', 8, null, 'A precise next action');
  assert.deepEqual(spec.parameters, validated);
});
test('fal adapter is closed by default, sends no retries and requests fallback disabled', async () => {
  assert.throws(() => new FalVideoProvider({ key: 'configured' }), /disabled/);
  let calls = 0;
  const c = { endpoint: 'verified/test', fallbackVerifiedAt: Date.now(), validate() {} };
  const provider = new FalVideoProvider({ enabled: true, key: 'test-only', capabilities: { generate: c }, ingest() {},
    fetchImpl: async (url, opts) => { calls++; assert.equal(opts.headers['X-Fal-No-Retry'], '1');
      assert.equal(opts.headers['x-app-fal-disable-fallback'], 'true'); throw Error('timeout'); } });
  await assert.rejects(provider.submit({ type: 'generate', endpoint: c.endpoint,
    referenceImageHash: 'controlled-hash', parameters: { image_url: 'data:image/png;base64,AA==' } }));
  assert.equal(calls, 1);
});
test('documented fallback headers reject unscoped extend and unbounded prices', () => {
  const { fallbackControlled } = require('../video_fal_provider');
  const capability = { fallbackVerifiedAt: null, boundedPrice: true,
    fallbackControl: { mode: 'request-disabled', verification: 'documented-request-headers', empiricalModelVerification: false } };
  assert.equal(fallbackControlled(capability, 'generate'), true);
  assert.equal(fallbackControlled(capability, 'extend'), false);
  assert.equal(fallbackControlled({ ...capability, boundedPrice: false }, 'generate'), false);
  assert.equal(fallbackControlled({ ...capability, fallbackControl: null }, 'generate'), false);
  assert.equal(capability.fallbackVerifiedAt, null);
});

test('bounded extend trial binds actual video bytes, source duration, model, duration, resolution and ceiling before network', async () => {
  const { createHash } = require('node:crypto');
  const bytes = Buffer.from('controlled-video-fixture');
  const sourceHash = createHash('sha256').update(bytes).digest('hex');
  let calls = 0;
  const c = { endpoint: 'controlled/extend', version: 'v1', schemaVerifiedAt: 1, boundedPrice: true,
    outputMode: 'full', minSeconds: 1, maxSeconds: 15, maxInputSeconds: 60,
    fallbackControl: { mode: 'request-disabled', verification: 'documented-request-headers',
      empiricalModelVerification: false, trial: { endpoint: 'controlled/extend', sourceHash, sourceSeconds: 8,
        requestedSeconds: 8, resolution: '768P', ceilingMinor: 210 } },
    validate() {}, parameters: () => ({ duration: 8, resolution: '768P', video_url: 'data:video/mp4;base64,' + bytes.toString('base64') }),
    price: () => ({ estimateMinor: 178, ceilingMinor: 210 }) };
  const provider = new FalVideoProvider({ enabled: true, key: 'unused', capabilities: { extend: c }, ingest() {},
    fetchImpl: async () => { calls++; throw Error('unexpected_network'); } });
  const source = { hash: sourceHash, seconds: 8 };
  const spec = provider.spec('extend', 8, source, 'Continue');
  const quote = { ...spec, ...spec.price, type: 'extend', sourceHash, requestedSeconds: 8 };
  provider.assertQuote(quote);
  assert.throws(() => provider.spec('extend', 8, { ...source, seconds: 16 }, 'Continue'), /scope_changed/);
  for (const changed of [{ sourceHash: 'a'.repeat(64) }, { requestedSeconds: 9 }, { ceilingMinor: 211 },
    { endpoint: 'other/model' }, { parameters: { ...spec.parameters, resolution: '1080P' } },
    { parameters: { ...spec.parameters, duration: 9 } },
    { parameters: { ...spec.parameters, video_url: 'data:video/mp4;base64,AA==' } }]) {
    await assert.rejects(provider.submit({ ...quote, ...changed }));
  }
  assert.equal(calls, 0);
  assert.equal(c.fallbackVerifiedAt, undefined);
});
test('production API requires server identity even in development and ignores approved=true', async t => {
  const { createApp } = require('../server');
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'video-http-'));
  const token = 'test-only-alice-token-at-least-24';
  const app = createApp({ env: { VIDEO_PRODUCTION_ENABLED: 'true', VIDEO_PRODUCTION_DIR: dir,
    VIDEO_ACCESS_TOKENS: JSON.stringify({ alice: token }), FAL_KEY: 'unused-test-key' } });
  app.locals.videoProduction.provider.requiresReferenceImage = false; // Auth-only fixture; image IO is separately exercised.
  const server = app.listen(0, '127.0.0.1'); await new Promise(r => server.once('listening', r));
  t.after(() => { server.close(); app.locals.videoProduction.close(); });
  const url = `http://127.0.0.1:${server.address().port}/api/video-production`;
  const request = (route, body, authorized = true) => fetch(url + route, { method: 'POST',
    headers: { 'content-type': 'application/json', ...(authorized ? { authorization: 'Bearer ' + token } : {}) }, body: JSON.stringify(body) });
  assert.equal((await request('/projects', input(), false)).status, 401);
  const p = await (await request('/projects', input())).json();
  const q = await (await request(`/projects/${p.id}/quotes`, {})).json();
  assert.equal((await request(`/operations/${q.id}/submit`, { approved: true })).status, 409);
});

test('SUBMISSION_UNKNOWN persists non-secret submitError, submitHttpStatus and submitDetail while blocking retry', async t => {
  const c = { endpoint: 'verified/test', version: 'v1', schemaVerifiedAt: 1, fallbackVerifiedAt: Date.now(), outputMode: 'full',
    minSeconds: 2, maxSeconds: 10, parameters: seconds => ({ duration: seconds, image_url: 'data:image/png;base64,AA==' }),
    price: () => ({ estimateMinor: 10, ceilingMinor: 10, currency: 'USD', pricedAt: Date.now(), expiresAt: Date.now() + 600000 }),
    validate() {} };
  const fal = new FalVideoProvider({
    enabled: true, key: 'super-secret-fal-key', capabilities: { generate: c }, ingest() {},
    fetchImpl: async () => new Response('upstream queue temporarily overloaded', { status: 503 }),
  });
  let falErr = null;
  try {
    await fal.submit({ type: 'generate', endpoint: c.endpoint, capabilityVersion: 'v1',
      referenceImageHash: 'controlled-hash', parameters: { duration: 8, image_url: 'data:image/png;base64,AA==' } });
  } catch (err) { falErr = err; }
  assert.ok(falErr);
  assert.equal(falErr.message, 'submission_unresolved_http_503');
  assert.equal(falErr.httpStatus, 503);
  assert.match(falErr.detail, /temporarily overloaded/);

  const provider = new ControlledProvider();
  provider.submit = async () => { throw falErr; };
  const { service } = setup(t, provider);
  const p = service.create('alice', input());
  const q = approved(service, p);
  const res = await service.submit('alice', q.id);
  assert.equal(res.state, 'SUBMISSION_UNKNOWN');
  assert.equal(res.data.submitError, 'submission_unresolved_http_503');
  assert.equal(res.data.submitHttpStatus, 503);
  assert.match(res.data.submitDetail, /temporarily overloaded/);
  assert.doesNotMatch(JSON.stringify(res.data), /super-secret-fal-key/);
  assert.throws(() => service.quote('alice', p.id), /pending_operation/);
});
