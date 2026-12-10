'use strict';
// HappyWan (fal) doğrudan deneme betiği — uygulama akışından bağımsız, tek klip.
//   node happywan_deneme.js                      → yalnız prompt + tahmini ücret (ağ yok, ücret yok)
//   node happywan_deneme.js --onay               → TEK ücretli istek gönderir, bekler, mp4'ü indirir
//   node happywan_deneme.js --devam <request_id> → önceki isteği takip eder (yeniden göndermez, ücret yok)
// Seçenekler: --image <png/jpg> (üretimde zorunlu)  --seconds 8  --resolution 480p|720p|1080p  --prompt-file <txt>
//             --out <klasör> (varsayılan: HAPPYWAN_OUT ortam değişkeni, yoksa <depo>/outputs/happywan — git dışı)
const fs = require('node:fs');
const path = require('node:path');
const dotenv = require('dotenv');

//   node happywan_deneme.js --extend <kaynak.mp4> [--onay] → uzatma (yalnız yeni parça döner; kaynak süresi de faturalanır)
const GEN_ENDPOINT = 'alibaba/happy-wan/image-to-video';
const EXT_ENDPOINT = 'alibaba/happy-wan/extend-video';

// Uzatma deneme senaryosu (D09, tipik): sözel yönerge, işaret yok, çocuk bloğu kutuya bırakır.
const DEFAULT_EXTEND_PROMPT = [
  'Continue the same continuous shot seamlessly from the last moment of the video, with the same static locked camera (no camera movement, no zoom, no pan), same room, same two people, same clothing, same lighting and the same mother\'s voice.',
  'At about second 2 the mother says in Turkish, in the same warm natural voice, the short sentence Blokları kutuya koy, once, with her hands resting in her lap and without pointing.',
  'About one second later the toddler picks up one block, moves it over the open wooden box and drops it inside, then looks at the box.',
  'The mother does not move closer or touch the child. Nobody else speaks.',
  'Quiet room ambience only, no music. No on-screen text, no subtitles, no captions, no logos, no watermark.',
].join(' ');

// mp4 'mvhd' kutusundan süre (sn) — ffprobe gerekmeden maliyet hesabı için.
function mp4Seconds(buf) {
  const i = buf.indexOf(Buffer.from('mvhd'));
  if (i < 0) throw Error('mp4 süresi okunamadı (mvhd yok)');
  // 'mvhd' + sürüm(1) + bayrak(3) + oluşturma/değişiklik zamanları + timescale + duration
  const v = buf[i + 4];
  return v === 1 ? Number(buf.readBigUInt64BE(i + 28)) / buf.readUInt32BE(i + 24)
    : buf.readUInt32BE(i + 20) / buf.readUInt32BE(i + 16);
}
const RATE_USD = { '480p': 0.05, '720p': 0.10, '1080p': 0.20 };  // fal model sayfası, indirimsiz (2026-12-10)

// D01 (isme tepki) deneme senaryosu: tek seslenme, çocuk ~1 sn sonra anneye döner. Klinik terim yok.
// Yazı basılmasını önlemek için isim tırnaksız ve iki nokta olmadan verilir (Flow deneyimi).
const DEFAULT_PROMPT = [
  'Static locked camera, the same room, the same two people and the same clothing as the first frame.',
  'Natural documentary realism, soft daylight, real-time motion.',
  'The toddler sits on the grey rug and calmly stacks the colored wooden blocks, looking down at the blocks; he does not touch the paper or the crayon.',
  'At about second 3 the mother on the right says in Turkish, in a warm natural voice, the single word Deniz, only once, and then stays quiet with a soft smile.',
  'About one second later the toddler lifts his head, turns to look at his mother and smiles, then goes back to the blocks.',
  'The mother does not point, wave, move closer or touch the child. Nobody else speaks.',
  'Quiet room ambience only, no music. No on-screen text, no subtitles, no captions, no logos, no watermark.',
  'Audio is the mother speaking the single Turkish word Deniz once, then quiet room sound.',
].join(' ');

function arg(name, fallback) {
  const i = process.argv.indexOf(name);
  return i >= 0 && process.argv[i + 1] && !process.argv[i + 1].startsWith('--') ? process.argv[i + 1] : fallback;
}
const has = name => process.argv.includes(name);

