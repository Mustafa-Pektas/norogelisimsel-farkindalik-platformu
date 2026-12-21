"""Hafif MediaPipe PoseLandmarker -> COCO-WholeBody (133 nokta) iskelet köprüsü.

Celil'in `headpose_benchmark/common/d06.py` (el çırpma / motor taklit) ve
`common/d08.py` (yetişkin jest desteği) saf NumPy kural motorlarını ağır GPU
modelleri olmadan çalıştırmak için 33 noktalı MediaPipe Pose iskeletini
COCO-133 dizisine dönüştürür ve çocuk / yetişkin rollerine eşler.
"""

from __future__ import annotations

import contextlib
from dataclasses import dataclass
import math
import os
from pathlib import Path
from typing import Any, Optional


@contextlib.contextmanager
def silence_native_stderr():
    """MediaPipe C++/TFLite'in stderr'e bastığı gürültülü W0000 başlatma uyarılarını bastırır."""
    try:
        fd = 2
        saved = os.dup(fd)
        devnull = os.open(os.devnull, os.O_WRONLY)
        try:
            os.dup2(devnull, fd)
            yield
        finally:
            os.dup2(saved, fd)
            os.close(saved)
            os.close(devnull)
    except OSError:
        yield

import cv2
import numpy as np

from .person_tracker import SceneTrackingResult, load_mediapipe_base_options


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
    backend: str = "mediapipe"

    @property
    def has_child(self) -> bool:
        return bool(np.isfinite(self.child[:, [5, 6, 9, 10], 0]).any())


def find_rtmw_models() -> tuple[Optional[str], Optional[str]]:
    """Celil'in RTMW-x ONNX dedektör ve 133-nokta iskelet modellerini yerel yollarda arar."""
    repo_parent = Path(__file__).resolve().parents[3]
    roots = [
        Path(os.environ.get("NOROGELISIM_MODELS", r"C:\Norogelisim_GPU\models")) / "rtmw",
        repo_parent / "calisma" / "models" / "rtmw",
    ]
    det_cands = [os.environ.get("RTMW_DET_MODEL", "")]
    pose_cands = [os.environ.get("RTMW_POSE_MODEL", "")]
    for r in roots:
        det_cands.extend([
            str(r / "yolox_m_8xb8-300e_humanart-c2c7a14a" / "20230928" / "yolox_onnx" / "yolox_m_8xb8-300e_humanart-c2c7a14a" / "end2end.onnx"),
            str(r / "yolox_m.onnx"),
        ])
        pose_cands.extend([
            str(r / "rtmw-dw-x-l_simcc-cocktail14_270e-384x288_20231122" / "end2end.onnx"),
            str(r / "rtmw_x.onnx"),
        ])
    det = next((p for p in det_cands if p and os.path.isfile(p)), None)
    pose = next((p for p in pose_cands if p and os.path.isfile(p)), None)
    return det, pose


def rtmw_keypoints_to_coco133(
    keypoints: np.ndarray,
    scores: Optional[np.ndarray] = None,
    *,
    min_score: float = 0.30,
) -> np.ndarray:
    """RTMW-x 133 nokta çıktısını düşük güvenleri NaN'a çevirerek standart [133, 2] COCO dizisine normalleştirir."""
    out = np.full((133, 2), np.nan, dtype=np.float32)
    kp = np.asarray(keypoints, dtype=np.float32)
    n = min(133, kp.shape[0])
    sc = None if scores is None else np.asarray(scores, dtype=np.float32)
    for i in range(n):
        if sc is not None and i < len(sc) and (not math.isfinite(float(sc[i])) or float(sc[i]) < min_score):
            continue
        x, y = float(kp[i, 0]), float(kp[i, 1])
        if math.isfinite(x) and math.isfinite(y):
            out[i] = (x, y)
    return out


