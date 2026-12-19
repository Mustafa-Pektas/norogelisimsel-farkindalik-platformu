"""
D03 (istemek için işaret etme) — çocuğun erişilemeyen hedefe jesti, el şekli, bakış koordinasyonu, el teması.

Jest karesi (her kol için): kol düz (düzlük ≥ STRAIGHT_MIN), el kalkık (bilek kalçanın ≥ RAISE_MIN gövde boyu üstünde),
hedef verildiyse omuz→bilek yönü hedefe ≤ DIR_MAX_DEG. Ardışık jest kareleri (≤ GAP_S boşluk) ≥ MIN_GESTURE_S → jest.
Jest türü: el şekli bilinen karelerin ≥ INDEX_FRAC'ında "işaret parmağı" → isaret_parmagi, değilse tum_el_uzanma.
Bakış koordinasyonu: jestten 1 sn önce ile 2 sn sonrası arasında çocuk yetişkine bakıyor (baş yönü, d07).
El teması: çocuğun eli yetişkinin eline ≤ CONTACT_DIST (çocuk ölçeği) ≥ CONTACT_MIN_S → "el aletleştirme
(hand-leading) ya da fiziksel yönlendirme olabilir" (yönü ayırt edilemez → insan incelemesi).
Yalnız ölçümdür; tipik/atipik sınıflaması yapmaz. Eşikler mühendislik parametresidir.
"""
from typing import Dict, List, Optional, Sequence

import numpy as np

from common import hands
from common.d06 import body_scale

STRAIGHT_MIN = 0.85
RAISE_MIN = 0.30
DIR_MAX_DEG = 35.0
MIN_GESTURE_S = 0.30
GAP_S = 0.25
INDEX_FRAC = 0.30
POINT_SHAPE_FRAC = 0.50    # şekli bilinen karelerin yarısından çoğu işaret parmağıysa "elde nesne" kontrolü atlanır
CONTACT_DIST = 0.45
CONTACT_MIN_S = 0.5


def _runs(flags: Sequence[bool], fps: float, min_s: float, gap_s: float) -> List[List[int]]:
    runs, cur, last = [], None, None
    gap = int(round(gap_s * fps))
    for i, f in enumerate(flags):
        if f:
            if cur is None or i - last > gap + 1:
                if cur is not None:
                    runs.append([cur, last])
                cur = i
            last = i
    if cur is not None:
        runs.append([cur, last])
    return [r for r in runs if (r[1] - r[0] + 1) / fps >= min_s]


def gesture_frames(child: np.ndarray, target_center=None):
    """Kare başına (jest var mı, hangi kol, el şekli)."""
    out = []
    for k in child:
        best = (False, None, None)
        for side in ("sol", "sag"):
            a = hands.arm_reach(k, side)
            if a is None or a["straight"] < STRAIGHT_MIN or a["raise_"] < RAISE_MIN:
                continue
            if target_center is not None and hands.angle_between(a["dir"], np.asarray(target_center) - a["shoulder"]) > DIR_MAX_DEG:
                continue
            best = (True, side, hands.hand_shape(k, side))
            break
        out.append(best)
    return out


def contact_frames(child: np.ndarray, adult: np.ndarray) -> List[bool]:
    out = []
    for c, a in zip(child, adult):
        ok = False
        if np.all(np.isfinite(c[[5, 6, 11, 12]])):
            s = body_scale(c)
            ch = [h for h in (hands.hand_center(c, "sol"), hands.hand_center(c, "sag")) if h is not None]
            ah = [h for h in (hands.hand_center(a, "sol"), hands.hand_center(a, "sag")) if h is not None]
            ok = any(np.linalg.norm(x - y) / s <= CONTACT_DIST for x in ch for y in ah)
        out.append(ok)
    return out


# Erişilebilirlik: jest sırasında ELİN nesneye (kutunun kenarına) uzaklığı / kol uzunluğu. Uzaktaki nesneyi
# işaret eden çocuğun eli nesneden uzak kalır; yakındakine uzanan çocuğun eli nesnenin üstünde/yanındadır.
# (İlk deneme omuz→nesne merkezi mesafesiydi; öne eğilen çocukta blokların üstündeki eli "erişilemez" saydı.)
HAND_GAP_REACHABLE = 0.6


