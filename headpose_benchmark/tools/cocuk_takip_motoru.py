"""
Çocuk takip motoru (prototip, GPU): "bir kez seç → yalnız çocuğu takip et → kopunca yeniden tanı".

1. Seçim: SCRFD tüm karede yüzleri bulur, ViT yaş sınıflandırıcı çocuğu seçer (kullanıcı dokunuşu gerekmez).
2. Takip: çocuğun yüzü çevresinde kare bir bölge (ROI); baş pozu bizim Stride4 ONNX (FaceMesh + KP köprüsü +
   6DRepNet360 GPU) ya da Raw (FaceMesh + KP) modeliyle yalnız bu bölgede hesaplanır.
3. Koruma: her `--guard-every` karede bölgedeki yüzler sayılır; ikinci yüz varsa takip edilen yüzün hâlâ çocuk
   olduğu ViT ile doğrulanır, değilse çocuk yeniden seçilir. Yüz bölge kenarına kayarsa bölge yeniden ortalanır;
   `--lost-frames` boyunca yüz yoksa çocuk tüm karede yeniden aranır.
4. Çıktı: mevcut d01_kinematics (dönüş + baktı/durdu/geri döndü) — diğer modellerle doğrudan karşılaştırılabilir.

Kullanım:
  python tools/cocuk_takip_motoru.py --video V.mp4 --out-dir OUT [--call 0.64,1.16] [--pose stride4_onnx|raw]
         [--labels insan_isaretleri.json]
Eşikler mühendislik parametresidir; klinik tanı aracı değildir.
"""
import argparse
import json
import math
import os
import sys
import time

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from common.types import PoseResult  # noqa: E402
from common.roi import crop_roi_bgr  # noqa: E402
from common.d01_kinematics import evaluate_d01_turn_metrics  # noqa: E402
from estimators.child_target import ChildSelector  # noqa: E402


def iou(a, b):
    x1, y1, x2, y2 = max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])
    inter = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    ua = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / ua if ua > 0 else 0.0


def make_roi(box, frame_w, frame_h, factor=3.0, min_side=256):
    x1, y1, x2, y2 = box
    side = int(min(max(factor * max(x2 - x1, y2 - y1), min_side), frame_w, frame_h))
    cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
    x = int(min(max(0, cx - side / 2), frame_w - side))
    y = int(min(max(0, cy - side / 2), frame_h - side))
    return dict(x=x, y=y, width=side, height=side)


def build_estimator(kind):
    if kind == "raw":
        from estimators.mediapipe_pnp import MediaPipePnpEstimator
        est = MediaPipePnpEstimator(filter_type="none")
    else:
        from estimators.hybrid_estimator import CascadePnpRepNetStridedEstimator
        est = CascadePnpRepNetStridedEstimator(stride=4, backend="onnx")
    if not est.setup():
        raise RuntimeError(f"Poz modeli hazırlanamadı: {kind}")
    return est


