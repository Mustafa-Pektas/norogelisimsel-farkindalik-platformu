"""
D01 çoklu seslenme: her çağrı ayrı bir deneme olarak değerlendirilir; yanıt oranı ve protokol notları.

Deneme penceresi: çağrı başlangıcından bir SONRAKİ çağrının başlangıcına kadar, en fazla `window_s` (KB pilot
penceresi 10 sn). Kinematik (d01_kinematics) yalnız bu pencerenin sonuna kadarki karelerle çalıştırılır; böylece
ikinci çağrıdan sonraki dönüş birinci çağrıya yazılmaz. Önceki kareler taban (çağrı öncesi poz) için kullanılır.

Protokol (KB D01 kartı): 12–18 ayda ilk çağrıya yanıt yoksa 5 sn sonra 2. çağrı yapılabilir; 18–36 ayda tek çağrı
esastır. Literatür: Campbell ve ark. 2019 (Autism) — birden fazla denemede yanıt oranı ayırt edici bir ölçü.
Yalnız ölçümdür; tipik/atipik sınıflaması yapmaz.
"""
from typing import Dict, List, Optional

import numpy as np

RESPONSE_STATES = {"geri_dondu", "geri_donus_yok", "geri_dondu_bitis_belirsiz", "yavas_geri_donus", "durma_gozlenemedi"}
SECOND_CALL_MIN_GAP_S = 5.0
PRE_S = 3.0
# 2026-11-29 (atipik video): ±10° baş titremesi (tepe 12,9°, sonra eski yerinde) ve anneden UZAĞA dönüş yanıt sayılıyordu.
# Yanıt için durduktan sonra baş, çağrı öncesine göre en az SUSTAIN_MIN_DEG yatay (yaw) farkla yeni yönde kalmalı ve
# yetişkinin tarafı biliniyorsa dönüş o tarafa olmalı. Gerçek dönüşler: 104 sn video 47°, atipik video 3. çağrı 22°.
SUSTAIN_MIN_DEG = 15.0
SUSTAIN_S = 0.5
MIN_HOLD_S = 0.20              # hızlı bakıp geri dönen çocukta en az kalıcılık süresi (Rapor-8 düzeltmesi)
BASE_S = 0.9
YAW_SIGN_IMAGE_RIGHT = -1      # common/d02 ile aynı: görüntüde sağa dönüş yaw'ı azaltır


def _yaw_median(results, fps: float, t0: float, t1: float) -> Optional[float]:
    i0, i1 = max(0, int(round(t0 * fps))), min(len(results), int(round(t1 * fps)) + 1)
    v = [r.yaw for r in results[i0:i1] if getattr(r, "rotation_matrix", None) is not None and r.yaw is not None]
    return float(np.median(v)) if v else None


def sustained_turn(results, fps: float, call_s: float, stop_s: Optional[float],
                   adult_side: Optional[int], *, bakti_s: Optional[float] = None,
                   return_s: Optional[float] = None, window_end_s: Optional[float] = None) -> Dict:
    """Çağrı öncesi yaw tabanı ile dönüş sonrası kalıcı yaw farkı ve yönü.

    Rapor-8 düzeltmesi:
    - Çocuk yetişkine kısa süre bakıp hemen oyuna geri döndüğünde (`return_s`), geri dönüş
      sonrası kareler kalıcılık medyanına katılmaz (pencere `return_s` ile kırpılır).
    - `durdu_s` bulunamadığında (`stop_s is None` veya `stop_s == bakti_s`), dönüşün henüz
      başladığı tek an yerine `[bakti_s, pencere sonu]` aralığında en az `MIN_HOLD_S`
      korunan en güçlü yatay değişim penceresi taranır.
    """
    base = _yaw_median(results, fps, call_s - BASE_S, call_s)
    if base is None:
        return dict(kalici_degisim_deg=None, yon=None, gecerli=None)

    def _eval_delta(d: float) -> Dict:
        side = 1 if d * YAW_SIGN_IMAGE_RIGHT > 0 else -1           # +1 görüntüde sağa, -1 sola
        yon = None if adult_side is None else ("yetiskine" if side == adult_side else "yetiskinden_uzaga")
        ok = abs(d) >= SUSTAIN_MIN_DEG and yon != "yetiskinden_uzaga"
        return dict(kalici_degisim_deg=round(d, 1), yon=yon, gecerli=ok)

    # 1) Birincil pencere: durdu_s .. min(durdu_s + SUSTAIN_S, return_s)
    primary = None
    if stop_s is not None:
        t_end = stop_s + SUSTAIN_S
        if return_s is not None and return_s > stop_s:
            t_end = min(t_end, max(stop_s + MIN_HOLD_S, return_s))
        after = _yaw_median(results, fps, stop_s, t_end)
        if after is not None:
            primary = _eval_delta(after - base)
            if primary["gecerli"]:
                return primary

    # 2) Yedek kayan kalıcılık taraması: durdu_s erken/eksik veya hızlı geri dönüş varsa
    #    [bakti_s, min(window_end_s, bakti_s + 3.0)] içinde >= MIN_HOLD_S korunan en büyük farkı ara.
    scan_start = bakti_s if bakti_s is not None else stop_s
    if scan_start is not None:
        scan_end = scan_start + 3.0
        if window_end_s is not None:
            scan_end = min(scan_end, window_end_s)
        if return_s is not None and return_s > scan_start + MIN_HOLD_S:
            scan_end = min(scan_end, return_s)
        hold_frames = max(2, int(round(MIN_HOLD_S * fps)))
        i0 = max(0, int(round(scan_start * fps)))
        i1 = min(len(results), int(round(scan_end * fps)) + 1)
        best_valid = None
        for k in range(i0, max(i0, i1 - hold_frames + 1)):
            seg = [
                r.yaw for r in results[k: k + hold_frames]
                if getattr(r, "rotation_matrix", None) is not None and r.yaw is not None
            ]
            if len(seg) < hold_frames:
                continue
            cand = _eval_delta(float(np.median(seg)) - base)
            if cand["gecerli"] and (
                best_valid is None or abs(cand["kalici_degisim_deg"]) > abs(best_valid["kalici_degisim_deg"])
            ):
                best_valid = cand
        if best_valid is not None:
            return best_valid

    if primary is not None:
        return primary
    return dict(kalici_degisim_deg=None, yon=None, gecerli=None)


