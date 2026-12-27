/**
 * Otonom 2-3 dk Video Analizi İş Yöneticisi (/api/analysis/jobs).
 *
 * Elle yüz/ROI veya manuel davranış zamanı gerektirmeden tek MP4 yüklemesi alır,
 * arka planda `research/analysis/analyze_video.py` çalıştırır, sonucu WP5 Karar
 * Motoru (Yeşil/Sarı/Kırmızı) ve LLM Açıklama Katmanı ile birleştirip sunar.
 */

const fs = require('fs');
const os = require('os');
const path = require('path');
const { randomUUID } = require('node:crypto');
const { spawn } = require('node:child_process');
const multer = require('multer');

const { evaluateAwarenessDecision } = require('./awareness_decision');
const { generateAwarenessSummary } = require('./awareness_explainer');
const { mp4DurationSeconds } = require('./video_duration');

const JOB_ID_RE = /^[a-f0-9-]{36}$/;
const MAX_UPLOAD_BYTES = 350 * 1024 * 1024; // 350 MB (telefon 1080p 2-10 dk MP4)
const DEFAULT_TIMEOUT_MS = 10 * 60 * 1000; // 10 dk
const DEFAULT_MAX_VIDEO_SECONDS = 600; // 10 dakika
const DEFAULT_MIN_VIDEO_SECONDS = 3;

function resolveFirstExisting(candidates) {
  for (const p of candidates) {
    if (p && fs.existsSync(p)) return p;
  }
  return '';
}

function defaultRuntimeConfig(env = process.env) {
  const repoParent = path.resolve(__dirname, '..', '..');
  const modelsRoot = env.NOROGELISIM_MODELS || path.join(repoParent, 'calisma', 'models');
  const pythonExe = resolveFirstExisting([
    env.ANALYSIS_PYTHON,
    path.join(repoParent, 'calisma', 'venv_gpu_analysis', 'Scripts', 'python.exe'),
    path.join(repoParent, 'venv_analysis', 'bin', 'python'),
    path.join(repoParent, '.venv', 'bin', 'python'),
    '/opt/norogelisim/venv/bin/python',
    env.PILOT_D01_FAST_PYTHON,
    path.join(repoParent, 'calisma', 'venv_d01_audio_20261108_01', 'Scripts', 'python.exe'),
  ]);
  const faceModel = resolveFirstExisting([
    env.ANALYSIS_FACE_MODEL,
    env.PILOT_D01_FACE_MODEL,
    path.join(modelsRoot, 'face_landmarker.task'),
    path.join(repoParent, 'calisma', 'Video Analizinin Feasibility Testi', 'face_landmarker.task'),
    '/opt/norogelisim/models/face_landmarker.task',
  ]);
  const whisperModel = resolveFirstExisting([
    env.ANALYSIS_WHISPER_MODEL,
    env.PILOT_D01_AUDIO_MODEL,
    path.join(modelsRoot, 'd01_faster_whisper_small'),
    path.join(repoParent, 'calisma', 'models', 'd01_faster_whisper_small'),
    '/opt/norogelisim/models/d01_faster_whisper_small',
  ]);
  const poseModel = resolveFirstExisting([
    env.ANALYSIS_POSE_MODEL,
    path.join(modelsRoot, 'pose_landmarker_lite.task'),
    path.join(repoParent, 'calisma', 'models', 'pose_landmarker_lite.task'),
    '/opt/norogelisim/models/pose_landmarker_lite.task',
  ]);
  const handModel = resolveFirstExisting([
    env.ANALYSIS_HAND_MODEL,
    path.join(modelsRoot, 'hand_landmarker.task'),
    path.join(repoParent, 'calisma', 'models', 'hand_landmarker.task'),
    '/opt/norogelisim/models/hand_landmarker.task',
  ]);
  return {
    pythonExe,
    faceModel,
    whisperModel,
    poseModel,
    handModel,
    scriptPath: path.resolve(__dirname, '..', 'research', 'analysis', 'analyze_video.py'),
    workRoot: env.ANALYSIS_WORK_ROOT || path.join(os.tmpdir(), 'norogelisim-autonomous-analysis'),
    timeoutMs: Number(env.ANALYSIS_TIMEOUT_MS) || DEFAULT_TIMEOUT_MS,
    maxVideoSeconds: Number(env.ANALYSIS_MAX_VIDEO_SECONDS) || DEFAULT_MAX_VIDEO_SECONDS,
    minVideoSeconds: DEFAULT_MIN_VIDEO_SECONDS,
    annotatedVideoEnabled:
      env.ANALYSIS_ANNOTATED_VIDEO !== '0' && env.ANALYSIS_ANNOTATED_VIDEO !== 'false',
    maxRetainedJobs: Math.max(1, Number(env.ANALYSIS_MAX_RETAINED_JOBS) || 3),
    resultTtlMs: Math.max(60 * 1000, Number(env.ANALYSIS_RESULT_TTL_MS) || 30 * 60 * 1000),
    asrDevice: ['auto', 'cpu', 'cuda'].includes(env.ANALYSIS_ASR_DEVICE) ? env.ANALYSIS_ASR_DEVICE : null,
    gazeDevice: ['auto', 'cuda', 'cpu', 'off'].includes(env.ANALYSIS_GAZE_DEVICE) ? env.ANALYSIS_GAZE_DEVICE : null,
    objectDevice: ['auto', 'cuda', 'cpu', 'off'].includes(env.ANALYSIS_OBJECT_DEVICE) ? env.ANALYSIS_OBJECT_DEVICE : null,
    vlmBackend: ['auto', 'ollama', 'off'].includes(env.ANALYSIS_VLM_BACKEND) ? env.ANALYSIS_VLM_BACKEND : null,
    poseBackend: ['auto', 'mediapipe', 'rtmw'].includes(env.ANALYSIS_POSE_BACKEND) ? env.ANALYSIS_POSE_BACKEND : null,
  };
}

