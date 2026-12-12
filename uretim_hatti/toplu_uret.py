"""Toplu üretim: video tanımları → plan → (onayla) parça parça HappyWan üretimi → birleştirme → kalite kontrol.
    python toplu_uret.py TANIM1.json [TANIM2.json ...] [--cikis KLASOR] [--onay]
- --onay yoksa yalnız plan ve toplam tahmini ücret yazdırılır; hiçbir istek gönderilmez.
- Her parça, önceki parçanın son karesinden başlatılır (image-to-video). Son kare PNG olarak kaydedilir.
- Gönderim backend/happywan_deneme.js ile yapılır (bağlantı kurulamazsa güvenli yeniden deneme, --devam ile takip).
- Defter (defter.jsonl): her parça için istek no, süre, tahmini ücret, zaman, durum. Biten parça yeniden gönderilmez.
- Sonuç: KLASOR/<kimlik>/<kimlik>_birlesik.mp4 + _birlesik.json (ek yerleri) + _kalite.json (kalite kontrol)."""
import argparse
import datetime
import glob
import json
import os
import re
import subprocess
import sys

import av
import cv2

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import senaryo_sablon as sablon          # noqa: E402

BACKEND = os.path.join(os.path.dirname(HERE), "backend")
NODE_BETIK = os.path.join(BACKEND, "happywan_deneme.js")
# Çıktılar depo içi outputs/uretim_seri (git dışı) ya da URETIM_CIKIS.
VARSAYILAN_CIKIS = os.environ.get("URETIM_CIKIS") or os.path.join(os.path.dirname(HERE), "outputs", "uretim_seri")
BIRIM_USD = 0.05                         # 480p, liste fiyatı (indirim varsa daha az)
MIN_ARALIK_S = 3.0                       # parça kapısı: ardışık uyaranlar arası en az (geçici eşik)


def parca_kapisi(video, ifadeler):
    """Parça indirilir indirilmez: teknik, ekranda yazı, konuşma (sayı + kayma), uyaran aralığı.
    Dönüş: (gecti: bool, nedenler: [str], ozet: dict)"""
    import kalite_kontrol as kk
    nedenler = []
    t_durum, t = kk.teknik(video)
    if t_durum != "gecti":
        nedenler.append(f"teknik: ses kanalı {t['ses_kanal']}, en uzun donma {t['en_uzun_donma_s']} sn")
    y_durum, y = kk.yazi_denetimi(video)
    if y_durum != "gecti":
        nedenler.append(f"ekranda yazı: {[b['metin'] for b in y['bulunan'][:3]]}")
    words = kk.konusma_dokumu(video)
    _, k, gercek = kk.konusma_denetimi(words, ifadeler)
    for e in k["ifadeler"]:
        if e["durum"] != "gecti":
            nedenler.append(f"'{e['metin']}': {e.get('not', e['durum'])}")
    zamanlar = sorted(g["bas_s"] for g in gercek)
    for a, b in zip(zamanlar, zamanlar[1:]):
        if b - a < MIN_ARALIK_S:
            nedenler.append(f"uyaranlar çok yakın: {a:.1f} ve {b:.1f} sn")
    return not nedenler, nedenler, dict(gerceklesen=gercek, beklenmeyen=k["beklenmeyen_konusma"][:5])


def defter_oku(yol):
    if not os.path.exists(yol):
        return []
    return [json.loads(s) for s in open(yol, encoding="utf-8") if s.strip()]


def defter_yaz(yol, kayit):
    kayit["zaman"] = datetime.datetime.now().isoformat(timespec="seconds")
    with open(yol, "a", encoding="utf-8") as f:
        f.write(json.dumps(kayit, ensure_ascii=False) + "\n")


DURGUN_KARE = 0.5        # ardışık kare farkı (gri, 1/4 çözünürlük) bunun altındaysa kare durgun sayılır (geçici)
EK_ARAMA_S = 5.0         # durgun ek yeri karesi son kaç saniyede aranır


