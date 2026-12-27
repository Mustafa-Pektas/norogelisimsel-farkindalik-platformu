"""Otonom çocuk / yetişkin yüz tespiti ve zamansal takip modülü.

Elle ROI/yüz seçimi olmadan, 2 veya 3+ kişili (sağ/sol konumdan bağımsız)
sabit kameralı 480p+ videolarda MediaPipe Tasks FaceLandmarker ile:
  1) İlk keşif penceresinde (0-6 sn) örtüşen 4x2 ızgara kırpmasıyla tüm yüzleri bulur,
  2) Uzamsal kümeleme ile kararlı kişi izlerini çıkarır ve dikey konum/boyut
     sinyalleriyle çocuk vs. yetişkin rollerini otomatik atar (belirsizse zorunlu
     karar vermez),
  3) Tüm video boyunca her kişinin kendi odak penceresinden hızlı takip yaparak
     baş pozu (Euler + 3x3 rotasyon matrisi), yüz boyutu (px), görünürlük ve
     gülümseme blendshape skorlarını çıkarır.
"""

from __future__ import annotations

import contextlib
from dataclasses import dataclass, field
import math
import os
from pathlib import Path
from typing import Any, Callable, Optional

import cv2
import numpy as np


# 480p geniş kadrajda 40-50 px yüzlerin BlazeFace kısa-menzil eşiğine girmesi için
# örtüşen 4x2 ızgara (her karo ~0.35w x 0.55h).
DISCOVERY_TILES: tuple[tuple[float, float, float, float], ...] = tuple(
    (x1, y1, min(1.0, x1 + 0.35), min(1.0, y1 + 0.55))
    for y1 in (0.0, 0.25)
    for x1 in (0.0, 0.22, 0.44, 0.65)
)


@dataclass(frozen=True)
class FaceObservation:
    """Tek bir karedeki tek bir yüz ölçümü."""

    frame_index: int
    time_s: float
    bbox: tuple[float, float, float, float]  # normalize (x1, y1, x2, y2)
    face_width_px: float
    yaw_deg: Optional[float] = None
    pitch_deg: Optional[float] = None
    roll_deg: Optional[float] = None
    rotation_matrix: Optional[list[list[float]]] = None
    smile_score: Optional[float] = None
    jaw_open: Optional[float] = None

    @property
    def center(self) -> tuple[float, float]:
        return ((self.bbox[0] + self.bbox[2]) * 0.5, (self.bbox[1] + self.bbox[3]) * 0.5)

    @property
    def height_norm(self) -> float:
        return max(0.0, self.bbox[3] - self.bbox[1])

    def to_dict(self) -> dict[str, Any]:
        return {
            "frame_index": self.frame_index,
            "time_s": round(self.time_s, 3),
            "bbox": [round(v, 4) for v in self.bbox],
            "face_width_px": round(self.face_width_px, 1),
            "yaw_deg": None if self.yaw_deg is None else round(self.yaw_deg, 2),
            "pitch_deg": None if self.pitch_deg is None else round(self.pitch_deg, 2),
            "roll_deg": None if self.roll_deg is None else round(self.roll_deg, 2),
            "smile_score": None if self.smile_score is None else round(self.smile_score, 4),
            "jaw_open": None if self.jaw_open is None else round(self.jaw_open, 4),
        }


@dataclass
class PersonTrack:
    """Tek bir kişinin tüm video boyunca yüz izi."""

    person_id: str
    role: str  # "child" | "adult" | "unknown"
    anchor_bbox: tuple[float, float, float, float]
    observations: list[FaceObservation] = field(default_factory=list)
    total_sampled_frames: int = 0

    @property
    def coverage_ratio(self) -> float:
        if self.total_sampled_frames <= 0:
            return 0.0
        return len(self.observations) / self.total_sampled_frames

    @property
    def median_face_width_px(self) -> Optional[float]:
        if not self.observations:
            return None
        return float(np.median([o.face_width_px for o in self.observations]))

    def summary(self) -> dict[str, Any]:
        return {
            "person_id": self.person_id,
            "role": self.role,
            "anchor_bbox": [round(v, 4) for v in self.anchor_bbox],
            "observed_frames": len(self.observations),
            "total_sampled_frames": self.total_sampled_frames,
            "coverage_ratio": round(self.coverage_ratio, 4),
            "median_face_width_px": None
            if self.median_face_width_px is None
            else round(self.median_face_width_px, 1),
        }


