"""GPU hızlandırmalı gerçek bakış hedefi (PaGE: Octopus1/page-vitb) modülü.

Celil'in `headpose_benchmark/estimators/gaze_page.py` ve `common/d02.py` (`classify_child_gaze`)
mimarilerini canlı otonom analiz hattına bağlar:
  - Çocuğun ve yetişkin(ler)in baş kutularını hem `PersonTrack` yüz kutularından hem de yan-profil
    durumları için `PoseTrackResult` (burun + omuz) iskeletinden çıkarır.
  - CUDA GPU üzerinde `PaGE` (ViT-B, ~1,2 GB VRAM) çalıştırarak her örnek karede çocuğun ve
    yetişkinin **gerçek bakış noktasını `(x, y)`** ve kadraj-içi olasılığını (`inout`) ölçer.
  - D01 (yetişkin yüzüne bakış), D02 (işaret edilen hedef konisi / parmak / yetişkin + 3-noktalı
    ortak dikkat) ve D03/D05 (yetişkine bakış koordinasyonu) kartlarına doğrudan ölçüm sağlar.
  - GPU / `torch` / `transformers` yoksa veya `--gaze-device off` seçildiyse çökmeden `None` döner.
"""

from __future__ import annotations

import contextlib
from dataclasses import dataclass
import io
import math
import os
from pathlib import Path
import sys
from typing import Any, Optional

import cv2
import numpy as np

from .person_tracker import PersonTrack, SceneTrackingResult
from .pose_tracker import PoseTrackResult

_HEADPOSE_BENCH_DIR = str(Path(__file__).resolve().parents[2] / "headpose_benchmark")
if _HEADPOSE_BENCH_DIR not in sys.path:
    sys.path.insert(0, _HEADPOSE_BENCH_DIR)

DEFAULT_PAGE_MODEL = os.environ.get("PAGE_MODEL", "Octopus1/page-vitb")


def _default_hf_cache_dir() -> Path:
    env_models = os.environ.get("NOROGELISIM_MODELS")
    if env_models:
        return Path(env_models) / "hf_cache"
    repo_parent = Path(__file__).resolve().parents[3]
    return repo_parent / "calisma" / "models" / "hf_cache"


# huggingface_hub/transformers içe aktarılmadan önce yerel model önbelleğini sabitle
os.environ.setdefault("HF_HOME", str(_default_hf_cache_dir()))
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")


@dataclass
class GazeTrackResult:
    """Video boyunca PaGE ile ölçülen gerçek bakış noktaları ve baş kutuları."""

    model_name: str
    device: str
    fps: float
    sample_fps: float
    times_s: np.ndarray            # [T]
    frames: np.ndarray             # [T] orijinal video kare indeksleri
    child_pt: np.ndarray           # [T, 2] piksel (NaN = ölçülemedi)
    child_io: np.ndarray           # [T]    0..1 kadraj-içi skoru
    child_hb: np.ndarray           # [T, 4] piksel [x1, y1, x2, y2]
    adult_ids: list[str]
    adult_pts: list[np.ndarray]    # her yetişkin için [T, 2]
    adult_ios: list[np.ndarray]    # her yetişkin için [T]
    adult_hbs: list[np.ndarray]    # her yetişkin için [T, 4]

    @property
    def valid_child_frames(self) -> int:
        return int(np.isfinite(self.child_pt[:, 0]).sum())

    def summary(self) -> dict[str, Any]:
        return {
            "status": "ok",
            "model": self.model_name,
            "device": self.device,
            "sample_fps": round(self.sample_fps, 2),
            "sampled_frames": int(len(self.times_s)),
            "valid_child_frames": self.valid_child_frames,
            "adult_count": len(self.adult_ids),
        }


def _expand_face_to_head_box(
    bbox_norm: tuple[float, float, float, float],
    width: int,
    height: int,
) -> np.ndarray:
    """Normalize yüz kutusunu alın/saç/kulak payıyla piksel baş kutusuna genişletir."""
    x1, y1, x2, y2 = bbox_norm
    bw = max(1e-4, x2 - x1)
    bh = max(1e-4, y2 - y1)
    hx1 = max(0.0, (x1 - 0.18 * bw) * width)
    hy1 = max(0.0, (y1 - 0.48 * bh) * height)
    hx2 = min(float(width), (x2 + 0.18 * bw) * width)
    hy2 = min(float(height), (y2 + 0.12 * bh) * height)
    return np.array([hx1, hy1, hx2, hy2], dtype=np.float32)


