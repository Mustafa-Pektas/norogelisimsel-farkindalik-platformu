"""
D02 (yetişkinin işaret ettiği hedefe yönelme) — tetik ve yönelim ölçümü.

Tetik: yetişkinin işaret kolu (RTMW 133 nokta, COCO-WholeBody sırası). Bir kol "işaret ediyor" sayılır:
  - dirsek düz: omuz-dirsek-bilek açısı >= ELBOW_MIN_DEG,
  - kol kalkık: bileğin omuzdan aşağı düşüşü <= RAISE_MAX_DROP_ARM × kol boyu (kol boyu = omuz→dirsek + dirsek→bilek).
Ölçek kişinin kendi kol boyudur (2026-11-29): eski "omuz→bilek / gövde boyu ≥ 1,15" koşulu yan profilde gövde uzun,
kol kısa göründüğü için gerçek işaretleri kaçırıyor (0,88–0,94), nesneyi almak için öne uzanan kolu ise işaret sayıyordu.
Tetik zamanı = kolun tam uzandığı ilk an (kullanıcı kararı, 2026-11-22); kolun kalkmaya başladığı an ayrıca kaydedilir.
Yön = dirsek→işaret parmağı ucu vektörünün görüntüdeki yatay yönü.

Yönelim: çocuğun baş dönüşü d01_kinematics ile (tetik = "çağrı" kabul edilerek) bulunur; dönüşün işaret edilen
tarafa olup olmadığı yaw değişiminin işaretiyle kontrol edilir.
Bu modül yalnız ölçüm yapar; tipik/atipik sınıflaması yapmaz. Eşikler mühendislik parametresidir.
"""
from typing import Dict, List, Optional, Sequence  # noqa: F401

import numpy as np

# COCO-WholeBody indeksleri
L_SH, R_SH, L_EL, R_EL, L_WR, R_WR, L_HIP, R_HIP = 5, 6, 7, 8, 9, 10, 11, 12
L_INDEX_TIP, R_INDEX_TIP = 99, 120

ELBOW_MIN_DEG = 150.0
RAISE_MAX_DROP_ARM = 0.25   # işarette bilek omuz hizasında/üstünde (ölçülen −0,14…0,13); öne uzanıp alma 0,36–0,44; dinlenme 0,7–0,9
RAISED_FOR_EXT = 0.5        # kalkma başlangıcını bulmak için uzanma sinyali bu düşüşün altında sayılır
ONSET_RISE_FRAC = 0.10      # kol kalkma başlangıcı: taban + %10 yükselme
MIN_TURN_DEG = 15.0         # işaret tarafına yönelme için en küçük yaw değişimi
ALREADY_TOWARD_DEG = 30.0   # tetikten önce çocuk zaten o tarafa bu kadar dönükse deneme şüpheli
# PoseResult.yaw işaretinin görüntüdeki yönü: +yaw → görüntüde SAĞA bakış ise +1, SOLA ise -1.
# 20261024220131'de çocuk görüntüde sağa dönüyor ve yaw -21° → -78° (azalıyor) → görüntüde sağ = -yaw.
YAW_SIGN_IMAGE_RIGHT = -1


def _angle(a, b, c) -> float:
    v1, v2 = a - b, c - b
    den = np.linalg.norm(v1) * np.linalg.norm(v2)
    if den < 1e-9:
        return float("nan")
    return float(np.degrees(np.arccos(np.clip(v1 @ v2 / den, -1.0, 1.0))))