@dataclass
class SceneTrackingResult:
    """Video genelinde otomatik kişi tespiti ve takip sonucu."""

    status: str  # "ok" | "single_person_assumed_child" | "ambiguous_roles" | "no_faces"
    role_reason: str
    video_width: int
    video_height: int
    fps: float
    duration_s: float
    sample_fps: float
    sampled_frame_count: int
    child_track: Optional[PersonTrack]
    adult_tracks: list[PersonTrack]
    all_tracks: list[PersonTrack]

    def summary(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "role_reason": self.role_reason,
            "video_width": self.video_width,
            "video_height": self.video_height,
            "fps": round(self.fps, 3),
            "duration_s": round(self.duration_s, 3),
            "sample_fps": round(self.sample_fps, 3),
            "sampled_frame_count": self.sampled_frame_count,
            "child_id": None if self.child_track is None else self.child_track.person_id,
            "adult_ids": [t.person_id for t in self.adult_tracks],
            "tracks": [t.summary() for t in self.all_tracks],
        }


def box_iou(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> float:
    x1 = max(a[0], b[0])
    y1 = max(a[1], b[1])
    x2 = min(a[2], b[2])
    y2 = min(a[3], b[3])
    inter = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    if inter <= 0.0:
        return 0.0
    area_a = max(0.0, a[2] - a[0]) * max(0.0, a[3] - a[1])
    area_b = max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])
    denom = area_a + area_b - inter
    return inter / denom if denom > 1e-9 else 0.0


def rotation_matrix_to_euler_deg(matrix: np.ndarray) -> tuple[float, float, float]:
    """3x3 veya 4x4 dönüşüm matrisinden (yaw, pitch, roll) derecesini çıkarır."""
    R = np.asarray(matrix, dtype=np.float64)[:3, :3]
    # Orthonormalize via SVD for numerical safety
    u, _, vt = np.linalg.svd(R)
    R = u @ vt
    if np.linalg.det(R) < 0:
        u[:, -1] *= -1
        R = u @ vt
    sy = math.sqrt(R[0, 0] * R[0, 0] + R[1, 0] * R[1, 0])
    if sy > 1e-6:
        pitch = math.degrees(math.atan2(R[2, 1], R[2, 2]))
        yaw = math.degrees(math.atan2(-R[2, 0], sy))
        roll = math.degrees(math.atan2(R[1, 0], R[0, 0]))
    else:
        pitch = math.degrees(math.atan2(-R[1, 2], R[1, 1]))
        yaw = math.degrees(math.atan2(-R[2, 0], sy))
        roll = 0.0
    return (yaw, pitch, roll)


def deduplicate_observations(
    obs_list: list[FaceObservation],
    iou_threshold: float = 0.30,
    center_dist_threshold: float = 0.07,
) -> list[FaceObservation]:
    """Örtüşen ızgara karolarından gelen aynı yüz gözlemlerini tekilleştirir."""
    if not obs_list:
        return []
    # Daha büyük/net yüz gözlemini (veya rotasyon matrisi olanı) önceliklendir.
    ordered = sorted(
        obs_list,
        key=lambda o: (o.rotation_matrix is not None, o.face_width_px),
        reverse=True,
    )
    kept: list[FaceObservation] = []
    for cand in ordered:
        cx, cy = cand.center
        duplicate = False
        for prev in kept:
            px, py = prev.center
            if box_iou(cand.bbox, prev.bbox) >= iou_threshold or math.hypot(cx - px, cy - py) < center_dist_threshold:
                duplicate = True
                break
        if not duplicate:
            kept.append(cand)
    kept.sort(key=lambda o: o.center[0])
    return kept


def load_mediapipe_base_options(model_path: str | Path) -> Any:
    """MediaPipe modelini dosya yolu yerine bellek tamponuyla yükler.

    Windows'ta C++ `model_asset_path` yükleyicisinin Türkçe/Unicode karakterli
    klasör yollarında (ör. `Ekran Kayıtları`, `Masaüstü`) çökmesini kalıcı olarak önler.
    """
    from mediapipe.tasks.python import BaseOptions

    data = Path(model_path).read_bytes()
    return BaseOptions(model_asset_buffer=data)


