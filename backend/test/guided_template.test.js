'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { compileTemplatePlan, normalizeTemplate } = require('../guided_template');
const { speechGate, chooseCut } = require('../video_seam');

const babaKiz = {
  childName: 'Deniz', pronoun: 'she', adult: 'father', target: 'the red ball on the white shelf behind them',
  segments: [
    [['D01', 'tipik'], ['D02', 'atipik'], ['D06', 'atipik']],
    [['D05', 'atipik'], ['D09', 'tipik'], ['D07', 'tipik']],
    [['D10', 'atipik'], ['D01', 'tipik'], ['D07', 'tipik']],
  ],
};

test('template plan: fixed 3 x 45 s, 3 cues per segment, prompt rules, no clinical terms', () => {
  const plan = compileTemplatePlan(babaKiz, ['D01', 'D02', 'D06', 'D05', 'D09', 'D07', 'D10'], 'seri1_v1_babakiz');
  assert.equal(plan.source, 'template');
  assert.equal(plan.duration, 135);
  assert.deepEqual(plan.segments.map(s => [s.startS, s.endS, s.cues.length]), [[0, 45, 3], [45, 90, 3], [90, 135, 3]]);
  assert.deepEqual(plan.cues.map(c => c.start), [5, 20, 36, 49, 65, 82, 94, 109, 121]);
  for (const s of plan.segments) {
    assert.match(s.videoPrompt, /Silence rule:/);
    assert.match(s.videoPrompt, /Timing rule:/);
    assert.match(s.videoPrompt, /No on-screen text/);
    assert.doesNotMatch(s.videoPrompt, /autis|atypical|delay|diagnos|"/i);
    for (const c of s.cues) assert.ok(c.observeUntil <= 45 && c.start < c.end);
  }
  assert.match(plan.segments[0].videoPrompt, /Only in the last 2 seconds/);
  assert.doesNotMatch(plan.segments[2].videoPrompt, /Only in the last 2 seconds/);
  // Ardışık parçalar aynı kapanış pozunu almaz.
  const pose = s => s.videoPrompt.split('\n').find(l => l.startsWith('Only in the last'));
  assert.notEqual(pose(plan.segments[0]), pose(plan.segments[1]));
  assert.equal(plan.cues.find(c => c.behaviorId === 'D01').dialogue, 'Deniz');
  assert.deepEqual(plan.untried, ['D10 atipik']);
});

test('template cards list: grouped by material, empty slots filled by a second trial of D01/D07/D06', () => {
  const cards = [['D01', 'tipik'], ['D02', 'atipik'], ['D06', 'atipik'], ['D05', 'atipik'], ['D09', 'tipik'],
    ['D07', 'tipik'], ['D10', 'tipik'], ['D08', 'tipik']];
  const plan = compileTemplatePlan({ childName: 'Deniz', pronoun: 'he', adult: 'mother', cards }, null, 'x');
  assert.deepEqual(plan.segments.map(s => s.cues.map(c => c.behaviorId)),
    [['D01', 'D02', 'D06'], ['D05', 'D09', 'D07'], ['D10', 'D08', 'D01']]);
  assert.equal(plan.cues.filter(c => c.behaviorId === 'D01').length, 2);
  assert.throws(() => compileTemplatePlan({ childName: 'Deniz', pronoun: 'he', adult: 'mother', cards: [['D02', 'tipik'], ['D09', 'tipik']] }, null),
    /guided_template_not_enough_cues/);
});

test('template validation: behaviors must match, D08 after D10, no long empty gaps', () => {
  assert.throws(() => normalizeTemplate(babaKiz, ['D01', 'D02']), /guided_template_behaviors_mismatch/);
  assert.throws(() => normalizeTemplate({ ...babaKiz, childName: '"Deniz"' }, null), /guided_template_name_invalid/);
  const d08First = { ...babaKiz, segments: [babaKiz.segments[0], babaKiz.segments[1],
    [['D08', 'tipik'], ['D10', 'tipik'], ['D07', 'atipik']]] };
  assert.throws(() => compileTemplatePlan(d08First, null), /guided_template_d08_before_d10/);
  const sparse = { ...babaKiz, segments: [[['D01', 'atipik'], ['D06', 'tipik'], ['D01', 'atipik']], babaKiz.segments[1], babaKiz.segments[2]] };
  assert.throws(() => compileTemplatePlan(sparse, null), /guided_template_gap_too_long/);
  assert.throws(() => compileTemplatePlan({ ...babaKiz, segments: [babaKiz.segments[0], babaKiz.segments[1]] }, null),
    /guided_template_layout_invalid/);
});

const evidence = (phrase, starts) => ({ status: 'transcribed',
  cues: [{ expected: phrase, occurrences: starts.map(s => ({ start: s, end: s + 1, confidence: 0.9 })) }] });

test('speech gate: once, within 4 s, spaced; stops on repeat, early speech or missing ASR', () => {
  const cues = [{ behaviorId: 'D09', start: 18, dialogue: 'Blokları kutuya koy' }, { behaviorId: 'D07', start: 32, dialogue: '' }];
  assert.equal(speechGate(evidence('Blokları kutuya koy', [16.2]), cues).passed, true);
  // 12 Aralık seri 1 parça 2: 7,3 ve 12,0 sn'de iki kez
  assert.deepEqual(speechGate(evidence('Blokları kutuya koy', [7.34, 11.96]), cues).reasons, ['speech_count:Blokları kutuya koy:2/1']);
  assert.match(speechGate(evidence('Blokları kutuya koy', [6.9]), cues).reasons[0], /^speech_shift:/);
  assert.deepEqual(speechGate({ status: 'unavailable' }, cues).reasons, ['speech_gate_unavailable']);
  assert.equal(speechGate(null, [{ behaviorId: 'D07', start: 3, dialogue: '' }]).passed, true);
  // Birleşik videoda 2. parça: önceki parçadaki "Deniz" sayılmaz, yerel saniye ofsetle hesaplanır.
  const seg2 = [{ behaviorId: 'D01', start: 19, dialogue: 'Deniz' }];
  const gate = speechGate(evidence('Deniz', [3.2, 37.0 + 17.5]), seg2, { offsetS: 37.0, endS: 82 });
  assert.equal(gate.passed, true);
  assert.deepEqual(gate.measured[0].measuredS, [17.5]);
  const close = [{ behaviorId: 'D01', start: 5, dialogue: 'Deniz' }, { behaviorId: 'D02', start: 7, dialogue: 'Bak' }];
  const ev = { status: 'transcribed', cues: [
    { expected: 'Deniz', occurrences: [{ start: 5, end: 5.6 }] }, { expected: 'Bak', occurrences: [{ start: 6.5, end: 6.8 }] }] };
  assert.match(speechGate(ev, close).reasons[0], /^speech_spacing:/);
  // Son 0,3 sn'deki ASR uydurması sayılmaz.
  assert.equal(speechGate(evidence('Blokları kutuya koy', [16.2, 44.9]), cues, { endS: 45.04 }).passed, true);
});

test('HTTP: template project plans locally without Gemini and keeps the 3 x 45 s structure', async t => {
  const fs = require('node:fs');
  const os = require('node:os');
  const path = require('node:path');
  const express = require('express');
  const { installVideoProduction } = require('../video_production');
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'guided-template-'));
  const app = express(); app.use(express.json());
  const token = 'fixture-authentication-token-981';
  let externalCalls = 0;
  const service = installVideoProduction(app, {
    VIDEO_ACCESS_TOKENS: JSON.stringify({ fixture: token }), VIDEO_PRODUCTION_DIR: dir, VIDEO_GUIDED_GEMINI_ENABLED: 'false',
  }, { geminiFetch: async () => { externalCalls++; throw Error('must_not_call_ai'); } });
  const server = app.listen(0, '127.0.0.1');
  await new Promise(resolve => server.once('listening', resolve));
  t.after(() => { server.close(); service.close(); });
  const base = `http://127.0.0.1:${server.address().port}/api/video-production`;
  const call = async (route, body) => {
    const res = await fetch(base + route, { method: 'POST', headers: { Authorization: 'Bearer ' + token, 'Content-Type': 'application/json' },
      body: JSON.stringify(body) });
    return { status: res.status, body: await res.json() };
  };
  const request = { requestVersion: '3.0', behaviors: ['D01', 'D02', 'D06', 'D05', 'D09', 'D07', 'D10'].map(behaviorId => ({ behaviorId, cardVersion: '0.2' })),
    ageGroup: { contractVersion: '1.0', id: '24_36' }, sceneContext: 'Baba ve kız halıda küplerle oynuyor.' };
  const wrong = await call('/guided/projects', { request, template: { ...babaKiz, segments: [babaKiz.segments[0], babaKiz.segments[1],
    [['D10', 'atipik'], ['D08', 'tipik'], ['D07', 'tipik']]] } });
  assert.notEqual(wrong.status, 200);
  const created = await call('/guided/projects', { request, template: babaKiz, budgetMinor: 1500 });
  assert.equal(created.status, 200, JSON.stringify(created.body));
  assert.equal(created.body.targetSeconds, 45);
  const planned = await call(`/guided/projects/${created.body.id}/plan`, {});
  assert.equal(planned.status, 200, JSON.stringify(planned.body));
  const guided = service.project(created.body.id, 'fixture').context.guided;
  assert.equal(guided.planState, 'ready');
  assert.equal(guided.promptProvider, 'template');
  assert.equal(guided.plan.source, 'template');
  assert.equal(guided.plan.segments.length, 3);
  assert.equal(externalCalls, 0);
});