def _head_box_from_pose_row(k: Optional[np.ndarray], width: int, height: int) -> Optional[np.ndarray]:
    """Yan-profil yüz kaybında COCO-133 burun (0) + omuz (5,6) noktalarından baş kutusu kestirir."""
    if k is None or not np.all(np.isfinite(k[0])):
        return None
    nx, ny = float(k[0, 0]), float(k[0, 1])
    if np.all(np.isfinite(k[[5, 6]])):
        sh_w = float(np.linalg.norm(k[5] - k[6]))
        sh_mid_y = 0.5 * float(k[5, 1] + k[6, 1])
        head_r = max(20.0, min(95.0, max(0.45 * sh_w, 0.55 * abs(sh_mid_y - ny))))
    else:
        head_r = max(24.0, 0.045 * width)
    hx1 = max(0.0, nx - head_r)
    hy1 = max(0.0, ny - 1.15 * head_r)
    hx2 = min(float(width), nx + head_r)
    hy2 = min(float(height), ny + 0.85 * head_r)
    if hx2 - hx1 < 12.0 or hy2 - hy1 < 12.0:
        return None
    return np.array([hx1, hy1, hx2, hy2], dtype=np.float32)


def _nearest_track_bbox(track: Optional[PersonTrack], t_s: float, max_gap_s: float = 0.65) -> Optional[tuple[float, float, float, float]]:
    if track is None or not track.observations:
        return None
    best = min(track.observations, key=lambda o: abs(o.time_s - t_s))
    if abs(best.time_s - t_s) <= max_gap_s:
        return best.bbox
    return None


def _build_head_boxes_series(
    tracking: SceneTrackingResult,
    pose_tracks: Optional[PoseTrackResult],
    times_s: np.ndarray,
) -> tuple[np.ndarray, list[str], list[np.ndarray]]:
    """Her örnek zaman için çocuk ve tüm yetişkinlerin piksel baş kutularını oluşturur."""
    n = len(times_s)
    w, h = tracking.video_width, tracking.video_height

    child_hb = np.full((n, 4), np.nan, dtype=np.float32)
    for i, t in enumerate(times_s):
        bb = _nearest_track_bbox(tracking.child_track, float(t))
        if bb is not None:
            child_hb[i] = _expand_face_to_head_box(bb, w, h)
        elif pose_tracks is not None and pose_tracks.has_child:
            pi = min(pose_tracks.frame_count - 1, max(0, int(round(float(t) * pose_tracks.sample_fps))))
            hb = _head_box_from_pose_row(pose_tracks.child[pi], w, h)
            if hb is not None:
                child_hb[i] = hb
        if not np.all(np.isfinite(child_hb[i])) and tracking.child_track is not None:
            child_hb[i] = _expand_face_to_head_box(tracking.child_track.anchor_bbox, w, h)

    # Yetişkin baş kutuları: önce güvenilir face adult_tracks, eksikse yan-profil pose_tracks.adults
    adult_ids: list[str] = []
    adult_hbs: list[np.ndarray] = []
    used_x: list[float] = []

    for ad in tracking.adult_tracks:
        if ad.coverage_ratio < 0.20:
            continue
        arr = np.full((n, 4), np.nan, dtype=np.float32)
        for i, t in enumerate(times_s):
            bb = _nearest_track_bbox(ad, float(t))
            arr[i] = _expand_face_to_head_box(bb if bb is not None else ad.anchor_bbox, w, h)
        adult_ids.append(ad.person_id)
        adult_hbs.append(arr)
        used_x.append(0.5 * (ad.anchor_bbox[0] + ad.anchor_bbox[2]))

    if pose_tracks is not None:
        for a_idx, a_arr in enumerate(pose_tracks.adults):
            ax = pose_tracks.adult_anchors_x[a_idx] if a_idx < len(pose_tracks.adult_anchors_x) else None
            if ax is not None and any(abs(ax - ux) < 0.14 for ux in used_x):
                continue
            arr = np.full((n, 4), np.nan, dtype=np.float32)
            for i, t in enumerate(times_s):
                pi = min(pose_tracks.frame_count - 1, max(0, int(round(float(t) * pose_tracks.sample_fps))))
                hb = _head_box_from_pose_row(a_arr[pi], w, h)
                if hb is not None:
                    arr[i] = hb
            if np.isfinite(arr[:, 0]).any():
                # Boş kalan birkaç kareyi medyan kutu ile doldur (sabit kamera)
                med = np.nanmedian(arr, axis=0)
                miss = ~np.isfinite(arr[:, 0])
                arr[miss] = med
                adult_ids.append(f"pose_adult_{a_idx + 1}")
                adult_hbs.append(arr)
                if ax is not None:
                    used_x.append(ax)

    return child_hb, adult_ids, adult_hbs