def detect_content_region_and_start(
    cap: Any,
    fps: float,
    duration_s: float,
    *,
    dark_mean_thresh: float = 18.0,
    dark_p90_thresh: float = 35.0,
    border_p90_thresh: float = 14.0,
    min_border_frac: float = 0.18,
) -> tuple[float, tuple[float, float, float, float]]:
    """Siyah başlık kartı başlangıcını ve siyah kenarlık (pillarbox/letterbox) bölgesini tespit eder.

    Normal tam-kare videolarda `(0.0, (0.0, 0.0, 1.0, 1.0))` döndürerek sıfır değişiklik yapar.
    """
    if fps <= 0.0:
        return 0.0, (0.0, 0.0, 1.0, 1.0)

    max_intro_s = min(6.0, duration_s * 0.40) if duration_s > 0 else 6.0
    content_start_s = 0.0
    sampled_gray: list[np.ndarray] = []

    # 1) İlk karelerden siyah başlık kartını atla
    probe_times = [round(t * 0.5, 2) for t in range(int(max_intro_s * 2) + 1)]
    for t_s in probe_times:
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(round(t_s * fps)))
        ok, frame = cap.read()
        if not ok or frame is None or frame.ndim < 2:
            break
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        mean_luma = float(np.mean(gray))
        p90_luma = float(np.percentile(gray, 90))
        if mean_luma < dark_mean_thresh and p90_luma < dark_p90_thresh:
            continue
        content_start_s = t_s
        sampled_gray.append(gray)
        break

    if not sampled_gray:
        return 0.0, (0.0, 0.0, 1.0, 1.0)

    # 2) İçerik bölgesinden 2 ek kare örnekle ve sabit siyah pillarbox/letterbox var mı kontrol et
    for offset_s in (1.5, 3.5):
        t_s = content_start_s + offset_s
        if duration_s > 0 and t_s >= duration_s - 0.2:
            break
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(round(t_s * fps)))
        ok, frame = cap.read()
        if ok and frame is not None and frame.ndim >= 2:
            sampled_gray.append(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY))

    h, w = sampled_gray[0].shape[:2]
    if w < 32 or h < 32:
        return content_start_s, (0.0, 0.0, 1.0, 1.0)

    col_p90 = np.max([np.percentile(g, 90, axis=0) for g in sampled_gray], axis=0)
    row_p90 = np.max([np.percentile(g, 90, axis=1) for g in sampled_gray], axis=0)

    non_black_cols = np.where(col_p90 >= border_p90_thresh)[0]
    non_black_rows = np.where(row_p90 >= border_p90_thresh)[0]

    cx1, cy1, cx2, cy2 = 0.0, 0.0, 1.0, 1.0
    if len(non_black_cols) >= max(16, int(0.20 * w)):
        lx = int(non_black_cols[0])
        rx = int(non_black_cols[-1]) + 1
        border_w_frac = (lx + (w - rx)) / float(w)
        if border_w_frac >= min_border_frac and (rx - lx) >= int(0.25 * w):
            cx1 = max(0.0, lx / float(w))
            cx2 = min(1.0, rx / float(w))

    if len(non_black_rows) >= max(16, int(0.20 * h)):
        ty = int(non_black_rows[0])
        by = int(non_black_rows[-1]) + 1
        border_h_frac = (ty + (h - by)) / float(h)
        if border_h_frac >= min_border_frac and (by - ty) >= int(0.25 * h):
            cy1 = max(0.0, ty / float(h))
            cy2 = min(1.0, by / float(h))

    return content_start_s, (cx1, cy1, cx2, cy2)


def map_tiles_to_content_region(
    tiles: tuple[tuple[float, float, float, float], ...],
    content_box: tuple[float, float, float, float],
) -> tuple[tuple[float, float, float, float], ...]:
    """Keşif ızgarasını aktif içerik bölgesine (pillarbox dışı alana) eşler."""
    cx1, cy1, cx2, cy2 = content_box
    cw = max(1e-6, cx2 - cx1)
    ch = max(1e-6, cy2 - cy1)
    if cx1 <= 0.001 and cy1 <= 0.001 and cx2 >= 0.999 and cy2 >= 0.999:
        return tiles
    return tuple(
        (
            cx1 + tx1 * cw,
            cy1 + ty1 * ch,
            cx1 + tx2 * cw,
            cy1 + ty2 * ch,
        )
        for tx1, ty1, tx2, ty2 in tiles
    )


