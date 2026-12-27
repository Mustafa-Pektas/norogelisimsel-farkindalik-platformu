"""
Çocuk hedefinin otomatik seçimi: SCRFD yüz bulucu (ONNX Runtime, CUDA) + ViT yaş sınıflandırıcı (PyTorch, CUDA).

- SCRFD (InsightFace det_10g.onnx): küçük/uzak ve yan dönmüş yüzleri de bulur.
  Lisans: InsightFace modelleri yalnız ticari olmayan araştırma içindir (ürün için YuNet vb. ile değiştirilmeli).
- Yaş: dima806/fairface_age_image_detection (Apache-2.0); "0-2" ve "3-9" grupları çocuk sayılır.

Model yolları: CHILD_SCRFD_MODEL, CHILD_AGE_MODEL ortam değişkenleri veya yapıcı argümanları.
Seçim videoda bir kez ve takip koptuğunda yapılır; her karede çalıştırılmaz.
"""
import os
from typing import Dict, List, Optional, Tuple

import cv2
import numpy as np

# Model klasörü NOROGELISIM_MODELS ortam değişkeniyle değiştirilebilir; varsayılan yerel GPU kurulumu.
MODELS_ROOT = os.environ.get("NOROGELISIM_MODELS", r"C:\Norogelisim_GPU\models")
DEFAULT_SCRFD = os.path.join(MODELS_ROOT, "yas", "det_10g.onnx")
DEFAULT_AGE = os.path.join(MODELS_ROOT, "yas", "dima806_fairface_age")
CHILD_BINS = ("0-2", "3-9")


class SCRFDFaceDetector:
    """InsightFace SCRFD (det_10g.onnx) — 640x640 girdi, 3 adım (8/16/32), konum başına 2 çapa."""

    def __init__(self, path: Optional[str] = None, size: int = 640, device: str = "cuda"):
        import onnxruntime as ort
        if hasattr(ort, "preload_dlls"):
            ort.preload_dlls()
        providers = ["CUDAExecutionProvider", "CPUExecutionProvider"] if device != "cpu" else ["CPUExecutionProvider"]
        self.session = ort.InferenceSession(path or os.environ.get("CHILD_SCRFD_MODEL", DEFAULT_SCRFD), providers=providers)
        self.input = self.session.get_inputs()[0].name
        self.size = size
        self.strides = (8, 16, 32)
        self.anchors = 2

    def detect(self, img_bgr: np.ndarray, thresh: float = 0.5, nms: float = 0.4) -> List[Dict]:
        h, w = img_bgr.shape[:2]
        scale = self.size / max(h, w)
        nh, nw = int(round(h * scale)), int(round(w * scale))
        canvas = np.zeros((self.size, self.size, 3), np.uint8)
        canvas[:nh, :nw] = cv2.resize(img_bgr, (nw, nh))
        blob = cv2.dnn.blobFromImage(canvas, 1.0 / 128, (self.size, self.size), (127.5, 127.5, 127.5), swapRB=True)
        outs = self.session.run(None, {self.input: blob})
        boxes, scores = [], []
        for i, st in enumerate(self.strides):
            sc = outs[i].reshape(-1)
            bb = outs[i + 3].reshape(-1, 4) * st
            g = self.size // st
            cy, cx = np.mgrid[:g, :g]
            centers = np.repeat(np.stack([cx, cy], -1).reshape(-1, 2).astype(np.float32) * st, self.anchors, axis=0)
            keep = sc >= thresh
            c = centers[keep]
            boxes.append(np.stack([c[:, 0] - bb[keep, 0], c[:, 1] - bb[keep, 1],
                                   c[:, 0] + bb[keep, 2], c[:, 1] + bb[keep, 3]], 1))
            scores.append(sc[keep])
        b = np.concatenate(boxes) / scale if boxes else np.zeros((0, 4))
        s = np.concatenate(scores) if scores else np.zeros(0)
        if len(b) == 0:
            return []
        idx = np.array(cv2.dnn.NMSBoxes([[float(x1), float(y1), float(x2 - x1), float(y2 - y1)] for x1, y1, x2, y2 in b],
                                        s.tolist(), thresh, nms)).reshape(-1)
        return [dict(box=[float(v) for v in b[i]], score=float(s[i])) for i in idx]


class AgeClassifier:
    """ViT yaş grubu sınıflandırıcı; çocuk olasılığı = P(0-2) + P(3-9)."""

    def __init__(self, path: Optional[str] = None, device: str = "cuda"):
        import torch
        from transformers import AutoImageProcessor, AutoModelForImageClassification
        p = path or os.environ.get("CHILD_AGE_MODEL", DEFAULT_AGE)
        self.torch = torch
        self.device = device if (device != "cuda" or torch.cuda.is_available()) else "cpu"
        self.proc = AutoImageProcessor.from_pretrained(p)
        self.model = AutoModelForImageClassification.from_pretrained(p).to(self.device).eval()
        labels = self.model.config.id2label
        self.child_idx = [int(k) for k, v in labels.items() if v in CHILD_BINS]
        self.labels = labels

    def child_probs(self, crops_bgr: List[np.ndarray]) -> List[Tuple[float, str]]:
        if not crops_bgr:
            return []
        from PIL import Image
        imgs = [Image.fromarray(cv2.cvtColor(c, cv2.COLOR_BGR2RGB)) for c in crops_bgr]
        with self.torch.inference_mode():
            x = self.proc(imgs, return_tensors="pt").to(self.device)
            pr = self.model(**x).logits.softmax(-1).cpu().numpy()
        return [(float(p[self.child_idx].sum()), self.labels[int(p.argmax())]) for p in pr]


def square_crop(img: np.ndarray, box, margin: float = 1.5) -> np.ndarray:
    h, w = img.shape[:2]
    x1, y1, x2, y2 = box
    cx, cy, s = (x1 + x2) / 2, (y1 + y2) / 2, max(x2 - x1, y2 - y1) * margin
    a, b = int(max(0, cx - s / 2)), int(max(0, cy - s / 2))
    c, d = int(min(w, cx + s / 2)), int(min(h, cy + s / 2))
    return img[b:d, a:c]


class ChildSelector:
    """Karede tüm yüzleri bulur, her birinin çocuk olasılığını verir; en olası çocuğu seçer."""

    def __init__(self, scrfd_path: Optional[str] = None, age_path: Optional[str] = None, device: str = "cuda",
                 min_child_prob: float = 0.6):
        self.detector = SCRFDFaceDetector(scrfd_path, device=device)
        self.age = AgeClassifier(age_path, device=device)
        self.min_child_prob = min_child_prob

    def faces(self, img_bgr: np.ndarray, offset=(0, 0)) -> List[Dict]:
        found = self.detector.detect(img_bgr)
        crops = [square_crop(img_bgr, f["box"]) for f in found]
        valid = [(f, c) for f, c in zip(found, crops) if c.size and min(c.shape[:2]) >= 16]
        probs = self.age.child_probs([c for _, c in valid])
        out = []
        for (f, _), (p, grp) in zip(valid, probs):
            x1, y1, x2, y2 = f["box"]
            out.append(dict(box=[x1 + offset[0], y1 + offset[1], x2 + offset[0], y2 + offset[1]],
                            det_score=f["score"], child_prob=p, age_group=grp))
        return out

    def select(self, frame_bgr: np.ndarray) -> Tuple[Optional[Dict], List[Dict]]:
        faces = self.faces(frame_bgr)
        children = [f for f in faces if f["child_prob"] >= self.min_child_prob]
        if not children:
            return None, faces
        return max(children, key=lambda f: (f["child_prob"], f["det_score"])), faces