def extract_pose_tracks_rtmw(
    video_path: str | Path,
    tracking: SceneTrackingResult,
    *,
    sample_fps: float = 6.0,
    device: str = "cuda",
    min_score: float = 0.30,
) -> Optional[PoseTrackResult]:
    """Celil `estimators/rtmw_people.py` (YOLOX-m + RTMW-x 133 nokta) GPU tüm-vücut/el iskelet çıkarıcı."""
    det_path, pose_path = find_rtmw_models()
    if not det_path or not pose_path:
        return None
    try:
        from rtmlib import Wholebody
        import onnxruntime as ort
    except ImportError:
        return None

    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return None

    try:
        use_cuda = device.startswith("cuda") and "CUDAExecutionProvider" in ort.get_available_providers()
        resolved_dev = "cuda" if use_cuda else "cpu"
        wb = Wholebody(
            det=det_path,
            det_input_size=(640, 640),
            pose=pose_path,
            pose_input_size=(288, 384),
            backend="onnxruntime",
            device=resolved_dev,
        )
        # Celil'in CPU spin önleyici ORT oturum ayarı
        if use_cuda:
            for tool, mpath in ((wb.det_model, det_path), (wb.pose_model, pose_path)):
                so = ort.SessionOptions()
                so.intra_op_num_threads = 1
                so.inter_op_num_threads = 1
                so.add_session_config_entry("session.intra_op.allow_spinning", "0")
                so.add_session_config_entry("session.inter_op.allow_spinning", "0")
                so.log_severity_level = 3
                tool.session = ort.InferenceSession(
                    mpath, sess_options=so, providers=["CUDAExecutionProvider", "CPUExecutionProvider"]
                )

        fps = tracking.fps
        width, height = tracking.video_width, tracking.video_height
        stride = max(1, int(round(fps / max(1.0, sample_fps))))
        actual_fps = fps / stride

        child_anchor = None
        if tracking.child_track is not None:
            b = tracking.child_track.anchor_bbox
            child_anchor = (0.5 * (b[0] + b[2]), 0.5 * (b[1] + b[3]))

        adult_buckets: list[tuple[float, list[np.ndarray]]] = [
            (0.5 * (at.anchor_bbox[0] + at.anchor_bbox[2]), []) for at in tracking.adult_tracks
        ]
        child_frames: list[np.ndarray] = []
        frame_idx = 0
        sample_idx = 0

        while True:
            if frame_idx % stride != 0:
                if not cap.grab():
                    break
                frame_idx += 1
                continue
            ok, bgr = cap.read()
            if not ok:
                break

            boxes = wb.det_model(bgr)
            child_frames.append(np.full((133, 2), np.nan, dtype=np.float32))
            for _, arr_list in adult_buckets:
                arr_list.append(np.full((133, 2), np.nan, dtype=np.float32))

            if len(boxes) > 0:
                kps_all, sc_all = wb.pose_model(bgr, bboxes=boxes)
                for kp_raw, sc_raw in zip(kps_all, sc_all):
                    k133 = rtmw_keypoints_to_coco133(kp_raw, sc_raw, min_score=min_score)
                    ref_pts = k133[[0, 5, 6]]
                    valid = ref_pts[np.all(np.isfinite(ref_pts), axis=1)]
                    if len(valid) == 0:
                        continue
                    px = float(np.mean(valid[:, 0])) / max(1, width)
                    py = float(np.mean(valid[:, 1])) / max(1, height)

                    if child_anchor is not None and math.hypot(px - child_anchor[0], py - child_anchor[1]) <= 0.16:
                        child_frames[-1] = k133
                        continue
                    matched_bi = None
                    best_dx = 0.18
                    for bi, (ax, _) in enumerate(adult_buckets):
                        dx = abs(px - ax)
                        if dx < best_dx:
                            best_dx = dx
                            matched_bi = bi
                    if matched_bi is not None:
                        adult_buckets[matched_bi][1][-1] = k133
                    elif len(adult_buckets) < 3:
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
            backend=f"rtmw:{resolved_dev}",
        )
    except Exception:
        return None
    finally:
        cap.release()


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

    # Celil common/d02.py L_INDEX_TIP (99) ve R_INDEX_TIP (120) uyumluluğu (MediaPipe 19/20)
    for mp_idx, coco_tip, coco_wr in ((19, 99, 9), (20, 120, 10)):
        lm = landmarks[mp_idx]
        if float(getattr(lm, "visibility", 1.0)) >= min_visibility:
            tx, ty = float(lm.x) * width, float(lm.y) * height
            if math.isfinite(tx) and math.isfinite(ty):
                out[coco_tip] = (tx, ty)
                continue
        if np.all(np.isfinite(out[coco_wr])):
            out[coco_tip] = out[coco_wr]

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
    pose_backend: str = "auto",
) -> Optional[PoseTrackResult]:
    """Video boyunca çocuk ve yetişkin iskeletlerini (COCO-133) çıkarır (RTMW-x varsa önce onu dener)."""
    if pose_backend in ("auto", "rtmw"):
        rtmw_res = extract_pose_tracks_rtmw(video_path, tracking, sample_fps=sample_fps)
        if rtmw_res is not None:
            return rtmw_res
        if pose_backend == "rtmw":
            return None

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
            base_options=load_mediapipe_base_options(pose_model_path),
            running_mode=RunningMode.IMAGE,
            num_poses=4,
            min_pose_detection_confidence=min_detection_confidence,
            min_pose_presence_confidence=min_detection_confidence,
        )

        child_frames: list[np.ndarray] = []
        # Yetişkinler keşifte yüzü görünmese bile (90° yan profil: Mert/Deniz) iskeletten otomatik yakalanır!
        adult_buckets: list[tuple[float, list[np.ndarray]]] = [(ax, []) for ax, _ in adult_anchors]

        with silence_native_stderr():
            landmarker = PoseLandmarker.create_from_options(options)
        with landmarker:
            frame_idx = 0
            sample_idx = 0
            while True:
                if frame_idx % stride != 0:
                    if not cap.grab():
                        break
                    frame_idx += 1
                    continue
                ok, frame = cap.read()
                if not ok:
                    break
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
                # Tam karede küçük çocuk iskeleti kaçtıysa (örn. kolu yukarı kalktığında 3 kişili sahne),
                # çocuğun çevresinden geniş dikey kırpımda (yukarı paylı) ikinci deneme ile kurtar.
                if child_anchor is not None and not np.isfinite(child_k[0, 0]):
                    cx_px = child_anchor[0] * width
                    half_w = max(120.0, 0.22 * width)
                    x1 = max(0, int(round(cx_px - half_w)))
                    x2 = min(width, int(round(cx_px + half_w)))
                    y1 = max(0, int(round(0.04 * height)))
                    y2 = min(height, int(round(0.96 * height)))
                    if (x2 - x1) >= 80 and (y2 - y1) >= 80:
                        crop_rgb = np.ascontiguousarray(rgb[y1:y2, x1:x2])
                        res_c = landmarker.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=crop_rgb))
                        c_poses = res_c.pose_landmarks or []
                        if c_poses:
                            best_ci = None
                            best_cd = 0.30
                            for ci, clms in enumerate(c_poses):
                                gx = (x1 + float(clms[0].x) * (x2 - x1)) / max(1, width)
                                gy = (y1 + float(clms[0].y) * (y2 - y1)) / max(1, height)
                                cd = math.hypot(gx - child_anchor[0], gy - child_anchor[1])
                                if cd < best_cd:
                                    best_cd = cd
                                    best_ci = ci
                            if best_ci is not None:
                                ck = mp_pose_to_coco133(c_poses[best_ci], x2 - x1, y2 - y1)
                                ck[:, 0] += float(x1)
                                ck[:, 1] += float(y1)
                                child_k = ck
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


