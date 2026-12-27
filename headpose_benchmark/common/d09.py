"""
D09 (nesneyi bir kaba yerleştirme) — kutu bölgesine el ziyaretleri ve dışarıdaki blok sayısı.

Girdi:
  - kutu: Grounding DINO "an open wooden box" tespitlerinin medyanı (kutu sabit kabul edilir),
  - bloklar: zamanla örneklenmiş "a small toy block" tespitleri (NMS sonrası),
  - eller: RTMW el merkezleri (çocuk ve yetişkin).
Ziyaret: bir elin merkezi kutu ağzı bölgesinde (kutunun üst yarısı + üstündeki şerit) en az MIN_VISIT_S kalır.
Yerleştirme: ziyaretten önceki ve sonraki PRE_POST_S içinde kutu DIŞINDAKİ blok sayısının medyanı en az 1 azalır.
Elde taşınan blok çoğu zaman bulunamaz; bu yüzden karar "dışarıda kalan blok sayısı"na dayanır.
2026-11-29 (atipik video, 37,6 sn'de konan blok kaçtı): (1) çocuk bloğu kutuya yukarıdan bırakır, eli kenarın
  0,5–0,8 kutu boyu üstünde kalır → çocuğun bölgesi MOUTH_ABOVE_CHILD kadar yukarı uzatıldı (yetişkininki dar kaldı);
  (2) aynı renkte bitişik bloklar tek kutu bulunup sayım yanılır → ikinci kanıt: kutu iç yüzünün ziyaret öncesi/
  sonrası görünüm farkı (kutunun o anki kendi kutusundan kırpılıp aynı boyuta getirilir; blok yokken 2,8–4,6,
  blok konunca 11,2) ≥ INTERIOR_DIFF ise de "blok bıraktı" sayılır.
Yalnız ölçümdür; tipik/atipik sınıflaması yapmaz. Eşikler mühendislik parametresidir.
"""
from typing import Dict, List, Optional, Sequence

import numpy as np

MIN_VISIT_S = 0.25
PRE_POST_S = 1.5
# "Önce" sayımı ziyaretten PRE_GAP_S önce biten PRE_LEN_S'lik aralıktan alınır: çocuk bloğu genellikle eline
# ziyaretten ~1 sn önce alır ve elde taşınan blok bulunamaz (birlestirilmis_9: 53,0'te alındı, 54,25'te kutuda).
PRE_GAP_S = 1.0
PRE_LEN_S = 2.0
# Ağız bölgesi dar tutulur: kutunun arkasında oturan yetişkinin kucağındaki elleri 2B görüntüde kutunun hemen
# üstüne düşüyor (birlestirilmis_9: kutu üstü y=516, anne elleri y≈457–488; çocuğun kutudaki eli y=508–539).
MOUTH_ABOVE = 0.10      # kutu yüksekliğinin bu kadarı kadar kutunun üstü de ağız bölgesi sayılır
MOUTH_DEPTH = 0.60      # kutunun üst kenarından aşağı bu kadarı (içine uzanan el)
MOUTH_ABOVE_CHILD = 0.80  # çocuk bloğu yukarıdan bırakır (yalnız çocuk ziyaretleri)
INTERIOR_DIFF = 7.0     # kutu iç yüzü görünüm farkı (ortalama |Δ|, 0–255) → blok içeride
NMS_IOU = 0.5


def iou(a, b) -> float:
    x1, y1, x2, y2 = max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])
    inter = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    ua = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / ua if ua > 0 else 0.0


def nms(boxes: List[Sequence[float]], scores: List[float], thr: float = NMS_IOU) -> List[int]:
    order = list(np.argsort(scores)[::-1])
    keep = []
    while order:
        i = order.pop(0)
        keep.append(i)
        order = [j for j in order if iou(boxes[i], boxes[j]) < thr and not _contains(boxes[i], boxes[j])]
    return keep


def _contains(a, b) -> bool:
    """b'nin merkezi a'nın içinde ve b, a'dan küçük ya da eşitse (aynı bloğun iç içe kutuları)."""
    cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
    inside = a[0] <= cx <= a[2] and a[1] <= cy <= a[3]
    area = lambda r: (r[2] - r[0]) * (r[3] - r[1])
    return inside and 0.5 <= area(b) / max(area(a), 1e-9) <= 2.0


def mouth_zone(box: Sequence[float], above: float = MOUTH_ABOVE):
    x1, y1, x2, y2 = box
    h = y2 - y1
    return (x1, y1 - above * h, x2, y1 + MOUTH_DEPTH * h)


def in_zone(p, z) -> bool:
    return p is not None and z[0] <= p[0] <= z[2] and z[1] <= p[1] <= z[3]


