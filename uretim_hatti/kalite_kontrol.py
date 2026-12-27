"""Seri üretim kalite kontrolü: bir videoyu senaryo tanımına (JSON) göre denetler.
    python kalite_kontrol.py VIDEO SENARYO.json [--ortak ORTAK_DIR] [--cikis RAPOR.json]
SENARYO.json örneği:
    {"parca_sinirlari_s": [45.04],                      # çok parçalıysa ek yerleri (sn); tek parça: []
     "ifadeler": [{"metin": "Deniz", "plan_s": 5, "beklenen_sayi": 1, "kart": "D01"}, ...]}
Denetimler: teknik (süre/fps/boyut/ses/donma), konuşma (beklenen ifadeler, sayı, plana göre kayma, beklenmeyen konuşma),
ekranda yazı (OCR), parçalar arası konuşmacı benzerliği, (ortak varsa) yüz ölçülebilirliği ve çocuk yüz boyutu.
Sonuç: her denetim 'gecti' / 'uyari' / 'basarisiz' / 'bilgi'. Eşikler geçicidir (kalibre edilmedi), raporda belirtilir.
Ayrıca 'gerceklesen_zamanlar': etiketlerin senaryodan değil bundan üretilmesi için ifadelerin ölçülen zamanları."""
import argparse
import json
import os
import re
import sys
import unicodedata

import av
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
# faster-whisper ağırlık klasörü (ör. large-v3-turbo). WHISPER_DIR ile verilir.
WHISPER = os.environ.get("WHISPER_DIR", "")
# Konuşma dökümü cihazı: URETIM_ASR_DEVICE = cpu | cuda | auto (varsayılan auto).
ASR_DEVICE = os.environ.get("URETIM_ASR_DEVICE", "auto").strip().lower()
MAX_WORD_GAP_S = 2.0          # common/d08 ile aynı kural: kısa ifade kesintisiz söylenir
KAYMA_UYARI_S = 4.0           # plana göre kayma bundan büyükse uyarı (geçici)
KONUSMACI_INCELE = 0.35       # parçalar arası birleşik konuşma benzerliği bunun altındaysa dinlenmeli (geçici)


def norm(s):
    s = s.replace("İ", "i").replace("I", "ı").lower()
    return re.sub(r"[^\wçğıöşü]", "", unicodedata.normalize("NFC", s))


def esles(tok, n):
    return n == tok or (len(tok) >= 3 and n.startswith(tok[: max(3, len(tok) - 2)]))


def ifade_bul(words, metin):
    """İfadenin TÜM geçişleri (sıralı kelimeler, ardışık boşluk ≤ MAX_WORD_GAP_S)."""
    toks = [norm(t) for t in metin.split() if norm(t)]
    ws = [w for w in words if norm(w["word"])]
    out, i = [], 0
    while i < len(ws):
        if not esles(toks[0], norm(ws[i]["word"])):
            i += 1; continue
        seq, j = [ws[i]], i + 1
        for tok in toks[1:]:
            while j < len(ws) and j - i <= len(toks) + 2 and not esles(tok, norm(ws[j]["word"])):
                j += 1
            if j >= len(ws) or j - i > len(toks) + 2 or ws[j]["start"] - seq[-1]["end"] > MAX_WORD_GAP_S:
                seq = None; break
            seq.append(ws[j]); j += 1
        if seq:
            out.append(dict(bas_s=round(seq[0]["start"], 2), bit_s=round(seq[-1]["end"], 2),
                            olasilik=round(float(np.mean([w["probability"] for w in seq])), 3),
                            duyulan=" ".join(w["word"].strip() for w in seq)))
            i = j
        else:
            i += 1
    return out


def teknik(video):
    c = av.open(video)
    vs = c.streams.video[0]
    fps = float(vs.average_rate)
    prev, donma, en_uzun, n = None, 0, 0, 0
    for f in c.decode(video=0):
        g = f.to_ndarray(format="gray")[::4, ::4].astype(np.int16)
        if prev is not None and np.mean(np.abs(g - prev)) < 0.15:
            donma += 1; en_uzun = max(en_uzun, donma)
        else:
            donma = 0
        prev, n = g, n + 1
    a = c.streams.audio[0] if c.streams.audio else None
    r = dict(sure_s=round(n / fps, 3), fps=round(fps, 3), boyut=[vs.width, vs.height], kare=n,
             ses_kanal=a.channels if a else 0, en_uzun_donma_s=round(en_uzun / fps, 2))
    c.close()
    durum = "gecti" if r["ses_kanal"] > 0 and r["en_uzun_donma_s"] < 1.0 else "basarisiz"
    return durum, r