const SAFE_CHILD_ENV_KEYS = [
  'PATH',
  'Path',
  'PATHEXT',
  'SystemRoot',
  'SYSTEMROOT',
  'WINDIR',
  'COMSPEC',
  'TEMP',
  'TMP',
  'LOCALAPPDATA',
  'USERPROFILE',
  'HOME',
  'LANG',
  'LC_ALL',
  'LD_LIBRARY_PATH',
  'XDG_CACHE_HOME',
  'TORCH_HOME',
  'CUDA_VISIBLE_DEVICES',
  'CUDA_PATH',
  'HF_HOME',
  'HUGGINGFACE_HUB_CACHE',
  'HF_HUB_OFFLINE',
  'TRANSFORMERS_OFFLINE',
  'NOROGELISIM_MODELS',
  'GROUNDING_DINO_DIR',
  'REPNET360_WEIGHTS',
  'PAGE_MODEL',
  'OLLAMA_HOST',
  'RTMW_DET_MODEL',
  'RTMW_POSE_MODEL',
];

function buildSafeChildEnv(env = process.env) {
  const childEnv = {
    PYTHONIOENCODING: 'utf-8',
    PYTHONUTF8: '1',
    HF_HUB_DISABLE_TELEMETRY: '1',
  };
  for (const key of SAFE_CHILD_ENV_KEYS) {
    if (env[key] !== undefined && env[key] !== '') {
      childEnv[key] = env[key];
    }
  }
  for (const [key, val] of Object.entries(env || {})) {
    if (key.startsWith('ANALYSIS_') && val !== undefined && val !== '') {
      childEnv[key] = val;
    }
  }
  return childEnv;
}

