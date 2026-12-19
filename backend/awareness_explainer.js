/**
 * WP5 — LLM Açıklama Katmanı (Yapılandırılmış AI Çıktısı -> Sade Türkçe Özet).
 *
 * PDF Kuralları:
 *  - LLM kendi başına klinik bulgu veya tanı üretemez.
 *  - "otizm vardır", "otizm yoktur", "teşhis", "tanı kondu" gibi ifadeler
 *    çıktı doğrulama filtresiyle reddedilir ve güvenli deterministik özete düşülür.
 *  - LLM erişilemezse veya API anahtarı yoksa deterministik Türkçe özet döner.
 */

// Türkçe karakterlerde JS ASCII `\b` sınır hatasına düşmemek için doğrudan Unicode uyumlu desen
const FORBIDDEN_DIAGNOSTIC_RE =
  /(otizm\s+vard[ıi]r|otizm\s+yoktur|otizmli|otistik|otizm\s+(?:teşhis|teshis|tan[ıi]|risk|belirti|şüphe|suphe|olas[ıi]l[ıi]|spektrum|bozuklu)|kesin\s+tan[ıi]|teşhis\s+kon|teshis\s+kon|tan[ıi]s[ıi]\s+kon)/i;

const ALLOWED_DISCLAIMER_CLAUSE_RE =
  /["“']?otizm\s+vard[ıi]r["”']?\s*(?:ya\s+da|veya)\s*["“']?otizm\s+yoktur["”']?\s*anlam[ıi]na\s+gelmez/gi;

function buildDeterministicSummary(decision) {
  const parts = [decision.overallMessage];

  if (Array.isArray(decision.findings) && decision.findings.length > 0) {
    const items = decision.findings.map((f) => {
      const timeNote = f.startSeconds !== null ? ` (${f.evidenceTimeframe})` : '';
      return `${f.code} ${f.name}${timeNote}: ${f.statusLabel}`;
    });
    parts.push(`İncelenen bulgular: ${items.join('; ')}.`);
  } else {
    parts.push('Bu kayıtta otomatik eşleştirilebilen bir davranış penceresi doğrulanamadı.');
  }

  parts.push(decision.guidance);
  parts.push(decision.nonDiagnosticNotice);
  return parts.join(' ');
}

function isSafeExplanation(text) {
  if (typeof text !== 'string') return false;
  const trimmed = text.trim();
  if (trimmed.length < 30 || trimmed.length > 1600) return false;
  const withoutNegatedDisclaimer = trimmed.replace(ALLOWED_DISCLAIMER_CLAUSE_RE, '');
  if (FORBIDDEN_DIAGNOSTIC_RE.test(withoutNegatedDisclaimer)) return false;
  return true;
}

async function generateAwarenessSummary(decision, { genAI = null, generateTextFn = null } = {}) {
  const fallback = buildDeterministicSummary(decision);
  if (!genAI && !generateTextFn) {
    return { summary: fallback, source: 'deterministic' };
  }

  const structured = {
    overallLevel: decision.overallLevel,
    overallTitle: decision.overallTitle,
    counts: decision.counts,
    decisionTrace: decision.decisionTrace,
    findings: (decision.findings || []).map((f) => ({
      code: f.code,
      name: f.name,
      status: f.status,
      statusLabel: f.statusLabel,
      evidenceTimeframe: f.evidenceTimeframe,
      latencySec: f.latencySec,
      explanation: f.explanation,
    })),
  };

  const prompt = [
    'Sen bir nörogelişimsel farkındalık simülasyon platformunun açıklama katmanısın.',
    'Görevin YALNIZCA aşağıdaki yapılandırılmış video analiz JSON çıktısını ebeveynin/kullanıcının anlayacağı sade, sakin ve dürüst bir Türkçe paragrafa dönüştürmektir.',
    'KESİN KURALLAR:',
    '- Asla yeni bulgu, yeni zaman damgası veya yeni davranış uydurma.',
    '- Belirsiz (uncertain) veya değerlendirilemedi (not_assessable) bulgularını kesinmiş gibi yazma; belirsizliğini koru.',
    '- Asla "otizm vardır", "otizm yoktur", "otizmli", "teşhis" veya "tanı" ifadelerini kullanma.',
    '- En fazla 4-5 cümle yaz ve bunun klinik bir tanı olmadığını belirt.',
    '',
    'ANALİZ JSON:',
    JSON.stringify(structured),
  ].join('\n');

  try {
    let rawText = '';
    if (typeof generateTextFn === 'function') {
      const out = await generateTextFn(prompt);
      rawText = typeof out === 'string' ? out : (out && out.text) || '';
    } else if (genAI) {
      const { generateText } = require('./gemini_text');
      rawText = await generateText(genAI, prompt, { timeoutMs: 12000 });
    }
    if (isSafeExplanation(rawText)) {
      return { summary: rawText.trim(), source: 'llm' };
    }
    return { summary: fallback, source: 'deterministic_safety_fallback' };
  } catch {
    return { summary: fallback, source: 'deterministic_error_fallback' };
  }
}

module.exports = {
  FORBIDDEN_DIAGNOSTIC_RE,
  buildDeterministicSummary,
  isSafeExplanation,
  generateAwarenessSummary,
};
