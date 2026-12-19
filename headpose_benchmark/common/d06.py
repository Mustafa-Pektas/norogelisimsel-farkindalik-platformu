"""
D06 (basit motor taklit: el çırpma) — model sunumu ve çocuğun taklidi.

Kişi başına el aralığı = iki el merkezinin mesafesi / el boyu (RTMW 133 nokta; el merkezi = 21 el noktasının
ortalaması, el boyu = el noktalarının kapsadığı kutunun köşegeni; el noktaları yoksa bilek ve 0,5 × gövde ölçeği).
3 karelik medyanla yumuşatılır.
2026-11-29: ölçek el boyuna, "vücudun önünde" koşulu ellerin omuzlara uzaklığına (kol boyu cinsinden) çevrildi.
Eski omuz genişliği ölçeği ve orta hat kuralı yan profilde gerçek çırpmaları eliyordu (açılma 0,27, orta hat 1,2).
Bir "çırpma": el aralığı OPEN_GAP üstündeyken (açık) CLAP_WINDOW_S içinde CLOSE_GAP altına iner (birleşir).
"Yaklaşma" (kısmi): açık durumdan en az APPROACH_DROP kadar daralır ama birleşme eşiğine inmez.

Akış: yetişkinin ilk çırpma dizisi = model sunumu; sunum bitişinden sonra `window_s` içinde çocuğun çırpması aranır.
Geçersizlik: çocuk sunumdan önce zaten çırpıyorsa; çocuğun çırpması sırasında yetişkinin bileği çocuğun ellerine
çok yakınsa (fiziksel yardım olabilir).
Yalnız ölçümdür; tipik/atipik sınıflaması yapmaz. Eşikler mühendislik parametresidir (D06 videolarıyla ayarlanacak).
"""
from typing import Dict, List, Optional, Sequence

import numpy as np

L_SH, R_SH, L_EL, R_EL, L_WR, R_WR, L_HIP, R_HIP = 5, 6, 7, 8, 9, 10, 11, 12
L_HAND, R_HAND = slice(91, 112), slice(112, 133)

TORSO_FRAC = 0.6
# Ayar (2026-11-29, 104 sn tipik + 56 sn atipik video; yan profil dahil): çırpmada eller kalçanın 0,57–0,86 gövde
# boyu üstünde, omuzlara uzaklık 0,52–0,88 kol boyu; açılma 0,29–2,0, birleşme 0,01–0,18 el boyu.
# Nesneyi uzatma/gösterme: uzaklık 1,04–1,21 kol boyu.
RAISED_MIN = 0.55          # iki el de kalçanın en az 0,55 gövde boyu üstünde (kucak hizası değil)
REACH_MAX = 0.95           # el ortası omuz ortasına en fazla 0,95 kol boyu uzakta (nesne uzatma değil)

OPEN_GAP = 0.33            # el boyu cinsinden
CLOSE_GAP = 0.20
CLAP_WINDOW_S = 0.5
APPROACH_DROP = 0.25
BURST_GAP_S = 1.5          # aynı çırpma dizisinde iki çırpma arasındaki en uzun süre
HELP_DIST = 0.6            # yetişkin bileği–çocuk el merkezi mesafesi (çocuk omuz genişliği cinsinden)


def _hand_center(k: np.ndarray, hand: slice, wrist: int) -> Optional[np.ndarray]:
    pts = k[hand]
    pts = pts[np.all(np.isfinite(pts), axis=1)]
    if len(pts) >= 5:
        return pts.mean(axis=0)
    return k[wrist] if np.all(np.isfinite(k[wrist])) else None


def body_scale(k: np.ndarray) -> float:
    """Yan dönmeden az etkilenen ölçek: max(omuz genişliği, 0,6 × gövde boyu)."""
    sw = float(np.linalg.norm(k[L_SH] - k[R_SH]))
    torso = float(np.linalg.norm((k[L_SH] + k[R_SH]) / 2 - (k[L_HIP] + k[R_HIP]) / 2))
    return max(sw, TORSO_FRAC * torso)


