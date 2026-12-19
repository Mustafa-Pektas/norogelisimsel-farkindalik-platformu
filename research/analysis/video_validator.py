"""Yüklenen videonun süre ve gözlem-videosu uygunluğunu denetleyen ön-doğrulama modülü.

Amaç:
  1) Çok uzun (> 600 sn = 10 dk) veya çok kısa (< 3 sn) videoları analiz başlamadan reddetmek.
  2) Gözlem videosu olmayan rastgele videoları (manzara, oyun ekranı, hızlı kesmeli klip,
     yakın çekim selfie, hiç insan yüzü olmayan veya etkileşim içermeyen videolar)
     açık Türkçe hata/uyarı koduyla yakalamak.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from pathlib import Path
from typing import Any, Optional

import cv2
import numpy as np

from .person_tracker import SceneTrackingResult


DEFAULT_MAX_DURATION_S = 600.0  # 10 dakika
DEFAULT_MIN_DURATION_S = 3.0
DEFAULT_MIN_SHORT_SIDE_PX = 240


@dataclass(frozen=True)
class ValidationReport:
    valid: bool
    code: str  # "ok" | "video_too_long" | "video_too_short" | "low_resolution" | "not_observation_video" | "no_face_detected" | "selfie_closeup"
    message: str
    metrics: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "valid": self.valid,
            "code": self.code,
            "message": self.message,
            "metrics": self.metrics,
        }


def check_video_preflight(
    video_path: str | Path,
    *,
    max_duration_s: float = DEFAULT_MAX_DURATION_S,
    min_duration_s: float = DEFAULT_MIN_DURATION_S,
    max_scene_cuts: int = 5,
    min_mean_hist_corr: float = 0.55,
) -> ValidationReport:
    """Yüz/ASR ağır modellerini çalıştırmadan önce hızlı süre, çözünürlük ve sabit kamera kontrolü yapar."""
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return ValidationReport(
            valid=False,
            code="unreadable_video",
            message="Video dosyası açılamadı veya bozuk görünüyor.",
            metrics={},
        )

    try:
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
        frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        duration_s = frame_count / fps if fps > 0 and frame_count > 0 else 0.0

        base_metrics: dict[str, Any] = {
            "width": width,
            "height": height,
            "fps": round(fps, 3),
            "duration_s": round(duration_s, 2),
            "max_duration_s": max_duration_s,
        }

        if not math.isfinite(fps) or fps <= 0 or duration_s <= 0:
            return ValidationReport(
                valid=False,
                code="unreadable_video",
                message="Video süresi veya kare hızı okunamadı.",
                metrics=base_metrics,
            )

        if duration_s > max_duration_s:
            max_min = max_duration_s / 60.0
            return ValidationReport(
                valid=False,
                code="video_too_long",
                message=(
                    f"Video çok uzun ({duration_s:.1f} sn). En fazla {max_duration_s:.0f} saniye "
                    f"({max_min:.1f} dakika) uzunluğunda gözlem videoları analiz edilebilir."
                ),
                metrics=base_metrics,
            )

        if duration_s < min_duration_s:
            return ValidationReport(
                valid=False,
                code="video_too_short",
                message=f"Video analiz için çok kısa ({duration_s:.1f} sn). En az {min_duration_s:.0f} saniyelik kayıt gereklidir.",
                metrics=base_metrics,
            )

        if min(width, height) < DEFAULT_MIN_SHORT_SIDE_PX:
            return ValidationReport(
                valid=False,
                code="low_resolution",
                message=f"Video çözünürlüğü analiz için yetersiz ({width}x{height}). En az 240p gereklidir.",
                metrics=base_metrics,
            )

        # Sabit kamera / sahne kesmesi (scene-cut) kontrolü: ~2.5 sn aralıkla en fazla 45 örnek
        sample_count = min(45, max(4, int(duration_s / 2.5)))
        indices = np.linspace(0, max(0, frame_count - 1), num=sample_count, dtype=int)
        prev_hist = None
        corrs: list[float] = []
        hard_cuts = 0
        pan_shifts = 0

        for idx in indices:
            cap.set(cv2.CAP_PROP_POS_FRAMES, int(idx))
            ok, frame = cap.read()
            if not ok:
                continue
            small = cv2.resize(frame, (160, 90))
            hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
            hist = cv2.calcHist([hsv], [0, 1], None, [16, 16], [0, 180, 0, 256])
            cv2.normalize(hist, hist, 0, 1, cv2.NORM_MINMAX)
            if prev_hist is not None:
                corr = float(cv2.compareHist(prev_hist, hist, cv2.HISTCMP_CORREL))
                corrs.append(corr)
                if corr < 0.38:
                    hard_cuts += 1
                if corr < 0.55:
                    pan_shifts += 1
            prev_hist = hist

        mean_corr = float(np.mean(corrs)) if corrs else 1.0
        base_metrics["scene_cuts"] = hard_cuts
        base_metrics["pan_shifts"] = pan_shifts
        base_metrics["mean_hist_corr"] = round(mean_corr, 3)

        max_pan_shifts = max(max_scene_cuts + 2, int(len(corrs) * 0.35))
        if hard_cuts >= max_scene_cuts or mean_corr < min_mean_hist_corr or pan_shifts >= max_pan_shifts:
            return ValidationReport(
                valid=False,
                code="not_observation_video",
                message=(
                    "Yüklenen video sabit kameralı bir davranış gözlem videosu gibi görünmüyor "
                    f"(çok fazla sahne geçişi/kamera hareketi: {hard_cuts} kesme, kararlılık {mean_corr:.2f}). "
                    "Lütfen sabit kamerayla çekilmiş bir çocuk etkileşim videosu yükleyin."
                ),
                metrics=base_metrics,
            )

        return ValidationReport(valid=True, code="ok", message="Ön doğrulama geçti.", metrics=base_metrics)
    finally:
        cap.release()


def check_observation_relevance(
    tracking: SceneTrackingResult,
    *,
    min_child_coverage: float = 0.15,
    max_single_adult_width_ratio: float = 0.22,
    min_single_child_cy: float = 0.26,
) -> ValidationReport:
    """Yüz takibi tamamlandıktan sonra videoda gerçekten analiz edilebilir bir çocuk bulunduğunu doğrular."""
    metrics: dict[str, Any] = {
        "scene_status": tracking.status,
        "track_count": len(tracking.all_tracks),
    }

    if tracking.status == "no_faces" or not tracking.all_tracks:
        return ValidationReport(
            valid=False,
            code="no_face_detected",
            message=(
                "Yüklenen videoda analiz edilebilir bir insan veya çocuk yüzü tespit edilemedi. "
                "Bu kayıt davranış gözlem videosu olmayabilir; lütfen çocuğun yüzünün göründüğü bir video yükleyin."
            ),
            metrics=metrics,
        )

    # 2+ kişi var ama boy/konum farkı yoksa (ör. iki yetişkin yan yana, çocuk yok)
    if tracking.status == "ambiguous_roles":
        return ValidationReport(
            valid=False,
            code="no_child_detected",
            message=(
                "Videoda birden fazla kişi tespit edildi ancak çocuk–yetişkin ayrımı doğrulanamadı "
                "(yüzler benzer yükseklik ve boyutta). Videoda 12–36 aylık çocuk yer almıyor olabilir."
            ),
            metrics=metrics,
        )

    best_track = tracking.child_track or max(tracking.all_tracks, key=lambda t: t.coverage_ratio)
    best_cov = best_track.coverage_ratio
    median_px = best_track.median_face_width_px or 0.0
    long_side = max(1.0, float(max(tracking.video_width, tracking.video_height)))
    width_ratio = median_px / long_side
    anchor_cy = 0.5 * (best_track.anchor_bbox[1] + best_track.anchor_bbox[3])
    metrics["best_coverage"] = round(best_cov, 3)
    metrics["face_width_ratio"] = round(width_ratio, 3)
    metrics["child_anchor_cy"] = round(anchor_cy, 3)

    if best_cov < min_child_coverage:
        return ValidationReport(
            valid=False,
            code="no_face_detected",
            message=(
                f"Videoda yüz görünürlüğü çok düşük (%{round(best_cov * 100)}). "
                "Bu dosya uygun bir davranış gözlem kaydı olmayabilir; lütfen yüzün net göründüğü bir video yükleyin."
            ),
            metrics=metrics,
        )

    # Tek kişi var ve yüz çok büyük (selfie/yetişkin portresi) veya kadrajın en üst bandında (ayakta/oturan yetişkin)
    if len(tracking.all_tracks) == 1:
        if width_ratio > max_single_adult_width_ratio:
            return ValidationReport(
                valid=False,
                code="no_child_detected",
                message=(
                    "Yüklenen video yakın çekim yetişkin portresi/selfie görünüyor; "
                    "oyun veya masa ortamında 12–36 aylık bir çocuk tespit edilemedi."
                ),
                metrics=metrics,
            )
        if anchor_cy < min_single_child_cy:
            return ValidationReport(
                valid=False,
                code="no_child_detected",
                message=(
                    "Yüklenen videoda yalnızca kadrajın üst bölümünde tek bir yüz tespit edildi "
                    "(yetişkin konumu); çocuk etkileşim ortamı doğrulanamadı."
                ),
                metrics=metrics,
            )

    return ValidationReport(valid=True, code="ok", message="Gözlem videosu doğrulandı.", metrics=metrics)


def check_post_analysis_relevance(
    tracking: SceneTrackingResult,
    stimuli: list[Any],
    findings: list[Any],
    *,
    pose_adult_count: int = 0,
) -> ValidationReport:
    """Tek kişi bulunan videolarda hiç çocuk etkileşimi/uyaranı yoksa rastgele yetişkin videosunu eler."""
    assessable = [f for f in findings if getattr(f, "status", None) != "not_assessable"]
    if len(tracking.all_tracks) == 1 and pose_adult_count == 0 and not stimuli and not assessable:
        return ValidationReport(
            valid=False,
            code="no_child_or_interaction_detected",
            message=(
                "Videoda tek bir insan yüzü görülüyor ancak çocuk etkileşimi, seslenme/yönerge "
                "veya değerlendirilebilir bir davranış gözlem akışı tespit edilemedi. "
                "Lütfen çocuğun yer aldığı bir gözlem videosu yükleyin."
            ),
            metrics={"track_count": 1, "stimuli_count": 0, "assessable_findings": 0},
        )
    return ValidationReport(valid=True, code="ok", message="Etkileşim doğrulandı.", metrics={})