# Süreç içi model önbelleği (ardışık analizlerde modeli tekrar GPU'ya yüklememek için)
_PAGE_SINGLETON: dict[str, Any] = {}


def release_page_cuda(*, max_vram_gb: float = 8.5) -> None:
    """6-8 GB VRAM GPU'larda Ollama VLM / Grounding DINO öncesi PaGE VRAM'ini serbest bırakır."""
    if not _PAGE_SINGLETON:
        return
    try:
        import gc
        import torch

        if torch.cuda.is_available():
            total_gb = torch.cuda.get_device_properties(0).total_memory / (1024 ** 3)
            if total_gb <= max_vram_gb:
                _PAGE_SINGLETON.clear()
                gc.collect()
                torch.cuda.empty_cache()
    except Exception:
        pass


def _load_page_model(model_name: str, device: str, hf_cache: Path):
    key = f"{model_name}@{device}"
    if key in _PAGE_SINGLETON:
        return _PAGE_SINGLETON[key]

    hf_cache.mkdir(parents=True, exist_ok=True)
    hub_dir = hf_cache / "hub"
    hub_dir.mkdir(parents=True, exist_ok=True)
    cache_str = str(hub_dir)
    os.environ["HF_HOME"] = str(hf_cache)
    os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
    # Yerel snapshot hazırsa huggingface_hub import edilmeden önce offline aç (~10 sn ağ beklemesini siler)
    slug = f"models--{model_name.replace('/', '--')}"
    has_local_cache = (hub_dir / slug / "snapshots").is_dir()
    prev_offline = os.environ.get("HF_HUB_OFFLINE")
    if has_local_cache:
        os.environ["HF_HUB_OFFLINE"] = "1"

    import torch
    from transformers import AutoImageProcessor, AutoModel
    from transformers.utils import logging as hf_logging

    hf_logging.set_verbosity_error()
    with contextlib.redirect_stdout(io.StringIO()):
        try:
            model = AutoModel.from_pretrained(
                model_name, trust_remote_code=True, cache_dir=cache_str, local_files_only=True
            ).eval().to(device)
            proc = AutoImageProcessor.from_pretrained(
                model_name, trust_remote_code=True, cache_dir=cache_str, local_files_only=True
            )
        except Exception:
            os.environ.pop("HF_HUB_OFFLINE", None)
            model = AutoModel.from_pretrained(
                model_name, trust_remote_code=True, cache_dir=cache_str
            ).eval().to(device)
            proc = AutoImageProcessor.from_pretrained(
                model_name, trust_remote_code=True, cache_dir=cache_str
            )
        finally:
            if prev_offline is None:
                os.environ.pop("HF_HUB_OFFLINE", None)
            else:
                os.environ["HF_HUB_OFFLINE"] = prev_offline
    _PAGE_SINGLETON[key] = (torch, model, proc)
    return torch, model, proc


