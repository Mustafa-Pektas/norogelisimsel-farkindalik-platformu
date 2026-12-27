const dns = require('dns');
dns.setDefaultResultOrder('ipv4first');

const express = require('express');
const cors = require('cors');
const dotenv = require('dotenv');
const multer = require('multer');
const fs = require('fs');
const path = require('path');
const { deltaTCompliance } = require('./delta_t');
const { createHash, createHmac, timingSafeEqual } = require('node:crypto');
const { GoogleGenerativeAI, SchemaType } = require('@google/generative-ai');
const { generateText, generateTextWithUsage } = require('./gemini_text');
const { createScenarioInputHandler, defaultCardsPath } = require('./scenario_input_generation');
const { createGenerationCapacity } = require('./generation_capacity');
const { createPilotJobs } = require('./d01_pilot_jobs');
const { createAutonomousAnalysisJobs } = require('./autonomous_analysis_jobs');
const retriever = require('./rag/retriever');
const { validateFSMContinuity } = require('./validators/fsm_validator');
const benchmarkService = require('./services/benchmark_service');
const { installVideoProduction } = require('./video_production');

function createApp({ env = process.env, generate = generateTextWithUsage, genAI: injectedGenAI, generationTimers,
  reportMeasurement, pilotD01, autonomousAnalysis } = {}) {
const pilotEnabled = env.PILOT_D01_ENABLED === 'true';
const mode = env.BACKEND_MODE || 'development';
if (!['development', 'deployment'].includes(mode)) {
  throw new Error('BACKEND_MODE development veya deployment olmalıdır.');
}
const deployment = mode === 'deployment';
const autonomousEnabled = deployment
  ? env.AUTONOMOUS_ANALYSIS_ENABLED === 'true'
  : env.AUTONOMOUS_ANALYSIS_ENABLED !== 'false';
// Development varsayılan olarak sınırsızdır; GENERATION_QUEUE_MAX açıkça verilirse (ör. herkese açık
// development sunucusu) kapasite + kuyruk orada da devreye girer.
const capacity = deployment || env.GENERATION_QUEUE_MAX !== undefined ? createGenerationCapacity(env.GENERATION_MAX_CONCURRENT, {
  ...(env.GENERATION_QUEUE_MAX !== undefined ? { queueMax: env.GENERATION_QUEUE_MAX } : {}),
  ...(env.GENERATION_QUEUE_WAIT_MS !== undefined ? { queueWaitMs: env.GENERATION_QUEUE_WAIT_MS } : {}),
}) : null;
let teamKeyHash;
if (deployment || pilotEnabled) {
  if (typeof env.TEAM_ACCESS_KEY !== 'string' || !/^[\x21-\x7e]+$/.test(env.TEAM_ACCESS_KEY)) {
    throw new Error('Deployment için TEAM_ACCESS_KEY boş olmayan, boşluksuz bir erişim anahtarı olmalıdır.');
  }
  teamKeyHash = createHash('sha256').update(env.TEAM_ACCESS_KEY).digest();
}

const app = express();
if (pilotEnabled) {
  app.locals.pilotD01 = createPilotJobs(env, pilotD01);
  app.locals.pilotD01.installWorker(app);
}

// Middleware
if (deployment) {
  // Ayrıştırıcı ve upload/sağlayıcı yollarından önce kapatılır.
  app.use((req, res, next) => {
    const allowed = (env.VIDEO_PRODUCTION_ENABLED === 'true' && req.path.startsWith('/api/video-production/')) ||
      (req.path === '/health' && ['GET', 'HEAD', 'OPTIONS'].includes(req.method)) ||
      (req.path === '/api/auth/verify' && ['GET', 'HEAD', 'OPTIONS'].includes(req.method)) ||
      (['/api/generate-scenario-input', '/api/generate-clip-plan', '/api/compare-scenario'].includes(req.path) &&
        ['POST', 'OPTIONS'].includes(req.method)) || (pilotEnabled &&
        ((req.path === '/api/pilot-d01/jobs' && ['POST', 'OPTIONS'].includes(req.method)) ||
        (/^\/api\/pilot-d01\/jobs\/[^/]+$/.test(req.path) && ['GET', 'DELETE', 'OPTIONS'].includes(req.method)) ||
        (/^\/api\/pilot-d01\/jobs\/[^/]+\/result$/.test(req.path) && ['GET', 'OPTIONS'].includes(req.method)))) ||
      (autonomousEnabled &&
        ((req.path === '/api/analysis/jobs' && ['POST', 'OPTIONS'].includes(req.method)) ||
        (/^\/api\/analysis\/jobs\/[^/]+$/.test(req.path) && ['GET', 'DELETE', 'OPTIONS'].includes(req.method)) ||
        (/^\/api\/analysis\/jobs\/[^/]+\/result$/.test(req.path) && ['GET', 'OPTIONS'].includes(req.method)) ||
        (/^\/api\/analysis\/jobs\/[^/]+\/annotated-video$/.test(req.path) && ['GET', 'HEAD', 'OPTIONS'].includes(req.method))));
    if (!allowed) return res.status(404).json({ success: false, error: 'Endpoint bu çalışma modunda açık değil.' });
    next();
  });
}
app.use(cors());
if (deployment || pilotEnabled) {
  app.use((req, res, next) => {
    if (!deployment && !req.path.startsWith('/api/pilot-d01/')) return next();
    if (req.path === '/health' || req.method === 'OPTIONS' ||
        (env.VIDEO_PRODUCTION_ENABLED === 'true' && req.path.startsWith('/api/video-production/'))) return next();
    const annotatedMatch = /^\/api\/analysis\/jobs\/([^/]+)\/annotated-video$/.exec(req.path);
    if (deployment && autonomousEnabled && annotatedMatch && typeof req.query?.exp === 'string' && typeof req.query?.sig === 'string') {
      const expMs = Number(req.query.exp);
      const sigHex = req.query.sig;
      if (Number.isFinite(expMs) && expMs > Date.now() && /^[a-f0-9]{64}$/i.test(sigHex)) {
        const expected = createHmac('sha256', teamKeyHash)
          .update(`annotated-video:${annotatedMatch[1]}:${expMs}`)
          .digest();
        const actual = Buffer.from(sigHex, 'hex');
        if (actual.length === expected.length && timingSafeEqual(expected, actual)) {
          return next();
        }
      }
    }
    const authorization = req.get('authorization');
    const match = typeof authorization === 'string' ? /^Bearer ([^\s]+)$/i.exec(authorization) : null;
    // Sabit boyutlu hash'ler: uzunluk farkında erken secret karşılaştırması yapılmaz.
    const received = createHash('sha256').update(match ? match[1] : '').digest();
    const valid = timingSafeEqual(teamKeyHash, received);
    if (!match || !valid) {
      res.set('WWW-Authenticate', 'Bearer');
      return res.status(401).json({ success: false, code: 'team_access_required',
        error: 'Ekip erişimi doğrulanamadı. Oturum erişim anahtarını kontrol edin.' });
    }
    next();
  });
}
app.use(express.json({ limit: deployment ? '1mb' : '50mb' }));
app.use(express.urlencoded({ extended: true, limit: deployment ? '1mb' : '50mb' }));
if (env.VIDEO_PRODUCTION_ENABLED === 'true') installVideoProduction(app, env);
if (pilotEnabled) {
  app.locals.pilotD01.install(app);
}

// Multer (Video yüklemeleri için bellekte tutucu)
const upload = multer({
  storage: multer.memoryStorage(),
  limits: { fileSize: 100 * 1024 * 1024 }, // 100 MB maks
});

// Gemini İstemcisi
const rawKey = (env.GEMINI_API_KEY || '').trim();
const apiKey = rawKey.replace(/^["']|["']$/g, '').trim();
const hasApiKey = Boolean(apiKey && !apiKey.includes('BURAYA_GEMINI') && apiKey.length > 15);
const genAI = injectedGenAI ?? (hasApiKey ? new GoogleGenerativeAI(apiKey) : null);
if (autonomousEnabled) {
  const signAnnotatedVideoUrl = deployment
    ? (jobId, basePath) => {
        const expMs = Date.now() + 15 * 60 * 1000;
        const sig = createHmac('sha256', teamKeyHash)
          .update(`annotated-video:${jobId}:${expMs}`)
          .digest('hex');
        return `${basePath}?exp=${expMs}&sig=${sig}`;
      }
    : null;
  app.locals.autonomousAnalysis = createAutonomousAnalysisJobs(env, {
    genAI,
    signAnnotatedVideoUrl,
    ...(autonomousAnalysis || {}),
  });
  app.locals.autonomousAnalysis.install(app);
}

// ==========================================
// 1. SAĞLIK KONTROLÜ (HEALTH CHECK)
// ==========================================
app.get('/health', (req, res) => {
  if (deployment) {
    return res.json({ status: 'online', service: 'Nörogelişimsel Farkındalık Platformu API',
      timestamp: new Date().toISOString() });
  }
  res.json({
    status: 'online',
    service: 'Nörogelişimsel Farkındalık Platformu API',
    geminiConfigured: hasApiKey,
    message: hasApiKey
      ? 'API anahtarı tanımlı; model erişimi ve çıktı doğruluğu henüz sınanmış sayılmaz.'
      : 'Üretim sağlayıcısı yapılandırılmadı.',
    timestamp: new Date().toISOString(),
  });
});

// Ekip erişim anahtarını ücretsiz ve yan etkisiz doğrulama uç noktası (deployment modunda Bearer korumalıdır).
app.get('/api/auth/verify', (req, res) => {
  res.json({
    ok: true,
    mode,
    autonomousAnalysisEnabled: autonomousEnabled,
    videoProductionEnabled: env.VIDEO_PRODUCTION_ENABLED === 'true',
  });
});

// ==========================================
// 2. 26 SAHNELİK VEO / ADOS-2 SENARYO MOTORU
// ==========================================
const SCENE_COUNT = 26;
const CLIP_SEC = 8;

// D01–D10 Standart Davranış Kataloğu (behavior_cards.dart ile %100 uyumlu)
const BEHAVIORS = {
  'D01': 'İsme tepki verme (Response to Name: İsmi söylendikten sonra yetişkine verilen yönelme ve sesli yanıt)',
  'D02': 'Yetişkinin işaret ettiği hedefe yönelme (Responding to Joint Attention: İşaret edilen nesneye dönüp bakma)',
  'D03': 'İstemek için işaret etme (Imperative Pointing: Ulaşamadığı oyuncağı istemek için işaret etme)',
  'D04': 'Hayali oyun — mış gibi yapma (Pretend Play: Boş fincanla bebeğe su içiriyormuş gibi yapma)',
  'D05': 'Paylaşmak için elindeki nesneyi gösterme (Showing Objects / Joint Attention: Oyuncağı göstererek ilgiyi paylaşma)',
  'D06': 'Basit motor hareketi taklit etme (Motor Imitation: Yetişkinin el çırpma veya bay-bay hareketini taklit etme)',
  'D07': 'Gülümsemeye karşılık verme (Shared Affect / Reciprocal Smile: Yetişkin gülümsedikten sonra tebessümle karşılık verme)',
  'D08': 'Jest desteği olmadan tek basamaklı sözel yönergeyi yerine getirme (Verbal Instruction: Sözel komutu anlama)',
  'D09': 'Nesneyi bir kaba yerleştirme (Object Placement: Bloğu kendiliğinden kutunun içine bırakma)',
  'D10': 'Kalemle kendiliğinden karalama yapma (Spontaneous Scribbling: Pastel boyayla kâğıtta çizgiler oluşturma)',
};

// Geriye dönük uyumluluk takma adı ve ONT -> D01..D10 kod eşlemesi
const ONT_MAP = {
  'ONT-01': 'D01',
  'ONT-02': 'D02',
  'ONT-03': 'D05',
  'ONT-04': 'D02',
  'ONT-05': 'D03',
  'ONT-06': 'D03',
  'ONT-07': 'D05',
  'ONT-08': 'D07',
  'ONT-09': 'D04',
  'ONT-10': 'D06',
  'ONT-11': 'D08',
  'ONT-12': 'D09',
  'ONT-13': 'D10',
};

const ONTOLOGIES = {
  ...BEHAVIORS,
  ...Object.fromEntries(Object.entries(ONT_MAP).map(([ont, code]) => [ont, BEHAVIORS[code]])),
};

const RISK_PROFILES = {
  'TİPİK': 'Çağrıya 0-2 sn içinde bakış, sosyal gülümseme, göz teması, paylaşımlı oyun.',
  'ATİPİK': 'Çağrıya 3+ sn gecikme veya tepkisizlik, sınırlı göz teması, nesneye odaklı tekrarlayan oyun.',
  'SINIRDA': 'Tepkiler tutarsız: bazı denemelerde yanıt, bazılarında gecikme.',
};

// Sabit görünüm: model yazmaz, kod her prompt'un başına ekler
const CHARACTER =
'CLINICAL PEDIATRIC MEDICAL TRAINING: STANDARDIZED DEVELOPMENTAL SCREENING AND PEDIATRIC RESEARCH. FULLY CLOTHED CHILD AND CLINICIAN. RAW UNEDITED LAB RECORDING. ' +
  'Cinematic 35mm film still, locked stationary camera viewpoint at 55cm child-eye level with a subtle 15-degree gentle downward angle looking down at the play rug, f/8 deep depth of field with sharp focus throughout the entire playroom, soft 5500K diffused morning natural daylight. ' +
  'A photorealistic toddler boy named Ali, fully clothed in a soft pastel green cotton t-shirt, light grey cotton shorts, and soft grey socks, seated cross-legged on a geometric wool rug right next to four colorful wooden stacking blocks (yellow, blue, red, green) and a small open-top square natural pine wooden toy box. ' +
  'In the background diagonally at 1.5m, an adult female child specialist in a cream knit cardigan and casual light trousers is seated comfortably cross-legged quietly observing, hands in lap, lips gently sealed shut. ' +
  'Anatomically accurate hands with five distinct fingers, stable solid object physics, no object spawning, 4K photorealistic documentary realism.';

const scenarioSchema = {
  type: SchemaType.OBJECT,
  properties: {
    title: { type: SchemaType.STRING },
    summary: {
      type: SchemaType.STRING,
      description: 'Tüm 3,5 dakikayı baştan sona anlatan tek akıcı paragraf, Türkçe, 120-180 kelime, klinik terim yok',
    },
    scenes: {
      type: SchemaType.ARRAY,
      items: {
        type: SchemaType.OBJECT,
        properties: {
          phase: { type: SchemaType.STRING, enum: ['TABAN', 'UYARAN', 'KAPANIS'] },
          videoPrompt: { type: SchemaType.STRING, description: 'English. Visible behavior only. No clinical terms, no dialogue text.' },
          dialogue: { type: SchemaType.STRING, nullable: true },
          speaker: { type: SchemaType.STRING, enum: ['ADULT', 'CHILD'], nullable: true },
          startState: { type: SchemaType.STRING },
          endState: { type: SchemaType.STRING },
          clinical: {
            type: SchemaType.OBJECT,
            properties: {
              latencySeconds: { type: SchemaType.NUMBER, nullable: true },
              note: { type: SchemaType.STRING },
              atypical: { type: SchemaType.BOOLEAN },
            },
            required: ['note', 'atypical'],
          },
        },
        required: ['phase', 'videoPrompt', 'startState', 'endState', 'clinical'],
      },
    },
    assessment: {
      type: SchemaType.OBJECT,
      properties: {
        latencies: { type: SchemaType.ARRAY, items: { type: SchemaType.STRING } },
        atypicalCriteria: { type: SchemaType.ARRAY, items: { type: SchemaType.STRING } },
        score: { type: SchemaType.STRING },
        referralNote: { type: SchemaType.STRING },
      },
      required: ['latencies', 'atypicalCriteria', 'score', 'referralNote'],
    },
  },
  required: ['title', 'summary', 'scenes', 'assessment'],
};

let markdownCardsCache = null;
function getMarkdownCards() {
  if (!markdownCardsCache) {
    const raw = fs.readFileSync(defaultCardsPath, 'utf8');
    const headings = [...raw.matchAll(/^## \d+\. (.+) — (D\d{2})\r?$/gm)];
    const cards = {};
    headings.forEach((h, i) => {
      const code = h[2];
      const section = raw.slice(h.index, headings[i + 1]?.index ?? raw.length);
      cards[code] = section;
    });
    const commonRules = headings.length ? raw.slice(0, headings[0].index) : '';
    markdownCardsCache = { fullText: raw, commonRules, cards };
  }
  return markdownCardsCache;
}

// stimulusOnly: yalnız ontolojinin sınandığı UYARAN fazı (11 sahne) üretilir; TABAN/KAPANIS yok (deney/kısa üretim).
const STIMULUS_SCENE_COUNT = 11;
function buildPrompts({ ageMonths, childName, ontologyCodes, riskProfile, materials, variation, arm = 'D', stimulusOnly = false }) {
  const ontList = ontologyCodes.map((c) => `- ${c}: ${ONTOLOGIES[c] || c}`).join('\n');
  const riskKey = (riskProfile || 'ATİPİK').toUpperCase();

  let ragRuleInjection = '';
  if (arm === 'A') {
    // Kol A: Ek davranış kartı olmadan yalın baseline model üretimi
    ragRuleInjection = '';
  } else if (arm === 'B') {
    // Kol B: Seçilen tek markdown davranış kartı ile üretim (Davranis_Kartlari_v02.md)
    try {
      const md = getMarkdownCards();
      const cardSections = ontologyCodes.map((c) => {
        const normalized = ONT_MAP[c] || c;
        return md.cards[normalized] || md.cards[c] || '';
      }).filter(Boolean).join('\n\n');
      ragRuleInjection = `\n\n[SEÇİLEN MARKDOWN DAVRANIŞ KARTI (Kol B)]:\n${md.commonRules}\n${cardSections}`;
    } catch (e) {
      console.warn('[Kol B] Markdown kart yükleme hatası:', e.message);
    }
  } else if (arm === 'C') {
    // Kol C: Bütün markdown davranış kartları kullanılarak üretim (Full text)
    try {
      const md = getMarkdownCards();
      ragRuleInjection = `\n\n[BÜTÜN MARKDOWN DAVRANIŞ KARTLARI (Kol C)]:\n${md.fullText}`;
    } catch (e) {
      console.warn('[Kol C] Markdown tüm kartlar yükleme hatası:', e.message);
    }
  } else if (arm === 'D') {
    // Kol D: Yeni oluşturulan klinik JSON RAG ile üretim (Yaşa ve profile duyarlı seçici kural enjeksiyonu)
    try {
      const activeRules = ontologyCodes.map((c) => {
        const selective = retriever.getSelectiveRuleContext({
          behaviorCode: c,
          ageMonths,
          riskProfile: riskKey,
        });
        return selective.ruleText;
      }).join('\n\n');
      ragRuleInjection = `\n\n[YENİ KLİNİK JSON RAG (Kol D - Yaşa ve Profile Duyarlı Seçici Kurallar)]:\n${activeRules}`;
    } catch (e) {
      console.warn('[Kol D] JSON RAG kural enjeksiyonu hatası:', e.message);
    }
  }

  const system = `Sen çocuk nörogelişimi (ADOS-2 Toddler / M-CHAT-R/F) ve Google Veo / Sora video üretim parametreleri konusunda uzmanlaşmış kıdemli bir klinik simülasyon ve görsel yönetmenisin.
Çıktın doğrudan Google Veo ile fotogerçekçi klinik eğitim videoları üretiminde kullanılacak. Videolarda sıfır bozulma (no morphing), kusursuz anatomi, sabit kamera açısı ve tam nörogelişimsel davranış doğruluğu şarttır.

Kurallar:
- "summary" alanına tüm 3.5 dakikalık senaryoyu anlatan, klinik olarak tutarlı, akıcı bir Türkçe özet yaz (120-180 kelime).
- Tam ${SCENE_COUNT} sahne üret. Fazlar sırayla: TABAN (6 sahne), UYARAN (11 sahne), KAPANIS (9 sahne).
- "videoPrompt": İngilizce yazılır. Yalnızca kamerada doğrudan görünen fiziksel mikrodavranışı, vücut postürünü, el/parmak hareketini, bakış yönünü (göz bebeği odağı), baş açısını (Yaw/Pitch) ve nesne manipülasyonunu yüksek detayla tarif et.
  * Tıbbi tanı kelimeleri ("autistic", "atypical", "delay") KULLANMA. Bunun yerine somut davranışı anlat ("keeps rolling the wheel forward, head stays stationary at Yaw 0°, eyes fixated on the spinning axle, ignoring the auditory stimulus").
  * Kamera hareket etmez (static locked tripod), lens açısı sabittir.
  * Her 8 saniyelik klipte net bir mikro zaman akışı belirt: "Seconds 0-4: ... Seconds 4-8: ..."
- "startState" ve "endState": Sahnenin ilk ve son karesindeki net fiziksel duruşu tarif et (Sahne N'in startState'i, Sahne N-1'in endState'i ile süreklilik sağlar).
- "dialogue": Varsa konuşulan cümle (en fazla 1 cümle). "speaker": 'ADULT' veya 'CHILD'.
- "clinical": note (Türkçe klinik gözlem ve ADOS-2 kriteri notu), latencySeconds (varsa tepki süresi sn cinsinden), atypical (boolean).
- summary ve clinical.note Türkçe, videoPrompt ve durumlar İngilizce yazılır.`;

  const scope = stimulusOnly
    ? `\n\nKAPSAM: Yalnız UYARAN fazını üret: tam ${STIMULUS_SCENE_COUNT} sahne, hepsinin phase değeri "UYARAN". ` +
      `TABAN ve KAPANIS sahnesi ÜRETME; yukarıdaki 26 sahne ve faz dağılımı kuralı bu istekte geçersizdir. ` +
      `"summary" yalnız bu uyaran bölümünü anlatır (60-120 kelime).`
    : '';
  const user = `${ageMonths} aylık ${childName} için senaryo üret.${scope}
Hedef davranışlar:
${ontList}
Risk profili: ${riskKey} → ${RISK_PROFILES[riskKey] || RISK_PROFILES['ATİPİK']}
Materyal: ${materials}
Çeşitlilik tohumu: ${variation}${ragRuleInjection}`;

  return { system, user };
}

const mmss = (sec) => `${String(Math.floor(sec / 60)).padStart(2, '0')}:${String(sec % 60).padStart(2, '0')}`;

function validate(s, { stimulusOnly = false } = {}) {
  const errors = [];
  const expected = stimulusOnly ? STIMULUS_SCENE_COUNT : SCENE_COUNT;
  if (!s.summary || s.summary.split(/\s+/).length < (stimulusOnly ? 25 : 40)) errors.push('summary çok kısa');
  if (s.scenes.length !== expected) errors.push(`sahne sayısı ${s.scenes.length}, olması gereken ${expected}`);
  const order = { TABAN: 0, UYARAN: 1, KAPANIS: 2 };
  s.scenes.forEach((sc, i) => {
    if (stimulusOnly && sc.phase !== 'UYARAN') errors.push(`sahne ${i + 1}: yalnız UYARAN istendi, ${sc.phase} geldi`);
    if (i > 0 && order[sc.phase] < order[s.scenes[i - 1].phase]) errors.push(`sahne ${i + 1}: faz sırası bozuk`);
    if (sc.dialogue && !sc.speaker) errors.push(`sahne ${i + 1}: speaker eksik`);
    if (/autis|atypical|delay|diagnos/i.test(sc.videoPrompt)) errors.push(`sahne ${i + 1}: videoPrompt'ta klinik terim`);
    if (sc.videoPrompt.split(/\s+/).length > 250) errors.push(`sahne ${i + 1}: videoPrompt çok uzun`);
  });
  return errors;
}

// Zaman ve süreyi kod ekler
function finalize(s) {
  s.scenes = s.scenes.map((sc, i) => ({
    ...sc,
    id: i + 1,
    time: mmss(i * CLIP_SEC),
    durationSec: CLIP_SEC,
  }));
  return s;
}

// Veo'ya yapıştırılacak hazır prompt
function buildVeoPrompt(sc, name = 'the child') {
const header = 'CLINICAL PEDIATRIC MEDICAL TRAINING: STANDARDIZED DEVELOPMENTAL SCREENING AND PEDIATRIC RESEARCH. FULLY CLOTHED CHILD AND CLINICIAN. RAW UNEDITED LAB RECORDING.';
  const cameraLock = 'Consistent with the reference video clip, seamless continuation from the exact previous frame: 35mm film still aesthetics, locked stationary camera viewpoint at 55cm child-eye level with a subtle 15-degree gentle downward angle looking down at the play rug, f/8 deep depth of field with sharp focus throughout the entire playroom, soft 5500K diffused morning natural daylight.';
  const foreground = 'In the well-lit foreground, the toddler boy Ali, fully clothed in his soft pastel green cotton t-shirt, grey shorts, and light grey socks, remains seated cross-legged on the geometric wool rug.';

  const adultMotion = sc.dialogue
    ? `At second 2, the female specialist in the background briefly utters ONLY the single word "${sc.dialogue}", then immediately closes her mouth and remains completely motionless and silent with lips sealed shut.`
    : `In the background at 1.5 meters, the female specialist in cream knit cardigan sits cross-legged on the floor, observing quietly with hands resting in her lap, lips closed with zero movement and zero spoken words.`;

  const audio = sc.dialogue
    ? `Audio: only the single quiet spoken word "${sc.dialogue}" at second 2, subtle natural room tone, complete silence otherwise.`
    : `Audio: 100% silent, completely mute, subtle quiet room tone, zero vocal sounds, pure silence.`;

  return `${header} ${cameraLock} ${foreground} ${sc.videoPrompt} ${adultMotion} The Scandinavian playroom, light ash wooden floor, geometric wool rug, and all toys remain completely stationary, realistic, and solid. ${audio}`;
}

async function generateOnce(genAI, modelName, prompts) {
  const result = await generateTextWithUsage(genAI, modelName, prompts,
    { schema: scenarioSchema, maxOutputTokens: 16384 });
  return { raw: JSON.parse(result.text), usage: result.usage };
}

// Anlatı girdisi üretir; 26 sahne endpoint'inden bağımsızdır, graf üretmez.
app.post('/api/generate-scenario-input', createScenarioInputHandler({
  capacity, reportMeasurement, ...(generationTimers ? { timers: generationTimers } : {}),
  generate: genAI ? (model, prompts, options) => generate(genAI, model, prompts, options) : null,
  modelName: (env.SCENARIO_INPUT_MODEL || 'gemini-3.5-flash').trim(),
  cardsPath: env.BEHAVIOR_CARDS_PATH || defaultCardsPath,
}));

// Dalları/kimlikleri koruyan plan; doğrusal 26 sahne yolunu kullanmaz.
app.post('/api/generate-clip-plan', createScenarioInputHandler({
  ...(env.SCENARIO_PLAN_EVIDENCE_DIR ? { archivePlanResponse: async value => {
    const dir = path.resolve(env.SCENARIO_PLAN_EVIDENCE_DIR);
    await fs.promises.mkdir(dir, { recursive: true });
    await fs.promises.writeFile(path.join(dir, `${value.input.planId}.json`),
      JSON.stringify(value, null, 2), { encoding: 'utf8', flag: 'wx' });
  } } : {}),
  capacity, reportMeasurement, ...(generationTimers ? { timers: generationTimers } : {}),
  clipPlan: true,
  generate: genAI ? (model, prompts, options) => generate(genAI, model, prompts, options) : null,
  modelName: (env.SCENARIO_INPUT_MODEL || 'gemini-3.5-flash').trim(),
  cardsPath: env.BEHAVIOR_CARDS_PATH || defaultCardsPath,
}));

// Ekip A/B/C deneyi: aynı Bearer/gövde/kapasite/timeout sınırları; tek kol = en fazla bir çağrı.
app.post('/api/compare-scenario', createScenarioInputHandler({
  comparison: true, capacity, reportMeasurement, timeoutMs: 120000, ...(generationTimers ? { timers: generationTimers } : {}),
  generate: genAI ? (model, prompts, options) => generate(genAI, model, prompts, options) : null,
  modelName: (env.SCENARIO_INPUT_MODEL || 'gemini-3.5-flash').trim(),
  cardsPath: env.BEHAVIOR_CARDS_PATH || defaultCardsPath,
}));

app.post('/api/generate-scenario', async (req, res) => {
  try {
    const {
      ageMonths = 24,
      childName = 'Deniz',
      riskProfile = 'ATİPİK',
      ontologyCodes = [req.body.ontologyCode || req.body.behaviorCode || 'D01'],
      materials = 'Kırmızı ahşap araba ve kayın bloklar',
      arm = req.body.arm || 'B',
      caseId = req.body.caseId || 'custom',
    } = req.body;
    const stimulusOnly = req.body.stimulusOnly === true;

    console.log(`[*] Senaryo isteği: ${ageMonths} Ay, ${childName}, ${ontologyCodes.join('+')}, ${riskProfile} (Kol ${arm})`);

    if (!hasApiKey || !genAI) {
      return res.status(400).json({ success: false, error: 'Gemini API anahtarı ayarlanmamış.' });
    }

    const variation = req.body.variation || Math.random().toString(36).slice(2, 8);
    const prompts = buildPrompts({ ageMonths, childName, ontologyCodes, riskProfile, materials, variation, arm, stimulusOnly });
    const models = ['gemini-3.5-flash', 'gemini-3.1-flash-lite', 'gemini-3.5-flash-lite', 'gemini-3.8-flash'];
    let lastErr;

    for (const m of models) {
      for (let attempt = 0; attempt < 2; attempt++) {
        try {
          console.log(`[*] Model deneniyor: ${m} (deneme ${attempt + 1})...`);
          const callStart = Date.now();
          const { raw, usage } = await generateOnce(genAI, m, prompts);
          const latencyApiMs = Date.now() - callStart;
          const errors = validate(raw, { stimulusOnly });
          if (errors.length) {
            lastErr = new Error(errors.join('; '));
            console.warn(`[!] ${m} doğrulama hatası:`, errors);
            continue;
          }
          const scenario = finalize(raw);
          scenario.scenes.forEach((sc) => {
            sc.veoPrompt = buildVeoPrompt(sc);
          });
          console.log(`[OK] Senaryo ${scenario.scenes.length} sahne ile başarıyla üretildi (${m})!`);
          const fsmCheck = validateFSMContinuity(scenario.scenes);
          const fsmMatchRate = fsmCheck.matchRate ?? 1.0;

          // null = ölçülemedi (gecikme eşiği olmayan kart veya gecikme değeri yok); eskiden hata yutulup true kalıyordu.
          let deltaTCompliant = null;
          let deltaT = null;
          try {
            // Çoklu ontolojide gecikme eşiği olan ilk kart esas alınır (eşikler yaş bandına göredir, kartlar arasında ortak).
            const contexts = ontologyCodes.map((code) => retriever.getSelectiveRuleContext({
              behaviorCode: code,
              ageMonths,
              riskProfile,
            }));
            const selective = contexts.find((c) => c.hasLatencyThreshold) || contexts[0];
            deltaT = { ...deltaTCompliance(scenario.scenes, selective), basisCard: selective.cardId };
            deltaTCompliant = deltaT.compliant;
          } catch (error) {
            console.warn('[deltaT] uyum hesaplanamadı:', error.message);
          }

          const benchmark = {
            latencyApiMs,
            promptTokens: usage?.promptTokens || 0,
            outputTokens: usage?.outputTokens || 0,
            fsmMatchRate,
            deltaTCompliant,
            deltaT,
            arm,
            caseId,
          };

          try {
            benchmarkService.recordBenchmarkEntry({
              arm,
              caseId,
              behaviorCode: ontologyCodes[0],
              ageMonths,
              riskProfile,
              modelVersion: m,
              promptTokens: usage?.promptTokens || 0,
              outputTokens: usage?.outputTokens || 0,
              latencyApiMs,
              fsmMatchRate,
              deltaTCompliant,
              schemaValid: true,
            });
          } catch (_) {}

          return res.json({
            success: true,
            model: m,
            arm,
            scenario,
            benchmark,
            metadata: { ageMonths, ontologyCodes, riskProfile, variation, stimulusOnly },
          });
        } catch (e) {
          console.warn(`[!] [${m}] hata:`, e.message);
          lastErr = e;
        }
      }
    }

    res.status(500).json({ success: false, error: lastErr?.message || 'Senaryo üretilemedi.' });
  } catch (error) {
    console.error('[!] API Hata:', error);
    res.status(500).json({ success: false, error: error.message || 'Sunucu hatası' });
  }
});

// 3. VİDEO ANALİZİ (MULTIMODAL GEMINI VISION)
// ==========================================
app.post('/api/analyze-video', upload.single('video'), async (req, res) => {
  try {
    if (!req.file) {
      return res.status(400).json({ success: false, error: 'Video dosyası bulunamadı.' });
    }

    console.log(`[*] Video analizi başlatıldı: ${req.file.originalname} (${(req.file.size / (1024 * 1024)).toFixed(2)} MB)`);

    if (!hasApiKey || !genAI) {
      return res.status(400).json({
        success: false,
        error: 'Gemini API anahtarı ayarlanmamış. Lütfen backend/.env dosyasını güncelleyin.',
      });
    }

    const prompt = `Sen ADOS-2 standartlarında çalışan bir çocuk nörogelişim video analiz uzmanısın.
Bu videodaki çocuğun davranışlarını incele:
1. İsme tepki (seslenildiğinde baş dönüyor mu, gecikme süresi kaç saniye?)
2. Göz teması ve sosyal gülümseme
3. Ortak dikkat (işaret edilen nesneye bakma)
4. Tekrarlayıcı veya atipik hareketler (tekerlek çevirme, el çırpma vb.)

Lütfen cevabını SADECE ve SADECE aşağıdaki JSON formatında ver (başka hiçbir metin veya markdown çiti ekleme):
{
  "summary": "Videonun genel klinik değerlendirme özeti.",
  "overallLevel": "green" | "yellow" | "red",
  "findings": [
    {
      "code": "ONT-01",
      "name": "İsme Tepki",
      "detected": true,
      "latencySec": 2.1,
      "evidenceTimeframe": "00:04 – 00:08",
      "level": "green" | "yellow" | "red",
      "explanation": "Detaylı klinik gözlem açıklaması."
    }
  ]
}`;

    const videoPart = {
      inlineData: {
        data: req.file.buffer.toString('base64'),
        mimeType: req.file.mimetype || 'video/mp4',
      },
    };

    const candidateModels = ['gemini-2.5-flash', 'gemini-2.0-flash', 'gemini-1.5-flash', 'gemini-3.5-flash', 'gemini-3.1-flash-lite'];
    let rawResponse = null;
    let lastError = null;

    for (const mName of candidateModels) {
      try {
        const model = genAI.getGenerativeModel({ model: mName });
        const result = await model.generateContent([prompt, videoPart]);
        rawResponse = result.response.text().trim();
        break;
      } catch (err) {
        console.warn(`[!] Video analizinde ${mName} gecici hata verdi:`, err.message);
        lastError = err;
      }
    }

    if (!rawResponse) {
      throw lastError || new Error('Tum video analiz modelleri gecici olarak mesgul.');
    }

    // JSON temizle ve parse et
    let parsedData;
    try {
      const jsonStr = rawResponse.replace(/```json/g, '').replace(/```/g, '').trim();
      parsedData = JSON.parse(jsonStr);
    } catch (e) {
      console.warn('[!] Analiz yanıtı geçerli JSON değil.');
      return res.status(502).json({
        success: false,
        error: 'Analiz yanıtı geçerli JSON değildi; sonuç üretilmedi.',
      });
    }

    res.json({
      success: true,
      data: parsedData,
    });
  } catch (error) {
    console.error('[!] Video analiz hatası:', error);
    res.status(500).json({
      success: false,
      error: error.message || 'Video analiz edilirken hata oluştu.',
    });
  }
});

app.use((error, req, res, next) => {
  if (error.type === 'entity.too.large') {
    return res.status(413).json({ success: false, error: 'İstek gövdesi boyut sınırını aşıyor.' });
  }
  if (error.type === 'entity.parse.failed') {
    return res.status(400).json({ success: false, error: 'İstek geçerli JSON olmalıdır.' });
  }
  next(error);
});
return app;
}

module.exports = { createApp };

// Modül testlerde yalnız uygulamayı oluşturur; dosya okumaz veya port açmaz.
if (require.main === module) {
dotenv.config({ path: path.join(__dirname, '.env') });
dotenv.config();
const app = createApp();
const port = process.env.PORT || 8000;
const deployment = process.env.BACKEND_MODE === 'deployment';
const os = require('os');
function getLocalIps() {
  const nets = os.networkInterfaces();
  const results = [];
  for (const name of Object.keys(nets)) {
    for (const net of nets[name]) {
      if (net.family === 'IPv4' && !net.internal && !net.address.startsWith('169.254')) {
        results.push({ name, ip: net.address });
      }
    }
  }
  return results;
}

const listenHost = (process.env.HOST || '0.0.0.0').trim() || '0.0.0.0';
const server = app.listen(port, listenHost, () => {
  const ips = getLocalIps();
  console.log('====================================================');
  console.log(`Backend Sunucusu Hazır: http://${listenHost === '0.0.0.0' ? 'localhost' : listenHost}:${port}`);
  
  console.log(`Android Emülatör: http://10.0.2.2:${port}`);
  if (listenHost === '0.0.0.0' && ips.length > 0) {
    ips.forEach((item) => {
      console.log(`Ağ Erişimi (${item.name}): http://${item.ip}:${port}`);
    });
  }
  console.log(`Çalışma modu: ${deployment ? 'deployment' : 'development'} (bind: ${listenHost})`);
  console.log('====================================================');
});
// Flutter'ın 6 dakikalık 350 MB video yükleme zaman aşımını karşılamak için 7 dk üst sınır.
server.requestTimeout = 7 * 60 * 1000;
server.headersTimeout = 65 * 1000;
for (const signal of ['SIGINT', 'SIGTERM']) process.once(signal, () => {
  server.close(() => {
    try { app.locals.videoProduction?.close(); } catch (_) { /* ignore */ }
  });
  try { app.locals.autonomousAnalysis?.shutdown?.(); } catch (_) { /* ignore */ }
  if (app.locals.pilotD01) {
    app.locals.pilotD01.shutdown().catch(() => { console.error('[pilot] shutdown_failed'); process.exitCode = 1; });
  }
});
}