def cluster_discovery_faces(
    frame_detections: list[list[FaceObservation]],
    cluster_radius: float = 0.11,
    min_hits: int = 2,
) -> list[tuple[float, float, float, float]]:
    """Keşif karelerindeki yüzleri uzamsal kümeler halinde birleştirir."""
    max_concurrent = max((len(dets) for dets in frame_detections), default=0)
    clusters: list[list[FaceObservation]] = []
    for dets in frame_detections:
        for obs in dets:
            cx, cy = obs.center
            best_idx = None
            best_dist = cluster_radius
            for idx, members in enumerate(clusters):
                mx = float(np.median([m.center[0] for m in members]))
                my = float(np.median([m.center[1] for m in members]))
                dist = math.hypot(cx - mx, cy - my)
                if dist < best_dist:
                    best_dist = dist
                    best_idx = idx
            if best_idx is None:
                clusters.append([obs])
            else:
                clusters[best_idx].append(obs)

    anchors: list[tuple[float, float, float, float]] = []
    for members in clusters:
        if len(members) >= min_hits:
            box = tuple(
                float(np.median([m.bbox[i] for m in members])) for i in range(4)
            )
            anchors.append(box)  # type: ignore[arg-type]

    # Hiç küme min_hits'i geçemediyse en çok görülen 1-2 kümeye düş (kısa/hareketli klipler için).
    if not anchors and clusters:
        clusters.sort(key=len, reverse=True)
        for members in clusters[:3]:
            box = tuple(
                float(np.median([m.bbox[i] for m in members])) for i in range(4)
            )
            anchors.append(box)  # type: ignore[arg-type]

    # Hiçbir tek karede aynı anda 2+ yüz görünmediyse (max_concurrent == 1),
    # hareketli tek bebeğin iki ayrı kümeye bölünüp sahte yetişkin üretmesini önle.
    if max_concurrent == 1 and len(anchors) >= 2:
        all_obs = [obs for dets in frame_detections for obs in dets]
        if all_obs:
            merged = tuple(
                float(np.median([m.bbox[i] for m in all_obs])) for i in range(4)
            )
            return [merged]  # type: ignore[list-item]

    anchors.sort(key=lambda b: (b[0] + b[2]) * 0.5)
    return anchors


def assign_roles(
    anchors: list[tuple[float, float, float, float]],
    *,
    min_vertical_margin: float = 0.035,
) -> tuple[str, str, Optional[int], list[int]]:
    """Tespit edilen yüz çapalarına çocuk / yetişkin rollerini otomatik atar.

    Sağ/sol konum varsayımı yapmaz; 2 veya 3+ kişili sahneleri destekler.
    Temel fiziksel sinyal: oyun/masa sahnesinde 12-36 aylık çocuğun yüzü
    yetişkin(ler)e göre kadrajda daha aşağıda (y değeri daha büyük) ve
    genellikle biraz daha küçüktür. Ayrım belirsizse zorunlu karar vermez.

    Dönüş: (status, reason, child_index, adult_indices)
    """
    n = len(anchors)
    if n == 0:
        return ("no_faces", "Keşif penceresinde hiç yüz tespit edilmedi.", None, [])
    if n == 1:
        return (
            "single_person_assumed_child",
            "Sahnede yalnızca 1 kararlı yüz bulundu; tek kişi çocuk adayı kabul edildi (yetişkin görünmüyor).",
            0,
            [],
        )

    centers_y = [(b[1] + b[3]) * 0.5 for b in anchors]
    heights = [max(1e-6, b[3] - b[1]) for b in anchors]

    # En aşağıda (en büyük y) olan aday.
    ranked_by_y = sorted(range(n), key=lambda i: centers_y[i], reverse=True)
    lowest_idx = ranked_by_y[0]
    second_lowest_idx = ranked_by_y[1]
    y_margin = centers_y[lowest_idx] - centers_y[second_lowest_idx]

    if y_margin >= min_vertical_margin:
        adults = [i for i in range(n) if i != lowest_idx]
        return (
            "ok",
            f"Çocuk yüzü dikey konum farkıyla (+{y_margin:.3f}) {n} kişi arasından otomatik ayrıldı.",
            lowest_idx,
            adults,
        )

    # Dikey fark çok yakınsa yüz boyutu oranı yardımcı sinyal olarak kontrol edilir
    # (çocuk yüzü yetişkin yüzünden belirgin biçimde daha küçükse).
    smallest_idx = min(range(n), key=lambda i: heights[i])
    other_heights = [heights[i] for i in range(n) if i != smallest_idx]
    size_ratio = heights[smallest_idx] / max(1e-6, float(np.median(other_heights)))
    if size_ratio <= 0.84 and centers_y[smallest_idx] >= float(np.median(centers_y)) - 0.015:
        adults = [i for i in range(n) if i != smallest_idx]
        return (
            "ok",
            f"Çocuk yüzü göreli yüz boyutu oranıyla ({size_ratio:.2f}) {n} kişi arasından otomatik ayrıldı.",
            smallest_idx,
            adults,
        )

    return (
        "ambiguous_roles",
        f"{n} yüz bulundu ancak dikey fark ({y_margin:.3f}) ve boyut oranı ({size_ratio:.2f}) çocuk/yetişkin ayrımı için belirsiz.",
        None,
        list(range(n)),
    )


