"""Seçici 6DRepNet360 yan-profil baş pozu kurtarma katmanı (Adım 4).

Celil'in `headpose_benchmark/estimators/repnet360.py` (6DRepNet360 + Gimbal-Lock
korumalı `rotation_matrix_to_euler`) ve Mustafa'nın `research/d01/selective_6d_replay.py`
(`no_rotation_fusion=True` — MediaPipe açıları ile 6DRepNet açıları asla birbirine
karıştırılmaz) disiplinlerini birleştirir:
  - YALNIZCA MediaPipe FaceLandmarker kapsamasının düşük kaldığı (`coverage < min_coverage`)
    kritik D01 veya D02 pencerelerinde seçici olarak çağrılır.
  - Çağrı/uyaran öncesi taban (`[w_start - 1.5, w_start]`) ve sonrası (`[w_start, w_end]`)
    TÜM kareler saf 6DRepNet360 yörüngesinde hesaplanır (`FaceObservation` listesi).
  - Yerel `.pth` ağırlığı yoksa sessizce `None` döner ve mevcut güvenli çekimserlik
    (`not_assessable`) korunur.
"""
from __future__ import annotations

import math
import os
import sys
from pathlib import Path
from typing import Any, Optional

import cv2
import numpy as np

from .person_tracker import FaceObservation, SceneTrackingResult
from .pose_tracker import PoseTrackResult

_HP_BENCH_DIR = str(Path(__file__).resolve().parents[2] / "headpose_benchmark")
if _HP_BENCH_DIR not in sys.path:
    sys.path.insert(0, _HP_BENCH_DIR)

_REPNET_SINGLETON: dict[str, Any] = {}


def release_repnet_cuda(*, max_vram_gb: float = 8.5) -> None:
    """6-8 GB VRAM GPU'larda Ollama VLM / Grounding DINO öncesi 6DRepNet360 VRAM'ini serbest bırakır."""
    if not _REPNET_SINGLETON:
        return
    try:
        import gc
        import torch

        if torch.cuda.is_available():
            total_gb = torch.cuda.get_device_properties(0).total_memory / (1024 ** 3)
            if total_gb <= max_vram_gb:
                _REPNET_SINGLETON.clear()
                gc.collect()
                torch.cuda.empty_cache()
    except Exception:
        pass


def _default_weights_candidates() -> list[str]:
    repo_parent = Path(__file__).resolve().parents[3]
    models_env = os.environ.get("NOROGELISIM_MODELS", "").strip()
    fname = "6DRepNet360_Full-Rotation_300W_LP+Panoptic.pth"
    cands = [
        os.environ.get("REPNET360_WEIGHTS", ""),
        str(Path(models_env) / fname) if models_env else "",
        str(repo_parent / "araclar" / fname),
        str(repo_parent / "calisma" / "models" / fname),
        f"/opt/norogelisim/models/{fname}",
        f"/opt/norogelisim/araclar/{fname}",
    ]
    return [c for c in cands if c]


def find_repnet360_weights(weights_path: Optional[str | Path] = None) -> Optional[str]:
    cands = ([str(weights_path)] if weights_path else []) + _default_weights_candidates()
    for p in cands:
        if p and os.path.isfile(p):
            return p
    return None


def _build_repnet360_module(torch_mod: Any, torchvision_mod: Any):
    """6DRepNet360 (ResNet-50 + 6D doğrusal kafa) saf PyTorch tanımı (pandas/matplotlib bağımlılığı yok)."""
    nn = torch_mod.nn

    class _SixDRepNet360(nn.Module):
        def __init__(self):
            self.inplanes = 64
            super().__init__()
            block = torchvision_mod.models.resnet.Bottleneck
            layers = [3, 4, 6, 3]
            self.conv1 = nn.Conv2d(3, 64, kernel_size=7, stride=2, padding=3, bias=False)
            self.bn1 = nn.BatchNorm2d(64)
            self.relu = nn.ReLU(inplace=True)
            self.maxpool = nn.MaxPool2d(kernel_size=3, stride=2, padding=1)
            self.layer1 = self._make_layer(block, 64, layers[0])
            self.layer2 = self._make_layer(block, 128, layers[1], stride=2)
            self.layer3 = self._make_layer(block, 256, layers[2], stride=2)
            self.layer4 = self._make_layer(block, 512, layers[3], stride=2)
            self.avgpool = nn.AvgPool2d(7)
            self.linear_reg = nn.Linear(512 * block.expansion, 6)

        def _make_layer(self, block, planes, blocks, stride=1):
            downsample = None
            if stride != 1 or self.inplanes != planes * block.expansion:
                downsample = nn.Sequential(
                    nn.Conv2d(self.inplanes, planes * block.expansion, kernel_size=1, stride=stride, bias=False),
                    nn.BatchNorm2d(planes * block.expansion),
                )
            out = [block(self.inplanes, planes, stride, downsample)]
            self.inplanes = planes * block.expansion
            for _ in range(1, blocks):
                out.append(block(self.inplanes, planes))
            return nn.Sequential(*out)

        def forward(self, x):
            x = self.maxpool(self.relu(self.bn1(self.conv1(x))))
            x = self.layer4(self.layer3(self.layer2(self.layer1(x))))
            x = self.avgpool(x).flatten(1)
            return self.linear_reg(x)

    return _SixDRepNet360()