def _cuda_dll_hazirla():
    """Windows'ta ctranslate2 ile ONNX Runtime/PyTorch'un farklı cuDNN DLL'leri karışınca süreç çöküyordu;
    tek takım tam yoldan yüklenir."""
    try:
        import onnxruntime as ort
        if hasattr(ort, "preload_dlls"):
            ort.preload_dlls()
    except Exception:
        pass
    if os.name != "nt" or not hasattr(os, "add_dll_directory"):
        return
    root = os.path.join(sys.prefix, "Lib", "site-packages")
    import glob
    for d in glob.glob(os.path.join(root, "nvidia", "*", "bin")) + [os.path.join(root, "torch", "lib")]:
        if os.path.isdir(d):
            try:
                _DLL_TUTAMACLARI.append(os.add_dll_directory(d))
            except OSError:
                pass


_DLL_TUTAMACLARI = []


def asr_cihazi():
    """(device, compute_type, ek argümanlar)"""
    if ASR_DEVICE not in ("cpu", "cuda", "auto"):
        raise SystemExit("URETIM_ASR_DEVICE cpu, cuda veya auto olmalı")
    if ASR_DEVICE == "cpu":
        return "cpu", "int8", {"cpu_threads": 4}
    _cuda_dll_hazirla()
    if ASR_DEVICE == "cuda":
        return "cuda", "float16", {}
    try:
        import ctranslate2
        if ctranslate2.get_cuda_device_count() > 0:
            return "cuda", "float16", {}
    except Exception:
        pass
    return "cpu", "int8", {"cpu_threads": 4}


def konusma_dokumu(video):
    if not WHISPER or not os.path.isdir(WHISPER):
        raise SystemExit("WHISPER_DIR ortam değişkenine faster-whisper model klasörünü verin")
    dev, ct, kw = asr_cihazi()
    from faster_whisper import WhisperModel
    m = WhisperModel(WHISPER, device=dev, compute_type=ct, local_files_only=True, **kw)
    segs, _ = m.transcribe(video, language="tr", word_timestamps=True, vad_filter=False, condition_on_previous_text=False)
    return [dict(word=w.word, start=float(w.start), end=float(w.end), probability=float(w.probability))
            for s in segs for w in (s.words or [])]


def konusma_denetimi(words, ifadeler):
    sonuc, gercek, durum = [], [], "gecti"
    kullanilan = set()
    for e in ifadeler:
        bul = ifade_bul(words, e["metin"])
        for b in bul:
            kullanilan.update(range(int(b["bas_s"] * 10), int(b["bit_s"] * 10) + 1))
        r = dict(metin=e["metin"], kart=e.get("kart"), plan_s=e.get("plan_s"), beklenen_sayi=e.get("beklenen_sayi", 1),
                 bulunan_sayi=len(bul), gecisler=bul)
        if not bul:
            r["durum"] = "basarisiz"; r["not"] = "ifade bulunamadı"
        elif len(bul) != r["beklenen_sayi"]:
            r["durum"] = "uyari"; r["not"] = f"{len(bul)} kez söylendi (beklenen {r['beklenen_sayi']})"
        else:
            r["durum"] = "gecti"
        if bul and e.get("plan_s") is not None:
            r["kayma_s"] = round(bul[0]["bas_s"] - e["plan_s"], 2)
            if abs(r["kayma_s"]) > KAYMA_UYARI_S and r["durum"] == "gecti":
                r["durum"] = "uyari"; r["not"] = f"plana göre {r['kayma_s']:+.1f} sn"
        for b in bul:
            gercek.append(dict(metin=e["metin"], kart=e.get("kart"), bas_s=b["bas_s"], bit_s=b["bit_s"]))
        durum = "basarisiz" if "basarisiz" in (durum, r["durum"]) else ("uyari" if "uyari" in (durum, r["durum"]) else durum)
        sonuc.append(r)
    son = max((w["end"] for w in words), default=0.0)
    # Videonun son 0,3 sn'sindeki kelimeler whisper'ın sessizlik uydurmasıdır ("Altyazı M.K." vb.); sayılmaz.
    beklenmeyen = [dict(s=round(w["start"], 2), kelime=w["word"].strip(), olasilik=round(w["probability"], 2))
                   for w in words if w["probability"] >= 0.8 and int(w["start"] * 10) not in kullanilan
                   and w["start"] < son - 0.3]
    return durum, dict(ifadeler=sonuc, beklenmeyen_konusma=beklenmeyen), sorted(gercek, key=lambda g: g["bas_s"])


def yazi_denetimi(video, her_s=1.0):
    from rapidocr_onnxruntime import RapidOCR
    ocr = RapidOCR()
    c = av.open(video)
    fps = float(c.streams.video[0].average_rate)
    adim, bulunan = max(1, int(round(fps * her_s))), []
    for i, f in enumerate(c.decode(video=0)):
        if i % adim:
            continue
        res, _ = ocr(f.to_ndarray(format="bgr24"))
        for box, txt, sc in (res or []):
            if float(sc) >= 0.6 and len(norm(txt)) >= 2:
                bulunan.append(dict(s=round(i / fps, 2), metin=txt, skor=round(float(sc), 2)))
    c.close()
    return ("basarisiz" if bulunan else "gecti"), dict(ornek_araligi_s=her_s, bulunan=bulunan[:20], toplam=len(bulunan))


