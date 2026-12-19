"""Hafif MediaPipe PoseLandmarker -> COCO-WholeBody (133 nokta) iskelet köprüsü.

Celil'in `headpose_benchmark/common/d06.py` (el çırpma / motor taklit) ve
`common/d08.py` (yetişkin jest desteği) saf NumPy kural motorlarını ağır GPU
modelleri olmadan çalıştırmak için 33 noktalı MediaPipe Pose iskeletini
COCO-133 dizisine dönüştürür ve çocuk / yetişkin rollerine eşler.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from pathlib import Path
from typing import Any, Optional

import cv2
import numpy as np

from .person_tracker import SceneTrackingResult


# MediaPipe Pose 33 -> COCO-WholeBody 133 anahtar nokta eşlemesi
MP_TO_COCO: tuple[tuple[int, int], ...] = (
    (0, 0),    # nose
    (11, 5),   # left shoulder
    (12, 6),   # right shoulder
    (13, 7),   # left elbow
    (14, 8),   # right elbow
    (15, 9),   # left wrist
    (16, 10),  # right wrist
    (23, 11),  # left hip
    (24, 12),  # right hip
)


@dataclass
class PoseTrackResult:
    """Video boyunca çocuk ve yetişkin(ler) için COCO-133 uyumlu iskelet serileri."""

    fps: float
    sample_fps: float
    frame_count: int
    child: np.ndarray                 # [T, 133, 2], eksik noktalar NaN
    adults: list[np.ndarray]          # her yetişkin için [T, 133, 2]
    adult_anchors_x: list[float]      # her yetişkinin normalize yatay konumu

    @property
    def has_child(self) -> bool:
        return bool(np.isfinite(self.child[:, [5, 6, 9, 10], 0]).any())


def mp_pose_to_coco133(
    landmarks: Any,
    width: int,
    height: int,
    *,
    min_visibility: float = 0.25,
) -> np.ndarray:
    """Tek bir MediaPipe 33-nokta pozunu piksel koordinatlı [133, 2] COCO dizisine çevirir."""
    out = np.full((133, 2), np.nan, dtype=np.float32)
    for mp_i, coco_i in MP_TO_COCO:
        lm = landmarks[mp_i]
        vis = float(getattr(lm, "visibility", 1.0))
        if vis < min_visibility:
            continue
        x = float(lm.x) * width
        y = float(lm.y) * height
        if math.isfinite(x) and math.isfinite(y):
            out[coco_i] = (x, y)

    # Sol/sağ avuç merkezi (MediaPipe wrist + pinky + index: 15,17,19 ve 16,18,20)
    # Bilekler çırpma anında sıfıra inmezken avuç merkezi çok daha yakın temas gösterir.
    for w_i, p_i, idx_i, coco_wr in ((15, 17, 19, 9), (16, 18, 20, 10)):
        pts = []
        for mp_i in (w_i, p_i, idx_i):
            lm = landmarks[mp_i]
            if float(getattr(lm, "visibility", 1.0)) >= min_visibility:
                x, y = float(lm.x) * width, float(lm.y) * height
                if math.isfinite(x) and math.isfinite(y):
                    pts.append((x, y))
        if pts:
            out[coco_wr] = np.mean(pts, axis=0)

    nose = landmarks[0]
    if float(getattr(nose, "visibility", 1.0)) >= min_visibility:
        nx, ny = float(nose.x) * width, float(nose.y) * height
        # Yüz merkezi için burun etrafında 20 küçük nokta (d08.face_box uyumluluğu)
        if math.isfinite(nx) and math.isfinite(ny):
            for idx in range(23, 45):
                angle = (idx - 23) * (2.0 * math.pi / 22.0)
                out[idx] = (nx + 12.0 * math.cos(angle), ny + 14.0 * math.sin(angle))
    return out


def extract_pose_tracks(
    video_path: str | Path,
    pose_model_path: str | Path,
    tracking: SceneTrackingResult,
    *,
    sample_fps: float = 6.0,
    min_detection_confidence: float = 0.35,
) -> Optional[PoseTrackResult]:
    """Video boyunca çocuk ve yetişkin iskeletlerini (COCO-133) çıkarır."""
    pose_model_path = Path(pose_model_path)
    if not pose_model_path.is_file():
        return None

    import mediapipe as mp
    from mediapipe.tasks.python import BaseOptions
    from mediapipe.tasks.python.vision import PoseLandmarker, PoseLandmarkerOptions, RunningMode

    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return None

    try:
        fps = tracking.fps
        width, height = tracking.video_width, tracking.video_height
        stride = max(1, int(round(fps / max(1.0, sample_fps))))
        actual_fps = fps / stride

        child_anchor = None
        if tracking.child_track is not None:
            b = tracking.child_track.anchor_bbox
            child_anchor = (0.5 * (b[0] + b[2]), 0.5 * (b[1] + b[3]))

        adult_anchors: list[tuple[float, float]] = []
        for at in tracking.adult_tracks:
            b = at.anchor_bbox
            adult_anchors.append((0.5 * (b[0] + b[2]), 0.5 * (b[1] + b[3])))

        options = PoseLandmarkerOptions(
            base_options=BaseOptions(model_asset_path=str(pose_model_path)),
            running_mode=RunningMode.IMAGE,
            num_poses=4,
            min_pose_detection_confidence=min_detection_confidence,
            min_pose_presence_confidence=min_detection_confidence,
        )

        child_frames: list[np.ndarray] = []
        # Yetişkinler keşifte yüzü görünmese bile (90° yan profil: Mert/Deniz) iskeletten otomatik yakalanır!
        adult_buckets: list[tuple[float, list[np.ndarray]]] = [(ax, []) for ax, _ in adult_anchors]

        with PoseLandmarker.create_from_options(options) as landmarker:
            frame_idx = 0
            sample_idx = 0
            while True:
                ok, frame = cap.read()
                if not ok:
                    break
                if frame_idx % stride == 0:
                    rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                    res = landmarker.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb))
                    poses = res.pose_landmarks or []

                    child_k = np.full((133, 2), np.nan, dtype=np.float32)
                    used_indices: set[int] = set()

                    # 1) Çocuğa en yakın iskeleti eşle
                    if child_anchor is not None and poses:
                        best_i = None
                        best_d = 0.22
                        for i, lms in enumerate(poses):
                            d = math.hypot(float(lms[0].x) - child_anchor[0], float(lms[0].y) - child_anchor[1])
                            if d < best_d:
                                best_d = d
                                best_i = i
                        if best_i is not None:
                            child_k = mp_pose_to_coco133(poses[best_i], width, height)
                            used_indices.add(best_i)
                    child_frames.append(child_k)

                    # Mevcut yetişkin kovalarını bu kare için NaN ile genişlet
                    for _, bucket in adult_buckets:
                        bucket.append(np.full((133, 2), np.nan, dtype=np.float32))

                    # 2) Kalan iskeletleri yetişkin kovalarına yatay konuma göre eşle (yeni yan-profil yetişkin dahil)
                    for i, lms in enumerate(poses):
                        if i in used_indices:
                            continue
                        px = float(lms[0].x)
                        k133 = mp_pose_to_coco133(lms, width, height)
                        # Mevcut bir yetişkin kovasına yakınsa oraya yaz
                        matched_b = None
                        best_dx = 0.16
                        for b_i, (bx, _) in enumerate(adult_buckets):
                            dx = abs(px - bx)
                            if dx < best_dx:
                                best_dx = dx
                                matched_b = b_i
                        if matched_b is not None:
                            adult_buckets[matched_b][1][-1] = k133
                        elif len(adult_buckets) < 3:
                            # Yüzü 90° yan profilde kalan yeni yetişkin (ör. Mert'te baba, Deniz'de anne)
                            prev_empty = [np.full((133, 2), np.nan, dtype=np.float32) for _ in range(sample_idx)]
                            prev_empty.append(k133)
                            adult_buckets.append((px, prev_empty))
                    sample_idx += 1
                frame_idx += 1

        if not child_frames:
            return None

        child_arr = np.stack(child_frames, axis=0)
        adults_arr = [np.stack(b, axis=0) for _, b in adult_buckets if sum(np.isfinite(x[0, 0]) for x in b) >= 5]
        adult_xs = [ax for ax, b in adult_buckets if sum(np.isfinite(x[0, 0]) for x in b) >= 5]

        return PoseTrackResult(
            fps=fps,
            sample_fps=actual_fps,
            frame_count=len(child_frames),
            child=child_arr,
            adults=adults_arr,
            adult_anchors_x=adult_xs,
        )
    finally:
        cap.release()


def extract_adult_window_poses(
    video_path: str | Path,
    pose_model_path: str | Path,
    adult_anchor_x: float,
    start_s: float,
    end_s: float,
    *,
    child_anchor_xy: Optional[tuple[float, float]] = None,
    target_fps: float = 12.0,
    min_detection_confidence: float = 0.35,
) -> tuple[float, float, np.ndarray]:
    """Belirli bir zaman penceresinde tek yetişkin için yüksek FPS (12 Hz) iskelet çıkarır."""
    import mediapipe as mp
    from mediapipe.tasks.python import BaseOptions
    from mediapipe.tasks.python.vision import PoseLandmarker, PoseLandmarkerOptions, RunningMode

    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return start_s, target_fps, np.empty((0, 133, 2), dtype=np.float32)

    try:
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 24.0)
        w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
        h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        stride = max(1, int(round(fps / max(1.0, target_fps))))
        actual_fps = fps / stride
        f0 = max(0, int(start_s * fps))
        f1 = min(total, int(end_s * fps))
        if f1 <= f0:
            return start_s, actual_fps, np.empty((0, 133, 2), dtype=np.float32)

        opts = PoseLandmarkerOptions(
            base_options=BaseOptions(model_asset_path=str(pose_model_path)),
            running_mode=RunningMode.IMAGE,
            num_poses=4,
            min_pose_detection_confidence=min_detection_confidence,
            min_pose_presence_confidence=min_detection_confidence,
        )
        frames: list[np.ndarray] = []
        cap.set(cv2.CAP_PROP_POS_FRAMES, f0)
        with PoseLandmarker.create_from_options(opts) as lm:
            for fi in range(f0, f1):
                ok, fr = cap.read()
                if not ok:
                    break
                if (fi - f0) % stride != 0:
                    continue
                res = lm.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=cv2.cvtColor(fr, cv2.COLOR_BGR2RGB)))
                k_out = np.full((133, 2), np.nan, dtype=np.float32)
                best_dx = 0.18
                for p in (res.pose_landmarks or []):
                    px, py = float(p[0].x), float(p[0].y)
                    if child_anchor_xy is not None and math.hypot(px - child_anchor_xy[0], py - child_anchor_xy[1]) < 0.14:
                        continue
                    dx = abs(px - adult_anchor_x)
                    if dx < best_dx:
                        best_dx = dx
                        k_out = mp_pose_to_coco133(p, w, h)
                frames.append(k_out)
        if not frames:
            return f0 / fps, actual_fps, np.empty((0, 133, 2), dtype=np.float32)
        return f0 / fps, actual_fps, np.stack(frames, axis=0)
    finally:
        cap.release()


def extract_child_crop_window_poses(
    video_path: str | Path,
    pose_model_path: str | Path,
    child_face_bbox: tuple[float, float, float, float],
    start_s: float,
    end_s: float,
    *,
    target_fps: float = 12.0,
    min_detection_confidence: float = 0.30,
) -> tuple[float, float, np.ndarray]:
    """Çocuk çevresinde odak kırpımıyla yüksek FPS (12 Hz) iskelet çıkarır (küçük/uzak çocuklar için)."""
    import mediapipe as mp
    from mediapipe.tasks.python import BaseOptions
    from mediapipe.tasks.python.vision import PoseLandmarker, PoseLandmarkerOptions, RunningMode

    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return start_s, target_fps, np.empty((0, 133, 2), dtype=np.float32)

    try:
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 24.0)
        w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
        h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        stride = max(1, int(round(fps / max(1.0, target_fps))))
        actual_fps = fps / stride
        f0 = max(0, int(start_s * fps))
        f1 = min(total, int(end_s * fps))
        if f1 <= f0 or w <= 0 or h <= 0:
            return start_s, actual_fps, np.empty((0, 133, 2), dtype=np.float32)

        fcx = 0.5 * (child_face_bbox[0] + child_face_bbox[2])
        fcy = 0.5 * (child_face_bbox[1] + child_face_bbox[3])
        x1 = max(0, int((fcx - 0.16) * w))
        x2 = min(w, int((fcx + 0.16) * w))
        y1 = max(0, int((fcy - 0.12) * h))
        y2 = min(h, int((fcy + 0.50) * h))
        cw, ch = x2 - x1, y2 - y1
        if cw < 32 or ch < 32:
            return start_s, actual_fps, np.empty((0, 133, 2), dtype=np.float32)

        opts = PoseLandmarkerOptions(
            base_options=BaseOptions(model_asset_path=str(pose_model_path)),
            running_mode=RunningMode.IMAGE,
            num_poses=1,
            min_pose_detection_confidence=min_detection_confidence,
            min_pose_presence_confidence=min_detection_confidence,
        )
        frames: list[np.ndarray] = []
        cap.set(cv2.CAP_PROP_POS_FRAMES, f0)
        with PoseLandmarker.create_from_options(opts) as lm:
            for fi in range(f0, f1):
                ok, fr = cap.read()
                if not ok:
                    break
                if (fi - f0) % stride != 0:
                    continue
                crop = fr[y1:y2, x1:x2]
                res = lm.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=cv2.cvtColor(crop, cv2.COLOR_BGR2RGB)))
                if res.pose_landmarks:
                    k_out = mp_pose_to_coco133(res.pose_landmarks[0], cw, ch)
                    # Kırpım koordinatlarını tam kare piksel koordinatına çevir (HELP_DIST uyumu için)
                    valid = np.isfinite(k_out[:, 0])
                    k_out[valid, 0] += float(x1)
                    k_out[valid, 1] += float(y1)
                else:
                    k_out = np.full((133, 2), np.nan, dtype=np.float32)
                frames.append(k_out)
        if not frames:
            return f0 / fps, actual_fps, np.empty((0, 133, 2), dtype=np.float32)
        return f0 / fps, actual_fps, np.stack(frames, axis=0)
    finally:
        cap.release()
