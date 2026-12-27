const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const http = require('node:http');
const os = require('node:os');
const path = require('node:path');

const { evaluateAwarenessDecision } = require('../awareness_decision');
const {
  buildDeterministicSummary,
  generateAwarenessSummary,
  isSafeExplanation,
} = require('../awareness_explainer');
const { createApp } = require('../server');

function makeTempWorkRoot() {
  return fs.mkdtempSync(path.join(os.tmpdir(), 'ng-analysis-test-'));
}

function removeTempWorkRoot(dir) {
  try {
    fs.rmSync(dir, { recursive: true, force: true });
  } catch { /* ignore */ }
}

test('WP5 decision: all observed -> green', () => {
  const decision = evaluateAwarenessDecision({
    schema_version: 'video-analysis-1.0',
    scene: { status: 'ok', child_id: 'child', adult_ids: ['adult_1'] },
    findings: [
      { code: 'D01', name: 'İsme Tepki Verme', status: 'observed', start_s: 3.0, end_s: 6.2, latency_s: 1.1 },
      { code: 'D02', name: 'İşaret Edilen Hedefe Yönelme', status: 'observed', start_s: 31.0, end_s: 35.0, latency_s: 0.9 },
    ],
  });
  assert.equal(decision.overallLevel, 'green');
  assert.equal(decision.counts.observed, 2);
  assert.equal(decision.findings[0].evidenceTimeframe, '00:03 – 00:06');
  assert.equal(decision.findings[0].detected, true);
  assert.match(decision.nonDiagnosticNotice, /tanı değildir/i);
});

test('WP5 decision: uncertain or partial not_assessable without red -> yellow', () => {
  const decision = evaluateAwarenessDecision({
    scene: { status: 'ok', child_id: 'child', adult_ids: ['adult_1'] },
    findings: [
      { code: 'D01', name: 'İsme Tepki Verme', status: 'observed', start_s: 3.0, end_s: 6.0 },
      { code: 'D08', name: 'Sözel Yönergeyi Yerine Getirme', status: 'uncertain', start_s: 69.0, end_s: 79.0 },
    ],
  });
  assert.equal(decision.overallLevel, 'yellow');
  assert.equal(decision.counts.uncertain, 1);
});

test('WP5 decision: any not_observed -> red with specialist guidance', () => {
  const decision = evaluateAwarenessDecision({
    scene: { status: 'ok', child_id: 'child', adult_ids: ['adult_1'] },
    findings: [
      { code: 'D01', name: 'İsme Tepki Verme', status: 'not_observed', start_s: 3.0, end_s: 13.0 },
      { code: 'D10', name: 'Kalemle Karalama Yapma', status: 'observed', start_s: 51.0, end_s: 59.0 },
    ],
  });
  assert.equal(decision.overallLevel, 'red');
  assert.equal(decision.findings[0].level, 'red');
  assert.match(decision.guidance, /Çocuk ve Ergen Psikiyatrisi/i);
});

test('WP5 decision: no assessable findings or ambiguous scene -> inconclusive (never fake green)', () => {
  const decision = evaluateAwarenessDecision({
    scene: { status: 'ambiguous_roles', child_id: null, adult_ids: [] },
    findings: [
      { code: 'D01', name: 'İsme Tepki Verme', status: 'not_assessable', start_s: 3.0, end_s: 13.0 },
    ],
  });
  assert.equal(decision.overallLevel, 'inconclusive');
});