def konusmaci_denetimi(video, gercek, sinirlar):
    if not sinirlar:
        return "bilgi", dict(not_="tek parça")
    import konusmaci as k
    x = k.ses_yukle(video)
    kenar = [0.0] + list(sinirlar) + [1e9]
    parca_ses = []
    for a, b in zip(kenar[:-1], kenar[1:]):
        seg = [x[int(g["bas_s"] * k.SR):int((g["bit_s"] + 0.15) * k.SR)] for g in gercek if a <= g["bas_s"] < b]
        parca_ses.append(np.concatenate(seg) if seg else None)
    E = [k.gomme(s) if s is not None and len(s) > k.SR * 0.8 else None for s in parca_ses]
    benz = [None if E[i] is None or E[i + 1] is None else round(float(E[i] @ E[i + 1]), 3) for i in range(len(E) - 1)]
    sure = [None if s is None else round(len(s) / k.SR, 2) for s in parca_ses]
    dusuk = [b for b in benz if b is not None and b < KONUSMACI_INCELE]
    durum = "uyari" if dusuk or None in benz else "gecti"
    return durum, dict(ardisik_parca_benzerligi=benz, parca_konusma_suresi_s=sure,
                       not_=f"eşik {KONUSMACI_INCELE} geçicidir; altındaysa ek yeri dinlenmeli")


def yuz_denetimi(ortak):
    d = np.load(os.path.join(ortak, "cikarim.npz"))
    def kapsama(sk):
        f = sk[:, 23:91]
        ok = np.isfinite(f).all(2).sum(1) >= 20
        boy = [float(np.ptp(fr[np.isfinite(fr).all(1)], axis=0).max()) for fr, o in zip(f, ok) if o]
        return float(ok.mean()), (float(np.median(boy)) if boy else None)
    ck, cb = kapsama(d["child"]); yk, yb = kapsama(d["adult"])
    durum = "gecti" if ck >= 0.6 and (cb or 0) >= 40 else "uyari"
    return durum, dict(cocuk_yuz_kapsama=round(ck, 3), cocuk_yuz_boyu_px=cb and round(cb, 1),
                       yetiskin_yuz_kapsama=round(yk, 3), yetiskin_yuz_boyu_px=yb and round(yb, 1),
                       not_="RTMW yüz noktalarının varlığı (baş arkadan görünse de tahmin edilir; görünürlük değil). "
                            "Çocuk yüz boyu ≥40 px olmalı (geçici).")


def denetle(video, senaryo, ortak=None):
    rapor = dict(video=video, denetimler={})
    D = rapor["denetimler"]
    D["teknik"] = dict(zip(("durum", "veri"), teknik(video)))
    words = konusma_dokumu(video)
    durum, veri, gercek = konusma_denetimi(words, senaryo.get("ifadeler", []))
    D["konusma"] = dict(durum=durum, veri=veri)
    D["ekranda_yazi"] = dict(zip(("durum", "veri"), yazi_denetimi(video)))
    D["konusmaci"] = dict(zip(("durum", "veri"), konusmaci_denetimi(video, gercek, senaryo.get("parca_sinirlari_s", []))))
    if ortak and os.path.exists(os.path.join(ortak, "cikarim.npz")):
        D["yuz"] = dict(zip(("durum", "veri"), yuz_denetimi(ortak)))
    rapor["gerceklesen_zamanlar"] = gercek
    rapor["kelime_dokumu"] = words
    sira = {"basarisiz": 3, "uyari": 2, "gecti": 1, "bilgi": 0}
    rapor["genel"] = max((d["durum"] for d in D.values()), key=lambda s: sira[s])
    return rapor


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("video"); ap.add_argument("senaryo")
    ap.add_argument("--ortak", default=None); ap.add_argument("--cikis", default=None)
    a = ap.parse_args()
    r = denetle(a.video, json.load(open(a.senaryo, encoding="utf-8-sig")), a.ortak)
    out = a.cikis or a.video.rsplit(".", 1)[0] + "_kalite.json"
    json.dump(r, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("GENEL:", r["genel"])
    for k, d in r["denetimler"].items():
        print(f"- {k}: {d['durum']}")
    for e in r["denetimler"]["konusma"]["veri"]["ifadeler"]:
        print(f"    {e['metin']!r}: {e['durum']} | {e['bulunan_sayi']}/{e['beklenen_sayi']} kez | kayma {e.get('kayma_s')} | {e.get('not', '')}")
    print("    beklenmeyen konuşma:", r["denetimler"]["konusma"]["veri"]["beklenmeyen_konusma"][:6])
    print("  yazı:", r["denetimler"]["ekranda_yazi"]["veri"]["toplam"], r["denetimler"]["ekranda_yazi"]["veri"]["bulunan"][:3])
    print("  konuşmacı:", r["denetimler"]["konusmaci"]["veri"])
    if "yuz" in r["denetimler"]:
        print("  yüz:", r["denetimler"]["yuz"]["veri"])
    print("rapor:", out)
