"""
Açık sözlüklü nesne bulma: Grounding DINO tiny (IDEA-Research, Apache-2.0; transformers), GPU.
Metinle tarif edilen nesneleri bulur ("a small toy block. an open wooden box."). ~380 ms/çağrı (RTX 4050).
Model klasörü: GROUNDING_DINO_DIR. Etiketler, metindeki ifadelerin hangisine eşleştiğiyle döner.
"""
import os
from typing import Dict, List, Optional, Sequence

import cv2
import numpy as np

# Model klasörü NOROGELISIM_MODELS ortam değişkeniyle değiştirilebilir; varsayılan yerel GPU kurulumu.
MODELS_ROOT = os.environ.get("NOROGELISIM_MODELS", r"C:\Norogelisim_GPU\models")
GDINO = os.environ.get("GROUNDING_DINO_DIR", os.path.join(MODELS_ROOT, "grounding_dino_tiny"))


class OpenVocabDetector:
    def __init__(self, threshold: float = 0.30, text_threshold: float = 0.25):
        import torch
        from transformers import AutoModelForZeroShotObjectDetection, AutoProcessor
        self.torch = torch
        self.proc = AutoProcessor.from_pretrained(GDINO)
        self.model = AutoModelForZeroShotObjectDetection.from_pretrained(GDINO).to("cuda").eval()
        self.threshold, self.text_threshold = threshold, text_threshold

    def detect(self, images_bgr: Sequence[np.ndarray], text: str, threshold: Optional[float] = None) -> List[List[Dict]]:
        """Her görüntü için [{label, box[x1,y1,x2,y2], score}] (görüntü koordinatlarında)."""
        if not images_bgr:
            return []
        rgb = [cv2.cvtColor(im, cv2.COLOR_BGR2RGB) for im in images_bgr]
        inp = self.proc(images=rgb, text=[text] * len(rgb), return_tensors="pt").to("cuda")
        with self.torch.no_grad():
            out = self.model(**inp)
        res = self.proc.post_process_grounded_object_detection(
            out, inp.input_ids, threshold=threshold or self.threshold, text_threshold=self.text_threshold,
            target_sizes=[im.shape[:2] for im in rgb])
        all_out = []
        for r in res:
            labels = r.get("text_labels", r.get("labels"))
            all_out.append([dict(label=str(l), box=[float(v) for v in b], score=float(s))
                            for b, s, l in zip(r["boxes"].cpu().numpy(), r["scores"].cpu().numpy(), labels)])
        return all_out


def square_crop(frame: np.ndarray, center, side: float):
    h, w = frame.shape[:2]
    side = int(max(32, side))
    x = int(np.clip(center[0] - side / 2, 0, max(0, w - side)))
    y = int(np.clip(center[1] - side / 2, 0, max(0, h - side)))
    return frame[y:y + side, x:x + side], (x, y)
