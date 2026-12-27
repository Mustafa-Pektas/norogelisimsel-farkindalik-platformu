"""
D08 (jest desteği olmadan tek basamaklı sözel yönerge) — yönerge anı, yetişkinin jest desteği, çocuğun kavrama/teslimi.

Yönerge: yönerge metni dışarıdan verilir (senaryo/uygulama; ör. "arabayı bana ver"). whisper kelimelerinde metnin
  sözcükleri sırayla aranır (Türkçe normalleştirme; eklerle uyum için kelime başı eşleşmesi). Tümü bulunursa
  `bulundu`; yalnız son sözcük (fiil, ör. "ver") bulunursa `kismi`. Ortalama kelime olasılığı < MIN_ASR_PROB →
  `ses_anlasilmaz` (kart: geçersizlik nedeni). Gecikme yönergenin BİTİŞİNDEN ölçülür (kart: "duyulduktan sonra").
Jest desteği (yalnız çocuğun yanıtı başlamadan önce sayılır; çocuk uzattıktan sonra almak için el uzatmak doğaldır):
  işaret (d02.arm_signal) ya da açık el çocuğa doğru uzatma (kol düz, omuz→bilek çocuğa ≤ TOWARD_DEG) ≥ MIN_SUPPORT_S.
Çocuğun yanıtı: eldeki nesneyle yetişkine doğru uzatma (d05 olayı; "teslim" ya da "uzatti") ve kavrama anı.
Yalnız ölçümdür; tipik/atipik sınıflaması yapmaz. Eşikler mühendislik parametresidir.
"""
import re
import unicodedata
from typing import Dict, List, Optional, Sequence

import numpy as np

from common import d02, hands
from common.d03 import _runs
from common.d07 import face_box

MIN_ASR_PROB = 0.70
TOWARD_DEG = 45.0
SUPPORT_STRAIGHT = 0.80
MIN_SUPPORT_S = 0.30


def norm(s: str) -> str:
    s = s.replace("İ", "i").replace("I", "ı").lower()
    s = unicodedata.normalize("NFC", s)
    return re.sub(r"[^\wçğıöşü]", "", s)


MAX_WORD_GAP_S = 2.0       # kısa sözel yönerge kesintisiz söylenir: ardışık kelimeler arası en çok bu kadar boşluk


def find_instruction(words: List[Dict], instruction: str) -> Dict:
    """words: [{word, start, end, probability}] (tüm konuşma). instruction: yönerge metni.
    Kelimeler sırayla ve aralarında en çok MAX_WORD_GAP_S boşlukla bulunmalı (aksi halde uzak kelimeler tek yönerge
    sayılıyordu: 2026-12-10, 14 sn arayla 'kalemi' … 'bana ver')."""
    toks = [norm(t) for t in instruction.split() if norm(t)]
    if not toks:
        raise ValueError("Yönerge metni boş")
    ws = [dict(w, n=norm(w["word"])) for w in words if norm(w["word"])]
    match = lambda tok, n: n == tok or (len(tok) >= 3 and n.startswith(tok[: max(3, len(tok) - 2)]))
    best = None
    for i, w in enumerate(ws):
        if not match(toks[0], w["n"]):
            continue
        j, seq = i, []
        for tok in toks:
            while j < len(ws) and j - i <= len(toks) + 2 and not match(tok, ws[j]["n"]):
                j += 1
            if j < len(ws) and j - i <= len(toks) + 2:
                if seq and float(ws[j]["start"]) - float(seq[-1]["end"]) > MAX_WORD_GAP_S:
                    break
                seq.append(ws[j]); j += 1
        if len(seq) == len(toks):
            best = seq
            break
    status = "bulundu"
    if best is None:
        verbs = [w for w in ws if match(toks[-1], w["n"])]
        if not verbs:
            return dict(status="bulunamadi", startS=None, endS=None, metin=instruction)
        best, status = [verbs[0]], "kismi"
    prob = float(np.mean([w["probability"] for w in best]))
    res = dict(status=status, startS=float(best[0]["start"]), endS=float(best[-1]["end"]), asr_olasilik=round(prob, 3),
               bulunan=" ".join(w["word"].strip() for w in best), metin=instruction)
    if prob < MIN_ASR_PROB:
        res["status"] = "ses_anlasilmaz"
    return res


EXTEND_MIN = 0.40          # elin dinlenme konumundan çocuğa doğru kayması (yetişkin ölçeği cinsinden)
BASE_FROM, BASE_TO = 2.5, 1.0   # dinlenme konumu: yönergeden 2,5–1,0 sn önceki medyan
PRE_SUPPORT_S = 1.0        # jest desteği yönergeden bu kadar önce başlamış olabilir (konuşmayla eşzamanlı el uzatma)