test('WP5 explainer rejects diagnostic claims and falls back safely', async () => {
  const decision = evaluateAwarenessDecision({
    scene: { status: 'ok', child_id: 'child', adult_ids: ['adult_1'] },
    findings: [{
      code: 'D01',
      name: 'İsme Tepki Verme',
      status: 'not_observed',
      start_s: 3.0,
      end_s: 13.0,
      explanation: "'Ali.' seslenmesini izleyen pencerede baş yönelimi gözlenmedi.",
    }],
  });

  assert.equal(isSafeExplanation('Bu çocukta otizm vardır ve kesin tanı konmuştur.'), false);
  assert.equal(isSafeExplanation('Bu gözlem videosuna göre çocukta yüksek otizm riski görülmektedir.'), false);
  assert.equal(isSafeExplanation('Bu kayıtta yüksek risk ve %95 doğruluk tespit edilmiştir.'), false);
  assert.equal(isSafeExplanation('Çocuk klinik olarak normal bulunmuştur ve gelişimsel geriliği yoktur.'), false);
  assert.equal(isSafeExplanation('Çocuk otistik belirtiler göstermektedir ve kesin tanı gereklidir.'), false);
  assert.equal(isSafeExplanation('Bu çocukta %78 gelişimsel risk oranı hesaplanmıştır.'), false);
  assert.equal(isSafeExplanation('M-CHAT-R kritik eşiği aşılmış görünmektedir.'), false);
  assert.equal(
    isSafeExplanation(
      'Bu kısa kayıtta isme tepki gecikmeli gözlenmiştir. Bu sonuç "otizm vardır" ya da "otizm yoktur" anlamına gelmez; yalnızca gözlem özetidir.',
    ),
    true,
  );

  // K6: Dış LLM istemine tırnak içi çocuk adı sızdırılmaz; deterministic politika dış LLM'i tamamen kapatır.
  let capturedPrompt = '';
  await generateAwarenessSummary(decision, {
    generateTextFn: async (prompt) => {
      capturedPrompt = prompt;
      return 'Bu kısa kayıtta 00:03–00:13 aralığında isme tepki gözlenmemiştir. Bu çıktı tıbbi bir tanı değildir; uzmana danışabilirsiniz.';
    },
  });
  assert.doesNotMatch(capturedPrompt, /Ali/);
  assert.match(capturedPrompt, /\[seslenme\]/);

  let localPolicyCalled = 0;
  const localOnly = await generateAwarenessSummary(decision, {
    summaryMode: 'deterministic',
    generateTextFn: async () => {
      localPolicyCalled += 1;
      return 'Bu çağrı hiç çalışmamalı.';
    },
  });
  assert.equal(localPolicyCalled, 0);
  assert.equal(localOnly.source, 'deterministic_local_policy');

  // K3: Nesne doğrulaması açıkça false iken WP5 asla Yeşil vermemelidir.
  const explicitFalseObj = evaluateAwarenessDecision({
    scene: { status: 'ok', child_id: 'child', adult_ids: ['adult_1'] },
    objects: { status: 'ok' },
    findings: [
      {
        code: 'D05',
        name: 'Nesne Gösterme',
        status: 'observed',
        start_s: 10.0,
        end_s: 15.0,
        metrics: { object_in_hand_verified: false, object_verification: { verified: false } },
      },
    ],
  });
  assert.equal(explicitFalseObj.overallLevel, 'yellow');
  assert.ok(explicitFalseObj.coverage.degradedSubsystems.includes('objects'));

  const unsafeRes = await generateAwarenessSummary(decision, {
    generateTextFn: async () => 'Bu videoya göre çocukta otizm vardır, acil tedavi gerekir.',
  });
  assert.equal(unsafeRes.source, 'deterministic_safety_fallback');
  assert.equal(unsafeRes.summary, buildDeterministicSummary(decision));

  const safeRes = await generateAwarenessSummary(decision, {
    generateTextFn: async () =>
      'Bu kısa kayıtta 00:03–00:13 aralığında isme tepki gözlenmemiştir. Bu sonuç tıbbi bir tanı değildir; uzman değerlendirmesi için çocuk sağlığı uzmanına danışabilirsiniz.',
  });
  assert.equal(safeRes.source, 'llm');

  // Gerçek GoogleGenerativeAI SDK sözleşmesi (getGenerativeModel -> generateContent) ile LLM özeti doğrulaması:
  let sdkCalls = 0;
  let requestedModel = '';
  const mockGenAI = {
    getGenerativeModel(cfg) {
      requestedModel = cfg.model;
      return {
        async generateContent() {
          sdkCalls += 1;
          return {
            response: {
              text: () =>
                'Bu kısa gözlem kaydında 00:03–00:13 aralığında isme tepki gözlenmemiştir. Bu çıktı klinik bir tanı değildir; değerlendirme için uzmana danışabilirsiniz.',
            },
          };
        },
      };
    },
  };
  const sdkRes = await generateAwarenessSummary(decision, { genAI: mockGenAI, modelName: 'gemini-2.5-flash' });
  assert.equal(sdkCalls, 1);
  assert.equal(requestedModel, 'gemini-2.5-flash');
  assert.equal(sdkRes.source, 'llm');
  assert.match(sdkRes.summary, /klinik bir tanı değildir/i);
});