def prune_spurious_low_coverage_tracks(
    tracks: list[PersonTrack],
    status: str,
    reason: str,
    child_idx: Optional[int],
    adult_indices: list[int],
    *,
    min_child_coverage: float = 0.15,
    min_strong_coverage: float = 0.40,
    max_relative_ratio: float = 0.25,
) -> tuple[list[PersonTrack], str, str, Optional[int], list[int]]:
    """Tam video takibi sonrası geçici sahte yüz izlerini (ör. pantolon/kitap kıvrımı) ayıklar.

    Yalnızca en az 2 güçlü yüz izi kalıyor ve `assign_roles` bu izleri temizce
    çocuk/yetişkin olarak ayırabiliyorsa (<%15 kapsama sahip hayalet çocuk veya
    <%8 kapsama sahip geçici sahte izleri) temizler; 2 kişilik gerçek sahnelerde
    düşük görünürlüklü gerçek bir çocuk asla elenmez.
    """
    if len(tracks) < 3:
        return tracks, status, reason, child_idx, adult_indices

    max_cov = max((t.coverage_ratio for t in tracks), default=0.0)
    if max_cov < min_strong_coverage:
        return tracks, status, reason, child_idx, adult_indices

    child_is_phantom = (
        child_idx is not None
        and 0 <= child_idx < len(tracks)
        and tracks[child_idx].coverage_ratio < min_child_coverage
        and tracks[child_idx].coverage_ratio < max_relative_ratio * max_cov
    )
    has_tiny_phantom = any(
        t.coverage_ratio < 0.08 and t.coverage_ratio < max_relative_ratio * max_cov
        for t in tracks
    )
    if not child_is_phantom and not has_tiny_phantom:
        return tracks, status, reason, child_idx, adult_indices

    cutoff = min_child_coverage if child_is_phantom else 0.08
    kept = [
        t
        for t in tracks
        if not (t.coverage_ratio < cutoff and t.coverage_ratio < max_relative_ratio * max_cov)
    ]
    if len(kept) < 2 or len(kept) == len(tracks):
        return tracks, status, reason, child_idx, adult_indices

    new_status, new_reason, new_child_idx, new_adult_indices = assign_roles(
        [t.anchor_bbox for t in kept]
    )
    if new_status != "ok" or new_child_idx is None:
        return tracks, status, reason, child_idx, adult_indices

    rebuilt: list[PersonTrack] = []
    adult_counter = 0
    for idx, tr in enumerate(kept):
        if idx == new_child_idx:
            pid, role = "child", "child"
        elif idx in new_adult_indices:
            adult_counter += 1
            pid, role = f"adult_{adult_counter}", "adult"
        else:
            pid, role = f"person_{idx + 1}", "unknown"
        rebuilt.append(
            PersonTrack(
                person_id=pid,
                role=role,
                anchor_bbox=tr.anchor_bbox,
                observations=tr.observations,
                total_sampled_frames=tr.total_sampled_frames,
            )
        )
    return rebuilt, new_status, new_reason, new_child_idx, new_adult_indices