def support_frames(adult: np.ndarray, child: np.ndarray, fps: float, t0: float):
    """Kare başına yetişkinin jest desteği: 'isaret' | 'el_uzatma' | None.
    El uzatma, kolun ŞEKLİNDEN değil elin YER DEĞİŞTİRMESİNDEN ölçülür: aşağıda ve öne, avuç yukarı uzatılan el
    2B'de dizde dinlenen kolla aynı görünüyor (birlestirilmis_9: düzlük 0,98 / kalkıklık 0,10 her ikisinde);
    ama el, yönergeden önceki dinlenme konumuna göre çocuğa doğru +0,81–0,88 kayıyor (dinlenirken ±0,07)."""
    from common.d06 import body_scale
    i0, i1 = int(max(0.0, t0 - BASE_FROM) * fps), int(max(0.0, t0 - BASE_TO) * fps)
    base = {}
    for side in ("sol", "sag"):
        pts = [hands.hand_center(adult[i], side) for i in range(i0, max(i0 + 1, i1))]
        pts = [p for p in pts if p is not None]
        base[side] = np.median(pts, axis=0) if pts else None
    out = []
    for a, c in zip(adult, child):
        kind = None
        if d02.arm_signal(a)["pointing"]:
            kind = "isaret"
        else:
            cb = face_box(c)
            if cb is not None and np.all(np.isfinite(a[[5, 6, 11, 12]])):
                cc = np.array([(cb[0] + cb[2]) / 2, (cb[1] + cb[3]) / 2])
                hip = (a[11] + a[12]) / 2
                u = (cc - hip) / (np.linalg.norm(cc - hip) + 1e-9)
                s = body_scale(a)
                for side in ("sol", "sag"):
                    h = hands.hand_center(a, side)
                    if h is None or base[side] is None:
                        continue
                    if (h - base[side]) @ u / s >= EXTEND_MIN and hands.hand_shape(a, side) != "kapali_el":
                        kind = "el_uzatma"
                        break
        out.append(kind)
    return out


OBJ_LOOK_DEG = 35.0        # baş yönü oku ile çocuk yüzü→nesne doğrultusu arasındaki en büyük açı
MIN_LOOK_S = 0.25


def looking_at_objects(yaws, pitches, child, scene, fps, yaw_sign_image_right, adult_look=None):
    """Kare başına: çocuğun başı (görüntüdeki baş yönü oku) bir hedef nesneye dönük mü (None = bilinmiyor).
    Baş yönü oku: (S·sin(yaw)·cos(pitch), −sin(pitch)); S = +yaw'ın görüntüdeki yönü (d02.YAW_SIGN_IMAGE_RIGHT),
    pitch + = yukarı. scene: [(t, [kutu])] nesne tespitleri (en yakın örnek kullanılır). |pitch| > 90 bilinmiyor.
    adult_look (d07.looking_at_adult): çocuk yetişkine bakıyorsa nesneye bakmıyor sayılır — yetişkinin önündeki
    nesne aynı doğrultuda kalıyor (birlestirilmis_9 37–38 s: anneye bakarken bir blok 23–32° açıda)."""
    times = [t for t, _ in scene]
    out = []
    for i, (y, p, k) in enumerate(zip(yaws, pitches, child)):
        if adult_look is not None and adult_look[i]:
            out.append(False)
            continue
        fb = face_box(k)
        if fb is None or y is None or p is None or not (np.isfinite(y) and np.isfinite(p)) or abs(p) > 90 or not scene:
            out.append(None)
            continue
        j = int(np.argmin([abs(t - i / fps) for t in times]))
        boxes = scene[j][1]
        if not boxes:
            out.append(None)
            continue
        fc = np.array([(fb[0] + fb[2]) / 2, (fb[1] + fb[3]) / 2])
        yr, pr = np.radians(y), np.radians(p)
        d = np.array([yaw_sign_image_right * np.sin(yr) * np.cos(pr), -np.sin(pr)])
        ok = False
        for b in boxes:
            c = np.array([(b[0] + b[2]) / 2, (b[1] + b[3]) / 2])
            if hands.angle_between(d, c - fc) <= OBJ_LOOK_DEG:
                ok = True
        out.append(ok)
    return out


def _orientation(obj_look, fps, t0, t1, window_s):
    """Yönergeden sonra nesneye ilk yönelme (≥ MIN_LOOK_S süren bakış başlangıcı)."""
    if obj_look is None:
        return None
    pre = [v for v in obj_look[max(0, int((t0 - 0.5) * fps)): int(t0 * fps) + 1] if v is not None]
    already = bool(pre) and sum(pre) / len(pre) >= 0.5
    hold = max(1, int(round(MIN_LOOK_S * fps)))
    i = int(t0 * fps)
    end = min(len(obj_look), int((t1 + window_s) * fps))
    if already:  # zaten bakıyorsa önce başka yöne dönmesini bekle (yeni yönelme aranır)
        while i < end and obj_look[i] is not False:
            i += 1
    while i < end - hold + 1:
        if all(obj_look[i + k] for k in range(hold)):
            return dict(yonelme_s=round(i / fps, 3), zaten_bakiyordu=already)
        i += 1
    return dict(yonelme_s=None, zaten_bakiyordu=already)


