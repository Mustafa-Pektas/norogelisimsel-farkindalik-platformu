"""
D05 (paylaşmak için elindeki nesneyi gösterme) — tutma, yetişkine doğru kaldırma/uzatma, teslimden ayırma, bakış.

Tutma: çocuğun eli çevresindeki büyütülmüş kırpıntıda nesne bulundu ve nesne kutusu el merkezini içeriyor ya da
       el merkezine ≤ HOLD_DIST (nesne boyu) yakın (örnek zamanları; en yakın örnek ≤ 0,5 sn).
Gösterme karesi: nesneyi tutan kol yetişkine doğru (omuz→bilek ile omuz→yetişkin yüzü arası ≤ TOWARD_DEG ve
       düzlük ≥ STRAIGHT_MIN) ya da el göğüs/yüz hizasına kalkık (≥ RAISE_SHOW). Ardışık ≥ MIN_SHOW_S → olay.
Teslim/gösterme ayrımı: olay sonrası POST_S içinde yetişkinin eli çocuğun eline/nesneye değdi VE sonrasında çocuk
       nesneyi artık tutmuyor → "teslim"; çocuk tutmaya devam ediyorsa → "gosterme".
Bakış: olay sırasında çocuk yetişkine bakıyor mu (baş yönü, d07). Yalnız ölçümdür; eşikler mühendislik parametresidir.
"""
from typing import Dict, List, Optional, Sequence

import numpy as np

from common import hands
from common.d03 import CONTACT_DIST, _runs
from common.d06 import body_scale
from common.d07 import face_box

HOLD_DIST = 0.8
TOWARD_DEG = 45.0
STRAIGHT_MIN = 0.75
RAISE_SHOW = 1.0
MIN_SHOW_S = 0.5
POST_S = 2.0


def holding_samples(objects: List[Dict]) -> Dict[str, List]:
    """nesneler.json 'objects' → {'sol': [(t, bool)], 'sag': [...]}"""
    out = {"sol": [], "sag": []}
    for rec in objects:
        for side in ("sol", "sag"):
            h = rec.get("hands", {}).get(side)
            if h is None:
                out[side].append((rec["t"], None))
                continue
            c = np.array(h["center"])
            held = False
            for o in h["objects"]:
                b = o["box"]
                size = max(b[2] - b[0], b[3] - b[1], 1.0)
                oc = np.array([(b[0] + b[2]) / 2, (b[1] + b[3]) / 2])
                inside = b[0] <= c[0] <= b[2] and b[1] <= c[1] <= b[3]
                if inside or np.linalg.norm(oc - c) / size <= HOLD_DIST:
                    held = True
            out[side].append((rec["t"], held))
    return out


def _held_at(samples, t, tol=0.5):
    best = None
    for ts, v in samples:
        if v is not None and abs(ts - t) <= tol and (best is None or abs(ts - t) < abs(best[0] - t)):
            best = (ts, v)
    return None if best is None else best[1]


PASS_MIN_SAMPLES = 2       # teslim kanıtı için en az bu kadar sahne örneği


def passed_to_adult(scene, child, adult, fps, t0: float, t1: float) -> Optional[bool]:
    """Sahnedeki nesne (2 Hz tespit) [t0, t1] içinde yetişkinin eline çocuğun elinden yakın ve çocuğun elinden en az bir
    gövde ölçeği uzaktaysa nesne yetişkine geçmiştir. El çevresi kırpımındaki "tutma" sinyali neredeyse her zaman bir
    şey bulduğu için teslimden sonra da "hâlâ tutuyor" diyordu (104 sn video, 78,4 sn teslim kaçtı; 2026-11-29)."""
    if not scene:
        return None
    votes = []
    for t, boxes in scene:
        if not (t0 <= t <= t1) or not boxes:
            continue
        i = min(len(child) - 1, int(round(t * fps)))
        c, a = child[i], adult[i]
        ch = [h for h in (hands.hand_center(c, "sol"), hands.hand_center(c, "sag")) if h is not None]
        ah = [h for h in (hands.hand_center(a, "sol"), hands.hand_center(a, "sag")) if h is not None]
        if not ch or not ah or not np.all(np.isfinite(c[[5, 6, 11, 12]])):
            continue
        s = body_scale(c)
        best = None
        for b in boxes:
            oc = np.array([(b[0] + b[2]) / 2, (b[1] + b[3]) / 2])
            dc, da = min(np.linalg.norm(oc - h) for h in ch), min(np.linalg.norm(oc - h) for h in ah)
            if best is None or min(dc, da) < min(best):
                best = (dc, da)
        votes.append(best[1] < best[0] and best[0] / s >= 1.0)
    if len(votes) < PASS_MIN_SAMPLES:
        return None
    return sum(votes) / len(votes) >= 0.5