def arm_signal(kps: Optional[np.ndarray]) -> Dict:
    """Tek karedeki yetişkin iskeleti (133x2) → en çok işaret eden kolun ölçüleri."""
    out = dict(pointing=False, ext=float("nan"), elbow=float("nan"), drop=float("nan"), dir_x=float("nan"), arm=None)
    if kps is None:
        return out
    best = None
    for name, sh, el, wr, tip in (("sol", L_SH, L_EL, L_WR, L_INDEX_TIP), ("sag", R_SH, R_EL, R_WR, R_INDEX_TIP)):
        if not np.all(np.isfinite(kps[[sh, el, wr]])):
            continue
        arm_len = float(np.linalg.norm(kps[el] - kps[sh]) + np.linalg.norm(kps[wr] - kps[el]))
        if arm_len < 1e-3:
            continue
        ext = float(np.linalg.norm(kps[wr] - kps[sh]) / arm_len)          # 1 = tam düz kol (ölçekten bağımsız)
        drop = float((kps[wr][1] - kps[sh][1]) / arm_len)
        elbow = _angle(kps[sh], kps[el], kps[wr])
        raised_ext = ext if drop < RAISED_FOR_EXT else 0.0
        tp = kps[tip] if np.all(np.isfinite(kps[tip])) else kps[wr]
        d = tp - kps[el]
        cand = dict(pointing=bool(drop <= RAISE_MAX_DROP_ARM and elbow >= ELBOW_MIN_DEG), ext=raised_ext, elbow=elbow,
                    drop=drop, dir_x=float(d[0] / (np.linalg.norm(d) + 1e-9)), arm=name)
        if best is None or (cand["pointing"], cand["ext"]) > (best["pointing"], best["ext"]):
            best = cand
    return best or out


def detect_pointing(signals: Sequence[Dict], fps: float) -> Dict:
    """Kare kare kol ölçülerinden ilk işaret olayını bulur."""
    n = len(signals)
    on = [i for i, s in enumerate(signals) if s["pointing"]]
    if not on:
        return dict(status="tetik_yok", trigger_s=None)
    k0 = on[0]
    # İlk kesintisiz işaret bloğunun sonu (en fazla 0,25 sn boşluk tolere edilir)
    gap = max(1, int(round(0.25 * fps)))
    k_end = k0
    for i in on[1:]:
        if i - k_end > gap:
            break
        k_end = i
    ext = np.array([s["ext"] for s in signals], dtype=float)
    ext = np.where(np.isfinite(ext), ext, 0.0)
    base = float(np.median(ext[:k0])) if k0 > 0 else float(ext[0])
    k1 = k0
    while k1 > 0 and ext[k1 - 1] > base + ONSET_RISE_FRAC * (ext[k0] - base) and ext[k1 - 1] <= ext[k1] + 0.02:
        k1 -= 1
    dirs = np.array([signals[i]["dir_x"] for i in range(k0, k_end + 1)], dtype=float)
    dir_x = float(np.nanmedian(dirs)) if np.isfinite(dirs).any() else float("nan")
    status = "gecersiz_isaret_videonun_basinda" if k0 == 0 else "tetik_bulundu"
    return dict(status=status, trigger_s=round(k0 / fps, 3), arm_raise_s=round(k1 / fps, 3),
                point_end_s=round(k_end / fps, 3), side=("sag" if dir_x > 0 else "sol") if np.isfinite(dir_x) else None,
                dir_x=round(dir_x, 3) if np.isfinite(dir_x) else None, arm=signals[k0]["arm"], frames=n)


TARGET_DEG = 30.0          # bakış noktası, parmak ucundan işaret doğrultusunda bu açı içinde ve ötesindeyse "hedef"
FINGER_R = 0.8             # parmak ucuna (yetişkin baş kutusu yüksekliği × bu) yakınsa "parmak"
MIN_RUN = 2                # olay için art arda en az bu kadar örnek (~0,25 sn @ 8 Hz)