async function getJson(url, key) {
  const u = new URL(url);
  if (u.origin !== 'https://queue.fal.run') throw Error('beklenmeyen kuyruk adresi: ' + u.origin);
  const r = await fetch(u, { redirect: 'error', signal: AbortSignal.timeout(30000), headers: { Authorization: 'Key ' + key } });
  if (!r.ok) throw Error('kuyruk okunamadı: HTTP ' + r.status + ' ' + (await r.text()).slice(0, 300));
  return r.json();
}

async function download(url, file) {
  const u = new URL(url);
  if (u.protocol !== 'https:' || !(u.hostname === 'fal.media' || u.hostname.endsWith('.fal.media'))) throw Error('güvenilmeyen medya adresi: ' + u.hostname);
  const r = await fetch(u, { redirect: 'error', signal: AbortSignal.timeout(180000) });
  if (!r.ok) throw Error('indirme başarısız: HTTP ' + r.status);
  fs.writeFileSync(file, Buffer.from(await r.arrayBuffer()));
}

async function follow(key, record, recordPath, outDir) {
  const deadline = Date.now() + 20 * 60000;
  let last = '';
  while (Date.now() < deadline) {
    let st;
    try { st = await getJson(record.statusUrl, key); }
    catch (e) {   // durum okuması ücretsiz: geçici ağ hatasında bekleyip yeniden dene
      console.log(new Date().toISOString(), 'durum okunamadı, yeniden denenecek:', e.cause?.code || e.message);
      await new Promise(r => setTimeout(r, 10000)); continue;
    }
    if (st.status !== last) { console.log(new Date().toISOString(), 'durum:', st.status, st.queue_position ?? ''); last = st.status; }
    if (st.status === 'COMPLETED') {
      const res = await getJson(record.responseUrl, key);
      record.result = res; record.completedAt = new Date().toISOString();
      fs.writeFileSync(recordPath, JSON.stringify(record, null, 2));
      if (!res?.video?.url) throw Error('sonuçta video yok: ' + JSON.stringify(res).slice(0, 400));
      const file = path.join(outDir, `happywan_${record.requestId}.mp4`);
      await download(res.video.url, file);
      record.localFile = file; fs.writeFileSync(recordPath, JSON.stringify(record, null, 2));
      console.log('Video indirildi:', file, '| süre:', res.duration, 'sn');
      return;
    }
    await new Promise(r => setTimeout(r, 5000));
  }
  console.log('Süre doldu; iş fal tarafında sürebilir. Takip: node happywan_deneme.js --devam ' + record.requestId);
}

