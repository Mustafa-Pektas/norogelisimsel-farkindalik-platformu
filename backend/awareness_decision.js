/**
 * WP5 — Davranış Birleştirme ve Açıklanabilir Farkındalık Karar Motoru.
 *
 * Proje tanım belgesindeki (PDF s. 1, 3-4) kuralları deterministik olarak uygular:
 *  - Her kart 4 standart durumdan birini taşır:
 *      observed       -> Davranış tespit edildi
 *      not_observed   -> Davranış tespit edilmedi
 *      uncertain      -> Sonuç belirsiz
 *      not_assessable -> Kamera açısı veya görüntü kalitesi nedeniyle değerlendirilemedi
 *  - Genel farkındalık göstergesi (klinik tanı DEĞİLDİR):
 *      green        -> Bu kısa videoda tanımlanan belirgin uyarı göstergeleri gözlenmedi
 *      yellow       -> Bazı davranışlar belirsiz veya izlem gerektiriyor
 *      red          -> Uzman değerlendirmesini düşünmeyi gerektiren önceden tanımlanmış davranış göstergesi gözlendi
 *      inconclusive -> Yeterli görsel/zamansal kanıt oluşmadığı için değerlendirilemedi
 */

const NON_DIAGNOSTIC_NOTICE =
  'Bu sonuç tıbbi veya klinik bir tanı değildir; "otizm vardır" ya da "otizm yoktur" anlamına gelmez. ' +
  'Yalnızca kısa video kaydındaki önceden tanımlanmış davranış göstergelerinin özetidir.';

const STATUS_META = {
  observed: {
    label: 'Davranış tespit edildi',
    level: 'green',
    detected: true,
  },
  not_observed: {
    label: 'Davranış tespit edilmedi',
    level: 'red',
    detected: false,
  },
  uncertain: {
    label: 'Sonuç belirsiz',
    level: 'yellow',
    detected: false,
  },
  not_assessable: {
    label: 'Yeterli gözlem koşulu oluşmadığı için değerlendirilemedi',
    level: 'inconclusive',
    detected: false,
  },
};

const OVERALL_META = {
  green: {
    title: 'Belirgin Uyarı Göstergesi Gözlenmedi',
    shortMessage: 'Bu kısa videoda değerlendirilebilen davranışlarda tanımlanan belirgin uyarı göstergeleri gözlenmedi.',
    guidance:
      'Gelişim takibinizi rutin çocuk sağlığı kontrolleriyle sürdürebilirsiniz. Kaygınız varsa bir çocuk sağlığı uzmanına danışmanız her zaman değerlidir.',
  },
  yellow: {
    title: 'Belirsiz veya İzlem Gerektiren Bulgular',
    shortMessage: 'Bazı davranışlar belirsiz kaldı veya düşük görünürlük nedeniyle tekrar izlem gerektiriyor.',
    guidance:
      'Çocuğun yüzünün ve etkileşimin net göründüğü farklı bir kısa kayıtla yeniden değerlendirme yapabilir, tereddüt durumunda çocuk sağlığı ve hastalıkları uzmanından görüş alabilirsiniz.',
  },
  red: {
    title: 'Uzman Değerlendirmesi Düşünülmeli',
    shortMessage: 'Önceden tanımlanmış gelişimsel uyarı göstergelerinden biri veya birkaçı bu kayıtta gözlendi.',
    guidance:
      'Bu bir tanı değildir; ancak bulguların uzman gözüyle değerlendirilmesi için Çocuk ve Ergen Psikiyatrisi, Çocuk Nörolojisi veya Gelişimsel Pediatri uzmanına başvurmanız önerilir.',
  },
  inconclusive: {
    title: 'Video Yeterince Değerlendirilemedi',
    shortMessage: 'Kamera açısı, yüz görünürlüğü veya ses koşulları nedeniyle güvenilir davranış değerlendirmesi yapılamadı.',
    guidance:
      'Çocuğun ve yetişkinin yüzünün karşıdan (açık-V düzeninde) net göründüğü, aydınlık ve sessiz bir ortamda yeni bir kayıt yüklemeyi deneyebilirsiniz.',
  },
};