def classify_child_gaze(p, adult_k: np.ndarray, arm: str, adult_hb) -> Optional[str]:
    """Çocuğun bakış noktası → 'yetiskin' | 'parmak' | 'hedef' | 'diger' (None = ölçülemedi)."""
    if p is None or not np.all(np.isfinite(p)) or adult_k is None:
        return None
    from common.gaze_track import in_box
    if in_box(p, adult_hb):
        return "yetiskin"
    el, tip = (adult_k[L_EL], adult_k[L_INDEX_TIP]) if arm == "sol" else (adult_k[R_EL], adult_k[R_INDEX_TIP])
    if not (np.all(np.isfinite(el)) and np.all(np.isfinite(tip))):
        return "diger"
    hh = (adult_hb[3] - adult_hb[1]) if adult_hb is not None and np.all(np.isfinite(adult_hb)) else 60.0
    v = np.asarray(p, float) - tip
    if np.linalg.norm(v) <= FINGER_R * hh:
        return "parmak"
    d = tip - el
    cosang = float(v @ d / (np.linalg.norm(v) * np.linalg.norm(d) + 1e-9))
    return "hedef" if np.degrees(np.arccos(np.clip(cosang, -1, 1))) <= TARGET_DEG else "diger"


def gaze_targets(track: Dict, adult: np.ndarray, fps: float, trigger: Dict, window_s: float = 4.0) -> Dict:
    """İşaretten sonra çocuğun bakışının nereye düştüğü (PaGE): hedefe ilk bakış, parmağa takılma, 3 noktalı döngü
    (hedef → yetişkin; 24–36 ay ölçütü). Yalnız ölçümdür."""
    out = dict(hedefe_ilk_bakis_s=None, hedefe_bakis_gecikmesi_s=None, oranlar=None, yalniz_parmaga_bakti=None,
               hedeften_yetiskine_dondu=None, sira=[])
    if trigger.get("trigger_s") is None:
        return out
    t0 = trigger["trigger_s"]; arm = trigger.get("arm") or "sag"
    seq = []
    for j, f in enumerate(track["frames"]):
        t = f / fps
        if not (t0 <= t <= t0 + window_s) or f >= len(adult):
            continue
        p, io = track["child_pt"][j], track["child_io"][j]
        c = None if not np.all(np.isfinite(p)) else ("disari" if io < 0.5 else classify_child_gaze(p, adult[f], arm, track["adult_hb"][j]))
        seq.append((round(t, 3), c))
    known = [c for _, c in seq if c is not None]
    if not known:
        return out
    out["oranlar"] = {k: round(known.count(k) / len(known), 2) for k in ("hedef", "parmak", "yetiskin", "diger", "disari")}
    # Olaylar: art arda MIN_RUN örnek
    runs, cur, start = [], None, None
    for t, c in seq + [(None, None)]:
        if c != cur:
            if cur is not None and start is not None:
                runs.append((cur, start[0], start[1]))
            cur, start = c, ((t, 1) if c is not None else None)
        elif start is not None:
            start = (start[0], start[1] + 1)
    events = [(c, t) for c, t, k in runs if k >= MIN_RUN]
    out["sira"] = [f"{c}@{t:.2f}" for c, t in events]
    tgt = [t for c, t in events if c == "hedef"]
    if tgt:
        out["hedefe_ilk_bakis_s"] = tgt[0]
        out["hedefe_bakis_gecikmesi_s"] = round(tgt[0] - t0, 3)
        out["hedeften_yetiskine_dondu"] = any(c == "yetiskin" and t > tgt[0] for c, t in events)
    out["yalniz_parmaga_bakti"] = bool(any(c == "parmak" for c, _ in events) and not tgt)
    return out


def _yaw_at(yaws: Sequence[Optional[float]], times: Sequence[float], t0: float, t1: float) -> Optional[float]:
    vals = [y for y, t in zip(yaws, times) if y is not None and t0 <= t <= t1]
    return float(np.median(vals)) if vals else None


SUSTAIN_S = 0.5            # geç dönüş: işaret yönündeki sapma en az bu kadar sürmeli