def extract_adult_windows_poses_batch(
    video_path: str | Path,
    pose_model_path: str | Path,
    windows: list[tuple[float, float, float]],
    *,
    child_anchor_xy: Optional[tuple[float, float]] = None,
    target_fps: float = 12.0,
    min_detection_confidence: float = 0.35,
) -> list[tuple[float, float, np.ndarray]]:
    """Birden çok yetişkin aday penceresi için TEK PoseLandmarker + TEK VideoCapture oturumuyla 12 Hz iskelet çıkarır.

    windows: [(start_s, end_s, adult_anchor_x), ...]
    """
    if not windows:
        return []

    import mediapipe as mp
    from mediapipe.tasks.python import BaseOptions
    from mediapipe.tasks.python.vision import PoseLandmarker, PoseLandmarkerOptions, RunningMode

    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return [(s, target_fps, np.empty((0, 133, 2), dtype=np.float32)) for s, _, _ in windows]

    try:
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 24.0)
        w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
        h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        stride = max(1, int(round(fps / max(1.0, target_fps))))
        actual_fps = fps / stride

        opts = PoseLandmarkerOptions(
            base_options=load_mediapipe_base_options(pose_model_path),
            running_mode=RunningMode.IMAGE,
            num_poses=4,
            min_pose_detection_confidence=min_detection_confidence,
            min_pose_presence_confidence=min_detection_confidence,
        )
        results: list[tuple[float, float, np.ndarray]] = []
        with silence_native_stderr():
            lm = PoseLandmarker.create_from_options(opts)
        with lm:
            for start_s, end_s, adult_anchor_x in windows:
                f0 = max(0, int(start_s * fps))
                f1 = min(total, int(end_s * fps))
                if f1 <= f0:
                    results.append((start_s, actual_fps, np.empty((0, 133, 2), dtype=np.float32)))
                    continue
                frames: list[np.ndarray] = []
                cap.set(cv2.CAP_PROP_POS_FRAMES, f0)
                for fi in range(f0, f1):
                    if (fi - f0) % stride != 0:
                        if not cap.grab():
                            break
                        continue
                    ok, fr = cap.read()
                    if not ok:
                        break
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
                    results.append((f0 / fps, actual_fps, np.empty((0, 133, 2), dtype=np.float32)))
                else:
                    results.append((f0 / fps, actual_fps, np.stack(frames, axis=0)))
        return results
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
    batch = extract_adult_windows_poses_batch(
        video_path,
        pose_model_path,
        [(start_s, end_s, adult_anchor_x)],
        child_anchor_xy=child_anchor_xy,
        target_fps=target_fps,
        min_detection_confidence=min_detection_confidence,
    )
    return batch[0]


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
            base_options=load_mediapipe_base_options(pose_model_path),
            running_mode=RunningMode.IMAGE,
            num_poses=1,
            min_pose_detection_confidence=min_detection_confidence,
            min_pose_presence_confidence=min_detection_confidence,
        )
        frames: list[np.ndarray] = []
        cap.set(cv2.CAP_PROP_POS_FRAMES, f0)
        with silence_native_stderr():
            lm = PoseLandmarker.create_from_options(opts)
        with lm:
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


