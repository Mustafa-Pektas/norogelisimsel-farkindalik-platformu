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
import sys
from typing import Any, Optional

import cv2
import numpy as np

from .audio_events import SpeechStimulus
from .person_tracker import FaceObservation, PersonTrack, SceneTrackingResult
from .pose_tracker import (
    PoseTrackResult,
    detect_child_pointing_with_hand_model,
    extract_adult_window_poses,
    extract_adult_windows_poses_batch,
    extract_child_crop_window_poses,
    observe_pointing_hand,
)


# Celil'in saf NumPy/OpenCV kural motorlarına erişim (headpose_benchmark/common)
_HP_BENCH_DIR = str(Path(__file__).resolve().parents[2] / "headpose_benchmark")
if _HP_BENCH_DIR not in sys.path:
    sys.path.insert(0, _HP_BENCH_DIR)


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
    pose_tracks: Optional[PoseTrackResult] = None,
    window_s: float = 10.0,
    min_turn_deg: float = 12.0,
    min_hold_s: float = 0.35,
    min_coverage: float = 0.30,
) -> Optional[CardFinding]:
    """D02 — Yetişkinin işaret ettiği hedefe yönelme (ASR + Celil d02 işaret kolu + baş yönelimi)."""
    d02_calls = [s for s in stimuli if s.card_id == "D02"]

    # Celil common/d02.arm_signal + detect_pointing ile yetişkinin işaret kolunu ve yönünü bul
    pointing_det: Optional[dict[str, Any]] = None
    if pose_tracks is not None and pose_tracks.adults:
        try:
            from common import d02 as celil_d02
            pfps = pose_tracks.sample_fps
            for a_idx, adult_arr in enumerate(pose_tracks.adults):
                sigs = [celil_d02.arm_signal(k) for k in adult_arr]
                on_count = sum(1 for s in sigs if s["pointing"])
                det = celil_d02.detect_pointing(sigs, pfps)
                if det.get("status") == "tetik_bulundu" and on_count >= 2:
                    cand = dict(det, adult_index=a_idx, pointing_frames=on_count)
                    if pointing_det is None or on_count > pointing_det["pointing_frames"]:
                        pointing_det = cand
        except Exception:
            pointing_det = None

    if not d02_calls and pointing_det is None:
        return None

    cue = d02_calls[0] if d02_calls else None
    cue_text = cue.text if cue is not None else "Sessiz işaret"
    anchor_s = cue.start_s if cue is not None else float(pointing_det["trigger_s"])
    w_start = anchor_s
    # Yetişkin işareti "Bak" sesinden hemen sonra (≤ 6 sn) başlıyorsa pencereyi işarete kadar uzat
    if cue is not None and pointing_det is not None:
        trig = float(pointing_det["trigger_s"])
        if cue.start_s - 1.5 <= trig <= cue.start_s + 6.0:
            w_start = min(cue.start_s, trig)
            w_end = min(tracking.duration_s, max(cue.start_s, trig) + window_s)
        else:
            w_end = min(tracking.duration_s, cue.start_s + window_s)
    else:
        w_end = min(tracking.duration_s, anchor_s + window_s)

    pointing_metrics: dict[str, Any] = {}
    if pointing_det is not None:
        pointing_metrics = {
            "pointing_trigger_s": pointing_det.get("trigger_s"),
            "pointing_end_s": pointing_det.get("point_end_s"),
            "pointing_side": pointing_det.get("side"),
            "pointing_arm": pointing_det.get("arm"),
            "pointing_frames": pointing_det.get("pointing_frames"),
        }

    if tracking.child_track is None:
        return CardFinding(
            code="D02",
            name="İşaret Edilen Hedefe Yönelme",
            status=STATUS_NOT_ASSESSABLE,
            start_s=w_start,
            end_s=w_end,
            explanation=f"'{cue_text}' uyaranı bulundu ancak çocuk yüzü ayrıştırılamadı.",
            metrics={"cue_text": cue_text, **pointing_metrics},
        )

    expected = max(1.0, (w_end - w_start) * tracking.sample_fps)
    post_obs = _window_obs(tracking.child_track, w_start + 0.15, w_end)
    coverage = min(1.0, len(post_obs) / expected)
    if len(post_obs) < 4 or coverage < min_coverage:
        return CardFinding(
            code="D02",
            name="İşaret Edilen Hedefe Yönelme",
            status=STATUS_NOT_ASSESSABLE,
            start_s=w_start,
            end_s=w_end,
            explanation=(
                f"'{cue_text}' uyaranından sonra çocuk yüzü görünürlüğü yetersiz "
                f"(%{round(coverage * 100)}); hedefe yönelme değerlendirilemedi."
            ),
            metrics={"cue_text": cue_text, "window_coverage": round(coverage, 3), **pointing_metrics},
        )

    pre_obs = _window_obs(tracking.child_track, max(0.0, w_start - 1.8), w_start + 0.10)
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
                best_latency = max(0.0, run_start.time_s - w_start)
        else:
            if best_latency is not None:
                break
            run_start = None

    metrics = {
        "cue_text": cue_text,
        "cue_start_s": round(w_start, 2),
        "window_coverage": round(coverage, 3),
        "peak_delta_deg": round(peak_delta, 1),
        **pointing_metrics,
    }
    point_note = (
        f" (yetişkin işaret kolu: {pointing_det['side']}, {pointing_det['trigger_s']:.1f} sn)"
        if pointing_det is not None and pointing_det.get("side")
        else ""
    )

    if best_latency is not None and best_latency <= 7.5:
        return CardFinding(
            code="D02",
            name="İşaret Edilen Hedefe Yönelme",
            status=STATUS_OBSERVED,
            start_s=w_start,
            end_s=min(w_end, w_start + best_latency + 2.5),
            latency_s=best_latency,
            confidence=min(0.85, 0.5 + 0.35 * coverage),
            explanation=(
                f"'{cue_text}' uyaranından {best_latency:.2f} sn sonra çocuğun baş yönelimi "
                f"gözlendi ({peak_delta:.1f}°){point_note}. Not: kesin hedef nesne doğrulaması bakış modeliyle desteklenmelidir."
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
            explanation=f"'{cue_text}' uyaranı sonrası kısmi baş hareketi ({peak_delta:.1f}°) gözlendi{point_note}; yönelme belirsiz.",
            metrics=metrics,
        )

    return CardFinding(
        code="D02",
        name="İşaret Edilen Hedefe Yönelme",
        status=STATUS_NOT_OBSERVED,
        start_s=w_start,
        end_s=w_end,
        confidence=min(0.85, 0.45 + 0.35 * coverage),
        explanation=f"'{cue_text}' uyaranı sonrasında belirgin baş yönelimi gözlenmedi ({peak_delta:.1f}°){point_note}.",
        metrics=metrics,
    )


def evaluate_d03(
    tracking: SceneTrackingResult,
    pose_tracks: Optional[PoseTrackResult],
    stimuli: list[SpeechStimulus],
    *,
    video_path: Optional[str | Path] = None,
    hand_model_path: Optional[str | Path] = None,
    precomputed_hand_hits: Optional[list[dict[str, Any]]] = None,
) -> Optional[CardFinding]:
    """D03 — İstemek için işaret etme (Celil d03 düz-kol + Mustafa isaret.py 21-nokta parmak doğrulaması)."""
    if pose_tracks is None or not pose_tracks.has_child:
        return None

    from common import d03 as celil_d03, hands as celil_hands

    pfps = pose_tracks.sample_fps
    d08_wins = [(s.start_s - 0.5, s.start_s + 10.0) for s in stimuli if s.card_id == "D08"]

    # 1) Kaba süzgeç (Celil hands.arm_reach): düz, kalkık ve yatay/yukarı doğrultulu çocuk kolu
    #    (yere/oyuncağa aşağı uzanmayı dir_y <= 0.35 ile eler)
    flags: list[bool] = []
    sides: list[Optional[str]] = []
    for k in pose_tracks.child:
        hit_side = None
        for side in ("sol", "sag"):
            r = celil_hands.arm_reach(k, side)
            if r is not None and r["straight"] >= celil_d03.STRAIGHT_MIN and r["raise_"] >= 0.55 and r["dir"][1] <= 0.35:
                hit_side = side
                break
        flags.append(hit_side is not None)
        sides.append(hit_side)

    raw_runs = celil_d03._runs(flags, pfps, celil_d03.MIN_GESTURE_S, celil_d03.GAP_S)
    candidate_runs: list[tuple[int, int, str]] = []
    for a_i, b_i in raw_runs:
        t0, t1 = a_i / pfps, b_i / pfps
        if any(w0 <= t0 <= w1 or w0 <= t1 <= w1 for w0, w1 in d08_wins):
            continue
        side = sides[a_i] or "sol"
        candidate_runs.append((a_i, b_i, side))

    # 2) İnce doğrulama (Mustafa isaret.py observe_pointing_hand + MediaPipe HandLandmarker)
    confirmed: list[dict[str, Any]] = []
    if precomputed_hand_hits is not None:
        confirmed = list(precomputed_hand_hits)
    elif video_path is not None and hand_model_path is not None and Path(hand_model_path).is_file():
        confirmed = detect_child_pointing_with_hand_model(
            video_path, hand_model_path, pose_tracks, candidate_runs, min_hits_per_run=2
        )
    else:
        # Sentetik testler için COCO-133 içindeki 21 el noktasından doğrudan Mustafa kontrolü
        for a_i, b_i, side in candidate_runs:
            el_idx, wr_idx = (7, 9) if side == "sol" else (8, 10)
            base = 91 if side == "sol" else 112
            rh = []
            for idx in range(a_i, b_i + 1):
                k = pose_tracks.child[idx]
                if not np.all(np.isfinite(k[[el_idx, wr_idx]])):
                    continue
                obs = observe_pointing_hand(k[base : base + 21], k[wr_idx] - k[el_idx])
                if obs is not None:
                    obs["time_s"] = round(idx / pfps, 3)
                    rh.append(obs)
            if len(rh) >= 2:
                dirs = np.array([h_item["direction"] for h_item in rh], dtype=float)
                md = dirs.mean(axis=0)
                confirmed.append({
                    "start_s": rh[0]["time_s"],
                    "end_s": rh[-1]["time_s"],
                    "run_start_s": round(a_i / pfps, 3),
                    "run_end_s": round(b_i / pfps, 3),
                    "side": side,
                    "hits": len(rh),
                    "dir_x": round(float(md[0]), 3),
                    "dir_y": round(float(md[1]), 3),
                    "mean_index_extension": round(float(np.mean([h_item["index_extension"] for h_item in rh])), 3),
                })

    if not confirmed:
        return None

    best = max(confirmed, key=lambda c: c["hits"])
    ev_start = float(best["start_s"])
    ev_end = max(ev_start + 0.5, float(best["end_s"]))

    # Celil d03.contact_frames ile el aletleştirme (hand-leading) kontrolü
    hand_leading = False
    for adult_arr in pose_tracks.adults:
        cf = celil_d03.contact_frames(pose_tracks.child, adult_arr)
        for ca, cb in celil_d03._runs(cf, pfps, celil_d03.CONTACT_MIN_S, 0.25):
            ct0, ct1 = ca / pfps, cb / pfps
            if ev_start - 1.0 <= ct0 <= ev_end + 1.0 or ev_start - 1.0 <= ct1 <= ev_end + 1.0:
                hand_leading = True
                break

    # Çocuğun işaret çevresinde yetişkine doğru bakış/baş değişimi kontrolü (-1 sn .. +2 sn)
    gaze_coord = False
    if tracking.child_track is not None:
        win_obs = _window_obs(tracking.child_track, max(0.0, ev_start - 1.0), min(tracking.duration_s, ev_end + 2.0))
        if len(win_obs) >= 3:
            yaws = [o.yaw_deg for o in win_obs if o.yaw_deg is not None]
            if len(yaws) >= 3 and (max(yaws) - min(yaws)) >= 12.0:
                gaze_coord = True

    metrics = {
        "gesture_type": "isaret_parmagi",
        "pointing_side": best["side"],
        "index_finger_hits": best["hits"],
        "mean_index_extension": best["mean_index_extension"],
        "direction_xy": [best["dir_x"], best["dir_y"]],
        "gaze_shift_observed": gaze_coord,
        "hand_leading_warning": hand_leading,
        "request_context": "human_review_recommended",
    }

    if hand_leading:
        return CardFinding(
            code="D03",
            name="İstemek İçin İşaret Etme",
            status=STATUS_UNCERTAIN,
            start_s=ev_start,
            end_s=min(tracking.duration_s, ev_end + 1.5),
            confidence=0.50,
            explanation=(
                f"Çocukta {ev_start:.1f}–{ev_end:.1f} sn aralığında işaret jesti gözlendi ancak aynı anda "
                "yetişkin eliyle temas saptandı (el aletleştirme veya fiziksel yönlendirme açısından incelenmelidir)."
            ),
            metrics=metrics,
        )

    return CardFinding(
        code="D03",
        name="İstemek İçin İşaret Etme",
        status=STATUS_OBSERVED,
        start_s=ev_start,
        end_s=min(tracking.duration_s, ev_end + 1.5),
        confidence=min(0.85, 0.55 + 0.05 * min(6, best["hits"])),
        explanation=(
            f"Çocuğun {ev_start:.1f}–{ev_end:.1f} sn aralığında işaret parmağıyla uzak bir hedefe "
            f"işaret ettiği gözlendi ({best['hits']} kare doğrulama"
            + (", baş/bakış hareketi eşlik ediyor)." if gaze_coord else ").")
        ),
        metrics=metrics,
    )


def evaluate_d05(
    tracking: SceneTrackingResult,
    pose_tracks: Optional[PoseTrackResult],
    stimuli: list[SpeechStimulus],
    *,
    d03_finding: Optional[CardFinding] = None,
) -> Optional[CardFinding]:
    """D05 — Paylaşmak için elindeki nesneyi gösterme (Celil common/d05 yönelim + teslim ayrımı)."""
    if pose_tracks is None or not pose_tracks.has_child or not pose_tracks.adults:
        return None

    from common import d03 as celil_d03, d05 as celil_d05, d07 as celil_d07, hands as celil_hands

    pfps = pose_tracks.sample_fps
    excluded: list[tuple[float, float]] = [
        (s.start_s - 1.0, s.start_s + 10.5) for s in stimuli if s.card_id == "D08"
    ]
    if d03_finding is not None:
        excluded.append((d03_finding.start_s - 1.5, d03_finding.end_s + 1.5))

    best_event: Optional[dict[str, Any]] = None
    for a_idx, adult_arr in enumerate(pose_tracks.adults):
        toward_flags: list[bool] = []
        for c_k, a_k in zip(pose_tracks.child, adult_arr):
            ab = celil_d07.face_box(a_k)
            target = None if ab is None else np.array([(ab[0] + ab[2]) / 2.0, (ab[1] + ab[3]) / 2.0])
            ok = False
            for side in ("sol", "sag"):
                r = celil_hands.arm_reach(c_k, side)
                if r is None or r["raise_"] < 0.45:
                    continue
                if target is not None and r["straight"] >= celil_d05.STRAIGHT_MIN and (
                    celil_hands.angle_between(r["dir"], target - r["shoulder"]) <= celil_d05.TOWARD_DEG
                ):
                    ok = True
                    break
            toward_flags.append(ok)

        cf = celil_d03.contact_frames(pose_tracks.child, adult_arr)
        contact_runs = celil_d03._runs(cf, pfps, 0.30, 0.25)

        for a_i, b_i in celil_d03._runs(toward_flags, pfps, celil_d05.MIN_SHOW_S, 0.25):
            t0, t1 = a_i / pfps, b_i / pfps
            if any(w0 <= t0 <= w1 or w0 <= t1 <= w1 for w0, w1 in excluded):
                continue
            # Teslim/alma ayrımı (Celil d05): olay sonrası 2 sn içinde yetişkinle el teması varsa teslimdir, gösterme değil
            has_handover_contact = any(
                (t0 <= ca / pfps <= t1 + celil_d05.POST_S) or (t0 <= cb / pfps <= t1 + celil_d05.POST_S)
                for ca, cb in contact_runs
            )
            if has_handover_contact:
                continue
            dur = t1 - t0
            if best_event is None or dur > best_event["duration_s"]:
                best_event = {
                    "adult_index": a_idx,
                    "start_s": round(t0, 2),
                    "end_s": round(t1, 2),
                    "duration_s": round(dur, 2),
                }

    if best_event is None:
        return None

    ev_start = float(best_event["start_s"])
    ev_end = float(best_event["end_s"])
    metrics = {
        "adult_index": best_event["adult_index"],
        "duration_s": best_event["duration_s"],
        "handover_contact_excluded": True,
        "object_in_hand_verified": False,
    }
    return CardFinding(
        code="D05",
        name="Paylaşmak İçin Nesne Gösterme",
        status=STATUS_OBSERVED,
        start_s=ev_start,
        end_s=min(tracking.duration_s, ev_end + 1.5),
        confidence=0.68,
        explanation=(
            f"Çocuğun {ev_start:.1f}–{ev_end:.1f} sn aralığında kolunu yetişkine doğru uzatarak "
            "teslim etmeden nesne gösterme hareketi yaptığı gözlendi (eldeki nesne detayı insan doğrulamasıyla pekiştirilebilir)."
        ),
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


def _d06_hand_gap(
    k: Optional[np.ndarray],
    *,
    raised_min: float = 0.42,
    reach_max: float = 0.95,
    max_y_diff: float = 0.22,
) -> float:
    """Celil common/d06 el aralığı ölçümü + iki elin dikey hizalanma (y_diff) süzgeci.

    `y_diff <= max_y_diff` koşulu, bir eli çenede diğer eli masada dinlenme pozlarını
    (Elif 76–95 sn) eler; gerçek alkışta iki el göğüs hizasında aynı yükseklikte buluşur.
    """
    from common import d06 as celil_d06

    if k is None or not np.all(np.isfinite(k[[5, 6, 9, 10, 11, 12]])):
        return float("nan")
    s = celil_d06.body_scale(k)
    a, b = k[9], k[10]
    if s < 1e-3:
        return float("nan")
    hip_y = float((k[11][1] + k[12][1]) / 2.0)
    sh_y = float((k[5][1] + k[6][1]) / 2.0)
    torso = max(1e-3, hip_y - sh_y)
    raised = (hip_y - max(float(a[1]), float(b[1]))) / torso
    y_diff = abs(float(a[1]) - float(b[1])) / torso
    arm = celil_d06._arm_len(k) or 1.3 * s
    reach = float(np.linalg.norm((a + b) / 2.0 - (k[5] + k[6]) / 2.0) / max(arm, 1e-3))
    if raised < raised_min or reach > reach_max or y_diff > max_y_diff:
        return float("nan")
    return float(np.linalg.norm(a - b) / max(0.5 * s, 1e-3))


def _d06_detect_claps_series(
    gaps: list[float],
    fps: float,
    *,
    open_gap: float,
    close_gap: float,
    min_drop: float = 0.14,
    clap_win_s: float = 0.60,
    t_offset: float = 0.0,
) -> tuple[list[float], list[float]]:
    """12 Hz seri üzerinde 3-kare medyan sönümlemesi olmadan açık→kapalı çırpmaları bulur."""
    g = np.asarray(gaps, dtype=float)
    win = max(1, int(round(clap_win_s * fps)))
    claps: list[float] = []
    approaches: list[float] = []
    last_open_i: Optional[int] = None
    last_open_v: float = 0.0
    closed = False
    for i, v in enumerate(g):
        if not np.isfinite(v):
            continue
        if v >= open_gap:
            # En güncel açık kareyi tut; aynı penceredeki daha yüksek tepeyi koru
            if last_open_i is None or closed or (i - last_open_i) > win:
                last_open_v = float(v)
            else:
                last_open_v = max(last_open_v, float(v))
            last_open_i = i
            closed = False
        elif v <= close_gap and not closed and last_open_i is not None and (i - last_open_i) <= win:
            if (last_open_v - float(v)) >= min_drop:
                claps.append(round(t_offset + i / fps, 3))
                closed = True

    for i, v in enumerate(g):
        if np.isfinite(v) and v >= open_gap:
            seg = g[i : i + win + 1]
            seg = seg[np.isfinite(seg)]
            if len(seg) and (float(v) - float(seg.min())) >= max(0.25, min_drop) and float(seg.min()) > close_gap:
                approaches.append(round(t_offset + i / fps, 3))
    return claps, approaches


def _d06_group_bursts(claps: list[float], max_gap_s: float = 0.90) -> list[list[float]]:
    """Ritim süzgeci: gerçek alkışta ardışık çırpmalar ≤ 0,90 sn aralıklıdır."""
    out: list[list[float]] = []
    for t in claps:
        if out and (t - out[-1][-1]) <= max_gap_s:
            out[-1].append(t)
        else:
            out.append([t])
    return out


def _d06_find_candidate_adult_windows(
    pose_tracks: PoseTrackResult,
    *,
    raised_min: float = 0.42,
    max_y_diff: float = 0.22,
    min_coarse_peak_raised: float = 0.48,
) -> list[tuple[float, float, int, float]]:
    """Kaba 6 FPS iskeletten yetişkinin iki elini simetrik ve göğüs hizasına kaldırdığı aday pencereleri çıkarır."""
    pfps = pose_tracks.sample_fps
    gap_f = max(1, int(round(0.6 * pfps)))
    cands: list[tuple[float, float, int, float]] = []

    def _window_peak_raised(arr: np.ndarray, i0: int, i1: int) -> float:
        best_r = -1.0
        for k in arr[i0 : i1 + 1]:
            if np.all(np.isfinite(k[[5, 6, 9, 10, 11, 12]])):
                hip_y = float((k[11][1] + k[12][1]) / 2.0)
                sh_y = float((k[5][1] + k[6][1]) / 2.0)
                torso = max(1e-3, hip_y - sh_y)
                r = (hip_y - max(float(k[9][1]), float(k[10][1]))) / torso
                if r > best_r:
                    best_r = r
        return best_r

    for a_idx, arr in enumerate(pose_tracks.adults):
        gaps = [_d06_hand_gap(k, raised_min=raised_min, max_y_diff=max_y_diff) for k in arr]
        cur_s: Optional[int] = None
        last: Optional[int] = None
        for i, g in enumerate(gaps):
            if np.isfinite(g):
                if cur_s is None:
                    cur_s = i
                elif last is not None and i - last > gap_f:
                    seg = [x for x in gaps[cur_s : last + 1] if np.isfinite(x)]
                    if (
                        (last - cur_s + 1) / pfps >= 0.45
                        and seg
                        and max(seg) >= 0.35
                        and _window_peak_raised(arr, cur_s, last) >= min_coarse_peak_raised
                    ):
                        cands.append((
                            max(0.0, cur_s / pfps - 0.5),
                            last / pfps + 0.5,
                            a_idx,
                            pose_tracks.adult_anchors_x[a_idx],
                        ))
                    cur_s = i
                last = i
        if cur_s is not None and last is not None:
            seg = [x for x in gaps[cur_s : last + 1] if np.isfinite(x)]
            if (
                (last - cur_s + 1) / pfps >= 0.45
                and seg
                and max(seg) >= 0.35
                and _window_peak_raised(arr, cur_s, last) >= min_coarse_peak_raised
            ):
                cands.append((
                    max(0.0, cur_s / pfps - 0.5),
                    last / pfps + 0.5,
                    a_idx,
                    pose_tracks.adult_anchors_x[a_idx],
                ))
    return cands


def _d06_burst_has_real_opening(
    gaps: list[float],
    fps: float,
    t_offset: float,
    m0: float,
    m1: float,
    *,
    frames: Optional[np.ndarray] = None,
    min_median_gap: float = 0.26,
    min_open_frac: float = 0.25,
    min_peak_raised: float = 0.53,
) -> bool:
    """Tek karelik anahtar-nokta sıçramalarını ve masa hizasında nesne tutmayı gerçek alkıştan ayırır."""
    i0 = max(0, int(round((m0 - 0.3 - t_offset) * fps)))
    i1 = min(len(gaps), int(round((m1 + 0.3 - t_offset) * fps)) + 1)
    seg = [g for g in gaps[i0:i1] if np.isfinite(g)]
    if len(seg) < 4:
        return False
    med = float(np.median(seg))
    open_frac = sum(1 for g in seg if g >= 0.35) / len(seg)
    if not (med >= min_median_gap and open_frac >= min_open_frac):
        return False
    if frames is not None and len(frames) > i0:
        raised_vals = []
        for k in frames[i0:i1]:
            if np.all(np.isfinite(k[[5, 6, 9, 10, 11, 12]])):
                hip_y = float((k[11][1] + k[12][1]) / 2.0)
                sh_y = float((k[5][1] + k[6][1]) / 2.0)
                torso = max(1e-3, hip_y - sh_y)
                raised_vals.append((hip_y - max(float(k[9][1]), float(k[10][1]))) / torso)
        if raised_vals and max(raised_vals) < min_peak_raised:
            return False
    return True


def evaluate_d06(
    tracking: SceneTrackingResult,
    pose_tracks: Optional[PoseTrackResult],
    *,
    video_path: Optional[str | Path] = None,
    pose_model_path: Optional[str | Path] = None,
    speech_words: Optional[list[dict[str, Any]]] = None,
    window_s: float = 10.0,
) -> Optional[CardFinding]:
    """D06 — Basit motor hareketi taklit etme (el çırpma; kaba-ince 12 Hz + odak kırpımlı Celil D06 motoru)."""
    if pose_tracks is None or not pose_tracks.has_child or not pose_tracks.adults:
        return None

    from common import d06 as celil_d06

    use_refine = (
        video_path is not None
        and pose_model_path is not None
        and Path(pose_model_path).is_file()
        and tracking.child_track is not None
    )

    best_model: Optional[dict[str, Any]] = None

    if use_refine:
        cb = tracking.child_track.anchor_bbox
        child_xy = (0.5 * (cb[0] + cb[2]), 0.5 * (cb[1] + cb[3]))
        cands = _d06_find_candidate_adult_windows(pose_tracks)
        batch_windows = [(t0, min(tracking.duration_s, t1), ax) for t0, t1, _, ax in cands]
        batch_results = extract_adult_windows_poses_batch(
            video_path,
            pose_model_path,
            batch_windows,
            child_anchor_xy=child_xy,
            target_fps=12.0,
        )
        for (_, _, a_idx, _), (t_off, afps, a_arr) in zip(cands, batch_results):
            if len(a_arr) < 4:
                continue
            a_gaps = [_d06_hand_gap(k, raised_min=0.42, max_y_diff=0.22) for k in a_arr]
            a_claps, _ = _d06_detect_claps_series(
                a_gaps, afps, open_gap=0.42, close_gap=0.31, min_drop=0.14, t_offset=t_off
            )
            bursts = [
                b for b in _d06_group_bursts(a_claps, max_gap_s=0.90)
                if len(b) >= 2 and _d06_burst_has_real_opening(a_gaps, afps, t_off, b[0], b[-1], frames=a_arr)
            ]
            for b in bursts:
                if best_model is None or len(b) > best_model["adult_claps"]:
                    best_model = {
                        "adult_idx": a_idx,
                        "m0": b[0],
                        "m1": b[-1],
                        "adult_claps": len(b),
                        "adult_clap_times": b,
                    }
    else:
        # Doğrudan sentetik veya yüksek FPS iskelet serisi (birim testleri)
        pfps = pose_tracks.sample_fps
        for a_idx, a_arr in enumerate(pose_tracks.adults):
            a_gaps = [_d06_hand_gap(k, raised_min=0.42, max_y_diff=0.22) for k in a_arr]
            a_claps, _ = _d06_detect_claps_series(
                a_gaps, pfps, open_gap=0.42, close_gap=0.31, min_drop=0.14, t_offset=0.0
            )
            bursts = [
                b for b in _d06_group_bursts(a_claps, max_gap_s=0.90)
                if len(b) >= 2 and _d06_burst_has_real_opening(a_gaps, pfps, 0.0, b[0], b[-1], frames=a_arr)
            ]
            for b in bursts:
                if best_model is None or len(b) > best_model["adult_claps"]:
                    best_model = {
                        "adult_idx": a_idx,
                        "m0": b[0],
                        "m1": b[-1],
                        "adult_claps": len(b),
                        "adult_clap_times": b,
                    }

    if best_model is None:
        return None

    m0 = float(best_model["m0"])
    m1 = float(best_model["m1"])
    a_idx = int(best_model["adult_idx"])
    c_start = max(0.0, m0 - 2.5)
    w_end = min(tracking.duration_s, m1 + window_s)

    if use_refine and tracking.child_track is not None:
        c_off, cfps, c_arr = extract_child_crop_window_poses(
            video_path,
            pose_model_path,
            tracking.child_track.anchor_bbox,
            c_start,
            w_end,
            target_fps=12.0,
        )
    else:
        c_off, cfps, c_arr = 0.0, pose_tracks.sample_fps, pose_tracks.child

    c_gaps = [_d06_hand_gap(k, raised_min=0.55, max_y_diff=0.25) for k in c_arr]
    # Ön-yüz (avuç teması 0,35–0,75; açılma ≥ 1,10) veya yan-profil (0,42 → 0,31) çocuk çırpması
    c_front, app_front = _d06_detect_claps_series(
        c_gaps, cfps, open_gap=1.10, close_gap=0.75, min_drop=0.45, t_offset=c_off
    )
    c_side, app_side = _d06_detect_claps_series(
        c_gaps, cfps, open_gap=0.42, close_gap=0.31, min_drop=0.14, t_offset=c_off
    )
    all_c_claps = sorted(set(c_front) | set(c_side))
    all_c_approaches = sorted(set(app_front) | set(app_side))

    # Geçerlilik kontrolleri (Celil common/d06 kuralları)
    notes: list[str] = []
    validity = "gecerli"

    pre_claps = [t for t in all_c_claps if c_start <= t < m0 - 0.2]
    pre_bursts = [b for b in _d06_group_bursts(pre_claps, max_gap_s=celil_d06.BURST_GAP_S) if len(b) >= 2]
    if pre_bursts:
        validity = "gecersiz"
        notes.append("Çocuk model sunumundan önce zaten el çırpıyor.")

    after = [t for t in all_c_claps if m1 < t <= w_end]
    # Fiziksel yardım kontrolü (yetişkin bileği çocuğun ellerine < HELP_DIST)
    adult_coarse = pose_tracks.adults[a_idx]
    coarse_fps = pose_tracks.sample_fps
    for t in after:
        ci = min(len(adult_coarse) - 1, max(0, int(round(t * coarse_fps))))
        child_i = min(len(c_arr) - 1, max(0, int(round((t - c_off) * cfps))))
        if len(c_arr) > 0:
            hd = celil_d06.adult_to_child_hands(adult_coarse[ci], c_arr[child_i])
            if np.isfinite(hd) and hd < celil_d06.HELP_DIST:
                validity = "gecersiz"
                notes.append("Çocuğun çırpması sırasında yetişkinin eli çocuğun ellerine çok yakın (fiziksel yardım olabilir).")
                break

    # Sözel davet kontrolü ("alkış", "çırp")
    verbal_cues = []
    for w_item in speech_words or []:
        norm = str(w_item.get("norm", "")).lower()
        ws = float(w_item.get("start_s", -999.0))
        if any(k in norm for k in ("alkış", "alkis", "çırp", "cirp")) and (m0 - celil_d06.VERBAL_LEAD_S <= ws <= m1):
            verbal_cues.append(ws)
    condition = "sozel_destekli" if verbal_cues else "sessiz_model"

    after_bursts = [b for b in _d06_group_bursts(after, max_gap_s=celil_d06.BURST_GAP_S) if len(b) >= 2]
    imitation = "taklit_yok"
    latency_s: Optional[float] = None
    if after_bursts:
        imitation = "el_cirpti"
        latency_s = round(after_bursts[0][0] - m1, 3)
    elif after or any(m1 < t <= w_end for t in all_c_approaches):
        imitation = "kismi_yaklasma"

    metrics = {
        "adult_index": a_idx,
        "adult_claps": best_model["adult_claps"],
        "model_start_s": m0,
        "model_end_s": m1,
        "child_claps": len(after),
        "condition": condition,
        "validity": validity,
        "notes": notes,
    }

    if validity != "gecerli":
        return CardFinding(
            code="D06",
            name="Basit Motor Hareketi Taklit Etme",
            status=STATUS_NOT_ASSESSABLE,
            start_s=m0,
            end_s=w_end,
            explanation=(
                f"Yetişkin el çırpma modeli ({m0:.1f}–{m1:.1f} sn) gözlendi ancak geçerlilik "
                f"koşulu sağlanamadı: {'; '.join(notes) or validity}."
            ),
            metrics=metrics,
        )

    if imitation == "el_cirpti":
        return CardFinding(
            code="D06",
            name="Basit Motor Hareketi Taklit Etme",
            status=STATUS_OBSERVED,
            start_s=m0,
            end_s=w_end,
            latency_s=latency_s,
            confidence=0.80,
            explanation=(
                f"Yetişkinin el çırpmasını ({best_model['adult_claps']} kez, {m0:.1f}–{m1:.1f} sn) "
                f"takiben çocukta el çırpma taklidi gözlendi ({len(after)} kez"
                + (f", gecikme {latency_s:.2f} sn)." if latency_s is not None else ").")
            ),
            metrics=metrics,
        )

    if imitation == "kismi_yaklasma":
        return CardFinding(
            code="D06",
            name="Basit Motor Hareketi Taklit Etme",
            status=STATUS_UNCERTAIN,
            start_s=m0,
            end_s=w_end,
            confidence=0.45,
            explanation=(
                f"Yetişkinin el çırpmasından ({m0:.1f}–{m1:.1f} sn) sonra çocukta kısmi el "
                "yaklaşması gözlendi; tekrarlı tam taklit belirsiz bırakıldı."
            ),
            metrics=metrics,
        )

    return CardFinding(
        code="D06",
        name="Basit Motor Hareketi Taklit Etme",
        status=STATUS_NOT_OBSERVED,
        start_s=m0,
        end_s=w_end,
        confidence=0.72,
        explanation=(
            f"Yetişkinin el çırpma sunumunu ({best_model['adult_claps']} kez, {m0:.1f}–{m1:.1f} sn) "
            "izleyen 10 sn pencerede çocukta el çırpma taklidi gözlenmedi."
        ),
        metrics=metrics,
    )


def evaluate_d08(
    video_path: str | Path,
    tracking: SceneTrackingResult,
    stimuli: list[SpeechStimulus],
    *,
    pose_tracks: Optional[PoseTrackResult] = None,
    window_s: float = 10.0,
) -> Optional[CardFinding]:
    """D08 — Jestsiz tek basamaklı sözel yönerge (ASR zamanı + hareket + Celil d08 jest desteği kontrolü)."""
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
        for f_idx in range(start_f, end_f):
            if (f_idx - start_f) % step != 0:
                if not cap.grab():
                    break
                continue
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

    # Celil common/d08.support_frames (erken jest desteği) + common/d03.contact_frames (el-ele teslim)
    gesture_support: list[str] = []
    handover_contact: Optional[tuple[float, float]] = None
    early_contact = False
    if pose_tracks is not None and pose_tracks.has_child and pose_tracks.adults:
        try:
            from common import d03 as celil_d03, d08 as celil_d08
            pfps = pose_tracks.sample_fps
            i0 = max(0, int((cmd.start_s - 1.0) * pfps))
            i1 = min(pose_tracks.frame_count, int((cmd.end_s + 3.5) * pfps))
            for adult_arr in pose_tracks.adults:
                if i1 > i0 + 2:
                    sup = celil_d08.support_frames(adult_arr, pose_tracks.child, pfps, cmd.start_s)
                    for kind in ("isaret", "el_uzatma"):
                        hits = sum(1 for s in sup[i0:i1] if s == kind)
                        if hits >= max(2, int(round(0.30 * pfps))) and kind not in gesture_support:
                            gesture_support.append(kind)
                cf = celil_d03.contact_frames(pose_tracks.child, adult_arr)
                for ca, cb in celil_d03._runs(cf, pfps, 0.30, 0.25):
                    ct0, ct1 = ca / pfps, cb / pfps
                    if ct0 < cmd.start_s - 0.5 and ct1 >= cmd.start_s - 0.5:
                        early_contact = True
                    elif cmd.end_s <= ct0 <= w_end:
                        if handover_contact is None or ct0 < handover_contact[0]:
                            handover_contact = (round(ct0, 2), round(ct1, 2))
        except Exception:
            pass

    metrics = {
        "instruction_text": cmd.text,
        "instruction_start_s": round(cmd.start_s, 2),
        "mean_interaction_motion": round(mean_motion, 2),
        "peak_interaction_motion": round(peak_motion, 2),
        "adult_gesture_support": gesture_support,
        "handover_contact_s": list(handover_contact) if handover_contact else None,
        "early_contact": early_contact,
    }

    if gesture_support:
        return CardFinding(
            code="D08",
            name="Sözel Yönergeyi Yerine Getirme",
            status=STATUS_NOT_ASSESSABLE,
            start_s=w_start,
            end_s=w_end,
            confidence=0.60,
            explanation=(
                f"'{cmd.text}' yönergesi ({cmd.start_s:.1f} sn) sırasında yetişkinde jest desteği "
                f"({', '.join(gesture_support)}) tespit edildi; jestsiz sözel yönerge koşulu bozulduğu için değerlendirilemedi."
            ),
            metrics=metrics,
        )

    if early_contact:
        return CardFinding(
            code="D08",
            name="Sözel Yönergeyi Yerine Getirme",
            status=STATUS_NOT_ASSESSABLE,
            start_s=w_start,
            end_s=w_end,
            confidence=0.55,
            explanation=(
                f"'{cmd.text}' yönergesi başlamadan önce çocuk-yetişkin el teması zaten sürüyordu; "
                "yönergeye bağlı yeni yanıt değerlendirilemedi."
            ),
            metrics=metrics,
        )

    if handover_contact is not None:
        lat = max(0.0, round(handover_contact[0] - cmd.end_s, 2))
        return CardFinding(
            code="D08",
            name="Sözel Yönergeyi Yerine Getirme",
            status=STATUS_OBSERVED,
            start_s=w_start,
            end_s=min(w_end, handover_contact[1] + 1.5),
            latency_s=lat,
            confidence=0.76,
            explanation=(
                f"'{cmd.text}' yönergesinden {lat:.2f} sn sonra ({handover_contact[0]:.1f}–{handover_contact[1]:.1f} sn) "
                "jestsiz sözel komutu izleyen el-ele teslim hareketi gözlendi."
            ),
            metrics=metrics,
        )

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


def _bgr_to_lab(img_bgr: np.ndarray) -> np.ndarray:
    """Celil common/d10.py ile aynı ölçekli CIE Lab dönüşümü (L: 0..100, a/b: -128..127)."""
    return (
        cv2.cvtColor(img_bgr.astype(np.uint8), cv2.COLOR_BGR2LAB).astype(np.float32)
        * np.array([100.0 / 255.0, 1.0, 1.0], dtype=np.float32)
        - np.array([0.0, 128.0, 128.0], dtype=np.float32)
    )


def _lab_delta_e(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    return np.sqrt(((a - b) ** 2).sum(axis=-1))


def detect_white_paper_rois(
    frame_bgr: np.ndarray,
    exclude_face_boxes: Optional[list[tuple[float, float, float, float]]] = None,
    max_candidates: int = 3,
) -> list[tuple[int, int, int, int]]:
    """Karedeki beyaz kâğıt alanlarını çoklu Lab parlaklık/renksizlik katmanlarıyla bulur.

    Halı (bej/yüksek kroma), arka duvar/raf, ve yüz altındaki beyaz tişörtleri dışlar.
    """
    h, w = frame_bgr.shape[:2]
    y_offset = int(h * 0.50)
    lower = frame_bgr[y_offset:, :]
    lab = _bgr_to_lab(lower)
    l_ch = lab[..., 0]
    chroma = np.hypot(lab[..., 1], lab[..., 2])

    scored: list[tuple[float, tuple[int, int, int, int]]] = []
    min_area = h * w * 0.0018
    max_area = h * w * 0.14
    k_open = cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5))
    k_close = cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5))
    k_split = cv2.getStructuringElement(cv2.MORPH_RECT, (7, 7))

    for l_min, c_max, use_split in ((92.0, 6.0, True), (86.0, 9.0, False), (76.0, 13.0, False)):
        mask = ((l_ch >= l_min) & (chroma <= c_max)).astype(np.uint8) * 255
        # Yüz kutularının hemen altındaki göğüs/tişört bölgesini dışla (masadaki kâğıdı silmeden)
        for fb in exclude_face_boxes or []:
            fx1, _, fx2, fy2 = fb
            tx1 = max(0, int((fx1 - 0.04) * w))
            tx2 = min(w, int((fx2 + 0.04) * w))
            ty1 = max(0, int(fy2 * h) - y_offset)
            ty2 = min(h - y_offset, int((fy2 + 0.14) * h) - y_offset)
            if tx2 > tx1 and ty2 > ty1:
                mask[ty1:ty2, tx1:tx2] = 0

        # Saf beyaz katmanda ince parlak zemin/duvar köprülerini koparmak için açma (opening) uygula
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, k_split if use_split else k_open)
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, k_close)
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

        for cnt in contours:
            area = cv2.contourArea(cnt)
            if not (min_area <= area <= max_area):
                continue
            x, y, bw, bh = cv2.boundingRect(cnt)
            cx = (x + bw * 0.5) / max(1.0, float(w))
            if not (0.14 <= cx <= 0.86):
                continue
            aspect = bw / max(1.0, float(bh))
            rectangularity = area / max(1.0, float(bw * bh))
            # Yatay/perspektif masa veya yer kâğıdı (en >= boy * 1.15) dikey arka kutuları/kolları dışlar
            if 1.15 <= aspect <= 8.0 and bh >= 10 and rectangularity >= 0.45:
                pad_x = max(2, int(bw * 0.08))
                pad_y = max(1, int(bh * 0.08))
                if bw - 2 * pad_x >= 16 and bh - 2 * pad_y >= 8:
                    box = (x + pad_x, y_offset + y + pad_y, bw - 2 * pad_x, bh - 2 * pad_y)
                    dup = False
                    for _, prev in scored:
                        ix1, iy1 = max(box[0], prev[0]), max(box[1], prev[1])
                        ix2 = min(box[0] + box[2], prev[0] + prev[2])
                        iy2 = min(box[1] + box[3], prev[1] + prev[3])
                        inter = max(0, ix2 - ix1) * max(0, iy2 - iy1)
                        denom = min(box[2] * box[3], prev[2] * prev[3])
                        if denom > 0 and inter / denom >= 0.45:
                            dup = True
                            break
                    if not dup:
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
    sample_interval_s: float = 1.5,
    ink_de: float = 18.0,
    confirm_n: int = 2,
    min_final_ink_frac: float = 0.04,
) -> Optional[CardFinding]:
    """D10 — Kalemle kendiliğinden karalama yapma (Celil common/d10 Lab ΔE kalıcı iz kuralı)."""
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
            boxes = detect_white_paper_rois(frame, exclude_face_boxes=face_boxes, max_candidates=3)
            if boxes:
                paper_boxes = boxes
                first_frame = frame
                break

        if not paper_boxes or first_frame is None:
            return None

        candidates = []
        for box in paper_boxes:
            x, y, bw, bh = box
            ref_lab = _bgr_to_lab(first_frame[y:y + bh, x:x + bw])
            ref_chroma = np.hypot(ref_lab[..., 1], ref_lab[..., 2])
            paper_mask = (ref_lab[..., 0] >= 70.0) & (ref_chroma <= 18.0)
            paper_frac = float(paper_mask.mean()) if paper_mask.size else 0.0
            if paper_frac < 0.45:
                continue
            candidates.append({
                "box": box,
                "ref_lab": ref_lab,
                "paper_mask": paper_mask,
                "paper_frac": paper_frac,
                "streak": np.zeros(paper_mask.shape, dtype=np.int16),
                "permanent": np.zeros(paper_mask.shape, dtype=bool),
                "series": [],  # (t_s, perm_frac)
            })

        if not candidates:
            return None

        step = max(1, int(round(sample_interval_s * fps)))
        for f_idx in range(step, total_frames, step):
            cap.set(cv2.CAP_PROP_POS_FRAMES, f_idx)
            ok, frame = cap.read()
            if not ok:
                break
            t_s = f_idx / fps
            for c in candidates:
                x, y, bw, bh = c["box"]
                cur_lab = _bgr_to_lab(frame[y:y + bh, x:x + bw])
                if float(cur_lab[..., 0].mean()) < 15.0:
                    continue
                de = _lab_delta_e(cur_lab, c["ref_lab"])
                changed = (de >= ink_de) & c["paper_mask"]
                changed_frac = float(changed.sum()) / max(1, int(c["paper_mask"].sum()))
                if changed_frac > 0.70:
                    continue
                c["streak"] = np.where(changed, c["streak"] + 1, 0)
                c["permanent"] = (c["permanent"] | (c["streak"] >= confirm_n)) & changed
                perm_frac = float(c["permanent"].sum()) / max(1, int(c["paper_mask"].sum()))
                c["series"].append((t_s, perm_frac))
    finally:
        cap.release()

    usable = [c for c in candidates if len(c["series"]) >= 4]
    if not usable:
        return None

    # Kalıcı iz: son 5 örneğin medyanı >= min_final_ink_frac olmalı (geçici el/oyuncak geçişini eler).
    # Başlangıç anı: kalıcı izin nihai düzeyin %45'ini (en az min_final_ink_frac) ilk kez aştığı an.
    evaluated = []
    for c in usable:
        ser = c["series"]
        tail_vals = [v for _, v in ser[-5:]]
        final_frac = float(np.median(tail_vals))
        peak_frac = max(v for _, v in ser)
        onset_s = None
        if final_frac >= min_final_ink_frac:
            thresh = max(min_final_ink_frac, final_frac * 0.45)
            for t_s, val in ser:
                if val >= thresh:
                    onset_s = max(0.0, t_s - sample_interval_s)
                    break
        evaluated.append((onset_s is not None, final_frac, peak_frac, onset_s, c))

    has_onset, final_frac, peak_frac, onset_s, chosen = max(
        evaluated, key=lambda item: (item[0], item[1], item[2])
    )
    metrics = {
        "paper_box_px": list(chosen["box"]),
        "paper_clean_frac": round(chosen["paper_frac"], 3),
        "final_permanent_ink_frac": round(final_frac, 4),
        "peak_permanent_ink_frac": round(peak_frac, 4),
        "candidates_checked": len(usable),
    }

    if has_onset and onset_s is not None:
        return CardFinding(
            code="D10",
            name="Kalemle Karalama Yapma",
            status=STATUS_OBSERVED,
            start_s=onset_s,
            end_s=min(tracking.duration_s, onset_s + 8.0),
            confidence=0.78,
            explanation=(
                f"Beyaz kâğıt alanında {onset_s:.1f}. saniye civarında kalıcı karalama izi "
                f"tespit edildi (Lab ΔE kalıcı alan %{round(final_frac * 100, 1)})."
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
            "Kâğıt alanı tespit edildi ancak video sonunda kalıcı karalama izi eşik altında kaldı "
            f"(nihai kalıcı alan %{round(final_frac * 100, 1)})."
        ),
        metrics=metrics,
    )
