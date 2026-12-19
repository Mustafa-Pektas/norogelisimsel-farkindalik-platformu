"""
D07 (gülümsemeye karşılık verme) — gülümseme puanı ve olaylar.

Gülümseme puanı: MediaPipe Face Landmarker ifade katsayıları (mouthSmileLeft + mouthSmileRight) / 2, 0–1.
Yüz kırpması RTMW yüz noktalarından (COCO-WholeBody 23–90) alınır.
Olay: puan SMILE_ON üstüne çıkıp en az MIN_HOLD_S kalırsa "gülümseme"; başlangıç = eşiği geçmeden önce puanın
taban + %20 yükselmeye başladığı an.
Akış: yetişkinin ilk gülümseme başlangıcı = uyaran; çocukta bundan sonra `window_s` içinde başlayan ilk gülümseme.
Geçersizlik: çocuk uyarandan hemen önce (0,5 sn) zaten gülümsüyorsa. Yalnız ölçümdür; sınıflama yapmaz.
"""
from typing import Dict, List, Optional, Sequence

import numpy as np

FACE = slice(23, 91)
SMILE_ON = 0.45
SMILE_SOFT = 0.25          # Rapor-8: hafif/sınırda gülümsemeyi kesin 'gulumsemedi' yapmamak için alt eşik
SMILE_OFF = 0.25
MIN_HOLD_S = 0.25
RISE_FRAC = 0.20
PRE_S = 0.5
MIN_VISIBLE = 0.5          # yanıt penceresinde çocuk yüzünün ölçülebildiği karelerin en küçük oranı
GAP_CHECK_S = 0.3          # gülümseme başlangıcından önce bu sürede yüz çoğunlukla ölçülemediyse başlangıç üst sınırdır


def face_box(k: Optional[np.ndarray], margin: float = 0.35):
    """RTMW yüz noktalarından kare kırpma kutusu (x1, y1, x2, y2) ya da None."""
    if k is None:
        return None
    pts = k[FACE]
    pts = pts[np.all(np.isfinite(pts), axis=1)]
    if len(pts) < 20:
        return None
    x1, y1 = pts.min(axis=0)
    x2, y2 = pts.max(axis=0)
    side = max(x2 - x1, y2 - y1) * (1 + 2 * margin)
    cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
    return [cx - side / 2, cy - side / 2, cx + side / 2, cy + side / 2]


# Yedek gülümseme puanı (2026-11-29): Face Landmarker yarı/tam profil yüzü bulamıyor (atipik videoda annenin geniş
# gülümsemesi 25,5–28 sn boyunca ölçülemedi). RTMW 68 yüz noktası profilde de üretilir; ağız köşelerinin iç dudak
# ortasına göre kalkışı ve ağız genişliği, kişinin kendi videodaki medyanına (nötr) göre puanlanır:
# anne nötr kalkış 0,007–0,029 / genişlik 0,22–0,25; gülümseme 0,041–0,062 / 0,27–0,28 (yüz boyu cinsinden).
GEO_LIFT_SPAN = 0.035      # medyanın bu kadar üstündeki kalkış → puanın yarısı
GEO_WIDTH_SPAN = 0.15      # medyanın %15 üstündeki genişlik → puanın yarısı


def mouth_geom(k: Optional[np.ndarray]):
    """→ (köşe kalkışı, ağız genişliği) yüz boyu cinsinden; ölçülemezse (nan, nan)."""
    if k is None:
        return float("nan"), float("nan")
    f = k[FACE]
    idx = [48, 54, 62, 66, 27, 8]
    if not np.all(np.isfinite(f[idx])):
        return float("nan"), float("nan")
    face_h = float(np.linalg.norm(f[27] - f[8]))
    if face_h < 1e-3:
        return float("nan"), float("nan")
    mid_y = (f[62][1] + f[66][1]) / 2
    return float((mid_y - (f[48][1] + f[54][1]) / 2) / face_h), float(np.linalg.norm(f[48] - f[54]) / face_h)


def geometry_scores(lifts: Sequence[float], widths: Sequence[float]) -> List[float]:
    l, w = np.asarray(lifts, dtype=float), np.asarray(widths, dtype=float)
    if not np.isfinite(l).any():
        return [float("nan")] * len(l)
    bl, bw = float(np.nanmedian(l)), float(np.nanmedian(w))
    s = 0.5 * (l - bl) / GEO_LIFT_SPAN + 0.5 * (w / max(bw, 1e-3) - 1.0) / GEO_WIDTH_SPAN
    return [float(v) if np.isfinite(v) else float("nan") for v in np.clip(s, 0.0, 1.0)]


def merge_smile(primary: Sequence[float], backup: Sequence[float]) -> List[float]:
    """Face Landmarker puanı varsa o, yoksa geometri yedeği."""
    return [p if np.isfinite(p) else b for p, b in zip(primary, backup)]