function formatTimeSec(sec) {
  if (typeof sec !== 'number' || !Number.isFinite(sec) || sec < 0) return '00:00';
  const total = Math.floor(sec);
  const mm = String(Math.floor(total / 60)).padStart(2, '0');
  const ss = String(total % 60).padStart(2, '0');
  return `${mm}:${ss}`;
}

function formatTimeframe(startS, endS) {
  if (typeof startS !== 'number' || !Number.isFinite(startS)) return 'Zaman bilgisi yok';
  const safeEnd = typeof endS === 'number' && Number.isFinite(endS) && endS >= startS ? endS : startS + 5;
  return `${formatTimeSec(startS)} – ${formatTimeSec(safeEnd)}`;
}

/**
 * Ham video-analysis-1.0 çıktısını WP5 karar katmanından geçirir.
 */
function evaluateAwarenessDecision(analysisPayload) {
  if (!analysisPayload || typeof analysisPayload !== 'object') {
    throw new Error('Geçersiz analiz çıktısı.');
  }

  const scene = analysisPayload.scene || {};
  const rawFindings = Array.isArray(analysisPayload.findings) ? analysisPayload.findings : [];

  const counts = {
    observed: 0,
    not_observed: 0,
    uncertain: 0,
    not_assessable: 0,
  };

  const normalizedFindings = rawFindings.map((item) => {
    const status = Object.prototype.hasOwnProperty.call(STATUS_META, item.status)
      ? item.status
      : 'not_assessable';
    counts[status] += 1;
    const meta = STATUS_META[status];
    const startSeconds = typeof item.start_s === 'number' && Number.isFinite(item.start_s) ? item.start_s : null;
    const endSeconds = typeof item.end_s === 'number' && Number.isFinite(item.end_s) ? item.end_s : null;

    return {
      code: String(item.code || 'UNKNOWN'),
      name: String(item.name || item.code || 'Davranış'),
      status,
      statusLabel: meta.label,
      detected: meta.detected,
      level: meta.level,
      latencySec: typeof item.latency_s === 'number' && Number.isFinite(item.latency_s) ? item.latency_s : null,
      startSeconds,
      endSeconds,
      evidenceTimeframe: formatTimeframe(startSeconds, endSeconds),
      confidence: typeof item.confidence === 'number' && Number.isFinite(item.confidence) ? item.confidence : null,
      explanation: String(item.explanation || meta.label),
      metrics: item.metrics && typeof item.metrics === 'object' ? item.metrics : {},
    };
  });

  const decisionTrace = [];
  const assessableCount = counts.observed + counts.not_observed + counts.uncertain;
  const sceneFailed = scene.status === 'no_faces' || scene.status === 'ambiguous_roles';

  // Açıkça bildirilmiş alt sistem eksikliklerini (ses / nesne doğrulama) izle — eksik bileşenle sahte Yeşil verme
  const DEGRADED_STATUSES = new Set(['unavailable', 'error', 'failed', 'model_missing', 'model_not_cached', 'disabled']);
  const degradedSubsystems = [];
  if (analysisPayload.speech && typeof analysisPayload.speech === 'object' && DEGRADED_STATUSES.has(String(analysisPayload.speech.status || '').toLowerCase())) {
    degradedSubsystems.push('speech');
  }
  const objectCards = new Set(['D05', 'D08', 'D09', 'D10']);
  const observedFindings = normalizedFindings.filter((f) => f.status === 'observed');
  const observedObjectFindings = observedFindings.filter((f) => objectCards.has(f.code));
  const isFindingObjectVerified = (f) => {
    if (f.metrics?.object_in_hand_verified === true) return true;
    const ov = f.metrics?.object_verification;
    if (ov && typeof ov === 'object') {
      return ov.verified === true;
    }
    return ov === true;
  };
  const hasExplicitUnverifiedObject = observedObjectFindings.some(
    (f) =>
      f.metrics?.object_in_hand_verified === false ||
      f.metrics?.object_verification === false ||
      (f.metrics?.object_verification &&
        typeof f.metrics.object_verification === 'object' &&
        f.metrics.object_verification.verified === false),
  );
  const objectsDegraded = Boolean(
    analysisPayload.objects &&
      typeof analysisPayload.objects === 'object' &&
      DEGRADED_STATUSES.has(String(analysisPayload.objects.status || '').toLowerCase()),
  );
  const anyUnverifiedObjectOnDegraded =
    objectsDegraded && observedObjectFindings.some((f) => !isFindingObjectVerified(f));
  if (hasExplicitUnverifiedObject || anyUnverifiedObjectOnDegraded) {
    degradedSubsystems.push('objects');
  }

  let overallLevel;
  if (sceneFailed && assessableCount === 0) {
    overallLevel = 'inconclusive';
    decisionTrace.push(`Sahne kişi ayrımı tamamlanamadı (${scene.status || 'unknown'}).`);
  } else if (assessableCount === 0) {
    overallLevel = 'inconclusive';
    decisionTrace.push('Değerlendirilebilir davranış kanıtı bulunamadı (tüm kartlar değerlendirilemedi veya uyaran tespit edilmedi).');
  } else if (counts.not_observed > 0) {
    overallLevel = 'red';
    decisionTrace.push(`${counts.not_observed} davranış kartında geçerli pencerede beklenen tepki gözlenmedi.`);
  } else if (
    counts.uncertain > 0 ||
    counts.not_assessable > 0 ||
    scene.status === 'single_person_assumed_child' ||
    degradedSubsystems.length > 0
  ) {
    overallLevel = 'yellow';
    if (counts.uncertain > 0) decisionTrace.push(`${counts.uncertain} davranış kartı belirsiz sonuç verdi.`);
    if (counts.not_assessable > 0) decisionTrace.push(`${counts.not_assessable} davranış kartı yetersiz gözlem koşulu nedeniyle değerlendirilemedi.`);
    if (scene.status === 'single_person_assumed_child') decisionTrace.push('Sahnede tek kişi tespit edildiği için izlem uyarısı eklendi.');
    if (degradedSubsystems.length > 0) {
      decisionTrace.push(
        `Bazı analiz bileşenleri (${degradedSubsystems.join(', ')}) çalışamadığı için kapsam sınırlı kaldı; kesin Yeşil yerine izlem (Sarı) verildi.`,
      );
    }
  } else {
    overallLevel = 'green';
    decisionTrace.push(`Değerlendirilen ${counts.observed} davranış kartının tamamında beklenen tepki gözlendi.`);
  }

  const overallMeta = OVERALL_META[overallLevel];

  return {
    schemaVersion: 'wp5-awareness-1.0',
    overallLevel,
    overallTitle: overallMeta.title,
    overallMessage: overallMeta.shortMessage,
    guidance: overallMeta.guidance,
    nonDiagnosticNotice: NON_DIAGNOSTIC_NOTICE,
    counts,
    coverage: {
      evaluatedCount: normalizedFindings.length,
      assessableCount,
      observedCount: counts.observed,
      totalCatalogCards: 10,
      degradedSubsystems,
    },
    decisionTrace,
    findings: normalizedFindings,
    scene: {
      status: scene.status || 'unknown',
      roleReason: scene.role_reason || '',
      childId: scene.child_id ?? null,
      adultIds: Array.isArray(scene.adult_ids) ? scene.adult_ids : [],
      tracks: Array.isArray(scene.tracks) ? scene.tracks : [],
    },
    video: analysisPayload.video || null,
    timings: analysisPayload.timings_s || null,
  };
}

module.exports = {
  NON_DIAGNOSTIC_NOTICE,
  STATUS_META,
  OVERALL_META,
  formatTimeSec,
  formatTimeframe,
  evaluateAwarenessDecision,
};