test('deployment mode /api/auth/verify enforces TEAM_ACCESS_KEY without side effects', async () => {
  const workRoot = makeTempWorkRoot();
  const app = createApp({
    env: {
      BACKEND_MODE: 'deployment',
      TEAM_ACCESS_KEY: 'verify-secret-key-2026-abcdef',
      AUTONOMOUS_ANALYSIS_ENABLED: 'true',
      VIDEO_PRODUCTION_ENABLED: 'false',
      ANALYSIS_WORK_ROOT: workRoot,
    },
  });
  const server = http.createServer(app);
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  const { port } = server.address();
  const baseUrl = `http://127.0.0.1:${port}`;
  try {
    const noKey = await fetch(`${baseUrl}/api/auth/verify`);
    assert.equal(noKey.status, 401);
    const wrongKey = await fetch(`${baseUrl}/api/auth/verify`, {
      headers: { Authorization: 'Bearer wrong-key' },
    });
    assert.equal(wrongKey.status, 401);
    const okRes = await fetch(`${baseUrl}/api/auth/verify`, {
      headers: { Authorization: 'Bearer verify-secret-key-2026-abcdef' },
    });
    assert.equal(okRes.status, 200);
    const body = await okRes.json();
    assert.equal(body.ok, true);
    assert.equal(body.mode, 'deployment');
  } finally {
    app.locals.autonomousAnalysis?.shutdown?.();
    await new Promise((resolve) => server.close(resolve));
    removeTempWorkRoot(workRoot);
  }
});

test('WP5 decision: degraded speech/objects never produces false green and exposes coverage', () => {
  const decision = evaluateAwarenessDecision({
    schema_version: 'video-analysis-1.0',
    scene: { status: 'ok', child_id: 'child', adult_ids: ['adult_1'] },
    speech: { status: 'unavailable', word_count: 0, stimuli: [], words: [] },
    objects: { status: 'unavailable' },
    findings: [
      { code: 'D05', name: 'Nesne Gösterme', status: 'observed', start_s: null, end_s: null, metrics: {} },
    ],
  });
  assert.equal(decision.overallLevel, 'yellow');
  assert.deepEqual(decision.coverage.degradedSubsystems, ['speech', 'objects']);
  assert.equal(decision.coverage.evaluatedCount, 1);
  assert.equal(decision.findings[0].evidenceTimeframe, 'Zaman bilgisi yok');
});

