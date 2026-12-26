"""Açık-sözlüklü (Grounding DINO tiny) gerçek nesne doğrulayıcısı (D05, D08, D09, D10).

Celil'in `headpose_benchmark/estimators/open_vocab.py` ve `tools/ortak_cikarim.py`
yaklaşımını otonom analiz hattına pencereli (hız dostu) biçimde bağlar:
  - Tüm videoyu taramak yerine YALNIZCA D05/D08/D09/D10 aday bulgularının aktif
    zaman pencerelerinden 3 temsili kare örnekler (video başına ~2–4 sn).
  - Hiç D05/D08/D09/D10 bulgusu yoksa model hiç yüklenmez (0 sn ek yük).
  - GPU / model yoksa veya çevrimdışı ortamda önbellek bulunmazsa sessizce `None`
    döner; çekirdek analizi asla kırmaz.
"""
from __future__ import annotations

import contextlib
import io
import math
import os
import re
import sys
from pathlib import Path
from typing import Any, Optional

import cv2
import numpy as np

from .person_tracker import SceneTrackingResult
from .pose_tracker import PoseTrackResult

DEFAULT_GDINO_MODEL = "IDEA-Research/grounding-dino-tiny"

_HP_BENCH_DIR = str(Path(__file__).resolve().parents[2] / "headpose_benchmark")
if _HP_BENCH_DIR not in sys.path:
    sys.path.insert(0, _HP_BENCH_DIR)

_GDINO_SINGLETON: dict[str, Any] = {}


def _default_hf_cache_dir() -> Path:
    env_cache = os.environ.get("ANALYSIS_HF_CACHE") or os.environ.get("HF_HOME")
    if env_cache:
        return Path(env_cache)
    repo_parent = Path(__file__).resolve().parents[3]
    return repo_parent / "calisma" / "models" / "hf_cache"


def _resolve_local_gdino_dir(
    model_name: str,
    hf_cache: Path,
    *,
    use_default_fallback: bool = True,
) -> Optional[str]:
    """GROUNDING_DINO_DIR, (varsayılan kipte) NOROGELISIM_MODELS veya yerel HF snapshot klasöründe ağırlık arar."""
    candidate_dirs = [os.environ.get("GROUNDING_DINO_DIR")]
    if use_default_fallback:
        candidate_dirs.append(
            os.path.join(os.environ.get("NOROGELISIM_MODELS", r"C:\Norogelisim_GPU\models"), "grounding_dino_tiny")
        )
    for env_dir in candidate_dirs:
        if env_dir and Path(env_dir).is_dir():
            p = Path(env_dir)
            if (p / "model.safetensors").is_file() or (p / "pytorch_model.bin").is_file():
                return str(p)
    slug = f"models--{model_name.replace('/', '--')}"
    snaps = hf_cache / "hub" / slug / "snapshots"
    if snaps.is_dir():
        for d in sorted(snaps.iterdir(), reverse=True):
            if d.is_dir() and ((d / "model.safetensors").is_file() or (d / "pytorch_model.bin").is_file()):
                return str(d)
    return None


