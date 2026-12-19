"""
D06 hattı (prototip, GPU): yetişkinin el çırpma modeli → çocuğun taklidi — tek komut.

Her karede RTMW ile iki kişinin iskeleti (roller yüz + yaş sınıflandırıcıyla), kişi başına el aralığı → common/d06.py.
Kullanım:  python tools/d06_hatti.py --video V.mp4 --out-dir OUT [--window 10] [--plot]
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
from common.d06 import adult_to_child_hands, evaluate_d06, hand_gap  # noqa: E402
from estimators.child_target import ChildSelector  # noqa: E402
from estimators.rtmw_people import RTMWPeople  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description="D06: el çırpma taklidi (RTMW)")
    ap.add_argument("--video", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--window", type=float, default=10.0, help="model sunumundan sonra taklit aranacak süre (sn)")
    ap.add_argument("--plot", action="store_true", help="el aralığı grafiği yaz")
    ap.add_argument("--reuse", action="store_true", help="out-dir'deki iskelet.npz varsa yeniden hesaplamadan kullan")
    ap.add_argument("--ortak", default=None, help="ortak çıkarım klasörü (iskeletler oradan okunur)")
    ap.add_argument("--verbal-word", default=None, help="sözel davet sözcüğü (ör. Alkış); verilirse denemeler sözel destekli/sessiz ayrılır")
    ap.add_argument("--audio-model", default=None, help="faster-whisper model klasörü (sözel davet için)")
    args = ap.parse_args()
    os.makedirs(args.out_dir, exist_ok=True)
    t_all = time.perf_counter()
    cap = cv2.VideoCapture(args.video)
    fps = cap.get(cv2.CAP_PROP_FPS) or 24.0
    t = time.perf_counter()
    reuse = args.reuse and os.path.exists(os.path.join(args.out_dir, "iskelet.npz"))
    people = None if (reuse or args.ortak) else RTMWPeople(ChildSelector())
    load_s = time.perf_counter() - t

    npz = os.path.join(args.out_dir, "iskelet.npz")
    if args.ortak:   # ortak çıkarım kaydı (yoksa bir kez hesaplanıp yazılır)
        from tools.ortak_cikarim import core
        d = core(args.video, args.ortak)
        adults, childs = list(d["adult"]), list(d["child"])
    elif args.reuse and os.path.exists(npz):  # eşik ayarı için: iskeletleri yeniden hesaplamadan kullan
        z = np.load(npz)
        adults, childs = list(z["adult"]), list(z["child"])
    else:
        adults, childs = [], []
        i = 0
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            p = people(frame, i)
            nan = np.full((133, 2), np.nan)
            adults.append(nan if p["adult"] is None else p["adult"]); childs.append(nan if p["child"] is None else p["child"])
            i += 1
        np.savez_compressed(npz, adult=np.array(adults), child=np.array(childs), fps=fps)
    cap.release()
    i = len(adults)
    ag = [hand_gap(a) for a in adults]
    cg = [hand_gap(c) for c in childs]
    hd = [adult_to_child_hands(a, c) for a, c in zip(adults, childs)]
    res = evaluate_d06(ag, cg, fps, help_dist=hd, window_s=args.window)
    # Çoklu deneme + sözel davet (isteğe bağlı): sesten davet sözcüğünün geçtiği anlar (aday → whisper doğrulama)
    verbal = []
    if args.verbal_word and args.audio_model:
        from faster_whisper import WhisperModel
        from faster_whisper.audio import decode_audio
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "research", "d01"))
        from automatic_call import normalize
        from common.call_spotting import spot_calls, whisper_transcriber
        wm = WhisperModel(args.audio_model, device="cuda", compute_type="float16")
        sp = spot_calls(decode_audio(args.video, sampling_rate=16000), args.verbal_word, whisper_transcriber(wm), normalize)
        verbal = [c["startS"] for c in sp.get("calls", []) if c.get("status") == "accepted"]
    from common.d06 import evaluate_d06_trials
    trials = evaluate_d06_trials(ag, cg, fps, help_dist=hd, window_s=args.window, verbal_times=verbal)
    total_s = time.perf_counter() - t_all
    out = dict(video=os.path.basename(args.video), video_path=os.path.abspath(args.video), frames=i, fps=fps, d06=res,
               d06_denemeler=trials["denemeler"], sozel_davet_anlari_s=verbal,
               timings_s=dict(load_s=round(load_s, 2), total_s=round(total_s, 2),
                              per_frame_ms=round(1000 * (total_s - load_s) / max(1, i), 1)),
               counts=dict(adult_gap_frames=int(np.isfinite(ag).sum()), child_gap_frames=int(np.isfinite(cg).sum())))
    json.dump(out, open(os.path.join(args.out_dir, "sonuc.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    np.savez_compressed(os.path.join(args.out_dir, "el_araligi.npz"), adult=np.array(ag), child=np.array(cg), help=np.array(hd), fps=fps)
    if args.plot:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from common import d06
        ts = np.arange(i) / fps
        fig, ax = plt.subplots(figsize=(11, 2.6))
        ax.plot(ts, ag, color="#dc2626", lw=1.1, label="yetişkin el aralığı")
        ax.plot(ts, cg, color="#16a34a", lw=1.1, label="çocuk el aralığı")
        for y in (d06.OPEN_GAP, d06.CLOSE_GAP):
            ax.axhline(y, color="#9ca3af", ls="--", lw=0.8)
        for tt in res["yetiskin"]["claps"]:
            ax.axvline(tt, color="#dc2626", lw=0.8, alpha=0.6)
        for tt in res["cocuk"]["claps"]:
            ax.axvline(tt, color="#16a34a", lw=0.8, alpha=0.6)
        ax.set_title(f"{out['video']} — {res['gecerlilik']} / {res['taklit']}", fontsize=9)
        ax.set_xlabel("Zaman (s)"); ax.set_ylabel("omuz genişliği"); ax.legend(fontsize=7); ax.grid(alpha=0.25)
        fig.tight_layout(); fig.savefig(os.path.join(args.out_dir, "el_araligi.png"), dpi=90)
    print("d06:", {k: res[k] for k in ("gecerlilik", "model_sunumu", "taklit", "cocuk_ilk_cirpma_s", "sunum_sonrasi_gecikme_s", "notlar")})
    print("çırpmalar: yetişkin", res["yetiskin"]["claps"], "| çocuk", res["cocuk"]["claps"],
          "| en küçük aralık y/ç:", res["yetiskin"]["min_gap"], res["cocuk"]["min_gap"])
    for tr in trials["denemeler"]:
        print("deneme:", {k: tr[k] for k in ("deneme", "kosul", "model_baslangic_s", "model_bitis_s", "sozel_davet_s",
                                              "taklit", "cocuk_ilk_cirpma_s", "gecikme_s", "gecerlilik", "notlar")})
    print("süre:", out["timings_s"])


if __name__ == "__main__":
    main()