test('Autonomous /api/analysis/jobs purges evicted jobs from memory and supports DELETE on completed jobs', async () => {
  const workRoot = makeTempWorkRoot();
  const app = createApp({
    env: { BACKEND_MODE: 'development', ANALYSIS_MAX_RETAINED_JOBS: '1', ANALYSIS_WORK_ROOT: workRoot },
    autonomousAnalysis: {
      runner: async ({ childName }) => ({
        schema_version: 'video-analysis-1.0',
        video: { path: 'mert.mp4', width: 854, height: 480, fps: 24, duration_s: 30.0 },
        scene: { status: 'ok', role_reason: 'auto', child_id: 'child', adult_ids: ['adult_1'], tracks: [] },
        speech: { status: 'ok', word_count: 1, stimuli: [], words: [{ word: childName || 'Mert' }] },
        findings: [
          { code: 'D01', name: 'İsme Tepki Verme', status: 'observed', start_s: 3.0, end_s: 6.0, latency_s: 1.0, explanation: 'Döndü' },
        ],
        timings_s: { total_s: 0.5 },
      }),
    },
  });
  const server = http.createServer(app);
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  const { port } = server.address();
  const baseUrl = `http://127.0.0.1:${port}`;
  async function runOne(name) {
    const form = new FormData();
    form.append('childName', name);
    form.append('video', new Blob([Buffer.from('fake-mp4-bytes')], { type: 'video/mp4' }), `${name}.mp4`);
    const created = await (await fetch(`${baseUrl}/api/analysis/jobs`, { method: 'POST', body: form })).json();
    for (let i = 0; i < 25; i += 1) {
      await new Promise((r) => setTimeout(r, 20));
      const st = await (await fetch(`${baseUrl}/api/analysis/jobs/${created.jobId}`)).json();
      if (st.status === 'completed') return created.jobId;
    }
    throw new Error('job did not complete');
  }
  try {
    const job1 = await runOne('GizliCocuk1');
    const job2 = await runOne('GizliCocuk2');
    // Saklama sınırı=1 olduğu için job1 bellekten de silinmiş olmalı (KVKK):
    const res1 = await fetch(`${baseUrl}/api/analysis/jobs/${job1}/result`);
    assert.equal(res1.status, 404);
    const res2 = await fetch(`${baseUrl}/api/analysis/jobs/${job2}/result`);
    assert.equal(res2.status, 200);
    // Tamamlanmış iş yetkili DELETE ile anında silinebilmeli:
    const del2 = await fetch(`${baseUrl}/api/analysis/jobs/${job2}`, { method: 'DELETE' });
    assert.equal(del2.status, 200);
    const res2After = await fetch(`${baseUrl}/api/analysis/jobs/${job2}/result`);
    assert.equal(res2After.status, 404);
  } finally {
    app.locals.autonomousAnalysis?.shutdown?.();
    await new Promise((resolve) => server.close(resolve));
    removeTempWorkRoot(workRoot);
  }
});

test('Autonomous /api/analysis/jobs runs end-to-end without manual ROI', async () => {
  const workRoot = makeTempWorkRoot();
  const app = createApp({
    env: { BACKEND_MODE: 'development', ANALYSIS_WORK_ROOT: workRoot },
    autonomousAnalysis: {
      runner: async () => ({
        schema_version: 'video-analysis-1.0',
        video: { path: 'mert.mp4', width: 854, height: 480, fps: 24, duration_s: 89.92 },
        scene: { status: 'ok', role_reason: 'auto', child_id: 'child', adult_ids: ['adult_1'], tracks: [] },
        speech: { status: 'ok', word_count: 5, stimuli: [], words: [] },
        findings: [
          { code: 'D01', name: 'İsme Tepki Verme', status: 'observed', start_s: 3.0, end_s: 6.0, latency_s: 1.0, explanation: 'Döndü' },
        ],
        timings_s: { total_s: 1.2 },
      }),
    },
  });

  const server = http.createServer(app);
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  const { port } = server.address();
  const baseUrl = `http://127.0.0.1:${port}`;

  try {
    const form = new FormData();
    form.append('video', new Blob([Buffer.from('fake-mp4-bytes')], { type: 'video/mp4' }), 'sample.mp4');

    const postRes = await fetch(`${baseUrl}/api/analysis/jobs`, { method: 'POST', body: form });
    assert.equal(postRes.status, 202);
    const created = await postRes.json();
    assert.ok(created.jobId);

    // Poll until completed
    let statusBody = created;
    for (let i = 0; i < 20 && statusBody.status !== 'completed'; i += 1) {
      await new Promise((r) => setTimeout(r, 25));
      const sRes = await fetch(`${baseUrl}/api/analysis/jobs/${created.jobId}`);
      statusBody = await sRes.json();
    }
    assert.equal(statusBody.status, 'completed');

    const resResp = await fetch(`${baseUrl}/api/analysis/jobs/${created.jobId}/result`);
    assert.equal(resResp.status, 200);
    const body = await resResp.json();
    assert.equal(body.schemaVersion, 'wp5-awareness-1.0');
    assert.equal(body.overallLevel, 'green');
    assert.equal(body.findings.length, 1);
    assert.equal(body.findings[0].code, 'D01');
    assert.ok(body.summary.length > 30);
  } finally {
    app.locals.autonomousAnalysis?.shutdown?.();
    await new Promise((resolve) => server.close(resolve));
    removeTempWorkRoot(workRoot);
  }
});