def _move_to_device(obj: Any, torch_mod: Any, device: str) -> Any:
    if isinstance(obj, torch_mod.Tensor):
        return obj.to(device, non_blocking=True)
    if isinstance(obj, dict):
        return {k: _move_to_device(v, torch_mod, device) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return type(obj)(_move_to_device(v, torch_mod, device) for v in obj)
    return obj


def extract_gaze_tracks(
    video_path: str | Path,
    tracking: SceneTrackingResult,
    pose_tracks: Optional[PoseTrackResult] = None,
    *,
    sample_fps: float = 4.0,
    device: str = "auto",
    model_name: str = DEFAULT_PAGE_MODEL,
    hf_cache_dir: Optional[str | Path] = None,
) -> Optional[GazeTrackResult]:
    """Video boyunca PaGE (Octopus1/page-vitb) ile çocuk ve yetişkin bakış noktalarını çıkarır."""
    if device == "off":
        return None
    try:
        import torch
        import transformers  # noqa: F401
        from PIL import Image
    except ImportError:
        return None

    if device == "auto":
        resolved_device = "cuda" if torch.cuda.is_available() else "off"
        if resolved_device == "off":
            return None
    else:
        if device == "cuda" and not torch.cuda.is_available():
            return None
        resolved_device = device

    cache_path = Path(hf_cache_dir) if hf_cache_dir else _default_hf_cache_dir()
    try:
        torch_mod, model, proc = _load_page_model(model_name, resolved_device, cache_path)
    except Exception:
        return None

    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return None

    try:
        fps = tracking.fps if tracking.fps > 0 else float(cap.get(cv2.CAP_PROP_FPS) or 24.0)
        total_f = max(1, int(round(tracking.duration_s * fps)))
        step = max(1, int(round(fps / max(0.5, sample_fps))))
        frames = np.arange(0, total_f, step, dtype=np.int32)
        times_s = frames.astype(np.float64) / fps
        actual_fps = fps / step

        child_hb, adult_ids, adult_hbs = _build_head_boxes_series(tracking, pose_tracks, times_s)
        n = len(frames)
        child_pt = np.full((n, 2), np.nan, dtype=np.float32)
        child_io = np.full(n, np.nan, dtype=np.float32)
        adult_pts = [np.full((n, 2), np.nan, dtype=np.float32) for _ in adult_ids]
        adult_ios = [np.full(n, np.nan, dtype=np.float32) for _ in adult_ids]

        w, h = tracking.video_width, tracking.video_height
        use_amp = resolved_device == "cuda"
        batch_size = 8 if resolved_device == "cuda" else 1
        pending: list[tuple[int, list[tuple[int, tuple[int, int, int, int]]], dict[str, Any]]] = []

        def _store_outputs(s_idx: int, valid_boxes: list[tuple[int, tuple[int, int, int, int]]], hm_t: Any, io_t: Any) -> None:
            hm_arr = hm_t.float().cpu().numpy()
            hms = hm_arr.reshape(len(valid_boxes), *hm_arr.shape[-2:])
            ios = (
                io_t.float().cpu().numpy().reshape(-1)
                if io_t is not None
                else np.ones(len(valid_boxes), dtype=np.float32)
            )
            for k_i, (bi, _) in enumerate(valid_boxes):
                hh, ww = hms[k_i].shape
                iy, ix = divmod(int(np.argmax(hms[k_i])), ww)
                px_pt = ((ix + 0.5) / ww * w, (iy + 0.5) / hh * h)
                io_val = float(ios[k_i])
                if bi == 0:
                    child_pt[s_idx] = px_pt
                    child_io[s_idx] = io_val
                else:
                    adult_pts[bi - 1][s_idx] = px_pt
                    adult_ios[bi - 1][s_idx] = io_val

        def _flush_pending() -> None:
            if not pending:
                return
            if len(pending) == 1:
                s_idx, valid_boxes, one_inp = pending[0]
                inputs = _move_to_device(one_inp, torch_mod, resolved_device)
                with torch_mod.inference_mode():
                    if use_amp:
                        with torch_mod.amp.autocast("cuda", dtype=torch_mod.float16):
                            res = model(inputs)
                    else:
                        res = model(inputs)
                io_item = res["inout"][0] if res.get("inout") is not None else None
                _store_outputs(s_idx, valid_boxes, res["heatmap"][0], io_item)
                pending.clear()
                return

            try:
                batched = {
                    "images": torch_mod.cat([item[2]["images"] for item in pending], dim=0),
                    "bboxes": [item[2]["bboxes"][0] for item in pending],
                    "head_images": [torch_mod.cat([item[2]["head_images"][0] for item in pending], dim=0)],
                }
                inputs = _move_to_device(batched, torch_mod, resolved_device)
                with torch_mod.inference_mode():
                    if use_amp:
                        with torch_mod.amp.autocast("cuda", dtype=torch_mod.float16):
                            res = model(inputs)
                    else:
                        res = model(inputs)
                has_io = res.get("inout") is not None
                for bi_idx, (s_idx, valid_boxes, _) in enumerate(pending):
                    io_item = res["inout"][bi_idx] if has_io else None
                    _store_outputs(s_idx, valid_boxes, res["heatmap"][bi_idx], io_item)
            except Exception:
                # Farklı tensör biçimi durumunda güvenli tekil işleme geri düş
                for s_idx, valid_boxes, one_inp in pending:
                    inputs = _move_to_device(one_inp, torch_mod, resolved_device)
                    with torch_mod.inference_mode():
                        if use_amp:
                            with torch_mod.amp.autocast("cuda", dtype=torch_mod.float16):
                                res = model(inputs)
                        else:
                            res = model(inputs)
                    io_item = res["inout"][0] if res.get("inout") is not None else None
                    _store_outputs(s_idx, valid_boxes, res["heatmap"][0], io_item)
            finally:
                pending.clear()

        sample_idx = 0
        next_target = int(frames[0]) if n > 0 else -1
        f_idx = 0

        while sample_idx < n:
            if f_idx < next_target:
                if not cap.grab():
                    break
                f_idx += 1
                continue
            ok, bgr = cap.read()
            if not ok:
                break
            f_idx += 1

            # Bu karedeki tüm geçerli baş kutularını (0=çocuk, 1..K=yetişkinler) topla
            raw_boxes: list[Optional[np.ndarray]] = [
                child_hb[sample_idx] if np.all(np.isfinite(child_hb[sample_idx])) else None
            ] + [
                ahb[sample_idx] if np.all(np.isfinite(ahb[sample_idx])) else None
                for ahb in adult_hbs
            ]

            valid: list[tuple[int, tuple[int, int, int, int]]] = []
            for bi, b in enumerate(raw_boxes):
                if b is None:
                    continue
                x1 = max(0, int(round(float(b[0]))))
                y1 = max(0, int(round(float(b[1]))))
                x2 = min(w, int(round(float(b[2]))))
                y2 = min(h, int(round(float(b[3]))))
                if x2 - x1 >= 10 and y2 - y1 >= 10:
                    valid.append((bi, (x1, y1, x2, y2)))

            if valid:
                scene = Image.fromarray(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))
                crops = [scene.crop(px) for _, px in valid]
                nb = [(px[0] / w, px[1] / h, px[2] / w, px[3] / h) for _, px in valid]
                one_inp = proc(scene, head_crops=crops, bboxes=[nb])
                pending.append((sample_idx, valid, one_inp))
                if len(pending) >= batch_size:
                    _flush_pending()

            sample_idx += 1
            if sample_idx < n:
                next_target = int(frames[sample_idx])

        _flush_pending()

        return GazeTrackResult(
            model_name=model_name,
            device=resolved_device,
            fps=fps,
            sample_fps=actual_fps,
            times_s=times_s,
            frames=frames,
            child_pt=child_pt,
            child_io=child_io,
            child_hb=child_hb,
            adult_ids=adult_ids,
            adult_pts=adult_pts,
            adult_ios=adult_ios,
            adult_hbs=adult_hbs,
        )
    finally:
        cap.release()


