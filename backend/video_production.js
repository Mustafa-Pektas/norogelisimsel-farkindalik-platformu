'use strict';
// Node 24 SQLite: approval consumption and reservation share one durable transaction.
const { DatabaseSync } = require('node:sqlite');
const { randomUUID, createHash, timingSafeEqual } = require('node:crypto');
const fs = require('node:fs');
const path = require('node:path');
const { inspectCandidate } = require('./video_inspection');
const clone = x => JSON.parse(JSON.stringify(x));
const digest = x => createHash('sha256').update(typeof x === 'string' ? x : JSON.stringify(x)).digest('hex');
function check(ok, code) { if (!ok) throw Object.assign(new Error(code), { code }); }
const active = ['AWAITING_APPROVAL', 'APPROVED', 'SUBMITTING', 'SUBMISSION_UNKNOWN', 'RUNNING', 'CHECKING', 'REVIEW_REQUIRED'];

class VideoProduction {
  constructor({ directory, provider, now = Date.now, inspector = inspectCandidate } = {}) {
    check(directory, 'storage_required');
    fs.mkdirSync(directory, { recursive: true });
    this.directory = directory;
    this.now = now;
    this.inspector = inspector;
    this.provider = provider || new FakeVideoProvider();
    this.db = new DatabaseSync(path.join(directory, 'production.sqlite'));
    this.db.exec(`PRAGMA journal_mode=WAL; PRAGMA busy_timeout=5000;
      CREATE TABLE IF NOT EXISTS projects (id TEXT PRIMARY KEY, owner TEXT NOT NULL, data TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS operations (id TEXT PRIMARY KEY, project TEXT NOT NULL, quote TEXT NOT NULL,
        fingerprint TEXT NOT NULL, state TEXT NOT NULL, approval TEXT, data TEXT NOT NULL);
      CREATE TRIGGER IF NOT EXISTS immutable_quote BEFORE UPDATE OF quote,fingerprint,project ON operations
        BEGIN SELECT RAISE(ABORT, 'immutable_quote'); END;`);
  }
  findSource(id) {
    for (const row of this.db.prepare('SELECT data FROM projects').all()) {
      const found = JSON.parse(row.data).versions.find(v => v.id === id);
      if (found) return found;
    }
    return null;
  }
  tx(fn) {
    this.db.exec('BEGIN IMMEDIATE');
    try { const result = fn(); this.db.exec('COMMIT'); return result; }
    catch (e) { this.db.exec('ROLLBACK'); throw e; }
  }
  project(id, owner) {
    const row = this.db.prepare('SELECT * FROM projects WHERE id=?').get(id);
    check(row && row.owner === owner, 'project_access_denied');
    return JSON.parse(row.data);
  }
  save(p) { this.db.prepare('UPDATE projects SET data=? WHERE id=?').run(JSON.stringify(p), p.id); }
  operation(id, owner) {
    const row = this.db.prepare('SELECT * FROM operations WHERE id=?').get(id);
    check(row, 'operation_not_found'); this.project(row.project, owner);
    return { ...row, quote: JSON.parse(row.quote), data: JSON.parse(row.data),
      approval: row.approval && JSON.parse(row.approval) };
  }
  update(op) {
    this.db.prepare('UPDATE operations SET state=?,approval=?,data=? WHERE id=?')
      .run(op.state, JSON.stringify(op.approval), JSON.stringify(op.data), op.id);
  }
  async setReferenceImage(owner, id, bytes, tools) {
    this.project(id, owner);
    check(Buffer.isBuffer(bytes) && bytes.length > 0 && bytes.length <= 8 * 1024 * 1024, 'reference_image_size_invalid');
    const { imageType, inspectReferenceImage } = require('./video_media');
    const type = imageType(bytes);
    const hash = createHash('sha256').update(bytes).digest('hex');
    const folder = path.join(this.directory, 'reference-images'); fs.mkdirSync(folder, { recursive: true });
    const mediaPath = path.join(folder, hash + '.' + type.extension);
    if (!fs.existsSync(mediaPath)) fs.writeFileSync(mediaPath, bytes, { flag: 'wx' });
    check(createHash('sha256').update(fs.readFileSync(mediaPath)).digest('hex') === hash, 'reference_image_changed');
    const technical = await inspectReferenceImage(mediaPath, tools);
    return this.tx(() => {
      const p = this.project(id, owner);
      check(!p.cancelled && !p.accepted, 'reference_image_locked');
      const operations = this.db.prepare('SELECT id FROM operations WHERE project=?').all(id).map(r => this.operation(r.id, owner));
      check(!operations.some(o => ['SUBMITTING', 'SUBMISSION_UNKNOWN', 'RUNNING', 'CHECKING', 'REVIEW_REQUIRED'].includes(o.state)), 'reference_image_locked');
      for (const op of operations) {
        if (['AWAITING_APPROVAL', 'APPROVED'].includes(op.state)) {
          op.state = 'FAILED'; op.data.reason = 'reference_image_changed';
          if (op.approval) op.approval.revokedAt = this.now(); this.update(op);
        }
      }
      p.referenceImage = { ...type, ...technical, hash, mediaPath, bytes: bytes.length, origin: 'user-upload', uploadedAt: this.now() };
      p.state = 'DRAFT'; this.save(p); return p;
    });
  }
  create(owner, input) {
    check(owner && input && input.context && input.events?.length, 'scenario_required');
    const c = input.context;
    for (const key of ['scenarioId', 'planId', 'behaviorId', 'cardVersion', 'ageGroup', 'characters', 'environment']) {
      check(c[key] !== undefined && c[key] !== null && c[key] !== '', 'missing_' + key);
    }
    check(input.events.every(e => e.id && e.clipId && e.sceneId && e.action && e.productionPrompt), 'events_invalid');
    check(new Set(input.events.map(e => e.id)).size === input.events.length, 'duplicate_events');
    check(Number.isSafeInteger(input.budgetMinor) && input.budgetMinor >= 0 &&
      Number.isSafeInteger(input.maxAttempts) && input.maxAttempts > 0, 'limits_required');
    const targetSeconds = input.targetSeconds == null ? 60 : Number(input.targetSeconds);
    check(Number.isFinite(targetSeconds) && targetSeconds > 0, 'target_duration_invalid');
    const p = { id: randomUUID(), owner, context: clone(c), events: clone(input.events),
      budgetMinor: input.budgetMinor, maxAttempts: input.maxAttempts, reservedMinor: 0,
      estimatedMinor: 0, confirmedMinor: 0, confirmedOperations: 0, attempts: 0,
      targetSeconds, state: 'DRAFT',
      currency: 'USD', accepted: null, versions: [], cancelled: false, simulated: this.provider.simulated === true };
    this.db.prepare('INSERT INTO projects VALUES (?,?,?)').run(p.id, owner, JSON.stringify(p));
    return p;
  }
  quote(owner, id, { seconds = 8 } = {}) {
    return this.tx(() => {
      const p = this.project(id, owner);
      check(!p.cancelled && p.state !== 'COMPLETED', 'project_stopped');
      // Expired, unconsumed offers may be replaced; consumed offers never are.
      for (const row of this.db.prepare('SELECT id FROM operations WHERE project=?').all(id)) {
        const old = this.operation(row.id, owner);
        if (['AWAITING_APPROVAL', 'APPROVED'].includes(old.state) && old.quote.expiresAt <= this.now()) {
          old.state = 'FAILED'; old.data.reason = 'quote_expired'; this.update(old);
        }
      }
      const rows = this.db.prepare('SELECT state FROM operations WHERE project=?').all(id);
      check(!rows.some(r => active.includes(r.state)), 'pending_operation');
      check(p.attempts < p.maxAttempts, 'attempt_limit');
      const source = p.accepted;
      if (!source && this.provider.requiresReferenceImage) check(p.referenceImage?.hash, 'reference_image_required');
      if (source) {
        const acceptedOp = this.operation(source.operationId, owner);
        check(source.inspectionId && acceptedOp.state === 'ACCEPTED' &&
          acceptedOp.data.inspection?.id === source.inspectionId && acceptedOp.data.inspection.technicalPassed &&
          acceptedOp.data.inspection.outputHash === source.hash, 'accepted_inspection_required');
      }
      const completed = source?.observed?.completedEvents || [];
      const next = p.events.find(e => !completed.includes(e.id));
      check(next, 'scenario_finished_before_duration_target');
      check(Number.isFinite(seconds) && seconds > 0, 'duration_invalid');
      const type = source ? 'extend' : 'generate';
      const prompt = source
        ? `${next.productionPrompt}\n\nNext action only: ${next.action}\nObserved state: ${JSON.stringify(source.observed.positions)}\nContinuity: ${p.context.characters}; ${p.context.environment}. No replay of completed events. ${source.observed.continuity}`
        : next.productionPrompt;
      const spec = this.provider.spec(type, seconds, source, prompt, source ? null : p.referenceImage);
      const price = spec.price;
      check(price && Number.isSafeInteger(price.estimateMinor) && Number.isSafeInteger(price.ceilingMinor) &&
        price.estimateMinor >= 0 && price.ceilingMinor >= price.estimateMinor && price.currency === p.currency &&
        price.expiresAt > this.now() && price.pricedAt <= this.now(), 'reliable_price_required');
      check(p.reservedMinor + price.ceilingMinor <= p.budgetMinor, 'budget_limit');
      const params = { ...spec.parameters, prompt };
      const q = { id: randomUUID(), version: 1, owner, projectId: id, type, endpoint: spec.endpoint,
        capabilityVersion: spec.capabilityVersion || null,
        fallbackControl: spec.fallbackControl || null,
        parameters: params, prompt, promptSummary: prompt.slice(0, 240), promptVersion: digest(prompt),
        resultPath: spec.resultPath || 'video.url',
        sourceHash: source?.hash || null, sourceVersion: source?.id || null,
        sourceInspectionId: source?.inspectionId || null,
        referenceImageHash: source ? null : p.referenceImage?.hash || null,
        eventId: next.id, requestedSeconds: seconds, outputMode: spec.outputMode, overlapSeconds: spec.overlapSeconds || 0,
        durationToleranceSeconds: spec.durationToleranceSeconds ?? 0.25,
        estimateMinor: price.estimateMinor, ceilingMinor: price.ceilingMinor, currency: price.currency,
        pricedAt: price.pricedAt, expiresAt: Math.min(price.expiresAt, this.now() + 15 * 60 * 1000),
        context: p.context, simulated: p.simulated };
      const fingerprint = digest(q);
      this.db.prepare('INSERT INTO operations VALUES (?,?,?,?,?,?,?)')
        .run(q.id, id, JSON.stringify(q), fingerprint, 'AWAITING_APPROVAL', null, '{}');
      p.state = 'AWAITING_APPROVAL'; this.save(p);
      return { ...q, fingerprint, state: 'AWAITING_APPROVAL' };
    });
  }
  approve(owner, id, fingerprint) {
    return this.tx(() => {
      const op = this.operation(id, owner); const p = this.project(op.project, owner);
      check(!p.cancelled && op.quote.expiresAt > this.now(), 'expired_or_cancelled');
      check(op.fingerprint === fingerprint && digest(op.quote) === fingerprint, 'quote_changed');
      check(op.state === 'AWAITING_APPROVAL', 'approval_not_available');
      op.approval = { id: randomUUID(), owner, fingerprint, at: this.now(), consumed: false };
      op.state = 'APPROVED'; this.update(op); return op;
    });
  }
  async submit(owner, id) {
    const op = this.tx(() => {
      const o = this.operation(id, owner); const p = this.project(o.project, owner);
      check(!p.cancelled && o.quote.expiresAt > this.now(), 'expired_or_cancelled');
      check(o.state === 'APPROVED' && o.approval?.owner === owner && !o.approval.consumed &&
        o.approval.fingerprint === digest(o.quote), 'single_use_approval_required');
      check(o.quote.sourceHash === (p.accepted?.hash || null), 'source_changed');
      if (!p.accepted && this.provider.requiresReferenceImage) {
        const image = p.referenceImage;
        check(o.quote.type === 'generate' && image?.hash && o.quote.referenceImageHash === image.hash &&
          createHash('sha256').update(fs.readFileSync(image.mediaPath)).digest('hex') === image.hash, 'reference_image_changed');
      }
      if (p.accepted) {
        const sourceOp = this.operation(p.accepted.operationId, owner);
        check(o.quote.type === 'extend' && o.quote.sourceInspectionId === p.accepted.inspectionId &&
          sourceOp.state === 'ACCEPTED' && sourceOp.data.inspection?.status === 'ACCEPTED' &&
          sourceOp.data.inspection.id === p.accepted.inspectionId && sourceOp.data.inspection.outputHash === p.accepted.hash,
        'accepted_inspection_required');
      }
      if (p.accepted && !p.simulated) {
        check(fs.existsSync(p.accepted.mediaPath) && createHash('sha256').update(fs.readFileSync(p.accepted.mediaPath))
          .digest('hex') === o.quote.sourceHash, 'source_content_changed');
      }
      check(p.attempts < p.maxAttempts && p.reservedMinor + o.quote.ceilingMinor <= p.budgetMinor, 'limits_exceeded');
      this.provider.assertQuote?.(o.quote);
      // A crash from this point must never cause another POST. No lease/retry.
      o.state = 'SUBMITTING'; o.approval.consumed = true; this.update(o);
      p.reservedMinor += o.quote.ceilingMinor; p.estimatedMinor += o.quote.estimateMinor;
      p.attempts++; p.state = 'SUBMITTING'; this.save(p); return o;
    });
    try {
      const ticket = await this.provider.submit(op.quote);
      check(ticket?.requestId, 'missing_request_id');
      return this.tx(() => {
        const current = this.operation(id, owner);
        current.data.ticket = ticket; current.state = 'RUNNING'; this.update(current);
        const p = this.project(op.project, owner); if (!p.cancelled) p.state = 'RUNNING'; this.save(p);
        return current;
      });
    } catch (_) {
      this.tx(() => {
        const current = this.operation(id, owner); current.state = 'SUBMISSION_UNKNOWN'; this.update(current);
        const p = this.project(op.project, owner); if (!p.cancelled) p.state = 'SUBMISSION_UNKNOWN'; this.save(p);
      });
      return this.operation(id, owner);
    }
  }
  // Polling is GET-only at the provider. Deliberately no webhook route exposed.
  async poll(owner, id) {
    const op = this.operation(id, owner);
    if (op.state === 'CHECKING') return this.inspect(owner, id);
    if (op.state !== 'RUNNING') return op;
    const result = await this.provider.result(op.data.ticket, op.quote);
    if (!result) return op;
    this.tx(() => {
      const current = this.operation(id, owner);
      if (current.state !== 'RUNNING') return current;
      const p = this.project(op.project, owner);
      current.data.result = result; current.state = 'CHECKING';
      if (Number.isSafeInteger(result.confirmedMinor) && result.confirmedMinor >= 0) {
        p.confirmedMinor += result.confirmedMinor; p.confirmedOperations++;
      }
      this.update(current); if (!p.cancelled) p.state = 'CHECKING'; this.save(p);
    });
    return this.inspect(owner, id);
  }
  inspect(owner, id) {
    const op = this.operation(id, owner);
    if (op.state !== 'CHECKING') return op;
    const p = this.project(op.project, owner);
    const inspection = this.inspector(p, op.quote, op.data.result, this.now());
    return this.tx(() => {
      const current = this.operation(id, owner);
      if (current.state !== 'CHECKING') return current;
      current.data.inspection = inspection; current.state = 'REVIEW_REQUIRED'; this.update(current);
      const project = this.project(op.project, owner);
      if (!project.cancelled) project.state = 'REVIEW_REQUIRED';
      this.save(project); return current;
    });
  }
  review(owner, id, evidence) {
    // Keep low-confidence/failed human assessments even when acceptance fails.
    // This transaction must survive the separate acceptance transaction rollback.
    this.tx(() => {
      const op = this.operation(id, owner); const p = this.project(op.project, owner);
      check(!p.cancelled && op.state === 'REVIEW_REQUIRED', 'review_not_available');
      check(evidence && (typeof evidence.accept === 'boolean' || evidence.decision === 'defer') && evidence.note,
        'review_evidence_required');
      const attempt = { ...clone(evidence), reviewer: owner, at: this.now() };
      op.data.reviewHistory = [...(op.data.reviewHistory || []), attempt];
      op.data.review = attempt; this.update(op);
    });
    return this.tx(() => {
      const op = this.operation(id, owner); const p = this.project(op.project, owner);
      check(!p.cancelled && op.state === 'REVIEW_REQUIRED', 'review_not_available');
      if (evidence.decision === 'defer') return p;
      if (!evidence.accept) {
        op.state = 'FAILED'; p.state = 'DRAFT';
        if (op.data.inspection) op.data.inspection.status = 'REJECTED';
        this.update(op); this.save(p); return p;
      }
      const inspection = op.data.inspection;
      check(inspection?.technicalPassed, 'technical_review_failed');
      check(evidence.inspectionId === inspection.id && inspection.outputHash === op.data.result.hash &&
        inspection.sourceHash === op.quote.sourceHash, 'current_inspection_required');
      const r = op.data.result; const t = clone(r.technical);
      if (!p.simulated) {
        check(r.mediaPath && fs.existsSync(r.mediaPath) &&
          digest(fs.readFileSync(r.mediaPath).toString('base64')) === r.integrityHash,
        'media_integrity_required');
        check(t?.decodable && !t.freezeDetected && evidence.technicalReview?.noRepetition === true &&
          evidence.technicalReview?.continuousTimeline === true && evidence.technicalReview?.transitionMatches === true,
        'technical_review_required');
        t.passed = true; t.repeatChecked = true; t.transitionChecked = true;
      }
      check(t?.passed && t.decodable && t.uniqueSeconds > 0 && t.durationSeconds >= t.uniqueSeconds &&
        t.fps > 0 && t.width > 0 && t.height > 0 && Number.isInteger(t.audioChannels) &&
        t.freezeChecked && t.repeatChecked && t.transitionChecked, 'technical_review_failed');
      // A user may continue a technically sound production from its observed
      // endpoint while keeping the original behavior/order failures recorded.
      const continuation = evidence.continuationAcceptance;
      const continuationOnly = continuation?.mode === 'user-approved-observed-state' &&
        continuation.sourceHash === r.hash && continuation.scope === 'production-only' &&
        continuation.clinicalGroundTruth === false &&
        typeof continuation.userInstruction === 'string' && continuation.userInstruction.trim().length > 0 &&
        Array.isArray(continuation.acceptedDeviations) && continuation.acceptedDeviations.length > 0 &&
        continuation.acceptedDeviations.every(x => typeof x === 'string' && x.trim().length > 0) &&
        typeof evidence.behaviorMatches === 'boolean' && typeof evidence.orderMatches === 'boolean';
      check(r.hash && r.mediaPath && Number.isFinite(evidence.confidence) && evidence.confidence >= 0.8 &&
        evidence.confidence <= 1 && ((evidence.behaviorMatches === true && evidence.orderMatches === true) || continuationOnly) &&
        evidence.charactersMatch === true && evidence.environmentMatches === true &&
        evidence.audioRelationMatches === true && evidence.observed?.positions &&
        typeof evidence.observed.continuity === 'string' && Array.isArray(evidence.timestamps) && evidence.timestamps.length,
      'human_review_required');
      check(evidence.timestamps.every(x => Number.isFinite(x.start) && Number.isFinite(x.end) &&
        x.start >= 0 && x.end >= x.start && x.end <= t.durationSeconds && x.finding), 'invalid_evidence_times');
      const completed = evidence.observed.completedEvents;
      const previousEvents = p.accepted?.observed.completedEvents || [];
      check(Array.isArray(completed) && completed.length > 0 &&
        completed.length === previousEvents.length + 1 && completed.at(-1) === op.quote.eventId &&
        completed.every((event, i) => p.events[i]?.id === event) && completed.includes(op.quote.eventId) &&
        (p.accepted?.observed.completedEvents || []).every(event => completed.includes(event)), 'event_order_invalid');
      const previous = p.accepted?.seconds || 0;
      check(completed.every(event => evidence.timestamps.some(x => x.eventId === event)) &&
        evidence.timestamps.some(x => x.eventId === op.quote.eventId && x.end > previous &&
          x.start >= Math.max(0, previous - 0.25)), 'event_evidence_required');
      if (p.accepted) {
        const boundary = evidence.transitionEvidence;
        check(evidence.technicalReview?.sourcePreserved === true && boundary && boundary.finding &&
          Number.isFinite(boundary.start) && Number.isFinite(boundary.end) && boundary.start >= 0 &&
          boundary.start < previous && boundary.end > previous && boundary.end <= t.durationSeconds,
        'transition_evidence_required');
      }
      // Provider/media adapter measures the assembled candidate, never sums full outputs.
      check(t.uniqueSeconds > previous && t.uniqueSeconds <= previous + op.quote.requestedSeconds + (op.quote.durationToleranceSeconds ?? 0.25),
        'invalid_unique_duration');
      const version = { id: randomUUID(), operationId: id, hash: r.hash, mediaPath: r.mediaPath,
        inspectionId: inspection.id, technical: t,
        seconds: t.uniqueSeconds, observed: clone(evidence.observed), timestamps: clone(evidence.timestamps), simulated: p.simulated,
        acceptance: { ...(continuationOnly ? clone(continuation) : {}),
          mode: continuationOnly ? 'user-approved-observed-state' : 'plan-match',
          behaviorMatches: evidence.behaviorMatches, orderMatches: evidence.orderMatches },
        addedStartSeconds: previous, eventId: op.quote.eventId,
        clipIds: p.events.filter(e => completed.includes(e.id)).map(e => e.clipId) };
      p.accepted = version; p.versions.push(version); op.state = 'ACCEPTED';
      op.data.inspection = { ...inspection, status: 'ACCEPTED', reviewedBy: owner, reviewedAt: this.now(), acceptance: version.acceptance };
      p.state = version.seconds >= p.targetSeconds && completed.length === p.events.length ? 'COMPLETED' : 'ACCEPTED';
      this.update(op); this.save(p); return p;
    });
  }
  cancel(owner, id) {
    return this.tx(() => {
      const p = this.project(id, owner); p.cancelled = true; p.state = 'CANCELLED'; this.save(p); return p;
    });
  }
  snapshot(owner, id) {
    const p = this.project(id, owner);
    const operations = this.db.prepare('SELECT id FROM operations WHERE project=? ORDER BY rowid').all(id)
      .map(r => this.operation(r.id, owner));
    // SUBMITTING after restart is unresolved, and is never resubmitted.
    return { ...p, operations: operations.map(o => ({ ...o,
      state: o.state === 'SUBMITTING' ? 'SUBMISSION_UNKNOWN' : o.state })) };
  }
  close() { this.db.close(); }
}

