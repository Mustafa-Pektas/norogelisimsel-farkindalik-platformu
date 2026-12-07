'use strict';
// Creates/reopens a proposal. There is deliberately no approve/submit call here.
const fs = require('node:fs');
const path = require('node:path');
const dotenv = require('dotenv');
const { runtime } = require('./video_runtime');
const { VideoProduction } = require('./video_production');

async function prepareTrial() {
  const env = { ...dotenv.parse(fs.readFileSync(path.join(__dirname, '.env'))),
    ...dotenv.parse(fs.readFileSync(path.join(__dirname, '.env.video.local'))), ...process.env };
  const output = path.resolve(__dirname, '../outputs/video_live_setup_' + new Date().toISOString().slice(0, 10).replace(/-/g, ''));
  fs.mkdirSync(output, { recursive: true });
  const recordPath = path.join(output, 'first-trial-proposal.json');
  const supplied = process.argv.find(a => a.startsWith('--image='))?.slice('--image='.length);
  const service = new VideoProduction({ directory: env.VIDEO_PRODUCTION_DIR });
  try {
    service.provider = runtime({ ...env, VIDEO_PROVIDER: 'fal', VIDEO_EXTERNAL_NETWORK: 'true' },
      env.VIDEO_PRODUCTION_DIR, id => service.findSource(id)).provider;
    let old = fs.existsSync(recordPath) ? JSON.parse(fs.readFileSync(recordPath, 'utf8')) : null;
    if (old && supplied && service.project(old.projectId, 'local').cancelled) {
      fs.writeFileSync(path.join(output, 'cancelled-trial-' + old.operationId + '.json'), JSON.stringify(old, null, 2));
      old = null;
    }
    let project; let quote;
    if (old) {
      project = service.project(old.projectId, 'local');
      const op = service.operation(old.operationId, 'local');
      if (project.cancelled) throw Error('old_text_only_trial_cancelled_create_image_based_project_in_app');
      if (!['AWAITING_APPROVAL', 'APPROVED'].includes(op.state)) throw Error('trial_already_started_or_reviewed');
      if (op.quote.expiresAt > Date.now()) quote = { ...op.quote, fingerprint: op.fingerprint };
    } else {
      if (!supplied) throw Error('reference_image_required_use_video_trial_with_image_path');
      const graph = JSON.parse(fs.readFileSync(path.resolve(__dirname, '../mobile_skeleton/assets/scenarios/d01_scenario_graph.json'), 'utf8'));
      const plan = JSON.parse(fs.readFileSync(path.resolve(__dirname, '../mobile_skeleton/assets/scenarios/d01_clip_plan.json'), 'utf8'));
      const scenePath = []; let scene = graph.startSceneId;
      while (scene) {
        if (scenePath.includes(scene)) throw Error('scenario_cycle');
        scenePath.push(scene);
        if (graph.endSceneIds.includes(scene)) break;
        scene = graph.transitions.find(e => e.fromSceneId === scene)?.toSceneId;
      }
      const clips = scenePath.flatMap(id => plan.clips.filter(c => c.sceneId === id).sort((a, b) => a.orderInScene - b.orderInScene));
      if (!clips.length) throw Error('scenario_clip_missing');
      project = service.create('local', { context: { scenarioId: graph.scenarioId, planId: plan.planId,
        behaviorId: graph.behaviorId, cardVersion: graph.cardVersion, ageGroup: graph.ageGroup || { ageMonths: graph.ageMonths },
        characters: plan.continuityNotes, environment: plan.continuityNotes,
        graph, plan, selectedScenePath: scenePath, purpose: 'First paid trial proposal only; existing manually authored D01 sample.' },
        events: clips.map(c => ({ id: c.id, clipId: c.id, sceneId: c.sceneId, action: c.plannedAction,
          productionPrompt: c.productionPrompt, targetDurationS: c.targetDurationS })), budgetMinor: 54, maxAttempts: 1, targetSeconds: 60 });
    }
    if (!project.referenceImage) {
      // A local path is explicit user input; it is decoded/stored locally and
      // never sent to fal until a separate video operation is approved.
      if (!supplied) throw Error('reference_image_required_use_video_trial_with_image_path');
      project = await service.setReferenceImage('local', project.id, fs.readFileSync(path.resolve(supplied)),
        { ffmpeg: env.VIDEO_FFMPEG, ffprobe: env.VIDEO_FFPROBE });
      quote = null;
    }
    if (!quote) quote = service.quote('local', project.id, { seconds: project.events[0].targetDurationS });
    const proposal = { projectId: project.id, operationId: quote.id, fingerprint: quote.fingerprint,
      endpoint: quote.endpoint, seconds: quote.requestedSeconds, resolution: quote.parameters.resolution,
      estimateUsd: quote.estimateMinor / 100, approvalCeilingUsd: quote.ceilingMinor / 100,
      expiresAt: new Date(quote.expiresAt).toISOString(), state: service.operation(quote.id, 'local').state,
      source: 'User-provided image and existing D01 first video prompt.', referenceImageHash: quote.referenceImageHash,
      action: project.events[0].action, fullPrompt: quote.prompt, fallbackControl: quote.fallbackControl,
      budgetPolicy: 'One attempt only; this approval cannot start any extend or retry.',
      generationCalls: 0 };
    fs.writeFileSync(recordPath, JSON.stringify(proposal, null, 2));
    console.log(JSON.stringify(proposal, null, 2));
    return proposal;
  } finally { service.close(); }
}
if (require.main === module) {
  prepareTrial().catch(e => { console.error('Trial preparation failed: ' + (e.code || e.message || e.name)); process.exitCode = 1; });
}
module.exports = { prepareTrial };
