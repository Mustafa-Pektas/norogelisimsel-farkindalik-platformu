'use strict';
const fs = require('node:fs');
const { createHash, randomUUID } = require('node:crypto');

// Pure local gate: provider success is not video acceptance. Behavioral findings
// require timestamped observations; prompt text is never treated as evidence.
function inspectCandidate(project, quote, result, now = Date.now()) {
  const t = result.technical || {};
  const source = project.accepted;
  const checks = [];
  const add = (id, pass, message) => checks.push({ id, status: pass ? 'PASS' : 'FAIL', message });
  add('media', Boolean(result.mediaPath && result.hash), 'Video dosyası ve içerik kimliği bulunmalı.');
  if (!project.simulated) {
    let intact = false;
    try {
      intact = createHash('sha256').update(fs.readFileSync(result.mediaPath)).digest('hex') === result.hash;
    } catch (_) { /* Missing/unreadable files fail closed. */ }
    add('integrity', intact, 'İndirilen video dosyası değişmemiş olmalı.');
  }
  add('decode', t.decodable === true, 'Video hatasız çözülebilmeli.');
  add('format', [t.fps, t.width, t.height].every(x => Number.isFinite(x) && x > 0) &&
    Number.isInteger(t.audioChannels) && t.audioChannels >= 0, 'FPS, boyut ve ses bilgileri ölçülmüş olmalı.');
  const guidedPlan = quote.context?.guided?.plan;
  const activeCues = !Array.isArray(guidedPlan?.cues) ? [] : (
    Array.isArray(guidedPlan.segments) && guidedPlan.segments.length > 1 && !quote.context?.guided?.continuationOf
      ? guidedPlan.cues.filter(c => c.observeUntil <= guidedPlan.segments[0].endS)
      : guidedPlan.cues
  );
  if (activeCues.some(c => c.dialogue)) {
    add('audioTrack', t.audioChannels > 0, 'Planlanan sesli uyaran için videoda ses kanalı bulunmalı.');
    if (result.audioEvidence?.silent != null) {
      add('audibleCue', !result.audioEvidence.silent, 'Planlanan sesli uyaran için ses kaydı tamamen sessiz olmamalı.');
    }
  }
  const previous = source?.seconds || quote.context?.guided?.continuationOf?.seconds || 0;
  const expectedTotal = previous + quote.requestedSeconds;
  const frameTolerance = t.fps > 0 ? 1 / t.fps : 0;
  // Seamless crossfade consumes 0.16s + 1 frame (~0.20s); allow 0.25s normal provider jitter on top (0.50s total).
  const lowerTolerance = quote.context?.guided?.continuationOf ? Math.max(0.5, frameTolerance) : frameTolerance;
  add('duration', Number.isFinite(t.durationSeconds) && Number.isFinite(t.uniqueSeconds) &&
    t.durationSeconds >= t.uniqueSeconds && t.uniqueSeconds > previous &&
    (!quote.context?.guided || t.uniqueSeconds >= expectedTotal - lowerTolerance) &&
    t.uniqueSeconds <= expectedTotal + (quote.durationToleranceSeconds ?? 0.25),
  'Gerçek ek süre pozitif olmalı; geçmiş video ikinci kez sayılmamalı.');
  add('freeze', t.freezeChecked === true && t.freezeDetected !== true,
    'Donmuş kare veya donma kontrolü eksikliği kabul edilmez.');
  add('source', quote.type === 'generate' ? !source && !quote.sourceVersion :
    Boolean(source && source.id === quote.sourceVersion && source.hash === quote.sourceHash && source.inspectionId),
  'Extend, denetlenip kabul edilmiş son video sürümünü kullanmalı.');
  if (source?.technical) {
    add('formatContinuity', t.width === source.technical.width && t.height === source.technical.height &&
      Math.abs(t.fps - source.technical.fps) < 0.01 && t.audioChannels === source.technical.audioChannels,
    'Klip sınırında çözünürlük, kare hızı ve ses kanalları korunmalı.');
  }
  for (const [id, message] of [
    ['behavior', 'Hedef davranış videoda gerçekleşiyor mu?'],
    ['eventOrder', 'Olay sırası ve tamamlanan/eksik eylemler doğru mu?'],
    ['identity', 'Karakter, nesne konumları ve ortam tutarlı mı?'],
    ['audioResponse', 'Ses ile tepki arasındaki zaman ilişkisi doğru mu?'],
    ['repetition', 'Tekrar, yavaşlatma veya boş içerikle süre doldurma var mı?'],
    ...(source ? [['transition', 'Önceki videodan hareket ve ses kesintisiz devam ediyor mu?']] : []),
  ]) checks.push({ id, status: 'REVIEW_REQUIRED', message });
  return { id: randomUUID(), version: 1, operationId: quote.id, outputHash: result.hash || null,
    expectedAction: project.events.find(e => e.id === quote.eventId)?.action,
    behaviorTargets: guidedPlan?.contractVersion === 2 ? activeCues : [],
    audioEvidence: result.audioEvidence ?? null,
    observedSourceState: source?.observed || null,
    sourceHash: quote.sourceHash, sourceVersion: quote.sourceVersion, eventId: quote.eventId,
    checkedAt: now, simulated: project.simulated, technicalPassed: !checks.some(c => c.status === 'FAIL'),
    status: checks.some(c => c.status === 'FAIL') ? 'BLOCKED' : 'REVIEW_REQUIRED', checks };
}
module.exports = { inspectCandidate };
