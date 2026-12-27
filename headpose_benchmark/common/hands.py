"""
El ve kol ölçüleri (RTMW 133 nokta, COCO-WholeBody). D03 (işaret/uzanma), D05 (gösterme) ve sonraki kartlar için ortak.

El noktaları (21): 0 bilek, 1–4 başparmak, 5–8 işaret (5 kök, 8 uç), 9–12 orta, 13–16 yüzük, 17–20 serçe.
Sol el 91–111, sağ el 112–132. Parmak açıklığı r = |uç − bilek| / |kök − bilek| (açık parmak ~1,8–2,0, kıvrık ~1,0–1,3).
Eşikler mühendislik parametresidir; çocuk elleri görüntüde küçük olduğundan parmak noktaları belirsiz olabilir.
"""
from typing import Dict, Optional

import numpy as np

L_SH, R_SH, L_EL, R_EL, L_WR, R_WR, L_HIP, R_HIP = 5, 6, 7, 8, 9, 10, 11, 12
HAND_BASE = {"sol": 91, "sag": 112}
ARM = {"sol": (L_SH, L_EL, L_WR), "sag": (R_SH, R_EL, R_WR)}
FINGERS = {"isaret": (5, 8), "orta": (9, 12), "yuzuk": (13, 16), "serce": (17, 20)}

INDEX_OPEN = 1.55       # işaret parmağı açık
OTHERS_CURLED = 1.35    # diğer üç parmağın ortalaması bundan küçükse kıvrık
ALL_OPEN = 1.45         # dört parmak da bundan büyükse açık el


def _ok(*pts) -> bool:
    return all(p is not None and np.all(np.isfinite(p)) for p in pts)


def finger_ratios(k: Optional[np.ndarray], side: str) -> Optional[Dict[str, float]]:
    if k is None:
        return None
    b = HAND_BASE[side]
    w = k[b]
    out = {}
    for name, (mcp, tip) in FINGERS.items():
        m, t = k[b + mcp], k[b + tip]
        if not _ok(w, m, t):
            return None
        base = float(np.linalg.norm(m - w))
        if base < 1e-3:
            return None
        out[name] = float(np.linalg.norm(t - w)) / base
    return out


def hand_shape(k: Optional[np.ndarray], side: str) -> Optional[str]:
    """'isaret_parmagi' | 'acik_el' | 'kapali_el' | None."""
    r = finger_ratios(k, side)
    if r is None:
        return None
    others = (r["orta"] + r["yuzuk"] + r["serce"]) / 3
    if r["isaret"] >= INDEX_OPEN and others <= OTHERS_CURLED:
        return "isaret_parmagi"
    if min(r.values()) >= ALL_OPEN:
        return "acik_el"
    if r["isaret"] < INDEX_OPEN and others <= OTHERS_CURLED:
        return "kapali_el"
    return None


def hand_center(k: Optional[np.ndarray], side: str) -> Optional[np.ndarray]:
    if k is None:
        return None
    pts = k[HAND_BASE[side]: HAND_BASE[side] + 21]
    pts = pts[np.all(np.isfinite(pts), axis=1)]
    if len(pts) >= 5:
        return pts.mean(axis=0)
    w = k[ARM[side][2]]
    return w if _ok(w) else None


def arm_reach(k: Optional[np.ndarray], side: str) -> Optional[Dict]:
    """Kol düzlüğü (omuz→bilek / (üst kol + ön kol)), kalkıklık (bilek kalçanın ne kadar üstünde, gövde boyu) ve
    görüntüdeki yön (omuz→bilek birim vektörü)."""
    if k is None:
        return None
    sh, el, wr = (k[i] for i in ARM[side])
    if not _ok(sh, el, wr, k[L_SH], k[R_SH], k[L_HIP], k[R_HIP]):
        return None
    seg = float(np.linalg.norm(el - sh) + np.linalg.norm(wr - el))
    if seg < 1e-3:
        return None
    d = wr - sh
    hip_y = (k[L_HIP][1] + k[R_HIP][1]) / 2
    torso = max(1e-3, hip_y - (k[L_SH][1] + k[R_SH][1]) / 2)
    return dict(straight=float(np.linalg.norm(d) / seg), raise_=float((hip_y - wr[1]) / torso),
                dir=d / (np.linalg.norm(d) + 1e-9), length=float(np.linalg.norm(d)), shoulder=sh, wrist=wr)


def angle_between(u, v) -> float:
    u, v = np.asarray(u, float), np.asarray(v, float)
    den = np.linalg.norm(u) * np.linalg.norm(v)
    if den < 1e-9:
        return float("nan")
    return float(np.degrees(np.arccos(np.clip(u @ v / den, -1, 1))))