def point_in_expanded_box(p: np.ndarray, box: np.ndarray, expand: float = 0.25) -> bool:
    if not (np.all(np.isfinite(p)) and np.all(np.isfinite(box))):
        return False
    bw = float(box[2] - box[0])
    bh = float(box[3] - box[1])
    return bool(
        (box[0] - expand * bw) <= p[0] <= (box[2] + expand * bw)
        and (box[1] - expand * bh) <= p[1] <= (box[3] + expand * bh)
    )


def child_gaze_at_adult_window(
    gaze: Optional[GazeTrackResult],
    t0: float,
    t1: float,
    *,
    target_adult_id: Optional[str] = None,
    expand: float = 0.28,
    min_io: float = 0.50,
) -> Optional[dict[str, Any]]:
    """[t0, t1] aralığında çocuğun PaGE bakış noktasının yetişkin baş kutusuna düşme oranı ve ilk anı."""
    if gaze is None or not gaze.adult_hbs:
        return None
    idxs = [
        a_i for a_i, aid in enumerate(gaze.adult_ids)
        if target_adult_id is None or aid == target_adult_id
    ]
    if not idxs:
        idxs = list(range(len(gaze.adult_hbs)))

    valid_samples = 0
    hits = 0
    first_hit_s: Optional[float] = None
    matched_adult: Optional[str] = None
    for i, t in enumerate(gaze.times_s):
        if not (t0 <= float(t) <= t1):
            continue
        p = gaze.child_pt[i]
        io = float(gaze.child_io[i])
        if not (np.all(np.isfinite(p)) and math.isfinite(io)):
            continue
        valid_samples += 1
        if io < min_io:
            continue
        for a_i in idxs:
            if point_in_expanded_box(p, gaze.adult_hbs[a_i][i], expand=expand):
                hits += 1
                if first_hit_s is None:
                    first_hit_s = round(float(t), 3)
                    matched_adult = gaze.adult_ids[a_i]
                break

    if valid_samples == 0:
        return None
    return {
        "valid_samples": valid_samples,
        "adult_hits": hits,
        "adult_fraction": round(hits / valid_samples, 3),
        "first_hit_s": first_hit_s,
        "matched_adult_id": matched_adult,
        "gaze_confirmed": hits >= 2,
    }


