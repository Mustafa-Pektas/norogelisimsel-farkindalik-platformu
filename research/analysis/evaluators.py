"""D01, D02, D07, D08 ve D10 davranış kartı değerlendiricileri.

Tüm kartlar ortak 4 durumlu PDF sözleşmesini üretir:
  - observed       : Davranış tespit edildi
  - not_observed   : Davranış tespit edilmedi
  - uncertain      : Sonuç belirsiz
  - not_assessable : Kamera açısı veya görüntü kalitesi nedeniyle değerlendirilemedi

Düşük görünürlük ve belirsizlikte zorunlu karar verilmez.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import math
from pathlib import Path
from typing import Any, Optional

import cv2
import numpy as np

from .audio_events import SpeechStimulus
from .person_tracker import FaceObservation, PersonTrack, SceneTrackingResult


STATUS_OBSERVED = "observed"
STATUS_NOT_OBSERVED = "not_observed"
STATUS_UNCERTAIN = "uncertain"
STATUS_NOT_ASSESSABLE = "not_assessable"


@dataclass
class CardFinding:
    code: str
    name: str
    status: str  # observed | not_observed | uncertain | not_assessable
    start_s: Optional[float]
    end_s: Optional[float]
    latency_s: Optional[float] = None
    confidence: Optional[float] = None
    explanation: str = ""
    metrics: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "name": self.name,
            "status": self.status,
            "start_s": None if self.start_s is None else round(self.start_s, 2),
            "end_s": None if self.end_s is None else round(self.end_s, 2),
            "latency_s": None if self.latency_s is None else round(self.latency_s, 2),
            "confidence": None if self.confidence is None else round(self.confidence, 3),
            "explanation": self.explanation,
            "metrics": self.metrics,
        }


def _window_obs(track: Optional[PersonTrack], start_s: float, end_s: float) -> list[FaceObservation]:
    if track is None:
        return []
    return [o for o in track.observations if start_s <= o.time_s <= end_s]


def _geodesic_deg(r1: list[list[float]], r2: list[list[float]]) -> float:
    a = np.asarray(r1, dtype=np.float64)[:3, :3]
    b = np.asarray(r2, dtype=np.float64)[:3, :3]
    trace = float(np.trace(a.T @ b))
    cos_val = max(-1.0, min(1.0, (trace - 1.0) * 0.5))
    return math.degrees(math.acos(cos_val))


def _pose_delta_deg(baseline: FaceObservation, obs: FaceObservation) -> Optional[float]:
    if baseline.rotation_matrix is not None and obs.rotation_matrix is not None:
        return _geodesic_deg(baseline.rotation_matrix, obs.rotation_matrix)
    if baseline.yaw_deg is not None and obs.yaw_deg is not None:
        return abs(obs.yaw_deg - baseline.yaw_deg)
    return None


def evaluate_d01(
    tracking: SceneTrackingResult,
    stimuli: list[SpeechStimulus],
    *,
    window_s: float = 10.0,
    min_turn_deg: float = 14.0,
    min_hold_s: float = 0.35,
    min_coverage: float = 0.30,
) -> Optional[CardFinding]:
    """D01 — İsme tepki verme (kalıcılık penceresi ve görünürlük korumalı)."""
    d01_calls = [s for s in stimuli if s.card_id == "D01"]
    if not d01_calls:
        return None

    call = d01_calls[0]
    w_start = call.start_s
    w_end = min(tracking.duration_s, call.start_s + window_s)
    if tracking.child_track is None:
        return CardFinding(
            code="D01",
            name="İsme Tepki Verme",
            status=STATUS_NOT_ASSESSABLE,
            start_s=w_start,
            end_s=w_end,
            explanation=f"'{call.text}' seslenmesi tespit edildi ancak çocuk yüzü otomatik ayrıştırılamadı ({tracking.role_reason}).",
            metrics={"call_text": call.text, "call_start_s": round(call.start_s, 2)},
        )

    expected_samples = max(1.0, (w_end - w_start) * tracking.sample_fps)
    post_obs = _window_obs(tracking.child_track, call.start_s + 0.15, w_end)
    coverage = min(1.0, len(post_obs) / expected_samples)

    if len(post_obs) < 4 or coverage < min_coverage:
        return CardFinding(
            code="D01",
            name="İsme Tepki Verme",
            status=STATUS_NOT_ASSESSABLE,
            start_s=w_start,
            end_s=w_end,
            explanation=(
                f"'{call.text}' seslenmesinden sonraki gözlem penceresinde çocuk yüzü görünürlüğü "
                f"yetersiz (%{round(coverage * 100)}); davranış değerlendirilemedi."
            ),
            metrics={
                "call_text": call.text,
                "window_coverage": round(coverage, 3),
                "observed_samples": len(post_obs),
            },
        )

    # Çağrı öncesi bazal poz (çağrıdan önceki 2.0 sn veya penceredeki ilk gözlem)
    pre_obs = _window_obs(tracking.child_track, max(0.0, call.start_s - 2.0), call.start_s + 0.10)
    baseline = pre_obs[-1] if pre_obs else post_obs[0]

    # Kalıcılık penceresi: dönüş başladıktan sonra min_hold_s boyunca (veya ardışık >=2 örnekte)
    # açısal değişimin korunması aranır; tek karelik sıçrama elenir ama uzun dönüş kesilmez.
    run_start: Optional[FaceObservation] = None
    best_latency: Optional[float] = None
    best_hold = 0.0
    peak_delta = 0.0

    for obs in post_obs:
        delta = _pose_delta_deg(baseline, obs)
        if delta is None:
            continue
        peak_delta = max(peak_delta, delta)
        if delta >= min_turn_deg:
            if run_start is None:
                run_start = obs
            hold = obs.time_s - run_start.time_s
            if hold >= min_hold_s and best_latency is None:
                best_latency = max(0.0, run_start.time_s - call.start_s)
            if best_latency is not None:
                best_hold = max(best_hold, hold)
        else:
            if best_latency is not None:
                break
            run_start = None

    metrics = {
        "call_text": call.text,
        "call_start_s": round(call.start_s, 2),
        "window_coverage": round(coverage, 3),
        "peak_delta_deg": round(peak_delta, 1),
        "hold_s": round(best_hold, 2),
    }

    if best_latency is not None and best_latency <= 6.5:
        return CardFinding(
            code="D01",
            name="İsme Tepki Verme",
            status=STATUS_OBSERVED,
            start_s=w_start,
            end_s=min(w_end, call.start_s + best_latency + max(2.0, best_hold + 1.0)),
            latency_s=best_latency,
            confidence=min(0.95, 0.55 + 0.4 * coverage),
            explanation=(
                f"'{call.text}' seslenmesinden {best_latency:.2f} sn sonra baş yönelimi "
                f"gözlendi (en yüksek değişim {peak_delta:.1f}°, kalıcılık {best_hold:.2f} sn)."
            ),
            metrics=metrics,
        )

    # Sınırda / kısa süreli dönüş -> zorunlu karar verme, belirsiz bırak
    if peak_delta >= min_turn_deg * 0.75:
        return CardFinding(
            code="D01",
            name="İsme Tepki Verme",
            status=STATUS_UNCERTAIN,
            start_s=w_start,
            end_s=w_end,
            confidence=0.45,
            explanation=(
                f"'{call.text}' seslenmesinden sonra kısa veya kısmi baş hareketi "
                f"({peak_delta:.1f}°) gözlendi ancak kalıcılık eşiği doğrulanamadı."
            ),
            metrics=metrics,
        )

    return CardFinding(
        code="D01",
        name="İsme Tepki Verme",
        status=STATUS_NOT_OBSERVED,
        start_s=w_start,
        end_s=w_end,
        confidence=min(0.9, 0.5 + 0.4 * coverage),
        explanation=(
            f"'{call.text}' seslenmesini izleyen gözlem penceresinde belirgin baş yönelimi "
            f"tespit edilmedi (en yüksek değişim {peak_delta:.1f}°)."
        ),
        metrics=metrics,
    )


def evaluate_d02(
    tracking: SceneTrackingResult,
    stimuli: list[SpeechStimulus],
    *,
    window_s: float = 10.0,
    min_turn_deg: float = 12.0,
    min_hold_s: float = 0.35,
    min_coverage: float = 0.30,
) -> Optional[CardFinding]:
    """D02 — Yetişkinin işaret ettiği hedefe yönelme (ses uyaranı + baş yönelimi)."""
    d02_calls = [s for s in stimuli if s.card_id == "D02"]
    if not d02_calls:
        return None

    cue = d02_calls[0]
    w_start = cue.start_s
    w_end = min(tracking.duration_s, cue.start_s + window_s)
    if tracking.child_track is None:
        return CardFinding(
            code="D02",
            name="İşaret Edilen Hedefe Yönelme",
            status=STATUS_NOT_ASSESSABLE,
            start_s=w_start,
            end_s=w_end,
            explanation=f"'{cue.text}' dikkat çağrısı bulundu ancak çocuk yüzü ayrıştırılamadı.",
            metrics={"cue_text": cue.text},
        )

    expected = max(1.0, (w_end - w_start) * tracking.sample_fps)
    post_obs = _window_obs(tracking.child_track, cue.start_s + 0.15, w_end)
    coverage = min(1.0, len(post_obs) / expected)
    if len(post_obs) < 4 or coverage < min_coverage:
        return CardFinding(
            code="D02",
            name="İşaret Edilen Hedefe Yönelme",
            status=STATUS_NOT_ASSESSABLE,
            start_s=w_start,
            end_s=w_end,
            explanation=(
                f"'{cue.text}' uyaranından sonra çocuk yüzü görünürlüğü yetersiz "
                f"(%{round(coverage * 100)}); hedefe yönelme değerlendirilemedi."
            ),
            metrics={"cue_text": cue.text, "window_coverage": round(coverage, 3)},
        )

    pre_obs = _window_obs(tracking.child_track, max(0.0, cue.start_s - 1.8), cue.start_s + 0.10)
    baseline = pre_obs[-1] if pre_obs else post_obs[0]

    run_start: Optional[FaceObservation] = None
    best_latency: Optional[float] = None
    peak_delta = 0.0
    for obs in post_obs:
        delta = _pose_delta_deg(baseline, obs)
        if delta is None:
            continue
        peak_delta = max(peak_delta, delta)
        if delta >= min_turn_deg:
            if run_start is None:
                run_start = obs
            if obs.time_s - run_start.time_s >= min_hold_s and best_latency is None:
                best_latency = max(0.0, run_start.time_s - cue.start_s)
        else:
            if best_latency is not None:
                break
            run_start = None

    metrics = {
        "cue_text": cue.text,
        "cue_start_s": round(cue.start_s, 2),
        "window_coverage": round(coverage, 3),
        "peak_delta_deg": round(peak_delta, 1),
    }

    if best_latency is not None and best_latency <= 6.5:
        return CardFinding(
            code="D02",
            name="İşaret Edilen Hedefe Yönelme",
            status=STATUS_OBSERVED,
            start_s=w_start,
            end_s=min(w_end, cue.start_s + best_latency + 2.5),
            latency_s=best_latency,
            confidence=min(0.85, 0.5 + 0.35 * coverage),
            explanation=(
                f"'{cue.text}' uyaranından {best_latency:.2f} sn sonra çocuğun baş yönelimi "
                f"gözlendi ({peak_delta:.1f}°). Not: kesin hedef nesne doğrulaması bakış modeliyle desteklenmelidir."
            ),
            metrics=metrics,
        )

    if peak_delta >= min_turn_deg * 0.75:
        return CardFinding(
            code="D02",
            name="İşaret Edilen Hedefe Yönelme",
            status=STATUS_UNCERTAIN,
            start_s=w_start,
            end_s=w_end,
            confidence=0.45,
            explanation=f"'{cue.text}' uyaranı sonrası kısmi baş hareketi ({peak_delta:.1f}°) gözlendi; yönelme belirsiz.",
            metrics=metrics,
        )

    return CardFinding(
        code="D02",
        name="İşaret Edilen Hedefe Yönelme",
        status=STATUS_NOT_OBSERVED,
        start_s=w_start,
        end_s=w_end,
        confidence=min(0.85, 0.45 + 0.35 * coverage),
        explanation=f"'{cue.text}' uyaranı sonrasında belirgin baş yönelimi gözlenmedi ({peak_delta:.1f}°).",
        metrics=metrics,
    )


def evaluate_d07(
    tracking: SceneTrackingResult,
    *,
    adult_smile_threshold: float = 0.48,
    adult_delta_threshold: float = 0.14,
    child_smile_threshold: float = 0.34,
    child_soft_threshold: float = 0.22,
    response_window_s: float = 6.0,
) -> Optional[CardFinding]:
    """D07 — Gülümsemeye karşılık verme (MediaPipe blendshape + görünürlük koruması)."""
    if not tracking.adult_tracks or tracking.child_track is None:
        return None

    # Yetişkinlerde bazal üstü belirgin gülümseme epizodu ara
    best_episode: Optional[tuple[float, float, float, str]] = None  # (start_s, end_s, peak_smile, adult_id)
    for adult in tracking.adult_tracks:
        smiles = [o.smile_score for o in adult.observations if o.smile_score is not None]
        if len(smiles) < 8:
            continue
        baseline_smile = float(np.percentile(smiles, 35))
        thresh = max(adult_smile_threshold, baseline_smile + adult_delta_threshold)
        run_start: Optional[float] = None
        run_peak = 0.0
        for obs in adult.observations:
            sc = obs.smile_score
            if sc is not None and sc >= thresh:
                if run_start is None:
                    run_start = obs.time_s
                    run_peak = sc
                else:
                    run_peak = max(run_peak, sc)
            else:
                if run_start is not None:
                    dur = obs.time_s - run_start
                    if dur >= 0.45 and (best_episode is None or run_peak > best_episode[2]):
                        best_episode = (run_start, obs.time_s, run_peak, adult.person_id)
                    run_start = None
                    run_peak = 0.0

    if best_episode is None:
        return None

    ep_start, ep_end, adult_peak, adult_id = best_episode
    w_end = min(tracking.duration_s, ep_start + response_window_s)
    child_obs = _window_obs(tracking.child_track, ep_start, w_end)
    expected = max(1.0, (w_end - ep_start) * tracking.sample_fps)
    coverage = min(1.0, len(child_obs) / expected)

    if len(child_obs) < 4 or coverage < 0.35:
        return CardFinding(
            code="D07",
            name="Gülümsemeye Karşılık Verme",
            status=STATUS_NOT_ASSESSABLE,
            start_s=ep_start,
            end_s=w_end,
            explanation=(
                f"Yetişkinde gülümseme ({ep_start:.1f} sn) gözlendi ancak bu aralıkta çocuk yüzü "
                f"görünürlüğü yetersiz (%{round(coverage * 100)}); karşılık değerlendirilemedi."
            ),
            metrics={"adult_id": adult_id, "adult_peak_smile": round(adult_peak, 3), "child_coverage": round(coverage, 3)},
        )

    child_all_smiles = [o.smile_score for o in tracking.child_track.observations if o.smile_score is not None]
    child_baseline = float(np.percentile(child_all_smiles, 35)) if child_all_smiles else 0.0
    window_smiles = [(o.time_s, o.smile_score) for o in child_obs if o.smile_score is not None]
    if not window_smiles:
        return CardFinding(
            code="D07",
            name="Gülümsemeye Karşılık Verme",
            status=STATUS_NOT_ASSESSABLE,
            start_s=ep_start,
            end_s=w_end,
            explanation="Çocuk yüzünde gülümseme ifadesi ölçülemedi.",
            metrics={"adult_id": adult_id, "child_coverage": round(coverage, 3)},
        )

    peak_t, child_peak = max(window_smiles, key=lambda x: x[1])
    delta = child_peak - child_baseline
    metrics = {
        "adult_id": adult_id,
        "adult_peak_smile": round(adult_peak, 3),
        "child_baseline_smile": round(child_baseline, 3),
        "child_peak_smile": round(child_peak, 3),
        "child_smile_delta": round(delta, 3),
        "child_coverage": round(coverage, 3),
    }

    if child_peak >= child_smile_threshold and delta >= 0.10:
        return CardFinding(
            code="D07",
            name="Gülümsemeye Karşılık Verme",
            status=STATUS_OBSERVED,
            start_s=ep_start,
            end_s=w_end,
            latency_s=max(0.0, peak_t - ep_start),
            confidence=min(0.88, 0.5 + 0.35 * coverage),
            explanation=(
                f"Yetişkinin gülümsemesinden sonra çocukta karşılık gülümseme ifadesi "
                f"ölçüldü (tepe skor {child_peak:.2f}, bazal artış +{delta:.2f})."
            ),
            metrics=metrics,
        )

    if child_peak >= child_soft_threshold and delta >= 0.06:
        return CardFinding(
            code="D07",
            name="Gülümsemeye Karşılık Verme",
            status=STATUS_UNCERTAIN,
            start_s=ep_start,
            end_s=w_end,
            confidence=0.45,
            explanation=(
                f"Yetişkinin gülümsemesi sonrası çocukta hafif/sınırda gülümseme değişimi "
                f"({child_peak:.2f}) ölçüldü; kesin karşılık belirsiz bırakıldı."
            ),
            metrics=metrics,
        )

    return CardFinding(
        code="D07",
        name="Gülümsemeye Karşılık Verme",
        status=STATUS_NOT_OBSERVED,
        start_s=ep_start,
        end_s=w_end,
        confidence=min(0.85, 0.45 + 0.35 * coverage),
        explanation=(
            f"Yetişkinin gülümsemesini izleyen pencerede çocukta belirgin karşılık gülümseme "
            f"tespit edilmedi (tepe skor {child_peak:.2f})."
        ),
        metrics=metrics,
    )


def evaluate_d08(
    video_path: str | Path,
    tracking: SceneTrackingResult,
    stimuli: list[SpeechStimulus],
    *,
    window_s: float = 10.0,
) -> Optional[CardFinding]:
    """D08 — Jestsiz tek basamaklı sözel yönerge (ASR zamanı + orta bölge etkileşim enerjisi)."""
    d08_calls = [s for s in stimuli if s.card_id == "D08"]
    if not d08_calls:
        return None

    cmd = d08_calls[0]
    w_start = cmd.start_s
    w_end = min(tracking.duration_s, cmd.start_s + window_s)

    # Yetişkin ve çocuk arasındaki etkileşim alanında (alt-orta bölge) hareket değişimini ölç
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return CardFinding(
            code="D08",
            name="Sözel Yönergeyi Yerine Getirme",
            status=STATUS_NOT_ASSESSABLE,
            start_s=w_start,
            end_s=w_end,
            explanation="Video karesi okunamadığı için D08 penceresi değerlendirilemedi.",
            metrics={"instruction_text": cmd.text},
        )

    try:
        fps = tracking.fps
        start_f = max(0, int(round(w_start * fps)))
        end_f = max(start_f + 1, int(round(w_end * fps)))
        step = max(1, int(round(fps / 4.0)))
        prev_gray = None
        diffs: list[tuple[float, float]] = []

        cap.set(cv2.CAP_PROP_POS_FRAMES, start_f)
        for f_idx in range(start_f, end_f, step):
            cap.set(cv2.CAP_PROP_POS_FRAMES, f_idx)
            ok, frame = cap.read()
            if not ok:
                break
            h, w = frame.shape[:2]
            roi = frame[int(h * 0.42):int(h * 0.92), int(w * 0.15):int(w * 0.85)]
            gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY).astype(np.float32)
            if prev_gray is not None:
                diffs.append((f_idx / fps, float(np.mean(np.abs(gray - prev_gray)))))
            prev_gray = gray
    finally:
        cap.release()

    if len(diffs) < 4:
        return CardFinding(
            code="D08",
            name="Sözel Yönergeyi Yerine Getirme",
            status=STATUS_NOT_ASSESSABLE,
            start_s=w_start,
            end_s=w_end,
            explanation=f"'{cmd.text}' yönergesi bulundu ancak gözlem penceresi çok kısa.",
            metrics={"instruction_text": cmd.text},
        )

    peak_t, peak_motion = max(diffs, key=lambda x: x[1])
    mean_motion = float(np.mean([d for _, d in diffs]))
    metrics = {
        "instruction_text": cmd.text,
        "instruction_start_s": round(cmd.start_s, 2),
        "mean_interaction_motion": round(mean_motion, 2),
        "peak_interaction_motion": round(peak_motion, 2),
    }

    # Not: Yalnız hareket enerjisi nesnenin gerçekten teslim edilip edilmediğini kesin
    # kanıtlamaz; bu nedenle çok düşük harekette not_observed, belirgin harekette
    # ihtiyatlı olarak 'uncertain' (el/nesne aktarımı insan doğrulaması gerektirir) döndürür.
    if peak_motion < 1.8:
        return CardFinding(
            code="D08",
            name="Sözel Yönergeyi Yerine Getirme",
            status=STATUS_NOT_OBSERVED,
            start_s=w_start,
            end_s=w_end,
            confidence=0.65,
            explanation=(
                f"'{cmd.text}' yönergesinden sonra etkileşim alanında anlamlı motor tepki "
                f"gözlenmedi (tepe hareket {peak_motion:.2f})."
            ),
            metrics=metrics,
        )

    return CardFinding(
        code="D08",
        name="Sözel Yönergeyi Yerine Getirme",
        status=STATUS_UNCERTAIN,
        start_s=w_start,
        end_s=w_end,
        latency_s=max(0.0, peak_t - cmd.start_s),
        confidence=0.50,
        explanation=(
            f"'{cmd.text}' yönergesi ({cmd.start_s:.1f} sn) sonrasında masa/etkileşim alanında "
            f"hareket gözlendi (tepe {peak_motion:.2f}); nesne teslimi el-nesne takibiyle doğrulanmalıdır."
        ),
        metrics=metrics,
    )


def detect_white_paper_rois(
    frame_bgr: np.ndarray,
    exclude_face_boxes: Optional[list[tuple[float, float, float, float]]] = None,
    max_candidates: int = 2,
) -> list[tuple[int, int, int, int]]:
    """Karedeki beyaz kâğıt alanlarını (halı, renkli küp ve beyaz tişörtleri dışlayarak) bulur."""
    h, w = frame_bgr.shape[:2]
    y_offset = int(h * 0.48)
    lower = frame_bgr[y_offset:, :]
    hsv = cv2.cvtColor(lower, cv2.COLOR_BGR2HSV)
    mask = cv2.inRange(hsv, np.array([0, 0, 170]), np.array([180, 58, 255]))

    # Yüz kutularının hemen altındaki gövde/tişört bölgesini kâğıt maskesinden dışla
    for fb in exclude_face_boxes or []:
        fx1, fy1, fx2, fy2 = fb
        tx1 = max(0, int((fx1 - 0.05) * w))
        tx2 = min(w, int((fx2 + 0.05) * w))
        ty1 = max(0, int(fy2 * h) - y_offset)
        ty2 = min(h - y_offset, int((fy2 + 0.24) * h) - y_offset)
        if tx2 > tx1 and ty2 > ty1:
            mask[ty1:ty2, tx1:tx2] = 0

    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5))
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)

    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    min_area = h * w * 0.004
    max_area = h * w * 0.22
    scored: list[tuple[float, tuple[int, int, int, int]]] = []
    for cnt in contours:
        area = cv2.contourArea(cnt)
        if not (min_area <= area <= max_area):
            continue
        x, y, bw, bh = cv2.boundingRect(cnt)
        aspect = bw / max(1.0, float(bh))
        rectangularity = area / max(1.0, float(bw * bh))
        if 0.6 <= aspect <= 7.0 and bh >= 16 and rectangularity >= 0.45:
            pad_x = max(2, int(bw * 0.10))
            pad_y = max(2, int(bh * 0.10))
            if bw - 2 * pad_x >= 18 and bh - 2 * pad_y >= 10:
                box = (x + pad_x, y_offset + y + pad_y, bw - 2 * pad_x, bh - 2 * pad_y)
                scored.append((area, box))
    scored.sort(key=lambda item: item[0], reverse=True)
    return [box for _, box in scored[:max_candidates]]


def detect_white_paper_roi(
    frame_bgr: np.ndarray,
    exclude_face_boxes: Optional[list[tuple[float, float, float, float]]] = None,
) -> Optional[tuple[int, int, int, int]]:
    rois = detect_white_paper_rois(frame_bgr, exclude_face_boxes=exclude_face_boxes, max_candidates=1)
    return rois[0] if rois else None


def evaluate_d10(
    video_path: str | Path,
    tracking: SceneTrackingResult,
    *,
    sample_interval_s: float = 2.0,
) -> Optional[CardFinding]:
    """D10 — Kalemle kendiliğinden karalama yapma (tişört dışlamalı çoklu kâğıt adayı)."""
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return None

    face_boxes = [t.anchor_bbox for t in tracking.all_tracks]
    try:
        fps = tracking.fps
        total_frames = max(1, int(round(tracking.duration_s * fps)))
        paper_boxes: list[tuple[int, int, int, int]] = []
        first_frame = None
        for sec in (0.5, 1.5, 3.0, 5.0):
            f_idx = min(total_frames - 1, int(round(sec * fps)))
            cap.set(cv2.CAP_PROP_POS_FRAMES, f_idx)
            ok, frame = cap.read()
            if not ok:
                continue
            boxes = detect_white_paper_rois(frame, exclude_face_boxes=face_boxes, max_candidates=2)
            if boxes:
                paper_boxes = boxes
                first_frame = frame
                break

        if not paper_boxes or first_frame is None:
            return None

        # Her kâğıt adayı için başlangıç doluluğunu ölç
        candidates = []
        for box in paper_boxes:
            x, y, bw, bh = box
            base_patch = first_frame[y:y + bh, x:x + bw]
            base_hsv = cv2.cvtColor(base_patch, cv2.COLOR_BGR2HSV)
            base_ink = float(np.mean((base_hsv[:, :, 2] < 145) | (base_hsv[:, :, 1] > 70)))
            candidates.append({"box": box, "base_ink": base_ink, "series": []})

        valid_cands = [c for c in candidates if c["base_ink"] <= 0.30]
        if not valid_cands:
            first_c = candidates[0]
            return CardFinding(
                code="D10",
                name="Kalemle Karalama Yapma",
                status=STATUS_NOT_ASSESSABLE,
                start_s=0.0,
                end_s=min(tracking.duration_s, 10.0),
                explanation=(
                    f"Kâğıt bölgesi başlangıçta temiz doğrulanamadı (başlangıç doluluk %{round(first_c['base_ink'] * 100)}); "
                    "karalama başlangıcı güvenilir biçimde ölçülemedi."
                ),
                metrics={"paper_box_px": list(first_c["box"]), "baseline_ink_ratio": round(first_c["base_ink"], 3)},
            )

        step = max(1, int(round(sample_interval_s * fps)))
        for f_idx in range(0, total_frames, step):
            cap.set(cv2.CAP_PROP_POS_FRAMES, f_idx)
            ok, frame = cap.read()
            if not ok:
                break
            t_s = f_idx / fps
            for c in valid_cands:
                x, y, bw, bh = c["box"]
                patch = frame[y:y + bh, x:x + bw]
                hsv = cv2.cvtColor(patch, cv2.COLOR_BGR2HSV)
                ink_ratio = float(np.mean((hsv[:, :, 2] < 140) | (hsv[:, :, 1] > 75)))
                if ink_ratio <= 0.55:
                    c["series"].append((t_s, ink_ratio))
    finally:
        cap.release()

    # En güçlü kalıcı karalama artışını gösteren kâğıt adayını seç
    best_result = None
    for c in valid_cands:
        if len(c["series"]) < 4:
            continue
        onset_s: Optional[float] = None
        peak_delta = 0.0
        consec = 0
        for t_s, ratio in c["series"]:
            delta = ratio - c["base_ink"]
            peak_delta = max(peak_delta, delta)
            if delta >= 0.025:
                consec += 1
                if consec >= 2 and onset_s is None:
                    onset_s = max(0.0, t_s - sample_interval_s)
            else:
                consec = 0
        cand_tuple = (onset_s is not None, peak_delta, onset_s, c)
        if best_result is None or cand_tuple[:2] > best_result[:2]:
            best_result = cand_tuple

    if best_result is None:
        return None

    has_onset, peak_delta, onset_s, chosen = best_result
    metrics = {
        "paper_box_px": list(chosen["box"]),
        "baseline_ink_ratio": round(chosen["base_ink"], 3),
        "peak_ink_delta": round(peak_delta, 3),
    }

    if has_onset and onset_s is not None:
        return CardFinding(
            code="D10",
            name="Kalemle Karalama Yapma",
            status=STATUS_OBSERVED,
            start_s=onset_s,
            end_s=min(tracking.duration_s, onset_s + 8.0),
            confidence=0.72,
            explanation=(
                f"Beyaz kâğıt alanında {onset_s:.1f}. saniye civarında kalıcı çizim/karalama "
                f"izi artışı (+%{round(peak_delta * 100, 1)}) tespit edildi."
            ),
            metrics=metrics,
        )

    return CardFinding(
        code="D10",
        name="Kalemle Karalama Yapma",
        status=STATUS_UNCERTAIN,
        start_s=0.0,
        end_s=min(tracking.duration_s, 10.0),
        confidence=0.40,
        explanation=(
            "Kâğıt alanı tespit edildi ancak kalıcı karalama izi artışı eşik altında kaldı "
            f"(en yüksek fark +%{round(peak_delta * 100, 1)})."
        ),
        metrics=metrics,
    )