def main():
    ap = argparse.ArgumentParser(description="Çocuk takip motoru (SCRFD + ViT yaş + Stride4/Raw baş pozu)")
    ap.add_argument("--video", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--call", default=None,
                    help="seslenme başl,bitiş (sn), örn. 0.64,1.16; birden çok çağrı ';' ile: '1.0,1.5;7.0,7.5'")
    ap.add_argument("--pose", choices=["stride4_onnx", "raw"], default="stride4_onnx")
    ap.add_argument("--guard-every", type=int, default=12, help="ikinci yüz kontrolü aralığı (kare)")
    ap.add_argument("--lost-frames", type=int, default=24, help="bu kadar kare yüz yoksa çocuğu yeniden ara")
    ap.add_argument("--labels", default=None, help="insan_isaretleri.json (isteğe bağlı karşılaştırma)")
    ap.add_argument("--roi-factor", type=float, default=3.0, help="bölge kenarı = yüz boyu x bu katsayı")
    ap.add_argument("--roi-min", type=int, default=256, help="en küçük bölge kenarı (piksel)")
    ap.add_argument("--audio-model", default=None,
                    help="yerel faster-whisper klasörü; verilirse seslenme sesten otomatik bulunur (research/d01/automatic_call)")
    ap.add_argument("--child-name", default=None,
                    help="çocuğun adı (senaryodan/uygulamadan gelir); --audio-model ile birlikte zorunlu")
    ap.add_argument("--age-band", choices=["12-18", "18-24", "24-36"], default=None,
                    help="yaş bandı (çoklu çağrı protokol notları için; sınıflama yapılmaz)")
    ap.add_argument("--window", type=float, default=10.0, help="her denemenin yanıt penceresi (sn; KB 10 sn)")
    ap.add_argument("--call-detect", choices=["spot", "whisper"], default="spot",
                    help="seslenme bulma: 'spot' = sesten aday + whisper doğrulama (kararlı; varsayılan), "
                         "'whisper' = tüm kayıt tek seferde whisper (perde kapılı)")
    ap.add_argument("--ortak", default=None,
                    help="ortak çıkarım klasörü (tools/ortak_cikarim.py): baş pozu oradan okunur, yoksa hesaplanıp yazılır")
    args = ap.parse_args()
    if args.audio_model and not (args.child_name and args.child_name.strip()):
        ap.error("--audio-model kullanılırken --child-name zorunludur (aranacak isim koda sabit değildir)")
    os.makedirs(args.out_dir, exist_ok=True)
    t_all = time.perf_counter()

    cap = cv2.VideoCapture(args.video)
    fps = cap.get(cv2.CAP_PROP_FPS) or 24.0
    fw, fh = int(cap.get(3)), int(cap.get(4))
    nframes = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    duration = nframes / fps if fps else 0.0

    # 1) Ses: görüntü modelleri (PyTorch/ONNX) yüklenmeden ÖNCE çalışır; whisper (ctranslate2) ile ONNX/PyTorch'un
    #    farklı cuDNN kopyalarının karışıp süreci çökertmesini önler (automatic_call tek cuDNN takımını önceden yükler).
    audio = None
    audio_s = 0.0
    pcm = None
    if args.audio_model:
        # Çoklu mod yerel katmanda (common/call_multi); research/d01/automatic_call yalnız tek çağrılık pilot hattı.
        from common.call_multi import detect_calls, resolve_audio_device, normalize
        t = time.perf_counter()
        # Çoklu seslenme: ismin her geçişi ayrı deneme (12–18 ayda 2. çağrı protokolde var; yanıt oranı ölçülür).
        # Kabul kapısında whisper'ın no_speech_prob'u yerine sesin kendisinden kanıt: kelime aralığında perdeli
        # konuşma başlangıcı (common/call_onset; kısa tek kelimelik çağrılarda no_speech_prob güvenilmez).
        pcm = None
        try:
            # ÖNCE ONNX Runtime'ın cuDNN takımı yüklenmeli: faster_whisper paketi içe aktarılınca ctranslate2 kendi
            # cudnn64_9.dll'ini yükler ve süreç çöker ("Could not load symbol cudnnGetLibConfig", 2026-11-22).
            import onnxruntime as _ort
            if hasattr(_ort, "preload_dlls"):
                _ort.preload_dlls()
            from faster_whisper.audio import decode_audio
            from common.call_onset import refine_call
            pcm = decode_audio(os.path.abspath(args.video), sampling_rate=16000)
        except Exception:
            pass
        if args.call_detect == "spot" and pcm is not None:
            # Aday → doğrulama (common/call_spotting): sesten perdeli konuşma parçaları, whisper yalnız bunları
            # ayrı ayrı doğrular (temperature=0) → kararlı ve uydurmasız çağrı sayısı
            from common.call_spotting import spot_calls, whisper_transcriber
            device, compute_type, extra_kw = resolve_audio_device()
            from faster_whisper import WhisperModel
            wm = WhisperModel(os.path.abspath(args.audio_model), device=device, compute_type=compute_type,
                              local_files_only=True, **extra_kw)
            audio = spot_calls(pcm, args.child_name, whisper_transcriber(wm), normalize)
            for c in audio["calls"]:   # zaman zaten perdeyle düzeltildi
                c["refine"] = dict(status=c.get("perde"), startS=c["startS"], endS=c["endS"])
            audio["timings"] = dict(device=device)
            del wm
        else:
            voiced = None if pcm is None else (lambda a, b: refine_call(pcm, 16000, a, b)["status"] == "refined")
            audio = detect_calls(os.path.abspath(args.video), os.path.abspath(args.audio_model), duration,
                                 name=args.child_name, voiced_check=voiced)
        audio_s = time.perf_counter() - t

    # Seslenme zamanı önceliği: elle verilen > sesten otomatik (kabul edildiyse) > bilinmiyor
    calls, call_source = [], "bilinmiyor"
    if args.call:
        for part in args.call.split(";"):
            a, b = [float(v) for v in part.split(",")]
            calls.append(dict(name="Seslenme", start_s=a, end_s=b, kaynak="elle"))
        call_source = "elle"
    elif audio and audio.get("status") == "accepted":
        # Whisper kelime zamanı kaba: her çağrının başlangıcı perdeli konuşmanın ilk anına göre düzeltilir
        t = time.perf_counter()
        sources = set()
        for c in audio.get("calls", []):
            if c["status"] != "accepted":
                continue
            refined = None
            if c.get("gate") == "aday_dogrulama":   # aday→doğrulama zamanı zaten perdeyle düzeltti
                calls.append(dict(name="Seslenme", start_s=c["startS"], end_s=c["endS"],
                                  kaynak="ses_aday_dogrulama"))
                sources.add("ses_aday_dogrulama")
                continue
            if pcm is not None:
                try:
                    refined = refine_call(pcm, 16000, c["startS"], c["endS"])
                except Exception as exc:  # düzeltme başarısızsa whisper zamanı kullanılır
                    refined = dict(status="refine_failed", error=str(exc)[:200])
            c["refine"] = {k: v for k, v in (refined or {}).items() if k in ("status", "startS", "endS", "error")}
            if refined and refined.get("status") == "refined":
                calls.append(dict(name="Seslenme", start_s=refined["startS"],
                                  end_s=max(refined["endS"] or c["endS"], refined["startS"]), kaynak="ses_perde_duzeltmeli"))
                sources.add("ses_otomatik_perde_duzeltmeli")
            else:
                calls.append(dict(name="Seslenme", start_s=c["startS"], end_s=c["endS"], kaynak="ses_whisper"))
                sources.add("ses_otomatik")
        if pcm is not None:
            audio_s += time.perf_counter() - t
        audio["refine"] = (audio.get("calls") or [{}])[0].get("refine")
        call_source = sources.pop() if len(sources) == 1 else "ses_otomatik"
    calls.sort(key=lambda c: c["start_s"])

    # 2) Görüntü modelleri (--ortak verilirse ortak çıkarım kaydından; yoksa bir kez hesaplanıp oraya yazılır)
    if args.ortak and args.pose == "stride4_onnx":
        cap.release()
        from tools.ortak_cikarim import core, pose_results
        t = time.perf_counter()
        d = core(args.video, args.ortak)
        results, events, counts = pose_results(d), d["events"], d["counts"]
        tm = {k: 0.0 for k in ("decode_s", "select_s", "guard_s", "pose_s")}
        tm["ortak_kayit_s"] = time.perf_counter() - t
        load_s = 0.0
    else:
        t = time.perf_counter()
        selector = ChildSelector()
        est = build_estimator(args.pose)
        load_s = time.perf_counter() - t
        results, events, counts, tm = track_child(cap, fps, fw, fh, selector, est, args.guard_every, args.lost_frames,
                                                  args.roi_factor, args.roi_min)
        cap.release()
    t = time.perf_counter()
    # Geriye dönük alanlar ilk çağrıyla (tek çağrılı videolarda önceki sonuçla aynı); denemeler ayrı alanda
    turn = evaluate_d01_turn_metrics(results, fps=fps, calls=calls[:1])
    from common.d01_trials import evaluate_trials
    sel = next((e for e in events if e.get("event") == "child_selected" and e.get("adult_side") is not None), None)
    trials = evaluate_trials(results, fps, calls, window_s=args.window, age_band=args.age_band,
                             adult_side=sel["adult_side"] if sel else None) if calls else None
    kin_s = time.perf_counter() - t
    total_s = time.perf_counter() - t_all
    n = len(results)
    valid = sum(1 for r in results if r.rotation_matrix is not None)
    out = dict(
        video=os.path.basename(args.video), video_path=os.path.abspath(args.video), frames=n, fps=fps, pose_engine=args.pose,
        call_source=call_source,
        audio=None if audio is None else dict(name=audio.get("name"), status=audio.get("status"), code=audio.get("code"), startS=audio.get("startS"),
                                              endS=audio.get("endS"), matchCount=audio.get("matchCount"),
                                              device=(audio.get("timings") or {}).get("device"),
                                              refine=audio.get("refine"), acceptedCount=audio.get("acceptedCount"),
                                              calls=audio.get("calls")),
        timings_s=dict(audio_s=round(audio_s, 2), load_s=round(load_s, 2), **{k: round(v, 2) for k, v in tm.items()},
                       kinematics_s=round(kin_s, 2), total_s=round(total_s, 2),
                       per_frame_ms=round(1000 * (total_s - load_s - audio_s) / max(1, n), 1)),
        counts=dict(valid_pose=valid, no_pose=n - valid, **counts),
        first_turn=dict(onset_s=turn["first_turn_onset_s"], end_s=turn["first_turn_end_s"], end_status=turn["first_turn_end_status"]),
        d01_events=turn["d01_events"], events=events, calls=calls,
        # Seslenme başlangıcından baş dönüşünün başlangıcına geçen süre (ölçüm; sınıflama/yorum değildir)
        tepki_gecikmesi_s=(None if not calls or turn["d01_events"].get("bakti_s") is None
                           else round(turn["d01_events"]["bakti_s"] - calls[0]["start_s"], 3)),
        cagri_denemeleri=trials,
    )
    if args.labels and os.path.exists(args.labels):
        lab = json.load(open(args.labels, encoding="utf-8"))["videolar"].get(os.path.basename(args.video))
        if lab:
            e = turn["d01_events"]
            pairs = [("bakti_s", "bakti_kare"), ("durdu_s", "durdu_kare"),
                     ("geri_donus_baslangic_s", "geri_donus_baslangic_kare"), ("geri_dondu_s", "geri_dondu_kare")]
            out["insana_gore_fark_s"] = {k: (None if e.get(k) is None else round(e[k] - lab[kk] / 24.0, 3)) for k, kk in pairs}
    json.dump(out, open(os.path.join(args.out_dir, "sonuc.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(json.dumps({k: out[k] for k in ("frames", "call_source", "audio", "timings_s", "first_turn")}, ensure_ascii=False))
    print("olaylar:", {k: out["d01_events"].get(k) for k in ("bakti_s", "durdu_s", "geri_donus_baslangic_s", "geri_dondu_s", "durum")})
    print("seslenme:", out["call_source"], calls[0] if calls else None, "| tepki gecikmesi (s):", out["tepki_gecikmesi_s"])
    if trials:
        print(f"denemeler: {trials['yanit_sayisi']}/{trials['deneme_sayisi']} yanıt |",
              [(d["deneme"], d["seslenme_s"], d["yanit"], d["tepki_gecikmesi_s"]) for d in trials["denemeler"]],
              "| notlar:", trials["protokol_notlari"])
    if "insana_gore_fark_s" in out:
        print("insana göre fark:", out["insana_gore_fark_s"])
    print("motor olayları:", [(e["time_s"], e["event"]) for e in events][:10])


def track_child(cap, fps, fw, fh, selector, est, guard_every=12, lost_frames=24, roi_factor=3.0, roi_min=256,
                on_frame=None):
    """Videodaki çocuğu seçip yalnız onun baş pozunu kare kare çıkarır (D01, D02… ortak).
    on_frame(i, frame) verilirse her karede çağrılır (ör. D02'de aynı karede yetişkin iskeleti)."""
    roi, lost, results, events = None, 0, [], []
    tm = dict(decode_s=0.0, select_s=0.0, guard_s=0.0, pose_s=0.0)
    counts = dict(select_calls=0, guard_calls=0, guard_second_face=0, reselect_adult=0, recenter=0, lost_reselect=0)
    i = 0
    while True:
        t = time.perf_counter()
        ok, frame = cap.read()
        tm["decode_s"] += time.perf_counter() - t
        if not ok:
            break
        ts = i / fps
        if on_frame is not None:
            on_frame(i, frame)
        if roi is None:
            t = time.perf_counter()
            child, faces = selector.select(frame)
            tm["select_s"] += time.perf_counter() - t
            counts["select_calls"] += 1
            if child is None:
                results.append(PoseResult(frame_index=i, face_detected=False, flag="NO_CHILD_SELECTED",
                                          metadata={"decoder_time_s": round(ts, 6)}))
                i += 1
                continue
            roi = make_roi(child["box"], fw, fh, roi_factor, roi_min)
            est.reset()
            lost = 0
            # Karşıdaki yetişkinin görüntüdeki tarafı (+1 sağ, -1 sol): çocuk dışındaki en büyük yüz
            others = [f for f in faces if f is not child]
            adult_side = None
            if others:
                o = max(others, key=lambda f: (f["box"][2] - f["box"][0]) * (f["box"][3] - f["box"][1]))
                adult_side = 1 if (o["box"][0] + o["box"][2]) > (child["box"][0] + child["box"][2]) else -1
            events.append(dict(frame=i, time_s=round(ts, 3), event="child_selected", child_prob=round(child["child_prob"], 3),
                               age_group=child["age_group"], faces=len(faces), roi=roi, adult_side=adult_side))
        crop = crop_roi_bgr(frame, roi)
        t = time.perf_counter()
        res = est.predict(crop, i, ts)
        tm["pose_s"] += time.perf_counter() - t
        res.metadata["decoder_time_s"] = round(ts, 6)
        res.metadata["roi"] = dict(roi)
        fb = res.metadata.get("face_bbox_roi") if res.face_detected else None
        face_full = None if fb is None else [fb[0] + roi["x"], fb[1] + roi["y"], fb[2] + roi["x"], fb[3] + roi["y"]]
        lost = 0 if res.rotation_matrix is not None else lost + 1

        # Koruma: bölgede ikinci yüz varsa takip edilen yüzün çocuk olduğunu doğrula
        if face_full is not None and i % guard_every == 0:
            t = time.perf_counter()
            faces = selector.faces(crop, offset=(roi["x"], roi["y"]))
            tm["guard_s"] += time.perf_counter() - t
            counts["guard_calls"] += 1
            if len(faces) >= 2:
                counts["guard_second_face"] += 1
                tracked = max(faces, key=lambda f: iou(f["box"], face_full))
                if iou(tracked["box"], face_full) > 0.2 and tracked["child_prob"] < selector.min_child_prob:
                    kids = [f for f in faces if f["child_prob"] >= selector.min_child_prob]
                    if kids:
                        best = max(kids, key=lambda f: f["child_prob"])
                        roi = make_roi(best["box"], fw, fh, roi_factor, roi_min)
                        est.reset()
                        counts["reselect_adult"] += 1
                        events.append(dict(frame=i, time_s=round(ts, 3), event="tracked_face_was_adult_reselected"))
        # Bölge kenarına kayma: yeniden ortala
        if face_full is not None:
            cx, cy = (face_full[0] + face_full[2]) / 2, (face_full[1] + face_full[3]) / 2
            rx, ry = (cx - roi["x"]) / roi["width"], (cy - roi["y"]) / roi["height"]
            if not (0.2 < rx < 0.8 and 0.2 < ry < 0.8):
                roi = make_roi(face_full, fw, fh, roi_factor, roi_min)
                est.reset()
                counts["recenter"] += 1
                events.append(dict(frame=i, time_s=round(ts, 3), event="roi_recentered"))
        if lost >= lost_frames:
            roi = None
            counts["lost_reselect"] += 1
            events.append(dict(frame=i, time_s=round(ts, 3), event="lost_reselect"))
        results.append(res)
        i += 1
    return results, events, counts, tm


if __name__ == "__main__":
    main()