def evaluate_d08(instr: Dict, adult, child, fps, d05_result: Dict, hold: Dict, window_s: float = 10.0,
                 obj_look: Optional[Sequence[Optional[bool]]] = None) -> Dict:
    """obj_look: looking_at_objects() çıktısı (12–18 ay ölçütü 'arabaya yönelir' için)."""
    out = dict(gecerlilik="gecerli", yonerge=instr, yanit=None, kavrama_s=None, uzatma_s=None, teslim=None,
               yonelme_s=None, gecikme_kavrama_s=None, gecikme_uzatma_s=None, gecikme_yonelme_s=None,
               jest_destegi=[], notlar=[])
    if instr["status"] in ("bulunamadi",):
        out["gecerlilik"] = "yonerge_yok"
        out["notlar"].append("Yönerge seste bulunamadı.")
        return out
    if instr["status"] == "ses_anlasilmaz":
        out["gecerlilik"] = "gecersiz"
        out["notlar"].append(f"Yönerge anlaşılmaz (ASR olasılığı {instr['asr_olasilik']}).")
    if instr["status"] == "kismi":
        out["notlar"].append(f"Yönergenin yalnız bir kısmı bulundu: '{instr['bulunan']}'.")
    t0, t1 = instr["startS"], instr["endS"]
    events = [e for e in d05_result["olaylar"] if t0 - 0.5 <= e["baslangic_s"] <= t1 + window_s]
    early = [e for e in d05_result["olaylar"] if e["baslangic_s"] < t0 - 0.5 and e["bitis_s"] >= t0 - 0.5]
    if early:
        out["gecerlilik"] = "gecersiz"
        out["notlar"].append("Çocuk teslim/uzatma hareketini yönergeden önce başlatmış.")
    resp_start = events[0]["baslangic_s"] if events else t1 + window_s
    # Kavrama: yönergeden sonra o elde nesnenin ilk görüldüğü an (önceden tutuyorsa yönerge bitişi)
    grasp = None
    for side in ("sol", "sag"):
        for t, v in hold.get(side, []):
            if v and t >= t0 - 0.5 and t <= t1 + window_s:
                grasp = t if grasp is None else min(grasp, t)
                break
    if grasp is not None:
        out["kavrama_s"] = round(grasp, 3)
        out["gecikme_kavrama_s"] = round(max(0.0, grasp - t1), 3)
    ori = _orientation(obj_look, fps, t0, t1, window_s)
    if ori is not None:
        if ori["yonelme_s"] is not None:
            out["yonelme_s"] = ori["yonelme_s"]
            out["gecikme_yonelme_s"] = round(max(0.0, ori["yonelme_s"] - t1), 3)
        if ori["zaten_bakiyordu"]:
            out["notlar"].append("Çocuk yönerge sırasında zaten nesneye bakıyordu; yönelme, başka yöne dönüp tekrar "
                                 "bakmasından ölçüldü (yoksa ölçülemez).")
    if events:
        e = events[0]
        out.update(yanit="teslim" if e["tur"] == "teslim" else "uzatti", uzatma_s=e["baslangic_s"],
                   gecikme_uzatma_s=round(e["baslangic_s"] - t1, 3), teslim=e["tur"] == "teslim")
    else:
        out["yanit"] = "kavradi_vermedi" if grasp is not None else ("yalniz_yoneldi" if out["yonelme_s"] else "yanit_yok")
    # Jest desteği: yönerge başlangıcından çocuğun uzatması başlayana kadar
    sup = support_frames(adult, child, fps, t0)
    i0, i1 = int(max(0.0, t0 - PRE_SUPPORT_S) * fps), int(min(resp_start, t1 + window_s) * fps)
    for kind in ("isaret", "el_uzatma"):
        for a, b in _runs([s == kind for s in sup[i0:i1]], fps, MIN_SUPPORT_S, 0.25):
            out["jest_destegi"].append(dict(tur=kind, baslangic_s=round((i0 + a) / fps, 3), bitis_s=round((i0 + b) / fps, 3)))
    if out["jest_destegi"]:
        out["gecerlilik"] = "gecersiz"
        out["notlar"].append("Yetişkin, çocuğun yanıtından önce jest desteği verdi (" +
                             ", ".join(sorted({j['tur'] for j in out['jest_destegi']})) + ").")
    return out