def _load_repnet360(device: str, weights_path: Optional[str | Path] = None):
    w_file = find_repnet360_weights(weights_path)
    if not w_file:
        return None
    key = f"{w_file}@{device}"
    if key in _REPNET_SINGLETON:
        return _REPNET_SINGLETON[key]

    import torch
    import torchvision

    resolved = device
    if device == "auto":
        resolved = "cuda" if torch.cuda.is_available() else "cpu"
    elif device == "cuda" and not torch.cuda.is_available():
        resolved = "cpu"

    model = _build_repnet360_module(torch, torchvision)
    state = torch.load(w_file, map_location="cpu", weights_only=True)
    state = state["model_state_dict"] if isinstance(state, dict) and "model_state_dict" in state else state
    model.load_state_dict(state, strict=True)
    model = model.to(resolved).eval()
    _REPNET_SINGLETON[key] = (torch, model, resolved, w_file)
    return _REPNET_SINGLETON[key]


def _child_head_roi_px(
    tracking: SceneTrackingResult,
    pose_tracks: Optional[PoseTrackResult],
    t_s: float,
    w: int,
    h: int,
) -> Optional[tuple[int, int, int, int]]:
    """Verilen anda çocuğun baş ROI'sini önce pose baş noktalarından, yoksa anchor yüz kutusundan çıkarır."""
    # 1) Pose baş anahtar noktaları (0..4: burun/gözler/kulaklar) -> profilde de geçerli!
    if pose_tracks is not None and pose_tracks.frame_count > 0:
        pi = min(pose_tracks.frame_count - 1, max(0, int(round(t_s * pose_tracks.sample_fps))))
        k = pose_tracks.child[pi]
        pts = k[:5]
        valid = pts[np.all(np.isfinite(pts), axis=1)]
        if len(valid) >= 2:
            cx, cy = float(np.mean(valid[:, 0])), float(np.mean(valid[:, 1]))
            span = max(
                float(np.max(valid[:, 0]) - np.min(valid[:, 0])),
                float(np.max(valid[:, 1]) - np.min(valid[:, 1])),
            )
            # Omuz genişliğiyle baş boyutunu güvenli alt sınıra oturt
            if np.all(np.isfinite(k[5])) and np.all(np.isfinite(k[6])):
                sh_w = float(np.linalg.norm(k[5] - k[6]))
                side = max(span * 2.2, sh_w * 0.85, 56.0)
            else:
                side = max(span * 2.4, 68.0)
            half = 0.5 * side
            x1 = max(0, int(round(cx - half)))
            y1 = max(0, int(round(cy - half * 1.05)))
            x2 = min(w, int(round(cx + half)))
            y2 = min(h, int(round(cy + half * 0.95)))
            if x2 - x1 >= 24 and y2 - y1 >= 24:
                return (x1, y1, x2, y2)

    # 2) Yedek: child_track içindeki en yakın veya sabit anchor yüz kutusu (biraz genişletilmiş)
    if tracking.child_track is not None:
        bbox = tracking.child_track.anchor_bbox
        # Yakın bir yüz gözlemi varsa onu kullan
        best_obs = None
        best_dt = 3.0
        for o in tracking.child_track.observations:
            dt = abs(o.time_s - t_s)
            if dt < best_dt:
                best_dt = dt
                best_obs = o
        if best_obs is not None:
            bbox = best_obs.bbox
        bx1, by1, bx2, by2 = bbox
        bw, bh = (bx2 - bx1) * w, (by2 - by1) * h
        cx, cy = 0.5 * (bx1 + bx2) * w, 0.5 * (by1 + by2) * h
        side = max(bw, bh) * 1.45
        x1 = max(0, int(round(cx - 0.5 * side)))
        y1 = max(0, int(round(cy - 0.5 * side)))
        x2 = min(w, int(round(cx + 0.5 * side)))
        y2 = min(h, int(round(cy + 0.5 * side)))
        if x2 - x1 >= 24 and y2 - y1 >= 24:
            return (x1, y1, x2, y2)
    return None