class FakeVideoProvider {
  simulated = true;
  requiresReferenceImage = true;
  spec(type, seconds) {
    return { endpoint: 'fake/video/' + type, outputMode: 'full', parameters: { seconds },
      price: { estimateMinor: 0, ceilingMinor: 0, currency: 'USD', pricedAt: Date.now(), expiresAt: Date.now() + 900000 } };
  }
  async submit(q) { return { requestId: 'fake-' + q.id }; }
  async result() {
    // Never invent a playable video or GPU/behavior measurements.
    return { simulated: true, technical: { passed: false },
      findings: ['Fake queue completed. No video generated; media and behavior review unavailable.'], confirmedMinor: 0 };
  }
}

function installVideoProduction(app, env) {
  // Always install authentication, including development; identities are server configured.
  // JSON map: user id -> access token. Values must never be logged or sent to clients.
  const credentials = JSON.parse(env.VIDEO_ACCESS_TOKENS || '{}');
  const directory = env.VIDEO_PRODUCTION_DIR || path.join(__dirname, 'data/video-production');
  const service = new VideoProduction({ directory });
  const runtime = require('./video_runtime').runtime(env, directory, id => service.findSource(id));
  if (runtime.provider) service.provider = runtime.provider;
  app.locals.videoProduction = service;
  app.get('/api/video-production/source/:id', (req, res) => {
    const expires = Number(req.query.expires);
    const signature = req.query.signature;
    const expected = runtime.sign?.(req.params.id, expires);
    if (!expected || !Number.isFinite(expires) || expires <= Date.now() || expires > Date.now() + 3600000 ||
        typeof signature !== 'string' || !/^[a-f0-9]{64}$/.test(signature) || signature.length !== expected.length ||
        !timingSafeEqual(Buffer.from(signature), Buffer.from(expected))) return res.sendStatus(403);
    const row = service.db.prepare('SELECT data,state FROM operations WHERE id=?').get(req.params.id);
    const result = row && JSON.parse(row.data).result;
    if (row?.state !== 'ACCEPTED' || !result?.mediaPath) return res.sendStatus(404);
    res.sendFile(path.resolve(result.mediaPath));
  });
  app.use('/api/video-production', (req, res, next) => {
    const token = /^Bearer (\S+)$/i.exec(req.get('authorization') || '')?.[1] || '';
    const hashed = digest(token);
    const owner = Object.keys(credentials).find(id => typeof credentials[id] === 'string' && credentials[id].length >= 24 &&
      timingSafeEqual(Buffer.from(digest(credentials[id])), Buffer.from(hashed)));
    if (!owner) return res.status(401).json({ code: 'video_access_required' });
    req.videoOwner = owner; next();
  });
  const route = handler => async (req, res) => {
    try {
      // The full immutable payload stays on the server. Inline source bytes do
      // not need to travel back to the phone with every snapshot/quote response.
      res.json(JSON.parse(JSON.stringify(await handler(req), (key, value) =>
        typeof value === 'string' && /^data:(video|image)\//.test(value) ? '[server media; content hash in quote]' : value)));
    }
    catch (e) { res.status(409).json({ code: e.code || 'video_operation_failed' }); }
  };
  app.post('/api/video-production/projects', route(r => service.create(r.videoOwner, r.body)));
  const uploadImage = require('multer')({ storage: require('multer').memoryStorage(), limits: { fileSize: 8 * 1024 * 1024, files: 1 } }).single('image');
  app.post('/api/video-production/projects/:id/reference-image', (req, res) => {
    // Check ownership before accepting bytes or running image decoding.
    try { service.project(req.params.id, req.videoOwner); } catch (_) { return res.sendStatus(404); }
    uploadImage(req, res, err => {
      if (err) return res.status(400).json({ code: 'reference_image_upload_invalid' });
      return route(r => service.setReferenceImage(r.videoOwner, r.params.id, r.file?.buffer,
        { ffmpeg: env.VIDEO_FFMPEG, ffprobe: env.VIDEO_FFPROBE }))(req, res);
    });
  });
  app.get('/api/video-production/readiness', route(() => ({
    provider: env.VIDEO_PROVIDER || 'fake', simulated: service.provider.simulated === true,
    capabilities: runtime.readiness || {},
  })));
  app.get('/api/video-production/projects/:id', route(r => service.snapshot(r.videoOwner, r.params.id)));
  app.post('/api/video-production/projects/:id/quotes', route(r => service.quote(r.videoOwner, r.params.id, r.body)));
  app.post('/api/video-production/projects/:id/cancel', route(r => service.cancel(r.videoOwner, r.params.id)));
  app.post('/api/video-production/operations/:id/approve', route(r => service.approve(r.videoOwner, r.params.id, r.body.fingerprint)));
  app.post('/api/video-production/operations/:id/submit', route(r => service.submit(r.videoOwner, r.params.id)));
  app.post('/api/video-production/operations/:id/poll', route(r => service.poll(r.videoOwner, r.params.id)));
  app.post('/api/video-production/operations/:id/review', route(r => service.review(r.videoOwner, r.params.id, r.body)));
  app.get('/api/video-production/operations/:id/media', (req, res) => {
    try {
      const op = service.operation(req.params.id, req.videoOwner);
      if (!op.data.result?.mediaPath || !['REVIEW_REQUIRED', 'ACCEPTED', 'FAILED'].includes(op.state)) return res.sendStatus(404);
      res.sendFile(path.resolve(op.data.result.mediaPath));
    } catch (_) { res.sendStatus(404); }
  });
  app.get('/api/video-production/projects/:id/clips/:clipId', async (req, res) => {
    try {
      const p = service.project(req.params.id, req.videoOwner);
      const event = p.events.find(e => e.clipId === req.params.clipId);
      const version = p.versions.find(v => v.eventId === event?.id);
      if (!version || version.simulated) return res.sendStatus(404);
      const source = version.mediaPath;
      const start = version.addedStartSeconds;
      const seconds = version.seconds - start;
      // Clip plan retains its own <=8 second contract. A longer master is never
      // bound wholesale to every graph clip.
      const operation = service.operation(version.operationId, req.videoOwner);
      const maximum = operation.quote.requestedSeconds + (operation.quote.durationToleranceSeconds ?? 0.25);
      if (!(seconds > 0 && seconds <= maximum) || !env.VIDEO_FFMPEG) return res.sendStatus(409);
      const file = path.join(directory, 'media', version.id + '-clip.mp4');
      if (!fs.existsSync(file)) {
        const temporary = path.join(directory, 'media', version.id + '-' + randomUUID() + '-clip.mp4');
        await require('node:util').promisify(require('node:child_process').execFile)(env.VIDEO_FFMPEG,
          ['-nostdin', '-y', '-ss', String(start), '-i', source, '-t', String(seconds),
            '-c:v', 'libx264', '-c:a', 'aac', temporary], { timeout: 120000 });
        fs.renameSync(temporary, file);
      }
      res.sendFile(path.resolve(file));
    } catch (_) { res.sendStatus(409); }
  });
  return service;
}
module.exports = { VideoProduction, FakeVideoProvider, installVideoProduction, digest };