def trial_windows(calls: List[Dict], n_frames: int, fps: float, window_s: float = 10.0) -> List[Dict]:
    calls = sorted(calls, key=lambda c: c["start_s"])
    out = []
    for i, c in enumerate(calls):
        nxt = calls[i + 1]["start_s"] if i + 1 < len(calls) else None
        end = c["start_s"] + window_s
        if nxt is not None:
            end = min(end, nxt)
        end = min(end, n_frames / fps)
        out.append(dict(index=i + 1, call=c, end_s=round(end, 3), end_frame=min(n_frames, int(round(end * fps))),
                        kesildi=nxt is not None and nxt < c["start_s"] + window_s))
    return out


def evaluate_trials(results, fps: float, calls: List[Dict], window_s: float = 10.0,
                    age_band: Optional[str] = None, evaluate=None, adult_side: Optional[int] = None) -> Dict:
    """results: PoseResult listesi; calls: [{start_s, end_s, ...}]; evaluate: evaluate_d01_turn_metrics (test için
    değiştirilebilir)."""
    if evaluate is None:
        from common.d01_kinematics import evaluate_d01_turn_metrics as evaluate
    trials = []
    for w in trial_windows(calls, len(results), fps, window_s):
        c = w["call"]
        # Yalnız [çağrı − PRE_S, pencere sonu] kareleri: taban 0,9 sn öncesinden alınır, PRE_S hız/EMA ısınması için
        # yeterli; kareler mutlak zaman damgası taşıdığı için sonuç aynı, süre deneme sayısıyla şişmez.
        f0 = max(0, int((c["start_s"] - PRE_S) * fps))
        turn = evaluate(results[f0: w["end_frame"]], fps=fps, calls=[c])
        e = turn["d01_events"]
        responded = e.get("durum") in RESPONSE_STATES and e.get("bakti_s") is not None and e["bakti_s"] < w["end_s"]
        st = sustained_turn(
            results,
            fps,
            c["start_s"],
            e.get("durdu_s"),
            adult_side,
            bakti_s=e.get("bakti_s"),
            return_s=e.get("geri_dondu_s"),
            window_end_s=w["end_s"],
        ) if responded else dict(kalici_degisim_deg=None, yon=None, gecerli=None)
        durum = e.get("durum")
        if responded and st["gecerli"] is False:
            responded = False
            small = st["kalici_degisim_deg"] is not None and abs(st["kalici_degisim_deg"]) < SUSTAIN_MIN_DEG
            durum = "kalici_olmayan_hareket" if small else "yetiskinden_uzaga"
        trials.append(dict(
            deneme=w["index"], seslenme_s=c["start_s"], seslenme_bitis_s=c.get("end_s"), kaynak=c.get("kaynak"),
            pencere_sonu_s=w["end_s"], pencere_sonraki_cagriyla_kesildi=w["kesildi"],
            yanit="var" if responded else "yok",
            bakti_s=e.get("bakti_s"), durdu_s=e.get("durdu_s"), geri_dondu_s=e.get("geri_dondu_s"), durum=durum,
            kalici_degisim_deg=st["kalici_degisim_deg"], yon=st["yon"],
            tepki_gecikmesi_s=None if not responded else round(e["bakti_s"] - c["start_s"], 3)))
    n = len(trials)
    k = sum(1 for t in trials if t["yanit"] == "var")
    out = dict(deneme_sayisi=n, yanit_sayisi=k, yanit_orani=None if n == 0 else round(k / n, 3),
               denemeler=trials, protokol_notlari=[])
    notes = out["protokol_notlari"]
    if age_band in ("18-24", "24-36") and n > 1:
        notes.append(f"{age_band} ayda tek çağrı esastır; {n} çağrı bulundu (ilk çağrı esas alınmalı).")
    if age_band == "12-18":
        if n > 2:
            notes.append(f"12–18 ayda en fazla 2 çağrı öngörülür; {n} çağrı bulundu.")
        if n >= 2:
            if trials[0]["yanit"] == "var":
                notes.append("İlk çağrıya yanıt varken 2. çağrı yapılmış (protokol: 2. çağrı yalnız yanıt yoksa).")
            gap = trials[1]["seslenme_s"] - trials[0]["seslenme_s"]
            if gap < SECOND_CALL_MIN_GAP_S:
                notes.append(f"2. çağrı ilkinden {gap:.1f} sn sonra yapılmış (protokol: 5 sn sonra).")
    if any(t["pencere_sonraki_cagriyla_kesildi"] for t in trials):
        notes.append("Bazı denemelerin yanıt penceresi sonraki çağrıyla kısaldı (10 sn dolmadan yeni çağrı).")
    return out