def ek_yeri_hazirla(video):
    """Son kare hareket halindeyse son EK_ARAMA_S içindeki en son durgun karede keser (yeni dosya yazar).
    Dönüş: (kullanılacak video yolu, kesilen saniye). Sonraki parça bu videonun son karesinden başlatılır."""
    import numpy as np
    from fractions import Fraction
    c = av.open(video)
    fps = float(c.streams.video[0].average_rate)
    F = [f.to_ndarray(format="rgb24") for f in c.decode(video=0)]
    c.close()
    g = [cv2.cvtColor(f[::4, ::4], cv2.COLOR_RGB2GRAY).astype(np.float32) for f in F]
    d = [0.0] + [float(np.mean(np.abs(g[i] - g[i - 1]))) for i in range(1, len(g))]
    durgun = lambda k: d[k] < DURGUN_KARE and (k + 1 >= len(d) or d[k + 1] < DURGUN_KARE)
    n = len(F)
    if durgun(n - 1):
        return video, 0.0
    alt = max(1, n - int(EK_ARAMA_S * fps))
    k = next((k for k in range(n - 2, alt - 1, -1) if durgun(k)), None)
    if k is None:
        return video, 0.0                                  # durgun kare yok: olduğu gibi (rapor edilir)
    import parca_birlestir as pb
    x = pb.ses(video, int(round(n / fps * pb.SR)))[:, :int(round((k + 1) / fps * pb.SR))]
    cikis = video.rsplit(".", 1)[0] + "_ekyeri.mp4"
    out = av.open(cikis, "w")
    ov = out.add_stream("h264", rate=int(round(fps)))
    ov.width, ov.height, ov.pix_fmt = F[0].shape[1], F[0].shape[0], "yuv420p"
    ov.options = {"crf": "16", "preset": "medium"}
    oa = out.add_stream("aac", rate=pb.SR)
    oa.layout = "stereo"
    for i, im in enumerate(F[:k + 1]):
        vf = av.VideoFrame.from_ndarray(im, format="rgb24")
        vf.pts, vf.time_base = i, Fraction(1, int(round(fps)))
        for pk in ov.encode(vf):
            out.mux(pk)
    for j in range(0, x.shape[1], 1024):
        af = av.AudioFrame.from_ndarray(np.ascontiguousarray(x[:, j:j + 1024]), format="fltp", layout="stereo")
        af.sample_rate, af.pts = pb.SR, j
        for pk in oa.encode(af):
            out.mux(pk)
    for s in (ov, oa):
        for pk in s.encode():
            out.mux(pk)
    out.close()
    return cikis, round((n - 1 - k) / fps, 2)


def son_kare(video, png):
    c = av.open(video)
    last = None
    for f in c.decode(video=0):
        last = f
    c.close()
    cv2.imwrite(png, last.to_ndarray(format="bgr24"))
    return png