def _finger_extension(chain: np.ndarray) -> float:
    """Mustafa hedefe_yonelme/isaret.py parmak düzlük ölçütü (uç-kök / eklem toplamı)."""
    length = float(np.linalg.norm(np.diff(chain, axis=0), axis=1).sum())
    return float(np.linalg.norm(chain[-1] - chain[0]) / max(length, 1e-6))


def observe_pointing_hand(
    hand_landmarks_px: np.ndarray,
    forearm_vec: np.ndarray,
    *,
    min_index_ext: float = 0.92,
    max_folded_ext: float = 0.82,
    min_folded_count: int = 2,
    min_alignment: float = 0.50,
) -> Optional[dict[str, Any]]:
    """21-noktalı el geometrisinden işaret parmağı jestini doğrular (Mustafa isaret.py uyarlaması).

    İşaret parmağı düz, diğer üç parmaktan en az ikisi kıvrık ve işaret yönü ön kol
    doğrultusuyla uyumlu ise yön vektörü ve ölçütleri döndürür; değilse None.
    """
    pts = np.asarray(hand_landmarks_px, dtype=float)
    forearm = np.asarray(forearm_vec, dtype=float)
    if pts.shape[0] < 21 or not np.all(np.isfinite(pts[:21, :2])) or not np.all(np.isfinite(forearm[:2])):
        return None
    pts2 = pts[:21, :2]
    index_axis = pts2[8] - pts2[5]
    index_len = float(np.linalg.norm(index_axis))
    palm_len = float(np.linalg.norm(pts2[9] - pts2[0]))
    fnorm = float(np.linalg.norm(forearm[:2]))
    if index_len < max(4.0, 0.42 * palm_len) or fnorm < 1.0:
        return None

    direction = index_axis / index_len
    ext = _finger_extension(pts2[5:9])
    folded = sum(_finger_extension(pts2[s : s + 4]) <= max_folded_ext for s in (9, 13, 17))
    alignment = float(np.dot(direction, forearm[:2] / fnorm))
    if ext >= min_index_ext and folded >= min_folded_count and alignment >= min_alignment:
        return {
            "direction": (float(direction[0]), float(direction[1])),
            "index_extension": round(ext, 3),
            "folded_fingers": int(folded),
            "forearm_alignment": round(alignment, 3),
        }
    return None


