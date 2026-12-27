"""Tek komutlu otonom 2-3 dk video davranış analizi orkestratörü.

Kullanım:
    python research/analysis/analyze_video.py --video VIDEO.mp4 \
        --face-model face_landmarker.task --whisper-model WHISPER_DIR \
        --output result.json [--child-name Mert] [--sample-fps 4.0]

Elle yüz/ROI seçimi ve manuel davranış zamanlaması gerektirmez.
Çıktı şeması: video-analysis-1.0
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import sys
import time
from typing import Any, Optional

# Hem `python -m research.analysis.analyze_video` hem doğrudan betik çağrısını destekle
REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from research.analysis.annotated_video import render_annotated_video
from research.analysis.audio_events import SpeechStimulus, detect_call_speaker, extract_speech_events
from research.analysis.d04_vlm import evaluate_d04_vlm
from research.analysis.evaluators import (
    CardFinding,
    evaluate_d01,
    evaluate_d02,
    evaluate_d03,
    evaluate_d05,
    evaluate_d06,
    evaluate_d07,
    evaluate_d08,
    evaluate_d09,
    evaluate_d10,
)
from research.analysis.gaze_tracker import extract_gaze_tracks, release_page_cuda
from research.analysis.headpose_recovery import release_repnet_cuda
from research.analysis.object_verifier import detect_scene_anchors, verify_objects_for_findings
from research.analysis.person_tracker import track_scene_faces
from research.analysis.pose_tracker import extract_pose_tracks
from research.analysis.vlm_verifier import resolve_local_vlm, unload_local_vlm
from research.analysis.video_validator import (
    DEFAULT_MAX_DURATION_S,
    check_observation_relevance,
    check_post_analysis_relevance,
    check_video_preflight,
)
from research.analysis.visual_review import build_review_contact_sheet


SCHEMA_VERSION = "video-analysis-1.0"


def run_autonomous_analysis(
    video_path: str | Path,
    face_model_path: str | Path,
    whisper_model_dir: Optional[str | Path] = None,
    *,
    pose_model_path: Optional[str | Path] = None,
    hand_model_path: Optional[str | Path] = None,
    child_name: Optional[str] = None,
    sample_fps: float = 4.0,
    asr_device: str = "auto",
    gaze_device: str = "auto",
    object_device: str = "auto",
    vlm_backend: str = "auto",
    pose_backend: str = "auto",
    max_duration_s: float = DEFAULT_MAX_DURATION_S,
    review_sheet_path: Optional[str | Path] = None,
    annotated_video_path: Optional[str | Path] = None,
) -> dict[str, Any]:
    """Tam otonom analiz hattını (ön doğrulama + kişi/yüz takibi + ASR + kart değerlendirme) çalıştırır."""
    t0 = time.perf_counter()

    # 0) Süre, çözünürlük ve sabit kamera ön-doğrulaması
    preflight = check_video_preflight(video_path, max_duration_s=max_duration_s)
    if not preflight.valid:
        return {
            "schema_version": SCHEMA_VERSION,
            "validation": preflight.to_dict(),
            "video": {
                "path": str(Path(video_path).name),
                "width": preflight.metrics.get("width", 0),
                "height": preflight.metrics.get("height", 0),
                "fps": preflight.metrics.get("fps", 0.0),
                "duration_s": preflight.metrics.get("duration_s", 0.0),
            },
            "scene": {"status": preflight.code, "role_reason": preflight.message, "tracks": []},
            "speech": {"status": "skipped", "word_count": 0, "stimuli": [], "words": []},
            "findings": [],
            "timings_s": {"total_s": round(time.perf_counter() - t0, 2)},
            "limitations": [preflight.message],
        }

    t_track0 = time.perf_counter()
    tracking = track_scene_faces(
        video_path,
        face_model_path,
        sample_fps=sample_fps,
    )
    track_s = time.perf_counter() - t_track0

    # 1) Gözlem videosu uygunluk doğrulaması (yüz yok / selfie / rastgele klip kontrolü)
    relevance = check_observation_relevance(tracking)
    if not relevance.valid:
        return {
            "schema_version": SCHEMA_VERSION,
            "validation": relevance.to_dict(),
            "video": {
                "path": str(Path(video_path).name),
                "width": tracking.video_width,
                "height": tracking.video_height,
                "fps": round(tracking.fps, 3),
                "duration_s": round(tracking.duration_s, 3),
            },
            "scene": tracking.summary(),
            "speech": {"status": "skipped", "word_count": 0, "stimuli": [], "words": []},
            "findings": [],
            "timings_s": {
                "total_s": round(time.perf_counter() - t0, 2),
                "tracking_s": round(track_s, 2),
            },
            "limitations": [relevance.message],
        }

    # 2) Ses taraması (Whisper) ve iskelet takibi (MediaPipe Pose) bağımsızdır -> paralel çalıştır
    def _run_asr() -> tuple[dict[str, Any], float]:
        ts = time.perf_counter()
        if whisper_model_dir:
            res = extract_speech_events(
                video_path,
                whisper_model_dir,
                duration_s=tracking.duration_s,
                child_name=child_name,
                device=asr_device,
            )
        else:
            res = {"status": "skipped", "reason": "Whisper modeli verilmedi.", "words": [], "stimuli": []}
        return res, time.perf_counter() - ts

    def _run_pose() -> tuple[Any, float]:
        ts = time.perf_counter()
        pt = None
        if pose_model_path and Path(pose_model_path).is_file():
            pt = extract_pose_tracks(
                video_path,
                pose_model_path,
                tracking,
                sample_fps=6.0,
                pose_backend=pose_backend,
            )
        return pt, time.perf_counter() - ts

    if whisper_model_dir and pose_model_path and Path(pose_model_path).is_file():
        with ThreadPoolExecutor(max_workers=2) as pool:
            f_asr = pool.submit(_run_asr)
            f_pose = pool.submit(_run_pose)
            speech, asr_s = f_asr.result()
            pose_tracks, pose_s = f_pose.result()
    else:
        speech, asr_s = _run_asr()
        pose_tracks, pose_s = _run_pose()

    stimuli = [
        SpeechStimulus(
            card_id=s["card_id"],
            start_s=float(s["start_s"]),
            end_s=float(s["end_s"]),
            text=str(s["text"]),
            confidence=float(s["confidence"]),
            source=str(s.get("source", "automatic_asr")),
            asr_start_s=None if s.get("asr_start_s") is None else float(s["asr_start_s"]),
            asr_end_s=None if s.get("asr_end_s") is None else float(s["asr_end_s"]),
            onset_status=str(s.get("onset_status", "asr_only")),
            onset_shift_ms=None if s.get("onset_shift_ms") is None else int(s["onset_shift_ms"]),
            noise_floor_db=None if s.get("noise_floor_db") is None else float(s["noise_floor_db"]),
        )
        for s in speech.get("stimuli", [])
    ]

    # Yan-profil yetişkinler yüz takibinde görünmese bile iskelet takibiyle doğrulandıysa
    # sahne özetine yansıt (Mert/Deniz gibi sahnelerde WP5'in yanlış Sarı üretmesini önler).
    scene_summary = tracking.summary()
    pose_adult_count = len(pose_tracks.adults) if pose_tracks is not None else 0
    scene_summary["pose_adult_count"] = pose_adult_count
    if pose_adult_count > 0:
        scene_summary["pose_adult_anchors_x"] = [round(x, 3) for x in pose_tracks.adult_anchors_x]
        if scene_summary.get("status") == "single_person_assumed_child":
            scene_summary["status"] = "ok"
            scene_summary["adult_ids"] = [f"pose_adult_{i + 1}" for i in range(pose_adult_count)]
            scene_summary["role_reason"] = (
                f"Çocuk yüzü tespit edildi; yan profildeki {pose_adult_count} yetişkin iskelet takibiyle doğrulandı."
            )

    t_gaze0 = time.perf_counter()
    gaze_fps = sample_fps if tracking.duration_s <= 30.0 else min(sample_fps, 2.5)
    gaze_tracks = extract_gaze_tracks(
        video_path,
        tracking,
        pose_tracks,
        sample_fps=gaze_fps,
        device=gaze_device,
    )
    gaze_s = time.perf_counter() - t_gaze0

    t_eval0 = time.perf_counter()
    findings: list[CardFinding] = []
    # Çok yetişkinli sahnede her D01 çağrısının hangi yetişkinden geldiğini Mustafa dudak-ses korelasyonuyla kontrol et
    d01_speaker: Optional[dict[str, Any]] = None
    d01_speaker_by_call: dict[int, dict[str, Any]] = {}
    d01_raw = sorted((s for s in stimuli if s.card_id == "D01"), key=lambda s: s.start_s)
    d01_calls: list[SpeechStimulus] = []
    for c in d01_raw:
        if not d01_calls or (c.start_s - d01_calls[-1].start_s) >= 1.2:
            d01_calls.append(c)
    if d01_calls and len(tracking.adult_tracks) >= 2:
        for ci, c_item in enumerate(d01_calls[:4]):
            try:
                sp = detect_call_speaker(
                    video_path,
                    tracking,
                    c_item.start_s,
                    c_item.end_s,
                    face_model_path,
                )
                d01_speaker_by_call[ci] = sp
                if ci == 0:
                    d01_speaker = sp
            except Exception:
                pass

    d01_res = evaluate_d01(
        tracking,
        stimuli,
        video_path=video_path,
        recovery_device=gaze_device,
        pose_tracks=pose_tracks,
        speaker_info=d01_speaker,
        speaker_by_call=d01_speaker_by_call,
        gaze_tracks=gaze_tracks,
    )
    d02_res = evaluate_d02(
        tracking,
        stimuli,
        video_path=video_path,
        recovery_device=gaze_device,
        pose_tracks=pose_tracks,
        gaze_tracks=gaze_tracks,
    )
    d03_res = evaluate_d03(
        tracking,
        pose_tracks,
        stimuli,
        video_path=video_path,
        hand_model_path=hand_model_path,
        gaze_tracks=gaze_tracks,
    )
    d05_res = evaluate_d05(tracking, pose_tracks, stimuli, d03_finding=d03_res, gaze_tracks=gaze_tracks)
    for cand in (d01_res, d02_res, d03_res, d05_res):
        if cand is not None:
            findings.append(cand)

    # 6-8 GB VRAM'li dizüstü GPU'larda Grounding DINO ve Ollama VLM'e yer aç (PaGE + 6DRepNet360 serbest)
    release_page_cuda()
    release_repnet_cuda()

    # Tek Grounding DINO geçişiyle kap (D09), beyaz kâğıt (D10) ve sembolik oyun (D04) kutularını çıkar
    scene_anchors = detect_scene_anchors(
        video_path,
        tracking.duration_s,
        tracking.fps,
        device=object_device,
        release_after=True,
    )
    d09_containers = scene_anchors["containers"] if scene_anchors is not None else None
    d10_papers = scene_anchors["papers"] if scene_anchors is not None else None
    d04_props = scene_anchors["symbolic_props"] if scene_anchors is not None else None

    # Yerel açık-ağırlıklı VLM'yi (qwen3-vl:4b / qwen2.5vl:3b) video boyunca TEK oturumda sıcak tut,
    # iş bitiminde VRAM'den tek seferde boşalt (keep_alive: 0).
    active_vlm_model = resolve_local_vlm(vlm_backend)

    d04_vlm_s = 0.0
    d04_vlm_summary: dict[str, Any] = {"status": "off", "candidates_checked": 0}
    try:
        d08_res = evaluate_d08(
            video_path,
            tracking,
            stimuli,
            pose_tracks=pose_tracks,
            vlm_model=active_vlm_model,
        )
        d10_res = evaluate_d10(
            video_path,
            tracking,
            pose_tracks=pose_tracks,
            paper_boxes_gdino=d10_papers,
            vlm_model=active_vlm_model,
        )
        d06_res = evaluate_d06(
            tracking,
            pose_tracks,
            video_path=video_path,
            pose_model_path=pose_model_path,
            speech_words=speech.get("words", []),
            vlm_model=active_vlm_model,
        )
        d07_res = evaluate_d07(
            tracking,
            stimuli=stimuli,
            gaze_tracks=gaze_tracks,
            pose_tracks=pose_tracks,
            video_path=video_path,
            vlm_model=active_vlm_model,
        )
        for cand in (d06_res, d07_res, d08_res, d10_res):
            if cand is not None:
                findings.append(cand)

        d09_res = evaluate_d09(
            video_path,
            tracking,
            stimuli,
            pose_tracks=pose_tracks,
            d05_finding=d05_res,
            d06_finding=d06_res,
            d08_finding=d08_res,
            d10_finding=d10_res,
            excluded_findings=findings,
            container_boxes=d09_containers,
            vlm_model=active_vlm_model,
        )
        if d09_res is not None:
            findings.append(d09_res)
        findings.sort(key=lambda x: x.code)
        eval_s = time.perf_counter() - t_eval0

        # D04 (Hayali Oyun — 10. kart): İki aşamalı yerel açık-ağırlıklı VLM (tek sıcak oturumda)
        t_vlm0 = time.perf_counter()
        d04_finding, d04_vlm_summary = evaluate_d04_vlm(
            video_path,
            tracking,
            pose_tracks,
            stimuli,
            findings,
            speech_words=speech.get("words", []),
            vlm_backend=vlm_backend,
            ollama_model=active_vlm_model,
            unload_after=False,
        )
        d04_vlm_s = time.perf_counter() - t_vlm0
        if d04_finding is not None:
            findings.append(d04_finding)
            findings.sort(key=lambda x: x.code)
    finally:
        unload_local_vlm(active_vlm_model)

    # Pencereli açık-sözlük nesne doğrulaması (Celil Grounding DINO tiny — yalnızca D05/D08/D09/D10 varsa çalışır)
    t_obj0 = time.perf_counter()
    obj_summary = verify_objects_for_findings(
        video_path,
        findings,
        tracking,
        pose_tracks=pose_tracks,
        device=object_device,
    )
    obj_s = time.perf_counter() - t_obj0
    total_s = time.perf_counter() - t0

    post_check = check_post_analysis_relevance(tracking, stimuli, findings, pose_adult_count=pose_adult_count)
    if not post_check.valid:
        return {
            "schema_version": SCHEMA_VERSION,
            "validation": post_check.to_dict(),
            "video": {
                "path": str(Path(video_path).name),
                "width": tracking.video_width,
                "height": tracking.video_height,
                "fps": round(tracking.fps, 3),
                "duration_s": round(tracking.duration_s, 3),
            },
            "scene": scene_summary,
            "speech": {
                "status": speech.get("status"),
                "word_count": speech.get("word_count", 0),
                "stimuli": speech.get("stimuli", []),
                "words": speech.get("words", []),
            },
            "findings": [],
            "timings_s": {
                "total_s": round(total_s, 2),
                "tracking_s": round(track_s, 2),
                "asr_s": round(asr_s, 2),
                "evaluation_s": round(eval_s, 2),
            },
            "limitations": [post_check.message],
        }

    result = {
        "schema_version": SCHEMA_VERSION,
        "validation": {"valid": True, "code": "ok", "message": "Gözlem videosu doğrulandı.", "metrics": preflight.metrics},
        "video": {
            "path": str(Path(video_path).name),
            "width": tracking.video_width,
            "height": tracking.video_height,
            "fps": round(tracking.fps, 3),
            "duration_s": round(tracking.duration_s, 3),
        },
        "scene": scene_summary,
        "gaze": gaze_tracks.summary() if gaze_tracks is not None else {"status": "unavailable", "device": gaze_device},
        "objects": obj_summary,
        "d04_vlm": d04_vlm_summary,
        "speech": {
            "status": speech.get("status"),
            "device": speech.get("device"),
            "word_count": speech.get("word_count", 0),
            "stimuli": speech.get("stimuli", []),
            "words": speech.get("words", []),
        },
        "findings": [f.to_dict() for f in findings],
        "timings_s": {
            "total_s": round(total_s, 2),
            "tracking_s": round(track_s, 2),
            "pose_s": round(pose_s, 2),
            "asr_s": round(asr_s, 2),
            "gaze_s": round(gaze_s, 2),
            "evaluation_s": round(eval_s, 2),
            "d04_vlm_s": round(d04_vlm_s, 2),
            "object_s": round(obj_s, 2),
        },
        "limitations": [
            "Bu çıktı mühendislik prototipi olup klinik tanı veya klinik geçerlilik iddiası taşımaz.",
            "Düşük görünürlük ve belirsizlik durumlarında sistem zorunlu karar vermez.",
        ],
    }

    if review_sheet_path:
        sheet = build_review_contact_sheet(video_path, tracking, result, review_sheet_path)
        result["review_sheet"] = str(sheet)

    if annotated_video_path:
        t_ann0 = time.perf_counter()
        try:
            ann_out = render_annotated_video(
                video_path,
                tracking,
                result,
                annotated_video_path,
                pose_tracks=pose_tracks,
                gaze_tracks=gaze_tracks,
            )
            result["annotated_video"] = str(ann_out)
        except Exception as exc:
            try:
                Path(annotated_video_path).unlink(missing_ok=True)
            except OSError:
                pass
            result["annotated_video"] = None
            result.setdefault("limitations", []).append(
                f"İşaretli analiz videosu oluşturulamadı ({type(exc).__name__}); sayısal analiz bulguları korundu."
            )
        result["timings_s"]["annotated_video_s"] = round(time.perf_counter() - t_ann0, 2)
        result["timings_s"]["total_s"] = round(time.perf_counter() - t0, 2)

    return result


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Otonom 2-3 dk nörogelişimsel video analizi")
    parser.add_argument("--video", required=True, help="Analiz edilecek MP4 video yolu")
    parser.add_argument(
        "--face-model",
        default=os.environ.get("ANALYSIS_FACE_MODEL", ""),
        help="MediaPipe face_landmarker.task dosya yolu",
    )
    parser.add_argument(
        "--whisper-model",
        default=os.environ.get("ANALYSIS_WHISPER_MODEL", ""),
        help="Yerel faster-whisper model klasörü (opsiyonel)",
    )
    parser.add_argument(
        "--pose-model",
        default=os.environ.get("ANALYSIS_POSE_MODEL", ""),
        help="Yerel MediaPipe pose_landmarker_lite.task yolu (D02/D03/D05/D06/D08 için opsiyonel)",
    )
    parser.add_argument(
        "--hand-model",
        default=os.environ.get("ANALYSIS_HAND_MODEL", ""),
        help="Yerel MediaPipe hand_landmarker.task yolu (D03 işaret parmağı doğrulaması için opsiyonel)",
    )
    parser.add_argument("--child-name", default=None, help="Opsiyonel çocuk adı ipucu")
    parser.add_argument("--sample-fps", type=float, default=4.0, help="Görsel takip örnekleme hızı (FPS)")
    parser.add_argument("--max-duration-s", type=float, default=DEFAULT_MAX_DURATION_S, help="İzin verilen maksimum video süresi (sn)")
    parser.add_argument("--asr-device", choices=("auto", "cpu", "cuda"), default="auto")
    parser.add_argument("--gaze-device", choices=("auto", "cuda", "cpu", "off"), default="auto", help="PaGE bakış hedefi cihazı")
    parser.add_argument("--object-device", choices=("auto", "cuda", "cpu", "off"), default="auto", help="Grounding DINO nesne doğrulama cihazı")
    parser.add_argument("--vlm-backend", choices=("auto", "ollama", "off"), default="auto", help="D04 hayali oyun yerel VLM arka ucu")
    parser.add_argument("--pose-backend", choices=("auto", "mediapipe", "rtmw"), default="auto", help="İskelet arka ucu (RTMW-x kuruluysa auto otomatik kullanır)")
    parser.add_argument("--output", default=None, help="Çıktı JSON dosya yolu")
    parser.add_argument("--review-sheet", default=None, help="Görsel doğrulama contact-sheet PNG çıktı yolu")
    parser.add_argument("--annotated-video", default=None, help="Sesli işaretli analiz videosu MP4 çıktı yolu")
    parser.add_argument("--json-stdout", action="store_true", help="Tam JSON çıktısını stdout'a yaz")
    args = parser.parse_args(argv)

    if not args.face_model:
        parser.error("--face-model veya ANALYSIS_FACE_MODEL ortam değişkeni gereklidir.")

    result = run_autonomous_analysis(
        args.video,
        args.face_model,
        args.whisper_model or None,
        pose_model_path=args.pose_model or None,
        hand_model_path=args.hand_model or None,
        child_name=args.child_name,
        sample_fps=args.sample_fps,
        asr_device=args.asr_device,
        gaze_device=args.gaze_device,
        object_device=args.object_device,
        vlm_backend=args.vlm_backend,
        pose_backend=args.pose_backend,
        max_duration_s=args.max_duration_s,
        review_sheet_path=args.review_sheet,
        annotated_video_path=args.annotated_video,
    )

    if args.output:
        out_path = Path(args.output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    if args.json_stdout:
        print(json.dumps(result, ensure_ascii=False))
    else:
        scene = result.get("scene") or {}
        timings = result.get("timings_s") or {}
        findings = result.get("findings") or []
        print(
            f"[analyze_video] status={scene.get('status', 'unknown')} "
            f"child={scene.get('child_id')} findings={len(findings)} "
            f"total={timings.get('total_s', 0.0)}s"
        )
        for f in findings:
            print(f"  - {f['code']} ({f['name']}): {f['status']} [{f['start_s']}-{f['end_s']}s] | {f['explanation']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