def recover_child_headpose_window(
    video_path: str | Path,
    tracking: SceneTrackingResult,
    t_start: float,
    t_end: float,
    *,
    pose_tracks: Optional[PoseTrackResult] = None,
    sample_fps: float = 4.0,
    device: str = "auto",
    weights_path: Optional[str | Path] = None,
) -> Optional[dict[str, Any]]:
    """Seçici 6DRepNet360 ile [t_start, t_end] aralığında saf 6DRepNet baş pozu serisi çıkarır.

    Mustafa `selective_6d_replay.py` kuralı: MediaPipe açılarıyla karıştırılmaz (`no_rotation_fusion=True`).
    `yaw_deg` işareti `person_tracker.py` ile hizalanır (+yaw = görüntüde sağa bakış).
    """
    if device == "off":
        return None
    loaded = _load_repnet360(device, weights_path=weights_path)
    if loaded is None:
        return None
    torch_mod, model, resolved_device, w_file = loaded

    from common.geometry import rotation_matrix_to_euler
    from estimators.repnet360 import ortho6d_to_rotation_matrix, preprocess_numpy

    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return None

    try:
        fps = tracking.fps if tracking.fps > 0 else float(cap.get(cv2.CAP_PROP_FPS) or 24.0)
        w = tracking.video_width or int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        h = tracking.video_height or int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        dur = max(0.1, tracking.duration_s)
        a = max(0.0, min(dur, float(t_start)))
        b = max(a + 0.2, min(dur, float(t_end)))
        dt = 1.0 / max(1.0, sample_fps)
        times = np.arange(a, b + 1e-6, dt, dtype=np.float64)
        total_f = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or round(dur * fps))

        tensors: list[np.ndarray] = []
        meta: list[tuple[int, float, tuple[int, int, int, int]]] = []
        for t in times:
            fi = int(round(float(t) * fps))
            if total_f > 0:
                fi = min(total_f - 1, max(0, fi))
            roi = _child_head_roi_px(tracking, pose_tracks, float(t), w, h)
            if roi is None:
                continue
            cap.set(cv2.CAP_PROP_POS_FRAMES, fi)
            ok, fr = cap.read()
            if not ok or fr is None:
                continue
            x1, y1, x2, y2 = roi
            crop = fr[y1:y2, x1:x2]
            if crop.size == 0:
                continue
            tensors.append(preprocess_numpy(crop))
            meta.append((fi, float(t), roi))

        if len(tensors) < 4:
            return None

        batch = torch_mod.from_numpy(np.concatenate(tensors, axis=0)).to(resolved_device)
        with torch_mod.inference_mode():
            if resolved_device == "cuda":
                with torch_mod.amp.autocast("cuda", dtype=torch_mod.float16):
                    ortho6d = model(batch)
            else:
                ortho6d = model(batch)
        rot_mats = ortho6d_to_rotation_matrix(ortho6d.float().cpu().numpy())

        observations: list[FaceObservation] = []
        for (fi, t_val, (x1, y1, x2, y2)), R_np in zip(meta, rot_mats):
            yaw_raw, pitch_raw, roll_raw = rotation_matrix_to_euler(R_np)
            # person_tracker.py işaretiyle hizalama: 6DRepNet yaw'da görüntüde sağa dönüş negatiftir -> -yaw_raw
            yaw_aligned = -float(yaw_raw)
            observations.append(
                FaceObservation(
                    frame_index=fi,
                    time_s=round(t_val, 3),
                    bbox=(x1 / max(1, w), y1 / max(1, h), x2 / max(1, w), y2 / max(1, h)),
                    face_width_px=float(x2 - x1),
                    yaw_deg=round(yaw_aligned, 2),
                    pitch_deg=round(float(pitch_raw), 2),
                    roll_deg=round(float(roll_raw), 2),
                    rotation_matrix=R_np.tolist(),
                )
            )

        return {
            "status": "recovered",
            "backend": "6DRepNet360",
            "device": resolved_device,
            "no_rotation_fusion": True,
            "weights": Path(w_file).name,
            "sample_count": len(observations),
            "observations": observations,
        }
    finally:
        cap.release()
