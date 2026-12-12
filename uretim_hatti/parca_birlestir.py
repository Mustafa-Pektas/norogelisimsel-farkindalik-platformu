"""Çok parçalı üretimi birleştirir ve ek yerlerini ölçer (seri üretim).
    python parca_birlestir.py CIKIS.mp4 PARCA1.mp4 PARCA2.mp4 [PARCA3.mp4 ...]
- Her parça, bir önceki parçanın son karesinden başlatılmış olmalı (image-to-video, durgun kapanış).
- Renk: her sonraki parçaya tek bir kanal-başına renk tablosu (LUT) uygulanır; ilk karesi önceki parçanın (düzeltilmiş)
  son karesine eşlenir. İlk parça değişmez.
- Ses: eklerde 20 ms yumuşak geçiş. Ses düzeyi değiştirilmez (düzey farkı yalnız raporlanır).
- Rapor: CIKIS.json — ek yeri başına kare farkı (önce/sonra), kayma/ölçek (ECC), renk, ses düzeyi oranı."""
import json
import sys
from fractions import Fraction

import av
import cv2
import numpy as np

SR = 48000


def video_kareleri(p):
    c = av.open(p)
    fps = int(round(float(c.streams.video[0].average_rate)))
    fr = [f.to_ndarray(format="rgb24") for f in c.decode(video=0)]
    c.close()
    return fr, fps


def ses(p, n):
    c = av.open(p)
    if not c.streams.audio:
        return np.zeros((2, n), np.float32)
    rs = av.AudioResampler(format="fltp", layout="stereo", rate=SR)
    x = np.concatenate([r.to_ndarray() for f in c.decode(audio=0) for r in rs.resample(f)], axis=1)
    c.close()
    return np.pad(x, ((0, 0), (0, max(0, n - x.shape[1]))))[:, :n].astype(np.float32)


def lut_esle(src, ref):
    lut = np.zeros((3, 256), np.uint8)
    for k in range(3):
        hs = np.bincount(src[..., k].ravel(), minlength=256).cumsum() / src[..., k].size
        hr = np.bincount(ref[..., k].ravel(), minlength=256).cumsum() / ref[..., k].size
        lut[k] = np.clip(np.searchsorted(hr, hs), 0, 255)
    return lut


def uygula(im, lut):
    return np.stack([lut[k][im[..., k]] for k in range(3)], axis=-1)


fark = lambda a, b: float(np.mean(np.abs(a.astype(np.float32) - b.astype(np.float32))))

# Sondaki uzun durgunluğu kırpma (2026-12-12, kullanıcı: "gereksiz uzun boşluk israf"). Geçici, temkinli eşikler:
DURGUN_HAREKET = 0.45     # 1 sn pencerede ortalama ardışık kare farkı (gri, 1/4 çözünürlük) bunun altındaysa durgun
DURGUN_SES = 2.0          # 1 sn ses düzeyi, parçanın sessiz ortam düzeyinin bu katından azsa sessiz
KIRP_ESIK_S = 3.0         # sondaki durgun+sessiz bölüm bundan uzunsa (kullanıcı: 2–3 sn sakinleşme yeter)
KIRP_BIRAK_S = 2.0        # bu kadarı bırakılır


def sondaki_durgunluk(F, x, fps):
    """Parça sonundaki kesintisiz 'durgun ve sessiz' bölümün süresi (sn). F: RGB kareler, x: (2, n) ses."""
    g = [cv2.cvtColor(f[::4, ::4], cv2.COLOR_RGB2GRAY).astype(np.float32) for f in F]
    d = np.array([0.0] + [float(np.mean(np.abs(g[i] - g[i - 1]))) for i in range(1, len(g))])
    w = int(round(fps))
    sec = len(F) // w
    hareket = [d[s * w:(s + 1) * w].mean() for s in range(sec)]
    spr = x.shape[1] / max(1, len(F)) * w
    ses = [float(np.sqrt(np.mean(x[:, int(s * spr):int((s + 1) * spr)] ** 2)) + 1e-9) for s in range(sec)]
    taban = float(np.percentile(ses, 20))
    n = 0
    for s in range(sec - 1, -1, -1):
        if hareket[s] < DURGUN_HAREKET and ses[s] < DURGUN_SES * taban:
            n += 1
        else:
            break
    return float(n)
rms = lambda x: float(np.sqrt(np.mean(x ** 2)) + 1e-9)