test('Autonomous /api/analysis/jobs rejects >600s MP4 immediately with HTTP 422', async () => {
  const { mp4 } = require('./mp4_fixture');
  const workRoot = makeTempWorkRoot();
  let runnerCalled = false;
  const app = createApp({
    env: { BACKEND_MODE: 'development', ANALYSIS_WORK_ROOT: workRoot },
    autonomousAnalysis: {
      runner: async () => {
        runnerCalled = true;
        return {};
      },
    },
  });

  const server = http.createServer(app);
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  const { port } = server.address();

  try {
    const form = new FormData();
    const longMp4 = mp4({ seconds: 650 });
    form.append('video', new Blob([longMp4], { type: 'video/mp4' }), 'too_long.mp4');

    const res = await fetch(`http://127.0.0.1:${port}/api/analysis/jobs`, { method: 'POST', body: form });
    assert.equal(res.status, 422);
    const body = await res.json();
    assert.equal(body.code, 'video_too_long');
    assert.equal(runnerCalled, false);
    assert.deepEqual(fs.readdirSync(workRoot), []);
  } finally {
    app.locals.autonomousAnalysis?.shutdown?.();
    await new Promise((resolve) => server.close(resolve));
    removeTempWorkRoot(workRoot);
  }
});

test('Autonomous /api/analysis/jobs fails cleanly with Turkish warning for random non-observation video', async () => {
  const workRoot = makeTempWorkRoot();
  const app = createApp({
    env: { BACKEND_MODE: 'development', ANALYSIS_WORK_ROOT: workRoot },
    autonomousAnalysis: {
      runner: async () => ({
        schema_version: 'video-analysis-1.0',
        validation: {
          valid: false,
          code: 'no_face_detected',
          message: 'Yüklenen videoda analiz edilebilir bir insan veya çocuk yüzü tespit edilemedi.',
          metrics: {},
        },
        findings: [],
      }),
    },
  });

  const server = http.createServer(app);
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  const { port } = server.address();

  try {
    const form = new FormData();
    form.append('video', new Blob([Buffer.from('random-clip')], { type: 'video/mp4' }), 'random.mp4');
    const postRes = await fetch(`http://127.0.0.1:${port}/api/analysis/jobs`, { method: 'POST', body: form });
    assert.equal(postRes.status, 202);
    const { jobId } = await postRes.json();

    let statusBody = { status: 'queued' };
    for (let i = 0; i < 20 && statusBody.status !== 'failed'; i += 1) {
      await new Promise((r) => setTimeout(r, 25));
      const sRes = await fetch(`http://127.0.0.1:${port}/api/analysis/jobs/${jobId}`);
      statusBody = await sRes.json();
    }
    assert.equal(statusBody.status, 'failed');
    assert.equal(statusBody.code, 'no_face_detected');
    assert.match(statusBody.error, /yüzü tespit edilemedi/i);
  } finally {
    app.locals.autonomousAnalysis?.shutdown?.();
    await new Promise((resolve) => server.close(resolve));
    removeTempWorkRoot(workRoot);
  }
});