def find_target(child, a, b, side, scene, fps):
    """Jestin doğrultusundaki nesneyi bulur (hedef önceden bilinmez).
    scene: [(t, [kutu, ...])] sahne nesneleri. Doğrultu: omuz → bilek (jest karelerinin medyanı).
    → dict(kutu, aci_deg, mesafe_kol, erisilebilir) ya da None."""
    from common.d09 import nms
    sh, wr, seg = [], [], []
    for i in range(a, b + 1):
        r = hands.arm_reach(child[i], side)
        if r is not None:
            sh.append(r["shoulder"]); wr.append(r["wrist"])
            k = child[i]; s_, e_, w_ = (k[j] for j in hands.ARM[side])
            seg.append(float(np.linalg.norm(e_ - s_) + np.linalg.norm(w_ - e_)))
    if not sh:
        return None
    sh, wr, arm = np.median(sh, axis=0), np.median(wr, axis=0), float(np.median(seg))
    ray = wr - sh
    t0, t1 = a / fps - 0.5, b / fps + 0.5
    boxes = [bx for t, bs in scene if t0 <= t <= t1 for bx in bs]
    if not boxes:
        return None
    keep = nms(boxes, [1.0] * len(boxes))
    best = None
    for j in keep:
        bx = boxes[j]
        c = np.array([(bx[0] + bx[2]) / 2, (bx[1] + bx[3]) / 2])
        gap = float(np.hypot(max(bx[0] - wr[0], 0, wr[0] - bx[2]), max(bx[1] - wr[1], 0, wr[1] - bx[3])))
        gap /= max(arm, 1e-6)
        ang = hands.angle_between(ray, c - sh)
        # Elin değdiği/üstündeki nesne doğrultu açısından bağımsız olarak adaydır (yakındaki nesneye uzanma)
        if (ang <= DIR_MAX_DEG or gap <= HAND_GAP_REACHABLE) and (best is None or (gap, ang) < (best["el_mesafe_kol"], best["aci_deg"])):
            best = dict(kutu=[round(float(v), 1) for v in bx], aci_deg=round(ang, 1), el_mesafe_kol=round(gap, 2),
                        erisilebilir=bool(gap <= HAND_GAP_REACHABLE))
    return best


def _holding(hold, side, t0, t1):
    """[t0, t1] aralığındaki örneklerin herhangi birinde o elde nesne var mı (verme sırasında nesne el
    değiştirdiği için uzanmanın başında tutuyor olması yeterli)."""
    if hold is None or side is None:
        return False
    return any(v for ts, v in hold.get(side, []) if v is not None and t0 <= ts <= t1)


