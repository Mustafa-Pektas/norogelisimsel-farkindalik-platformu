"""Otonom 10/10 video davranış analizi yerel model durum denetleyici ve tek komutluk indirici.

Kullanım:
  python research/analysis/setup_local_models.py --check
  python research/analysis/setup_local_models.py --download gdino
  python research/analysis/setup_local_models.py --download vlm
  python research/analysis/setup_local_models.py --download all
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

_REPO_ROOT = str(Path(__file__).resolve().parents[2])
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from research.analysis.d04_vlm import detect_ollama_vision_model
from research.analysis.headpose_recovery import find_repnet360_weights
from research.analysis.object_verifier import (
    DEFAULT_GDINO_MODEL,
    _default_hf_cache_dir,
    _load_gdino_model,
    _resolve_local_gdino_dir,
)
from research.analysis.pose_tracker import find_rtmw_models

DEFAULT_OLLAMA_VLM = "qwen2.5vl:3b"


def _first_existing(cands: list[str]) -> str | None:
    for p in cands:
        if p and os.path.exists(p):
            return p
    return None


def inspect_local_models() -> list[dict[str, Any]]:
    """Tüm 9 yerel analiz modelinin (çekirdek + GPU yükseltme) hazırlık durumunu döndürür."""
    repo_parent = Path(__file__).resolve().parents[3]
    hf_cache = _default_hf_cache_dir()

    face = _first_existing([
        os.environ.get("ANALYSIS_FACE_MODEL", ""),
        str(repo_parent / "calisma" / "Video Analizinin Feasibility Testi" / "face_landmarker.task"),
    ])
    pose = _first_existing([
        os.environ.get("ANALYSIS_POSE_MODEL", ""),
        str(repo_parent / "calisma" / "models" / "pose_landmarker_lite.task"),
    ])
    hand = _first_existing([
        os.environ.get("ANALYSIS_HAND_MODEL", ""),
        str(repo_parent / "calisma" / "models" / "hand_landmarker.task"),
    ])
    whisper = _first_existing([
        os.environ.get("ANALYSIS_WHISPER_MODEL", ""),
        str(repo_parent / "calisma" / "models" / "d01_faster_whisper_small"),
    ])
    page_snaps = hf_cache / "hub" / "models--Octopus1--page-vitb" / "snapshots"
    page_ready = page_snaps.is_dir() and any(page_snaps.iterdir())
    repnet = find_repnet360_weights()
    gdino = _resolve_local_gdino_dir(DEFAULT_GDINO_MODEL, hf_cache)
    ollama_vlm = detect_ollama_vision_model(timeout_s=1.0)
    rtmw_det, rtmw_pose = find_rtmw_models()

    return [
        {
            "id": "face_landmarker",
            "name": "MediaPipe FaceLandmarker",
            "role": "Çocuk/yetişkin yüz takibi, D01/D02/D07",
            "ready": bool(face),
            "location": face,
            "install_hint": "calisma/Video Analizinin Feasibility Testi/face_landmarker.task",
        },
        {
            "id": "pose_landmarker",
            "name": "MediaPipe PoseLandmarker",
            "role": "Temel iskelet (D02/D03/D05/D06/D08/D09)",
            "ready": bool(pose),
            "location": pose,
            "install_hint": "calisma/models/pose_landmarker_lite.task",
        },
        {
            "id": "hand_landmarker",
            "name": "MediaPipe HandLandmarker",
            "role": "D03 21-nokta işaret parmağı doğrulama",
            "ready": bool(hand),
            "location": hand,
            "install_hint": "calisma/models/hand_landmarker.task",
        },
        {
            "id": "faster_whisper",
            "name": "Faster-Whisper small (CUDA/CPU)",
            "role": "Türkçe seslenme ve sözel yönerge (D01/D02/D08/D09)",
            "ready": bool(whisper),
            "location": whisper,
            "install_hint": "calisma/models/d01_faster_whisper_small",
        },
        {
            "id": "page_gaze",
            "name": "PaGE (Octopus1/page-vitb, GPU)",
            "role": "D01/D02/D03/D05 gerçek bakış hedefi doğrulaması",
            "ready": bool(page_ready),
            "location": str(page_snaps) if page_ready else None,
            "install_hint": "HF önbelleği (calisma/models/hf_cache/hub)",
        },
        {
            "id": "repnet360",
            "name": "6DRepNet360 (GPU)",
            "role": "D01/D02 seçici yan-profil yüz kaybı kurtarma",
            "ready": bool(repnet),
            "location": repnet,
            "install_hint": "araclar/6DRepNet360_Full-Rotation_300W_LP+Panoptic.pth",
        },
        {
            "id": "grounding_dino",
            "name": "Grounding DINO tiny (GPU, ~690 MB)",
            "role": "D05/D08/D09/D10 gerçek nesne doğrulama",
            "ready": bool(gdino),
            "location": gdino,
            "install_hint": "python research/analysis/setup_local_models.py --download gdino",
        },
        {
            "id": "ollama_vlm",
            "name": f"Ollama Vision VLM ({DEFAULT_OLLAMA_VLM}, ~2.5 GB)",
            "role": "D04 (Hayali/Sembolik Oyun — 10. kart)",
            "ready": bool(ollama_vlm),
            "location": f"ollama:{ollama_vlm}" if ollama_vlm else None,
            "install_hint": f"ollama pull {DEFAULT_OLLAMA_VLM} (veya --download vlm)",
        },
        {
            "id": "rtmw_wholebody",
            "name": "Celil RTMW-x 133-nokta ONNX (opsiyonel)",
            "role": "Çok kişili sahnede yüksek doğruluklu tüm-vücut/el iskeleti",
            "ready": bool(rtmw_det and rtmw_pose),
            "location": rtmw_pose if (rtmw_det and rtmw_pose) else None,
            "install_hint": "RTMW_DET_MODEL ve RTMW_POSE_MODEL (veya calisma/models/rtmw/)",
        },
    ]


def print_status_table(items: list[dict[str, Any]]) -> None:
    ready_n = sum(1 for it in items if it["ready"])
    print(f"\n=== Yerel Analiz Model Durumu ({ready_n}/{len(items)} Hazır) ===")
    for it in items:
        badge = "[HAZIR] " if it["ready"] else "[EKSİK] "
        detail = it["location"] if it["ready"] else f"Kurulum: {it['install_hint']}"
        print(f"  {badge} {it['name']:<40} | {it['role']}")
        print(f"           -> {detail}")
    print()


def download_gdino() -> None:
    os.environ["HF_HUB_DISABLE_XET"] = "1"
    cache = _default_hf_cache_dir()
    print(f"[gdino] {DEFAULT_GDINO_MODEL} indiriliyor -> {cache}")
    _load_gdino_model(DEFAULT_GDINO_MODEL, "cpu", cache, allow_download=True)
    print("[gdino] İndirme tamamlandı ve doğrulandı.")


def download_vlm(model_tag: str = DEFAULT_OLLAMA_VLM) -> None:
    exe = shutil.which("ollama")
    if not exe:
        raise RuntimeError("Ollama kurulu değil (https://ollama.com üzerinden kurup tekrar deneyin).")
    print(f"[vlm] ollama pull {model_tag} başlatılıyor...")
    subprocess.run([exe, "pull", model_tag], check=True)
    print(f"[vlm] {model_tag} hazır.")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Otonom analiz yerel model durumu ve tek komutluk indirici")
    parser.add_argument("--check", action="store_true", help="Tüm yerel modellerin durumunu listele")
    parser.add_argument("--json", action="store_true", help="Durumu JSON olarak yazdır")
    parser.add_argument(
        "--download",
        choices=("gdino", "vlm", "all"),
        default=None,
        help="Eksik opsiyonel GPU modellerini indir",
    )
    parser.add_argument("--vlm-model", default=DEFAULT_OLLAMA_VLM, help="Ollama vision model etiketi")
    args = parser.parse_args(argv)

    if args.download in ("gdino", "all"):
        download_gdino()
    if args.download in ("vlm", "all"):
        download_vlm(args.vlm_model)

    items = inspect_local_models()
    if args.json:
        print(json.dumps(items, ensure_ascii=False, indent=2))
    else:
        print_status_table(items)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
