'use strict';
// Parça kapısı ve ek yeri (uretim_hatti/toplu_uret.py'nin uygulama içi karşılığı).
// - speechGate: parça içindeki her Türkçe ifade tam beklenen sayıda mı, plana göre kayma ≤ 4 sn mi,
//   ardışık ifadeler arası ≥ 3 sn mi. HappyWan 12 Aralık'ta bir yönergeyi 11 sn erken ve iki kez söyledi;
//   kapı bu durumda zinciri durdurur, sonraki parçanın parası harcanmaz.
// - findSeamCut: sondaki donukluk ≥ 3 sn ise 2 sn'ye indirir; değilse son 5 sn'deki son durgun karede keser.
//   Sonraki parça tam bu kareden başlar, böylece ek yeri hareketli bir kareye denk gelmez.
const { execFile, spawn } = require('node:child_process');
const { promisify } = require('node:util');
const run = promisify(execFile);

const MAX_SHIFT_S = 4;
const MIN_SPACING_S = 3;
const TAIL_IGNORE_S = 0.3;       // ASR son 0,3 sn'de kelime uyduruyor
const STILL_DIFF = 0.5;          // tek kare: gri, 1/4 çözünürlükte ardışık kare ortalama mutlak farkı
const STILL_WINDOW_DIFF = 0.45;  // 1 sn pencere ortalaması (uretim_hatti/parca_birlestir.py DURGUN_HAREKET)
const SEARCH_S = 5;
const TAIL_TRIM_MIN_S = 3;
const TAIL_KEEP_S = 2;

const normalize = value => String(value).toLocaleLowerCase('tr').normalize('NFC').match(/[\p{L}\p{N}]+/gu)?.join(' ') || '';

// segmentCues: parça yerel saniyeleriyle (start) uyaranlar; offsetS: parçanın birleşik videodaki gerçek başlangıcı.
function speechGate(audioEvidence, segmentCues, { offsetS = 0, endS = Infinity } = {}) {
  const spoken = segmentCues.filter(c => c.dialogue);
  if (!spoken.length) return { passed: true, checked: false, reasons: [], measured: [] };
  if (audioEvidence?.status !== 'transcribed' || !Array.isArray(audioEvidence.cues)) {
    return { passed: false, checked: false, reasons: ['speech_gate_unavailable'], measured: [] };
  }
  const occurrencesFor = phrase => {
    const hit = audioEvidence.cues.find(c => normalize(c.expected) === normalize(phrase));
    return (hit?.occurrences || [])
      .filter(o => o.start >= offsetS - 0.5 && o.start < endS - TAIL_IGNORE_S)
      .map(o => ({ ...o, localStart: o.start - offsetS }))
      .sort((a, b) => a.start - b.start);
  };
  const reasons = [];
  const measured = [];
  const groups = new Map();
  for (const cue of spoken) {
    const key = normalize(cue.dialogue);
    if (!groups.has(key)) groups.set(key, { phrase: cue.dialogue, cues: [] });
    groups.get(key).cues.push(cue);
  }
  for (const { phrase, cues } of groups.values()) {
    const occ = occurrencesFor(phrase);
    const expected = cues.length;
    const entry = { phrase, expected, found: occ.length, plannedS: cues.map(c => c.start), measuredS: occ.map(o => +o.localStart.toFixed(2)) };
    measured.push(entry);
    if (occ.length !== expected) { reasons.push(`speech_count:${phrase}:${occ.length}/${expected}`); continue; }
    cues.forEach((cue, i) => {
      const shift = occ[i].localStart - cue.start;
      if (Math.abs(shift) > MAX_SHIFT_S) reasons.push(`speech_shift:${phrase}:${shift.toFixed(1)}`);
    });
  }
  const all = measured.flatMap(m => m.measuredS).sort((a, b) => a - b);
  for (let i = 1; i < all.length; i++) {
    if (all[i] - all[i - 1] < MIN_SPACING_S) reasons.push(`speech_spacing:${all[i - 1]}-${all[i]}`);
  }
  return { passed: reasons.length === 0, checked: true, reasons, measured };
}

async function probe(file, ffprobe) {
  const { stdout } = await run(ffprobe, ['-v', 'error', '-select_streams', 'v:0',
    '-show_entries', 'stream=duration,avg_frame_rate,width,height', '-of', 'json', file], { timeout: 15000, windowsHide: true });
  const v = JSON.parse(stdout).streams?.[0] || {};
  const [n, d = 1] = String(v.avg_frame_rate || '24/1').split('/').map(Number);
  return { duration: Number(v.duration), fps: n > 0 && d > 0 ? n / d : 24, width: v.width, height: v.height };
}