function createAutonomousAnalysisJobs(env = process.env, { genAI = null, generateTextFn = null, runner = null, signAnnotatedVideoUrl = null } = {}) {
  const cfg = defaultRuntimeConfig(env);
  fs.mkdirSync(cfg.workRoot, { recursive: true });

  // Sunucu başlangıcında önceki oturumdan kalmış sahipsiz UUID analiz klasörlerini temizle (KVKK / disk).
  // Paralel node --test süreçlerinin ortak varsayılan workRoot'u birbirinin altından silmesini önlemek için
  // test koşucusunda yalnızca açıkça ANALYSIS_SWEEP_ON_START=true verildiğinde çalışır.
  const isTestRunner = Boolean(env.NODE_TEST_CONTEXT || process.env.NODE_TEST_CONTEXT);
  const shouldSweepOnStart =
    env.ANALYSIS_SWEEP_ON_START === 'true' ||
    (env.ANALYSIS_SWEEP_ON_START !== 'false' && !isTestRunner);
  if (shouldSweepOnStart) {
    try {
      for (const entry of fs.readdirSync(cfg.workRoot, { withFileTypes: true })) {
        if (entry.isDirectory() && JOB_ID_RE.test(entry.name)) {
          fs.rmSync(path.join(cfg.workRoot, entry.name), { recursive: true, force: true });
        }
      }
    } catch { /* ignore */ }
  }

  const jobs = new Map();
  const retainedCompletedIds = [];
  let activeJobId = null;

  function cleanupPendingJobDir(jobId) {
    if (!jobId || !JOB_ID_RE.test(jobId)) return;
    try {
      const dir = path.join(cfg.workRoot, jobId);
      if (fs.existsSync(dir)) {
        fs.rmSync(dir, { recursive: true, force: true });
      }
    } catch { /* ignore */ }
  }

  function cleanupJobDir(job) {
    const remaining = [];
    for (const filePath of [job.annotatedVideoPath, job.rawResultPath, job.videoPath]) {
      if (!filePath) continue;
      try {
        if (fs.existsSync(filePath)) fs.unlinkSync(filePath);
      } catch { /* check existence below */ }
      try {
        if (fs.existsSync(filePath)) remaining.push(filePath);
      } catch { remaining.push(filePath); }
    }
    if (job.jobDir) {
      try {
        if (fs.existsSync(job.jobDir)) {
          fs.rmSync(job.jobDir, { recursive: true, force: true });
        }
      } catch { /* check existence below */ }
      try {
        if (fs.existsSync(job.jobDir)) remaining.push(job.jobDir);
      } catch { remaining.push(job.jobDir); }
    }
    return { ok: remaining.length === 0, remaining };
  }

  function purgeJob(jobId) {
    const job = jobs.get(jobId);
    if (!job) return { ok: true, remaining: [] };
    const cleanup = cleanupJobDir(job);
    job.result = null;
    if (cleanup.ok) {
      jobs.delete(jobId);
      const idx = retainedCompletedIds.indexOf(jobId);
      if (idx !== -1) retainedCompletedIds.splice(idx, 1);
    }
    return cleanup;
  }

  function sweepExpiredJobs() {
    const now = Date.now();
    for (const [id, job] of jobs.entries()) {
      if (job.status === 'running' || job.status === 'queued') continue;
      const doneAt = job.completedAtMs || Date.parse(job.updatedAt) || 0;
      if (doneAt > 0 && now - doneAt >= cfg.resultTtlMs) {
        purgeJob(id);
      }
    }
  }

  const ttlTimer = setInterval(sweepExpiredJobs, 60 * 1000);
  ttlTimer.unref?.();

  function retainCompletedJob(jobId) {
    const current = jobs.get(jobId);
    if (current) current.completedAtMs = Date.now();
    retainedCompletedIds.push(jobId);
    while (retainedCompletedIds.length > cfg.maxRetainedJobs) {
      const evictedId = retainedCompletedIds.shift();
      if (evictedId) purgeJob(evictedId);
    }
  }

  function publicStatus(job) {
    return {
      jobId: job.jobId,
      status: job.status,
      stage: job.stage,
      createdAt: job.createdAt,
      updatedAt: job.updatedAt,
      error: job.error || null,
      code: job.code || null,
    };
  }

  function runPythonCli(job) {
    return new Promise((resolve, reject) => {
      if (!cfg.pythonExe || !cfg.faceModel || !fs.existsSync(cfg.scriptPath)) {
        const err = new Error('Otonom analiz çalışma ortamı veya yerel face_landmarker.task bulunamadı.');
        err.code = 'analysis_not_configured';
        return reject(err);
      }

      const args = [
        '-X', 'utf8', '-B', cfg.scriptPath,
        '--video', job.videoPath,
        '--face-model', cfg.faceModel,
        '--max-duration-s', String(cfg.maxVideoSeconds),
        '--output', job.rawResultPath,
      ];
      if (cfg.whisperModel) {
        args.push('--whisper-model', cfg.whisperModel);
      }
      if (cfg.poseModel) {
        args.push('--pose-model', cfg.poseModel);
      }
      if (cfg.handModel) {
        args.push('--hand-model', cfg.handModel);
      }
      if (job.childName) {
        args.push('--child-name', job.childName);
      }
      if (cfg.annotatedVideoEnabled && job.annotatedVideoPath) {
        args.push('--annotated-video', job.annotatedVideoPath);
      }
      if (cfg.asrDevice) {
        args.push('--asr-device', cfg.asrDevice);
      }
      if (cfg.gazeDevice) {
        args.push('--gaze-device', cfg.gazeDevice);
      }
      if (cfg.objectDevice) {
        args.push('--object-device', cfg.objectDevice);
      }
      if (cfg.vlmBackend) {
        args.push('--vlm-backend', cfg.vlmBackend);
      }
      if (cfg.poseBackend) {
        args.push('--pose-backend', cfg.poseBackend);
      }

      const child = spawn(cfg.pythonExe, args, {
        windowsHide: true,
        env: buildSafeChildEnv(env),
        stdio: ['ignore', 'pipe', 'pipe'],
      });
      job.child = child;

      let stderr = '';
      child.stderr.on('data', (chunk) => {
        stderr += chunk.toString('utf8').slice(0, 4000);
      });

      const timer = setTimeout(() => {
        if (job.status === 'running') {
          job.timedOut = true;
          try { child.kill(); } catch { /* ignore */ }
        }
      }, cfg.timeoutMs);
      timer.unref?.();

      child.on('error', (err) => {
        clearTimeout(timer);
        reject(err);
      });

      child.on('close', (code) => {
        clearTimeout(timer);
        job.child = null;
        if (job.cancelled) {
          const err = new Error('Analiz kullanıcı tarafından iptal edildi.');
          err.code = 'cancelled';
          return reject(err);
        }
        if (job.timedOut) {
          const err = new Error('Otonom analiz zaman aşımına uğradı.');
          err.code = 'analysis_timeout';
          return reject(err);
        }
        if (code !== 0 || !fs.existsSync(job.rawResultPath)) {
          if (stderr.trim()) {
            console.error(`[autonomous-analysis] python stderr job=${job.jobId.slice(0, 8)} code=${code}: ${stderr.slice(-400)}`);
          }
          const err = new Error('Video analizi sırasında bir işlem hatası oluştu. Lütfen tekrar deneyin.');
          err.code = 'analysis_failed';
          return reject(err);
        }
        try {
          const raw = JSON.parse(fs.readFileSync(job.rawResultPath, 'utf8'));
          resolve(raw);
        } catch (parseErr) {
          parseErr.code = 'invalid_analysis_output';
          reject(parseErr);
        }
      });
    });
  }

  async function executeJob(job) {
    job.status = 'running';
    job.stage = 'analyzing_video';
    job.updatedAt = new Date().toISOString();
    try {
      const rawAnalysis = runner
        ? await runner({
            videoPath: job.videoPath,
            childName: job.childName,
            jobId: job.jobId,
            annotatedVideoPath: job.annotatedVideoPath,
          })
        : await runPythonCli(job);

      if (job.cancelled) return;

      // Rastgele / gözlem-dışı / çok uzun video ön-doğrulama reddi
      if (rawAnalysis && rawAnalysis.validation && rawAnalysis.validation.valid === false) {
        const err = new Error(
          rawAnalysis.validation.message ||
            'Yüklenen video uygun bir davranış gözlem videosu değil.',
        );
        err.code = rawAnalysis.validation.code || 'not_observation_video';
        throw err;
      }

      job.stage = 'evaluating_wp5';
      job.updatedAt = new Date().toISOString();
      const decision = evaluateAwarenessDecision(rawAnalysis);

      job.stage = 'generating_summary';
      job.updatedAt = new Date().toISOString();
      const explained = await generateAwarenessSummary(decision, { genAI, generateTextFn });

      if (job.cancelled) return;

      const renderReportedFailed = rawAnalysis && Object.prototype.hasOwnProperty.call(rawAnalysis, 'annotated_video') && rawAnalysis.annotated_video === null;
      if (renderReportedFailed && job.annotatedVideoPath) {
        try {
          if (fs.existsSync(job.annotatedVideoPath)) fs.unlinkSync(job.annotatedVideoPath);
        } catch { /* ignore */ }
      }
      const hasAnnotatedVideo = Boolean(
        !renderReportedFailed &&
          job.annotatedVideoPath &&
          fs.existsSync(job.annotatedVideoPath) &&
          fs.statSync(job.annotatedVideoPath).size > 0,
      );

      job.result = {
        ...decision,
        summary: explained.summary,
        summarySource: explained.source,
        speech: rawAnalysis.speech || null,
        gaze: rawAnalysis.gaze || null,
        objects: rawAnalysis.objects || null,
        d04Vlm: rawAnalysis.d04_vlm || null,
        annotatedVideoReady: hasAnnotatedVideo,
        annotatedVideoUrl: hasAnnotatedVideo
          ? (signAnnotatedVideoUrl
              ? signAnnotatedVideoUrl(job.jobId, `/api/analysis/jobs/${job.jobId}/annotated-video`)
              : `/api/analysis/jobs/${job.jobId}/annotated-video`)
          : null,
        limitations: rawAnalysis.limitations || [],
      };
      job.status = 'completed';
      job.stage = 'completed';
      job.updatedAt = new Date().toISOString();
      retainCompletedJob(job.jobId);
      console.log(
        `[autonomous-analysis] completed job=${job.jobId.slice(0, 8)} level=${decision.overallLevel} findings=${(decision.findings || []).length} annotated=${hasAnnotatedVideo}`,
      );
    } catch (err) {
      cleanupJobDir(job);
      if (!job.cancelled) {
        job.status = 'failed';
        job.stage = 'failed';
        job.code = err.code || 'analysis_failed';
        job.error = err.message || 'Analiz tamamlanamadı.';
        job.updatedAt = new Date().toISOString();
        console.log(
          `[autonomous-analysis] failed job=${job.jobId.slice(0, 8)} code=${job.code} error=${job.error}`,
        );
      }
    } finally {
      if (activeJobId === job.jobId) activeJobId = null;
      // Yüklenen geçici video dosyasını analiz bitince temizle (mahremiyet / disk)
      try {
        if (job.videoPath && fs.existsSync(job.videoPath)) fs.unlinkSync(job.videoPath);
      } catch { /* ignore */ }
      if (job.cancelled) {
        cleanupJobDir(job);
      }
    }
  }

  function install(app) {
    const upload = multer({
      storage: multer.diskStorage({
        destination(req, file, cb) {
          const dir = path.join(cfg.workRoot, req.analysisJobId);
          fs.mkdirSync(dir, { recursive: true });
          cb(null, dir);
        },
        filename(req, file, cb) {
          const ext = path.extname(file.originalname || '.mp4').toLowerCase();
          const safeExt = ['.mp4', '.mov', '.mkv', '.webm'].includes(ext) ? ext : '.mp4';
          cb(null, `input${safeExt}`);
        },
      }),
      limits: { fileSize: MAX_UPLOAD_BYTES },
    });

    app.post(
      '/api/analysis/jobs',
      (req, res, next) => {
        if (activeJobId) {
          return res.status(429).json({
            code: 'analysis_busy',
            error: 'Şu anda başka bir video analizi çalışıyor. Lütfen tamamlanmasını bekleyin.',
          });
        }
        req.analysisJobId = randomUUID();
        activeJobId = req.analysisJobId;
        req.on('aborted', () => {
          if (!res.headersSent && !jobs.has(req.analysisJobId)) {
            if (activeJobId === req.analysisJobId) activeJobId = null;
            cleanupPendingJobDir(req.analysisJobId);
          }
        });
        next();
      },
      (req, res, next) => {
        upload.single('video')(req, res, (err) => {
          if (err) {
            if (activeJobId === req.analysisJobId) activeJobId = null;
            cleanupPendingJobDir(req.analysisJobId);
            const status = err.code === 'LIMIT_FILE_SIZE' ? 413 : 400;
            return res.status(status).json({
              code: err.code === 'LIMIT_FILE_SIZE' ? 'video_too_large' : 'upload_failed',
              error: err.code === 'LIMIT_FILE_SIZE'
                ? 'Video dosyası çok büyük (en fazla 350 MB).'
                : (err.message || 'Video yüklenemedi.'),
            });
          }
          next();
        });
      },
      (req, res) => {
        if (!req.file) {
          if (activeJobId === req.analysisJobId) activeJobId = null;
          cleanupPendingJobDir(req.analysisJobId);
          return res.status(400).json({ code: 'video_required', error: 'Analiz için video dosyası gerekli.' });
        }
        const sizeMb = (req.file.size / (1024 * 1024)).toFixed(2);
        console.log(`[autonomous-analysis] uploaded job=${req.analysisJobId.slice(0, 8)} size=${sizeMb}MB`);

        // Hızlı MP4 başlık süre kontrolü (Python/model başlatmadan önce uzun videoyu reddet)
        const probedDuration = mp4DurationSeconds(req.file.path);
        if (probedDuration !== null && probedDuration > cfg.maxVideoSeconds) {
          cleanupPendingJobDir(req.analysisJobId);
          if (activeJobId === req.analysisJobId) activeJobId = null;
          const maxMin = (cfg.maxVideoSeconds / 60).toFixed(1).replace('.0', '');
          return res.status(422).json({
            code: 'video_too_long',
            durationSeconds: Number(probedDuration.toFixed(2)),
            maxVideoSeconds: cfg.maxVideoSeconds,
            error: `Video çok uzun (${Math.round(probedDuration)} sn). En fazla ${cfg.maxVideoSeconds} saniye (${maxMin} dakika) uzunluğunda gözlem videoları yüklenebilir.`,
          });
        }
        if (probedDuration !== null && probedDuration < cfg.minVideoSeconds) {
          cleanupPendingJobDir(req.analysisJobId);
          if (activeJobId === req.analysisJobId) activeJobId = null;
          return res.status(422).json({
            code: 'video_too_short',
            durationSeconds: Number(probedDuration.toFixed(2)),
            error: `Video analiz için çok kısa (${probedDuration.toFixed(1)} sn). En az ${cfg.minVideoSeconds} saniyelik kayıt gereklidir.`,
          });
        }

        const jobId = req.analysisJobId;
        const jobDir = path.join(cfg.workRoot, jobId);
        const now = new Date().toISOString();
        const childName = typeof req.body?.childName === 'string' && req.body.childName.trim()
          ? req.body.childName.trim().slice(0, 40)
          : null;

        const job = {
          jobId,
          jobDir,
          status: 'queued',
          stage: 'queued',
          createdAt: now,
          updatedAt: now,
          videoPath: req.file.path,
          rawResultPath: path.join(jobDir, 'raw_analysis.json'),
          annotatedVideoPath: path.join(jobDir, 'annotated.mp4'),
          childName,
          cancelled: false,
          timedOut: false,
          child: null,
          result: null,
          error: null,
          code: null,
        };
        jobs.set(jobId, job);
        setImmediate(() => executeJob(job));
        return res.status(202).json(publicStatus(job));
      },
    );

    app.get('/api/analysis/jobs/:id', (req, res) => {
      sweepExpiredJobs();
      if (!JOB_ID_RE.test(req.params.id) || !jobs.has(req.params.id)) {
        return res.status(404).json({ code: 'job_not_found', error: 'Analiz işi bulunamadı.' });
      }
      return res.json(publicStatus(jobs.get(req.params.id)));
    });

    app.get('/api/analysis/jobs/:id/result', (req, res) => {
      sweepExpiredJobs();
      if (!JOB_ID_RE.test(req.params.id) || !jobs.has(req.params.id)) {
        return res.status(404).json({ code: 'job_not_found', error: 'Analiz işi bulunamadı.' });
      }
      const job = jobs.get(req.params.id);
      if (job.status !== 'completed' || !job.result) {
        return res.status(409).json({
          code: 'job_not_completed',
          status: job.status,
          error: job.error || 'Analiz henüz tamamlanmadı.',
        });
      }
      return res.json(job.result);
    });

    app.get('/api/analysis/jobs/:id/annotated-video', (req, res) => {
      sweepExpiredJobs();
      if (!JOB_ID_RE.test(req.params.id) || !jobs.has(req.params.id)) {
        return res.status(404).json({ code: 'job_not_found', error: 'Analiz işi bulunamadı.' });
      }
      const job = jobs.get(req.params.id);
      if (job.status !== 'completed') {
        return res.status(409).json({
          code: 'job_not_completed',
          status: job.status,
          error: job.error || 'Analiz henüz tamamlanmadı.',
        });
      }
      if (!job.annotatedVideoPath || !fs.existsSync(job.annotatedVideoPath)) {
        return res.status(404).json({
          code: 'annotated_video_not_found',
          error: 'Bu analiz için işaretli video dosyası bulunamadı.',
        });
      }
      const stat = fs.statSync(job.annotatedVideoPath);
      const total = stat.size;
      if (total <= 0) {
        return res.status(404).json({
          code: 'annotated_video_empty',
          error: 'İşaretli video dosyası boş.',
        });
      }

      const rangeHeader = req.headers.range;
      if (req.method === 'HEAD') {
        res.writeHead(200, {
          'Content-Type': 'video/mp4',
          'Content-Length': total,
          'Accept-Ranges': 'bytes',
          'Cache-Control': 'private, max-age=300',
        });
        return res.end();
      }

      function pipeVideoStream(stream) {
        let cleaned = false;
        const closeStream = () => {
          if (!cleaned) {
            cleaned = true;
            stream.destroy();
          }
        };
        res.on('close', closeStream);
        stream.on('error', () => {
          closeStream();
          if (!res.headersSent) res.status(500).end();
          else res.end();
        });
        return stream.pipe(res);
      }

      if (rangeHeader) {
        const match = /^bytes=(\d*)-(\d*)$/i.exec(String(rangeHeader).trim());
        if (!match) {
          res.setHeader('Content-Range', `bytes */${total}`);
          return res.status(416).end();
        }
        let start;
        let end;
        if (match[1] === '' && match[2] !== '') {
          const suffixLen = Number.parseInt(match[2], 10);
          start = Math.max(0, total - suffixLen);
          end = total - 1;
        } else {
          start = Number.parseInt(match[1], 10);
          end = match[2] !== '' ? Number.parseInt(match[2], 10) : total - 1;
        }
        if (
          !Number.isFinite(start) ||
          !Number.isFinite(end) ||
          start < 0 ||
          start >= total ||
          end < start
        ) {
          res.setHeader('Content-Range', `bytes */${total}`);
          return res.status(416).end();
        }
        end = Math.min(end, total - 1);
        const chunkSize = end - start + 1;
        res.writeHead(206, {
          'Content-Range': `bytes ${start}-${end}/${total}`,
          'Accept-Ranges': 'bytes',
          'Content-Length': chunkSize,
          'Content-Type': 'video/mp4',
          'Cache-Control': 'private, max-age=300',
        });
        return pipeVideoStream(fs.createReadStream(job.annotatedVideoPath, { start, end }));
      }

      res.writeHead(200, {
        'Content-Type': 'video/mp4',
        'Content-Length': total,
        'Accept-Ranges': 'bytes',
        'Cache-Control': 'private, max-age=300',
      });
      return pipeVideoStream(fs.createReadStream(job.annotatedVideoPath));
    });

    app.delete('/api/analysis/jobs/:id', (req, res) => {
      sweepExpiredJobs();
      if (!JOB_ID_RE.test(req.params.id) || !jobs.has(req.params.id)) {
        return res.status(404).json({ code: 'job_not_found', error: 'Analiz işi bulunamadı.' });
      }
      const job = jobs.get(req.params.id);
      if (job.status === 'completed' || job.status === 'failed' || job.status === 'cancelled') {
        const cleanup = purgeJob(req.params.id);
        if (!cleanup.ok) {
          return res.status(500).json({
            code: 'cleanup_failed',
            error: 'Bazı analiz dosyaları diskten silinemedi; tekrar deneyin.',
            remainingCount: cleanup.remaining.length,
          });
        }
        return res.status(200).json({ jobId: req.params.id, status: 'deleted' });
      }
      job.cancelled = true;
      job.status = 'cancelled';
      job.stage = 'cancelled';
      job.updatedAt = new Date().toISOString();
      if (job.child) {
        try { job.child.kill(); } catch { /* ignore */ }
      }
      // Aktif kilit (activeJobId), Python alt süreci gerçekten kapandığında executeJob.finally içinde bırakılır.
      return res.status(202).json(publicStatus(job));
    });
  }

  function shutdown() {
    clearInterval(ttlTimer);
    for (const job of jobs.values()) {
      if (job.child) {
        job.cancelled = true;
        try { job.child.kill(); } catch { /* ignore */ }
      }
      cleanupJobDir(job);
    }
    jobs.clear();
    retainedCompletedIds.length = 0;
    activeJobId = null;
  }

  return { install, cfg, shutdown };
}

module.exports = {
  buildSafeChildEnv,
  createAutonomousAnalysisJobs,
  defaultRuntimeConfig,
};
