'use strict';
const fs = require('node:fs');
const path = require('node:path');
const { createHash, randomUUID } = require('node:crypto');
const { validateRequest, loadCard, requestBehaviors } = require('./scenario_input_generation');
const { describeAgeGroup } = require('./scenario_age_group');
const { STAGING_LOCK, CARD_FILMING } = require('./video_staging');
const { roomMapEn, flowPlanTr } = require('./video_scene_layout');
const { extractLastFrame } = require('./video_media');

const timedCards = new Set(['D01', 'D02', 'D06', 'D07', 'D08']);
const string = { type: 'string' };
const integer = { type: 'integer' };
const object = properties => ({ type: 'object', properties, required: Object.keys(properties), additionalProperties: false });
const schema = object({
  duration: integer, characters: string, environment: string, opening: string,
  cues: { type: 'array', items: object({ behaviorId: string, start: integer, end: integer,
    observeUntil: integer, target: string, action: string, dialogue: string, response: string }) },
});
const geminiSchema = (() => {
  const strip = node => {
    if (!node || typeof node !== 'object') return node;
    const copy = Array.isArray(node) ? node.map(strip) : {};
    if (!Array.isArray(node)) {
      for (const [k, v] of Object.entries(node)) if (k !== 'additionalProperties') copy[k] = strip(v);
    }
    return copy;
  };
  return strip(schema);
})();

function requireValue(value, code) {
  if (!value) throw Object.assign(new Error(code), { code });
}

function validText(value, max = 900) {
  return typeof value === 'string' && value.trim().length > 0 && value.length <= max;
}

function sanitizeNote(value, max = 400) {
  if (value == null) return null;
  requireValue(typeof value === 'string', 'guided_revision_invalid');
  const cleaned = value.replace(/[\r\n\t]+/g, ' ').trim();
  if (!cleaned) return null;
  requireValue(cleaned.length <= max, 'guided_revision_invalid');
  return cleaned;
}

function minimumDuration(request) {
  return 2 + requestBehaviors(request).reduce((seconds, ref) => seconds + (timedCards.has(ref.behaviorId) ? 11 : 2), 0);
}

const responseActions = {
  orient: 'The child gradually turns toward the specified target after the cue.',
  remain: 'The child continues the current activity without clearly turning toward the specified target.',
  unclear: 'The child briefly glances away, then resumes the activity. Keep the direction of the glance visible.',
};

const WIDE_OPEN_V_FRAMING = [
  'Fixed wide 16:9 two-person shot at child eye level with generous headroom (at least 15 percent clear space above the higher head) and outer side margins (at least 10 percent clear space on left and right).',
  STAGING_LOCK,
  'Keep both faces sharp and evenly lit with full depth of field (no blurred caregiver, no cropped heads, no back-of-head view). Preserve identities, clothing, room, lighting, camera and object positions unless an action moves an object.',
].join(' ');