def evaluate_d03(child, adult, fps, looking: Optional[Sequence[Optional[bool]]] = None, target_center=None,
                 window=None, hold: Optional[Dict] = None, scene=None) -> Dict:
    """hold: d05.holding_samples() çıktısı (varsa). Elinde nesne varken yapılan uzanma 'isteme' değil
    verme/göstermedir (D05); elinde nesne varken yetişkin eline temas da teslimdir (el aletleştirme sayılmaz).
    scene: [(t, [kutu])] sahne nesneleri verilirse hedef otomatik bulunur (jestin doğrultusundaki nesne) ve
    kol boyu içindeki (erişilebilir) nesneye uzanma isteme sayılmaz (kart: nesne erişilemez olmalı).
    Not: 2B görüntüde derinlik yok; kameraya göre önde/arkada duran nesnenin uzaklığı yanılabilir."""
    g = gesture_frames(child, target_center if scene is None else None)
    w0, w1 = window or (0.0, len(child) / fps)
    out = dict(gecerlilik="gecerli", jest=None, ilk_jest_s=None, jestler=[], bakis_koordinasyonu=None,
               el_temasi=[], hedef_verildi=target_center is not None, hedef_otomatik=scene is not None,
               elde_nesneyle_uzanma=[], erisilebilir_nesneye_uzanma=[], hedefsiz_uzanma=[], notlar=[])
    for a, b in _runs([x[0] for x in g], fps, MIN_GESTURE_S, GAP_S):
        if not (w0 <= a / fps <= w1):
            continue
        span = dict(baslangic_s=round(a / fps, 3), bitis_s=round(b / fps, 3))
        shapes = [g[i][2] for i in range(a, b + 1) if g[i][2] is not None]
        idx = sum(1 for s in shapes if s == "isaret_parmagi")
        # İşaret parmağı şeklindeki el nesne tutamaz: el çevresi kırpımında görülen nesne elin ARKASINDAKİ hedeftir
        # (104 sn video, 44–48 sn: raftaki ayının önünden işaret eden el "elde ayı" sanılıyordu, 2026-11-29).
        pointing_hand = bool(shapes) and idx / len(shapes) >= POINT_SHAPE_FRAC
        if not pointing_hand and _holding(hold, g[a][1], a / fps - 0.5, (a + b) / 2 / fps):
            out["elde_nesneyle_uzanma"].append(span)
            continue
        target = None
        if scene is not None:
            target = find_target(child, a, b, g[a][1], scene, fps)
            # Hedef bulunamaması jesti geçersiz kılmaz: çocuk her şeyi isteyebilir (yiyecek, bardak, pencere…) ve
            # nesne bulucu hedefi kaçırabilir. Jest sayılır, hedef "belirsiz" işaretlenir (2026-11-30).
            if target is None:
                out["hedefsiz_uzanma"].append(span)
            elif target["erisilebilir"]:
                out["erisilebilir_nesneye_uzanma"].append(dict(span, hedef=target))
                continue
        kind = "isaret_parmagi" if shapes and idx / len(shapes) >= INDEX_FRAC else "tum_el_uzanma"
        look = None
        if looking is not None:
            wl = [v for v in looking[max(0, a - int(fps)): min(len(looking), b + int(2 * fps) + 1)] if v is not None]
            look = (any(wl) if wl else None)
        out["jestler"].append(dict(baslangic_s=round(a / fps, 3), bitis_s=round(b / fps, 3), tur=kind, kol=g[a][1],
                                   isaret_parmagi_kare=idx, sekli_bilinen_kare=len(shapes), yetiskine_bakis=look,
                                   hedef=target,
                                   hedef_durumu=None if scene is None else ("bulundu" if target else "belirsiz")))
    for a, b in _runs(contact_frames(child, adult), fps, CONTACT_MIN_S, GAP_S):
        if not (w0 <= a / fps <= w1):
            continue
        t0, t1 = a / fps - 1.0, (a + b) / 2 / fps
        if _holding(hold, "sol", t0, t1) or _holding(hold, "sag", t0, t1):
            continue  # elde nesne varken temas: nesne alıp verme
        out["el_temasi"].append(dict(baslangic_s=round(a / fps, 3), bitis_s=round(b / fps, 3)))
    if out["elde_nesneyle_uzanma"]:
        out["notlar"].append("Elinde nesne varken yapılan uzanmalar isteme jesti sayılmadı (verme/gösterme, bkz. D05).")
    if out["erisilebilir_nesneye_uzanma"]:
        out["notlar"].append("Kol boyu içindeki (erişilebilir) nesneye uzanmalar isteme jesti sayılmadı (almaya uzanma).")
    if out["hedefsiz_uzanma"]:
        out["notlar"].append("Bazı jestlerin doğrultusunda nesne bulunamadı; jest sayıldı, hedef 'belirsiz' "
                             "(insan incelemesi: neyin istendiği ve erişilemez olup olmadığı).")
    if out["el_temasi"]:
        out["notlar"].append("Çocuğun eli yetişkinin eliyle temas halinde: el aletleştirme (hand-leading) ya da "
                             "yetişkinin fiziksel yönlendirmesi olabilir; yön ayırt edilemiyor, insan incelemesi gerekir.")
    if not out["jestler"]:
        out["jest"] = "jest_yok"
    else:
        kinds = [j["tur"] for j in out["jestler"]]
        out["jest"] = "isaret_parmagi" if "isaret_parmagi" in kinds else "tum_el_uzanma"
        out["ilk_jest_s"] = out["jestler"][0]["baslangic_s"]
        looks = [j["yetiskine_bakis"] for j in out["jestler"] if j["yetiskine_bakis"] is not None]
        out["bakis_koordinasyonu"] = any(looks) if looks else None
    if target_center is None and scene is None:
        out["notlar"].append("Hedef nesne verilmedi/bulunamadı: jestin yönü kontrol edilmedi.")
    out["notlar"].append("Ses/sözcük ('ver', 'araba') kontrolü henüz yok.")
    return out