def _load_gdino_model(
    model_name: str,
    device: str,
    hf_cache: Path,
    *,
    allow_download: bool = False,
    use_default_fallback: bool = True,
):
    key = f"{model_name}@{device}"
    if use_default_fallback and key in _GDINO_SINGLETON:
        return _GDINO_SINGLETON[key]

    local_dir = _resolve_local_gdino_dir(
        model_name,
        hf_cache,
        use_default_fallback=use_default_fallback,
    )
    if local_dir is None and not allow_download:
        raise FileNotFoundError(
            "Grounding DINO ağırlıkları yerel önbellekte bulunamadı "
            "(indirmek için: python research/analysis/object_verifier.py --download)."
        )
    if key in _GDINO_SINGLETON:
        return _GDINO_SINGLETON[key]

    hf_cache.mkdir(parents=True, exist_ok=True)
    hub_dir = hf_cache / "hub"
    hub_dir.mkdir(parents=True, exist_ok=True)
    cache_str = str(hub_dir)
    os.environ["HF_HOME"] = str(hf_cache)
    os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")

    prev_offline = os.environ.get("HF_HUB_OFFLINE")
    if local_dir is not None:
        os.environ["HF_HUB_OFFLINE"] = "1"

    import torch
    from transformers import AutoModelForZeroShotObjectDetection, AutoProcessor
    from transformers.utils import logging as hf_logging

    hf_logging.set_verbosity_error()
    with contextlib.redirect_stdout(io.StringIO()):
        try:
            src = local_dir or model_name
            offline_forced = (
                local_dir is not None
                or os.environ.get("HF_HUB_OFFLINE") == "1"
                or os.environ.get("TRANSFORMERS_OFFLINE") == "1"
                or os.environ.get("ANALYSIS_OFFLINE") == "1"
            )
            kw: dict[str, Any] = {"local_files_only": offline_forced}
            if local_dir is None:
                kw["cache_dir"] = cache_str
            proc = AutoProcessor.from_pretrained(src, **kw)
            model = AutoModelForZeroShotObjectDetection.from_pretrained(src, **kw).to(device).eval()
        finally:
            if prev_offline is None:
                os.environ.pop("HF_HUB_OFFLINE", None)
            else:
                os.environ["HF_HUB_OFFLINE"] = prev_offline

    _GDINO_SINGLETON[key] = (torch, model, proc)
    return torch, model, proc


def release_gdino_cuda() -> None:
    """6 GB VRAM GPU'larda ardışık video hızı için Grounding DINO CUDA belleğini boşaltır."""
    drop_keys = [k for k in _GDINO_SINGLETON if k.endswith("@cuda")]
    if not drop_keys:
        return
    for k in drop_keys:
        _GDINO_SINGLETON.pop(k, None)
    try:
        import gc
        import torch

        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
    except Exception:
        pass


def _clean_gdino_label(raw_label: str) -> str:
    """Grounding DINO'nun bitişik iki istemi birleştirdiği etiketleri ('a plastic bin a container') sadeleştirir."""
    s = re.sub(r"\s+", " ", str(raw_label or "")).strip(" .,:;")
    if not s:
        return ""
    # İkinci bir ' a ' veya ' an ' ile başlayan tekrarlı istem parçasını ayır (örn. 'a plastic bin a container' -> 'a plastic bin')
    parts = re.split(r"\s+(?=an?\s+)", s, maxsplit=1)
    cleaned = parts[0].strip(" .,:;")
    return cleaned or s


def prompt_for_d08_instruction(instruction_text: str) -> str:
    """Türkçe D08 sözel yönergesindeki nesneyi Grounding DINO İngilizce istemine eşler."""
    low = (instruction_text or "").lower()
    if any(k in low for k in ("araba", "kamyon", "otobüs", "otobus")):
        return "a toy car. a red toy car. a small car."
    if any(k in low for k in ("blok", "küp", "kup", "tahta")):
        return "a wooden block. a toy block."
    if any(k in low for k in ("top",)):
        return "a ball. a toy ball."
    if any(k in low for k in ("bardak", "fincan", "kupa")):
        return "a cup. a mug."
    if any(k in low for k in ("bebek", "ayı", "ayi", "oyuncak")):
        return "a toy. a doll. a teddy bear."
    if any(k in low for k in ("kalem", "boya")):
        return "a crayon. a pencil. a marker."
    return "a small toy. a toy car. a block. a cup."