def _sustained_turn(yaws, times, base, side, t0, t1):
    """[t0, t1] içinde işaret yönüne ≥ MIN_TURN_DEG sapmanın SUSTAIN_S boyunca sürdüğü ilk an → (an, sapma) ya da None."""
    run_start, vals = None, []
    for y, tt in zip(yaws, times):
        if tt < t0 or tt > t1 or y is None:
            continue
        d = YAW_SIGN_IMAGE_RIGHT * side * (y - base)
        if d >= MIN_TURN_DEG:
            if run_start is None:
                run_start, vals = tt, []
            vals.append(d)
            if tt - run_start >= SUSTAIN_S:
                return run_start, float(np.median(vals))
        else:
            run_start = None
    return None


def evaluate_d02_response(trigger: Dict, yaws: Sequence[Optional[float]], times: Sequence[float],
                          d01_events: Dict, window_s: float = 10.0) -> Dict:
    """Tetik + çocuğun yaw serisi + d01 olayları (tetik çağrı kabul edilerek) → yönelim ölçümü."""
    out = dict(gecerlilik="gecerli", yonelim=None, tepki_gecikmesi_s=None, yaw_degisimi_deg=None,
               taban_yaw_deg=None, notlar=[])
    if trigger.get("status") == "tetik_yok":
        out.update(gecerlilik="tetik_yok")
        return out
    if trigger["status"] == "gecersiz_isaret_videonun_basinda":
        out.update(gecerlilik="gecersiz")
        out["notlar"].append("İşaret videonun başında zaten sürüyor; işaret öncesi taban yok.")
    t = trigger["trigger_s"]
    side = +1 if trigger.get("side") == "sag" else -1
    base = _yaw_at(yaws, times, max(0.0, t - 0.5), t)
    out["taban_yaw_deg"] = None if base is None else round(base, 1)
    if base is not None and YAW_SIGN_IMAGE_RIGHT * side * base >= ALREADY_TOWARD_DEG:
        out["gecerlilik"] = "gecersiz"
        out["notlar"].append("Çocuk işaretten önce zaten işaret edilen tarafa dönük.")
    onset, stop = d01_events.get("bakti_s"), d01_events.get("durdu_s")
    if base is None:
        out["yonelim"] = "olculemedi"
        return out
    if onset is None or onset > t + window_s:
        out["yonelim"] = "donmedi"
        return out
    # Dönüş sonu yaw'ı: durduysa durma anı; durma gözlenemediyse dönüş başlangıcından 0,5–0,75 sn sonrası
    a = stop if stop is not None else onset + 0.5
    peak = _yaw_at(yaws, times, a, a + 0.25)
    if peak is None:
        out["yonelim"] = "olculemedi"
        return out
    delta = YAW_SIGN_IMAGE_RIGHT * side * (peak - base)  # + = işaret edilen tarafa
    out["yaw_degisimi_deg"] = round(delta, 1)
    if delta < MIN_TURN_DEG:
        # İlk hareket işaret yönüne değilse pencerenin geri kalanında işaret yönüne KALICI dönüş ara
        # (104 sn video: kol 23 sn'de kalktı, "Bak!" 29 sn'de; ilk hareket 23,1'de küçük, asıl dönüş 30,8'de, 2026-11-29)
        late = _sustained_turn(yaws, times, base, side, t, t + window_s)
        if late is not None:
            out.update(yonelim="isaret_yonune_dondu", tepki_gecikmesi_s=round(late[0] - t, 3),
                       yaw_degisimi_deg=round(late[1], 1))
            out["notlar"].append("İlk baş hareketi işaret yönüne değildi; işaret yönüne kalıcı dönüş daha sonra görüldü.")
            return out
    if delta >= MIN_TURN_DEG:
        out.update(yonelim="isaret_yonune_dondu", tepki_gecikmesi_s=round(onset - t, 3))
    elif delta <= -MIN_TURN_DEG:
        out["yonelim"] = "ters_yone_dondu"
    else:
        out["yonelim"] = "donmedi"
        out["notlar"].append("Baş hareketi var ama işaret tarafına belirgin yaw değişimi yok.")
    return out
