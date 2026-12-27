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
from .gaze_tracker import GazeTrackResult, child_gaze_at_adult_window, child_gaze_d02_targets
from .headpose_recovery import recover_child_headpose_window
from .person_tracker import FaceObservation, PersonTrack, SceneTrackingResult
from .pose_tracker import (
    PoseTrackResult,
    detect_child_pointing_with_hand_model,
    extract_adult_window_poses,
    extract_adult_windows_poses_batch,
    extract_child_crop_window_poses,
    observe_pointing_hand,
)
from .vlm_verifier import (
    verify_d06_adult_clapping_vlm,
    verify_d06_child_clapping_vlm,
    verify_d07_reciprocal_smile_vlm,
    verify_d08_handover_vlm,
    verify_d09_container_drop_vlm,
    verify_d10_scribble_vlm,
)


# Celil'in saf NumPy/OpenCV kural motorlarına erişim (headpose_benchmark/common)
_HP_BENCH_DIR = str(Path(__file__).resolve().parents[2] / "headpose_benchmark")
if _HP_BENCH_DIR not in sys.path:
    sys.path.insert(0, _HP_BENCH_DIR)


STATUS_OBSERVED = "observed"
STATUS_NOT_OBSERVED = "not_observed"
STATUS_UNCERTAIN = "uncertain"
STATUS_NOT_ASSESSABLE = "not_assessable"


def _to_json_safe(value: Any) -> Any:
    """NumPy skalerlerini ve NaN/Inf değerlerini standart JSON tiplerine güvenli dönüştürür."""
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, np.bool_):
        return bool(value)
    if isinstance(value, np.integer):
        return int(value)
    if isinstance(value, np.floating):
        fv = float(value)
        return fv if math.isfinite(fv) else None
    if isinstance(value, np.ndarray):
        return [_to_json_safe(x) for x in value.tolist()]
    if isinstance(value, (list, tuple)):
        return [_to_json_safe(x) for x in value]
    if isinstance(value, dict):
        return {str(k): _to_json_safe(v) for k, v in value.items()}
    return value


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
            "start_s": None if self.start_s is None else round(float(self.start_s), 2),
            "end_s": None if self.end_s is None else round(float(self.end_s), 2),
            "latency_s": None if self.latency_s is None else round(float(self.latency_s), 2),
            "confidence": None if self.confidence is None else round(float(self.confidence), 3),
            "explanation": self.explanation,
            "metrics": _to_json_safe(self.metrics),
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


def _single_sided_adult_sign(
    tracking: SceneTrackingResult,
    pose_tracks: Optional[PoseTrackResult] = None,
) -> Optional[int]:
    """Güvenilir yetişkinlerin tamamı çocuğun tek bir tarafındaysa görüntü yön işaretini döndürür.

    MediaPipe yüz dönüş matrisi işareti (gerçek kliplerle doğrulandı):
      +1 -> yetişkin görüntüde SAĞDA (+Δyaw sağa bakış)
      -1 -> yetişkin görüntüde SOLDA (-Δyaw sola bakış)
      None -> iki tarafta da yetişkin var (ör. 3 kişili Elif) veya yetişkin konumu belirsiz.
    """
    if tracking.child_track is None:
        return None
    cb = tracking.child_track.anchor_bbox
    child_cx = 0.5 * (cb[0] + cb[2])
    adult_xs: list[float] = []
    for a in tracking.adult_tracks:
        if a.coverage_ratio >= 0.25:
            ab = a.anchor_bbox
            adult_xs.append(0.5 * (ab[0] + ab[2]))
    if pose_tracks is not None:
        for ax in pose_tracks.adult_anchors_x:
            if abs(ax - child_cx) >= 0.08:
                adult_xs.append(float(ax))
    if not adult_xs:
        return None
    all_right = all(ax > child_cx + 0.08 for ax in adult_xs)
    all_left = all(ax < child_cx - 0.08 for ax in adult_xs)
    if all_right:
        return 1
    if all_left:
        return -1
    return None


def _is_opposite_horizontal_turn(
    baseline: FaceObservation,
    turn_obs: list[FaceObservation],
    expected_sign: Optional[int],
    *,
    min_away_dyaw: float = 18.0,
    min_away_abs_yaw: float = 15.0,
    max_toward_dyaw: float = 8.0,
) -> tuple[bool, Optional[float], Optional[float]]:
    """Baş dönüşünün beklenen yatay yönün açıkça TERSİNE (`other_direction`) olup olmadığını ölçer."""
    if expected_sign is None or baseline.yaw_deg is None or not turn_obs:
        return False, None, None
    yaws = [o.yaw_deg for o in turn_obs if o.yaw_deg is not None]
    if not yaws:
        return False, None, None
    max_toward = max((y - baseline.yaw_deg) * expected_sign for y in yaws)
    max_away = max((baseline.yaw_deg - y) * expected_sign for y in yaws)
    max_away_abs = max(-y * expected_sign for y in yaws)
    is_opposite = (
        max_away >= min_away_dyaw
        and max_away_abs >= min_away_abs_yaw
        and max_toward < max_toward_dyaw
    )
    return is_opposite, round(max_toward, 1), round(max_away, 1)


def _check_settling_stability(
    baseline: FaceObservation,
    turn_obs: list[FaceObservation],
    *,
    min_separation_deg: float = 12.0,
    radius_deg: float = 9.0,
) -> dict[str, Any]:
    """Mustafa `settling_regions.py` yaklaşımı: baş dönüşünün hedef bölgede sabitlenip sabitlenmediğini ölçer."""
    valid = [o for o in turn_obs if o.yaw_deg is not None and o.pitch_deg is not None]
    if len(valid) < 2 or baseline.yaw_deg is None or baseline.pitch_deg is None:
        return {"confirmed": False, "spread_deg": None, "medoid_sep_deg": None, "support_count": len(valid)}

    pts = np.array([[float(o.yaw_deg), float(o.pitch_deg)] for o in valid], dtype=np.float64)
    # Kayan 2+ örneklik alt bloklar içinde en dar yarıçaplı sabitlenme bölgesini ara
    best_spread = float("inf")
    best_sep = 0.0
    best_support = 0
    for i in range(len(valid)):
        for j in range(i + 2, len(valid) + 1):
            seg = pts[i:j]
            med = np.median(seg, axis=0)
            dists = np.linalg.norm(seg - med, axis=1)
            spread = float(np.max(dists))
            sep = float(math.hypot(med[0] - float(baseline.yaw_deg), med[1] - float(baseline.pitch_deg)))
            # Mustafa settling disiplini: alt bloktaki ardışık örneklerin TAMAMI yarıçap içinde sabitlenmeli
            if spread <= radius_deg and sep >= min_separation_deg:
                support = len(seg)
                if support > best_support or (support == best_support and spread < best_spread):
                    best_spread = spread
                    best_sep = sep
                    best_support = support

    if best_support >= 2:
        return {
            "confirmed": True,
            "spread_deg": round(best_spread, 1),
            "medoid_sep_deg": round(best_sep, 1),
            "support_count": best_support,
        }
    med_all = np.median(pts, axis=0)
    spread_all = float(np.max(np.linalg.norm(pts - med_all, axis=1)))
    sep_all = float(math.hypot(med_all[0] - float(baseline.yaw_deg), med_all[1] - float(baseline.pitch_deg)))
    return {
        "confirmed": False,
        "spread_deg": round(spread_all, 1),
        "medoid_sep_deg": round(sep_all, 1),
        "support_count": 0,
    }