def _extract_observations_from_crop(
    landmarker: Any,
    rgb: np.ndarray,
    frame_index: int,
    time_s: float,
    crop_norm: tuple[float, float, float, float],
    mp_module: Any,
) -> list[FaceObservation]:
    h, w = rgb.shape[:2]
    x1 = max(0, min(w - 1, int(round(crop_norm[0] * w))))
    y1 = max(0, min(h - 1, int(round(crop_norm[1] * h))))
    x2 = max(x1 + 1, min(w, int(round(crop_norm[2] * w))))
    y2 = max(y1 + 1, min(h, int(round(crop_norm[3] * h))))
    if x2 - x1 < 24 or y2 - y1 < 24:
        return []

    crop = np.ascontiguousarray(rgb[y1:y2, x1:x2])
    res = landmarker.detect(mp_module.Image(image_format=mp_module.ImageFormat.SRGB, data=crop))
    out: list[FaceObservation] = []
    cw, ch = float(x2 - x1), float(y2 - y1)

    for idx, lms in enumerate(res.face_landmarks or []):
        xs = [(x1 + p.x * cw) / w for p in lms]
        ys = [(y1 + p.y * ch) / h for p in lms]
        bx1, by1 = max(0.0, min(xs)), max(0.0, min(ys))
        bx2, by2 = min(1.0, max(xs)), min(1.0, max(ys))
        bw_norm = bx2 - bx1
        bh_norm = by2 - by1
        cy_norm = 0.5 * (by1 + by2)
        width_px = bw_norm * w
        # Sahte yüz koruması: yatay (16:9) videoda en alt %28 (masa altı/halı), dikey (9:16) telefon kaydında en alt %16 elenir.
        max_cy_norm = 0.84 if h > w else 0.72
        if cy_norm > max_cy_norm or bh_norm <= 0.02 or width_px < 22.0:
            continue
        aspect = (bw_norm * w) / max(1.0, bh_norm * h)
        if not (0.45 <= aspect <= 1.45):
            continue

        yaw = pitch = roll = None
        rot_list = None
        if res.facial_transformation_matrixes and idx < len(res.facial_transformation_matrixes):
            mat = np.asarray(res.facial_transformation_matrixes[idx], dtype=np.float64)
            yaw, pitch, roll = rotation_matrix_to_euler_deg(mat)
            rot_list = mat[:3, :3].tolist()

        smile_score = None
        jaw_open = None
        if res.face_blendshapes and idx < len(res.face_blendshapes):
            bs = {b.category_name: float(b.score) for b in res.face_blendshapes[idx]}
            if "mouthSmileLeft" in bs and "mouthSmileRight" in bs:
                smile_score = 0.5 * (bs["mouthSmileLeft"] + bs["mouthSmileRight"])
            if "jawOpen" in bs:
                jaw_open = bs["jawOpen"]

        out.append(
            FaceObservation(
                frame_index=frame_index,
                time_s=time_s,
                bbox=(bx1, by1, bx2, by2),
                face_width_px=width_px,
                yaw_deg=yaw,
                pitch_deg=pitch,
                roll_deg=roll,
                rotation_matrix=rot_list,
                smile_score=smile_score,
                jaw_open=jaw_open,
            )
        )
    return out


def _focus_crop_around(
    bbox: tuple[float, float, float, float],
    crop_w: float = 0.34,
    crop_h: float = 0.50,
) -> tuple[float, float, float, float]:
    cx = (bbox[0] + bbox[2]) * 0.5
    cy = (bbox[1] + bbox[3]) * 0.5
    x1 = max(0.0, min(1.0 - crop_w, cx - crop_w * 0.5))
    y1 = max(0.0, min(1.0 - crop_h, cy - crop_h * 0.5))
    return (x1, y1, min(1.0, x1 + crop_w), min(1.0, y1 + crop_h))