def _smooth(x, k=5):
    x = np.asarray(x, dtype=float)
    out = np.full_like(x, np.nan)
    h = k // 2
    for i in range(len(x)):
        w = x[max(0, i - h): i + h + 1]
        w = w[np.isfinite(w)]
        if len(w):
            out[i] = np.median(w)
    return out


def smile_onsets(scores: Sequence[float], fps: float):
    """Gülümseme olaylarının listesi: dict(onset_s, cross_s, end_s, peak)."""
    s = _smooth(scores)
    hold = max(1, int(round(MIN_HOLD_S * fps)))
    events, i, n = [], 0, len(s)
    armed = True  # önceki gülümseme bittikten (SMILE_OFF altına indikten) sonra yeni olay aranır
    while i < n:
        v = s[i]
        if np.isfinite(v) and v < SMILE_OFF:
            armed = True
        if armed and np.isfinite(v) and v >= SMILE_ON:
            seg = s[i: i + hold]
            if np.all(np.isfinite(seg)) and np.all(seg >= SMILE_ON) and len(seg) == hold:
                # başlangıç: geriye doğru, puanın yükselmeye başladığı an
                j0 = max(0, i - int(1.5 * fps))
                pre = s[j0:i]
                base = float(np.nanmin(pre)) if np.isfinite(pre).any() else float(v)
                k = i
                while k > j0 and np.isfinite(s[k - 1]) and s[k - 1] > base + RISE_FRAC * (v - base) and s[k - 1] <= s[k] + 0.02:
                    k -= 1
                e = i
                while e < n and (not np.isfinite(s[e]) or s[e] >= SMILE_OFF):
                    e += 1
                events.append(dict(onset_s=round(k / fps, 3), cross_s=round(i / fps, 3),
                                   end_s=None if e >= n else round(e / fps, 3),
                                   peak=round(float(np.nanmax(s[i:e])) if e > i else float(v), 3)))
                armed = False
                i = e
                continue
        i += 1
    return events


LOOK_MIN_DEG = 20.0        # çocuğun başı yetişkinin bulunduğu tarafa en az bu kadar dönükse "bakıyor"
LOOK_FRAC = 0.5            # (eski tek eşik; looking_at_adult yardımcıları için korunur)
LOOK_HI = 0.70             # uyaran anında (±0,25 sn) "bakıyor" karelerinin oranı ≥ bu → bakıyor
LOOK_LO = 0.10             # ≤ bu → bakmıyor (geçersiz); arası → incelenmeli


PITCH_MIN_DEG = -25.0      # baş bundan daha aşağı eğikse (nesneye/yere bakış) yetişkine bakmıyor sayılır


def looking_at_adult(yaws: Sequence[Optional[float]], adult_side: Sequence[Optional[int]], yaw_sign_image_right: int,
                     pitches: Optional[Sequence[Optional[float]]] = None):
    """Kare başına: çocuk başı yetişkinin tarafına ≥ LOOK_MIN_DEG dönük VE aşağı eğik değil mi (None = bilinmiyor).
    Yalnız baş yönüdür; göz yönü dikkate alınmaz (gözle bakış için L2CS benzeri model gerekir).
    Ayar (2026-11-22, birlestirilmis_9 8–15 s): bloklara bakarken pitch -52…-64°, anneye bakarken ~0°;
    bloklar çocukla yetişkinin arasında olduğu için yalnız yaw ikisini ayıramıyordu. |pitch| > 90 (profilde açı
    takla atması) bilinmiyor sayılır."""
    out = []
    pitches = pitches if pitches is not None else [0.0] * len(yaws)
    for y, s, p in zip(yaws, adult_side, pitches):
        if y is None or s is None or p is None or not np.isfinite(y) or not np.isfinite(p) or abs(p) > 90:
            out.append(None)
        else:
            out.append(bool(yaw_sign_image_right * s * y >= LOOK_MIN_DEG and p >= PITCH_MIN_DEG))
    return out


