"""
D07 hattı (prototip): yetişkin gülümser → çocuğun gülümsemeyle karşılık vermesi — tek komut.

Her karede RTMW (GPU) ile iki kişinin iskeleti ve rolleri; yüzler RTMW yüz noktalarından kırpılır, MediaPipe
Face Landmarker (ifade katsayıları; Windows'ta CPU) ile gülümseme puanı → common/d07.py.
Kullanım:  python tools/d07_hatti.py --video V.mp4 --out-dir OUT [--window 10] [--plot] [--reuse]
Yalnız ölçümdür; tipik/atipik sınıflaması yapmaz. Eşikler mühendislik parametresidir; klinik tanı aracı değildir.
"""
import argparse
import json
import os
import sys
import time

try:
    import onnxruntime as _ort
    if hasattr(_ort, "preload_dlls"):
        _ort.preload_dlls()
except Exception:
    pass

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from common import d07  # noqa: E402

# Model klasörü NOROGELISIM_MODELS ortam değişkeniyle değiştirilebilir; varsayılan yerel GPU kurulumu.
MODELS_ROOT = os.environ.get("NOROGELISIM_MODELS", r"C:\Norogelisim_GPU\models")
FACE_MODEL = os.environ.get("FACE_LANDMARKER_TASK", os.path.join(MODELS_ROOT, "mediapipe", "face_landmarker.task"))


class SmileScorer:
    def __init__(self):
        import mediapipe as mp
        from mediapipe.tasks.python import BaseOptions, vision
        self.mp = mp
        self.lm = vision.FaceLandmarker.create_from_options(vision.FaceLandmarkerOptions(
            base_options=BaseOptions(model_asset_path=FACE_MODEL), running_mode=vision.RunningMode.IMAGE,
            output_face_blendshapes=True, num_faces=1, min_face_detection_confidence=0.3))

    def __call__(self, frame, box) -> float:
        if box is None:
            return float("nan")
        h, w = frame.shape[:2]
        x1, y1, x2, y2 = [int(round(v)) for v in box]
        x1, y1, x2, y2 = max(0, x1), max(0, y1), min(w, x2), min(h, y2)
        if x2 - x1 < 24 or y2 - y1 < 24:
            return float("nan")
        crop = cv2.resize(frame[y1:y2, x1:x2], (256, 256))
        img = self.mp.Image(image_format=self.mp.ImageFormat.SRGB, data=cv2.cvtColor(crop, cv2.COLOR_BGR2RGB))
        r = self.lm.detect(img)
        if not r.face_blendshapes:
            return float("nan")
        bs = {c.category_name: c.score for c in r.face_blendshapes[0]}
        return float((bs.get("mouthSmileLeft", 0.0) + bs.get("mouthSmileRight", 0.0)) / 2)


def shift_event_times(r, offset):
    """Bölüm içi zamanları video zamanına çevirir."""
    if offset == 0:
        return
    for key in ("cocuk_gulumseme_s", "ilk_bakis_s"):
        if r.get(key) is not None:
            r[key] = round(r[key] + offset, 3)
    for e in r["yetiskin_olaylari"] + r["cocuk_olaylari"]:
        for k in ("onset_s", "cross_s", "end_s"):
            if e.get(k) is not None:
                e[k] = round(e[k] + offset, 3)