def evaluate_d05(child, adult, fps, objects: List[Dict], looking: Optional[Sequence[Optional[bool]]] = None,
                 window=None, scene=None) -> Dict:
    """scene: [(t, [kutu])] nesnenin sahne tespitleri (varsa teslim, nesnenin yetişkine geçişiyle de doğrulanır)."""
    hold = holding_samples(objects)
    n = len(child)
    w0, w1 = window or (0.0, n / fps)
    show = []
    for i in range(n):
        k, a = child[i], adult[i]
        ab = face_box(a)
        target = None if ab is None else np.array([(ab[0] + ab[2]) / 2, (ab[1] + ab[3]) / 2])
        flag = None
        for side in ("sol", "sag"):
            if not _held_at(hold[side], i / fps):
                continue
            r = hands.arm_reach(k, side)
            if r is None:
                continue
            toward = target is not None and r["straight"] >= STRAIGHT_MIN and \
                hands.angle_between(r["dir"], target - r["shoulder"]) <= TOWARD_DEG
            if toward or r["raise_"] >= RAISE_SHOW:
                flag = side
                break
        show.append(flag)
    out = dict(gecerlilik="gecerli", gosterme=None, ilk_gosterme_s=None, olaylar=[], notlar=[],
               tutma_ornegi=sum(1 for s in ("sol", "sag") for _, v in hold[s] if v))
    for a, b in _runs([s is not None for s in show], fps, MIN_SHOW_S, 0.25):
        if not (w0 <= a / fps <= w1):
            continue
        side = show[a]
        # Teslim mi? olay sonrası yetişkin eli çocuğun eline değdi ve sonra çocuk nesneyi tutmuyor
        touched = False
        for i in range(a, min(n, b + int(POST_S * fps))):
            c, ad = child[i], adult[i]
            ch = hands.hand_center(c, side)
            if ch is None or not np.all(np.isfinite(c[[5, 6, 11, 12]])):
                continue
            s = body_scale(c)
            for asd in ("sol", "sag"):
                ah = hands.hand_center(ad, asd)
                if ah is not None and np.linalg.norm(ah - ch) / s <= CONTACT_DIST:
                    touched = True
        later = [v for t, v in hold[side] if b / fps + 0.5 <= t <= b / fps + POST_S + 1.0 and v is not None]
        still = (sum(later) / len(later) >= 0.5) if later else None
        if touched and passed_to_adult(scene, child, adult, fps, b / fps + 0.3, b / fps + POST_S + 1.0):
            still = False                       # nesne yetişkinin eline geçti
        kind = "teslim" if touched and still is False else ("gosterme" if still is not False else "belirsiz")
        look = None
        if looking is not None:
            wl = [v for v in looking[a: b + 1] if v is not None]
            look = (sum(wl) / len(wl) >= 0.3) if wl else None
        out["olaylar"].append(dict(baslangic_s=round(a / fps, 3), bitis_s=round(b / fps, 3), el=side, tur=kind,
                                   yetiskin_eli_degdi=touched, sonra_hala_tutuyor=still, yetiskine_bakis=look))
    shows = [e for e in out["olaylar"] if e["tur"] == "gosterme"]
    if shows:
        out.update(gosterme="gosterdi", ilk_gosterme_s=shows[0]["baslangic_s"])
    elif out["olaylar"]:
        out["gosterme"] = "yalniz_teslim_veya_belirsiz"
    else:
        out["gosterme"] = "gostermedi"
    if out["tutma_ornegi"] == 0:
        out["notlar"].append("Çocuğun elinde nesne hiç bulunamadı (tutuş görünmüyor olabilir — kart: geçersizlik nedeni).")
    out["notlar"].append("Sözel istem ('bana göster') ve çocuğun sözel paylaşımı ('bak') kontrolü henüz yok (ses).")
    return out
