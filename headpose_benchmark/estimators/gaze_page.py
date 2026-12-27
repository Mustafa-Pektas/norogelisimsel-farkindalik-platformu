"""
Bakış hedefi (gaze target): PaGE (Ye ve ark., Tsinghua 2026, arXiv 2607.04860) — resmî Hugging Face ağırlıkları.
Lisans: kod/dekoder MIT; gövde DINOv3 türevi → Meta DINO lisansı (DINOv3_LICENSE.md). Model kodu `trust_remote_code`
ile yazarların HF deposundan yüklenir. Önbellek: HF_HOME (varsayılan NOROGELISIM_MODELS\\hf_cache).

Seçim gerekçesi (ChildPlay test, 2026-11-22; ayrıntı GPU raporu 6o): "karşıdaki kişinin yüzüne bakıyor" kararında
çocukta %95,2 (duyarlılık %78, kesinlik %81), yetişkinde %81,7 — denenen 8 yöntemin en iyisi. Not: yayımlanan
ağırlıklar ChildPlay eğitim bölümünü de görmüş; bebek videolarında ayrıca doğrulanmalı.

Kullanım: g = PageGaze(); outs = g(frame_bgr, [head_box_px, ...]) → [{point:(x,y) px, inout: 0..1}, ...]
"""
import contextlib
import io
import os
from typing import Dict, List, Optional, Sequence

import numpy as np

DEFAULT_MODEL = os.environ.get("PAGE_MODEL", "Octopus1/page-vitb")


class PageGaze:
    def __init__(self, model: str = DEFAULT_MODEL, device: str = "cuda"):
        # Model klasörü NOROGELISIM_MODELS ortam değişkeniyle değiştirilebilir; varsayılan yerel GPU kurulumu.
        MODELS_ROOT = os.environ.get("NOROGELISIM_MODELS", r"C:\Norogelisim_GPU\models")
        os.environ.setdefault("HF_HOME", os.path.join(MODELS_ROOT, "hf_cache"))
        os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
        import torch
        from transformers import AutoImageProcessor, AutoModel
        from transformers.utils import logging as hf_logging
        hf_logging.set_verbosity_error()
        with contextlib.redirect_stdout(io.StringIO()):
            self.model = AutoModel.from_pretrained(model, trust_remote_code=True).eval().to(device)
            self.proc = AutoImageProcessor.from_pretrained(model, trust_remote_code=True)
        self.torch, self.device, self.name = torch, device, model

    def _mv(self, o):
        if isinstance(o, self.torch.Tensor):
            return o.to(self.device)
        if isinstance(o, dict):
            return {k: self._mv(v) for k, v in o.items()}
        if isinstance(o, (list, tuple)):
            return type(o)(self._mv(v) for v in o)
        return o

    def __call__(self, frame_bgr: np.ndarray, head_boxes: Sequence[Optional[Sequence[float]]]) -> List[Optional[Dict]]:
        import cv2
        from PIL import Image
        H, W = frame_bgr.shape[:2]
        valid = []
        for i, b in enumerate(head_boxes):
            if b is None:
                continue
            x1, y1 = max(0, int(round(b[0]))), max(0, int(round(b[1])))
            x2, y2 = min(W, int(round(b[2]))), min(H, int(round(b[3])))
            if x2 - x1 >= 8 and y2 - y1 >= 8:
                valid.append((i, (x1, y1, x2, y2)))
        out: List[Optional[Dict]] = [None] * len(head_boxes)
        if not valid:
            return out
        scene = Image.fromarray(cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB))
        crops = [scene.crop(px) for _, px in valid]
        nb = [(px[0] / W, px[1] / H, px[2] / W, px[3] / H) for _, px in valid]
        inputs = self._mv(self.proc(scene, head_crops=crops, bboxes=[nb]))
        with self.torch.inference_mode():
            res = self.model(inputs)
        hms = res["heatmap"][0].float().cpu().numpy().reshape(len(valid), *res["heatmap"][0].shape[-2:])
        ios = (res["inout"][0].float().cpu().numpy().reshape(-1) if res.get("inout") is not None
               else np.ones(len(valid)))
        for k, (i, _) in enumerate(valid):
            hh, ww = hms[k].shape
            iy, ix = divmod(int(np.argmax(hms[k])), ww)
            out[i] = dict(point=((ix + 0.5) / ww * W, (iy + 0.5) / hh * H), inout=float(ios[k]))
        return out


def head_box_from_face(k: Optional[np.ndarray]) -> Optional[List[float]]:
    """RTMW yüz noktalarından (23–90; çene–kaş) BAŞ kutusu: alın/saç için yukarı, kulaklar için yana genişletilir."""
    if k is None:
        return None
    pts = k[23:91]
    pts = pts[np.all(np.isfinite(pts), axis=1)]
    if len(pts) < 20:
        return None
    x1, y1 = pts.min(axis=0)
    x2, y2 = pts.max(axis=0)
    w, h = x2 - x1, y2 - y1
    return [float(x1 - 0.20 * w), float(y1 - 0.60 * h), float(x2 + 0.20 * w), float(y2 + 0.10 * h)]


def point_in_box(p, b, expand: float = 0.10) -> bool:
    if p is None or b is None:
        return False
    w, h = b[2] - b[0], b[3] - b[1]
    return b[0] - expand * w <= p[0] <= b[2] + expand * w and b[1] - expand * h <= p[1] <= b[3] + expand * h


def looks_at(g: Optional[Dict], target_box) -> Optional[bool]:
    """Bakış noktası hedef kutunun (%10 genişletilmiş) içinde ve çerçeve-içi ≥ 0,5 mi (None = ölçülemedi)."""
    if g is None or target_box is None:
        return None
    return bool(g["inout"] >= 0.5 and point_in_box(g["point"], target_box))


def fill_and_smooth(samples: Dict[int, Optional[bool]], n: int, half_window: int) -> List[Optional[bool]]:
    """Seyrek örnekli kararları (kare → bool/None) her kareye en yakın örnekle doldurur, sonra ±half_window karede
    çoğunluk oyu. Bilinmeyenler oya katılmaz; penceredeki hepsi bilinmiyorsa None."""
    keys = sorted(samples)
    filled: List[Optional[bool]] = [None] * n
    if keys:
        j = 0
        for i in range(n):
            while j + 1 < len(keys) and abs(keys[j + 1] - i) <= abs(keys[j] - i):
                j += 1
            filled[i] = samples[keys[j]]
    out: List[Optional[bool]] = []
    for i in range(n):
        w = [v for v in filled[max(0, i - half_window): i + half_window + 1] if v is not None]
        out.append(None if not w else bool(sum(bool(v) for v in w) / len(w) >= 0.5))
    return out