def child_gaze_d02_targets(
    gaze: Optional[GazeTrackResult],
    pose_tracks: Optional[PoseTrackResult],
    *,
    adult_index: int,
    arm: str,
    trigger_s: float,
    window_s: float = 6.0,
    min_run: int = 2,
) -> Optional[dict[str, Any]]:
    """Celil common/d02.classify_child_gaze ile işaret sonrası bakışın hedefe / parmağa / yetişkine düşüşünü ölçer."""
    if gaze is None or pose_tracks is None or adult_index >= len(pose_tracks.adults):
        return None
    from common.d02 import classify_child_gaze

    adult_arr = pose_tracks.adults[adult_index]
    # Gaze adult_hbs içinden bu yetişkine yatayda en yakın baş kutusu izini eşle
    target_ax = (
        pose_tracks.adult_anchors_x[adult_index]
        if adult_index < len(pose_tracks.adult_anchors_x)
        else None
    )
    adult_hb_arr: Optional[np.ndarray] = None
    if gaze.adult_hbs:
        if target_ax is not None and len(gaze.adult_hbs) > 1:
            # Piksel x merkezini normalize edip en yakın baş kutusunu seç
            w_est = max(1.0, float(np.nanmax(adult_arr[:, [5, 6], 0])) * 1.3)
            best_i = 0
            best_d = 1e9
            for ai, hb in enumerate(gaze.adult_hbs):
                cx = float(np.nanmedian(0.5 * (hb[:, 0] + hb[:, 2])))
                # pose adult x ortalamasına piksel mesafesi
                pax = float(np.nanmedian(adult_arr[:, 0, 0])) if np.isfinite(adult_arr[:, 0, 0]).any() else target_ax * w_est
                d = abs(cx - pax)
                if d < best_d:
                    best_d = d
                    best_i = ai
            adult_hb_arr = gaze.adult_hbs[best_i]
        else:
            adult_hb_arr = gaze.adult_hbs[0]

    seq: list[tuple[float, Optional[str]]] = []
    for i, t in enumerate(gaze.times_s):
        tf = float(t)
        if not (trigger_s <= tf <= trigger_s + window_s):
            continue
        p = gaze.child_pt[i]
        io = float(gaze.child_io[i])
        if not (np.all(np.isfinite(p)) and math.isfinite(io)):
            seq.append((round(tf, 3), None))
            continue
        if io < 0.50:
            seq.append((round(tf, 3), "disari"))
            continue
        pi = min(pose_tracks.frame_count - 1, max(0, int(round(tf * pose_tracks.sample_fps))))
        ahb = adult_hb_arr[i] if adult_hb_arr is not None else None
        cls = classify_child_gaze(p, adult_arr[pi], arm, ahb)
        seq.append((round(tf, 3), cls))

    known = [c for _, c in seq if c is not None]
    if not known:
        return None

    ratios = {k: round(known.count(k) / len(known), 2) for k in ("hedef", "parmak", "yetiskin", "diger", "disari")}
    runs: list[tuple[str, float, int]] = []
    cur: Optional[str] = None
    start_t: Optional[float] = None
    count = 0
    for t_val, c in seq + [(0.0, None)]:
        if c != cur:
            if cur is not None and start_t is not None:
                runs.append((cur, start_t, count))
            cur = c
            start_t = t_val if c is not None else None
            count = 1 if c is not None else 0
        elif cur is not None:
            count += 1

    events = [(c, t_val) for c, t_val, cnt in runs if cnt >= min_run]
    tgt = [t_val for c, t_val in events if c == "hedef"]
    return {
        "hedefe_ilk_bakis_s": tgt[0] if tgt else None,
        "hedefe_bakis_gecikmesi_s": round(tgt[0] - trigger_s, 3) if tgt else None,
        "oranlar": ratios,
        "yalniz_parmaga_bakti": bool(any(c == "parmak" for c, _ in events) and not tgt),
        "hedeften_yetiskine_dondu": bool(tgt and any(c == "yetiskin" and t_val > tgt[0] for c, t_val in events)),
        "sira": [f"{c}@{t_val:.2f}" for c, t_val in events],
        "valid_samples": len(known),
    }