def _hand_size(k: np.ndarray) -> Optional[float]:
    sizes = []
    for h in (L_HAND, R_HAND):
        p = k[h]
        p = p[np.all(np.isfinite(p), axis=1)]
        if len(p) >= 5:
            sizes.append(float(np.linalg.norm(p.max(axis=0) - p.min(axis=0))))
    return float(np.mean(sizes)) if sizes else None


def _arm_len(k: np.ndarray) -> Optional[float]:
    ls = [float(np.linalg.norm(k[e] - k[s]) + np.linalg.norm(k[w] - k[e]))
          for s, e, w in ((L_SH, L_EL, L_WR), (R_SH, R_EL, R_WR)) if np.all(np.isfinite(k[[s, e, w]]))]
    return float(np.mean(ls)) if ls else None


def hand_gap(k: Optional[np.ndarray]) -> float:
    """El aralığı / el boyu; yalnız eller KALKIK (kucak hizasının üstünde) ve vücuda YAKIN (omuzlara kol boyundan
    kısa mesafede) iken tanımlıdır, aksi halde NaN. Böylece kucakta birleşen eller, yerde blokla oynama ve
    karşıdakine nesne uzatma çırpma sayılmaz. Ölçüler kişinin kendi el/kol boyuna göre olduğundan yan profilde de geçerli."""
    if k is None or not np.all(np.isfinite(k[[L_SH, R_SH, L_HIP, R_HIP]])):
        return float("nan")
    s = body_scale(k)
    a, b = _hand_center(k, L_HAND, L_WR), _hand_center(k, R_HAND, R_WR)
    if s < 1e-3 or a is None or b is None:
        return float("nan")
    hip_y = (k[L_HIP][1] + k[R_HIP][1]) / 2
    sh_y = (k[L_SH][1] + k[R_SH][1]) / 2
    torso = max(1e-3, hip_y - sh_y)
    raised = (hip_y - max(a[1], b[1])) / torso >= RAISED_MIN      # her iki el de kucak hizasının üstünde
    arm = _arm_len(k) or 1.3 * s
    reach = float(np.linalg.norm((a + b) / 2 - (k[L_SH] + k[R_SH]) / 2) / max(arm, 1e-3))
    if not (raised and reach <= REACH_MAX):
        return float("nan")
    unit = _hand_size(k) or 0.5 * s
    return float(np.linalg.norm(a - b) / max(unit, 1e-3))


def _smooth(x: np.ndarray, k: int = 3) -> np.ndarray:
    out = x.copy()
    h = k // 2
    for i in range(len(x)):
        w = x[max(0, i - h): i + h + 1]
        w = w[np.isfinite(w)]
        out[i] = np.median(w) if len(w) else np.nan
    return out


def detect_claps(gaps: Sequence[float], fps: float) -> Dict:
    """El aralığı serisinden çırpma (birleşme) anlarını ve kısmi yaklaşmaları bulur."""
    g = _smooth(np.asarray(gaps, dtype=float))
    win = max(1, int(round(CLAP_WINDOW_S * fps)))
    claps, approaches = [], []
    last_open = None
    closed = False
    i = 0
    while i < len(g):
        v = g[i]
        if not np.isfinite(v):
            i += 1
            continue
        if v >= OPEN_GAP:
            last_open, closed = i, False
        elif v <= CLOSE_GAP and not closed and last_open is not None and i - last_open <= win:
            claps.append(round(i / fps, 3))
            closed = True
        i += 1
    # Kısmi yaklaşma: açık durumdan sonra win içinde en az APPROACH_DROP daralıp CLOSE_GAP'e inmeyen hareket
    for i in range(len(g)):
        if np.isfinite(g[i]) and g[i] >= OPEN_GAP:
            seg = g[i: i + win + 1]
            seg = seg[np.isfinite(seg)]
            if len(seg) and g[i] - seg.min() >= APPROACH_DROP and seg.min() > CLOSE_GAP:
                approaches.append(round(i / fps, 3))
    return dict(claps=claps, approaches=approaches, min_gap=None if not np.isfinite(g).any() else round(float(np.nanmin(g)), 3))


