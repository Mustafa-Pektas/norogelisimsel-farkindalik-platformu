"""
Seslenme bulma: aday → doğrulama (çoklu seslenme için).

Neden: tüm kayıt tek seferde whisper'a verildiğinde uzun, çoğu sessiz kayıtlarda çağrı SAYISI güvenilmez çıktı
(aynı 200 s videoda varsayılan ayarla 5/13/5 eşleşme; temperature=0 ile 47/47/47 ve "Deniz Deniz…" uydurma
döngüsü; 2026-11-22).

1) Aday (whisper'sız): 10 ms dilimlerde enerji (gürültü tabanı + ENERGY_DB) VE perde (70–600 Hz özilinti ≥ VOICING)
   birlikte sağlanan dilimler; MERGE_GAP_S'den kısa boşluklar birleştirilir; MIN_DUR_S–MAX_DUR_S arası parçalar aday.
   Perdesiz sesler (blok vurma, hışırtı, nefes) burada elenir.
2) Doğrulama: her aday ±PAD_S payla kesilip whisper'a AYRI AYRI verilir (temperature=0, VAD kapalı → kararlı);
   ismin normalleştirilmiş hali kelime olarak geçiyor, kelime olasılığı ≥ MIN_PROB ve segment avg_logprob ≥ −1 ise kabul.
3) Zaman: kabul edilen kelimenin aralığında perdeli konuşmanın ilk anı (call_onset.refine_call).
Eşikler mühendislik parametresidir.
"""
from typing import Callable, Dict, List, Optional

import numpy as np

from common.call_onset import CONFIG as ONSET_CFG, _voicing, refine_call

SR = 16000
FRAME_S = 0.010
ENERGY_DB = 10.0
VOICING = 0.45
MERGE_GAP_S = 0.25
MIN_DUR_S = 0.20
MAX_DUR_S = 8.0
PAD_S = 0.30
MIN_PROB = 0.80


def voiced_segments(pcm: np.ndarray, sr: int = SR) -> List[Dict]:
    """Perdeli konuşma parçaları: [{start_s, end_s}]."""
    x = np.asarray(pcm, dtype=np.float32)
    hop, win = int(sr * FRAME_S), int(sr * ONSET_CFG["win_s"])
    n = max(0, (len(x) - win) // hop + 1)
    if n == 0:
        return []
    starts = np.arange(n) * hop
    rms = np.array([np.sqrt(np.mean(x[s:s + win] ** 2)) + 1e-9 for s in starts])
    db = 20 * np.log10(rms)
    floor = float(np.percentile(db, 20))
    loud = db >= floor + ENERGY_DB
    ok = np.zeros(n, bool)
    for i in np.where(loud)[0]:                       # perde yalnız yeterince yüksek dilimlerde hesaplanır (hız)
        ok[i] = _voicing(x[starts[i]: starts[i] + win], sr, ONSET_CFG) >= VOICING
    segs, cur = [], None
    gap = int(round(MERGE_GAP_S / FRAME_S))
    for i in np.where(ok)[0]:
        if cur is not None and i - cur[1] <= gap:
            cur[1] = i
        else:
            if cur is not None:
                segs.append(cur)
            cur = [i, i]
    if cur is not None:
        segs.append(cur)
    out = []
    for a, b in segs:
        s, e = a * FRAME_S, b * FRAME_S + ONSET_CFG["win_s"]
        if MIN_DUR_S <= e - s <= MAX_DUR_S:
            out.append(dict(start_s=round(s, 3), end_s=round(e, 3)))
    return out


def spot_calls(pcm: np.ndarray, name: str, transcribe: Callable, normalize: Callable, sr: int = SR,
               candidates: Optional[List[Dict]] = None) -> Dict:
    """transcribe(clip_float32) → [(word, start, end, prob, avg_logprob)] (klip içi zamanlar).
    normalize: automatic_call.normalize (Türkçe İ/I, noktalama). Dönüş: çağrılar + aday sayıları."""
    target = normalize(name)
    cands = voiced_segments(pcm, sr) if candidates is None else candidates
    calls, rejected = [], []
    for c in cands:
        a = max(0.0, c["start_s"] - PAD_S)
        b = min(len(pcm) / sr, c["end_s"] + PAD_S)
        words = transcribe(np.asarray(pcm[int(a * sr): int(b * sr)], dtype=np.float32))
        hits = [w for w in words if normalize(w[0]) == target]
        if not hits:
            continue
        w = max(hits, key=lambda h: h[3])
        if w[3] < MIN_PROB or w[4] < -1.0:
            rejected.append(dict(aday=c, kelime=w[0], olasilik=round(w[3], 3), neden="dusuk_olasilik"))
            continue
        ws, we = a + w[1], a + w[2]
        ref = refine_call(pcm, sr, ws, we)
        start = ref["startS"] if ref["status"] == "refined" else ws
        end = max(ref["endS"] or we, start) if ref["status"] == "refined" else we
        calls.append(dict(startS=round(start, 3), endS=round(end, 3), asrStartS=round(ws, 3), probability=round(w[3], 3),
                          status="accepted", gate="aday_dogrulama", perde=ref["status"]))
    # Aynı çağrı iki adaydan gelmesin: 0,3 sn'den yakın başlangıçlar birleştirilir
    calls.sort(key=lambda d: d["startS"])
    merged = []
    for c in calls:
        if merged and c["startS"] - merged[-1]["startS"] < 0.3:
            continue
        merged.append(c)
    return dict(status="accepted" if merged else ("low_confidence" if rejected else "not_found"),
                startS=merged[0]["startS"] if merged else None, endS=merged[0]["endS"] if merged else None,
                calls=merged, acceptedCount=len(merged), matchCount=len(merged) + len(rejected),
                aday_sayisi=len(cands), reddedilen=rejected, name=name, language="tr")


def whisper_transcriber(model) -> Callable:
    """faster-whisper modelinden spot_calls için kararlı (temperature=0, VAD kapalı) kısa-klip yazıcı."""
    def run(clip):
        segs, _ = model.transcribe(clip, language="tr", word_timestamps=True, vad_filter=False,
                                   condition_on_previous_text=False, temperature=0.0)
        return [(w.word, float(w.start), float(w.end), float(w.probability), float(s.avg_logprob))
                for s in segs for w in (s.words or [])]
    return run