def _detect_batch(
    torch_mod: Any,
    model: Any,
    proc: Any,
    device: str,
    images_bgr: list[np.ndarray],
    text: str,
    *,
    threshold: float = 0.28,
    text_threshold: float = 0.24,
) -> list[list[dict[str, Any]]]:
    if not images_bgr:
        return []
    rgb = [cv2.cvtColor(im, cv2.COLOR_BGR2RGB) for im in images_bgr]
    inp = proc(images=rgb, text=[text] * len(rgb), return_tensors="pt").to(device)
    with torch_mod.inference_mode():
        if device == "cuda":
            with torch_mod.amp.autocast("cuda", dtype=torch_mod.float16):
                out = model(**inp)
        else:
            out = model(**inp)
    res = proc.post_process_grounded_object_detection(
        out,
        inp.input_ids,
        threshold=threshold,
        text_threshold=text_threshold,
        target_sizes=[im.shape[:2] for im in rgb],
    )
    all_out: list[list[dict[str, Any]]] = []
    for r in res:
        labels = r.get("text_labels", r.get("labels"))
        items = []
        for b, s, l in zip(r["boxes"].cpu().numpy(), r["scores"].cpu().numpy(), labels):
            items.append(
                {
                    "label": _clean_gdino_label(str(l)),
                    "box": [round(float(v), 1) for v in b],
                    "score": round(float(s), 3),
                }
            )
        items.sort(key=lambda x: x["score"], reverse=True)
        all_out.append(items)
    return all_out


def _read_frames_at_times(video_path: str | Path, times_s: list[float], fps: float) -> dict[float, np.ndarray]:
    if not times_s:
        return {}
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return {}
    out: dict[float, np.ndarray] = {}
    try:
        actual_fps = float(cap.get(cv2.CAP_PROP_FPS) or fps or 24.0)
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        targets = sorted(set(round(max(0.0, t), 3) for t in times_s))
        for t in targets:
            idx = int(round(t * actual_fps))
            if total > 0:
                idx = min(total - 1, max(0, idx))
            cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
            ok, fr = cap.read()
            if ok and fr is not None:
                out[t] = fr
    finally:
        cap.release()
    return out


def _sample_window_times(start_s: float, end_s: float, duration_s: float, n: int = 3) -> list[float]:
    a = max(0.0, min(duration_s, float(start_s)))
    b = max(a, min(duration_s, float(end_s)))
    if b - a < 0.25:
        return [round(a, 3)]
    if n <= 1:
        return [round(0.5 * (a + b), 3)]
    return [round(a + (b - a) * (i + 0.5) / n, 3) for i in range(n)]


def _box_center(box: list[float]) -> tuple[float, float]:
    return (0.5 * (box[0] + box[2]), 0.5 * (box[1] + box[3]))