def _evaluate_single_d01_trial(
    tracking: SceneTrackingResult,
    call: SpeechStimulus,
    w_end: float,
    *,
    video_path: Optional[str | Path] = None,
    recovery_device: str = "auto",
    pose_tracks: Optional[PoseTrackResult] = None,
    speaker_info: Optional[dict[str, Any]] = None,
    gaze_tracks: Optional[GazeTrackResult] = None,
    min_turn_deg: float = 14.0,
    min_hold_s: float = 0.35,
    min_coverage: float = 0.30,
    delayed_latency_s: float = 5.0,
    required_window_s: float = 10.0,
) -> CardFinding:
    """Tek bir D01 çağrı penceresini [call.start_s, w_end] aralığında değerlendirir."""
    w_start = call.start_s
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
    pre_obs = _window_obs(tracking.child_track, max(0.0, call.start_s - 2.0), call.start_s + 0.10)
    recovery_meta: Optional[dict[str, Any]] = None

    if (len(post_obs) < 4 or coverage < min_coverage) and video_path is not None:
        # Mustafa selective_6d_replay disiplini (no_rotation_fusion=True): saf 6DRepNet360 yörüngesi
        rec = recover_child_headpose_window(
            video_path,
            tracking,
            max(0.0, call.start_s - 1.5),
            w_end,
            pose_tracks=pose_tracks,
            sample_fps=tracking.sample_fps,
            device=recovery_device,
        )
        if rec is not None:
            rec_all = rec["observations"]
            rec_post = [o for o in rec_all if call.start_s + 0.15 <= o.time_s <= w_end]
            rec_pre = [o for o in rec_all if o.time_s <= call.start_s + 0.10]
            if len(rec_post) >= 4:
                recovery_meta = {
                    "backend": rec["backend"],
                    "device": rec["device"],
                    "no_rotation_fusion": True,
                    "original_mp_coverage": round(coverage, 3),
                    "recovered_samples": len(rec_post),
                }
                post_obs = rec_post
                pre_obs = rec_pre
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
                "call_start_s": round(call.start_s, 3),
                "window_coverage": round(coverage, 3),
                "observed_samples": len(post_obs),
            },
        )

    # Çağrı öncesi bazal poz (çağrıdan önceki 2.0 sn veya penceredeki ilk gözlem)
    baseline = pre_obs[-1] if pre_obs else post_obs[0]

    # Kalıcılık penceresi: dönüş başladıktan sonra min_hold_s boyunca açısal değişimin korunması
    run_start: Optional[FaceObservation] = None
    run_obs: list[FaceObservation] = []
    best_turn_obs: list[FaceObservation] = []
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
                run_obs = [obs]
            else:
                run_obs.append(obs)
            hold = obs.time_s - run_start.time_s
            if hold >= min_hold_s and best_latency is None:
                best_latency = max(0.0, run_start.time_s - call.start_s)
            if best_latency is not None:
                best_hold = max(best_hold, hold)
                best_turn_obs = list(run_obs)
        else:
            if best_latency is not None:
                break
            run_start = None
            run_obs = []

    expected_sign = _single_sided_adult_sign(tracking, pose_tracks)
    speaker_source = "single_sided_adult" if expected_sign is not None else "unknown"
    # Çok yetişkinli sahnede Mustafa dudak-ses korelasyonu güvenle konuşmacıyı bulduysa yönü oradan belirle
    if expected_sign is None and speaker_info and speaker_info.get("status") == "matched" and tracking.child_track is not None:
        matched_id = speaker_info.get("matched_id")
        child_cx = 0.5 * (tracking.child_track.anchor_bbox[0] + tracking.child_track.anchor_bbox[2])
        for ad in tracking.adult_tracks:
            if ad.person_id == matched_id:
                ad_cx = 0.5 * (ad.anchor_bbox[0] + ad.anchor_bbox[2])
                if ad_cx - child_cx >= 0.08:
                    expected_sign = 1
                    speaker_source = f"audio_visual_speaker:{matched_id}"
                elif child_cx - ad_cx >= 0.08:
                    expected_sign = -1
                    speaker_source = f"audio_visual_speaker:{matched_id}"
                break

    turn_eval_obs = best_turn_obs if best_turn_obs else post_obs
    is_opposite, max_toward_dyaw, max_away_dyaw = _is_opposite_horizontal_turn(
        baseline, turn_eval_obs, expected_sign
    )
    no_toward_horizontal = bool(
        expected_sign is not None
        and not is_opposite
        and peak_delta < 25.0
        and max_toward_dyaw is not None
        and max_toward_dyaw < 6.0
    )

    settling = _check_settling_stability(baseline, best_turn_obs, min_separation_deg=min_turn_deg * 0.85)
    gaze_check = child_gaze_at_adult_window(
        gaze_tracks,
        call.start_s,
        w_end,
        target_adult_id=(speaker_info.get("matched_id") if speaker_info and speaker_info.get("status") == "matched" else None),
    )

    metrics = {
        "call_text": call.text,
        "call_start_s": round(call.start_s, 3),
        "asr_start_s": round(call.asr_start_s if call.asr_start_s is not None else call.start_s, 3),
        "onset_status": call.onset_status,
        "onset_shift_ms": call.onset_shift_ms,
        "window_coverage": round(coverage, 3),
        "peak_delta_deg": round(peak_delta, 1),
        "hold_s": round(best_hold, 2),
        "settling_confirmed": settling["confirmed"],
        "settling_spread_deg": settling["spread_deg"],
        "expected_adult_side": ("sag" if expected_sign == 1 else "sol") if expected_sign is not None else "unknown",
        "adult_side_source": speaker_source,
        "speaker_detection": speaker_info,
        "gaze_verification": gaze_check,
        "headpose_recovery": recovery_meta,
        "max_toward_dyaw_deg": max_toward_dyaw,
        "max_away_dyaw_deg": max_away_dyaw,
        "turn_direction": (
            "opposite_away_from_adult"
            if is_opposite
            else ("non_toward_motion" if no_toward_horizontal else ("toward_adult" if best_latency is not None else "none"))
        ),
    }

    if best_latency is not None:
        if is_opposite:
            return CardFinding(
                code="D01",
                name="İsme Tepki Verme",
                status=STATUS_NOT_OBSERVED,
                start_s=w_start,
                end_s=min(w_end, call.start_s + best_latency + max(2.0, best_hold + 1.0)),
                confidence=min(0.88, 0.50 + 0.35 * coverage),
                explanation=(
                    f"'{call.text}' seslenmesinden sonra baş hareketi gözlendi ancak çocuk "
                    f"yetişkinin bulunduğu tarafa değil, ters yöne dönmüştür (ters sapma {max_away_dyaw:.1f}°)."
                ),
                metrics=metrics,
            )
        if no_toward_horizontal:
            return CardFinding(
                code="D01",
                name="İsme Tepki Verme",
                status=STATUS_NOT_OBSERVED,
                start_s=w_start,
                end_s=w_end,
                confidence=min(0.86, 0.50 + 0.35 * coverage),
                explanation=(
                    f"'{call.text}' seslenmesini izleyen pencerede yetişkin yönüne doğru yatay baş yönelimi "
                    f"gözlenmedi (oyuncak içi küçük hareket {peak_delta:.1f}°, hedef yön Δyaw {max_toward_dyaw:.1f}°)."
                ),
                metrics=metrics,
            )
        if best_latency > delayed_latency_s:
            metrics["delayed_response"] = True
            gaze_note = (
                f" Yetişkin yüzüne bakış PaGE ile doğrulandı (ilk bakış {gaze_check['first_hit_s']:.2f} sn)."
                if gaze_check and gaze_check.get("gaze_confirmed")
                else ""
            )
            rec_note = " (Yan-profil yüz kaybı seçici 6DRepNet360 ile kurtarıldı.)" if recovery_meta else ""
            return CardFinding(
                code="D01",
                name="İsme Tepki Verme",
                status=STATUS_UNCERTAIN,
                start_s=w_start,
                end_s=min(w_end, call.start_s + best_latency + max(2.0, best_hold + 1.0)),
                latency_s=best_latency,
                confidence=0.60,
                explanation=(
                    f"'{call.text}' seslenmesinden {best_latency:.2f} sn sonra gecikmeli baş yönelimi "
                    f"gözlendi (en yüksek değişim {peak_delta:.1f}°, kalıcılık {best_hold:.2f} sn; "
                    f"{delayed_latency_s:.0f} sn eşiğinin üzerinde olduğu için izlem önerilir).{gaze_note}{rec_note}"
                ),
                metrics=metrics,
            )
        # Mustafa settling kontrolü: çok kısa ve geniş salınımlı (sabitlenmemiş) kafa sallamasında PaGE onayı da yoksa belirsiz bırak
        if (
            not settling["confirmed"]
            and best_hold < 0.55
            and (settling["spread_deg"] is not None and settling["spread_deg"] > 18.0)
            and not (gaze_check and gaze_check.get("gaze_confirmed"))
        ):
            return CardFinding(
                code="D01",
                name="İsme Tepki Verme",
                status=STATUS_UNCERTAIN,
                start_s=w_start,
                end_s=min(w_end, call.start_s + best_latency + 2.0),
                confidence=0.45,
                explanation=(
                    f"'{call.text}' seslenmesinden sonra kısa bir baş hareketi gözlendi ancak hedef "
                    f"yönde kararlı sabitlenme (settling) doğrulanamadı (dağılım {settling['spread_deg']:.1f}°)."
                ),
                metrics=metrics,
            )
        # K2: İki veya daha fazla yetişkin varken konuşmacı yönü ayrıştırılamadıysa (expected_sign=None)
        # ve PaGE yetişkin yüzüne bakış da doğrulanmadıysa herhangi bir yöne dönüşü kesin olumlu sayma.
        if (
            len(tracking.adult_tracks) >= 2
            and expected_sign is None
            and not (gaze_check and gaze_check.get("gaze_confirmed"))
        ):
            return CardFinding(
                code="D01",
                name="İsme Tepki Verme",
                status=STATUS_UNCERTAIN,
                start_s=w_start,
                end_s=min(w_end, call.start_s + best_latency + max(2.0, best_hold + 1.0)),
                latency_s=best_latency,
                confidence=0.48,
                explanation=(
                    f"'{call.text}' seslenmesinden {best_latency:.2f} sn sonra baş hareketi gözlendi "
                    f"({peak_delta:.1f}°), ancak sahnede birden fazla yetişkin bulunduğu ve "
                    "konuşmacı/bakış hedefi kesin ayrıştırılamadığı için sonuç belirsiz bırakıldı."
                ),
                metrics=metrics,
            )
        gaze_note = (
            f" Yetişkin yüzüne bakış PaGE ile doğrulandı (ilk bakış {gaze_check['first_hit_s']:.2f} sn)."
            if gaze_check and gaze_check.get("gaze_confirmed")
            else ""
        )
        rec_note = " (Yan-profil yüz kaybı seçici 6DRepNet360 ile kurtarıldı.)" if recovery_meta else ""
        return CardFinding(
            code="D01",
            name="İsme Tepki Verme",
            status=STATUS_OBSERVED,
            start_s=w_start,
            end_s=min(w_end, call.start_s + best_latency + max(2.0, best_hold + 1.0)),
            latency_s=best_latency,
            confidence=min(0.95, 0.55 + 0.4 * coverage + (0.08 if gaze_note else 0.0)),
            explanation=(
                f"'{call.text}' seslenmesinden {best_latency:.2f} sn sonra baş yönelimi "
                f"gözlendi (en yüksek değişim {peak_delta:.1f}°, kalıcılık {best_hold:.2f} sn).{gaze_note}{rec_note}"
            ),
            metrics=metrics,
        )

    # Sınırda / kısa süreli dönüş -> ancak yetişkin yönüne doğru hareket yoksa (oyuna devam) not_observed
    if peak_delta >= min_turn_deg * 0.75 and not is_opposite and not no_toward_horizontal:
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

    # K1: Video kaydı çağrı bitiminden itibaren tam gözlem penceresini (varsayılan 10 sn)
    # tamamlamadan bitiyorsa erken olumsuz (Kırmızı) karar verme -> not_assessable.
    remaining_video_after_call = max(0.0, tracking.duration_s - call.end_s)
    metrics["remaining_video_s"] = round(remaining_video_after_call, 2)
    metrics["required_window_s"] = round(required_window_s, 2)
    if remaining_video_after_call < max(1.0, required_window_s - 0.1):
        return CardFinding(
            code="D01",
            name="İsme Tepki Verme",
            status=STATUS_NOT_ASSESSABLE,
            start_s=w_start,
            end_s=w_end,
            confidence=0.30,
            explanation=(
                f"'{call.text}' seslenmesinden sonra kalan kayıt süresi ({remaining_video_after_call:.1f} sn) "
                f"gerekli {required_window_s:.0f} sn gözlem penceresini tamamlamadığı için olumsuz karar verilmedi."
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


def evaluate_d01(
    tracking: SceneTrackingResult,
    stimuli: list[SpeechStimulus],
    *,
    video_path: Optional[str | Path] = None,
    recovery_device: str = "auto",
    pose_tracks: Optional[PoseTrackResult] = None,
    speaker_info: Optional[dict[str, Any]] = None,
    speaker_by_call: Optional[dict[int, dict[str, Any]]] = None,
    gaze_tracks: Optional[GazeTrackResult] = None,
    window_s: float = 10.0,
    min_turn_deg: float = 14.0,
    min_hold_s: float = 0.35,
    min_coverage: float = 0.30,
    delayed_latency_s: float = 5.0,
) -> Optional[CardFinding]:
    """D01 — İsme tepki verme (Celil d01_trials çoklu çağrı + Mustafa settling + PaGE bakış)."""
    raw_calls = sorted((s for s in stimuli if s.card_id == "D01"), key=lambda s: s.start_s)
    if not raw_calls:
        return None

    # Tek nefeste tekrarlanan bitişik çağrıları (<1.2 sn) tek deneme say
    d01_calls: list[SpeechStimulus] = []
    for c in raw_calls:
        if not d01_calls or (c.start_s - d01_calls[-1].start_s) >= 1.2:
            d01_calls.append(c)

    # Celil common/d01_trials.trial_windows ile pencere bölütleme (sonraki çağrı yanıtı öncekine taşmaz)
    from common import d01_trials as celil_trials

    n_frames = max(1, int(round(tracking.duration_s * max(1.0, tracking.fps))))
    fps_ref = max(1.0, tracking.fps)
    t_wins = celil_trials.trial_windows(
        [{"start_s": c.start_s, "end_s": c.end_s, "text": c.text} for c in d01_calls],
        n_frames=n_frames,
        fps=fps_ref,
        window_s=window_s,
    )

    trial_findings: list[CardFinding] = []
    trial_records: list[dict[str, Any]] = []
    for idx, (call, tw) in enumerate(zip(d01_calls, t_wins)):
        sp_info = (speaker_by_call or {}).get(idx, speaker_info if idx == 0 else None)
        tf = _evaluate_single_d01_trial(
            tracking,
            call,
            min(tracking.duration_s, float(tw["end_s"])),
            video_path=video_path,
            recovery_device=recovery_device,
            pose_tracks=pose_tracks,
            speaker_info=sp_info,
            gaze_tracks=gaze_tracks,
            min_turn_deg=min_turn_deg,
            min_hold_s=min_hold_s,
            min_coverage=min_coverage,
            delayed_latency_s=delayed_latency_s,
            required_window_s=window_s,
        )
        trial_findings.append(tf)
        trial_records.append(
            {
                "deneme": idx + 1,
                "call_text": call.text,
                "start_s": round(call.start_s, 3),
                "window_end_s": round(float(tw["end_s"]), 3),
                "truncated_by_next_call": bool(tw["kesildi"]),
                "status": tf.status,
                "latency_s": None if tf.latency_s is None else round(tf.latency_s, 3),
                "peak_delta_deg": tf.metrics.get("peak_delta_deg"),
                "settling_confirmed": tf.metrics.get("settling_confirmed"),
            }
        )

    # Tek seslenme -> mevcut davranışı birebir koru, ek deneme metriklerini ekle
    if len(trial_findings) == 1:
        f0 = trial_findings[0]
        f0.metrics["trial_count"] = 1
        f0.metrics["responded_trials"] = 1 if f0.status == STATUS_OBSERVED else 0
        f0.metrics["response_rate"] = (
            1.0 if f0.status == STATUS_OBSERVED else (0.0 if f0.status == STATUS_NOT_OBSERVED else None)
        )
        f0.metrics["trials"] = trial_records
        f0.metrics["protocol_notes"] = []
        return f0

    # Çoklu seslenme (2+ çağrı): Celil d01_trials yanıt oranı ve protokol notları
    assessable = [tf for tf in trial_findings if tf.status != STATUS_NOT_ASSESSABLE]
    responded = [tf for tf in trial_findings if tf.status == STATUS_OBSERVED]
    n_tot = len(trial_findings)
    n_ass = len(assessable)
    n_resp = len(responded)
    resp_rate = round(n_resp / n_ass, 3) if n_ass > 0 else None

    protocol_notes: list[str] = []
    if len(d01_calls) >= 2:
        gap = d01_calls[1].start_s - d01_calls[0].start_s
        if gap < celil_trials.SECOND_CALL_MIN_GAP_S:
            protocol_notes.append(
                f"2. çağrı ilkinden {gap:.1f} sn sonra yapılmış (protokol: en az {celil_trials.SECOND_CALL_MIN_GAP_S:.0f} sn aralık)."
            )
        if trial_findings[0].status == STATUS_OBSERVED:
            protocol_notes.append("İlk çağrıya yanıt varken ek çağrı yapılmış.")
    if any(r["truncated_by_next_call"] for r in trial_records):
        protocol_notes.append("Bazı çağrıların yanıt penceresi bir sonraki çağrıyla kısaldı.")

    # Temsili bulgu: yanıt verilen ilk deneme varsa o, yoksa ilk değerlendirilebilen deneme
    primary = responded[0] if responded else (assessable[0] if assessable else trial_findings[0])
    agg_metrics = dict(primary.metrics)
    agg_metrics.update(
        {
            "trial_count": n_tot,
            "assessable_trials": n_ass,
            "responded_trials": n_resp,
            "response_rate": resp_rate,
            "trials": trial_records,
            "protocol_notes": protocol_notes,
        }
    )

    if n_ass == 0:
        status = STATUS_NOT_ASSESSABLE
        expl = f"Toplam {n_tot} seslenme denemesinde yüz görünürlüğü yetersiz kaldığı için değerlendirilemedi."
        lat = None
        conf = 0.35
    elif n_resp == 0 and any(tf.status == STATUS_UNCERTAIN for tf in assessable):
        unc_tf = next(tf for tf in assessable if tf.status == STATUS_UNCERTAIN)
        status = STATUS_UNCERTAIN
        lat = unc_tf.latency_s
        conf = unc_tf.confidence or 0.55
        expl = unc_tf.explanation
    elif n_resp == 0:
        status = STATUS_NOT_OBSERVED
        expl = (
            f"Toplam {n_tot} seslenme denemesinin hiçbirinde ({n_resp}/{n_ass}) yetişkin yönüne "
            f"belirgin baş yönelimi gözlenmedi."
        )
        lat = None
        conf = max((tf.confidence or 0.7) for tf in assessable)
    elif n_resp == n_ass or trial_findings[0].status == STATUS_OBSERVED:
        status = STATUS_OBSERVED
        lat = responded[0].latency_s
        conf = responded[0].confidence
        expl = (
            f"Toplam {n_tot} seslenme denemesinden {n_resp}'inde yanıt gözlendi "
            f"(oran %{round((resp_rate or 0) * 100)}, ilk tepki gecikmesi {lat:.2f} sn)."
        )
    else:
        # İlk çağrıya tepki yok, ancak sonraki tekrar çağrısında yanıt var -> gecikmeli/kısmi yanıt (Sarı)
        status = STATUS_UNCERTAIN
        first_resp_idx = next(i + 1 for i, tf in enumerate(trial_findings) if tf.status == STATUS_OBSERVED)
        lat = responded[0].latency_s
        conf = 0.55
        expl = (
            f"Toplam {n_tot} seslenme denemesinden {n_resp}'inde yanıt gözlendi "
            f"(oran %{round((resp_rate or 0) * 100)}): ilk çağrıya yanıt alınamadı, "
            f"{first_resp_idx}. çağrıda {lat:.2f} sn gecikmeyle yönelim gözlendi (izlem önerilir)."
        )

    return CardFinding(
        code="D01",
        name="İsme Tepki Verme",
        status=status,
        start_s=trial_findings[0].start_s,
        end_s=max(tf.end_s or 0.0 for tf in trial_findings),
        latency_s=lat,
        confidence=conf,
        explanation=expl,
        metrics=agg_metrics,
    )


def evaluate_d02(
    tracking: SceneTrackingResult,
    stimuli: list[SpeechStimulus],
    *,
    video_path: Optional[str | Path] = None,
    recovery_device: str = "auto",
    pose_tracks: Optional[PoseTrackResult] = None,
    gaze_tracks: Optional[GazeTrackResult] = None,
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

    # Fiziksel yetişkin işaret kolu (pointing_det) ile sözel "bak" çağrısını zamansal yakınlığa göre eşle.
    # Örn. "Deniz, bak." (D01 çağrısının hemen yanında, işaret kolu yok) ile 20 sn sonraki gerçek sessiz
    # işaret kolu asla birbirine karıştırılmamalı; gerçek fiziksel işaret kolu önceliklidir.
    d01_starts = [s.start_s for s in stimuli if s.card_id == "D01"]
    cue: Optional[SpeechStimulus] = None
    matched_pointing: Optional[dict[str, Any]] = None
    if pointing_det is not None:
        trig = float(pointing_det["trigger_s"])
        near_cues = [c for c in d02_calls if c.start_s - 1.5 <= trig <= c.start_s + 6.0]
        if near_cues:
            cue = min(near_cues, key=lambda c: abs(c.start_s - trig))
            matched_pointing = pointing_det
        else:
            # İşaret koluna yakın sözel "bak" yoksa:
            # Mevcut "bak" yalnızca D01 çağrısıyla çakışıyorsa (<=2.5 sn) fiziksel işareti seç.
            non_d01_cues = [
                c for c in d02_calls if not any(abs(c.start_s - d1) <= 2.5 for d1 in d01_starts)
            ]
            if non_d01_cues:
                cue = non_d01_cues[0]
                matched_pointing = None  # 6 sn'den uzak işaret kolunu ilgisiz "bak" penceresine bağlama!
            else:
                cue = None
                matched_pointing = pointing_det
    elif d02_calls:
        cue = d02_calls[0]
        matched_pointing = None

    pointing_det = matched_pointing
    cue_text = cue.text if cue is not None else "Sessiz işaret"
    anchor_s = cue.start_s if cue is not None else float(pointing_det["trigger_s"])
    w_start = anchor_s
    # Yetişkin işareti "Bak" sesinden hemen sonra (≤ 6 sn) başlıyorsa pencereyi işarete kadar uzat
    if cue is not None and pointing_det is not None:
        trig = float(pointing_det["trigger_s"])
        w_start = min(cue.start_s, trig)
        w_end = min(tracking.duration_s, max(cue.start_s, trig) + window_s)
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

    # PaGE bakış hedefi (varsa): çocuğun gerçekten işaret doğrultusundaki hedefe mi, parmağa mı, yetişkine mi baktığını ölç
    gaze_d02: Optional[dict[str, Any]] = None
    if gaze_tracks is not None and pointing_det is not None and pointing_det.get("trigger_s") is not None:
        gaze_d02 = child_gaze_d02_targets(
            gaze_tracks,
            pose_tracks,
            adult_index=int(pointing_det.get("adult_index", 0)),
            arm=str(pointing_det.get("arm") or "sag"),
            trigger_s=float(pointing_det["trigger_s"]),
            window_s=6.0,
        )

    expected = max(1.0, (w_end - w_start) * tracking.sample_fps)
    post_obs = _window_obs(tracking.child_track, w_start + 0.15, w_end)
    coverage = min(1.0, len(post_obs) / expected)
    pre_obs = _window_obs(tracking.child_track, max(0.0, w_start - 1.8), w_start + 0.10)
    recovery_meta: Optional[dict[str, Any]] = None

    if len(post_obs) < 4 or coverage < min_coverage:
        # 1) Ön yüz profilde kaybolmuş olsa bile PaGE gerçek bakış hedefi doğruladıysa gözlemi kurtar
        if gaze_d02 is not None and gaze_d02.get("hedefe_ilk_bakis_s") is not None:
            g_lat = max(0.0, round(float(gaze_d02["hedefe_ilk_bakis_s"]) - w_start, 2))
            cyc = " Ardından yetişkine bakış dönüşü (3-noktalı ortak dikkat) gözlendi." if gaze_d02.get("hedeften_yetiskine_dondu") else ""
            return CardFinding(
                code="D02",
                name="İşaret Edilen Hedefe Yönelme",
                status=STATUS_OBSERVED,
                start_s=w_start,
                end_s=min(w_end, float(gaze_d02["hedefe_ilk_bakis_s"]) + 2.5),
                latency_s=g_lat,
                confidence=0.80,
                explanation=(
                    f"'{cue_text}' uyaranından {g_lat:.2f} sn sonra ön yüz profilde kalmasına karşın "
                    f"PaGE bakış modeli çocuğun işaret doğrultusundaki hedefe baktığını doğruladı.{cyc}"
                ),
                metrics={"cue_text": cue_text, "window_coverage": round(coverage, 3), "gaze_target": gaze_d02, **pointing_metrics},
            )
        # 2) Seçici 6DRepNet360 yan-profil baş pozu kurtarma (no_rotation_fusion=True)
        if video_path is not None:
            rec = recover_child_headpose_window(
                video_path,
                tracking,
                max(0.0, w_start - 1.5),
                w_end,
                pose_tracks=pose_tracks,
                sample_fps=tracking.sample_fps,
                device=recovery_device,
            )
            if rec is not None:
                rec_all = rec["observations"]
                rec_post = [o for o in rec_all if w_start + 0.15 <= o.time_s <= w_end]
                rec_pre = [o for o in rec_all if o.time_s <= w_start + 0.10]
                if len(rec_post) >= 4:
                    recovery_meta = {
                        "backend": rec["backend"],
                        "device": rec["device"],
                        "no_rotation_fusion": True,
                        "original_mp_coverage": round(coverage, 3),
                        "recovered_samples": len(rec_post),
                    }
                    post_obs = rec_post
                    pre_obs = rec_pre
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
            metrics={"cue_text": cue_text, "window_coverage": round(coverage, 3), "gaze_target": gaze_d02, **pointing_metrics},
        )

    baseline = pre_obs[-1] if pre_obs else post_obs[0]

    run_start: Optional[FaceObservation] = None
    run_obs: list[FaceObservation] = []
    best_turn_obs: list[FaceObservation] = []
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
                run_obs = [obs]
            else:
                run_obs.append(obs)
            if obs.time_s - run_start.time_s >= min_hold_s and best_latency is None:
                best_latency = max(0.0, run_start.time_s - w_start)
            if best_latency is not None:
                best_turn_obs = list(run_obs)
        else:
            if best_latency is not None:
                break
            run_start = None
            run_obs = []

    # Mustafa hedefe_yonelme/bakis.py (already_on_target) + Celil d02 (pointing_side) yön uyumu
    target_sign: Optional[int] = None
    if pointing_det is not None and pointing_det.get("side") in ("sag", "sol"):
        target_sign = 1 if pointing_det["side"] == "sag" else -1
    already_on_target = bool(
        target_sign is not None
        and baseline.yaw_deg is not None
        and (baseline.yaw_deg * target_sign) >= 30.0
    )
    is_opposite, max_toward_dyaw, max_away_dyaw = _is_opposite_horizontal_turn(
        baseline, best_turn_obs, target_sign, min_away_dyaw=18.0, min_away_abs_yaw=15.0, max_toward_dyaw=6.0
    )
    gaze_confirmed_target = bool(gaze_d02 is not None and gaze_d02.get("hedefe_ilk_bakis_s") is not None)
    no_toward_horizontal = bool(
        target_sign is not None
        and not is_opposite
        and not gaze_confirmed_target
        and peak_delta < 25.0
        and max_toward_dyaw is not None
        and max_toward_dyaw < 6.0
    )
    turn_pitches = [float(o.pitch_deg) for o in best_turn_obs if o.pitch_deg is not None]
    turn_yaws = [float(o.yaw_deg) for o in best_turn_obs if o.yaw_deg is not None]
    downward_toy_only = bool(
        not gaze_confirmed_target
        and not is_opposite
        and peak_delta < 25.0
        and len(turn_pitches) >= 2
        and min(turn_pitches) >= 15.0
        and float(np.median(turn_pitches)) >= 17.0
        and len(turn_yaws) >= 2
        and max(abs(y) for y in turn_yaws) <= 10.5
        and (baseline.yaw_deg is None or max(abs(y - float(baseline.yaw_deg)) for y in turn_yaws) < 14.0)
    )

    metrics = {
        "cue_text": cue_text,
        "cue_start_s": round(w_start, 3),
        "asr_start_s": round(cue.asr_start_s if cue.asr_start_s is not None else cue.start_s, 3) if cue is not None else None,
        "onset_status": cue.onset_status if cue is not None else "visual_pointing",
        "onset_shift_ms": cue.onset_shift_ms if cue is not None else None,
        "window_coverage": round(coverage, 3),
        "peak_delta_deg": round(peak_delta, 1),
        "already_on_target": already_on_target,
        "direction_match": (not is_opposite) if (target_sign is not None and best_latency is not None) else None,
        "max_toward_dyaw_deg": max_toward_dyaw,
        "max_away_dyaw_deg": max_away_dyaw,
        "gaze_target": gaze_d02,
        "headpose_recovery": recovery_meta,
        **pointing_metrics,
    }
    point_note = (
        f" (yetişkin işaret kolu: {pointing_det['side']}, {pointing_det['trigger_s']:.1f} sn)"
        if pointing_det is not None and pointing_det.get("side")
        else ""
    )

    if best_latency is not None and best_latency <= 7.5:
        if is_opposite:
            return CardFinding(
                code="D02",
                name="İşaret Edilen Hedefe Yönelme",
                status=STATUS_UNCERTAIN,
                start_s=w_start,
                end_s=w_end,
                confidence=0.45,
                explanation=(
                    f"'{cue_text}' uyaranı sonrası baş hareketi gözlendi ancak işaret edilen "
                    f"'{pointing_det['side']}' yönüyle tutarsız ({max_away_dyaw:.1f}° ters); sonuç belirsiz bırakıldı."
                ),
                metrics=metrics,
            )
        if no_toward_horizontal:
            return CardFinding(
                code="D02",
                name="İşaret Edilen Hedefe Yönelme",
                status=STATUS_NOT_OBSERVED,
                start_s=w_start,
                end_s=w_end,
                confidence=min(0.85, 0.48 + 0.35 * coverage),
                explanation=(
                    f"'{cue_text}' uyaranı sonrasında işaret edilen '{pointing_det['side']}' yönüne "
                    f"belirgin yatay baş yönelimi gözlenmedi (oyuncak içi küçük hareket {peak_delta:.1f}°, "
                    f"hedef yön Δyaw {max_toward_dyaw:.1f}°){point_note}."
                ),
                metrics=metrics,
            )
        if downward_toy_only:
            med_pitch = float(np.median(turn_pitches))
            return CardFinding(
                code="D02",
                name="İşaret Edilen Hedefe Yönelme",
                status=STATUS_NOT_OBSERVED,
                start_s=w_start,
                end_s=w_end,
                confidence=min(0.82, 0.45 + 0.35 * coverage),
                explanation=(
                    f"'{cue_text}' uyaranı sonrasında çocuk başını aşağıda oyuncakta tutmaya devam etti "
                    f"(ort. eğim {med_pitch:.1f}°, oyuncak içi hareket {peak_delta:.1f}°); uzak hedefe yönelim gözlenmedi{point_note}."
                ),
                metrics=metrics,
            )
        if gaze_d02 is not None and gaze_d02.get("yalniz_parmaga_bakti"):
            return CardFinding(
                code="D02",
                name="İşaret Edilen Hedefe Yönelme",
                status=STATUS_UNCERTAIN,
                start_s=w_start,
                end_s=w_end,
                latency_s=best_latency,
                confidence=0.52,
                explanation=(
                    f"'{cue_text}' uyaranı sonrası baş hareketi ({peak_delta:.1f}°) gözlendi ancak PaGE bakış "
                    "modeli çocuğun hedef yerine yalnızca yetişkinin işaret parmağına baktığını gösterdi; sonuç belirsiz bırakıldı."
                ),
                metrics=metrics,
            )
        if gaze_d02 is not None and gaze_d02.get("hedefe_ilk_bakis_s") is not None:
            cyc = " Hedeften yetişkine bakış dönüşü (3-noktalı ortak dikkat) de gözlendi." if gaze_d02.get("hedeften_yetiskine_dondu") else ""
            gaze_suffix = (
                f" PaGE bakış modeli çocuğun işaret doğrultusundaki hedefe baktığını doğruladı "
                f"(ilk hedef bakışı {gaze_d02['hedefe_ilk_bakis_s']:.2f} sn).{cyc}"
            )
        elif pointing_det is None:
            # K2 (D02): Yetişkinin fiziksel işaret yönü ve hedef bakışı doğrulanmadan
            # yalnızca sözel "bak" sonrası herhangi bir yöne baş dönüşünü kesin olumlu sayma.
            return CardFinding(
                code="D02",
                name="İşaret Edilen Hedefe Yönelme",
                status=STATUS_UNCERTAIN,
                start_s=w_start,
                end_s=min(w_end, w_start + best_latency + 2.5),
                latency_s=best_latency,
                confidence=0.48,
                explanation=(
                    f"'{cue_text}' sözel uyaranından {best_latency:.2f} sn sonra baş hareketi gözlendi "
                    f"({peak_delta:.1f}°), ancak yetişkinin fiziksel işaret yönü veya hedef bakış "
                    "kanıtı doğrulanamadığı için sonuç belirsiz bırakıldı."
                ),
                metrics=metrics,
            )
        else:
            gaze_suffix = " Not: kesin hedef nesne doğrulaması bakış modeliyle desteklenmelidir."
        if recovery_meta:
            gaze_suffix = " (Yan-profil yüz kaybı seçici 6DRepNet360 ile kurtarıldı.)" + gaze_suffix
        return CardFinding(
            code="D02",
            name="İşaret Edilen Hedefe Yönelme",
            status=STATUS_OBSERVED,
            start_s=w_start,
            end_s=min(w_end, w_start + best_latency + 2.5),
            latency_s=best_latency,
            confidence=min(0.92, 0.5 + 0.35 * coverage + (0.10 if gaze_d02 and gaze_d02.get("hedefe_ilk_bakis_s") is not None else 0.0)),
            explanation=(
                f"'{cue_text}' uyaranından {best_latency:.2f} sn sonra çocuğun baş yönelimi "
                f"gözlendi ({peak_delta:.1f}°){point_note}.{gaze_suffix}"
            ),
            metrics=metrics,
        )

    # Baş dönüşü profilde tek kareye düşse bile (ör. d02_shelf_1 50,6°) PaGE işaret hedefine bakışı doğruladıysa kabul et
    if gaze_d02 is not None and gaze_d02.get("hedefe_ilk_bakis_s") is not None and peak_delta >= min_turn_deg:
        g_lat = max(0.0, round(float(gaze_d02["hedefe_ilk_bakis_s"]) - w_start, 2))
        cyc = " Hedeften yetişkine bakış dönüşü de gözlendi." if gaze_d02.get("hedeften_yetiskine_dondu") else ""
        return CardFinding(
            code="D02",
            name="İşaret Edilen Hedefe Yönelme",
            status=STATUS_OBSERVED,
            start_s=w_start,
            end_s=min(w_end, float(gaze_d02["hedefe_ilk_bakis_s"]) + 2.5),
            latency_s=g_lat,
            confidence=0.82,
            explanation=(
                f"'{cue_text}' uyaranından {g_lat:.2f} sn sonra ({peak_delta:.1f}° baş dönüşü) "
                f"PaGE bakış modeli çocuğun işaret doğrultusundaki hedefe baktığını doğruladı{point_note}.{cyc}"
            ),
            metrics=metrics,
        )

    if already_on_target:
        return CardFinding(
            code="D02",
            name="İşaret Edilen Hedefe Yönelme",
            status=STATUS_UNCERTAIN,
            start_s=w_start,
            end_s=w_end,
            confidence=0.42,
            explanation=(
                f"Çocuk işaret başlamadan önce zaten '{pointing_det['side']}' yönüne dönüktü "
                f"(ön-bakış {baseline.yaw_deg:.1f}°); yeni hedefe yönelme belirsiz bırakıldı."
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

    remaining_video_d02_s = max(0.0, tracking.duration_s - w_start)
    metrics["remaining_video_s"] = round(remaining_video_d02_s, 2)
    metrics["required_window_s"] = round(window_s, 2)
    if remaining_video_d02_s < max(1.0, window_s - 0.1):
        return CardFinding(
            code="D02",
            name="İşaret Edilen Hedefe Yönelme",
            status=STATUS_NOT_ASSESSABLE,
            start_s=w_start,
            end_s=w_end,
            confidence=0.30,
            explanation=(
                f"'{cue_text}' uyaranı sonrası kalan kayıt süresi ({remaining_video_d02_s:.1f} sn) "
                f"gerekli {window_s:.0f} sn gözlem penceresini tamamlamadığı için olumsuz karar verilmedi."
            ),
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
    gaze_tracks: Optional[GazeTrackResult] = None,
) -> Optional[CardFinding]:
    """D03 — İstemek için işaret etme (Celil d03 düz-kol + Mustafa isaret.py 21-nokta parmak doğrulaması)."""
    if pose_tracks is None or not pose_tracks.has_child:
        return None

    from common import d03 as celil_d03, d06 as celil_d06, hands as celil_hands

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

    # Celil d03.contact_frames yaklaşımıyla el aletleştirme (hand-leading) kontrolü:
    # YALNIZCA işaret eden elin (best["side"]) gerçek işaret penceresinde ([ev_start-0.25, ev_end+0.25])
    # yetişkin eliyle temas etmesi el aletleştirme sayılır; boşta duran diğer elin diz/masa yakınlığı dışlanır.
    hand_leading = False
    p_wr = 9 if best["side"] == "sol" else 10
    p_i0 = max(0, int(round((ev_start - 0.25) * pfps)))
    p_i1 = min(pose_tracks.frame_count - 1, int(round((ev_end + 0.25) * pfps)))
    for adult_arr in pose_tracks.adults:
        cf_pt: list[bool] = []
        for fi in range(p_i0, p_i1 + 1):
            ck = pose_tracks.child[fi]
            ak = adult_arr[fi]
            hit = False
            if np.all(np.isfinite(ck[[5, 6, 11, 12, p_wr]])):
                sc = celil_d06.body_scale(ck)
                if sc > 1e-3:
                    for aw in (9, 10):
                        if np.all(np.isfinite(ak[aw])):
                            if float(np.linalg.norm(ck[p_wr] - ak[aw])) / sc <= celil_d03.CONTACT_DIST:
                                hit = True
                                break
            cf_pt.append(hit)
        if celil_d03._runs(cf_pt, pfps, celil_d03.CONTACT_MIN_S, 0.25):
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

    gaze_adult = child_gaze_at_adult_window(
        gaze_tracks,
        max(0.0, ev_start - 1.5),
        min(tracking.duration_s, ev_end + 2.5),
    )
    if gaze_adult and gaze_adult.get("gaze_confirmed"):
        gaze_coord = True

    metrics = {
        "gesture_type": "isaret_parmagi",
        "pointing_side": best["side"],
        "index_finger_hits": best["hits"],
        "mean_index_extension": best["mean_index_extension"],
        "direction_xy": [best["dir_x"], best["dir_y"]],
        "gaze_shift_observed": gaze_coord,
        "gaze_verification": gaze_adult,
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
    gaze_tracks: Optional[GazeTrackResult] = None,
) -> Optional[CardFinding]:
    """D05 — Paylaşmak için elindeki nesneyi gösterme (Celil common/d05 yönelim + teslim ayrımı)."""
    if pose_tracks is None or not pose_tracks.has_child or not pose_tracks.adults:
        return None

    from common import d03 as celil_d03, d05 as celil_d05, d06 as celil_d06, d07 as celil_d07, hands as celil_hands

    pfps = pose_tracks.sample_fps
    excluded: list[tuple[float, float]] = [
        (s.start_s - 1.0, s.start_s + 10.5) for s in stimuli if s.card_id == "D08"
    ]
    if d03_finding is not None:
        excluded.append((d03_finding.start_s - 1.5, d03_finding.end_s + 1.5))

    best_event: Optional[dict[str, Any]] = None
    win_half = max(1, int(round(0.6 * pfps)))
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
                if target is not None:
                    ang = celil_hands.angle_between(r["dir"], target - r["shoulder"])
                    straight_show = r["straight"] >= celil_d05.STRAIGHT_MIN and ang <= celil_d05.TOWARD_DEG
                    # Celil common/d05 RAISE_SHOW (≥ 1.0): küçük çocuklar nesneyi hafif bükülü dirsekle
                    # göğüs/yüz hizasına kaldırıp yetişkine doğru tutabilir (ör. kırmızı elma gösterme).
                    high_bent_show = (
                        r["raise_"] >= celil_d05.RAISE_SHOW
                        and r["straight"] >= 0.55
                        and ang <= celil_d05.TOWARD_DEG
                    )
                    if straight_show or high_bent_show:
                        ok = True
                        break
            toward_flags.append(ok)

        # Yalnız yetişkin bileğinin gerçekten hareket ederek nesneyi aldığı aktif teslim temaslarını dışla;
        # yanında kitap/masa üstünde sabit duran yetişkin eli çocuğun nesne göstermesini silmemelidir.
        cf_raw = celil_d03.contact_frames(pose_tracks.child, adult_arr)
        active_cf = [False] * len(cf_raw)
        for fi, is_c in enumerate(cf_raw):
            if not is_c or fi >= pose_tracks.frame_count:
                continue
            c_k = pose_tracks.child[fi]
            if not np.all(np.isfinite(c_k[[5, 6, 11, 12]])):
                continue
            s_c = max(1e-3, float(celil_d06.body_scale(c_k)))
            lo = max(0, fi - win_half)
            hi = min(pose_tracks.frame_count - 1, fi + win_half)
            adult_moved = False
            for aw_i in (9, 10):
                pts_a = [
                    adult_arr[j, aw_i]
                    for j in range(lo, hi + 1)
                    if np.all(np.isfinite(adult_arr[j, aw_i]))
                ]
                if len(pts_a) >= 2:
                    span = max(float(np.linalg.norm(p - pts_a[0])) for p in pts_a)
                    if span >= 0.45 * s_c:
                        adult_moved = True
                        break
            active_cf[fi] = adult_moved
        contact_runs = celil_d03._runs(active_cf, pfps, 0.30, 0.25)

        for a_i, b_i in celil_d03._runs(toward_flags, pfps, celil_d05.MIN_SHOW_S, 0.25):
            t0, t1 = a_i / pfps, b_i / pfps
            if any(w0 <= t0 <= w1 or w0 <= t1 <= w1 for w0, w1 in excluded):
                continue
            # Teslim/alma ayrımı (Celil d05): olay sonrası 2 sn içinde aktif yetişkin el teması varsa teslimdir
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
    gaze_adult = child_gaze_at_adult_window(
        gaze_tracks,
        max(0.0, ev_start - 1.5),
        min(tracking.duration_s, ev_end + 2.5),
    )
    metrics = {
        "adult_index": best_event["adult_index"],
        "duration_s": best_event["duration_s"],
        "handover_contact_excluded": True,
        "object_in_hand_verified": False,
        "gaze_verification": gaze_adult,
    }
    gaze_note = (
        f" Yetişkine bakış paylaşımı PaGE ile doğrulandı ({gaze_adult['first_hit_s']:.2f} sn)."
        if gaze_adult and gaze_adult.get("gaze_confirmed")
        else ""
    )
    return CardFinding(
        code="D05",
        name="Paylaşmak İçin Nesne Gösterme",
        status=STATUS_OBSERVED,
        start_s=ev_start,
        end_s=min(tracking.duration_s, ev_end + 1.5),
        confidence=0.76 if gaze_note else 0.68,
        explanation=(
            f"Çocuğun {ev_start:.1f}–{ev_end:.1f} sn aralığında kolunu yetişkine doğru uzatarak "
            f"teslim etmeden nesne gösterme hareketi yaptığı gözlendi.{gaze_note} "
            "(Eldeki nesne detayı insan doğrulamasıyla pekiştirilebilir.)"
        ),
        metrics=metrics,
    )


def _recover_d07_side_profile_vlm(
    tracking: SceneTrackingResult,
    pose_tracks: Optional[PoseTrackResult],
    gaze_tracks: Optional[GazeTrackResult],
    concurrent_calls: list[SpeechStimulus],
    *,
    video_path: Optional[str | Path],
    vlm_model: Optional[str],
    ollama_url: Optional[str] = None,
    vlm_fn: Optional[Any] = None,
    child_baseline: float = 0.0,
) -> Optional[CardFinding]:
    """90° yan-profil yetişkin (MediaPipe yüz kaybı) sahnelerinde sosyal gülümseme karşılığını VLM ile kurtarır.

    Yalnız çocuk nötr ifadeden (< 0.22) güçlü gülümsemeye (>= 0.48, artış >= 0.30) geçerken doğrudan
    iskeletle tespit edilen yetişkine baktığında tetiklenir ve yetişkinin gerçekten gülümsediğini
    yerel VLM ile doğrular (yetişkin nötrse asla sahte D07 üretmez).
    """
    if (
        video_path is None
        or (vlm_model is None and vlm_fn is None)
        or tracking.child_track is None
        or pose_tracks is None
        or not pose_tracks.adults
    ):
        return None

    obs_list = [o for o in tracking.child_track.observations if o.smile_score is not None]
    if len(obs_list) < 8:
        return None

    cb = tracking.child_track.anchor_bbox
    child_cx = 0.5 * (cb[0] + cb[2])
    adult_xs = [float(ax) for ax in pose_tracks.adult_anchors_x if abs(float(ax) - child_cx) >= 0.08]
    if not adult_xs:
        return None

    # Çocuğun güçlü gülümseme patlamalarını topla (bazal + 0.28 ve >= 0.48)
    sm_thr = max(0.48, child_baseline + 0.28)
    bursts: list[tuple[float, float, float, float]] = []  # (start_s, end_s, peak_t, peak_val)
    r_start: Optional[float] = None
    r_peak_t = 0.0
    r_peak = 0.0
    for o in obs_list:
        sc = float(o.smile_score or 0.0)
        if sc >= sm_thr:
            if r_start is None:
                r_start = o.time_s
                r_peak_t = o.time_s
                r_peak = sc
            elif sc > r_peak:
                r_peak = sc
                r_peak_t = o.time_s
        else:
            if r_start is not None:
                if (o.time_s - r_start) >= 0.40:
                    bursts.append((r_start, o.time_s, r_peak_t, r_peak))
                r_start = None
                r_peak = 0.0
    if r_start is not None and obs_list:
        if (obs_list[-1].time_s - r_start) >= 0.40:
            bursts.append((r_start, obs_list[-1].time_s, r_peak_t, r_peak))

    if not bursts:
        return None

    # Sosyal yönelim ve nötr başlangıç puanlaması
    scored_cands: list[tuple[float, float, float, float, float, float, int]] = []
    for bs, be, pk_t, pk_v in bursts:
        if any(c.start_s - 2.0 <= bs <= c.start_s + 3.0 for c in concurrent_calls):
            continue
        pre_obs = _window_obs(tracking.child_track, max(0.0, bs - 3.5), max(0.0, bs - 0.25))
        pre_sm = [o.smile_score for o in pre_obs if o.smile_score is not None]
        if pre_sm and min(pre_sm) > 0.24:
            continue
        soc_obs = _window_obs(tracking.child_track, max(0.0, bs - 2.0), min(tracking.duration_s, be + 1.5))
        gaze_hits = 0
        if gaze_tracks is not None:
            gw = child_gaze_at_adult_window(gaze_tracks, max(0.0, bs - 2.5), min(tracking.duration_s, be + 1.5))
            if gw is not None:
                gaze_hits = int(gw.get("adult_hits", 0))
        best_ax = adult_xs[0]
        best_tw = 0
        for ax in adult_xs:
            sgn = 1.0 if ax > child_cx else -1.0
            tw = sum(
                1 for o in soc_obs
                if o.yaw_deg is not None
                and (o.yaw_deg * sgn) >= 16.0
                and (o.pitch_deg is None or o.pitch_deg <= 18.0)
            )
            if tw > best_tw:
                best_tw = tw
                best_ax = ax
        if gaze_hits < 1 and best_tw < 2:
            continue
        score = pk_v + 0.4 * min(5, gaze_hits) + 0.2 * min(6, best_tw)
        scored_cands.append((score, bs, be, pk_t, pk_v, best_ax, gaze_hits))

    if not scored_cands:
        return None
    scored_cands.sort(key=lambda x: x[0], reverse=True)

    w = max(1, tracking.video_width)
    h = max(1, tracking.video_height)
    for _, bs, be, pk_t, pk_v, target_ax, gaze_hits in scored_cands[:2]:
        x_lo = max(0.0, min(child_cx, target_ax) - 0.16)
        x_hi = min(1.0, max(child_cx, target_ax) + 0.16)
        y_lo = max(0.0, min(cb[1], 0.10) - 0.06)
        y_hi = min(1.0, max(cb[3] + 0.22, 0.72))
        pair_crop = (int(x_lo * w), int(y_lo * h), int(x_hi * w), int(y_hi * h))
        t_samples = [
            round(max(0.0, bs - 1.5), 2),
            round(bs, 2),
            round(pk_t, 2),
            round(min(tracking.duration_s - 0.2, max(be, pk_t + 1.2)), 2),
        ]
        vlm_res = verify_d07_reciprocal_smile_vlm(
            video_path,
            t_samples,
            pair_crop,
            model_name=vlm_model,
            base_url=ollama_url,
            vlm_fn=vlm_fn,
        )
        if vlm_res and vlm_res.get("confirmed"):
            delta = pk_v - child_baseline
            w_start = max(0.0, bs - 1.5)
            w_end = min(tracking.duration_s, max(be + 1.0, w_start + 6.0))
            return CardFinding(
                code="D07",
                name="Gülümsemeye Karşılık Verme",
                status=STATUS_OBSERVED,
                start_s=w_start,
                end_s=w_end,
                latency_s=max(0.0, round(pk_t - w_start, 2)),
                confidence=min(0.86, 0.55 + 0.30 * float(vlm_res.get("confidence", 0.7))),
                explanation=(
                    f"Yan profildeki yetişkinin sıcak gülümsemesi ({w_start:.1f}–{w_end:.1f} sn) yerel VLM ile "
                    f"doğrulandı ve çocukta bakış eşlikli karşılık gülümseme ölçüldü "
                    f"(tepe skor {pk_v:.2f}, bazal artış +{delta:.2f})."
                ),
                metrics={
                    "adult_id": "pose_side_profile_adult",
                    "child_baseline_smile": round(child_baseline, 3),
                    "child_peak_smile": round(pk_v, 3),
                    "child_smile_delta": round(delta, 3),
                    "social_engaged": True,
                    "gaze_adult_hits": gaze_hits,
                    "side_profile_vlm_recovery": vlm_res,
                },
            )
    return None


def evaluate_d07(
    tracking: SceneTrackingResult,
    *,
    stimuli: Optional[list[SpeechStimulus]] = None,
    gaze_tracks: Optional[GazeTrackResult] = None,
    pose_tracks: Optional[PoseTrackResult] = None,
    video_path: Optional[str | Path] = None,
    vlm_model: Optional[str] = None,
    ollama_url: Optional[str] = None,
    vlm_fn: Optional[Any] = None,
    adult_smile_threshold: float = 0.48,
    adult_delta_threshold: float = 0.14,
    child_smile_threshold: float = 0.34,
    child_soft_threshold: float = 0.22,
    response_window_s: float = 6.0,
) -> Optional[CardFinding]:
    """D07 — Gülümsemeye karşılık verme (MediaPipe blendshape + sosyal yönelim/bakış + yan-profil VLM kurtarma)."""
    if tracking.child_track is None:
        return None

    # D01/D02 sözel çağrısı ile eşzamanlı yetişkin gülümsemesi izole D07 denemesi değildir
    concurrent_calls = [s for s in (stimuli or []) if s.card_id in ("D01", "D02")]
    child_all_smiles = [o.smile_score for o in tracking.child_track.observations if o.smile_score is not None]
    child_baseline = float(np.percentile(child_all_smiles, 35)) if child_all_smiles else 0.0
    child_cx = 0.5 * (tracking.child_track.anchor_bbox[0] + tracking.child_track.anchor_bbox[2])

    if not tracking.adult_tracks:
        return _recover_d07_side_profile_vlm(
            tracking,
            pose_tracks,
            gaze_tracks,
            concurrent_calls,
            video_path=video_path,
            vlm_model=vlm_model,
            ollama_url=ollama_url,
            vlm_fn=vlm_fn,
            child_baseline=child_baseline,
        )

    # Tüm yetişkinlerde bazal üstü belirgin gülümseme epizodlarını topla (en fazla 1'ine körlemesine kilitlenme!)
    episodes: list[tuple[float, float, float, str, float]] = []  # (start_s, end_s, peak_smile, adult_id, adult_cx)
    for adult in tracking.adult_tracks:
        smiles = [o.smile_score for o in adult.observations if o.smile_score is not None]
        if len(smiles) < 8:
            continue
        adult_cx = 0.5 * (adult.anchor_bbox[0] + adult.anchor_bbox[2])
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
                    overlaps_call = any(c.start_s - 1.5 <= run_start <= c.start_s + 2.5 for c in concurrent_calls)
                    if dur >= 0.45 and not overlaps_call:
                        episodes.append((run_start, obs.time_s, run_peak, adult.person_id, adult_cx))
                    run_start = None
                    run_peak = 0.0
        if run_start is not None and adult.observations:
            end_t = adult.observations[-1].time_s
            dur = end_t - run_start
            overlaps_call = any(c.start_s - 1.5 <= run_start <= c.start_s + 2.5 for c in concurrent_calls)
            if dur >= 0.45 and not overlaps_call:
                episodes.append((run_start, end_t, run_peak, adult.person_id, adult_cx))

    if not episodes:
        return _recover_d07_side_profile_vlm(
            tracking,
            pose_tracks,
            gaze_tracks,
            concurrent_calls,
            video_path=video_path,
            vlm_model=vlm_model,
            ollama_url=ollama_url,
            vlm_fn=vlm_fn,
            child_baseline=child_baseline,
        )

    def _score_episode(ep: tuple[float, float, float, str, float]) -> tuple[float, dict[str, Any]]:
        es, ee, a_peak, a_id, a_cx = ep
        we = min(tracking.duration_s, es + response_window_s)
        c_win = _window_obs(tracking.child_track, es, we)
        c_pre = _window_obs(tracking.child_track, max(0.0, es - 2.0), es - 0.1)
        c_soc = _window_obs(tracking.child_track, max(0.0, es - 4.0), we)

        pre_sm = [o.smile_score for o in c_pre if o.smile_score is not None]
        win_sm = [o.smile_score for o in c_win if o.smile_score is not None]
        already_smiling = (len(pre_sm) >= 3 and float(np.median(pre_sm)) >= 0.50)

        # Sosyal yönelim: çocuk gülümseyen yetişkine baktı mı? (PaGE yetişkin bakışı VEYA baş yaw/pitch yönelimi)
        gaze_hits = 0
        if gaze_tracks is not None:
            gw = child_gaze_at_adult_window(gaze_tracks, max(0.0, es - 4.0), we)
            if gw is not None:
                gaze_hits = int(gw.get("adult_hits", 0))

        adult_sign = -1.0 if a_cx < child_cx - 0.05 else (1.0 if a_cx > child_cx + 0.05 else 0.0)
        toward_frames = 0
        for o in c_soc:
            if o.yaw_deg is not None and adult_sign != 0.0:
                if (o.yaw_deg * adult_sign) >= 18.0 and (o.pitch_deg is None or o.pitch_deg <= 15.0):
                    toward_frames += 1
        win_pitches = [o.pitch_deg for o in c_win if o.pitch_deg is not None]
        win_toward = sum(
            1 for o in c_win
            if o.yaw_deg is not None and adult_sign != 0.0
            and (o.yaw_deg * adult_sign) >= 18.0
            and (o.pitch_deg is None or o.pitch_deg <= 15.0)
        )
        looking_down_only = (
            gaze_hits == 0
            and win_toward < 2
            and len(win_pitches) >= 3
            and float(np.median(win_pitches)) >= 16.0
        )

        # Çocuk bu sosyal etkileşimde nötrden (<0.15) gülümsemeye geçti mi? (es - 3.5s .. es)
        # Çocuk yetişkin gülümsemeden 3.5+ sn öncesinden beri aralıksız gülümsüyorsa (min > 0.15)
        # bu gerçek bir karşılık başlangıcı değildir.
        c_lead = _window_obs(tracking.child_track, max(0.0, es - 3.5), es + 0.25)
        lead_sm = [o.smile_score for o in c_lead if o.smile_score is not None]
        had_neutral_onset = (not already_smiling) or (len(lead_sm) >= 4 and min(lead_sm) <= 0.15)
        social_engaged = (gaze_hits >= 1) or (toward_frames >= 3)

        score = a_peak
        if social_engaged:
            score += 2.0
        if not looking_down_only:
            score += 1.0
        if had_neutral_onset:
            score += 2.0
        else:
            score -= 2.5
        if already_smiling and looking_down_only:
            score -= 2.0
        if win_sm and max(win_sm) >= child_smile_threshold:
            score += 0.5

        # Sosyal karşılıklılık başlangıcı (yetişkin profilde iken çocuk dönüp gülümsemeye başladıysa pencere başını kapsa)
        eff_start = es
        if social_engaged and already_smiling and had_neutral_onset:
            for o in c_soc:
                if o.smile_score is not None and o.smile_score >= child_smile_threshold and o.time_s < es:
                    eff_start = max(0.0, o.time_s - 0.5)
                    break

        return score, {
            "eff_start": eff_start,
            "gaze_adult_hits": gaze_hits,
            "toward_adult_frames": toward_frames,
            "looking_down_only": looking_down_only,
            "already_smiling_pre": already_smiling,
            "social_engaged": social_engaged,
        }

    scored = [(_score_episode(ep), ep) for ep in episodes]
    scored.sort(key=lambda item: item[0][0], reverse=True)
    (_, best_meta), best_episode = scored[0]

    # Tek aday bile olsa çocuk tamamen yere bakıyorsa ve zaten önceden gülümsüyorsa sahte D07 üretme
    if best_meta["looking_down_only"] and best_meta["already_smiling_pre"] and not best_meta["social_engaged"]:
        return _recover_d07_side_profile_vlm(
            tracking,
            pose_tracks,
            gaze_tracks,
            concurrent_calls,
            video_path=video_path,
            vlm_model=vlm_model,
            ollama_url=ollama_url,
            vlm_fn=vlm_fn,
            child_baseline=child_baseline,
        )

    ep_start, ep_end, adult_peak, adult_id, _ = best_episode
    eff_start = float(best_meta["eff_start"])
    w_end = min(tracking.duration_s, max(ep_start + response_window_s, eff_start + response_window_s))
    child_obs = _window_obs(tracking.child_track, eff_start, w_end)
    expected = max(1.0, (w_end - eff_start) * tracking.sample_fps)
    coverage = min(1.0, len(child_obs) / expected)

    if len(child_obs) < 4 or coverage < 0.35:
        return CardFinding(
            code="D07",
            name="Gülümsemeye Karşılık Verme",
            status=STATUS_NOT_ASSESSABLE,
            start_s=eff_start,
            end_s=w_end,
            explanation=(
                f"Yetişkinde gülümseme ({ep_start:.1f} sn) gözlendi ancak bu aralıkta çocuk yüzü "
                f"görünürlüğü yetersiz (%{round(coverage * 100)}); karşılık değerlendirilemedi."
            ),
            metrics={"adult_id": adult_id, "adult_peak_smile": round(adult_peak, 3), "child_coverage": round(coverage, 3)},
        )

    window_smiles = [(o.time_s, o.smile_score) for o in child_obs if o.smile_score is not None]
    if not window_smiles:
        return CardFinding(
            code="D07",
            name="Gülümsemeye Karşılık Verme",
            status=STATUS_NOT_ASSESSABLE,
            start_s=eff_start,
            end_s=w_end,
            explanation="Çocuk yüzünde gülümseme ifadesi ölçülemedi.",
            metrics={"adult_id": adult_id, "child_coverage": round(coverage, 3)},
        )

    peak_t, child_peak = max(window_smiles, key=lambda x: x[1])
    delta = child_peak - child_baseline
    abs_yaws = [abs(o.yaw_deg) for o in child_obs if o.yaw_deg is not None]
    median_abs_yaw = float(np.median(abs_yaws)) if abs_yaws else 0.0
    metrics = {
        "adult_id": adult_id,
        "adult_peak_smile": round(adult_peak, 3),
        "child_baseline_smile": round(child_baseline, 3),
        "child_peak_smile": round(child_peak, 3),
        "child_smile_delta": round(delta, 3),
        "child_coverage": round(coverage, 3),
        "child_median_abs_yaw_deg": round(median_abs_yaw, 1),
        "social_engaged": best_meta["social_engaged"],
        "gaze_adult_hits": best_meta["gaze_adult_hits"],
        "toward_adult_frames": best_meta["toward_adult_frames"],
    }

    if child_peak >= child_smile_threshold and delta >= 0.10:
        return CardFinding(
            code="D07",
            name="Gülümsemeye Karşılık Verme",
            status=STATUS_OBSERVED,
            start_s=eff_start,
            end_s=w_end,
            latency_s=max(0.0, peak_t - eff_start),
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
            start_s=eff_start,
            end_s=w_end,
            confidence=0.45,
            explanation=(
                f"Yetişkinin gülümsemesi sonrası çocukta hafif/sınırda gülümseme değişimi "
                f"({child_peak:.2f}) ölçüldü; kesin karşılık belirsiz bırakıldı."
            ),
            metrics=metrics,
        )

    # Düşük görünürlükte veya çocuk yan profildeyken (|yaw| > 35°) "gülümsemedi" diye Kırmızı üretme
    if coverage < 0.50 or median_abs_yaw > 35.0:
        return CardFinding(
            code="D07",
            name="Gülümsemeye Karşılık Verme",
            status=STATUS_NOT_ASSESSABLE,
            start_s=ep_start,
            end_s=w_end,
            confidence=0.40,
            explanation=(
                f"Yetişkinin gülümsemesi ({ep_start:.1f} sn) sırasında çocuk yüzü yan profilde veya düşük "
                f"görünürlükte kaldığı için (kapsama %{round(coverage * 100)}, |yaw| {median_abs_yaw:.1f}°) "
                "karşılık gülümseme güvenle değerlendirilemedi."
            ),
            metrics=metrics,
        )

    # D07 geçerlilik koşulu: çocuk yetişkinin yüzüne hiç bakmadıysa (PaGE yetişkin bakışı = 0 ve
    # yetişkine baş yönelimi = 0), görmediği sessiz gülümseme için sahte Kırmızı (not_observed) üretme!
    has_orientation_evidence = (gaze_tracks is not None) or any(o.yaw_deg is not None for o in child_obs)
    if has_orientation_evidence and not best_meta["social_engaged"]:
        return None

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
    max_y_diff: float = 0.28,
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
    vlm_model: Optional[str] = None,
    ollama_url: Optional[str] = None,
    vlm_adult_fn: Optional[Any] = None,
    vlm_child_fn: Optional[Any] = None,
    window_s: float = 10.0,
) -> Optional[CardFinding]:
    """D06 — Basit motor hareketi taklit etme (el çırpma; ön+yan profil 12 Hz + yerel VLM doğrulama)."""
    if pose_tracks is None or not pose_tracks.has_child or not pose_tracks.adults:
        return None

    from common import d06 as celil_d06

    use_refine = (
        video_path is not None
        and pose_model_path is not None
        and Path(pose_model_path).is_file()
        and tracking.child_track is not None
    )
    has_vlm = video_path is not None and (vlm_model is not None or vlm_adult_fn is not None)

    # Tüm yetişkin aday el çırpma dizilerini topla (hem yan profil hem ön yüz açılma/kapanma eşikleriyle)
    candidate_models: list[dict[str, Any]] = []

    def _collect_adult_bursts(a_arr: np.ndarray, afps: float, t_off: float, a_idx: int, ax: float) -> None:
        a_gaps = [_d06_hand_gap(k, raised_min=0.42, max_y_diff=0.28) for k in a_arr]
        side_claps, _ = _d06_detect_claps_series(
            a_gaps, afps, open_gap=0.42, close_gap=0.31, min_drop=0.14, t_offset=t_off
        )
        # Ön-yüz yetişkinlerde avuç teması 0.50–0.68, açılma ≥ 1.05 bandındadır (afc84bd2 baba gibi)
        front_claps, _ = _d06_detect_claps_series(
            a_gaps, afps, open_gap=1.05, close_gap=0.68, min_drop=0.32, t_offset=t_off
        )
        all_claps = sorted(set(side_claps) | set(front_claps))
        eff_min_raised = 0.46 if has_vlm else 0.53
        bursts = [
            b for b in _d06_group_bursts(all_claps, max_gap_s=0.90)
            if len(b) >= 2
            and (b[-1] - b[0]) >= 0.30
            and _d06_burst_has_real_opening(
                a_gaps, afps, t_off, b[0], b[-1], frames=a_arr, min_peak_raised=eff_min_raised
            )
        ]
        found_any = False
        for b in bursts:
            found_any = True
            candidate_models.append({
                "adult_idx": a_idx,
                "adult_anchor_x": ax,
                "m0": b[0],
                "m1": b[-1],
                "adult_claps": len(b),
                "adult_clap_times": b,
                "source": "pose_claps",
            })
        # 90° yan profilde iki el üst üste bindiğinden 2B gap salınımı bastırılabilir (0110fa82 anne gibi);
        # yerel VLM aktifse güçlü simetrik göğüs-hizası el kaldırma penceresini VLM doğrulamasına aday göster.
        if not found_any and has_vlm and len(a_arr) >= int(1.0 * afps):
            raised_vals: list[float] = []
            ydiff_vals: list[float] = []
            valid_ts: list[float] = []
            for idx_f, k in enumerate(a_arr):
                if np.all(np.isfinite(k[[5, 6, 9, 10, 11, 12]])):
                    hip_y = float((k[11][1] + k[12][1]) / 2.0)
                    sh_y = float((k[5][1] + k[6][1]) / 2.0)
                    torso = max(1e-3, hip_y - sh_y)
                    r = (hip_y - max(float(k[9][1]), float(k[10][1]))) / torso
                    yd = abs(float(k[9][1]) - float(k[10][1])) / torso
                    if r >= 0.44 and yd <= 0.22:
                        raised_vals.append(r)
                        ydiff_vals.append(yd)
                        valid_ts.append(round(t_off + idx_f / afps, 3))
            if (
                len(valid_ts) >= max(6, int(0.8 * afps))
                and max(raised_vals) >= 0.46
                and (valid_ts[-1] - valid_ts[0]) >= 0.80
                and float(np.median(ydiff_vals)) <= 0.18
            ):
                candidate_models.append({
                    "adult_idx": a_idx,
                    "adult_anchor_x": ax,
                    "m0": valid_ts[0],
                    "m1": min(valid_ts[-1], valid_ts[0] + 3.5),
                    "adult_claps": 2,
                    "adult_clap_times": [valid_ts[0], valid_ts[-1]],
                    "source": "side_profile_vlm_candidate",
                })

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
        for (_, _, a_idx, ax), (t_off, afps, a_arr) in zip(cands, batch_results):
            if len(a_arr) < 4:
                continue
            _collect_adult_bursts(a_arr, afps, t_off, a_idx, ax)
    else:
        # Doğrudan sentetik veya yüksek FPS iskelet serisi (birim testleri)
        pfps = pose_tracks.sample_fps
        for a_idx, a_arr in enumerate(pose_tracks.adults):
            ax = pose_tracks.adult_anchors_x[a_idx] if a_idx < len(pose_tracks.adult_anchors_x) else 0.5
            _collect_adult_bursts(a_arr, pfps, 0.0, a_idx, ax)

    if not candidate_models:
        return None

    # Çocukların kaba iskeletinde model sonrası el kaldırma/çırpma aktivitesine göre adayları önceliklendir
    def _child_post_activity_score(m1_s: float) -> float:
        pfps_c = pose_tracks.sample_fps
        i0 = min(pose_tracks.frame_count, max(0, int(round(m1_s * pfps_c))))
        i1 = min(pose_tracks.frame_count, int(round(min(tracking.duration_s, m1_s + window_s) * pfps_c)))
        if i1 <= i0:
            return 0.0
        gaps_c = [_d06_hand_gap(k, raised_min=0.50, max_y_diff=0.28) for k in pose_tracks.child[i0:i1]]
        raised_hits = sum(1 for g in gaps_c if np.isfinite(g))
        return float(raised_hits) / max(1.0, pfps_c)

    for cm in candidate_models:
        cm["child_post_raised_s"] = round(_child_post_activity_score(float(cm["m1"])), 2)

    candidate_models.sort(
        key=lambda c: (
            1 if c["child_post_raised_s"] >= 0.45 else 0,
            1 if c["source"] == "pose_claps" else 0,
            c["child_post_raised_s"],
            c["adult_claps"],
        ),
        reverse=True,
    )

    def _adult_crop_for(ax: float) -> tuple[int, int, int, int]:
        fw = max(1, tracking.video_width)
        fh = max(1, tracking.video_height)
        x1 = max(0, int((ax - 0.22) * fw))
        x2 = min(fw, int((ax + 0.22) * fw))
        y1 = max(0, int(0.05 * fh))
        y2 = min(fh, int(0.88 * fh))
        return (x1, y1, x2, y2)

    def _child_crop() -> Optional[tuple[int, int, int, int]]:
        if tracking.child_track is None:
            return None
        fw = max(1, tracking.video_width)
        fh = max(1, tracking.video_height)
        cb = tracking.child_track.anchor_bbox
        cx = 0.5 * (cb[0] + cb[2])
        cy = 0.5 * (cb[1] + cb[3])
        return (
            max(0, int((cx - 0.20) * fw)),
            max(0, int((cy - 0.14) * fh)),
            min(fw, int((cx + 0.20) * fw)),
            min(fh, int((cy + 0.45) * fh)),
        )

    best_model: Optional[dict[str, Any]] = None
    vlm_adult_meta: Optional[dict[str, Any]] = None
    if has_vlm:
        # Yerel VLM ile ilk 3 adayı sırayla denetle: kutu açma / çene yaslama gibi sahte poz sıçramalarını ele!
        for cm in candidate_models[:3]:
            am0, am1 = float(cm["m0"]), float(cm["m1"])
            span = max(0.8, am1 - am0)
            t0_v = max(0.0, am0 - 0.25)
            t1_v = min(tracking.duration_s - 0.1, am0 + min(3.2, span + 0.25))
            a_times = [round(t0_v + (t1_v - t0_v) * i / 3.0, 2) for i in range(4)]
            v_ad = verify_d06_adult_clapping_vlm(
                video_path,
                a_times,
                _adult_crop_for(float(cm["adult_anchor_x"])),
                model_name=vlm_model,
                base_url=ollama_url,
                vlm_fn=vlm_adult_fn,
            )
            if v_ad is None:
                if cm["source"] == "pose_claps":
                    best_model = cm
                    break
                continue
            if v_ad.get("adult_clapping"):
                best_model = cm
                vlm_adult_meta = v_ad
                break
            # VLM yetişkinin el çırpmadığını açıkça bildirdiyse (kutu açma/çene yaslama) bu adayı reddet!
            if float(v_ad.get("confidence", 0.0)) >= 0.55:
                continue
            if cm["source"] == "pose_claps":
                best_model = cm
                vlm_adult_meta = v_ad
                break
    else:
        pose_only = [c for c in candidate_models if c["source"] == "pose_claps"]
        best_model = pose_only[0] if pose_only else None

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

    # Çocuk iskeleti el çırpmayı kesinleştiremediyse (ör. hızlı çırpma / ön-yan açı kaybı) yerel VLM ile çocuk penceresini doğrula
    vlm_child_meta: Optional[dict[str, Any]] = None
    if validity == "gecerli" and imitation != "el_cirpti" and video_path is not None and (vlm_model is not None or vlm_child_fn is not None):
        # Çocuğun ellerinin en kalkık olduğu 3 sn'lik alt pencereyi seç (yoksa m1+1.5..m1+6.5)
        raised_ts = [round(c_off + i / cfps, 2) for i, g in enumerate(c_gaps) if np.isfinite(g) and (c_off + i / cfps) > m1]
        if len(raised_ts) >= 4:
            ct0 = max(m1 + 0.2, raised_ts[0])
            ct1 = min(w_end - 0.1, max(ct0 + 1.5, min(raised_ts[-1], ct0 + 4.0)))
        else:
            ct0 = min(w_end - 0.5, m1 + 1.5)
            ct1 = min(w_end - 0.1, m1 + 6.5)
        if ct1 > ct0 + 0.3:
            c_times = [round(ct0 + (ct1 - ct0) * i / 3.0, 2) for i in range(4)]
            v_ch = verify_d06_child_clapping_vlm(
                video_path,
                c_times,
                _child_crop(),
                model_name=vlm_model,
                base_url=ollama_url,
                vlm_fn=vlm_child_fn,
            )
            if v_ch is not None:
                vlm_child_meta = v_ch
                if v_ch.get("child_clapping") and float(v_ch.get("confidence", 0.0)) >= 0.65:
                    imitation = "el_cirpti"
                    latency_s = round(max(0.2, ct0 - m1), 2)

    metrics = {
        "adult_index": a_idx,
        "adult_claps": best_model["adult_claps"],
        "adult_model_source": best_model.get("source"),
        "model_start_s": m0,
        "model_end_s": m1,
        "child_claps": len(after),
        "condition": condition,
        "validity": validity,
        "notes": notes,
        "vlm_adult_verification": vlm_adult_meta,
        "vlm_child_verification": vlm_child_meta,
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
        vlm_note = " (yerel VLM doğrulamalı)" if (vlm_adult_meta or vlm_child_meta) else ""
        c_cnt_txt = f"{len(after)} kez" if len(after) >= 2 else "VLM görsel doğrulamalı"
        return CardFinding(
            code="D06",
            name="Basit Motor Hareketi Taklit Etme",
            status=STATUS_OBSERVED,
            start_s=m0,
            end_s=w_end,
            latency_s=latency_s,
            confidence=0.82 if vlm_note else 0.80,
            explanation=(
                f"Yetişkinin el çırpmasını ({best_model['adult_claps']} kez, {m0:.1f}–{m1:.1f} sn) "
                f"takiben çocukta el çırpma taklidi gözlendi ({c_cnt_txt}"
                + (f", gecikme {latency_s:.2f} sn){vlm_note}." if latency_s is not None else f"){vlm_note}.")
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
    vlm_model: Optional[str] = None,
    ollama_url: Optional[str] = None,
    vlm_fn: Optional[Any] = None,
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
        "instruction_start_s": round(cmd.start_s, 3),
        "asr_start_s": round(cmd.asr_start_s if cmd.asr_start_s is not None else cmd.start_s, 3),
        "onset_status": cmd.onset_status,
        "onset_shift_ms": cmd.onset_shift_ms,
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

    # Sıkı bilek-bilek teması (≤ 0.6×ölçek) büyük oyuncak (araba vb.) tesliminde kaçtıysa ve belirgin
    # motor tepki varsa (peak_motion >= 1.8), yerel VLM ile el-ele teslimi doğrula (a9a039f9 gibi).
    if vlm_model is not None or vlm_fn is not None:
        fw, fh = max(1, tracking.video_width), max(1, tracking.video_height)
        scene_crop = (int(0.05 * fw), int(0.15 * fh), int(0.95 * fw), int(0.96 * fh))
        t_span = max(2.0, w_end - cmd.end_s)
        v_times = [round(min(tracking.duration_s - 0.1, cmd.end_s + t_span * f), 2) for f in (0.10, 0.38, 0.66, 0.90)]
        vlm_res = verify_d08_handover_vlm(
            video_path,
            v_times,
            cmd.text,
            scene_crop,
            model_name=vlm_model,
            base_url=ollama_url,
            vlm_fn=vlm_fn,
        )
        if vlm_res is not None:
            metrics["vlm_handover_verification"] = vlm_res
            if vlm_res.get("confirmed"):
                lat = max(0.0, round(peak_t - cmd.end_s, 2))
                return CardFinding(
                    code="D08",
                    name="Sözel Yönergeyi Yerine Getirme",
                    status=STATUS_OBSERVED,
                    start_s=w_start,
                    end_s=w_end,
                    latency_s=lat,
                    confidence=min(0.84, 0.55 + 0.30 * float(vlm_res.get("confidence", 0.7))),
                    explanation=(
                        f"'{cmd.text}' yönergesinden sonra jestsiz sözel komutu izleyen nesne teslimi "
                        f"yerel VLM ile doğrulandı ({vlm_res.get('object_transferred', 'nesne')})."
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
            # Yatay/perspektif masa veya yer kâğıdı (en >= boy * 1.50) kare ahşap küpleri (1.20) ve peluşları eler
            if 1.50 <= aspect <= 8.0 and bh >= 10 and rectangularity >= 0.45:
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
    pose_tracks: Optional[PoseTrackResult] = None,
    paper_boxes_gdino: Optional[list[list[float]]] = None,
    vlm_model: Optional[str] = None,
    ollama_url: Optional[str] = None,
    vlm_fn: Optional[Any] = None,
    sample_interval_s: float = 1.5,
    ink_de: float = 18.0,
    confirm_n: int = 2,
    min_final_ink_frac: float = 0.04,
) -> Optional[CardFinding]:
    """D10 — Kalemle kendiliğinden karalama yapma (Lab ΔE + Grounding DINO kâğıt + çocuk eli ziyareti + yerel VLM)."""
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
            first_frame = frame
            break

        # 1) Grounding DINO'nun anlamsal beyaz kâğıt kutularını ÖNCE ekle (güneşli beyaz halı
        #    Lab yamalarının gerçek kâğıdı deduplikasyonla yutmasını önler — ör. a9a039f9).
        if first_frame is not None and paper_boxes_gdino:
            fh, fw = first_frame.shape[:2]
            for gb in paper_boxes_gdino:
                if len(gb) != 4:
                    continue
                gx1, gy1, gx2, gy2 = float(gb[0]), float(gb[1]), float(gb[2]), float(gb[3])
                gw, gh = gx2 - gx1, gy2 - gy1
                px, py = max(2, int(gw * 0.06)), max(1, int(gh * 0.06))
                bx = max(0, int(gx1) + px)
                by = max(0, int(gy1) + py)
                bw = min(fw - bx, int(gw) - 2 * px)
                bh = min(fh - by, int(gh) - 2 * py)
                if bw < 20 or bh < 10:
                    continue
                paper_boxes.append((bx, by, bw, bh))

        # 2) Klasik Lab beyaz kâğıt adaylarını (GDINO kutularıyla çakışmayanları) ekle
        if first_frame is not None:
            for cand_box in detect_white_paper_rois(first_frame, exclude_face_boxes=face_boxes, max_candidates=4):
                dup = False
                for prev in paper_boxes:
                    ix1, iy1 = max(cand_box[0], prev[0]), max(cand_box[1], prev[1])
                    ix2 = min(cand_box[0] + cand_box[2], prev[0] + prev[2])
                    iy2 = min(cand_box[1] + cand_box[3], prev[1] + prev[3])
                    inter = max(0, ix2 - ix1) * max(0, iy2 - iy1)
                    denom = min(cand_box[2] * cand_box[3], prev[2] * prev[3])
                    if denom > 0 and inter / denom >= 0.45:
                        dup = True
                        break
                if not dup:
                    paper_boxes.append(cand_box)

        if not paper_boxes or first_frame is None:
            return None

        candidates = []
        for box in paper_boxes:
            x, y, bw, bh = box
            ref_lab = _bgr_to_lab(first_frame[y:y + bh, x:x + bw])
            ref_chroma = np.hypot(ref_lab[..., 1], ref_lab[..., 2])
            paper_mask = (ref_lab[..., 0] >= 68.0) & (ref_chroma <= 20.0)
            paper_frac = float(paper_mask.mean()) if paper_mask.size else 0.0
            if paper_frac < 0.52:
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

    # Çocuk eli erişim filtresi: annenin kucağındaki açık kitap (9fec33be/149dd2f8 36 sn gibi) veya
    # çocuğun hiç ulaşmadığı arka yüzeyler çocuk bileği tarafından hiç ziyaret edilmez -> dışla!
    def _child_visits_box(box: tuple[int, int, int, int], t_lo: float = 0.0, t_hi: Optional[float] = None) -> int:
        if pose_tracks is None or not pose_tracks.has_child:
            return 999  # iskelet verilmediyse (birim testi) kısıtlama yapma
        bx, by, bw, bh = box
        pad = 65.0
        pfps = pose_tracks.sample_fps
        i0 = max(0, int(round(t_lo * pfps)))
        i1 = pose_tracks.frame_count if t_hi is None else min(pose_tracks.frame_count, int(round(t_hi * pfps)) + 1)
        hits = 0
        for fi in range(i0, i1):
            k = pose_tracks.child[fi]
            for wi in (9, 10):
                if np.all(np.isfinite(k[wi])):
                    wx, wy = float(k[wi, 0]), float(k[wi, 1])
                    if (bx - pad) <= wx <= (bx + bw + pad) and (by - pad) <= wy <= (by + bh + pad):
                        hits += 1
                        break
        return hits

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
            # Kalıcı izin başlangıcı: videonun sonuna kadar eşik üstünde kalan SON kesintisiz bloğun başı
            # (arada kâğıttan geçen oyuncak/araba sıçramasını — ör. 9fec33be 55 sn — başlangıç sanmaz!).
            last_above_idx = None
            for idx_s in range(len(ser) - 1, -1, -1):
                if ser[idx_s][1] >= thresh:
                    last_above_idx = idx_s
                    break
            if last_above_idx is not None:
                run_idx = last_above_idx
                low_thresh = max(min_final_ink_frac * 0.85, thresh * 0.85)
                while run_idx > 0 and ser[run_idx - 1][1] >= low_thresh:
                    run_idx -= 1
                onset_s = max(0.0, ser[run_idx][0] - sample_interval_s)
        child_total_hits = _child_visits_box(c["box"])
        child_onset_hits = (
            _child_visits_box(c["box"], max(0.0, onset_s - 3.5), min(tracking.duration_s, onset_s + 10.0))
            if onset_s is not None
            else 0
        )
        child_reached = (child_total_hits >= 3) and (onset_s is None or child_onset_hits >= 2)
        evaluated.append((bool(onset_s is not None and child_reached), final_frac, peak_frac, onset_s, child_onset_hits, c))

    # Önce çocuk eliyle ziyaret edilen kalıcı iz adaylarını puan sırasıyla dene (VLM varsa doğrula)
    evaluated.sort(key=lambda item: (item[0], item[1], item[2]), reverse=True)
    has_vlm = vlm_model is not None or vlm_fn is not None

    vlm_rejected_all = False
    for has_onset, final_frac, peak_frac, onset_s, child_hits, chosen in evaluated:
        if not has_onset or onset_s is None:
            continue
        vlm_meta: Optional[dict[str, Any]] = None
        # Yerel VLM varsa TÜM D10 adaylarını (yüksek alan değişimi dahil!) görsel olarak denetle:
        # beyaz peluş oyuncağın yerinden oynaması (%43+ koyu halı açılması) gibi sahte kâğıt/karalamaları veto et,
        # gerçek çizim kâğıdındaki yoğun karalamaları (Mert %45.4 gibi) koru.
        if has_vlm:
            bx, by, bw, bh = chosen["box"]
            fw, fh = max(1, tracking.video_width), max(1, tracking.video_height)
            # Çocuğun elini/kalemini ve yüzeyi birlikte görebilecek geniş bağlam kırpımı
            pad_x = max(120, int(bw * 0.85))
            pad_top = max(165, int(bh * 2.2))
            pad_bot = max(45, int(bh * 0.7))
            p_crop = (
                max(0, bx - pad_x),
                max(0, by - pad_top),
                min(fw, bx + bw + pad_x),
                min(fh, by + bh + pad_bot),
            )
            dur = max(2.0, float(tracking.duration_s))
            t_v = [
                round(min(dur - 0.2, 1.0), 2),
                round(max(1.0, min(dur - 0.2, onset_s + 1.5)), 2),
                round(min(dur - 0.2, onset_s + 6.0), 2),
                round(max(1.0, dur - 1.0), 2),
            ]
            v_res = verify_d10_scribble_vlm(
                video_path,
                t_v,
                p_crop,
                model_name=vlm_model,
                base_url=ollama_url,
                vlm_fn=vlm_fn,
            )
            if v_res is not None:
                vlm_meta = v_res
                if v_res.get("rejected"):
                    vlm_rejected_all = True
                    continue
        metrics = {
            "paper_box_px": list(chosen["box"]),
            "paper_clean_frac": round(chosen["paper_frac"], 3),
            "final_permanent_ink_frac": round(final_frac, 4),
            "peak_permanent_ink_frac": round(peak_frac, 4),
            "child_paper_visit_frames": child_hits,
            "candidates_checked": len(usable),
            "vlm_scribble_verification": vlm_meta,
        }
        vlm_note = " (yerel VLM doğrulamalı)" if (vlm_meta and vlm_meta.get("confirmed")) else ""
        return CardFinding(
            code="D10",
            name="Kalemle Karalama Yapma",
            status=STATUS_OBSERVED,
            start_s=onset_s,
            end_s=min(tracking.duration_s, onset_s + 8.0),
            confidence=0.82 if vlm_note else 0.78,
            explanation=(
                f"Beyaz kâğıt alanında {onset_s:.1f}. saniye civarında kalıcı karalama izi "
                f"tespit edildi (Lab ΔE kalıcı alan %{round(final_frac * 100, 1)}){vlm_note}."
            ),
            metrics=metrics,
        )

    if vlm_rejected_all:
        return None

    # Kendiliğinden D10 taramasında çocuk eliyle ulaşılan kâğıt üzerinde belirgin iz yoksa (< %1.5)
    # sahte 'D10 uncertain' kartı üretme; yalnız çocuk eliyle ziyaret edilen sınırda izde belirsiz döndür.
    reached_any = [item for item in evaluated if _child_visits_box(item[5]["box"]) >= 3]
    if not reached_any:
        return None
    _, final_frac, peak_frac, _, child_hits, chosen = reached_any[0]
    if final_frac < 0.015:
        return None

    metrics = {
        "paper_box_px": list(chosen["box"]),
        "paper_clean_frac": round(chosen["paper_frac"], 3),
        "final_permanent_ink_frac": round(final_frac, 4),
        "peak_permanent_ink_frac": round(peak_frac, 4),
        "child_paper_visit_frames": child_hits,
        "candidates_checked": len(usable),
    }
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


def _cluster_d09_visits(
    visits: list[dict[str, Any]],
    *,
    min_diff: float = 7.0,
    max_post_diff: float = 30.0,
    max_persist_diff: float = 35.0,
    max_global_diff: float = 9.0,
    min_single_ratio: float = 1.8,
    max_time_gap_s: float = 15.0,
    max_dist_px: float = 48.0,
    min_single_duration_s: float = 1.5,
) -> Optional[list[dict[str, Any]]]:
    """Celil common/d09 INTERIOR_DIFF (≥ 7,0) ölçütüyle kalıcı kaba yerleştirme bırakmalarını seçer.

    Tüm karede büyük kamera/sahne kayması olan (glob > max_global_diff) veya kalıcılık penceresinde
    aşırı gövde kayması gösteren (d_persist > max_persist_diff) adayları eler. Aynı sabit kap
    bölgesine ≥ 2 tekrarlı bırakmayı veya arka plana göre belirgin yerel fark (≥ 1,8×) oluşturan
    ≥ 1,5 sn sürekli tekil bırakmayı kabul eder.
    """
    qualified: list[dict[str, Any]] = []
    for v in visits:
        if not v.get("withdrew"):
            continue
        d_post = float(v.get("d_post", -1.0))
        d_persist = float(v.get("d_late", v.get("d_tail", -1.0)))
        glob = float(v.get("glob", 0.0))
        if not (min_diff <= d_post <= max_post_diff):
            continue
        if not (min_diff <= d_persist <= max_persist_diff):
            continue
        if glob > max_global_diff:
            continue
        qualified.append(v)

    if qualified:
        qualified.sort(key=lambda v: float(v["t0"]))

        best_cluster: Optional[list[dict[str, Any]]] = None
        for i, seed in enumerate(qualified):
            cluster = [seed]
            cx, cy = seed["xy"]
            last_t = float(seed["t1"])
            for cand in qualified[i + 1 :]:
                if float(cand["t0"]) - last_t > max_time_gap_s:
                    continue
                dx = float(cand["xy"][0]) - float(cx)
                dy = float(cand["xy"][1]) - float(cy)
                if math.hypot(dx, dy) <= max_dist_px:
                    cluster.append(cand)
                    last_t = float(cand["t1"])
            if len(cluster) >= 2 and (best_cluster is None or len(cluster) > len(best_cluster)):
                best_cluster = cluster

        if best_cluster is not None:
            return best_cluster

        # Tekil sürekli bırakma (ör. Deniz 101,2–104,3 sn: kesintisiz uzanıp blokları kutuya bırakma)
        sustained = [
            v for v in qualified
            if (float(v["t1"]) - float(v["t0"])) >= min_single_duration_s
            and float(v.get("d_post", 0.0)) >= max(min_diff, float(v.get("glob", 0.0)) * min_single_ratio)
        ]
        if sustained:
            best_single = max(sustained, key=lambda v: float(v["t1"]) - float(v["t0"]))
            return [best_single]

    # Yüksek kontrastlı kalıcı tek nesne bırakma (ör. büyük ahşap bloğun boş karton kutuya konması):
    # Genel sahne farkına kıyasla çok güçlü yerel fark (d_post/d_persist >= 40, oran >= 3.5×)
    # ve kalıcılık kararlılığı (<= %35 sapma) zorunlu (küçük fincan/oyuncak dokunuşlarını dışlar).
    high_contrast_drops: list[dict[str, Any]] = []
    for v in visits:
        if not v.get("withdrew"):
            continue
        dur_v = float(v["t1"]) - float(v["t0"])
        d_post = float(v.get("d_post", -1.0))
        d_persist = float(v.get("d_late", v.get("d_tail", -1.0)))
        glob = float(v.get("glob", 99.0))
        if dur_v < 0.50 or glob > 13.0 or d_post < 40.0 or d_persist < 40.0:
            continue
        ratio = d_post / max(glob, 1.0)
        stability = abs(d_persist - d_post) / max(d_post, 1.0)
        if ratio >= 3.5 and stability <= 0.35:
            high_contrast_drops.append(v)
    if high_contrast_drops:
        best_hc = max(high_contrast_drops, key=lambda v: float(v.get("d_post", 0.0)))
        return [best_hc]
    return None


def evaluate_d09(
    video_path: str | Path,
    tracking: SceneTrackingResult,
    stimuli: list[SpeechStimulus],
    *,
    pose_tracks: Optional[PoseTrackResult] = None,
    d05_finding: Optional[CardFinding] = None,
    d06_finding: Optional[CardFinding] = None,
    d08_finding: Optional[CardFinding] = None,
    d10_finding: Optional[CardFinding] = None,
    excluded_findings: Optional[list[CardFinding]] = None,
    container_boxes: Optional[list[list[float]]] = None,
    vlm_model: Optional[str] = None,
    ollama_url: Optional[str] = None,
    vlm_fn: Optional[Any] = None,
    window_s: float = 10.0,
) -> Optional[CardFinding]:
    """D09 — Nesneyi bir kaba yerleştirme (ASR 'kutuya/kaba koy' veya kap-ağız ziyareti + INTERIOR_DIFF + VLM)."""
    d09_calls = [s for s in stimuli if s.card_id == "D09"]
    if pose_tracks is None or not pose_tracks.has_child:
        if d09_calls:
            cmd = d09_calls[0]
            return CardFinding(
                code="D09",
                name="Nesneyi Kaba Yerleştirme",
                status=STATUS_NOT_ASSESSABLE,
                start_s=cmd.start_s,
                end_s=min(tracking.duration_s, cmd.start_s + window_s),
                explanation=f"'{cmd.text}' yönergesi bulundu ancak çocuk el/iskelet takibi olmadan kaba yerleştirme değerlendirilemedi.",
                metrics={"instruction_text": cmd.text},
            )
        return None

    from common import d03 as celil_d03, d06 as celil_d06, d09 as celil_d09, hands as celil_hands

    pfps = pose_tracks.sample_fps
    paper_box = (
        d10_finding.metrics.get("paper_box_px")
        if d10_finding is not None and isinstance(d10_finding.metrics, dict)
        else None
    )
    excluded_wins: list[tuple[float, float]] = []
    if d08_finding is not None and d08_finding.start_s is not None and d08_finding.end_s is not None:
        excluded_wins.append((d08_finding.start_s - 0.5, d08_finding.end_s))
    else:
        excluded_wins.extend((s.start_s - 0.5, s.start_s + 8.5) for s in stimuli if s.card_id == "D08")
    # D05 (oyuncağı yetişkine göstermek için yerden kaldırma — ör. 4d01d4c9 ayıcık), D06 (alkış) ve diğer aktif kart pencereleri kap bırakma değildir!
    if d05_finding is not None and d05_finding.start_s is not None and d05_finding.end_s is not None:
        excluded_wins.append((d05_finding.start_s - 1.5, d05_finding.end_s + 1.5))
    if d06_finding is not None and d06_finding.start_s is not None and d06_finding.end_s is not None:
        excluded_wins.append((d06_finding.start_s - 0.5, d06_finding.end_s + 0.5))
    if d10_finding is not None and d10_finding.start_s is not None and d10_finding.end_s is not None:
        excluded_wins.append((d10_finding.start_s - 1.0, d10_finding.end_s + 1.5))
    # Yalnız el/kol/nesne içeren kartların pencerelerini dışla; D01 (baş dönüşü) ve D07 (yüz gülümsemesi)
    # 6 sn'lik takip penceresiyle hemen ardından gelen kaba yerleştirmeyi (ör. 118 sn) kesmemelidir!
    hand_action_codes = {"D02", "D03", "D05", "D06", "D08", "D10"}
    for ef in excluded_findings or []:
        if ef is not None and ef.code in hand_action_codes and ef.start_s is not None and ef.end_s is not None:
            pad_e = 1.0 if ef.code in ("D05", "D10") else 0.5
            excluded_wins.append((ef.start_s - pad_e, ef.end_s + pad_e))

    # Yalnız yetişkin bileği aktif hareket ederken (±0,5 sn içinde ≥ 0,25×ölçek yer değişimi)
    # gerçekleşen el-ele teslim temaslarını dışla; kap yanında masada sabit duran yetişkin eli
    # (ör. Elif'te teyze) bırakma ziyaretini bölmemelidir.
    active_contact = np.zeros(pose_tracks.frame_count, dtype=bool)
    win_half = max(1, int(round(0.5 * pfps)))
    for adult_arr in pose_tracks.adults:
        for fi in range(pose_tracks.frame_count):
            c_k, a_k = pose_tracks.child[fi], adult_arr[fi]
            if not np.all(np.isfinite(c_k[[5, 6, 11, 12]])):
                continue
            s_c = celil_d06.body_scale(c_k)
            if s_c < 1e-3:
                continue
            ch = [c_k[w_i] for w_i in (9, 10) if np.all(np.isfinite(c_k[w_i]))]
            for aw_i in (9, 10):
                if not np.all(np.isfinite(a_k[aw_i])):
                    continue
                if any(float(np.linalg.norm(x - a_k[aw_i])) / s_c <= 0.30 for x in ch):
                    lo = max(0, fi - win_half)
                    hi = min(pose_tracks.frame_count - 1, fi + win_half)
                    pts_a = [
                        adult_arr[j, aw_i]
                        for j in range(lo, hi + 1)
                        if np.all(np.isfinite(adult_arr[j, aw_i]))
                    ]
                    if len(pts_a) >= 2:
                        span = max(float(np.linalg.norm(p - pts_a[0])) for p in pts_a)
                        if span >= 0.60 * s_c:
                            active_contact[fi] = True

    # 1) Çocuğun gövdesinden dışa doğru oyun yüzeyindeki kaba uzak uzanıp geri çekildiği ziyaretleri topla
    #    (horiz_ext >= 1.35: yakın kucak/bebek oyununu eler; raise_ <= 0.85: Celil MOUTH_ABOVE_CHILD
    #    mantığıyla yüksek kenarlı kapların üstünden bırakmayı kapsar)
    raw_visits: list[dict[str, Any]] = []
    for side, wr_idx in (("sol", 9), ("sag", 10)):
        flags: list[bool] = []
        pts_xy: list[Optional[tuple[float, float]]] = []
        scales: list[float] = []
        for i, k in enumerate(pose_tracks.child):
            r = celil_hands.arm_reach(k, side)
            ok = False
            xy = None
            s = float("nan")
            if r is not None and np.all(np.isfinite(k[[5, 6, 11, 12]])) and not active_contact[i]:
                s = celil_d06.body_scale(k)
                wx, wy = float(k[wr_idx, 0]), float(k[wr_idx, 1])
                sh_mid_x = float((k[5, 0] + k[6, 0]) / 2.0)
                horiz_ext = abs(wx - sh_mid_x) / max(s, 1e-3)
                if horiz_ext >= 1.35 and r["straight"] >= 0.78 and -0.35 <= r["raise_"] <= 0.85:
                    in_paper = False
                    if paper_box is not None and len(paper_box) == 4:
                        px, py, pw, ph = paper_box
                        if (px - 25) <= wx <= (px + pw + 25) and (py - 25) <= wy <= (py + ph + 25):
                            in_paper = True
                    if not in_paper:
                        ok = True
                        xy = (wx, wy)
            flags.append(ok)
            pts_xy.append(xy)
            scales.append(s)

        for a_i, b_i in celil_d03._runs(flags, pfps, celil_d09.MIN_VISIT_S, 0.45):
            t0, t1 = a_i / pfps, b_i / pfps
            if any(w0 <= t0 <= w1 or w0 <= t1 <= w1 for w0, w1 in excluded_wins):
                continue
            valid_pts = [pts_xy[j] for j in range(a_i, b_i + 1) if pts_xy[j] is not None]
            if not valid_pts:
                continue
            med_xy = (float(np.median([p[0] for p in valid_pts])), float(np.median([p[1] for p in valid_pts])))
            med_s = float(np.nanmedian([scales[j] for j in range(a_i, b_i + 1)]))
            clear_t: Optional[float] = None
            for j in range(b_i + 1, min(pose_tracks.frame_count, b_i + int(4.0 * pfps))):
                wxy = pose_tracks.child[j, wr_idx]
                if np.all(np.isfinite(wxy)) and math.hypot(float(wxy[0]) - med_xy[0], float(wxy[1]) - med_xy[1]) >= 0.45 * med_s:
                    clear_t = j / pfps
                    break
            raw_visits.append({
                "side": side,
                "t0": round(t0, 2),
                "t1": round(t1, 2),
                "xy": (round(med_xy[0], 1), round(med_xy[1], 1)),
                "scale": round(med_s, 1),
                "withdrew": clear_t is not None,
                "clear_t": round(clear_t, 2) if clear_t is not None else None,
                "container_box": None,
                "visit_source": "arm_reach",
            })

    # Grounding DINO kap/kutu kutuları varsa:
    # 1) Önce Celil common/d09 mouth_zone yaklaşımıyla çocuğun elinin doğrudan kap ağzına girdiği
    #    (kutunun ön-orta veya yan konumundan bağımsız!) ziyaretleri de topla (a9a039f9 & 9fec33be gibi).
    # 2) Ardından sözel yönerge yoksa yalnız gerçek kap bölgesine düşen ziyaretleri tut.
    if container_boxes is not None and not d09_calls:
        if not container_boxes:
            raw_visits = []
        else:
            for bx in container_boxes:
                if len(bx) != 4:
                    continue
                x1, y1, x2, y2 = float(bx[0]), float(bx[1]), float(bx[2]), float(bx[3])
                bh = max(20.0, y2 - y1)
                mz = (x1 - 28.0, y1 - 0.90 * bh, x2 + 28.0, y2 + 18.0)
                for side, wr_idx in (("sol", 9), ("sag", 10)):
                    in_flags: list[bool] = []
                    for i, k in enumerate(pose_tracks.child):
                        hit = False
                        if not active_contact[i] and np.all(np.isfinite(k[[5, 6, 11, 12, wr_idx]])):
                            wx, wy = float(k[wr_idx, 0]), float(k[wr_idx, 1])
                            if mz[0] <= wx <= mz[2] and mz[1] <= wy <= mz[3]:
                                hit = True
                        in_flags.append(hit)
                    for a_i, b_i in celil_d03._runs(in_flags, pfps, celil_d09.MIN_VISIT_S, 0.45):
                        t0, t1 = a_i / pfps, b_i / pfps
                        if (t1 - t0) > 12.0:
                            continue
                        if any(w0 <= t0 <= w1 or w0 <= t1 <= w1 for w0, w1 in excluded_wins):
                            continue
                        if any(abs(v["t0"] - t0) < 1.2 and v["side"] == side for v in raw_visits):
                            continue
                        scales_seg = [
                            celil_d06.body_scale(pose_tracks.child[j])
                            for j in range(a_i, b_i + 1)
                            if np.all(np.isfinite(pose_tracks.child[j, [5, 6, 11, 12]]))
                        ]
                        med_s = float(np.median(scales_seg)) if scales_seg else 60.0
                        cxy = (0.5 * (x1 + x2), 0.5 * (y1 + y2))
                        clear_t = None
                        for j in range(b_i + 1, min(pose_tracks.frame_count, b_i + int(4.5 * pfps))):
                            wxy = pose_tracks.child[j, wr_idx]
                            if np.all(np.isfinite(wxy)):
                                wx, wy = float(wxy[0]), float(wxy[1])
                                if not (mz[0] <= wx <= mz[2] and mz[1] <= wy <= mz[3]):
                                    clear_t = j / pfps
                                    break
                        raw_visits.append({
                            "side": side,
                            "t0": round(t0, 2),
                            "t1": round(t1, 2),
                            "xy": (round(cxy[0], 1), round(cxy[1], 1)),
                            "scale": round(med_s, 1),
                            "withdrew": clear_t is not None,
                            "clear_t": round(clear_t, 2) if clear_t is not None else None,
                            "container_box": [round(x1, 1), round(y1, 1), round(x2, 1), round(y2, 1)],
                            "visit_source": "mouth_zone",
                        })

            def _match_container(xy: tuple[float, float], pad_x: float = 35.0, pad_top: float = 75.0, pad_bottom: float = 25.0) -> Optional[list[float]]:
                x, y = xy
                for bx in container_boxes:
                    if len(bx) == 4 and (bx[0] - pad_x) <= x <= (bx[2] + pad_x) and (bx[1] - pad_top) <= y <= (bx[3] + pad_bottom):
                        return [round(float(val), 1) for val in bx]
                return None

            filtered_visits: list[dict[str, Any]] = []
            for v in raw_visits:
                cbx = v.get("container_box") or _match_container(v["xy"])
                if cbx is not None:
                    v["container_box"] = cbx
                    filtered_visits.append(v)
            raw_visits = filtered_visits

    # 2) Her ziyaret bölgesinde Celil INTERIOR_DIFF (ziyaret öncesi vs elin kap ağzından çekildiği
    #    ilk açık kare ve 2,5 sn sonrası kalıcılık karesi + tüm sahne sabitliği) ölç
    if raw_visits:
        cap = cv2.VideoCapture(str(video_path))
        if cap.isOpened():
            try:
                fps = tracking.fps
                w, h = tracking.video_width, tracking.video_height
                max_f = max(1, int(round(tracking.duration_s * fps)) - 1)
                frame_cache: dict[int, np.ndarray] = {}

                def _get_frame(t_sec: float) -> Optional[np.ndarray]:
                    fi = max(0, min(max_f, int(round(t_sec * fps))))
                    if fi not in frame_cache:
                        cap.set(cv2.CAP_PROP_POS_FRAMES, fi)
                        ok, fr = cap.read()
                        if not ok:
                            return None
                        frame_cache[fi] = fr
                    return frame_cache[fi]

                def _patch_from(
                    fr: Optional[np.ndarray],
                    cx: float,
                    cy: float,
                    cbox: Optional[list[float]] = None,
                    visit_source: str = "arm_reach",
                ) -> Optional[np.ndarray]:
                    if fr is None:
                        return None
                    # Yalnız mouth_zone ziyaretlerinde tüm kap içini ölç; arm_reach bırakmalarında
                    # elin bıraktığı ±38 px odaklı yerel yamayı koru (büyük plastik kaplarda seyrelmeyi önler: Elif).
                    if visit_source == "mouth_zone" and cbox is not None and len(cbox) == 4:
                        bx1, by1, bx2, by2 = cbox
                        bw, bh = bx2 - bx1, by2 - by1
                        x1 = max(0, int(bx1 + 0.08 * bw))
                        x2 = min(w, int(bx2 - 0.08 * bw))
                        y1 = max(0, int(by1 + 0.05 * bh))
                        y2 = min(h, int(by2 - 0.05 * bh))
                    else:
                        # Kap ağzı bırakma anında çocuk bileğinin hafif altında kalır (+12 px)
                        y1, y2 = max(0, int(cy - 28 + 12)), min(h, int(cy + 28 + 12))
                        x1, x2 = max(0, int(cx - 38)), min(w, int(cx + 38))
                    if x2 - x1 < 20 or y2 - y1 < 16:
                        return None
                    return fr[y1:y2, x1:x2].astype(np.float32)

                for v in raw_visits:
                    cx, cy = v["xy"]
                    cbox = v.get("container_box")
                    vsrc = str(v.get("visit_source") or "arm_reach")
                    pre_t = max(0.5, v["t0"] - 1.5)
                    clear_t_val = v.get("clear_t")
                    post_t = min(tracking.duration_s - 0.3, (clear_t_val + 0.5) if clear_t_val is not None else (v["t1"] + 1.5))
                    late_t = min(tracking.duration_s - 0.3, (clear_t_val + 2.5) if clear_t_val is not None else (v["t1"] + 3.0))
                    f_pre = _get_frame(pre_t)
                    f_post = _get_frame(post_t)
                    f_late = _get_frame(late_t)
                    p_pre = _patch_from(f_pre, cx, cy, cbox, vsrc)
                    p_post = _patch_from(f_post, cx, cy, cbox, vsrc)
                    p_late = _patch_from(f_late, cx, cy, cbox, vsrc)
                    v["d_post"] = (
                        round(float(np.mean(np.abs(p_post - p_pre))), 2)
                        if p_pre is not None and p_post is not None and p_pre.shape == p_post.shape
                        else -1.0
                    )
                    v["d_late"] = (
                        round(float(np.mean(np.abs(p_late - p_pre))), 2)
                        if p_pre is not None and p_late is not None and p_pre.shape == p_late.shape
                        else -1.0
                    )
                    v["glob"] = (
                        round(float(np.mean(np.abs(f_post.astype(np.float32) - f_pre.astype(np.float32)))), 2)
                        if f_pre is not None and f_post is not None and f_pre.shape == f_post.shape
                        else 99.0
                    )
            finally:
                cap.release()

    min_diff = float(celil_d09.INTERIOR_DIFF)  # 7.0

    # Yol A: Açık sözel D09 yönergesi ("kutuya/kaba koy") varsa o pencerede değerlendir
    if d09_calls:
        cmd = d09_calls[0]
        w_start = cmd.start_s
        w_end = min(tracking.duration_s, cmd.start_s + window_s)
        in_win = [v for v in raw_visits if w_start - 0.5 <= v["t0"] <= w_end]
        confirmed = [
            v for v in in_win
            if v.get("withdrew")
            and min_diff <= v.get("d_post", -1.0) <= 30.0
            and float(v.get("glob", 0.0)) <= 9.0
        ]
        metrics = {
            "trigger": "spoken_instruction",
            "instruction_text": cmd.text,
            "visits_in_window": len(in_win),
            "confirmed_placements": len(confirmed),
            "peak_interior_diff": max((v.get("d_post", 0.0) for v in in_win), default=0.0),
        }
        if confirmed:
            lat = max(0.0, round(confirmed[0]["t0"] - cmd.end_s, 2))
            return CardFinding(
                code="D09",
                name="Nesneyi Kaba Yerleştirme",
                status=STATUS_OBSERVED,
                start_s=w_start,
                end_s=min(tracking.duration_s, confirmed[-1]["t1"] + 1.5),
                latency_s=lat,
                confidence=0.76,
                explanation=(
                    f"'{cmd.text}' yönergesinden {lat:.2f} sn sonra çocuk elinin bırakma bölgesine "
                    f"uzanıp geri çekildiği ve kalıcı görünüm değişimi oluşturduğu gözlendi (Δ={confirmed[0]['d_post']:.1f})."
                ),
                metrics=metrics,
            )
        if in_win:
            return CardFinding(
                code="D09",
                name="Nesneyi Kaba Yerleştirme",
                status=STATUS_UNCERTAIN,
                start_s=w_start,
                end_s=w_end,
                confidence=0.45,
                explanation=(
                    f"'{cmd.text}' yönergesi sonrası el hareketi gözlendi ancak kap içi kalıcı "
                    "görünüm farkı eşik altında kaldı; sonuç belirsiz bırakıldı."
                ),
                metrics=metrics,
            )
        return CardFinding(
            code="D09",
            name="Nesneyi Kaba Yerleştirme",
            status=STATUS_NOT_OBSERVED,
            start_s=w_start,
            end_s=w_end,
            confidence=0.70,
            explanation=f"'{cmd.text}' yönergesini izleyen 10 sn pencerede kaba yerleştirme hareketi gözlenmedi.",
            metrics=metrics,
        )

    # Yol B: Sessiz / kendiliğinden kaba yerleştirme:
    # Önce klasik uzanma (arm_reach) ziyaretlerini değerlendir (Elif/Deniz/6. Senaryo korunur);
    # bulunamazsa yalnız yakın kap-ağzı (mouth_zone) güçlü kontrastlı (≥10.5, ≥2.2×) ziyaretlere düş.
    arm_visits = [v for v in raw_visits if v.get("visit_source") != "mouth_zone"]
    cluster = _cluster_d09_visits(arm_visits, min_diff=min_diff)
    if cluster is None:
        mz_visits = [
            v for v in raw_visits
            if v.get("visit_source") == "mouth_zone"
            and float(v.get("d_post", -1.0)) >= 10.5
            and float(v.get("d_late", -1.0)) >= 10.5
            and (float(v.get("d_post", -1.0)) / max(1.0, float(v.get("glob", 99.0)))) >= 2.2
        ]
        cluster = _cluster_d09_visits(mz_visits, min_diff=min_diff)
    has_vlm = vlm_model is not None or vlm_fn is not None

    def _container_crop_for(v_item: dict[str, Any]) -> tuple[int, int, int, int]:
        fw, fh = max(1, tracking.video_width), max(1, tracking.video_height)
        cbx = v_item.get("container_box")
        if cbx is not None and len(cbx) == 4:
            bx1, by1, bx2, by2 = cbx
            bw, bh = max(40.0, bx2 - bx1), max(30.0, by2 - by1)
            return (
                max(0, int(bx1 - 0.85 * bw)),
                max(0, int(by1 - 1.60 * bh)),
                min(fw, int(bx2 + 0.85 * bw)),
                min(fh, int(by2 + 0.55 * bh)),
            )
        cx, cy = v_item["xy"]
        return (
            max(0, int(cx - 150)),
            max(0, int(cy - 140)),
            min(fw, int(cx + 150)),
            min(fh, int(cy + 100)),
        )

    vlm_meta: Optional[dict[str, Any]] = None
    if has_vlm and cluster is not None:
        v0, v_last = cluster[0], cluster[-1]
        dur_vid = max(1.0, float(tracking.duration_s))
        pre_t = max(0.3, float(v0["t0"]) - 1.8)
        mid_t = 0.5 * (float(v0["t0"]) + float(v0["t1"]))
        clear_v = v_last.get("clear_t")
        post_t = min(dur_vid - 0.2, (float(clear_v) + 0.6) if clear_v is not None else (float(v_last["t1"]) + 1.5))
        late_t = min(dur_vid - 0.2, (float(clear_v) + 2.5) if clear_v is not None else (float(v_last["t1"]) + 3.0))
        v_res = verify_d09_container_drop_vlm(
            video_path,
            [round(pre_t, 2), round(mid_t, 2), round(post_t, 2), round(late_t, 2)],
            _container_crop_for(v0),
            model_name=vlm_model,
            base_url=ollama_url,
            vlm_fn=vlm_fn,
        )
        if v_res is not None:
            vlm_meta = v_res
            if v_res.get("rejected"):
                cluster = None

    if cluster is None:
        return None

    ev_start = float(cluster[0]["t0"])
    ev_end = min(tracking.duration_s, float(cluster[-1]["t1"]) + 1.5)
    mean_cx = round(float(np.mean([v["xy"][0] for v in cluster])), 1)
    mean_cy = round(float(np.mean([v["xy"][1] for v in cluster])), 1)
    mean_diff = round(float(np.mean([v["d_post"] for v in cluster])), 2)
    metrics = {
        "trigger": "spontaneous_repeated_placement",
        "confirmed_placements": len(cluster),
        "drop_center_px": [mean_cx, mean_cy],
        "mean_interior_diff": mean_diff,
        "visit_times_s": [[v["t0"], v["t1"]] for v in cluster],
        "vlm_container_verification": vlm_meta,
    }
    vlm_note = " (yerel VLM doğrulamalı)" if (vlm_meta and vlm_meta.get("confirmed")) else ""
    return CardFinding(
        code="D09",
        name="Nesneyi Kaba Yerleştirme",
        status=STATUS_OBSERVED,
        start_s=ev_start,
        end_s=ev_end,
        confidence=0.82 if vlm_note else 0.74,
        explanation=(
            f"Çocuğun {ev_start:.1f}–{ev_end:.1f} sn aralığında sabit bir bırakma bölgesine "
            f"{len(cluster)} kez uzanıp elini çektiği ve kalıcı nesne yerleşimi görünüm farkı oluşturduğu gözlendi "
            f"(ort. Δ={mean_diff:.1f}){vlm_note}."
        ),
        metrics=metrics,
    )