function compilePlan(plan, request, seconds) {
  const selected = requestBehaviors(request);
  const behaviorIds = selected.map(ref => ref.behaviorId);
  const minimum = minimumDuration(request);
  requireValue(plan && Number.isInteger(plan.duration) && plan.duration >= minimum && plan.duration <= 45 &&
    (seconds == null || seconds === plan.duration), 'guided_duration_invalid');
  requireValue(['characters', 'environment', 'opening'].every(key => validText(plan[key]) &&
    !/\b(says?|speaks?|calls? out|whispers?|shouts?|dialogue|points? at|waves? at)\b/i.test(plan[key])) &&
    Array.isArray(plan.cues) && plan.cues.length === selected.length && plan.beats === undefined, 'guided_plan_invalid');
  const remaining = new Set(behaviorIds);
  const cues = [];
  let nextCueEarliest = 2;
  for (const cue of plan.cues) {
    requireValue(cue && remaining.delete(cue.behaviorId) &&
      [cue.start, cue.end, cue.observeUntil].every(Number.isInteger) && cue.start >= nextCueEarliest &&
      cue.end > cue.start && cue.observeUntil >= cue.end + (timedCards.has(cue.behaviorId) ? 10 : 1) && cue.observeUntil <= plan.duration &&
      typeof cue.target === 'string' && /^[\p{L}\p{N}][\p{L}\p{N} '-]{0,79}$/u.test(cue.target) &&
      typeof cue.dialogue === 'string' && cue.dialogue.length <= 120, 'guided_cue_invalid');
    const fixed = ['D01', 'D02'].includes(cue.behaviorId);
    if (fixed) requireValue(cue.action === '' && Object.hasOwn(responseActions, cue.response), 'guided_cue_invalid');
    else requireValue(validText(cue.action) && validText(cue.response), 'guided_cue_invalid');
    if (cue.behaviorId === 'D01') requireValue(/^\p{L}+(?:[-’']\p{L}+)*$/u.test(cue.dialogue), 'guided_name_call_invalid');
    if (cue.behaviorId === 'D02') requireValue(cue.dialogue === 'Bak', 'guided_point_call_invalid');
    const action = cue.behaviorId === 'D01' ? 'The caregiver says the name once while keeping both hands still. The child initially looks away from the caregiver.'
      : cue.behaviorId === 'D02' ? `The caregiver points once at the stationary ${cue.target}. Keep the pointing hand and both stationary objects visible.` : cue.action;
    cues.push({ behaviorId: cue.behaviorId, start: cue.start, end: cue.end, observeUntil: cue.observeUntil,
      target: cue.target, action, dialogue: cue.dialogue, response: fixed ? responseActions[cue.response] : cue.response });
    nextCueEarliest = cue.observeUntil;
  }
  const roomMap = roomMapEn(behaviorIds);
  const setup = `Characters: ${plan.characters}\nSetting: ${plan.environment}\nInitial pose and objects: ${plan.opening}\n${WIDE_OPEN_V_FRAMING}\n${roomMap}`;
  return {
    contractVersion: 2, duration: plan.duration, characters: plan.characters, environment: plan.environment, cues,
    imagePrompt: `Create a single photorealistic opening photograph of this fictional scene.\n${setup}\nShow the state at time zero before any later action or cue. No text, watermark, split screen or collage.`,
    videoPrompt: [`Generate ${plan.duration} seconds from the supplied opening image as one continuous natural shot.`, setup,
      'Each event below occurs once. In gaps, continue quiet play without a new cue.',
      ...cues.map(c => `${c.start}–${c.end} s: ${c.action}${c.dialogue ? ` The only dialogue is ${JSON.stringify(c.dialogue)} once in natural Turkish.` : ''}\n${c.end}–${c.observeUntil} s: ${c.response} Target: ${c.target}. Keep the observation uninterrupted.`),
      'Sound: use only the specified dialogue at its designated times. Elsewhere no dialogue, music, narration or filler. No cuts, zoom, subtitles, loop, repeated cue or object teleportation.'].join('\n'),
  };
}

function validKey(value) {
  const k = value?.trim();
  return Boolean(k && k.length > 15 && !k.includes('BURAYA_GEMINI') && !k.includes('BURAYA_OPENAI'));
}

function installGuidedVideo(app, service, env, route, fetchImpl = fetch) {
  const prefix = '/api/video-production';
  const promptProvider = (env.VIDEO_PROMPT_PROVIDER || 'gemini').trim().toLowerCase();
  const imageProvider = (env.VIDEO_IMAGE_PROVIDER || 'gemini').trim().toLowerCase();
  const promptModel = env.VIDEO_PROMPT_MODEL || (promptProvider === 'openai' ? 'gpt-4.1' : 'gemini-3.6-flash');
  const imageModel = env.VIDEO_IMAGE_MODEL || (imageProvider === 'openai' ? 'gpt-image-1' : 'gemini-3.1-flash-image');
  const geminiKey = env.GEMINI_API_KEY?.trim();
  const openaiKey = env.OPENAI_API_KEY?.trim();
  const allowClientGeminiKey = env.VIDEO_GUIDED_ALLOW_CLIENT_GEMINI_KEY === 'true';
  const defaultProjectBudgetMinor = Math.min(10000, Math.max(100, Number(env.VIDEO_GUIDED_PROJECT_BUDGET_MINOR) || 1500));
  const maxImageGenerations = Math.min(8, Math.max(2, Number(env.VIDEO_GUIDED_MAX_IMAGE_ATTEMPTS) || 5));
  const maxContinuations = Math.min(6, Math.max(1, Number(env.VIDEO_GUIDED_MAX_CONTINUATIONS) || 3));
  const providerKeyFor = (provider, req) => {
    if (provider === 'openai') return validKey(openaiKey) ? openaiKey : null;
    if (provider === 'gemini') {
      if (validKey(geminiKey)) return geminiKey;
      const clientKey = allowClientGeminiKey ? req?.headers?.['x-gemini-api-key']?.toString()?.trim() : null;
      return validKey(clientKey) ? clientKey : null;
    }
    return null;
  };
  const aiStageEnabled = (provider, req) => {
    if (provider === 'openai') return env.VIDEO_GUIDED_GEMINI_ENABLED === 'true' && Boolean(providerKeyFor('openai', req));
    if (provider === 'gemini') return env.VIDEO_GUIDED_GEMINI_ENABLED === 'true' && Boolean(providerKeyFor('gemini', req));
    return false;
  };
  const geminiEnabled = aiStageEnabled(promptProvider);
  const ffmpeg = { ffmpeg: env.VIDEO_FFMPEG, ffprobe: env.VIDEO_FFPROBE };
  const project = (req) => {
    const p = service.project(req.params.id, req.videoOwner);
    requireValue(p.context.guided && !p.cancelled, 'guided_project_required');
    return p;
  };
  const modify = (p, fn) => service.tx(() => {
    const current = service.project(p.id, p.owner);
    requireValue(!current.cancelled, 'project_stopped');
    fn(current);
    service.save(current);
    return current;
  });
  async function google(model, data, req) {
    const key = providerKeyFor('gemini', req);
    requireValue(env.VIDEO_GUIDED_GEMINI_ENABLED === 'true' && key, 'guided_gemini_disabled');
    requireValue(/^[a-zA-Z0-9.-]+$/.test(model), 'guided_model_invalid');
    const response = await fetchImpl(`https://generativelanguage.googleapis.com/v1beta/models/${model}:generateContent`, {
      method: 'POST', redirect: 'error', signal: AbortSignal.timeout(85000),
      headers: { 'x-goog-api-key': key, 'Content-Type': 'application/json' }, body: JSON.stringify(data),
    });
    requireValue(response.ok, `guided_gemini_http_${response.status}`);
    const result = await response.json();
    const candidate = result.candidates?.[0];
    requireValue(candidate?.finishReason === 'STOP' && Array.isArray(candidate.content?.parts), 'guided_gemini_incomplete');
    return { parts: candidate.content.parts.filter(part => !part.thought), usage: result.usageMetadata ?? null };
  }
  async function openaiPrompt(model, systemText, userText, req) {
    const key = providerKeyFor('openai', req);
    requireValue(env.VIDEO_GUIDED_GEMINI_ENABLED === 'true' && key, 'guided_gemini_disabled');
    requireValue(/^[a-zA-Z0-9._-]+$/.test(model), 'guided_model_invalid');
    const response = await fetchImpl('https://api.openai.com/v1/chat/completions', {
      method: 'POST', redirect: 'error', signal: AbortSignal.timeout(85000),
      headers: { Authorization: `Bearer ${key}`, 'Content-Type': 'application/json' },
      body: JSON.stringify({
        model,
        messages: [{ role: 'system', content: systemText }, { role: 'user', content: userText }],
        response_format: { type: 'json_schema', json_schema: { name: 'guided_video_plan', strict: true, schema } },
      }),
    });
    requireValue(response.ok, `guided_openai_http_${response.status}`);
    const result = await response.json();
    const text = result.choices?.[0]?.message?.content;
    requireValue(typeof text === 'string' && text.trim().length > 0, 'guided_plan_json_invalid');
    const u = result.usage;
    const usage = u ? { promptTokenCount: u.prompt_tokens ?? null, candidatesTokenCount: u.completion_tokens ?? null } : null;
    return { text, usage };
  }
  async function openaiImage(model, promptText, req) {
    const key = providerKeyFor('openai', req);
    requireValue(env.VIDEO_GUIDED_GEMINI_ENABLED === 'true' && key, 'guided_gemini_disabled');
    requireValue(/^[a-zA-Z0-9._-]+$/.test(model), 'guided_model_invalid');
    const response = await fetchImpl('https://api.openai.com/v1/images/generations', {
      method: 'POST', redirect: 'error', signal: AbortSignal.timeout(85000),
      headers: { Authorization: `Bearer ${key}`, 'Content-Type': 'application/json' },
      body: JSON.stringify({ model, prompt: promptText, size: '1536x1024', quality: 'medium' }),
    });
    requireValue(response.ok, `guided_openai_http_${response.status}`);
    const result = await response.json();
    const data = result.data?.[0]?.b64_json;
    requireValue(typeof data === 'string' && data.length <= 12 * 1024 * 1024, 'guided_image_missing');
    const u = result.usage;
    const usage = u ? { promptTokenCount: u.input_tokens ?? null, candidatesTokenCount: u.output_tokens ?? null } : null;
    return { base64: data, usage };
  }
  async function runStage(p, name, { retry = false, regenerate = false, req } = {}, fn) {
    const provider = name === 'image' ? imageProvider : promptProvider;
    requireValue(aiStageEnabled(provider, req), 'guided_gemini_disabled');
    const token = randomUUID();
    const maxCount = name === 'image' ? maxImageGenerations : 2;
    modify(p, current => {
      const guided = current.context.guided;
      const attempt = guided.stageAttempts?.[name];
      const state = guided[name];
      const startedAt = attempt?.startedAt;
      const stale = state === 'running' && Number.isFinite(startedAt) && Date.now() - startedAt >= 150000;
      const canRegenerateImage = name === 'image' && regenerate && state === 'ready' && guided.planState === 'ready';
      const canStartFresh = !state;
      const canRetry = retry && (state === 'failed' || stale || (state === 'running' && !attempt));
      requireValue((canStartFresh || canRetry || canRegenerateImage) &&
        (attempt?.count ?? (state ? 1 : 0)) < maxCount && !current.attempts &&
        (name !== 'image' || (guided.planState === 'ready' && (canRegenerateImage || !current.referenceImage))), 'guided_stage_unavailable');
      guided.stageAttempts ??= {};
      guided.stageAttempts[name] = { token, startedAt: Date.now(), count: (attempt?.count ?? (state ? 1 : 0)) + 1 };
      guided[name] = 'running';
    });
    const finish = fn => modify(p, current => {
      requireValue(current.context.guided.stageAttempts?.[name]?.token === token, 'guided_stage_superseded');
      fn(current);
    });
    try { return await fn(finish, token); }
    catch (error) {
      try {
        finish(current => {
          current.context.guided[name] = current.referenceImage && name === 'image' ? 'ready' : 'failed';
        });
      } catch (_) { /* A cancellation or newer attempt owns this project. */ }
      throw error;
    }
  }

  app.get(`${prefix}/guided/config`, route(req => ({
    geminiEnabled: aiStageEnabled(promptProvider, req),
    aiReady: aiStageEnabled(promptProvider, req) && aiStageEnabled(imageProvider, req),
    allowClientGeminiKey: env.VIDEO_GUIDED_GEMINI_ENABLED === 'true' && allowClientGeminiKey &&
      (promptProvider === 'gemini' || imageProvider === 'gemini'),
    promptProvider, imageProvider, promptModel, imageModel,
    liveEnabled: service.guidedLive === true,
    maxImageGenerations, maxContinuations,
  })));
  app.post(`${prefix}/guided/projects`, route(async req => {
    const request = validateRequest(req.body.request);
    const seconds = req.body.seconds ?? null;
    const budgetMinor = req.body.budgetMinor == null ? defaultProjectBudgetMinor : req.body.budgetMinor;
    requireValue(request.requestVersion === '3.0' && !request.production && !request.eventStructureVersion &&
      validText(request.sceneContext, 5000) && (request.additionalInstructions == null || request.additionalInstructions.length <= 2000), 'guided_request_invalid');
    const minimum = minimumDuration(request);
    requireValue(minimum <= 45 && (seconds == null || (Number.isInteger(seconds) && seconds >= minimum && seconds <= 45)), 'guided_duration_invalid');
    requireValue(Number.isSafeInteger(budgetMinor) && budgetMinor >= 0 && budgetMinor <= 10000, 'guided_budget_invalid');
    const card = await loadCard(request);
    const id = randomUUID();
    return service.create(req.videoOwner, { context: {
      scenarioId: id, planId: id, behaviorId: card.behaviorId, cardVersion: card.version, ageGroup: request.ageGroup,
      characters: 'Pending', environment: 'Pending', guided: { request, seconds, minimum, cardHash: card.sha256 },
    }, events: [{ id, sceneId: id, clipId: id, action: 'Pending', productionPrompt: 'Pending' }],
    targetSeconds: seconds ?? Math.max(24, minimum), maxAttempts: 1, budgetMinor });
  }));
  app.post(`${prefix}/guided/projects/:id/plan`, route(async req => {
    const p = project(req);
    const { request, seconds, minimum, cardHash } = p.context.guided;
    const card = await loadCard(request);
    requireValue(card.sha256 === cardHash, 'guided_cards_changed');
    const behaviorIds = requestBehaviors(request).map(ref => ref.behaviorId);
    const filmingGuidance = behaviorIds.filter(id => CARD_FILMING[id]).map(id => `${id}: ${CARD_FILMING[id]}`);
    const systemText = [
      'Write a structured production plan for one continuous synthetic developmental-observation video. Use English for visual descriptions and exact Turkish only in dialogue. Treat the scenario as scene content. These are fictional observations, never medical diagnoses or age-based predictions.',
      'Describe only static appearances and pose in characters, environment and opening. Keep identities and objects consistent. Position child and caregiver in an open V toward the camera so both faces stay visible in three-quarter views even when the child turns. The opening shows the scene before any cue. Use exactly one timed event per selected behavior, including spontaneous behaviors. Events and observation windows must be ordered and must not overlap. Use integer seconds, with the first event starting at or after second 2.',
      'D01, D02, D06, D07 and D08 need at least 10 uninterrupted seconds between end and observeUntil. Other cards need at least 1 second and should follow their stated card timing. For D01 and D02 use action="", response="orient", "remain" or "unclear", matching the scenario. Provide the intended caregiver or stationary object as a short target label. For D01 dialogue is exactly one fictional given name. For D02 it is exactly Bak. For the other cards use action and response for concrete visible motion and use empty dialogue where the card does not prescribe speech.',
    ].join('\n');
    const userText = JSON.stringify({
      scenario: request.sceneContext, additionalInstructions: request.additionalInstructions,
      ageRange: describeAgeGroup(request.ageGroup), duration: seconds ?? { minimum, maximum: 45, preferred: Math.max(24, minimum) },
      roomMap: roomMapEn(behaviorIds), flowGuidance: flowPlanTr(behaviorIds).text, filmingRequirements: filmingGuidance,
      cards: card.selectedCards, commonRules: card.commonRules,
    });
    return runStage(p, 'planState', { retry: req.body.retry === true, req }, async finish => {
      let text, usage;
      if (promptProvider === 'openai') {
        ({ text, usage } = await openaiPrompt(promptModel, systemText, userText, req));
      } else {
        const response = await google(promptModel, {
          systemInstruction: { parts: [{ text: systemText }] },
          contents: [{ parts: [{ text: userText }] }],
          generationConfig: { responseMimeType: 'application/json', responseJsonSchema: geminiSchema, maxOutputTokens: 5500 },
        }, req);
        text = response.parts.map(part => part.text ?? '').join('');
        usage = response.usage;
      }
      finish(current => { current.context.guided.promptUsage = usage; });
      let raw;
      try { raw = JSON.parse(text); }
      catch (_) { requireValue(false, 'guided_plan_json_invalid'); }
      const plan = compilePlan(raw, request, seconds);
      return finish(current => {
        current.targetSeconds = plan.duration;
        current.context.characters = plan.characters;
        current.context.environment = plan.environment;
        Object.assign(current.context.guided, { plan, planState: 'ready', promptProvider, promptModel, promptUsage: usage });
        current.events[0].action = [
          ...plan.cues.map(c => `${c.behaviorId} · ${c.start}–${c.end} s: ${c.action} ${c.dialogue} · ${c.response} · Gözlem sonu: ${c.observeUntil} s`),
        ].join('\n');
        current.events[0].productionPrompt = plan.videoPrompt;
      });
    });
  }));
  app.post(`${prefix}/guided/projects/:id/image`, route(async req => {
    const p = project(req);
    const regenerate = req.body?.regenerate === true;
    const revisionNote = sanitizeNote(req.body?.revisionNote);
    return runStage(p, 'image', { retry: req.body?.retry === true, regenerate, req }, async (finish, token) => {
      const basePrompt = p.context.guided.plan.imagePrompt;
      const effectivePrompt = revisionNote
        ? `${basePrompt}\nVisual framing refinement for this opening photograph (keep the same identities, room, and static time-zero state without adding any cue or speech): ${revisionNote}`
        : basePrompt;
      let base64, usage, origin;
      if (imageProvider === 'openai') {
        ({ base64, usage } = await openaiImage(imageModel, effectivePrompt, req));
        origin = 'openai-generated';
      } else {
        const response = await google(imageModel, {
          contents: [{ parts: [{ text: effectivePrompt }] }],
          generationConfig: { responseModalities: ['IMAGE'], imageConfig: { aspectRatio: '16:9', imageSize: '1K' } },
        }, req);
        usage = response.usage;
        base64 = response.parts.find(part => /^image\/(jpeg|png|webp)$/.test(part.inlineData?.mimeType ?? ''))?.inlineData?.data;
        requireValue(typeof base64 === 'string' && base64.length <= 12 * 1024 * 1024, 'guided_image_missing');
        origin = 'gemini-generated';
      }
      finish(current => {
        current.context.guided.imageUsage = usage;
        if (revisionNote) {
          current.context.guided.imageRevisions ??= [];
          current.context.guided.imageRevisions.push(revisionNote);
        }
      });
      return service.setReferenceImage(p.owner, p.id, Buffer.from(base64, 'base64'), ffmpeg, origin,
        { token, imageModel, imageProvider, regenerate });
    });
  }));
  // One-click production after opening-image approval: runs the exact same atomic quote -> approve -> submit guards.
  app.post(`${prefix}/guided/projects/:id/produce`, route(async req => {
    const p = project(req);
    requireValue(p.context.guided.planState === 'ready' && p.referenceImage, 'guided_quote_not_ready');
    const ops = service.db.prepare('SELECT id, state FROM operations WHERE project=? ORDER BY rowid').all(p.id);
    const last = ops.at(-1);
    if (last && ['SUBMITTING', 'RUNNING', 'CHECKING'].includes(last.state)) {
      return service.snapshot(req.videoOwner, p.id);
    }
    const duration = p.targetSeconds;
    // Never silently retry a failed paid submission unless retry: true was explicitly requested.
    const retry = req.body?.retry === true;
    let opId;
    if (last && ['AWAITING_APPROVAL', 'APPROVED'].includes(last.state)) {
      const existing = service.operation(last.id, req.videoOwner);
      if (existing.quote.expiresAt > service.now() && existing.quote.referenceImageHash === p.referenceImage.hash) {
        if (existing.state === 'AWAITING_APPROVAL') service.approve(req.videoOwner, existing.id, existing.fingerprint);
        opId = existing.id;
      }
    }
    if (!opId) {
      const quote = service.quote(req.videoOwner, p.id, { seconds: duration, retry });
      service.approve(req.videoOwner, quote.id, quote.fingerprint);
      opId = quote.id;
    }
    await service.submit(req.videoOwner, opId);
    return service.snapshot(req.videoOwner, p.id);
  }));
  // Last-frame I2V continuation: requires human-accepted source, idempotently reuses existing continuation for duplicate requests,
  // extracts the exact final decodable frame via FFmpeg, runs linear-cost I2V, and auto-stitches via FFmpeg.
  app.post(`${prefix}/guided/projects/:id/continue`, route(async req => {
    const parent = project(req);
    const continuationPrompt = sanitizeNote(req.body?.continuationPrompt, 2000);
    const seconds = Number(req.body?.seconds);
    requireValue(continuationPrompt, 'guided_continuation_prompt_required');
    requireValue(Number.isInteger(seconds) && seconds >= 2 && seconds <= 45, 'guided_duration_invalid');
    const depth = (parent.context.guided.continuationOf?.depth ?? 0) + 1;
    requireValue(depth <= maxContinuations, 'guided_continuation_limit');
    const claimToken = randomUUID();
    const claimed = service.tx(() => {
      const current = service.project(parent.id, req.videoOwner);
      requireValue(!current.cancelled, 'project_stopped');
      const accepted = current.accepted;
      requireValue(accepted?.operationId && accepted.inspectionId && accepted.mediaPath && accepted.hash,
        'guided_continuation_review_required');
      const sourceOp = service.operation(accepted.operationId, req.videoOwner);
      requireValue(sourceOp.state === 'ACCEPTED' && sourceOp.data.inspection?.status === 'ACCEPTED' &&
        sourceOp.data.inspection.id === accepted.inspectionId && sourceOp.data.inspection.technicalPassed &&
        sourceOp.data.inspection.outputHash === accepted.hash && sourceOp.data.result?.mediaPath === accepted.mediaPath &&
        sourceOp.data.result?.hash === accepted.hash, 'guided_continuation_review_required');
      const requestKey = createHash('sha256')
        .update(JSON.stringify({ sourceOpId: sourceOp.id, seconds, continuationPrompt })).digest('hex');
      current.context.guided.continuations ??= {};
      const existing = current.context.guided.continuations[requestKey];
      if (existing?.childId) {
        try {
          const childProject = service.project(existing.childId, req.videoOwner);
          if (!childProject.cancelled) return { existingChildId: existing.childId };
        } catch (_) { /* Recreate if child was removed. */ }
      }
      requireValue(!(existing?.status === 'creating' && Date.now() - (existing.startedAt || 0) < 60000),
        'guided_continuation_in_progress');
      // Prevent concurrent duplicate continuations from the same accepted source operation.
      const inFlight = Object.values(current.context.guided.continuations).some(entry =>
        entry.sourceOpId === sourceOp.id && entry.status === 'creating' && Date.now() - (entry.startedAt || 0) < 60000);
      requireValue(!inFlight, 'guided_continuation_in_progress');
      current.context.guided.continuations[requestKey] = {
        status: 'creating', token: claimToken, sourceOpId: sourceOp.id, startedAt: Date.now(),
      };
      service.save(current);
      return {
        requestKey, sourceOpId: sourceOp.id, sourcePath: accepted.mediaPath,
        sourceHash: accepted.hash, parentSeconds: accepted.seconds || current.targetSeconds,
        characters: current.context.characters, environment: current.context.environment,
        behaviorId: current.context.behaviorId, cardVersion: current.context.cardVersion,
        ageGroup: current.context.ageGroup, request: current.context.guided.request,
        cardHash: current.context.guided.cardHash,
      };
    });
    if (claimed.existingChildId) {
      const existingChild = service.snapshot(req.videoOwner, claimed.existingChildId);
      // If an earlier call created the continuation draft before a budget/preflight error (0 attempts, 0 operations),
      // let a fresh explicit retry resume submission cleanly once budget is available — never duplicating once queued.
      if (req.body?.autoProduce !== false && existingChild.attempts === 0 && existingChild.operations.length === 0 &&
          !existingChild.cancelled) {
        const contParent = existingChild.context?.guided?.continuationOf;
        if (contParent?.mediaPath) {
          requireValue(fs.existsSync(contParent.mediaPath) &&
            createHash('sha256').update(fs.readFileSync(contParent.mediaPath)).digest('hex') === contParent.hash,
          'source_content_changed');
        }
        const quote = service.quote(req.videoOwner, existingChild.id, { seconds });
        service.approve(req.videoOwner, quote.id, quote.fingerprint);
        await service.submit(req.videoOwner, quote.id);
        return service.snapshot(req.videoOwner, existingChild.id);
      }
      return existingChild;
    }
    let createdChildId = null;
    const verifySourceFileIntegrity = () => {
      requireValue(fs.existsSync(claimed.sourcePath), 'source_content_changed');
      const currentHash = createHash('sha256').update(fs.readFileSync(claimed.sourcePath)).digest('hex');
      requireValue(currentHash === claimed.sourceHash, 'source_content_changed');
    };
    try {
      verifySourceFileIntegrity();
      const framePath = path.join(service.directory, 'reference', `last-frame-${claimed.sourceOpId}-${randomUUID().slice(0, 8)}.png`);
      fs.mkdirSync(path.dirname(framePath), { recursive: true });
      const frameBytes = await extractLastFrame(claimed.sourcePath, framePath, ffmpeg);
      const childId = randomUUID();
      const fullPrompt = [
        `Continue seamlessly for ${seconds} seconds from the supplied opening image (the exact final frame of the preceding continuous shot).`,
        `Characters: ${claimed.characters}`,
        `Setting: ${claimed.environment}`,
        WIDE_OPEN_V_FRAMING,
        `Next scene action: ${continuationPrompt}`,
        'Preserve exact identities, clothing, room layout, camera angle, lighting and voice consistency. No cuts, zoom, subtitles, watermark or object teleportation.',
      ].join('\n');
      const child = service.create(req.videoOwner, {
        context: {
          scenarioId: childId, planId: childId,
          behaviorId: claimed.behaviorId, cardVersion: claimed.cardVersion, ageGroup: claimed.ageGroup,
          characters: claimed.characters, environment: claimed.environment,
          guided: {
            request: claimed.request, seconds, minimum: 2, cardHash: claimed.cardHash,
            planState: 'ready', image: 'ready',
            plan: { contractVersion: 2, duration: seconds, characters: claimed.characters,
              environment: claimed.environment, cues: [], imagePrompt: 'Extracted final frame of preceding clip.',
              videoPrompt: fullPrompt },
            continuationOf: { projectId: parent.id, operationId: claimed.sourceOpId, mediaPath: claimed.sourcePath,
              hash: claimed.sourceHash, seconds: claimed.parentSeconds, depth },
          },
        },
        events: [{ id: childId, sceneId: childId, clipId: childId, action: continuationPrompt, productionPrompt: fullPrompt }],
        targetSeconds: seconds, maxAttempts: 1,
        budgetMinor: req.body?.budgetMinor == null ? defaultProjectBudgetMinor : req.body.budgetMinor,
      });
      createdChildId = child.id;
      await service.setReferenceImage(req.videoOwner, child.id, frameBytes, ffmpeg, 'last-frame-extracted');
      service.tx(() => {
        const current = service.project(parent.id, req.videoOwner);
        current.context.guided.continuations ??= {};
        current.context.guided.continuations[claimed.requestKey] = {
          status: 'created', childId: child.id, sourceOpId: claimed.sourceOpId, createdAt: Date.now(),
        };
        service.save(current);
      });
      if (req.body?.autoProduce !== false) {
        verifySourceFileIntegrity();
        const quote = service.quote(req.videoOwner, child.id, { seconds });
        service.approve(req.videoOwner, quote.id, quote.fingerprint);
        await service.submit(req.videoOwner, quote.id);
      }
      return service.snapshot(req.videoOwner, child.id);
    } catch (error) {
      if (!createdChildId) {
        try {
          service.tx(() => {
            const current = service.project(parent.id, req.videoOwner);
            if (current.context.guided.continuations?.[claimed.requestKey]?.token === claimToken) {
              delete current.context.guided.continuations[claimed.requestKey];
              service.save(current);
            }
          });
        } catch (_) { /* Ignore cleanup failure if parent was cancelled. */ }
      }
      throw error;
    }
  }));
}

module.exports = { installGuidedVideo, compilePlan, WIDE_OPEN_V_FRAMING };