def detect_scene_anchors(
    video_path: str | Path,
    duration_s: float,
    fps: float,
    *,
    device: str = "auto",
    model_name: str = DEFAULT_GDINO_MODEL,
    hf_cache_dir: Optional[str | Path] = None,
    release_after: bool = True,
) -> Optional[dict[str, list[list[float]]]]:
    """Tek Grounding DINO yüklemesiyle sahnedeki kap (D09), beyaz kâğıt (D10) ve sembolik oyun (D04) kutularını çıkarır.

    Grounding DINO kapalı veya mevcut değilse `None` döner (CPU/birim test davranışı bozulmaz).
    """
    if device == "off":
        return None
    try:
        import torch
        import transformers  # noqa: F401
    except ImportError:
        return None

    if device == "auto":
        if not torch.cuda.is_available():
            return None
        resolved_device = "cuda"
    else:
        if device == "cuda" and not torch.cuda.is_available():
            return None
        resolved_device = device

    cache_path = Path(hf_cache_dir) if hf_cache_dir else _default_hf_cache_dir()
    try:
        torch_mod, model, proc = _load_gdino_model(
            model_name,
            resolved_device,
            cache_path,
            allow_download=False,
            use_default_fallback=(hf_cache_dir is None),
        )
    except Exception:
        return None

    dur = max(0.5, float(duration_s))
    sample_ts = [round(dur * 0.20, 3), round(dur * 0.72, 3)]
    frames_map = _read_frames_at_times(video_path, sample_ts, fps)
    imgs = [frames_map[t] for t in sample_ts if t in frames_map]
    if not imgs:
        return None

    def _dedup_boxes(boxes: list[list[float]], iou_thr: float = 0.55) -> list[list[float]]:
        out: list[list[float]] = []
        for b in boxes:
            dup = False
            for p in out:
                ix1, iy1 = max(b[0], p[0]), max(b[1], p[1])
                ix2, iy2 = min(b[2], p[2]), min(b[3], p[3])
                inter = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
                a1 = max(1.0, (b[2] - b[0]) * (b[3] - b[1]))
                a2 = max(1.0, (p[2] - p[0]) * (p[3] - p[1]))
                if inter / max(1.0, a1 + a2 - inter) >= iou_thr:
                    dup = True
                    break
            if not dup:
                out.append(b)
        return out

    containers: list[list[float]] = []
    papers: list[list[float]] = []
    symbolic_props: list[list[float]] = []
    try:
        c_prompt = "a wooden box. a wooden tray. a cardboard box. a plastic bin. a basket. a container."
        c_dets = _detect_batch(torch_mod, model, proc, resolved_device, imgs, c_prompt, threshold=0.25)
        for im, items in zip(imgs, c_dets):
            fh, fw = im.shape[:2]
            min_w = max(65.0, 0.08 * fw)
            for it in items:
                bx = it.get("box")
                lbl = str(it.get("label") or "").lower()
                if not bx or len(bx) != 4 or not lbl or lbl in ("a", "an"):
                    continue
                bw = float(bx[2]) - float(bx[0])
                bh = float(bx[3]) - float(bx[1])
                by2 = float(bx[3])
                # Küçük oyuncak fincanları (< %8 kare genişliği), dev arka plan kutularını (> %45 kare) ve üst rafı (y2 < %45) dışla
                if min_w <= bw <= 0.45 * fw and bh >= 24.0 and by2 >= 0.45 * fh:
                    containers.append([round(float(v), 1) for v in bx])

        p_prompt = "a sheet of white paper. a blank white paper."
        p_dets = _detect_batch(torch_mod, model, proc, resolved_device, [imgs[0]], p_prompt, threshold=0.26)
        for im, items in zip([imgs[0]], p_dets):
            fh, fw = im.shape[:2]
            for it in items:
                bx = it.get("box")
                lbl = str(it.get("label") or "").lower()
                if not bx or len(bx) != 4 or not lbl:
                    continue
                bw = float(bx[2]) - float(bx[0])
                bh = float(bx[3]) - float(bx[1])
                by2 = float(bx[3])
                aspect = bw / max(1.0, bh)
                # Masa/halıdaki düz beyaz çizim kâğıdı perspektiften yatay dikdörtgendir (en/boy >= 1.50);
                # kare ahşap küpler (1.20) ve peluş oyuncaklar (1.24) elenir.
                if bw >= 0.06 * fw and bw <= 0.40 * fw and bh >= 16.0 and by2 >= 0.55 * fh and 1.50 <= aspect <= 8.0:
                    papers.append([round(float(v), 1) for v in bx])

        s_prompt = "a baby doll. a toy cup. a toy bottle. a toy spoon. a toy phone."
        s_dets = _detect_batch(torch_mod, model, proc, resolved_device, [imgs[0]], s_prompt, threshold=0.28)
        for im, items in zip([imgs[0]], s_dets):
            fh, fw = im.shape[:2]
            for it in items:
                bx = it.get("box")
                lbl = str(it.get("label") or "").lower()
                if not bx or len(bx) != 4 or not lbl or lbl in ("a", "an"):
                    continue
                bw = float(bx[2]) - float(bx[0])
                bh = float(bx[3]) - float(bx[1])
                by2 = float(bx[3])
                # Çocuğun kendi gövdesini 'baby doll' sanmasını önle (gerçek oyuncak/fincan <= %22 en, <= %28 boy)
                if 18.0 <= bw <= 0.22 * fw and 12.0 <= bh <= 0.28 * fh and by2 >= 0.45 * fh:
                    symbolic_props.append([round(float(v), 1) for v in bx])
    finally:
        if release_after and resolved_device == "cuda":
            try:
                total_gb = torch.cuda.get_device_properties(0).total_memory / (1024**3)
                if total_gb <= 8.5:
                    release_gdino_cuda()
            except Exception:
                pass

    dedup_containers = _dedup_boxes(containers)

    def _overlaps_any_container(b: list[float], iou_thr: float = 0.50) -> bool:
        for p in dedup_containers:
            ix1, iy1 = max(b[0], p[0]), max(b[1], p[1])
            ix2, iy2 = min(b[2], p[2]), min(b[3], p[3])
            inter = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
            a1 = max(1.0, (b[2] - b[0]) * (b[3] - b[1]))
            a2 = max(1.0, (p[2] - p[0]) * (p[3] - p[1]))
            if inter / max(1.0, a1 + a2 - inter) >= iou_thr:
                return True
        return False

    clean_papers = [pb for pb in _dedup_boxes(papers) if not _overlaps_any_container(pb)]
    return {
        "containers": dedup_containers,
        "papers": clean_papers,
        "symbolic_props": _dedup_boxes(symbolic_props),
    }


