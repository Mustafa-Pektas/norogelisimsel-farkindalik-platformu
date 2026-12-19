"""
Ortak bakış kaydı (PaGE): bir videoda çocuğun ve yetişkinin her örnek karedeki bakış noktası ve çerçeve-içi skoru.
Kayıtlı iskeletlerden (RTMW, kare başına 133 nokta) baş kutuları çıkarılır; yalnız PaGE çalıştırılır (her `every`
karede). Önbellek: npz. Kartlar (D02, D03, D05, D07, D08) bu kaydı okuyup kendi hedeflerine (yüz, nesne, parmak,
işaret doğrultusu) "bakıyor mu" kararını verir; seyrek kararlar `fill_and_smooth` ile her kareye yayılır (±0,3 sn).
"""
import os
from typing import Callable, Dict, List, Optional

import numpy as np

from estimators.gaze_page import fill_and_smooth, head_box_from_face


def page_track(video: str, adult: np.ndarray, child: np.ndarray, every: int = 3, cache: Optional[str] = None,
               model=None) -> Dict:
    """→ dict(frames, child_pt[N,2], child_io[N], adult_pt, adult_io, child_hb[N,4], adult_hb) (ölçülemeyen NaN)."""
    if cache and os.path.exists(cache):
        z = np.load(cache)
        if int(z["every"]) == every and len(z["frames"]) and int(z["n"]) == len(child):
            return {k: z[k] for k in z.files}
    import cv2
    from estimators.gaze_page import PageGaze
    g = model or PageGaze()
    n = len(child)
    frames = list(range(0, n, every))
    rec = {k: np.full((len(frames), 2), np.nan) for k in ("child_pt", "adult_pt")}
    rec.update({k: np.full(len(frames), np.nan) for k in ("child_io", "adult_io")})
    rec.update({k: np.full((len(frames), 4), np.nan) for k in ("child_hb", "adult_hb")})
    want = {f: j for j, f in enumerate(frames)}
    cap = cv2.VideoCapture(video)
    i = 0
    while True:
        ok, img = cap.read()
        if not ok or i >= n:
            break
        if i in want:
            j = want[i]
            hc, ha = head_box_from_face(child[i]), head_box_from_face(adult[i])
            oc, oa = g(img, [hc, ha])
            for who, hb, o in (("child", hc, oc), ("adult", ha, oa)):
                if hb is not None:
                    rec[who + "_hb"][j] = hb
                if o is not None:
                    rec[who + "_pt"][j] = o["point"]; rec[who + "_io"][j] = o["inout"]
        i += 1
    cap.release()
    out = dict(frames=np.array(frames), every=np.array(every), n=np.array(n), **rec)
    if cache:
        np.savez_compressed(cache, **out)
    return out


def _box_ok(b) -> bool:
    return b is not None and np.all(np.isfinite(b))


def in_box(p, b, expand: float = 0.10) -> bool:
    if p is None or not np.all(np.isfinite(p)) or not _box_ok(b):
        return False
    w, h = b[2] - b[0], b[3] - b[1]
    return bool(b[0] - expand * w <= p[0] <= b[2] + expand * w and b[1] - expand * h <= p[1] <= b[3] + expand * h)


def decisions(track: Dict, who: str, target_fn: Callable[[int, np.ndarray, Dict], Optional[bool]]) -> Dict[int, Optional[bool]]:
    """Örnek kare başına karar: target_fn(frame_index, gaze_point, track_row) → True/False/None.
    Bakış ölçülemediyse ya da çerçeve dışına bakıyorsa (in/out < 0,5) None / False."""
    out = {}
    for j, f in enumerate(track["frames"]):
        p, io = track[who + "_pt"][j], track[who + "_io"][j]
        if not np.all(np.isfinite(p)):
            out[int(f)] = None
        elif io < 0.5:
            out[int(f)] = False
        else:
            row = {k: track[k][j] for k in ("child_hb", "adult_hb", "child_pt", "adult_pt")}
            out[int(f)] = target_fn(int(f), p, row)
    return out


def smooth(dec: Dict[int, Optional[bool]], n: int, fps: float, half_s: float = 0.3) -> List[Optional[bool]]:
    return fill_and_smooth(dec, n, max(1, int(round(half_s * fps)))) if dec else [None] * n


def child_looks_at_adult(track: Dict, n: int, fps: float) -> List[Optional[bool]]:
    return smooth(decisions(track, "child", lambda f, p, r: in_box(p, r["adult_hb"]) if _box_ok(r["adult_hb"]) else None), n, fps)


def adult_looks_at_child(track: Dict, n: int, fps: float) -> List[Optional[bool]]:
    return smooth(decisions(track, "adult", lambda f, p, r: in_box(p, r["child_hb"]) if _box_ok(r["child_hb"]) else None), n, fps)


def child_looks_at_boxes(track: Dict, n: int, fps: float, boxes_at: Callable[[int], List]) -> List[Optional[bool]]:
    """boxes_at(frame) → o andaki hedef kutular (ör. nesne tespitleri); herhangi birinin içindeyse bakıyor."""
    def fn(f, p, r):
        bs = boxes_at(f)
        return None if not bs else any(in_box(p, b) for b in bs)
    return smooth(decisions(track, "child", fn), n, fps)


def fraction(series: List[Optional[bool]], i0: int, i1: int) -> Optional[float]:
    w = [v for v in series[max(0, i0): max(0, i1)] if v is not None]
    return None if not w else round(sum(w) / len(w), 3)