async function main() {
  const env = { ...dotenv.parse(fs.existsSync(path.join(__dirname, '.env')) ? fs.readFileSync(path.join(__dirname, '.env')) : ''), ...process.env };
  const outDir = path.resolve(arg('--out', env.HAPPYWAN_OUT || path.join(__dirname, '..', 'outputs', 'happywan')));
  fs.mkdirSync(outDir, { recursive: true });

  const resume = arg('--devam');
  if (resume) {
    if (!env.FAL_KEY) throw Error('FAL_KEY yok (backend/.env)');
    const recordPath = path.join(outDir, `istek_${resume}.json`);
    const record = JSON.parse(fs.readFileSync(recordPath, 'utf8'));
    return follow(env.FAL_KEY, record, recordPath, outDir);
  }

  const extendSrc = arg('--extend');
  const ENDPOINT = extendSrc ? EXT_ENDPOINT : GEN_ENDPOINT;
  const seconds = Number(arg('--seconds', '8'));
  const resolution = arg('--resolution', '480p');
  const promptFile = arg('--prompt-file');
  const prompt = promptFile ? fs.readFileSync(promptFile, 'utf8').trim() : (extendSrc ? DEFAULT_EXTEND_PROMPT : DEFAULT_PROMPT);
  if (!Number.isInteger(seconds) || seconds < 2 || seconds > 45) throw Error('--seconds 2–45 arası tam sayı olmalı');
  if (!RATE_USD[resolution]) throw Error('--resolution 480p/720p/1080p');
  if (/autis|atypical|delay|diagnos/i.test(prompt)) throw Error('promptta klinik terim var');

  let parameters, image = null, sourceSeconds = 0, inputInfo;
  if (extendSrc) {
    const src = path.resolve(extendSrc);
    const bytes = fs.readFileSync(src);
    sourceSeconds = mp4Seconds(bytes);
    if (sourceSeconds + seconds > 45.5) throw Error('kaynak + yeni parça 45 sn sınırını aşıyor');
    if (bytes.length > 50 * 1024 * 1024) throw Error('kaynak video 50 MB üstü');
    inputInfo = `Kaynak     : ${src} (${(bytes.length / 1024 / 1024).toFixed(1)} MB, ${sourceSeconds.toFixed(2)} sn — faturalanır)`;
    parameters = { prompt, video_url: `data:video/mp4;base64,${bytes.toString('base64')}`, duration: seconds,
      resolution, audio: true, enable_safety_checker: true };
    image = src;
  } else {
    const imageArg = arg('--image');
    if (!imageArg) throw Error('--image <başlangıç görseli png/jpg> gerekli');
    image = path.resolve(imageArg);
    const ext = path.extname(image).toLowerCase();
    const mime = ext === '.png' ? 'image/png' : ['.jpg', '.jpeg'].includes(ext) ? 'image/jpeg' : null;
    if (!mime) throw Error('görsel png/jpg olmalı');
    const bytes = fs.readFileSync(image);
    inputInfo = `Görsel    : ${image} (${(bytes.length / 1024).toFixed(0)} KB)`;
    parameters = { prompt, start_image_url: `data:${mime};base64,${bytes.toString('base64')}`, duration: seconds,
      resolution, audio: true, aspect_ratio: 'adaptive', enable_safety_checker: true };
  }

  const billed = seconds + sourceSeconds;
  const estimate = billed * RATE_USD[resolution];
  console.log('Model     :', ENDPOINT);
  console.log(inputInfo);
  console.log('Süre/çöz. :', seconds, 'sn yeni /', resolution, '| ses: açık | faturalanan:', billed.toFixed(2), 'sn');
  console.log('Tahmini ücret:', '$' + estimate.toFixed(2), '(indirimsiz; fal\'daki lansman indirimi varsa daha az)');
  console.log('Prompt    :', prompt);
  if (!has('--onay')) { console.log('\nGönderilmedi. Ücretli isteği göndermek için --onay ekleyin.'); return; }
  if (!env.FAL_KEY) throw Error('FAL_KEY yok (backend/.env)');
  // Yalnız bağlantı HİÇ kurulamadıysa (istek gitmedi) yeniden dene; bağlantı kurulduktan sonraki hatada asla.
  const PRE_CONNECT = new Set(['UND_ERR_CONNECT_TIMEOUT', 'ECONNREFUSED', 'ENOTFOUND', 'EAI_AGAIN', 'ENETUNREACH', 'EHOSTUNREACH']);
  let r;
  for (let attempt = 1; ; attempt++) {
    try {
      r = await fetch('https://queue.fal.run/' + ENDPOINT, { method: 'POST', redirect: 'error', signal: AbortSignal.timeout(180000),
        headers: { Authorization: 'Key ' + env.FAL_KEY, 'Content-Type': 'application/json', 'X-Fal-No-Retry': '1',
          'x-app-fal-disable-fallback': 'true' }, body: JSON.stringify(parameters) });
      break;
    } catch (e) {
      const code = e.cause?.code;
      if (!PRE_CONNECT.has(code) || attempt >= 3) throw e;
      console.log(new Date().toISOString(), `bağlantı kurulamadı (${code}); istek gitmedi, 15 sn sonra yeniden (${attempt}/3)`);
      await new Promise(res => setTimeout(res, 15000));
    }
  }
  const body = await r.text();
  if (!r.ok) throw Error('gönderim reddedildi: HTTP ' + r.status + ' ' + body.slice(0, 400));
  const q = JSON.parse(body);
  const record = { requestId: q.request_id, statusUrl: q.status_url, responseUrl: q.response_url, endpoint: ENDPOINT,
    submittedAt: new Date().toISOString(), input: image, mode: extendSrc ? 'extend' : 'generate', seconds,
    sourceSeconds, resolution, estimateUsd: estimate, prompt };
  const recordPath = path.join(outDir, `istek_${q.request_id}.json`);
  fs.writeFileSync(recordPath, JSON.stringify(record, null, 2));   // önce kayıt: bağlantı koparsa --devam ile sürer
  console.log('Gönderildi. İstek:', q.request_id, '| kayıt:', recordPath);
  await follow(env.FAL_KEY, record, recordPath, outDir);
}

main().catch(e => {
  console.error('HATA:', e.message, e.cause ? '| sebep: ' + (e.cause.code || e.cause.message) : '');
  console.error('Gönderim sırasında koptuysa önce fal istek listesini kontrol edin; körlemesine yeniden göndermeyin.');
  process.exitCode = 1;
});
