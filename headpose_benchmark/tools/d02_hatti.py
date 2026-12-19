"""
D02 hattı (prototip, GPU): yetişkinin işaret ettiği tarafa çocuğun yönelmesi — tek komut.

Her karede aynı anda:
  - RTMW ile yetişkinin iskeleti → işaret tetiği (kolun tam uzandığı an) ve yönü (common/d02.py),
  - çocuk takip motoru (SCRFD + ViT yaş + Stride4 ONNX baş pozu) → çocuğun baş pozu.
Sonra: d01_kinematics (tetik = çağrı) ile baş dönüşü; dönüşün işaret tarafına olup olmadığı yaw ile kontrol edilir.

Kullanım:
  python tools/d02_hatti.py --video V.mp4 --out-dir OUT [--pose stride4_onnx|raw] [--window 10]
Yalnız ölçümdür; tipik/atipik sınıflaması yapmaz. Eşikler mühendislik parametresidir; klinik tanı aracı değildir.
"""
import argparse
import json
import os
import sys
import time

try:  # ONNX Runtime'ın cuDNN takımı PyTorch'tan önce yüklenir (bkz. research/d01/automatic_call.py)
    import onnxruntime as _ort
    if hasattr(_ort, "preload_dlls"):
        _ort.preload_dlls()
except Exception:
    pass

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from common.d01_kinematics import evaluate_d01_turn_metrics  # noqa: E402
from common.d02 import arm_signal, detect_pointing, evaluate_d02_response  # noqa: E402
from estimators.child_target import ChildSelector  # noqa: E402
from estimators.rtmw_people import RTMWPeople  # noqa: E402
from tools.cocuk_takip_motoru import build_estimator, track_child  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description="D02: işaret takibi (RTMW + çocuk baş pozu)")
    ap.add_argument("--video", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--pose", choices=["stride4_onnx", "raw"], default="stride4_onnx")
    ap.add_argument("--window", type=float, default=10.0, help="tetikten sonra yönelim aranacak süre (sn; KB pilot penceresi)")
    ap.add_argument("--no-page", action="store_true", help="PaGE bakış hedefi ölçümünü atla")
    ap.add_argument("--ortak", default=None, help="ortak çıkarım klasörü (iskelet, baş pozu, PaGE önbelleği)")
    args = ap.parse_args()
    os.makedirs(args.out_dir, exist_ok=True)
    t_all = time.perf_counter()

    cap = cv2.VideoCapture(args.video)
    fps = cap.get(cv2.CAP_PROP_FPS) or 24.0
    fw, fh = int(cap.get(3)), int(cap.get(4))

    signals, skel = [], dict(adult=[], child=[])
    rtmw_s = [0.0]
    if args.ortak and args.pose == "stride4_onnx":
        # Ortak çıkarım kaydı: iskelet + baş pozu yeniden hesaplanmaz (yoksa bir kez hesaplanıp yazılır)
        cap.release()
        from tools.ortak_cikarim import core, pose_results, skel_or_none
        t = time.perf_counter()
        d = core(args.video, args.ortak)
        load_s = time.perf_counter() - t
        skel = dict(adult=list(d["adult"]), child=list(d["child"]))
        signals = [arm_signal(skel_or_none(a)) for a in d["adult"]]
        results, events, counts = pose_results(d), d["events"], d["counts"]
        tm = {k: 0.0 for k in ("pose_s", "select_s", "guard_s")}
    else:
        t = time.perf_counter()
        selector = ChildSelector()
        people = RTMWPeople(selector)
        est = build_estimator(args.pose)
        load_s = time.perf_counter() - t

        def on_frame(i, frame):
            t0 = time.perf_counter()
            p = people(frame, i)
            rtmw_s[0] += time.perf_counter() - t0
            signals.append(arm_signal(p["adult"]))
            for k in ("adult", "child"):
                skel[k].append(np.full((133, 2), np.nan) if p[k] is None else p[k])

        results, events, counts, tm = track_child(cap, fps, fw, fh, selector, est, on_frame=on_frame)
        cap.release()

    trigger = detect_pointing(signals, fps)
    calls = [] if trigger.get("trigger_s") is None else [dict(name="Isaret", start_s=trigger["trigger_s"],
                                                              end_s=trigger.get("point_end_s") or trigger["trigger_s"])]
    turn = evaluate_d01_turn_metrics(results, fps=fps, calls=calls)
    times = [r.metadata.get("decoder_time_s", i / fps) for i, r in enumerate(results)]
    yaws = [r.yaw if r.rotation_matrix is not None else None for r in results]
    resp = evaluate_d02_response(trigger, yaws, times, turn["d01_events"], window_s=args.window)
    total_s = time.perf_counter() - t_all
    n = len(results)

    np.savez_compressed(os.path.join(args.out_dir, "iskelet.npz"), adult=np.array(skel["adult"]),
                        child=np.array(skel["child"]), t=np.array(times), yaw=np.array([np.nan if y is None else y for y in yaws]))
    # Bakış hedefi (PaGE): işaretten sonra çocuk hedefe mi, parmağa mı, yetişkine mi bakıyor (kart ölçütleri)
    bakis = None
    if not args.no_page and trigger.get("trigger_s") is not None:
        from common.d02 import gaze_targets
        from common.gaze_track import page_track
        t = time.perf_counter()
        track = page_track(args.video, np.array(skel["adult"]), np.array(skel["child"]), every=3,
                           cache=os.path.join(args.ortak or args.out_dir, "bakis_page.npz"))
        bakis = gaze_targets(track, np.array(skel["adult"]), fps, trigger)
        page_s = round(time.perf_counter() - t, 2)
    total_s = time.perf_counter() - t_all
    out = dict(
        video=os.path.basename(args.video), video_path=os.path.abspath(args.video), frames=n, fps=fps,
        tetik=trigger, yonelim=resp, bakis_hedefi=bakis,
        cocuk_bas_olaylari={k: turn["d01_events"].get(k) for k in ("bakti_s", "durdu_s", "zirve_sapma_deg", "durum")},
        timings_s=dict(load_s=round(load_s, 2), rtmw_s=round(rtmw_s[0], 2), pose_s=round(tm["pose_s"], 2),
                       select_s=round(tm["select_s"], 2), guard_s=round(tm["guard_s"], 2), total_s=round(total_s, 2),
                       per_frame_ms=round(1000 * (total_s - load_s) / max(1, n), 1)),
        counts=dict(valid_pose=sum(1 for y in yaws if y is not None), adult_skeleton=sum(1 for s in signals if np.isfinite(s["ext"])),
                    **counts),
        events=events,
    )
    json.dump(out, open(os.path.join(args.out_dir, "sonuc.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("tetik:", {k: trigger.get(k) for k in ("status", "arm_raise_s", "trigger_s", "point_end_s", "side")})
    print("baş:", out["cocuk_bas_olaylari"])
    print("yönelim:", resp)
    print("bakış hedefi:", bakis)
    print("süre:", out["timings_s"])


if __name__ == "__main__":
    main()