def track_scene_faces(
    video_path: str | Path,
    face_model_path: str | Path,
    *,
    sample_fps: float = 4.0,
    discovery_seconds: float = 6.0,
    discovery_step_s: float = 0.6,
    min_detection_confidence: float = 0.40,
    progress_cb: Optional[Callable[[str, float], None]] = None,
) -> SceneTrackingResult:
    """Video boyunca tüm kişilerin yüzlerini otonom olarak keşfeder ve takip eder."""
    import mediapipe as mp
    from mediapipe.tasks.python.vision import FaceLandmarker, FaceLandmarkerOptions, RunningMode

    video_path = Path(video_path)
    face_model_path = Path(face_model_path)
    if not video_path.is_file():
        raise FileNotFoundError(f"Video bulunamadı: {video_path}")
    if not face_model_path.is_file():
        raise FileNotFoundError(f"FaceLandmarker modeli bulunamadı: {face_model_path}")

    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise RuntimeError(f"Video açılamadı: {video_path}")

    try:
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
        if not math.isfinite(fps) or fps <= 0.0:
            raise ValueError("Video FPS değeri okunamadı.")
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        reported_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        duration_s = reported_frames / fps if reported_frames > 0 else 0.0

        options = FaceLandmarkerOptions(
            base_options=load_mediapipe_base_options(face_model_path),
            running_mode=RunningMode.IMAGE,
            num_faces=4,
            min_face_detection_confidence=min_detection_confidence,
            min_face_presence_confidence=min_detection_confidence,
            output_face_blendshapes=True,
            output_facial_transformation_matrixes=True,
        )

        @contextlib.contextmanager
        def _quiet_stderr():
            try:
                saved = os.dup(2)
                dn = os.open(os.devnull, os.O_WRONLY)
                try:
                    os.dup2(dn, 2)
                    yield
                finally:
                    os.dup2(saved, 2)
                    os.close(saved)
                    os.close(dn)
            except OSError:
                yield

        with _quiet_stderr():
            landmarker = FaceLandmarker.create_from_options(options)
        with landmarker:
            # 1) İlk keşif penceresi: siyah başlık kartını atla, pillarbox dışı aktif alanda 4x2 ızgara tara.
            content_start_s, content_box = detect_content_region_and_start(cap, fps, duration_s)
            active_tiles = map_tiles_to_content_region(DISCOVERY_TILES, content_box)
            start_frame = max(0, int(round(content_start_s * fps)))
            discovery_end_s = min(
                content_start_s + discovery_seconds,
                duration_s if duration_s > 0 else content_start_s + discovery_seconds,
            )
            step_frames = max(1, int(round(discovery_step_s * fps)))
            max_disc_frame = max(start_frame + 1, int(round(discovery_end_s * fps)))
            disc_detections: list[list[FaceObservation]] = []

            def _scan_discovery_range(f_start: int, f_end: int, f_step: int) -> None:
                nonlocal width, height
                for f_idx in range(f_start, f_end, f_step):
                    cap.set(cv2.CAP_PROP_POS_FRAMES, f_idx)
                    ok, frame = cap.read()
                    if not ok:
                        break
                    # Telefon dikey (rotation=90) MP4'lerinde cap.get() döndürme öncesi boyutu verebilir;
                    # gerçek decode edilen kare boyutunu (frame.shape) esas al.
                    if frame is not None and frame.ndim >= 2:
                        fh, fw = int(frame.shape[0]), int(frame.shape[1])
                        if fw > 0 and fh > 0:
                            width, height = fw, fh
                    rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                    t_s = f_idx / fps
                    raw_obs: list[FaceObservation] = []
                    for tile in active_tiles:
                        raw_obs.extend(_extract_observations_from_crop(landmarker, rgb, f_idx, t_s, tile, mp))
                    disc_detections.append(deduplicate_observations(raw_obs))

            _scan_discovery_range(start_frame, max_disc_frame, step_frames)

            # İlk pencerede yüz bulunamadıysa (ör. çocuk başında yere bakıyorsa) dinamik keşif uzatması yap.
            if not any(disc_detections) and duration_s > discovery_end_s + 1.0:
                ext_end_s = min(duration_s, content_start_s + 18.0)
                ext_max_frame = max(max_disc_frame, int(round(ext_end_s * fps)))
                _scan_discovery_range(max_disc_frame, ext_max_frame, max(1, int(round(1.2 * fps))))

            anchors = cluster_discovery_faces(disc_detections)
            status, reason, child_idx, adult_indices = assign_roles(anchors)

            tracks: list[PersonTrack] = []
            adult_counter = 0
            for idx, box in enumerate(anchors):
                if idx == child_idx:
                    pid, role = "child", "child"
                elif idx in adult_indices and status == "ok":
                    adult_counter += 1
                    pid, role = f"adult_{adult_counter}", "adult"
                else:
                    pid, role = f"person_{idx + 1}", "unknown"
                tracks.append(PersonTrack(person_id=pid, role=role, anchor_bbox=box))

            if not tracks:
                return SceneTrackingResult(
                    status=status,
                    role_reason=reason,
                    video_width=width,
                    video_height=height,
                    fps=fps,
                    duration_s=duration_s,
                    sample_fps=sample_fps,
                    sampled_frame_count=0,
                    child_track=None,
                    adult_tracks=[],
                    all_tracks=[],
                )

            # 2) Tüm video boyunca odak pencereli hızlı takip.
            cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
            stride = max(1, int(round(fps / max(0.5, sample_fps))))
            actual_sample_fps = fps / stride
            last_boxes = [t.anchor_bbox for t in tracks]
            sampled_count = 0
            frame_idx = 0

            while True:
                ok, frame = cap.read()
                if not ok:
                    break
                if frame_idx % stride == 0:
                    sampled_count += 1
                    t_s = frame_idx / fps
                    rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                    for t_i, track in enumerate(tracks):
                        crop_norm = _focus_crop_around(last_boxes[t_i])
                        cands = _extract_observations_from_crop(landmarker, rgb, frame_idx, t_s, crop_norm, mp)
                        if not cands:
                            # Hafifçe büyütülmüş yedek odak penceresi (baş ani hareket ettiyse)
                            wide_crop = _focus_crop_around(track.anchor_bbox, crop_w=0.45, crop_h=0.62)
                            cands = _extract_observations_from_crop(landmarker, rgb, frame_idx, t_s, wide_crop, mp)
                        if cands:
                            # Önceki konuma ve başlangıç çapasına en yakın adayı seç
                            lx, ly = (
                                (last_boxes[t_i][0] + last_boxes[t_i][2]) * 0.5,
                                (last_boxes[t_i][1] + last_boxes[t_i][3]) * 0.5,
                            )
                            ax, ay = (
                                (track.anchor_bbox[0] + track.anchor_bbox[2]) * 0.5,
                                (track.anchor_bbox[1] + track.anchor_bbox[3]) * 0.5,
                            )
                            best = min(
                                cands,
                                key=lambda c: 0.65 * math.hypot(c.center[0] - lx, c.center[1] - ly)
                                + 0.35 * math.hypot(c.center[0] - ax, c.center[1] - ay),
                            )
                            # Başka bir kişinin yüzüne sıçramayı engelle
                            dist_anchor = math.hypot(best.center[0] - ax, best.center[1] - ay)
                            if dist_anchor <= 0.22:
                                track.observations.append(best)
                                last_boxes[t_i] = best.bbox
                    if progress_cb and reported_frames > 0 and sampled_count % 20 == 0:
                        progress_cb("tracking", min(1.0, frame_idx / reported_frames))
                frame_idx += 1

            actual_duration = frame_idx / fps if frame_idx > 0 else duration_s
            for track in tracks:
                track.total_sampled_frames = sampled_count

            tracks, status, reason, child_idx, adult_indices = prune_spurious_low_coverage_tracks(
                tracks,
                status,
                reason,
                child_idx,
                adult_indices,
            )

            child_track = tracks[child_idx] if child_idx is not None else None
            adult_tracks = [tracks[i] for i in adult_indices if status == "ok"]

            return SceneTrackingResult(
                status=status,
                role_reason=reason,
                video_width=width,
                video_height=height,
                fps=fps,
                duration_s=actual_duration,
                sample_fps=actual_sample_fps,
                sampled_frame_count=sampled_count,
                child_track=child_track,
                adult_tracks=adult_tracks,
                all_tracks=tracks,
            )
    finally:
        cap.release()