test('Autonomous /api/analysis/jobs/:id/annotated-video streams 200, 206 Range, HEAD, and 416/404', async () => {
  const workRoot = makeTempWorkRoot();
  const sampleBytes = Buffer.from('0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ');
  const app = createApp({
    env: { BACKEND_MODE: 'development', ANALYSIS_WORK_ROOT: workRoot },
    autonomousAnalysis: {
      runner: async ({ annotatedVideoPath }) => {
        fs.writeFileSync(annotatedVideoPath, sampleBytes);
        return {
          schema_version: 'video-analysis-1.0',
          video: { path: 'mert.mp4', width: 854, height: 480, fps: 24, duration_s: 12.0 },
          scene: { status: 'ok', role_reason: 'auto', child_id: 'child', adult_ids: ['adult_1'], tracks: [] },
          speech: {
            status: 'ok',
            word_count: 2,
            stimuli: [{ card: 'D01', start_s: 3.3, asr_start_s: 2.8, onset_shift_ms: 500, text: 'Mert.' }],
            words: [],
          },
          gaze: { status: 'ok', backend: 'page', device: 'cuda', sample_count: 20 },
          annotated_video: { status: 'ok', frames: 120, fps: 12.0 },
          findings: [
            {
              code: 'D01',
              name: 'İsme Tepki Verme',
              status: 'observed',
              start_s: 3.3,
              end_s: 6.0,
              latency_s: 0.95,
              explanation: 'Döndü',
              metrics: { peak_delta_deg: 24.5, gaze_adult_ratio: 0.64, onset_shift_ms: 500 },
            },
          ],
          timings_s: { total_s: 4.5, gaze_s: 1.8, annotated_video_s: 1.1 },
        };
      },
    },
  });

  const server = http.createServer(app);
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  const { port } = server.address();
  const baseUrl = `http://127.0.0.1:${port}`;

  try {
    const form = new FormData();
    form.append('video', new Blob([Buffer.from('fake-mp4-bytes')], { type: 'video/mp4' }), 'sample.mp4');
    const postRes = await fetch(`${baseUrl}/api/analysis/jobs`, { method: 'POST', body: form });
    assert.equal(postRes.status, 202);
    const { jobId } = await postRes.json();

    let statusBody = { status: 'queued' };
    for (let i = 0; i < 30 && statusBody.status !== 'completed'; i += 1) {
      await new Promise((r) => setTimeout(r, 25));
      const sRes = await fetch(`${baseUrl}/api/analysis/jobs/${jobId}`);
      statusBody = await sRes.json();
    }
    assert.equal(statusBody.status, 'completed');

    const resResp = await fetch(`${baseUrl}/api/analysis/jobs/${jobId}/result`);
    assert.equal(resResp.status, 200);
    const body = await resResp.json();
    assert.equal(body.annotatedVideoUrl, `/api/analysis/jobs/${jobId}/annotated-video`);
    assert.equal(body.annotatedVideoReady, true);
    assert.equal(body.annotatedVideo, undefined);
    assert.equal(body.gaze.status, 'ok');
    assert.equal(body.findings[0].metrics.gaze_adult_ratio, 0.64);

    // HEAD probe
    const headRes = await fetch(`${baseUrl}${body.annotatedVideoUrl}`, { method: 'HEAD' });
    assert.equal(headRes.status, 200);
    assert.equal(headRes.headers.get('accept-ranges'), 'bytes');
    assert.equal(Number(headRes.headers.get('content-length')), sampleBytes.length);

    // Full 200 OK
    const fullRes = await fetch(`${baseUrl}${body.annotatedVideoUrl}`);
    assert.equal(fullRes.status, 200);
    assert.equal(fullRes.headers.get('content-type'), 'video/mp4');
    const fullBuf = Buffer.from(await fullRes.arrayBuffer());
    assert.deepEqual(fullBuf, sampleBytes);

    // Partial 206 Range
    const rangeRes = await fetch(`${baseUrl}${body.annotatedVideoUrl}`, {
      headers: { Range: 'bytes=4-13' },
    });
    assert.equal(rangeRes.status, 206);
    assert.equal(rangeRes.headers.get('content-range'), `bytes 4-13/${sampleBytes.length}`);
    assert.equal(Number(rangeRes.headers.get('content-length')), 10);
    const rangeBuf = Buffer.from(await rangeRes.arrayBuffer());
    assert.equal(rangeBuf.toString('utf8'), '456789ABCD');

    // Invalid Range -> 416
    const badRangeRes = await fetch(`${baseUrl}${body.annotatedVideoUrl}`, {
      headers: { Range: 'bytes=999-1200' },
    });
    assert.equal(badRangeRes.status, 416);

    // Unknown job -> 404
    const notFoundRes = await fetch(`${baseUrl}/api/analysis/jobs/00000000-0000-0000-0000-000000000000/annotated-video`);
    assert.equal(notFoundRes.status, 404);
  } finally {
    app.locals.autonomousAnalysis?.shutdown?.();
    await new Promise((resolve) => server.close(resolve));
    removeTempWorkRoot(workRoot);
  }
});