def main():
    ap = argparse.ArgumentParser(description="D07: gülümsemeye karşılık (RTMW + MediaPipe ifade katsayıları)")
    ap.add_argument("--video", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--window", type=float, default=10.0)
    ap.add_argument("--plot", action="store_true")
    ap.add_argument("--reuse", action="store_true", help="out-dir'deki gulumseme.npz varsa puanları yeniden hesaplama")
    ap.add_argument("--ortak", default=None, help="ortak çıkarım klasörü (iskelet, baş pozu, PaGE önbelleği)")
    ap.add_argument("--segment", action="append", default=[],
                    help="ayrı değerlendirilecek zaman aralığı 'baş,bitiş' (sn); birden çok verilebilir (birleştirilmiş videolar)")
    ap.add_argument("--look", choices=["page", "head"], default="page",
                    help="'çocuk yetişkine bakıyor' kararı: PaGE bakış hedefi (varsayılan; ChildPlay'de en iyisi) "
                         "ya da eski baş yönü kuralı")
    ap.add_argument("--page-every", type=int, default=3, help="PaGE'in çalıştırılacağı kare aralığı (3 → ~8 Hz)")
    args = ap.parse_args()
    os.makedirs(args.out_dir, exist_ok=True)
    t_all = time.perf_counter()
    cap = cv2.VideoCapture(args.video)
    fps = cap.get(cv2.CAP_PROP_FPS) or 24.0
    npz = os.path.join(args.out_dir, "gulumseme.npz")
    tm = dict(rtmw_s=0.0, smile_s=0.0)
    if args.reuse and os.path.exists(npz):
        z = np.load(npz)
        sa, sc = list(z["adult"]), list(z["child"])
        yaws = [None if not np.isfinite(v) else float(v) for v in z["yaw"]]
        pitches = [None if not np.isfinite(v) else float(v) for v in z["pitch"]]
        side = [None if v == 0 else int(v) for v in z["side"]]
        dec = lambda arr: {i: (None if v < 0 else bool(v)) for i, v in enumerate(arr) if v != -2}
        page_c, page_a = (dec(z["page_child"]), dec(z["page_adult"])) if "page_child" in z else ({}, {})
        load_s = 0.0
    elif args.ortak:
        # Ortak çıkarım kaydı: iskelet, baş pozu ve PaGE yeniden hesaplanmaz; yalnız Face Landmarker kareleri gezer
        from common.gaze_track import decisions, in_box, page_track, _box_ok
        from tools.ortak_cikarim import core, skel_or_none
        t = time.perf_counter()
        d = core(args.video, args.ortak)
        scorer = SmileScorer()
        load_s = time.perf_counter() - t
        A, C = d["adult"], d["child"]
        n0 = len(C)
        sa, sc, side = [], [], []
        geo = dict(al=[], aw=[], cl=[], cw=[])
        i = 0
        while i < n0:
            ok, frame = cap.read()
            if not ok:
                break
            ka, kc = skel_or_none(A[i]), skel_or_none(C[i])
            t0 = time.perf_counter()
            ba, bc = d07.face_box(ka), d07.face_box(kc)
            sa.append(scorer(frame, ba)); sc.append(scorer(frame, bc))
            for who, kk in (("a", ka), ("c", kc)):
                lft, wid = d07.mouth_geom(kk)
                geo[who + "l"].append(lft); geo[who + "w"].append(wid)
            tm["smile_s"] += time.perf_counter() - t0
            side.append(None if ba is None or bc is None else (1 if (ba[0] + ba[2]) > (bc[0] + bc[2]) else -1))
            i += 1
        t0 = time.perf_counter()
        track = page_track(args.video, A, C, every=args.page_every, cache=os.path.join(args.ortak, "bakis_page.npz"))
        tm["page_s"] = time.perf_counter() - t0
        page_c = decisions(track, "child", lambda f, p, r: in_box(p, r["adult_hb"]) if _box_ok(r["adult_hb"]) else None)
        page_a = decisions(track, "adult", lambda f, p, r: in_box(p, r["child_hb"]) if _box_ok(r["child_hb"]) else None)
        yaws = [None if not np.isfinite(v) else float(v) for v in d["yaw"][:len(sa)]]
        pitches = [None if not np.isfinite(v) else float(v) for v in d["pitch"][:len(sa)]]
        enc = lambda dd: np.array([-2 if i not in dd else (-1 if dd[i] is None else int(dd[i])) for i in range(len(sa))])
        np.savez_compressed(npz, adult=np.array(sa), child=np.array(sc), fps=fps,
                            geo_adult_lift=np.array(geo["al"]), geo_adult_width=np.array(geo["aw"]),
                            geo_child_lift=np.array(geo["cl"]), geo_child_width=np.array(geo["cw"]),
                            yaw=np.array([np.nan if y is None else y for y in yaws]),
                            pitch=np.array([np.nan if y is None else y for y in pitches]),
                            side=np.array([0 if s is None else s for s in side]),
                            page_child=enc(page_c), page_adult=enc(page_a))
    else:
        from estimators.child_target import ChildSelector
        from estimators.rtmw_people import RTMWPeople
        from tools.cocuk_takip_motoru import build_estimator, track_child
        t = time.perf_counter()
        selector = ChildSelector()
        people = RTMWPeople(selector)
        scorer = SmileScorer()
        from estimators.gaze_page import PageGaze, head_box_from_face, looks_at
        page = PageGaze()
        est = build_estimator("stride4_onnx")
        load_s = time.perf_counter() - t
        sa, sc, side = [], [], []
        geo = dict(al=[], aw=[], cl=[], cw=[])   # ağız geometrisi (yedek gülümseme puanı için)
        page_c, page_a = {}, {}          # örnek kare → çocuk yetişkine / yetişkin çocuğa bakıyor mu
        tm["page_s"] = 0.0

        def on_frame(i, frame):
            t0 = time.perf_counter(); p = people(frame, i); tm["rtmw_s"] += time.perf_counter() - t0
            t0 = time.perf_counter()
            ba, bc = d07.face_box(p["adult"]), d07.face_box(p["child"])
            sa.append(scorer(frame, ba)); sc.append(scorer(frame, bc))
            for who, kk in (("a", p["adult"]), ("c", p["child"])):
                lft, wid = d07.mouth_geom(kk)
                geo[who + "l"].append(lft); geo[who + "w"].append(wid)
            tm["smile_s"] += time.perf_counter() - t0
            # yetişkin, çocuğun görüntüde sağında mı (+1) solunda mı (-1)
            side.append(None if ba is None or bc is None else (1 if (ba[0] + ba[2]) > (bc[0] + bc[2]) else -1))
            if i % args.page_every == 0:     # PaGE bakış hedefi (seyrek örnek; arası doldurulup yumuşatılır)
                t0 = time.perf_counter()
                hc, ha = head_box_from_face(p["child"]), head_box_from_face(p["adult"])
                g_c, g_a = page(frame, [hc, ha])
                page_c[i], page_a[i] = looks_at(g_c, ha), looks_at(g_a, hc)
                tm["page_s"] += time.perf_counter() - t0

        fw, fh = int(cap.get(3)), int(cap.get(4))
        results, _, _, ttm = track_child(cap, fps, fw, fh, selector, est, on_frame=on_frame)
        tm["pose_s"] = ttm["pose_s"]
        yaws = [r.yaw if r.rotation_matrix is not None else None for r in results]
        pitches = [r.pitch if r.rotation_matrix is not None else None for r in results]
        np.savez_compressed(npz, adult=np.array(sa), child=np.array(sc), fps=fps,
                            geo_adult_lift=np.array(geo["al"]), geo_adult_width=np.array(geo["aw"]),
                            geo_child_lift=np.array(geo["cl"]), geo_child_width=np.array(geo["cw"]),
                            yaw=np.array([np.nan if y is None else y for y in yaws]),
                            pitch=np.array([np.nan if y is None else y for y in pitches]),
                            side=np.array([0 if s is None else s for s in side]),
                            # PaGE örnekleri: -2 örneklenmedi, -1 ölçülemedi, 0 bakmıyor, 1 bakıyor
                            page_child=np.array([-2 if i not in page_c else (-1 if page_c[i] is None else int(page_c[i])) for i in range(len(sa))]),
                            page_adult=np.array([-2 if i not in page_a else (-1 if page_a[i] is None else int(page_a[i])) for i in range(len(sa))]))
    cap.release()
    n = len(sa)
    # Face Landmarker'ın ölçemediği (profil) karelerde ağız geometrisinden yedek puan
    zz = np.load(npz)
    mp_a, mp_c = int(np.isfinite(sa).sum()), int(np.isfinite(sc).sum())
    if "geo_adult_lift" in zz.files:
        sa = d07.merge_smile(sa, d07.geometry_scores(zz["geo_adult_lift"], zz["geo_adult_width"]))
        sc = d07.merge_smile(sc, d07.geometry_scores(zz["geo_child_lift"], zz["geo_child_width"]))
    from common.d02 import YAW_SIGN_IMAGE_RIGHT
    from estimators.gaze_page import fill_and_smooth
    looking_head = d07.looking_at_adult(yaws, side, YAW_SIGN_IMAGE_RIGHT, pitches)
    half = max(1, int(round(0.3 * fps)))                    # ±0,3 sn çoğunluk oyu (ChildPlay'de kesinliği artırdı)
    looking_page = fill_and_smooth(page_c, n, half) if page_c else [None] * n
    adult_looking = fill_and_smooth(page_a, n, half) if page_a else [None] * n
    looking = {"head": looking_head, "page": looking_page}[args.look]
    segments = [tuple(map(float, s.split(","))) for s in args.segment] or [(0.0, n / fps)]
    seg_results = []
    for a0, a1 in segments:
        i0, i1 = int(round(a0 * fps)), min(n, int(round(a1 * fps)))
        r = d07.evaluate_d07(sa[i0:i1], sc[i0:i1], fps, window_s=args.window, looking=looking[i0:i1])
        shift_event_times(r, a0)
        r["bolum_s"] = [a0, a1]
        r["bakis_yontemi"] = args.look
        # Bilgi: çocuğun gülümsemesi çevresinde (±0,5 sn) karşılıklı bakış (çocuk→yetişkin VE yetişkin→çocuk) oranı
        if r.get("cocuk_gulumseme_s") is not None and args.look == "page":
            k0 = int(round(r["cocuk_gulumseme_s"] * fps))
            pairs = [(looking_page[i], adult_looking[i]) for i in range(max(0, k0 - int(0.5 * fps)), min(n, k0 + int(0.5 * fps) + 1))
                     if looking_page[i] is not None and adult_looking[i] is not None]
            r["karsilikli_bakis_orani"] = None if not pairs else round(sum(1 for a, b in pairs if a and b) / len(pairs), 2)
        seg_results.append(r)
    res = seg_results[0]
    total_s = time.perf_counter() - t_all
    out = dict(video=os.path.basename(args.video), video_path=os.path.abspath(args.video), frames=n, fps=fps,
               d07=res if len(seg_results) == 1 else seg_results,
               counts=dict(adult_scored=int(np.isfinite(sa).sum()), child_scored=int(np.isfinite(sc).sum()),
                           adult_facelandmarker=mp_a, child_facelandmarker=mp_c,
                           child_yaw=sum(1 for y in yaws if y is not None), looking_frames=sum(1 for v in looking if v)),
               timings_s=dict(load_s=round(load_s, 2), **{k: round(v, 2) for k, v in tm.items()}, total_s=round(total_s, 2),
                              per_frame_ms=round(1000 * (total_s - load_s) / max(1, n), 1)))
    json.dump(out, open(os.path.join(args.out_dir, "sonuc.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    if args.plot:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        ts = np.arange(n) / fps
        fig, ax = plt.subplots(figsize=(12, 2.6))
        ax.plot(ts, sa, color="#dc2626", lw=0.6, alpha=0.35); ax.plot(ts, d07._smooth(sa), color="#dc2626", lw=1.3, label="yetişkin gülümseme")
        ax.plot(ts, sc, color="#16a34a", lw=0.6, alpha=0.35); ax.plot(ts, d07._smooth(sc), color="#16a34a", lw=1.3, label="çocuk gülümseme")
        for y in (d07.SMILE_ON, d07.SMILE_OFF):
            ax.axhline(y, color="#9ca3af", ls="--", lw=0.8)
        for r in seg_results:
            for e in r["yetiskin_olaylari"]:
                ax.axvline(e["onset_s"], color="#dc2626", lw=1, ls=":")
            for e in r["cocuk_olaylari"]:
                ax.axvline(e["onset_s"], color="#16a34a", lw=1, ls=":")
        lk = np.array([np.nan if v is None else (0.04 if v else np.nan) for v in looking_head])
        ax.plot(ts, lk, color="#2563eb", lw=4, solid_capstyle="butt", label="bakıyor (baş yönü)")
        lg = np.array([np.nan if v is None else (0.10 if v else np.nan) for v in looking_page])
        ax.plot(ts, lg, color="#7c3aed", lw=4, solid_capstyle="butt", label="bakıyor (PaGE)")
        ax.set_ylim(0, 1); ax.set_xlabel("Zaman (s)"); ax.grid(alpha=0.25); ax.legend(fontsize=7, loc="upper right")
        ax.set_title(f"{out['video']} — {res['gecerlilik']} / {res['karsilik']}", fontsize=9)
        fig.tight_layout(); fig.savefig(os.path.join(args.out_dir, "gulumseme.png"), dpi=90)
    for r in seg_results:
        print("d07", r["bolum_s"], {k: r.get(k) for k in ("gecerlilik", "karsilik", "tepki_gecikmesi_s", "uyaranda_bakiyor",
                                                          "uyaranda_bakis_orani", "ilk_bakis_s", "bakistan_gulumsemeye_s",
                                                          "karsilikli_bakis_orani", "notlar")})
        print("   uyaran:", r["uyaran"] and r["uyaran"]["onset_s"], "| çocuk gülümsemeleri:",
              [(e["onset_s"], e["peak"]) for e in r["cocuk_olaylari"]])
    print("ölçülen kare y/ç:", out["counts"], "| süre:", out["timings_s"])


if __name__ == "__main__":
    main()
