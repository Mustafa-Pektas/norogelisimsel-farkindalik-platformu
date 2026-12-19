"""
D10 (kalemle kendiliğinden karalama) — kâğıtta yeni iz oluşumu, kimin eliyle oluştuğu, geçerlilik.

Kâğıt: sabit kutu (Grounding DINO "a sheet of white paper."). Kâğıt pikselleri = kutu içinde ilk temiz görüntüde
  kâğıt rengine (medyan) yakın pikseller. Referans = kâğıdın başlangıçtaki hali (örtülü pikseller ilk açık
  görüldükleri anda referansa eklenir).
İz: referanstan renk farkı (Lab ΔE) ≥ INK_DE olan ve o anda el/kol tarafından ÖRTÜLMEYEN kâğıt pikseli. Bir piksel,
  art arda CONFIRM_N açık gözlemde iz görünürse "kalıcı iz" olur (elin gölgesi el çekilince kaybolduğu için elenir).
İz alanı = kalıcı iz pikselleri / kâğıt pikselleri. İlk iz: alan MIN_INK_FRAC'ı geçtiği an.
2026-11-29 (atipik video, boş kâğıtta 0,27 sahte iz): (1) kâğıdın üstünde duran kalemin kendisi (kalın, dolgun renkli
  leke) her karede örtü sayılır — kalem birkaç piksel kıpırdayınca eski/yeni yeri iz sanılıyordu; (2) kâğıt kenarından
  EDGE_FRAC'lık şerit dışlanır — görüntü hafif kayınca kenar halıya taşıyordu; (3) iz sonradan referansa dönerse
  silinir (gölge ve kayma kalıcı ize dönüşmez).
Kimin izi: yeni kalıcı iz piksellerinin oluştuğu aralıkta kâğıdın üstündeki el (çocuk / yetişkin).
Yalnız ölçümdür; tipik/atipik sınıflaması yapmaz. Eşikler mühendislik parametresidir.
"""
from typing import Dict, List, Optional, Sequence, Tuple

import cv2
import numpy as np

INK_DE = 18.0
PAPER_DE = 12.0           # 2026-11-29: 18'de açık gri halı da kâğıt sayılıyordu
CONFIRM_N = 2
MIN_INK_FRAC = 0.002
OCCLUDE_DILATE = 0.25      # kol/el örtü maskesinin kalınlığı (kişi ölçeği cinsinden)
EDGE_FRAC = 0.06           # kâğıt kenarından dışlanan şerit (kutunun kısa kenarı cinsinden)
TOOL_CHROMA = 25.0         # kalem: renkli (Lab kroma) ...
TOOL_MIN_THICK = 0.10      # ... kalın (en küçük dikdörtgenin kısa kenarı ≥ kutu kısa kenarı × bu) ...
TOOL_SOLIDITY = 0.75       # ... ve dolgun leke. Karalama çizgileri ince kalır.
MOUTH_DIST = 0.6           # el merkezi–yüz merkezi (yüz boyu cinsinden): ağza götürme


def to_lab(img_bgr: np.ndarray) -> np.ndarray:
    return cv2.cvtColor(img_bgr.astype(np.uint8), cv2.COLOR_BGR2LAB).astype(np.float32) * [100 / 255, 1, 1] - [0, 128, 128]