test('buildSafeChildEnv strips API secrets while preserving analysis and CUDA env vars', () => {
  const { buildSafeChildEnv } = require('../autonomous_analysis_jobs');
  const safe = buildSafeChildEnv({
    PATH: '/usr/bin',
    LD_LIBRARY_PATH: '/usr/local/cuda/lib64',
    CUDA_VISIBLE_DEVICES: '0',
    GROUNDING_DINO_DIR: '/opt/norogelisim/models/gdino',
    REPNET360_WEIGHTS: '/opt/norogelisim/models/6DRepNet360.pth',
    PAGE_MODEL: 'Octopus1/page-vitb',
    TORCH_HOME: '/opt/norogelisim/cache/torch',
    XDG_CACHE_HOME: '/opt/norogelisim/cache',
    ANALYSIS_OLLAMA_URL: 'http://127.0.0.1:11434',
    ANALYSIS_ASR_LANGUAGE: 'auto',
    GEMINI_API_KEY: 'secret-gemini-key',
    FAL_KEY: 'secret-fal-key',
    OPENAI_API_KEY: 'secret-openai-key',
    VIDEO_ACCESS_TOKENS: '{"ekip":"secret"}',
    TEAM_ACCESS_KEY: 'secret-team-key',
    PILOT_D01_WORKER_KEY: 'secret-worker-key',
  });
  assert.equal(safe.PATH, '/usr/bin');
  assert.equal(safe.LD_LIBRARY_PATH, '/usr/local/cuda/lib64');
  assert.equal(safe.CUDA_VISIBLE_DEVICES, '0');
  assert.equal(safe.GROUNDING_DINO_DIR, '/opt/norogelisim/models/gdino');
  assert.equal(safe.REPNET360_WEIGHTS, '/opt/norogelisim/models/6DRepNet360.pth');
  assert.equal(safe.PAGE_MODEL, 'Octopus1/page-vitb');
  assert.equal(safe.TORCH_HOME, '/opt/norogelisim/cache/torch');
  assert.equal(safe.XDG_CACHE_HOME, '/opt/norogelisim/cache');
  assert.equal(safe.ANALYSIS_OLLAMA_URL, 'http://127.0.0.1:11434');
  assert.equal(safe.ANALYSIS_ASR_LANGUAGE, 'auto');
  assert.equal(safe.GEMINI_API_KEY, undefined);
  assert.equal(safe.FAL_KEY, undefined);
  assert.equal(safe.OPENAI_API_KEY, undefined);
  assert.equal(safe.VIDEO_ACCESS_TOKENS, undefined);
  assert.equal(safe.TEAM_ACCESS_KEY, undefined);
  assert.equal(safe.PILOT_D01_WORKER_KEY, undefined);
});