def gonder(gorsel, prompt, saniye, klasor):
    """happywan_deneme.js ile tek parça; istek no ve indirilen video yolunu döndürür."""
    cmd = ["node", NODE_BETIK, "--seconds", str(saniye), "--image", gorsel, "--prompt-file", prompt, "--out", klasor, "--onay"]
    p = subprocess.run(cmd, cwd=BACKEND, capture_output=True, text=True, encoding="utf-8", errors="replace")
    out = p.stdout + p.stderr
    istek = re.search(r"İstek:\s*([0-9a-f-]{36})", out)
    video = re.search(r"Video indirildi:\s*(.+?\.mp4)", out)
    if istek and not video:                                  # gönderildi ama indirilemedi → ücretsiz takip
        for _ in range(4):
            q = subprocess.run(["node", NODE_BETIK, "--devam", istek.group(1), "--out", klasor], cwd=BACKEND,
                               capture_output=True, text=True, encoding="utf-8", errors="replace")
            video = re.search(r"Video indirildi:\s*(.+?\.mp4)", q.stdout + q.stderr)
            if video:
                break
    return (istek.group(1) if istek else None), (video.group(1).strip() if video else None), out[-1500:]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("tanimlar", nargs="+")
    ap.add_argument("--cikis", default=VARSAYILAN_CIKIS)
    ap.add_argument("--onay", action="store_true")
    ap.add_argument("--yeniden", type=int, default=1, help="parça kapısından geçemeyen parça için en çok yeniden üretim")
    a = ap.parse_args()
    os.makedirs(a.cikis, exist_ok=True)
    defter = os.path.join(a.cikis, "defter.jsonl")
    planlar = []
    for t_yol in a.tanimlar:
        t = json.load(open(t_yol, encoding="utf-8-sig"))
        # Görsel yolu göreliyse URETIM_GORSEL_DIR'e, o da yoksa tanım dosyasının klasörüne göre çözülür.
        g = t["baslangic_gorseli"]
        if not os.path.isabs(g):
            t["baslangic_gorseli"] = os.path.abspath(os.path.join(
                os.environ.get("URETIM_GORSEL_DIR") or os.path.dirname(os.path.abspath(t_yol)), g))
        if not os.path.isfile(t["baslangic_gorseli"]):
            raise SystemExit(f"{t['kimlik']}: başlangıç görseli bulunamadı: {t['baslangic_gorseli']}")
        kl = os.path.join(a.cikis, t["kimlik"])
        planlar.append((t, kl, sablon.uret(t, kl)))
    bitmis = {(k["kimlik"], k["parca"]): k for k in defter_oku(defter) if k.get("durum") == "kabul"}
    toplam_s = sum(p["saniye"] for _, _, pl in planlar for i, p in enumerate(pl["parcalar"])
                   if (pl["kimlik"], i + 1) not in bitmis)
    en_kotu = toplam_s * (1 + a.yeniden)
    print(f"{len(planlar)} video, gönderilecek {toplam_s} sn → liste {toplam_s * BIRIM_USD:.2f} $ "
          f"(indirimle ~{toplam_s * BIRIM_USD / 2:.2f} $). Parça kapısı: geçemeyen parça en çok {a.yeniden} kez "
          f"yeniden üretilir → en kötü durum liste {en_kotu * BIRIM_USD:.2f} $ (indirimle ~{en_kotu * BIRIM_USD / 2:.2f} $)")
    for t, kl, pl in planlar:
        print(f"- {t['kimlik']}: {len(pl['parcalar'])} parça | " +
              " | ".join(f"p{j + 1}: " + ", ".join(f"{k} {pr}" for k, pr, _ in p["olaylar"]) for j, p in enumerate(pl["parcalar"])) +
              (f" | UYARI: {pl['uyarilar']}" if pl["uyarilar"] else ""))
    if not a.onay:
        print("\nGönderilmedi. Ücretli üretim için --onay ekleyin.")
        return
    for t, kl, pl in planlar:
        gorsel, parcalar = t["baslangic_gorseli"], []
        for i, p in enumerate(pl["parcalar"], 1):
            k = bitmis.get((t["kimlik"], i))
            if k:
                video = k["video"]
                print(f"{t['kimlik']} parça {i}: önceden indirilmiş, atlandı")
            else:
                video = None
                for deneme in range(1 + a.yeniden):
                    print(f"{t['kimlik']} parça {i}: gönderiliyor ({p['saniye']} sn, deneme {deneme + 1})…", flush=True)
                    istek, v, log = gonder(gorsel, p["prompt"], p["saniye"], kl)
                    kayit = dict(kimlik=t["kimlik"], parca=i, deneme=deneme + 1, istek=istek, video=v, saniye=p["saniye"],
                                 tahmini_usd_liste=round(p["saniye"] * BIRIM_USD, 2))
                    if not v:
                        defter_yaz(defter, dict(kayit, durum="gonderildi_indirilemedi" if istek else "gonderilemedi"))
                        print(f"  HATA: parça {i} indirilemedi (istek {istek}). Video durduruldu; yeniden çalıştırınca "
                              f"kaldığı yerden devam eder.\n{log}")
                        break
                    gecti, nedenler, ozet = parca_kapisi(v, p.get("ifadeler", []))
                    defter_yaz(defter, dict(kayit, durum="kabul" if gecti else "reddedildi", nedenler=nedenler,
                                            gerceklesen=ozet["gerceklesen"]))
                    if gecti:
                        video = v
                        print(f"  parça kapısı: GEÇTİ | gerçekleşen: {[(g['metin'], g['bas_s']) for g in ozet['gerceklesen']]}")
                        break
                    print(f"  parça kapısı: GEÇMEDİ → {nedenler}")
                if not video:
                    print(f"  {t['kimlik']}: parça {i} kabul edilmedi; sonraki parçalara para harcanmaması için video "
                          f"durduruldu. Reddedilen dosyalar klasörde duruyor, defter.jsonl'de nedenleriyle kayıtlı.")
                    break
            if i < len(pl["parcalar"]):                       # arkasından parça gelecek: ek yeri karesi durgun olsun
                video, kesilen = ek_yeri_hazirla(video)
                if kesilen:
                    print(f"  ek yeri: son {kesilen} sn hareketliydi → son durgun karede kesildi ({os.path.basename(video)})")
            parcalar.append(video)
            gorsel = son_kare(video, os.path.join(kl, f"{t['kimlik']}_parca{i}_son_kare.png"))
        else:
            import parca_birlestir, kalite_kontrol
            birlesik = os.path.join(kl, f"{t['kimlik']}_birlesik.mp4")
            if len(parcalar) > 1:
                parca_birlestir.birlestir(birlesik, parcalar)
            else:
                import shutil; shutil.copy(parcalar[0], birlesik)
            rapor = kalite_kontrol.denetle(birlesik, json.load(open(pl["kalite_tanimi"], encoding="utf-8")))
            json.dump(rapor, open(birlesik.rsplit(".", 1)[0] + "_kalite.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
            print(f"{t['kimlik']}: bitti → {birlesik} | kalite: {rapor['genel']}")


if __name__ == "__main__":
    main()