def evaluate_d07(adult_scores, child_scores, fps: float, window_s: float = 10.0,
                 looking: Optional[Sequence[Optional[bool]]] = None) -> Dict:
    a, c = smile_onsets(adult_scores, fps), smile_onsets(child_scores, fps)
    out = dict(gecerlilik="gecerli", uyaran=None, karsilik=None, cocuk_gulumseme_s=None, tepki_gecikmesi_s=None,
               uyaranda_bakiyor=None, ilk_bakis_s=None, bakistan_gulumsemeye_s=None,
               yetiskin_olaylari=a, cocuk_olaylari=c, notlar=[])
    if not a:
        out["gecerlilik"] = "uyaran_yok"
        out["notlar"].append("Yetişkinin gülümsemesi bulunamadı.")
        return out
    t0 = a[0]["onset_s"]
    out["uyaran"] = a[0]
    cs = _smooth(child_scores)
    i0, i1 = max(0, int((t0 - PRE_S) * fps)), int(t0 * fps)
    pre = cs[i0:i1 + 1]
    if np.isfinite(pre).any() and np.nanmax(pre) >= SMILE_ON:
        out["gecerlilik"] = "gecersiz"
        out["notlar"].append("Çocuk yetişkin gülümsemeden önce zaten gülümsüyor.")
    elif not np.isfinite(pre).any():
        out["notlar"].append("Uyarandan hemen önce çocuğun yüzü ölçülemedi (başlangıç nötr mü bilinmiyor).")
    resp = [e for e in c if t0 < e["onset_s"] <= t0 + window_s]
    raw = np.asarray(child_scores, dtype=float)
    w0, w1 = int(t0 * fps), min(len(raw), int((t0 + window_s) * fps))
    visible = float(np.isfinite(raw[w0:w1]).mean()) if w1 > w0 else 0.0
    out["cocuk_yuz_gorunurluk"] = round(visible, 2)
    win_smooth = cs[w0:w1]
    peak_child = float(np.nanmax(win_smooth)) if (w1 > w0 and np.isfinite(win_smooth).any()) else None
    out["cocuk_tepe_gulumseme"] = None if peak_child is None else round(peak_child, 3)

    # Hafif/sınırda gülümseme süresi (SMILE_SOFT <= s < SMILE_ON): belirsizlikte zorunlu 'gulumsemedi' verme
    soft_hold = max(1, int(round(MIN_HOLD_S * fps)))
    has_soft_smile = False
    if w1 > w0 and not resp:
        run = 0
        for val in win_smooth:
            if np.isfinite(val) and SMILE_SOFT <= val < SMILE_ON:
                run += 1
                if run >= soft_hold:
                    has_soft_smile = True
                    break
            else:
                run = 0

    if resp:
        out.update(karsilik="gulumsedi", cocuk_gulumseme_s=resp[0]["onset_s"],
                   tepki_gecikmesi_s=round(resp[0]["onset_s"] - t0, 3), baslangic_ust_sinir=False)
        # Gülümseme, yüzün görünmediği bir aralığın hemen ardından ilk kez görülüyorsa başlangıç kaçırılmış olabilir
        k = int(round(resp[0]["onset_s"] * fps))
        gap = raw[max(0, k - int(GAP_CHECK_S * fps)): k]
        if len(gap) and np.isnan(gap).mean() >= 0.5:
            out["baslangic_ust_sinir"] = True
            out["notlar"].append("Çocuğun yüzü gülümsemeden hemen önce görünmüyordu (profil/kadraj dışı); gerçek "
                                 "başlangıç daha erken olabilir, gecikme üst sınırdır.")
    elif visible < MIN_VISIBLE:
        out["karsilik"] = "olculemedi"
        out["notlar"].append(f"Pencerede çocuğun yüzü karelerin yalnız %{visible * 100:.0f}'inde ölçülebildi; "
                             "gülümseme olup olmadığı bilinemez (kart: her iki yüz net görünmeli).")
    elif has_soft_smile:
        out["karsilik"] = "belirsiz"
        out["notlar"].append(
            f"Pencerede hafif/sınırda gülümseme ifadesi ölçüldü (tepe {peak_child:.2f} < {SMILE_ON}); "
            "kesin karar yerine insan incelemesi gerekir."
        )
    else:
        out["karsilik"] = "gulumsemedi"
    if looking is not None:
        w = [v for v in looking[max(0, int((t0 - 0.25) * fps)): int((t0 + 0.25) * fps) + 1] if v is not None]
        if not w:
            out["notlar"].append("Uyaran anında çocuğun bakışı ölçülemedi (yetişkine bakıp bakmadığı bilinmiyor).")
        else:
            # Üç sınıflı karar (ChildPlay'de ölçüldü: otomatik kararlar %96,6 doğru, ~%10 incelemeye düşer)
            f = float(np.mean(w))
            out["uyaranda_bakis_orani"] = round(f, 2)
            if f >= LOOK_HI:
                out["uyaranda_bakiyor"] = True
            elif f <= LOOK_LO:
                out["uyaranda_bakiyor"] = False
                out["gecerlilik"] = "gecersiz"
                out["notlar"].append("Yetişkin gülümsemeye başladığında çocuk yetişkine bakmıyor.")
            else:
                if out["gecerlilik"] == "gecerli":
                    out["gecerlilik"] = "incelenmeli"
                out["notlar"].append(f"Uyaran anında çocuğun yetişkine bakışı belirsiz (karelerin %{100 * f:.0f}'i); "
                                     "insan incelemesi gerekir.")
        # Bilgi: çocuğun gülümseyen yetişkine ilk baktığı an ve oradan gülümsemesine kadar geçen süre
        k0 = int(t0 * fps)
        first = next((i for i in range(k0, min(len(looking), k0 + int(window_s * fps))) if looking[i]), None)
        if first is not None:
            out["ilk_bakis_s"] = round(first / fps, 3)
            if out["cocuk_gulumseme_s"] is not None and out["cocuk_gulumseme_s"] >= out["ilk_bakis_s"]:
                out["bakistan_gulumsemeye_s"] = round(out["cocuk_gulumseme_s"] - out["ilk_bakis_s"], 3)
    return out