test('deployment mode signs annotated-video URL with HMAC and rejects tampered signatures', async () => {
  const workRoot = makeTempWorkRoot();
  const sampleBytes = Buffer.from('0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ');
  const app = createApp({
    env: {
      BACKEND_MODE: 'deployment',
      TEAM_ACCESS_KEY: 'unit-test-secret-key',
      AUTONOMOUS_ANALYSIS_ENABLED: 'true',
      PILOT_D01_ENABLED: 'false',
      ANALYSIS_WORK_ROOT: workRoot,
    },
    autonomousAnalysis: {
      runner: async ({ annotatedVideoPath }) => {
        fs.writeFileSync(annotatedVideoPath, sampleBytes);
        return {
          schema_version: 'video-analysis-1.0',
          video: { path: 'sample.mp4', width: 854, height: 480, fps: 24, duration_s: 12.0 },
          scene: { status: 'ok', role_reason: 'auto', child_id: 'child', adult_ids: ['adult_1'], tracks: [] },
          speech: { status: 'ok', word_count: 1, stimuli: [], words: [] },
          findings: [],
          timings_s: { total_s: 1.0 },
        };
      },
    },
  });

  const server = http.createServer(app);
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  const { port } = server.address();
  const baseUrl = `http://127.0.0.1:${port}`;
  const authHeader = { Authorization: 'Bearer unit-test-secret-key' };

  try {
    const form = new FormData();
    form.append('video', new Blob([Buffer.from('fake-mp4-bytes')], { type: 'video/mp4' }), 'sample.mp4');
    const postRes = await fetch(`${baseUrl}/api/analysis/jobs`, {
      method: 'POST',
      headers: authHeader,
      body: form,
    });
    assert.equal(postRes.status, 202);
    const { jobId } = await postRes.json();

    let statusBody = { status: 'queued' };
    for (let i = 0; i < 30 && statusBody.status !== 'completed'; i += 1) {
      await new Promise((r) => setTimeout(r, 25));
      const sRes = await fetch(`${baseUrl}/api/analysis/jobs/${jobId}`, { headers: authHeader });
      statusBody = await sRes.json();
    }
    assert.equal(statusBody.status, 'completed');

    const resResp = await fetch(`${baseUrl}/api/analysis/jobs/${jobId}/result`, { headers: authHeader });
    assert.equal(resResp.status, 200);
    const body = await resResp.json();
    assert.match(body.annotatedVideoUrl, /\?exp=\d+&sig=[a-f0-9]{64}$/);

    // Signed URL works without Authorization header (for mobile video players)
    const signedRes = await fetch(`${baseUrl}${body.annotatedVideoUrl}`);
    assert.equal(signedRes.status, 200);
    assert.deepEqual(Buffer.from(await signedRes.arrayBuffer()), sampleBytes);

    // Unsigned URL without Bearer -> 401
    const unsignedRes = await fetch(`${baseUrl}/api/analysis/jobs/${jobId}/annotated-video`);
    assert.equal(unsignedRes.status, 401);

    // Tampered signature -> 401 (always flip first hex digit even when HMAC starts with '0')
    const tamperedUrl = body.annotatedVideoUrl.replace(/sig=([a-f0-9])/, (_, ch) => `sig=${ch === '0' ? '1' : '0'}`);
    assert.notEqual(tamperedUrl, body.annotatedVideoUrl);
    const tamperedRes = await fetch(`${baseUrl}${tamperedUrl}`);
    assert.equal(tamperedRes.status, 401);
  } finally {
    app.locals.autonomousAnalysis?.shutdown?.();
    await new Promise((resolve) => server.close(resolve));
    removeTempWorkRoot(workRoot);
  }
});