function grayFrames(file, startS, ffmpeg, width) {
  return new Promise((resolve, reject) => {
    const child = spawn(ffmpeg, ['-nostdin', '-v', 'error', '-ss', startS.toFixed(3), '-i', file,
      '-vf', `scale=${width}:-2:flags=neighbor,format=gray`, '-f', 'rawvideo', '-'], { windowsHide: true });
    const chunks = [];
    child.stdout.on('data', c => chunks.push(c));
    child.on('error', reject);
    child.on('close', code => (code === 0 ? resolve(Buffer.concat(chunks)) : reject(Error('seam_decode_failed'))));
  });
}

// Dönüş: { cutS, durationS, reason } — cutS === durationS ise kesme gerekmez.
// minCutS: bu saniyeden önce kesilmez (ör. son ölçülen konuşmanın bitişi + pay).
async function findSeamCut(file, { ffmpeg, ffprobe }, { minCutS = 0, windowS = 20 } = {}) {
  const info = await probe(file, ffprobe);
  if (!(info.duration > 1) || !(info.width > 0)) return { cutS: info.duration, durationS: info.duration, reason: 'unknown' };
  const width = Math.max(64, Math.round(info.width / 4 / 2) * 2);   // 1/4 çözünürlük (Python hattıyla aynı ölçek)
  const height = Math.round((info.height * width) / info.width / 2) * 2;
  const span = Math.min(info.duration, windowS);
  const startS = info.duration - span;
  const raw = await grayFrames(file, startS, ffmpeg, width);
  const size = width * height;
  const count = Math.floor(raw.length / size);
  if (count < 3) return { cutS: info.duration, durationS: info.duration, reason: 'too_short' };
  const diffs = [Infinity];
  for (let i = 1; i < count; i++) {
    let sum = 0;
    const a = i * size, b = (i - 1) * size;
    for (let k = 0; k < size; k++) sum += Math.abs(raw[a + k] - raw[b + k]);
    diffs.push(sum / size);
  }
  return chooseCut(diffs, span / count, startS, info.duration, { minCutS, fps: info.fps });
}

// Saf karar. diffs[i]: i. karenin bir öncekine göre ortalama mutlak farkı (gri, 1/4 çözünürlük).
// Sondaki donukluk 1 sn'lik pencerelerin ortalamasıyla ölçülür (tek kare gürültüsü yanıltmasın);
// ek yeri karesi tek kare farkıyla seçilir.
function chooseCut(diffs, frameS, startS, durationS, { minCutS = 0, fps } = {}) {
  const count = diffs.length;
  const timeOf = i => startS + (i + 1) * frameS;
  const w = Math.max(1, Math.round(fps || 1 / frameS));
  let stillSeconds = 0;
  for (let end = count; end - w >= 1; end -= w) {
    const slice = diffs.slice(end - w, end);
    if (slice.reduce((s, v) => s + v, 0) / w < STILL_WINDOW_DIFF) stillSeconds += 1; else break;
  }
  const clamp = cut => +Math.min(durationS, Math.max(cut, minCutS)).toFixed(3);
  if (stillSeconds >= TAIL_TRIM_MIN_S) {
    const tailStart = durationS - stillSeconds;
    return { cutS: clamp(tailStart + TAIL_KEEP_S), durationS, reason: 'tail_trim', tailS: stillSeconds };
  }
  if (diffs[count - 1] < STILL_DIFF) return { cutS: durationS, durationS, reason: 'last_frame_still' };
  const minIndex = Math.max(1, count - Math.round(SEARCH_S / frameS));
  for (let i = count - 1; i >= minIndex; i--) {
    if (diffs[i] < STILL_DIFF && timeOf(i) >= minCutS) return { cutS: clamp(timeOf(i)), durationS, reason: 'last_still_frame' };
  }
  return { cutS: durationS, durationS, reason: 'no_still_frame' };
}

async function trimVideo(source, destination, cutS, { ffmpeg }) {
  await run(ffmpeg, ['-nostdin', '-v', 'error', '-y', '-i', source, '-t', cutS.toFixed(3),
    '-c:v', 'libx264', '-crf', '18', '-preset', 'veryfast', '-c:a', 'aac', '-b:a', '128k', destination],
  { timeout: 180000, windowsHide: true });
  return destination;
}

module.exports = { speechGate, findSeamCut, chooseCut, trimVideo, STILL_DIFF, MAX_SHIFT_S, MIN_SPACING_S };