def _first_burst(claps: List[float]) -> Optional[List[float]]:
    if not claps:
        return None
    burst = [claps[0]]
    for t in claps[1:]:
        if t - burst[-1] > BURST_GAP_S:
            break
        burst.append(t)
    return burst


def evaluate_d06(adult_gaps, child_gaps, fps: float, help_dist: Optional[Sequence[float]] = None,
                 window_s: float = 10.0) -> Dict:
    a, c = detect_claps(adult_gaps, fps), detect_claps(child_gaps, fps)
    out = dict(gecerlilik="gecerli", model_sunumu=None, taklit=None, cocuk_ilk_cirpma_s=None,
               sunum_sonrasi_gecikme_s=None, cocuk_cirpma_sayisi=0, yetiskin=a, cocuk=c, notlar=[])
    burst = _first_burst(a["claps"])
    if burst is None:
        out.update(gecerlilik="model_yok")
        out["notlar"].append("Yetişkinin el çırpması görüntüde bulunamadı.")
        return out
    m0, m1 = burst[0], burst[-1]
    out["model_sunumu"] = dict(baslangic_s=m0, bitis_s=m1, cirpma_sayisi=len(burst))
    if any(t < m0 - 0.2 for t in _repeated(c["claps"])):
        out["gecerlilik"] = "gecersiz"
        out["notlar"].append("Çocuk model sunumundan önce zaten el çırpıyor.")
    after = [t for t in c["claps"] if m1 < t <= m1 + window_s]
    near = [t for t in after if help_dist is not None and np.isfinite(help_dist[int(round(t * fps))])
            and help_dist[int(round(t * fps))] < HELP_DIST]
    if near:
        out["gecerlilik"] = "gecersiz"
        out["notlar"].append("Çocuğun çırpması sırasında yetişkinin eli çocuğun ellerine çok yakın (fiziksel yardım olabilir).")
    if after:
        out.update(taklit="el_cirpti", cocuk_ilk_cirpma_s=after[0], sunum_sonrasi_gecikme_s=round(after[0] - m1, 3),
                   cocuk_cirpma_sayisi=len(after))
    elif any(m1 < t <= m1 + window_s for t in c["approaches"]):
        out["taklit"] = "kismi_yaklasma"
    else:
        out["taklit"] = "taklit_yok"
    return out


VERBAL_LEAD_S = 3.0        # sözel davet model başlangıcından en fazla bu kadar önce (ya da model sırasında) olmalı


def _repeated(claps: List[float]) -> List[float]:
    """Yalnız en az iki çırpmalık dizilere ait çırpmalar. Sunumdan önceki "çocuk zaten çırpıyor" kontrolü bunu kullanır:
    nesneyi iki eliyle tutarken bir el nesnenin arkasında kalınca tek bir sahte birleşme çıkabiliyor (104 sn video, 64,8 sn)."""
    return [t for b in _bursts(claps) if len(b) >= 2 for t in b]


def _bursts(claps: List[float]) -> List[List[float]]:
    out: List[List[float]] = []
    for t in claps:
        if out and t - out[-1][-1] <= BURST_GAP_S:
            out[-1].append(t)
        else:
            out.append([t])
    return out