def detect_child_pointing_with_hand_model(
    video_path: str | Path,
    hand_model_path: str | Path,
    pose_tracks: PoseTrackResult,
    candidate_runs: list[tuple[int, int, str]],
    *,
    min_hits_per_run: int = 2,
    min_hand_confidence: float = 0.25,
) -> list[dict[str, Any]]:
    """Aday düz-kol aralıklarında çocuk bileği kırpımıyla MediaPipe HandLandmarker çalıştırır."""
    hand_model_path = Path(hand_model_path)
    if not candidate_runs or not hand_model_path.is_file():
        return []

    import mediapipe as mp
    from mediapipe.tasks.python import BaseOptions
    from mediapipe.tasks.python.vision import HandLandmarker, HandLandmarkerOptions, RunningMode

    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return []

    try:
        fps = pose_tracks.fps
        pfps = pose_tracks.sample_fps
        w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
        h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
        if w <= 0 or h <= 0:
            return []

        opts = HandLandmarkerOptions(
            base_options=load_mediapipe_base_options(hand_model_path),
            running_mode=RunningMode.IMAGE,
            num_hands=2,
            min_hand_detection_confidence=min_hand_confidence,
            min_hand_presence_confidence=min_hand_confidence,
        )

        confirmed: list[dict[str, Any]] = []
        with silence_native_stderr():
            hlm = HandLandmarker.create_from_options(opts)
        with hlm:
            for a_i, b_i, side in candidate_runs:
                el_idx, wr_idx = (7, 9) if side == "sol" else (8, 10)
                run_hits: list[dict[str, Any]] = []
                # Uzun aralıklarda performansı korumak için en fazla 30 örnek kontrol et
                step = max(1, (b_i - a_i + 1) // 30)
                for idx in range(a_i, b_i + 1, step):
                    k = pose_tracks.child[idx]
                    if not np.all(np.isfinite(k[[el_idx, wr_idx]])):
                        continue
                    wx, wy = float(k[wr_idx, 0]), float(k[wr_idx, 1])
                    forearm = k[wr_idx] - k[el_idx]
                    rad = 75
                    x1, y1 = max(0, int(wx - rad)), max(0, int(wy - rad))
                    x2, y2 = min(w, int(wx + rad)), min(h, int(wy + rad))
                    if x2 - x1 < 24 or y2 - y1 < 24:
                        continue
                    cap.set(cv2.CAP_PROP_POS_FRAMES, int(round((idx / pfps) * fps)))
                    ok, fr = cap.read()
                    if not ok:
                        continue
                    crop = cv2.resize(fr[y1:y2, x1:x2], None, fx=2.0, fy=2.0, interpolation=cv2.INTER_CUBIC)
                    res = hlm.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=cv2.cvtColor(crop, cv2.COLOR_BGR2RGB)))
                    for hl in (res.hand_landmarks or []):
                        pts = np.array([[p.x * (x2 - x1), p.y * (y2 - y1)] for p in hl], dtype=float)
                        obs = observe_pointing_hand(pts, forearm)
                        if obs is not None:
                            obs["time_s"] = round(idx / pfps, 3)
                            run_hits.append(obs)
                            break
                if len(run_hits) >= min_hits_per_run:
                    dirs = np.array([h_item["direction"] for h_item in run_hits], dtype=float)
                    mean_dir = dirs.mean(axis=0)
                    confirmed.append({
                        "start_s": run_hits[0]["time_s"],
                        "end_s": run_hits[-1]["time_s"],
                        "run_start_s": round(a_i / pfps, 3),
                        "run_end_s": round(b_i / pfps, 3),
                        "side": side,
                        "hits": len(run_hits),
                        "dir_x": round(float(mean_dir[0]), 3),
                        "dir_y": round(float(mean_dir[1]), 3),
                        "mean_index_extension": round(float(np.mean([h_item["index_extension"] for h_item in run_hits])), 3),
                    })
        return confirmed
    finally:
        cap.release()