def detect_container_boxes(
    video_path: str | Path,
    duration_s: float,
    fps: float,
    *,
    device: str = "auto",
    model_name: str = DEFAULT_GDINO_MODEL,
    hf_cache_dir: Optional[str | Path] = None,
    threshold: float = 0.25,
) -> Optional[list[list[float]]]:
    """D09 kap/kutu adaylarını fiziksel olarak doğrulamak için 2 temsili karede kap kutularını çıkarır.

    Grounding DINO kapalı veya mevcut değilse `None` döner (mevcut CPU/test davranışı korunur).
    """
    anchors = detect_scene_anchors(
        video_path,
        duration_s,
        fps,
        device=device,
        model_name=model_name,
        hf_cache_dir=hf_cache_dir,
        release_after=True,
    )
    if anchors is None:
        return None
    return anchors["containers"]


def verify_objects_for_findings(
    video_path: str | Path,
    findings: list[Any],
    tracking: SceneTrackingResult,
    pose_tracks: Optional[PoseTrackResult] = None,
    *,
    device: str = "auto",
    model_name: str = DEFAULT_GDINO_MODEL,
    hf_cache_dir: Optional[str | Path] = None,
    detector_fn: Optional[Any] = None,
) -> dict[str, Any]:
    """D05, D08, D09 ve D10 bulguları için pencereli Grounding DINO nesne doğrulaması çalıştırır."""
    target_codes = {"D05", "D08", "D09", "D10"}
    relevant = [f for f in findings if getattr(f, "code", None) in target_codes]
    if not relevant:
        return {"status": "skipped", "reason": "no_object_cards", "verified_cards": []}
    if device == "off":
        return {"status": "off", "verified_cards": []}

    resolved_device = "custom"
    if detector_fn is None:
        try:
            import torch
            import transformers  # noqa: F401
        except ImportError:
            return {"status": "unavailable", "reason": "torch_or_transformers_missing", "verified_cards": []}

        if device == "auto":
            resolved_device = "cuda" if torch.cuda.is_available() else "off"
            if resolved_device == "off":
                return {"status": "unavailable", "reason": "cuda_unavailable", "verified_cards": []}
        else:
            if device == "cuda" and not torch.cuda.is_available():
                return {"status": "unavailable", "reason": "cuda_unavailable", "verified_cards": []}
            resolved_device = device

        cache_path = Path(hf_cache_dir) if hf_cache_dir else _default_hf_cache_dir()
        try:
            torch_mod, model, proc = _load_gdino_model(
                model_name,
                resolved_device,
                cache_path,
                allow_download=False,
                use_default_fallback=(hf_cache_dir is None),
            )
        except FileNotFoundError as exc:
            return {"status": "model_not_cached", "reason": str(exc), "verified_cards": []}
        except Exception as exc:
            return {"status": "unavailable", "reason": str(exc)[:180], "verified_cards": []}

        def _run_det(images_bgr: list[np.ndarray], prompt_text: str, threshold: float) -> list[list[dict[str, Any]]]:
            return _detect_batch(torch_mod, model, proc, resolved_device, images_bgr, prompt_text, threshold=threshold)
    else:
        _run_det = detector_fn

    from estimators.open_vocab import square_crop
    from common import d06 as celil_d06, hands as celil_hands

    dur = max(0.1, float(tracking.duration_s))
    card_times: dict[str, list[float]] = {}
    all_times: list[float] = []
    for f in relevant:
        ts = _sample_window_times(
            f.start_s if f.start_s is not None else 0.0,
            f.end_s if f.end_s is not None else dur,
            dur,
            n=3,
        )
        card_times[f.code] = ts
        all_times.extend(ts)

    frames_map = _read_frames_at_times(video_path, all_times, tracking.fps)
    verified_cards: list[str] = []

    try:
        for f in relevant:
            ts = card_times.get(f.code) or []
            frames = [(t, frames_map[t]) for t in ts if t in frames_map]
            if not frames:
                continue

            if f.code == "D05":
                prompt = "a small toy. a toy car. a block. a cup. a doll."
                crops: list[np.ndarray] = []
                offsets: list[tuple[int, int]] = []
                for t, fr in frames:
                    added = False
                    if pose_tracks is not None and pose_tracks.frame_count > 0:
                        pi = min(pose_tracks.frame_count - 1, max(0, int(round(t * pose_tracks.sample_fps))))
                        k = pose_tracks.child[pi]
                        scale = celil_d06.body_scale(k) if np.all(np.isfinite(k[[5, 6, 11, 12]])) else 80.0
                        for side in ("sol", "sag"):
                            c = celil_hands.hand_center(k, side)
                            if c is not None and np.all(np.isfinite(c)):
                                im_c, off = square_crop(fr, c, max(120.0, 2.4 * scale))
                                crops.append(im_c)
                                offsets.append(off)
                                added = True
                    if not added:
                        crops.append(fr)
                        offsets.append((0, 0))
                dets = _run_det(crops, prompt, 0.26)
                best_obj: Optional[dict[str, Any]] = None
                hits = 0
                for off, items in zip(offsets, dets):
                    if items:
                        hits += 1
                        top = items[0]
                        bx = top["box"]
                        gbox = [round(bx[0] + off[0], 1), round(bx[1] + off[1], 1), round(bx[2] + off[0], 1), round(bx[3] + off[1], 1)]
                        cand = {**top, "box": gbox}
                        if best_obj is None or cand["score"] > best_obj["score"]:
                            best_obj = cand
                ok_v = best_obj is not None
                f.metrics["object_in_hand_verified"] = ok_v
                f.metrics["object_verification"] = {
                    "model": model_name,
                    "prompt": prompt,
                    "verified": ok_v,
                    "hits": hits,
                    "samples": len(crops),
                    "best_label": best_obj["label"] if best_obj else None,
                    "best_score": best_obj["score"] if best_obj else None,
                    "best_box_px": best_obj["box"] if best_obj else None,
                }
                if ok_v:
                    verified_cards.append("D05")
                    if "Grounding DINO" not in f.explanation:
                        f.explanation = (
                            f.explanation.replace(
                                "(eldeki nesne detayı insan doğrulamasıyla pekiştirilebilir)",
                                f"(eldeki nesne Grounding DINO ile doğrulandı: {best_obj['label']}, skor {best_obj['score']:.2f})",
                            )
                        )

            elif f.code == "D08":
                instr = str(f.metrics.get("instruction_text") or "")
                prompt = prompt_for_d08_instruction(instr)
                dets = _run_det([fr for _, fr in frames], prompt, 0.26)
                best_obj = None
                hits = 0
                for items in dets:
                    if items:
                        hits += 1
                        if best_obj is None or items[0]["score"] > best_obj["score"]:
                            best_obj = items[0]
                ok_v = best_obj is not None
                f.metrics["object_verification"] = {
                    "model": model_name,
                    "prompt": prompt,
                    "verified": ok_v,
                    "hits": hits,
                    "samples": len(frames),
                    "best_label": best_obj["label"] if best_obj else None,
                    "best_score": best_obj["score"] if best_obj else None,
                    "best_box_px": best_obj["box"] if best_obj else None,
                }
                if ok_v:
                    verified_cards.append("D08")

            elif f.code == "D09":
                prompt = "a box. a cardboard box. a plastic bin. a bowl. a basket. a container."
                dets = _run_det([fr for _, fr in frames], prompt, 0.25)
                drop_xy = f.metrics.get("drop_center_px")
                fh = max(1.0, float(tracking.video_height or 480))
                best_near: Optional[dict[str, Any]] = None
                best_any: Optional[dict[str, Any]] = None
                near_drop = False
                hits = 0
                for items in dets:
                    # Üst duvar rafındaki (by2 < %45 kare yüksekliği) alakasız kapları dışla
                    floor_items = [it for it in items if len(it.get("box") or []) == 4 and float(it["box"][3]) >= 0.45 * fh]
                    if floor_items:
                        hits += 1
                        for it in floor_items:
                            is_near = False
                            if drop_xy and len(drop_xy) == 2:
                                cx, cy = _box_center(it["box"])
                                if math.hypot(cx - float(drop_xy[0]), cy - float(drop_xy[1])) <= 180.0:
                                    near_drop = True
                                    is_near = True
                            if is_near and (best_near is None or it["score"] > best_near["score"]):
                                best_near = it
                            if best_any is None or it["score"] > best_any["score"]:
                                best_any = it
                best_obj = best_near or best_any
                ok_v = best_obj is not None
                f.metrics["object_verification"] = {
                    "model": model_name,
                    "prompt": prompt,
                    "verified": ok_v,
                    "near_drop_zone": near_drop,
                    "hits": hits,
                    "samples": len(frames),
                    "best_label": best_obj["label"] if best_obj else None,
                    "best_score": best_obj["score"] if best_obj else None,
                    "best_box_px": best_obj["box"] if best_obj else None,
                }
                if ok_v:
                    verified_cards.append("D09")

            elif f.code == "D10":
                prompt = "a crayon. a pencil. a pen. a marker. a sheet of white paper."
                dets = _run_det([fr for _, fr in frames], prompt, 0.24)
                best_tool: Optional[dict[str, Any]] = None
                best_paper: Optional[dict[str, Any]] = None
                hits = 0
                for items in dets:
                    if items:
                        hits += 1
                    for it in items:
                        lbl = it["label"].lower()
                        if "paper" in lbl or "sheet" in lbl:
                            if best_paper is None or it["score"] > best_paper["score"]:
                                best_paper = it
                        else:
                            if best_tool is None or it["score"] > best_tool["score"]:
                                best_tool = it
                best_obj = best_tool or best_paper
                ok_v = best_obj is not None
                f.metrics["object_verification"] = {
                    "model": model_name,
                    "prompt": prompt,
                    "verified": ok_v,
                    "tool_verified": best_tool is not None,
                    "paper_verified": best_paper is not None,
                    "hits": hits,
                    "samples": len(frames),
                    "best_label": best_obj["label"] if best_obj else None,
                    "best_score": best_obj["score"] if best_obj else None,
                    "best_box_px": best_obj["box"] if best_obj else None,
                }
                if ok_v:
                    verified_cards.append("D10")
    finally:
        if resolved_device == "cuda":
            try:
                import torch

                if torch.cuda.is_available():
                    total_gb = torch.cuda.get_device_properties(0).total_memory / (1024**3)
                    if total_gb <= 8.5:
                        release_gdino_cuda()
            except Exception:
                pass

    return {
        "status": "ok",
        "model": model_name,
        "device": resolved_device,
        "verified_cards": verified_cards,
    }


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser(description="Grounding DINO tiny yerel önbellek hazırlayıcı")
    parser.add_argument("--download", action="store_true", help="IDEA-Research/grounding-dino-tiny modelini yerel önbelleğe indir")
    parser.add_argument("--model", default=DEFAULT_GDINO_MODEL)
    parser.add_argument("--cache-dir", default=None)
    args = parser.parse_args()
    cache = Path(args.cache_dir) if args.cache_dir else _default_hf_cache_dir()
    if args.download:
        os.environ.setdefault("HF_HUB_DISABLE_XET", "1")
        _load_gdino_model(args.model, "cpu", cache, allow_download=True)
        print(f"Hazır: {args.model} -> {cache}")
        return 0
    found = _resolve_local_gdino_dir(args.model, cache)
    print(f"Yerel Grounding DINO: {found or 'BULUNAMADI (--download ile indirebilirsiniz)'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