def delta_e(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    return np.sqrt(((a - b) ** 2).sum(axis=-1))


PAPER_L_MIN = 70.0         # kâğıt açık renkli (Lab L)
PAPER_C_MAX = 15.0         # ve renksiz (Lab kroma)
PAPER_FRAC_MIN = 0.45      # kutunun en az bu kadarı kâğıt renginde olmalı
DARK_FRAME_L = 15.0        # ortalama L bunun altındaysa kare atlanır (siyah geçiş karesi)


def paper_like(lab: np.ndarray) -> np.ndarray:
    return (lab[..., 0] >= PAPER_L_MIN) & (np.hypot(lab[..., 1], lab[..., 2]) <= PAPER_C_MAX)


def is_paper(roi_bgr: np.ndarray) -> Tuple[bool, float]:
    """Açık sözlüklü bulucu her istem için en benzer nesneyi döndürür ("kâğıt yok" demez; birlestirilmis_9'da ahşap
    kutuyu "kâğıt" buldu). Kutunun gerçekten kâğıt olduğu renkle doğrulanır: açık ve renksiz piksel oranı."""
    frac = float(paper_like(to_lab(roi_bgr)).mean()) if roi_bgr.size else 0.0
    return frac >= PAPER_FRAC_MIN, round(frac, 3)


def occluder_mask(shape, people: Sequence[Optional[np.ndarray]], scale_px: float, offset=(0, 0)) -> np.ndarray:
    """Kol (omuz-dirsek-bilek) ve el (21 nokta) bölgelerini kalın çizgilerle boyar → bool maske (ROI koordinatı)."""
    m = np.zeros(shape[:2], np.uint8)
    th = max(3, int(OCCLUDE_DILATE * scale_px))
    ox, oy = offset
    for k in people:
        if k is None:
            continue
        for chain in ((5, 7, 9), (6, 8, 10)):
            pts = [k[i] for i in chain if np.all(np.isfinite(k[i]))]
            for a, b in zip(pts, pts[1:]):
                cv2.line(m, (int(a[0] - ox), int(a[1] - oy)), (int(b[0] - ox), int(b[1] - oy)), 1, th)
        for base in (91, 112):
            hp = k[base: base + 21]
            hp = hp[np.all(np.isfinite(hp), axis=1)]
            if len(hp) >= 3:
                hull = cv2.convexHull((hp - [ox, oy]).astype(np.int32))
                cv2.fillConvexPoly(m, hull, 1)
                cv2.polylines(m, [hull], True, 1, th)
    return m.astype(bool)


def tool_mask(lab: np.ndarray) -> np.ndarray:
    """Kâğıdın üstündeki kalem gibi kalın, dolgun, renkli lekeler (biraz genişletilmiş) → bool maske."""
    h, w = lab.shape[:2]
    col = ((np.hypot(lab[..., 1], lab[..., 2]) >= TOOL_CHROMA) & ~paper_like(lab)).astype(np.uint8)
    out = np.zeros((h, w), np.uint8)
    n, lab_im, st, _ = cv2.connectedComponentsWithStats(col, connectivity=8)
    for j in range(1, n):
        if st[j, cv2.CC_STAT_AREA] < 20:
            continue
        comp = (lab_im == j).astype(np.uint8)
        cnts, _ = cv2.findContours(comp, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        c = max(cnts, key=cv2.contourArea)
        hull = cv2.contourArea(cv2.convexHull(c))
        solidity = st[j, cv2.CC_STAT_AREA] / max(hull, 1.0)
        thick = min(cv2.minAreaRect(c)[1])
        if solidity >= TOOL_SOLIDITY and thick >= TOOL_MIN_THICK * min(h, w):
            out |= comp
    if out.any():
        d = max(3, int(0.08 * min(h, w)))         # kalemin gölgesi ve kenar yumuşaması
        out = cv2.dilate(out, np.ones((2 * d + 1, 2 * d + 1), np.uint8))
    return out.astype(bool)


class InkTracker:
    """Kâğıt ROI'sinde kalıcı iz birikimini izler."""

    def __init__(self):
        self.ref = None          # Lab referans
        self.paper = None        # kâğıt pikselleri (bool)
        self.known = None        # referansı bilinen pikseller
        self.streak = None       # art arda iz görülme sayısı
        self.ink = None          # kalıcı iz (bool)
        self.history: List[Tuple[float, float]] = []

    def update(self, t: float, roi_bgr: np.ndarray, occluded: np.ndarray) -> Optional[float]:
        lab = to_lab(roi_bgr)
        if float(lab[..., 0].mean()) < DARK_FRAME_L:
            return None  # siyah/karanlık kare (geçiş): referans ve iz için kullanılmaz
        self.tool = tool_mask(lab)
        vis = ~occluded & ~self.tool
        if self.ref is None:
            self.ref = lab.copy()
            pl = vis & paper_like(lab)
            paper_col = np.median(lab[pl].reshape(-1, 3), axis=0) if pl.any() else np.median(lab.reshape(-1, 3), axis=0)
            self.paper_col = paper_col
            self.paper = (delta_e(lab, paper_col) < PAPER_DE) & paper_like(lab)
            self.known = vis & self.paper
            self.paper_vis_ever = self.known.copy()
            self.streak = np.zeros(lab.shape[:2], np.int16)
            self.ink = np.zeros(lab.shape[:2], bool)
            self.initial_ink = float((vis & ~self.paper).sum())  # bilgi amaçlı
            self.history.append((t, 0.0))
            return 0.0
        # Referansı henüz bilinmeyen, şimdi açık ve kâğıt renginde pikseller: referansa ekle
        new_known = vis & ~self.known & (delta_e(lab, self.paper_col) < PAPER_DE)
        self.ref[new_known] = lab[new_known]
        self.known |= new_known
        self.paper |= new_known
        self.paper_vis_ever |= vis & self.paper
        diff = delta_e(lab, self.ref) >= INK_DE
        h, w = lab.shape[:2]
        e = max(1, int(round(EDGE_FRAC * min(h, w))))
        core = np.zeros((h, w), bool); core[e:h - e, e:w - e] = True
        core &= cv2.erode(self.paper.astype(np.uint8), np.ones((2 * e + 1, 2 * e + 1), np.uint8)).astype(bool)
        cand = vis & self.known & core & diff
        self.streak[cand] += 1
        back = vis & self.known & ~diff                 # açık ve referansa dönmüş: gölge/kaymaydı
        self.streak[back] = 0
        self.ink[back] = False
        self.ink |= self.streak >= CONFIRM_N
        frac = float(self.ink.sum()) / max(1, int(self.paper.sum()))
        self.history.append((t, frac))
        return frac


def hand_over_paper(k: Optional[np.ndarray], box) -> bool:
    if k is None:
        return False
    for base in (91, 112):
        hp = k[base: base + 21]
        hp = hp[np.all(np.isfinite(hp), axis=1)]
        if len(hp) >= 5:
            c = hp.mean(axis=0)
            if box[0] <= c[0] <= box[2] and box[1] <= c[1] <= box[3]:
                return True
    return False


def evaluate_d10(history: List[Tuple[float, float]], child_over: Dict[float, bool], adult_over: Dict[float, bool],
                 contact_times: Sequence[Tuple[float, float]] = (), mouthing: Sequence[Tuple[float, float]] = (),
                 initial_marks: bool = False, window: Optional[Tuple[float, float]] = None) -> Dict:
    """history: [(t, iz_alanı)]; *_over: {t: el kâğıdın üstünde mi}; contact_times: çocuk–yetişkin el teması
    aralıkları; mouthing: çocuğun elinin ağzında olduğu aralıklar."""
    w0, w1 = window or (-1e9, 1e9)
    h = [(t, f) for t, f in history if w0 <= t <= w1]
    out = dict(gecerlilik="gecerli", karalama=None, ilk_iz_s=None, iz_alani=round(h[-1][1], 4) if h else None,
               cocuk_iz_artisi=0.0, yetiskin_iz_artisi=0.0, cizim_suresi_s=0.0, agza_goturme=[], notlar=[])
    if initial_marks:
        out["gecerlilik"] = "gecersiz"
        out["notlar"].append("Kâğıt başlangıçta boş değil (önceden çizim/model olabilir).")
    child_gain = adult_gain = 0.0
    first_child = first_adult = None
    active = 0.0
    # İlk iz: o kişinin eli kâğıttayken BİRİKEN iz artışı MIN_INK_FRAC'ı geçtiği an (toplam alanın eşiği geçmesi
    # değil — başlangıçtaki hatalı referans ya da başkasının izi yanıltmasın)
    for (t0, f0), (t1, f1) in zip(h, h[1:]):
        g = f1 - f0
        if g <= 0:
            continue
        c, a = child_over.get(t1, False) or child_over.get(t0, False), adult_over.get(t1, False) or adult_over.get(t0, False)
        if c and not a:
            child_gain += g; active += t1 - t0
        elif a and not c:
            adult_gain += g
        elif c and a:
            child_gain += g / 2; adult_gain += g / 2
        if first_child is None and child_gain >= MIN_INK_FRAC:
            first_child = t1
        if first_adult is None and adult_gain >= MIN_INK_FRAC:
            first_adult = t1
    out.update(cocuk_iz_artisi=round(child_gain, 4), yetiskin_iz_artisi=round(adult_gain, 4), cizim_suresi_s=round(active, 2))
    if first_adult is not None and (first_child is None or first_adult < first_child):
        out["gecerlilik"] = "gecersiz"
        out["notlar"].append("Kâğıttaki ilk iz yetişkinin eli kâğıttayken oluştu (model gösterme olabilir).")
    if first_child is not None:
        tc = [ct for ct in contact_times if ct[0] <= first_child + 2.0 and ct[1] >= first_child - 2.0]
        if tc:
            out["gecerlilik"] = "gecersiz"
            out["notlar"].append("İz oluşurken çocuğun eli yetişkinin eliyle temas halinde (elini tutarak çizdirme olabilir).")
    out["agza_goturme"] = [dict(baslangic_s=a, bitis_s=b) for a, b in mouthing if w0 <= a <= w1]
    if out["agza_goturme"]:
        out["notlar"].append("Çocuğun eli (boyayla) ağzına götürüldü.")
    persistent = bool(h) and h[-1][1] >= MIN_INK_FRAC          # karalama kalıcıdır: pencere sonunda iz duruyor mu
    if first_child is not None and not persistent:
        out["karalama"] = "iz_yok"
        out["notlar"].append("Kâğıtta geçici değişim görüldü ama kalıcı iz kalmadı (gölge/kalem kıpırtısı).")
    elif first_child is not None:
        out.update(karalama="iz_olusturdu", ilk_iz_s=round(first_child, 3))
    elif child_gain > 0:
        out["karalama"] = "cok_az_iz"
    else:
        out["karalama"] = "iz_yok"
    return out
