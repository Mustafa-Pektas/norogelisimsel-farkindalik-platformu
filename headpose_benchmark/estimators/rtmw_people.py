"""
RTMW tüm-vücut iskeleti (133 nokta, COCO-WholeBody) + çocuk/yetişkin rolleri (GPU, ONNX Runtime).

Kişi bulucu: YOLOX-m (HumanArt), iskelet: RTMW-x 384x288 (OpenMMLab, Apache-2.0) — `rtmlib` üzerinden.
Roller: her `verify_every` karede yüzler (SCRFD + ViT yaş, ChildSelector) kişi kutularına eşlenir; arada roller
önceki kutuyla en çok örtüşen (IoU) kutuya taşınır (kutu sırası kareden kareye değişir).
Model yolları: RTMW_DET_MODEL / RTMW_POSE_MODEL ortam değişkenleriyle değiştirilebilir.
"""
import os
from typing import Dict, Optional

import numpy as np

# Model klasörü NOROGELISIM_MODELS ortam değişkeniyle değiştirilebilir; varsayılan yerel GPU kurulumu.
MODELS_ROOT = os.environ.get("NOROGELISIM_MODELS", r"C:\Norogelisim_GPU\models")
_M = os.path.join(MODELS_ROOT, "rtmw")
DEFAULT_DET = os.path.join(_M, r"yolox_m_8xb8-300e_humanart-c2c7a14a\20230928\yolox_onnx\yolox_m_8xb8-300e_humanart-c2c7a14a\end2end.onnx")
DEFAULT_POSE = os.path.join(_M, r"rtmw-dw-x-l_simcc-cocktail14_270e-384x288_20231122\end2end.onnx")


def iou(a, b) -> float:
    x1, y1, x2, y2 = max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])
    inter = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    ua = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return float(inter / ua) if ua > 0 else 0.0


class RTMWPeople:
    def __init__(self, selector, device: str = "cuda", verify_every: int = 24, min_iou: float = 0.3):
        from rtmlib import Wholebody
        self.wb = Wholebody(det=os.environ.get("RTMW_DET_MODEL", DEFAULT_DET), det_input_size=(640, 640),
                            pose=os.environ.get("RTMW_POSE_MODEL", DEFAULT_POSE), pose_input_size=(288, 384),
                            backend="onnxruntime", device=device)
        if device.startswith("cuda"):
            self._quiet_sessions()
        self.selector = selector
        self.verify_every = verify_every
        self.min_iou = min_iou
        self.roles: Optional[Dict[str, np.ndarray]] = None

    def _quiet_sessions(self):
        """rtmlib oturumlarını CPU iş parçacıkları bekleme döngüsüne (spin) girmeyecek şekilde yeniden açar.
        Varsayılan ORT oturumları çalıştıktan sonra çekirdekleri meşgul tutar ve aynı süreçte CPU'da çalışan
        FaceMesh'i ~5 kat yavaşlatıyordu (D02, 2026-11-22). Hesap GPU'da olduğu için 1 iş parçacığı yeterli."""
        import onnxruntime as ort
        for tool, path in ((self.wb.det_model, os.environ.get("RTMW_DET_MODEL", DEFAULT_DET)),
                           (self.wb.pose_model, os.environ.get("RTMW_POSE_MODEL", DEFAULT_POSE))):
            so = ort.SessionOptions()
            so.intra_op_num_threads = 1
            so.inter_op_num_threads = 1
            so.add_session_config_entry("session.intra_op.allow_spinning", "0")
            so.add_session_config_entry("session.inter_op.allow_spinning", "0")
            so.log_severity_level = 3
            tool.session = ort.InferenceSession(path, sess_options=so,
                                                providers=["CUDAExecutionProvider", "CPUExecutionProvider"])

    def providers(self):
        return self.wb.pose_model.session.get_providers()[:1]

    def _assign_from_faces(self, img, boxes):
        faces = self.selector.faces(img)
        known = []
        for j, b in enumerate(boxes):
            inside = [f["child_prob"] for f in faces
                      if b[0] <= (f["box"][0] + f["box"][2]) / 2 <= b[2] and b[1] <= (f["box"][1] + f["box"][3]) / 2 <= b[3]]
            if inside:
                known.append((max(inside), j))
        if len(known) < 2:
            return None, None
        return min(known)[1], max(known)[1]

    def __call__(self, img, frame_index: int) -> Dict:
        """→ dict(adult=133x2|None, child=133x2|None, adult_scores, child_scores, n_people, role_source)"""
        boxes = self.wb.det_model(img)
        out = dict(adult=None, child=None, adult_scores=None, child_scores=None, n_people=int(len(boxes)), role_source=None)
        if len(boxes) == 0:
            return out
        ai = ci = None
        if self.roles is None or frame_index % self.verify_every == 0:
            ai, ci = self._assign_from_faces(img, boxes)
            out["role_source"] = "yuz"
        if ai is None and self.roles is not None:
            ai = int(np.argmax([iou(b, self.roles["adult"]) for b in boxes]))
            ci = int(np.argmax([iou(b, self.roles["child"]) for b in boxes]))
            if ai == ci or iou(boxes[ai], self.roles["adult"]) < self.min_iou or iou(boxes[ci], self.roles["child"]) < self.min_iou:
                ai = ci = None
            else:
                out["role_source"] = "iou"
        if ai is None:
            return out
        self.roles = dict(adult=np.array(boxes[ai], dtype=float), child=np.array(boxes[ci], dtype=float))
        kps, sc = self.wb.pose_model(img, bboxes=[boxes[ai], boxes[ci]])
        out.update(adult=kps[0], child=kps[1], adult_scores=sc[0], child_scores=sc[1])
        return out