def ecc(a, b):
    ga = cv2.cvtColor(a, cv2.COLOR_RGB2GRAY).astype(np.float32)
    gb = cv2.cvtColor(b, cv2.COLOR_RGB2GRAY).astype(np.float32)
    W = np.eye(2, 3, dtype=np.float32)
    try:
        _, W = cv2.findTransformECC(ga, gb, W, cv2.MOTION_AFFINE, (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 200, 1e-6), None, 5)
        return dict(olcek_x=round(float(W[0, 0]), 4), olcek_y=round(float(W[1, 1]), 4), kayma_px=[round(float(W[0, 2]), 1), round(float(W[1, 2]), 1)])
    except cv2.error:
        return None


def birlestir(cikis, parcalar):
    tum, sesler, rapor, fps = [], [], dict(parcalar=parcalar, ek_yerleri=[]), None
    for i, p in enumerate(parcalar):
        F, f = video_kareleri(p)
        fps = fps or f
        if f != fps or F[0].shape != (tum[0].shape if tum else F[0].shape):
            raise SystemExit(f"parça {i + 1}: fps/boyut uyuşmuyor ({f}, {F[0].shape})")
        x = ses(p, int(round(len(F) / f * SR)))
        # Sondaki uzun durgun+sessiz bölümü kısalt. Sonraki parça bu parçanın son karesinden başladığı için, kalan son
        # kare o son kareye çok yakındır (durgun bölüm) ve ek yeri bozulmaz.
        durgun = sondaki_durgunluk(F, x, f)
        kirp = 0
        if durgun > KIRP_ESIK_S:
            kirp = int((durgun - KIRP_BIRAK_S) * f)
            F = F[:len(F) - kirp]
            x = x[:, :int(round(len(F) / f * SR))]
        rapor.setdefault("kirpma", []).append(dict(parca=i + 1, sondaki_durgun_s=durgun, kirpilan_s=round(kirp / f, 2)))
        if i:
            son = tum[-1]
            lut = lut_esle(F[0], son)
            onceki_ses = sesler[-1]
            F2 = [uygula(k, lut) for k in F]
            normal = float(np.mean([fark(F[j], F[j - 1]) for j in range(1, min(25, len(F)))]))
            rapor["ek_yerleri"].append(dict(
                saniye=round(sum(len(s[0]) for s in sesler) / SR, 3), kare_farki_once=round(fark(son, F[0]), 2),
                kare_farki_sonra=round(fark(son, F2[0]), 2), normal_kare_farki=round(normal, 2), ecc=ecc(son, F2[0]),
                renk_ortanca_once=[int(np.median(F[0][..., c])) for c in range(3)],
                renk_ortanca_hedef=[int(np.median(son[..., c])) for c in range(3)],
                ses_duzeyi_orani=round(rms(x[:, :SR // 2]) / rms(onceki_ses[:, -SR // 2:]), 2)))
            F = F2
            g = int(0.02 * SR)
            sesler[-1][:, -g:] *= np.linspace(1, 0, g)
            x[:, :g] *= np.linspace(0, 1, g)
        tum += F
        sesler.append(x)
    audio = np.concatenate(sesler, axis=1)
    H, W = tum[0].shape[:2]
    out = av.open(cikis, "w")
    ov = out.add_stream("h264", rate=fps)
    ov.width, ov.height, ov.pix_fmt = W, H, "yuv420p"
    ov.options = {"crf": "18", "preset": "medium"}
    oa = out.add_stream("aac", rate=SR)
    oa.layout = "stereo"
    for i, im in enumerate(tum):
        vf = av.VideoFrame.from_ndarray(im, format="rgb24")
        vf.pts, vf.time_base = i, Fraction(1, fps)
        for pk in ov.encode(vf):
            out.mux(pk)
    for k in range(0, audio.shape[1], 1024):
        af = av.AudioFrame.from_ndarray(np.ascontiguousarray(audio[:, k:k + 1024]), format="fltp", layout="stereo")
        af.sample_rate, af.pts = SR, k
        for pk in oa.encode(af):
            out.mux(pk)
    for s in (ov, oa):
        for pk in s.encode():
            out.mux(pk)
    out.close()
    rapor.update(cikis=cikis, kare=len(tum), sure_s=round(len(tum) / fps, 3), fps=fps, boyut=[W, H])
    json.dump(rapor, open(cikis.rsplit(".", 1)[0] + ".json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return rapor


if __name__ == "__main__":
    r = birlestir(sys.argv[1], sys.argv[2:])
    print(json.dumps(r, ensure_ascii=False, indent=1))
