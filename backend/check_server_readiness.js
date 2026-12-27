'use strict';
/**
 * Tek komutluk sunucu hazırlık denetçisi (`npm run server:check`).
 * Gizli API anahtarlarını veya token değerlerini ASLA ekrana yazdırmaz;
 * yalnızca [HAZIR] / [UYARI] / [EKSİK] durumlarını raporlar.
 */
const fs = require('node:fs');
const path = require('node:path');
const { spawnSync } = require('node:child_process');
const dotenv = require('dotenv');
const { defaultRuntimeConfig } = require('./autonomous_analysis_jobs');

function cmdWorks(cmd, args = ['--version']) {
  if (!cmd) return { ok: false, detail: 'tanımlı değil' };
  const res = spawnSync(cmd, args, { encoding: 'utf8', timeout: 10000, windowsHide: true });
  if (res.error) return { ok: false, detail: res.error.code || res.error.message };
  if (res.status !== 0) return { ok: false, detail: `çıkış kodu ${res.status}` };
  const firstLine = `${res.stdout || ''}${res.stderr || ''}`.split(/\r?\n/).find(l => l.trim()) || 'tamam';
  return { ok: true, detail: firstLine.trim().slice(0, 80) };
}

function isNonPlaceholderSecret(val) {
  const s = String(val || '').trim().replace(/^["']|["']$/g, '');
  return s.length >= 12 && !s.includes('BURAYA_') && !s.includes('CHANGE_ME') && !s.includes('EXAMPLE');
}

async function checkOllama(urlBase) {
  const base = (urlBase || 'http://127.0.0.1:11434').replace(/\/+$/, '');
  try {
    const res = await fetch(`${base}/api/tags`, { signal: AbortSignal.timeout(2500) });
    if (!res.ok) return { ok: false, detail: `HTTP ${res.status} (${base})` };
    const data = await res.json();
    const names = (data.models || []).map(m => m.name).filter(Boolean);
    const vision = names.filter(n => /vl|llava|minicpm|qwen2\.5vl|qwen3-vl|gemma3/i.test(n));
    return {
      ok: vision.length > 0,
      reachable: true,
      detail: vision.length ? `Vision modelleri hazır: ${vision.join(', ')}` : `Ollama açık ancak vision modeli yok (ollama pull qwen2.5vl:3b)`,
    };
  } catch (_) {
    return { ok: false, reachable: false, detail: `${base} erişilemiyor (D04 VLM için ollama serve gerekir)` };
  }
}

async function runReadinessChecks(env = process.env, { checkNetwork = true } = {}) {
  const items = [];
  const add = (category, name, status, detail, required = true) => {
    items.push({ category, name, status, detail, required });
  };

  // 1. Node.js ve çalışma modu
  const nodeMajor = Number(process.versions.node.split('.')[0]);
  add('Çekirdek', 'Node.js sürümü', nodeMajor >= 18 ? 'ok' : 'fail', `v${process.versions.node} (gerekli: >=18, önerilen: 24 LTS)`);

  const mode = env.BACKEND_MODE || 'development';
  add('Çekirdek', 'BACKEND_MODE', ['development', 'deployment'].includes(mode) ? 'ok' : 'fail', mode);

  if (mode === 'deployment') {
    const teamKeyOk = typeof env.TEAM_ACCESS_KEY === 'string' &&
      /^[\x21-\x7e]{8,}$/.test(env.TEAM_ACCESS_KEY) &&
      isNonPlaceholderSecret(env.TEAM_ACCESS_KEY);
    add(
      'Güvenlik',
      'TEAM_ACCESS_KEY',
      teamKeyOk ? 'ok' : 'fail',
      teamKeyOk ? 'tanımlı (gizli)' : 'deployment modunda yer tutucu olmayan, boşluksuz en az 12 karakter (önerilen 24+) anahtar zorunlu',
    );
  } else {
    add('Güvenlik', 'TEAM_ACCESS_KEY', 'warn', 'development modunda kapalı; uzak sunucuda BACKEND_MODE=deployment + TEAM_ACCESS_KEY açın', false);
  }

  // 2. Gemini API
  const geminiOk = isNonPlaceholderSecret(env.GEMINI_API_KEY);
  add('Yapay Zekâ', 'GEMINI_API_KEY', geminiOk ? 'ok' : 'warn', geminiOk ? 'tanımlı (gizli)' : 'eksik veya yer tutucu — senaryo / video planlama ve özet açıklaması için gerekli', false);

  // 3. FFmpeg / FFprobe
  const ffmpegBin = env.VIDEO_FFMPEG || 'ffmpeg';
  const ffprobeBin = env.VIDEO_FFPROBE || 'ffprobe';
  const ffCheck = cmdWorks(ffmpegBin, ['-version']);
  const fpCheck = cmdWorks(ffprobeBin, ['-version']);
  add('Medya', 'FFmpeg', ffCheck.ok ? 'ok' : 'fail', ffCheck.detail);
  add('Medya', 'FFprobe', fpCheck.ok ? 'ok' : 'fail', fpCheck.detail);

  // 4. Otonom Video Analizi (D01-D10)
  const autonomousEnabled = mode === 'deployment'
    ? env.AUTONOMOUS_ANALYSIS_ENABLED === 'true'
    : env.AUTONOMOUS_ANALYSIS_ENABLED !== 'false';
  if (autonomousEnabled) {
    const cfg = defaultRuntimeConfig(env);
    add('Analiz (D01-D10)', 'Python ortamı (ANALYSIS_PYTHON)', cfg.pythonExe ? 'ok' : 'fail', cfg.pythonExe || 'bulunamadı — backend/.env içine ANALYSIS_PYTHON=/yol/venv/bin/python yazın');
    if (cfg.pythonExe) {
      const probe = spawnSync(
        cfg.pythonExe,
        ['-c', 'import cv2, mediapipe, faster_whisper, numpy, torch; print(f"OK torch={torch.__version__} cuda={torch.cuda.is_available()}")'],
        { encoding: 'utf8', timeout: 60000, windowsHide: true },
      );
      const ok = probe.status === 0 && (probe.stdout || '').includes('OK ');
      const cudaAvailable = ok && (probe.stdout || '').includes('cuda=True');
      const detail = ok
        ? probe.stdout.trim()
        : `paket eksiği: ${(probe.stderr || probe.error?.message || '').trim().split(/\r?\n/).at(-1) || 'import hatası'}`;
      add('Analiz (D01-D10)', 'Python kütüphaneleri & CUDA', ok ? 'ok' : 'fail', detail);
      if (ok) {
        const cudaRequested =
          [env.ANALYSIS_ASR_DEVICE, env.ANALYSIS_GAZE_DEVICE, env.ANALYSIS_OBJECT_DEVICE, env.ANALYSIS_POSE_BACKEND]
            .some((v) => String(v || '').trim().toLowerCase() === 'cuda') ||
          env.ANALYSIS_REQUIRE_CUDA === 'true';
        const cpuExplicit =
          String(env.ANALYSIS_ASR_DEVICE || '').trim().toLowerCase() === 'cpu' &&
          String(env.ANALYSIS_GAZE_DEVICE || '').trim().toLowerCase() === 'cpu';
        if (cudaRequested && !cudaAvailable) {
          add(
            'Analiz (D01-D10)',
            'CUDA GPU erişimi',
            'fail',
            'CUDA istendi ancak torch.cuda.is_available()=False — GPU sürücüsünü / CUDA PyTorch kurulumunu kontrol edin veya CPU profiline geçin',
          );
        } else if (!cudaAvailable && !cpuExplicit) {
          add(
            'Analiz (D01-D10)',
            'CUDA GPU erişimi',
            'warn',
            'CUDA erişilemiyor (cuda=False); analiz CPU üzerinde yavaş çalışır ve GPU gerektiren modeller devre dışı kalabilir',
            false,
          );
        } else if (cudaAvailable) {
          add('Analiz (D01-D10)', 'CUDA GPU erişimi', 'ok', 'CUDA aktif (torch.cuda.is_available()=True)');
        }
      }
    }
    add('Analiz (D01-D10)', 'FaceLandmarker modeli', cfg.faceModel ? 'ok' : 'fail', cfg.faceModel || 'eksik (setup_local_models.py --download core)');
    add('Analiz (D01-D10)', 'PoseLandmarker modeli', cfg.poseModel ? 'ok' : 'warn', cfg.poseModel || 'eksik (D02/D03/D05/D06/D08/D09 için önerilir)', false);
    add('Analiz (D01-D10)', 'HandLandmarker modeli', cfg.handModel ? 'ok' : 'warn', cfg.handModel || 'eksik (D03 parmak doğrulaması için önerilir)', false);
    add('Analiz (D01-D10)', 'Faster-Whisper small modeli', cfg.whisperModel ? 'ok' : 'warn', cfg.whisperModel || 'eksik (D01/D02/D08/D09 ses analizi için gerekli)', false);
    if (checkNetwork && env.ANALYSIS_VLM_BACKEND !== 'off') {
      const ol = await checkOllama(env.ANALYSIS_OLLAMA_URL || env.OLLAMA_HOST);
      add('Analiz (D01-D10)', 'Ollama Vision VLM (D04)', ol.ok ? 'ok' : 'warn', ol.detail, false);
    }
  } else {
    add('Analiz (D01-D10)', 'AUTONOMOUS_ANALYSIS_ENABLED', 'warn', 'kapalı (açmak için AUTONOMOUS_ANALYSIS_ENABLED=true)', false);
  }

  // 5. Sentetik Video Üretimi
  const videoEnabled = env.VIDEO_PRODUCTION_ENABLED === 'true';
  if (videoEnabled) {
    let tokensOk = false;
    let shortTokenFound = false;
    let placeholderFound = false;
    try {
      const parsed = JSON.parse(env.VIDEO_ACCESS_TOKENS || '{}');
      if (parsed && typeof parsed === 'object') {
        const vals = Object.values(parsed).filter(v => typeof v === 'string' && v.trim().length > 0);
        const validVals = vals.filter(v => v.length >= 24 && isNonPlaceholderSecret(v));
        tokensOk = validVals.length > 0;
        placeholderFound = !tokensOk && vals.some(v => v.length >= 24 && !isNonPlaceholderSecret(v));
        shortTokenFound = !tokensOk && !placeholderFound && vals.length > 0;
      }
    } catch (_) { /* invalid JSON */ }
    add(
      'Video Üretimi',
      'VIDEO_ACCESS_TOKENS',
      tokensOk ? 'ok' : 'fail',
      tokensOk
        ? 'geçerli JSON, >=24 karakter (gizli)'
        : (placeholderFound
          ? 'örnek/yer tutucu değer kabul edilmez — `openssl rand -hex 24` ile gerçek anahtar üretin'
          : (shortTokenFound
            ? 'anahtar en az 24 karakter olmalıdır (video_production.js kuralı) — `openssl rand -hex 24` ile üretin'
            : 'geçerli JSON token haritası gerekli, ör. {"ekip":"en-az-24-karakter-anahtar"}')),
    );
    if (env.VIDEO_TOTAL_BUDGET_MINOR != null && String(env.VIDEO_TOTAL_BUDGET_MINOR).trim() !== '') {
      const budgetOk = /^\d+$/.test(String(env.VIDEO_TOTAL_BUDGET_MINOR)) && Number.isSafeInteger(Number(env.VIDEO_TOTAL_BUDGET_MINOR));
      add('Video Üretimi', 'VIDEO_TOTAL_BUDGET_MINOR', budgetOk ? 'ok' : 'fail', budgetOk ? `${env.VIDEO_TOTAL_BUDGET_MINOR} sent` : 'yalnızca pozitif tam sayı (sent) olmalıdır');
    }
    const videoProvider = String(env.VIDEO_PROVIDER || 'fake').trim();
    const providerKnown = videoProvider === 'fal' || videoProvider === 'fake';
    add(
      'Video Üretimi',
      'VIDEO_PROVIDER',
      providerKnown ? 'ok' : 'fail',
      providerKnown ? videoProvider : `geçersiz sağlayıcı (${videoProvider}) — yalnızca 'fal' veya 'fake' desteklenir`,
    );
    if (videoProvider === 'fal') {
      const extNetOk = env.VIDEO_EXTERNAL_NETWORK === 'true';
      add(
        'Video Üretimi',
        'VIDEO_EXTERNAL_NETWORK',
        extNetOk ? 'ok' : 'fail',
        extNetOk ? 'true' : 'VIDEO_PROVIDER=fal için VIDEO_EXTERNAL_NETWORK=true zorunludur (aksi halde fal_network_disabled)',
      );
      if (env.VIDEO_SOURCE_TRANSPORT !== 'inline') {
        let publicBaseOk = false;
        try {
          const u = new URL(String(env.VIDEO_PUBLIC_BASE_URL || ''));
          publicBaseOk = u.protocol === 'https:' && !u.username && !u.password && !u.search && !u.hash;
        } catch (_) { /* invalid URL */ }
        add(
          'Video Üretimi',
          'VIDEO_PUBLIC_BASE_URL',
          publicBaseOk ? 'ok' : 'fail',
          publicBaseOk ? env.VIDEO_PUBLIC_BASE_URL : 'inline dışı aktarım için sade HTTPS VIDEO_PUBLIC_BASE_URL zorunlu (https_media_origin_required)',
        );
        const signingOk = String(env.VIDEO_MEDIA_SIGNING_KEY || '').length >= 32 && isNonPlaceholderSecret(env.VIDEO_MEDIA_SIGNING_KEY);
        add(
          'Video Üretimi',
          'VIDEO_MEDIA_SIGNING_KEY',
          signingOk ? 'ok' : 'fail',
          signingOk ? 'tanımlı (>=32 karakter, gizli)' : 'inline dışı aktarım için en az 32 karakterlik VIDEO_MEDIA_SIGNING_KEY zorunlu',
        );
      }
      const falOk = isNonPlaceholderSecret(env.FAL_KEY);
      add('Video Üretimi', 'FAL_KEY', falOk ? 'ok' : 'fail', falOk ? 'tanımlı (gizli)' : 'VIDEO_PROVIDER=fal için zorunlu');
      const manifestPath = env.VIDEO_FAL_MANIFEST ? path.resolve(__dirname, env.VIDEO_FAL_MANIFEST) : '';
      let manifestStatus = 'fail';
      let manifestDetail = 'eksik — `npm run video:prepare` çalıştırın';
      if (manifestPath && fs.existsSync(manifestPath)) {
        try {
          const parsedManifest = JSON.parse(fs.readFileSync(manifestPath, 'utf8'));
          const gen = parsedManifest?.generate;
          const validEndpoint = /^[a-zA-Z0-9_-]+\/[a-zA-Z0-9_/-]+$/.test(gen?.endpoint || '');
          const estUnit = Number(gen?.price?.estimateMinorPerUnit);
          const ceilUnit = Number(gen?.price?.ceilingMinorPerUnit);
          const validPricing = Number.isFinite(estUnit) && estUnit > 0 && Number.isFinite(ceilUnit) && ceilUnit >= estUnit;
          const validFields = typeof gen?.durationParameter === 'string' && gen.durationParameter.trim().length > 0 &&
            typeof gen?.resultPath === 'string' && gen.resultPath.trim().length > 0;
          const validContract = Boolean(
            gen &&
            validEndpoint &&
            gen.schemaVerifiedAt &&
            gen.schema?.type &&
            gen.price?.currency === 'USD' &&
            ['addedSeconds', 'outputSeconds', 'request'].includes(gen.price?.basis) &&
            gen.price?.bounded === true &&
            validPricing &&
            validFields,
          );
          if (!validContract) {
            manifestDetail = `${manifestPath} eksik veya doğrulanmamış şema/sözleşme (unverified_manifest) — \`npm run video:prepare\` çalıştırın`;
          } else if (!(Number(gen.price.expiresAt) > Date.now())) {
            manifestDetail = `${manifestPath} fiyat geçerlilik süresi (>24 saat) dolmuş — \`npm run video:prepare\` ile yenileyip servisi yeniden başlatın`;
          } else {
            const leftHours = Math.max(0, (Number(gen.price.expiresAt) - Date.now()) / 3600000).toFixed(1);
            manifestStatus = 'ok';
            manifestDetail = `${manifestPath} (${gen.endpoint}, ~${leftHours} saat geçerli)`;
          }
        } catch (_) {
          manifestDetail = `${manifestPath} JSON olarak okunamadı — \`npm run video:prepare\` çalıştırın`;
        }
      }
      add('Video Üretimi', 'VIDEO_FAL_MANIFEST', manifestStatus, manifestDetail);
    }
    const dirPath = env.VIDEO_PRODUCTION_DIR ? path.resolve(__dirname, env.VIDEO_PRODUCTION_DIR) : '';
    add('Video Üretimi', 'VIDEO_PRODUCTION_DIR', dirPath ? 'ok' : 'warn', dirPath || 'varsayılan yerel dizin kullanılacak', false);
  } else {
    add('Video Üretimi', 'VIDEO_PRODUCTION_ENABLED', 'warn', 'kapalı (açmak için VIDEO_PRODUCTION_ENABLED=true)', false);
  }

  const failedRequired = items.filter(i => i.required && i.status === 'fail');
  return { ready: failedRequired.length === 0, items, failedCount: failedRequired.length };
}

function formatReport(result) {
  const lines = ['\n=== Nörogelişimsel Farkındalık Platformu — Sunucu Hazırlık Denetimi ==='];
  for (const it of result.items) {
    const tag = it.status === 'ok' ? '[HAZIR] ' : it.status === 'warn' ? '[UYARI] ' : '[EKSİK] ';
    lines.push(`  ${tag} ${it.category.padEnd(17)} | ${it.name}: ${it.detail}`);
  }
  lines.push('');
  lines.push(result.ready
    ? 'SONUÇ: Kritik tüm bileşenler HAZIR. Sunucuyu başlatabilirsiniz (node server.js).'
    : `SONUÇ: ${result.failedCount} kritik eksik var. Yukarıdaki [EKSİK] satırları tamamlayıp tekrar çalıştırın.`);
  lines.push('');
  return lines.join('\n');
}

if (require.main === module) {
  dotenv.config({ path: path.join(__dirname, '.env') });
  if (process.argv.includes('--video-local')) {
    dotenv.config({ path: path.join(__dirname, '.env.video.local'), override: true });
  }
  runReadinessChecks(process.env).then(result => {
    console.log(formatReport(result));
    process.exitCode = result.ready ? 0 : 1;
  }).catch(err => {
    console.error('Denetim hatası:', err.message);
    process.exitCode = 1;
  });
}

module.exports = { runReadinessChecks, formatReport, isNonPlaceholderSecret };
