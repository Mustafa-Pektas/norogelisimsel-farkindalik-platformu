"""
Seslenme başlangıcının sesten hassas ölçümü (whisper kelime aralığını düzeltir).

Whisper ismin yaklaşık yerini bulur ama kelime zamanları kabadır (0,2–0,4 sn kayabilir, öncesindeki nefesi
kelimeye katabilir). Burada whisper aralığının biraz öncesinden başlayarak 10 ms'lik dilimlerde:
  - enerji: dilim, kaydın gürültü tabanının en az `energy_db` dB üstünde mi,
  - perde (voicing): dilimde 70–600 Hz aralığında düzenli tekrar var mı (normalleştirilmiş özilinti ≥ `voicing`),
ikisi birden `min_run` ardışık dilimde sağlanan ilk an seslenme başlangıcı kabul edilir. Nefes ve hışırtı perdesiz
olduğu için elenir. Bitiş: aralık içindeki son perdeli dilim.
Eşikler mühendislik parametresidir; yalnız numpy kullanılır.
"""
from typing import Dict, Optional

import numpy as np

CONFIG = dict(frame_s=0.010, win_s=0.040, pre_s=0.40, post_s=0.25, energy_db=10.0, voicing=0.45,
              f0_min=70.0, f0_max=600.0, min_run=3)


def _frames(x: np.ndarray, sr: int, start: float, end: float, cfg: Dict):
    hop, win = int(sr * cfg["frame_s"]), int(sr * cfg["win_s"])
    a, b = max(0, int(start * sr)), min(len(x), int(end * sr))
    for s in range(a, max(a, b - win) + 1, hop):
        yield s / sr, x[s:s + win]


def _voicing(seg: np.ndarray, sr: int, cfg: Dict) -> float:
    seg = seg - seg.mean()
    e = float(np.dot(seg, seg))
    if e <= 1e-10:
        return 0.0
    lo, hi = int(sr / cfg["f0_max"]), int(sr / cfg["f0_min"])
    hi = min(hi, len(seg) - 1)
    if hi <= lo:
        return 0.0
    ac = np.correlate(seg, seg, mode="full")[len(seg) - 1:]
    # Normalleştirilmiş özilinti (kayma başına enerji düzeltmeli)
    lags = np.arange(lo, hi + 1)
    denom = np.sqrt(e * np.array([np.dot(seg[l:], seg[l:]) for l in lags]) + 1e-12)
    return float(np.max(ac[lo:hi + 1] / denom))


def refine_call(audio: np.ndarray, sr: int, asr_start: float, asr_end: float,
                config: Optional[Dict] = None) -> Dict:
    """whisper aralığını [asr_start, asr_end] perdeli konuşma başlangıç/bitişine göre düzeltir."""
    cfg = dict(CONFIG, **(config or {}))
    x = np.asarray(audio, dtype=np.float32)
    # Gürültü tabanı: tüm kaydın 10 ms enerjilerinin 20. yüzdeliği
    hop = int(sr * cfg["frame_s"])
    rms_all = np.array([np.sqrt(np.mean(x[i:i + hop] ** 2)) + 1e-9 for i in range(0, len(x) - hop, hop)])
    floor_db = float(np.percentile(20 * np.log10(rms_all), 20)) if len(rms_all) else -90.0
    t0 = max(0.0, asr_start - cfg["pre_s"])
    t1 = min(len(x) / sr, asr_end + cfg["post_s"])
    rows = []
    for t, seg in _frames(x, sr, t0, t1, cfg):
        db = 20 * np.log10(np.sqrt(np.mean(seg ** 2)) + 1e-9)
        v = _voicing(seg, sr, cfg)
        rows.append((t, db, v, db >= floor_db + cfg["energy_db"] and v >= cfg["voicing"]))
    onset = end = None
    run = 0
    for k, (t, _, _, ok) in enumerate(rows):
        run = run + 1 if ok else 0
        if run >= cfg["min_run"] and onset is None:
            onset = rows[k - cfg["min_run"] + 1][0]
    if onset is not None:
        voiced = [t for t, _, _, ok in rows if ok and t >= onset]
        end = (voiced[-1] + cfg["win_s"]) if voiced else None
    status = "refined" if onset is not None else "no_voiced_onset"
    return dict(status=status, startS=None if onset is None else round(onset, 3),
                endS=None if end is None else round(end, 3), asrStartS=asr_start, asrEndS=asr_end,
                noiseFloorDb=round(floor_db, 1), searchWindowS=[round(t0, 3), round(t1, 3)], config=cfg,
                trace=[(round(t, 3), round(db, 1), round(v, 2), ok) for t, db, v, ok in rows])