def blocks_outside(blocks: List[Sequence[float]], box: Sequence[float]) -> int:
    n = 0
    for b in blocks:
        cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
        if not (box[0] <= cx <= box[2] and box[1] <= cy <= box[3]):
            n += 1
    return n


def find_visits(hand_times: Sequence[float], hands: Sequence[Sequence[Optional[Sequence[float]]]], zone) -> List[Dict]:
    """hands[i] = o andaki el merkezleri listesi (sol, sağ). Ardışık bölge-içi örnekleri ziyaret olarak birleştirir."""
    visits, start, last = [], None, None
    for t, hs in zip(hand_times, hands):
        inside = any(in_zone(h, zone) for h in hs)
        if inside:
            if start is None:
                start = t
            last = t
        elif start is not None and t - last > 0.3:
            visits.append(dict(start_s=round(start, 3), end_s=round(last, 3)))
            start = None
    if start is not None:
        visits.append(dict(start_s=round(start, 3), end_s=round(last, 3)))
    return [v for v in visits if v["end_s"] - v["start_s"] >= MIN_VISIT_S]


def _median_count(times, counts, a, b) -> Optional[float]:
    vals = [c for t, c in zip(times, counts) if a <= t <= b and c is not None]
    return float(np.median(vals)) if vals else None


def evaluate_d09(box: Optional[Sequence[float]], det_times: Sequence[float], outside_counts: Sequence[Optional[int]],
                 hand_times: Sequence[float], child_hands, adult_hands, window: Optional[Sequence[float]] = None,
                 interior_change=None) -> Dict:
    """interior_change(t_once, t_sonra) → kutu iç yüzü görünüm farkı (ya da None); verilmezse yalnız sayım kullanılır."""
    out = dict(gecerlilik="gecerli", kutu=None, yerlestirme=None, ilk_yerlestirme_s=None, yerlestirme_sayisi=0,
               cocuk_ziyaretleri=[], yetiskin_ziyaretleri=[], notlar=[])
    if box is None:
        out.update(gecerlilik="kutu_yok")
        out["notlar"].append("Kutu görüntüde bulunamadı.")
        return out
    out["kutu"] = [round(float(v), 1) for v in box]
    zone = mouth_zone(box)
    w0, w1 = (window or (-1e9, 1e9))

    def annotate(visits):
        for v in visits:
            pre = _median_count(det_times, outside_counts, v["start_s"] - PRE_GAP_S - PRE_LEN_S, v["start_s"] - PRE_GAP_S)
            post = _median_count(det_times, outside_counts, v["end_s"], v["end_s"] + PRE_POST_S)
            fark = interior_change(v["start_s"] - PRE_GAP_S, v["end_s"] + PRE_GAP_S) if interior_change else None
            v.update(dis_blok_once=pre, dis_blok_sonra=post, kutu_ici_fark=None if fark is None else round(fark, 2),
                     blok_birakti=bool((pre is not None and post is not None and pre - post >= 1)
                                       or (fark is not None and fark >= INTERIOR_DIFF)))
        return [v for v in visits if w0 <= v["start_s"] <= w1]

    cv = annotate(find_visits(hand_times, child_hands, mouth_zone(box, MOUTH_ABOVE_CHILD)))
    av = annotate(find_visits(hand_times, adult_hands, zone))
    out["cocuk_ziyaretleri"], out["yetiskin_ziyaretleri"] = cv, av
    placed = [v for v in cv if v["blok_birakti"]]
    first_child = placed[0]["start_s"] if placed else None
    demo = [v for v in av if v["blok_birakti"] and (first_child is None or v["start_s"] < first_child)]
    if demo:
        out["gecerlilik"] = "gecersiz"
        out["notlar"].append("Yetişkin, çocuktan önce kutuya blok koymuş görünüyor (model gösterimi olabilir).")
    elif av:
        out["notlar"].append("Yetişkinin eli kutu bölgesine girdi ama blok sayısı değişmedi (kutuyu sunma/düzeltme olabilir).")
    if placed:
        out.update(yerlestirme="kutuya_koydu", ilk_yerlestirme_s=placed[0]["start_s"], yerlestirme_sayisi=len(placed))
    elif cv:
        out["yerlestirme"] = "uzandi_birakmadi"
        out["notlar"].append("Çocuğun eli kutu ağzına girdi ama dışarıdaki blok sayısı azalmadı.")
    else:
        out["yerlestirme"] = "kutuya_yonelmedi"
    out["notlar"].append("Sözel yönerge ('kutuya koy') kontrolü henüz yok (ses).")
    return out
