"""
D08 hattı: jest desteği olmadan sözel yönerge ("arabayı bana ver") → çocuğun kavrama/teslimi — tek komut.

Sıra: (1) ses: faster-whisper (GPU) tüm konuşmayı yazıya döker — görüntü modellerinden ÖNCE (cuDNN çakışması),
(2) ortak çıkarım (iskeletler, baş pozu, çocuğun elindeki nesne; tools/ortak_cikarim.py, önbellekli),
(3) D05 olayları (yetişkine doğru uzatma/teslim) + common/d08.py.
Kullanım: python tools/d08_hatti.py --video V --out-dir O --instruction "arabayı bana ver" --object-text "a toy car."
          --audio-model C:\\...\\d01_faster_whisper_small [--window 10]
Yönerge ve nesne metni senaryodan/uygulamadan gelir (koda sabit değildir). Yalnız ölçümdür; klinik tanı aracı değildir.
"""
import argparse
import json
import os
import sys

import numpy as np

try:
    import onnxruntime as _ort
    if hasattr(_ort, "preload_dlls"):
        _ort.preload_dlls()
except Exception:
    pass

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def transcribe(video, model_dir):
    from faster_whisper import WhisperModel
    m = WhisperModel(model_dir, device="cuda", compute_type="float16", local_files_only=True)
    # VAD kapalı: VAD parçalarının sınırında kelime zamanları kayabiliyor (turbo 'kalemi'yi 13 sn erkene koydu,
    # 2026-12-10). Sessizlikteki uydurmalar yönerge kelimeleriyle sıralı eşleşmediği için zararsız.
    segs, _ = m.transcribe(video, language="tr", word_timestamps=True, vad_filter=False, condition_on_previous_text=False)
    return [dict(word=w.word, start=float(w.start), end=float(w.end), probability=float(w.probability))
            for s in segs for w in (s.words or [])]


def main():
    ap = argparse.ArgumentParser(description="D08: jestsiz sözel yönerge")
    ap.add_argument("--video", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--instruction", required=True, help="yönerge metni (senaryodan), ör. 'arabayı bana ver'")
    ap.add_argument("--object-text", default="a toy.", help="teslim edilecek nesnenin İngilizce tarifi")
    ap.add_argument("--audio-model", required=True)
    ap.add_argument("--window", type=float, default=10.0)
    ap.add_argument("--look", choices=["page", "head"], default="page",
                    help="bakış kararları (nesneye yönelme, yetişkine bakış): PaGE (varsayılan) ya da eski baş yönü kuralı")
    ap.add_argument("--audio-source", default=None,
                    help="ses başka dosyadaysa (ör. sessiz mp4'e çevrilmiş webm'in aslı; zaman ekseni aynı olmalı)")
    args = ap.parse_args()
    audio_src = os.path.abspath(args.audio_source or args.video)
    os.makedirs(args.out_dir, exist_ok=True)
    # Önbellek, dökümü üreten whisper modeline ve ses kaynağına göre ayrılır (farklı model eski dökümü okumasın).
    tag = os.path.basename(os.path.normpath(args.audio_model)) + "_" + os.path.splitext(os.path.basename(audio_src))[0]
    words_p = os.path.join(args.out_dir, f"kelimeler_{tag}_vadyok.json")
    if os.path.exists(words_p):
        words = json.load(open(words_p, encoding="utf-8"))
    else:
        words = transcribe(audio_src, args.audio_model)
        json.dump(words, open(words_p, "w", encoding="utf-8"), ensure_ascii=False)

    from common import d05, d07, d08
    from common.call_onset import refine_call
    from tools.d03_d05_hatti import looking_series
    from tools.ortak_cikarim import load_or_extract
    instr = d08.find_instruction(words, args.instruction)
    if instr.get("startS") is not None:
        from faster_whisper.audio import decode_audio
        ref = refine_call(decode_audio(audio_src, sampling_rate=16000), 16000, instr["startS"], instr["endS"])
        instr["perde_duzeltme"] = {k: v for k, v in ref.items() if k in ("status", "startS", "endS")}
        if ref["status"] == "refined":
            instr["whisper_startS"], instr["startS"] = instr["startS"], ref["startS"]
            if ref.get("endS"):
                instr["whisper_endS"], instr["endS"] = instr["endS"], max(ref["endS"], ref["startS"])
    data = load_or_extract(args.video, args.out_dir, hand_text=args.object_text)
    fps = data["fps"]
    from tools.ortak_cikarim import scene_objects
    scene = scene_objects(args.video, args.out_dir, args.object_text)
    if args.look == "page":
        # PaGE: nesneye yönelme = çocuğun bakış noktası nesne kutularından birinin içinde (en yakın tespit örneği)
        from common.gaze_track import child_looks_at_boxes
        from tools.d03_d05_hatti import page_series
        track, looking = page_series(data, args.video, args.out_dir)
        st = np.array([t for t, _ in scene]) if scene else np.array([])
        boxes_at = lambda fr: (scene[int(np.argmin(np.abs(st - fr / fps)))][1] if len(st) else [])
        obj_look = child_looks_at_boxes(track, len(data["child"]), fps, boxes_at)
    else:
        looking = looking_series(data)
        from common.d02 import YAW_SIGN_IMAGE_RIGHT
        f = lambda arr: [None if not np.isfinite(v) else float(v) for v in arr]
        obj_look = d08.looking_at_objects(f(data["yaw"]), f(data["pitch"]), data["child"], scene, fps, YAW_SIGN_IMAGE_RIGHT,
                                          adult_look=looking)
    d5 = d05.evaluate_d05(data["child"], data["adult"], fps, data["objects"], looking, scene=scene)
    hold = d05.holding_samples(data["objects"])
    res = d08.evaluate_d08(instr, data["adult"], data["child"], fps, d5, hold, window_s=args.window, obj_look=obj_look)
    json.dump(dict(video=os.path.basename(args.video), d08=res, kelimeler=words), open(os.path.join(args.out_dir, "sonuc_D08.json"),
              "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("yönerge:", {k: instr.get(k) for k in ("status", "bulunan", "startS", "endS", "asr_olasilik", "whisper_startS")})
    print("D08:", json.dumps({k: v for k, v in res.items() if k != "yonerge"}, ensure_ascii=False))


if __name__ == "__main__":
    main()