test('seam cut: long frozen tail trimmed to 2 s, else last still frame, never before last speech', () => {
  const fps = 24;
  const frames = (moving, still) => [Infinity, ...Array(moving * fps).fill(3), ...Array(still * fps).fill(0.1)];
  // 4 sn hareket + 16 sn donuk (seri 1 parça 2'nin sonu gibi); pencere 25..45
  const tail = chooseCut(frames(4, 16), 1 / fps, 25, 45, { fps });
  assert.equal(tail.reason, 'tail_trim');
  assert.equal(tail.cutS, 31);
  assert.equal(chooseCut(frames(4, 16), 1 / fps, 25, 45, { fps, minCutS: 40.5 }).cutS, 40.5);
  // Son kare hareketli: son 5 sn içindeki son durgun kareye
  const d = [Infinity, ...Array(18 * fps).fill(0.2), ...Array(fps).fill(3)];
  const moving = chooseCut(d, 1 / fps, 26, 45, { fps });
  assert.equal(moving.reason, 'last_still_frame');
  assert.ok(Math.abs(moving.cutS - 44) < 0.05);
  assert.equal(chooseCut([Infinity, ...Array(10 * fps).fill(3)], 1 / fps, 35, 45, { fps }).reason, 'no_still_frame');
});

test('seam cut + real FFmpeg trimVideo produces valid shorter clip and preserves audio/video streams', async () => {
  const { execFileSync } = require('node:child_process');
  const fs = require('node:fs');
  const os = require('node:os');
  const path = require('node:path');
  const { findSeamCut, trimVideo } = require('../video_seam');
  const { inspectMedia } = require('../video_media');
  const findExe = name => {
    for (const candidate of [name, process.env[`VIDEO_${name.toUpperCase()}`]].filter(Boolean)) {
      try { execFileSync(candidate, ['-version'], { stdio: 'ignore', windowsHide: true }); return candidate; } catch (_) {}
    }
    return null;
  };
  const ffmpeg = findExe('ffmpeg'), ffprobe = findExe('ffprobe');
  if (!ffmpeg || !ffprobe) return;
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'seam-real-'));
  try {
    const moving = path.join(dir, 'moving.mp4');
    const frozen = path.join(dir, 'frozen.mp4');
    const combined = path.join(dir, 'combined.mp4');
    const trimmed = path.join(dir, 'trimmed.mp4');
    const ff = (...args) => execFileSync(ffmpeg, ['-nostdin', '-v', 'error', '-y', ...args], { windowsHide: true });
    // 4s moving + 5s frozen tail -> findSeamCut should trim tail down to 2s (cutS ~ 6s).
    ff('-f', 'lavfi', '-i', 'testsrc2=s=160x90:r=12:d=4', '-f', 'lavfi', '-i', 'sine=frequency=440:sample_rate=48000',
      '-c:v', 'libx264', '-preset', 'ultrafast', '-c:a', 'aac', '-t', '4', moving);
    ff('-f', 'lavfi', '-i', 'color=c=gray:s=160x90:r=12:d=5', '-f', 'lavfi', '-i', 'anullsrc=r=48000:cl=mono',
      '-c:v', 'libx264', '-preset', 'ultrafast', '-c:a', 'aac', '-t', '5', frozen);
    ff('-i', moving, '-i', frozen, '-filter_complex', '[0:v][0:a][1:v][1:a]concat=n=2:v=1:a=1[v][a]',
      '-map', '[v]', '-map', '[a]', '-c:v', 'libx264', '-preset', 'ultrafast', '-c:a', 'aac', combined);
    const seam = await findSeamCut(combined, { ffmpeg, ffprobe }, { minCutS: 0 });
    assert.equal(seam.reason, 'tail_trim');
    assert.ok(seam.cutS < seam.durationS - 1.5 && seam.cutS >= 5.5, `unexpected seam cut: ${JSON.stringify(seam)}`);
    await trimVideo(combined, trimmed, seam.cutS, { ffmpeg });
    const meta = await inspectMedia(trimmed, { ffmpeg, ffprobe });
    assert.equal(meta.decodable, true);
    assert.ok(Math.abs(meta.durationSeconds - seam.cutS) < 0.2);
    assert.equal(meta.audioChannels, 1);
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});