def evaluate_d06_trials(adult_gaps, child_gaps, fps: float, help_dist: Optional[Sequence[float]] = None,
                        window_s: float = 10.0, verbal_times: Optional[Sequence[float]] = None) -> Dict:
    """Çoklu deneme: yetişkinin her çırpma dizisi ayrı model sunumu. Pencere = sunum bitişinden bir sonraki sunumun
    başlangıcına kadar (en fazla window_s). Kart: "Sözel davet kullanılırsa ayrı koşul olarak kaydedilir" →
    sunumdan önceki VERBAL_LEAD_S içinde (ya da sunum sırasında) sözel davet varsa koşul 'sozel_destekli'."""
    a, c = detect_claps(adult_gaps, fps), detect_claps(child_gaps, fps)
    bursts = _bursts(a["claps"])
    trials = []
    for k, b in enumerate(bursts):
        m0, m1 = b[0], b[-1]
        end = min(m1 + window_s, bursts[k + 1][0] if k + 1 < len(bursts) else float("inf"))
        prev_end = trials[-1]["pencere_s"][1] if trials else 0.0
        verbal = [v for v in (verbal_times or []) if m0 - VERBAL_LEAD_S <= v <= m1]
        tr = dict(deneme=k + 1, model_baslangic_s=m0, model_bitis_s=m1, cirpma_sayisi=len(b),
                  kosul="sozel_destekli" if verbal else "sessiz_model", sozel_davet_s=verbal[0] if verbal else None,
                  pencere_s=[m1, round(end, 3)], gecerlilik="gecerli", taklit=None, cocuk_ilk_cirpma_s=None,
                  gecikme_s=None, cocuk_cirpma_sayisi=0, notlar=[])
        if any(prev_end < t < m0 - 0.2 for t in _repeated(c["claps"])):
            tr["gecerlilik"] = "gecersiz"
            tr["notlar"].append("Çocuk bu model sunumundan önce zaten el çırpıyor.")
        after = [t for t in c["claps"] if m1 < t <= end]
        if any(help_dist is not None and np.isfinite(help_dist[min(len(help_dist) - 1, int(round(t * fps)))])
               and help_dist[min(len(help_dist) - 1, int(round(t * fps)))] < HELP_DIST for t in after):
            tr["gecerlilik"] = "gecersiz"
            tr["notlar"].append("Çocuğun çırpması sırasında yetişkinin eli çocuğun ellerine çok yakın (fiziksel yardım olabilir).")
        if after:
            tr.update(taklit="el_cirpti", cocuk_ilk_cirpma_s=after[0], gecikme_s=round(after[0] - m1, 3),
                      cocuk_cirpma_sayisi=len(after))
        elif any(m1 < t <= end for t in c["approaches"]):
            tr["taklit"] = "kismi_yaklasma"
        else:
            tr["taklit"] = "taklit_yok"
        if end - m1 < window_s and k + 1 < len(bursts):
            tr["notlar"].append(f"Pencere bir sonraki model sunumuyla {end - m1:.1f} sn'de kesildi (kart penceresi {window_s:.0f} sn).")
        trials.append(tr)
    return dict(denemeler=trials, deneme_sayisi=len(trials),
                taklit_edilen_deneme=sum(1 for t in trials if t["taklit"] == "el_cirpti"), yetiskin=a, cocuk=c)


def adult_to_child_hands(adult: Optional[np.ndarray], child: Optional[np.ndarray]) -> float:
    """Yetişkinin en yakın bileği ile çocuğun el merkezleri arasındaki en küçük mesafe / çocuk omuz genişliği."""
    if adult is None or child is None or not np.all(np.isfinite(child[[L_SH, R_SH]])):
        return float("nan")
    sw = float(np.linalg.norm(child[L_SH] - child[R_SH]))
    hands = [h for h in (_hand_center(child, L_HAND, L_WR), _hand_center(child, R_HAND, R_WR)) if h is not None]
    wrists = [adult[w] for w in (L_WR, R_WR) if np.all(np.isfinite(adult[w]))]
    if sw < 1e-3 or not hands or not wrists:
        return float("nan")
    return float(min(np.linalg.norm(w - h) for w in wrists for h in hands) / sw)
