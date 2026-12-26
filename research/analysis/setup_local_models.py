"""Otonom 10/10 video davranış analizi yerel model durum denetleyici ve tek komutluk indirici.

Kullanım:
  python research/analysis/setup_local_models.py --check
  python research/analysis/setup_local_models.py --download core --models-dir /opt/norogelisim/models
  python research/analysis/setup_local_models.py --download all --models-dir /opt/norogelisim/models --print-env
  python research/analysis/setup_local_models.py --download gdino
  python research/analysis/setup_local_models.py --download vlm --vlm-model qwen2.5vl:3b
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path
from typing import Any

_REPO_ROOT = str(Path(__file__).resolve().parents[2])
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from research.analysis.d04_vlm import detect_ollama_vision_model
from research.analysis.gaze_tracker import DEFAULT_PAGE_MODEL
from research.analysis.headpose_recovery import find_repnet360_weights
from research.analysis.object_verifier import (
    DEFAULT_GDINO_MODEL,
    _default_hf_cache_dir,
    _load_gdino_model,
    _resolve_local_gdino_dir,
)
from research.analysis.pose_tracker import find_rtmw_models

DEFAULT_OLLAMA_VLM = "qwen2.5vl:3b"
DEFAULT_WHISPER_REPO = "Systran/faster-whisper-small"

MEDIAPIPE_MODEL_URLS: dict[str, str] = {
    "face_landmarker.task": (
        "https://storage.googleapis.com/mediapipe-models/face_landmarker/"
        "face_landmarker/float16/latest/face_landmarker.task"
    ),
    "pose_landmarker_lite.task": (
        "https://storage.googleapis.com/mediapipe-models/pose_landmarker/"
        "pose_landmarker_lite/float16/latest/pose_landmarker_lite.task"
    ),
    "hand_landmarker.task": (
        "https://storage.googleapis.com/mediapipe-models/hand_landmarker/"
        "hand_landmarker/float16/latest/hand_landmarker.task"
    ),
}

REPNET360_FILENAME = "6DRepNet360_Full-Rotation_300W_LP+Panoptic.pth"
REPNET360_URL = "https://cloud.ovgu.de/s/TewGC9TDLGgKkmS/download"


def _first_existing(cands: list[str]) -> str | None:
    for p in cands:
        if p and os.path.exists(p):
            return p
    return None


def _resolve_models_root(models_dir: str | Path | None = None) -> Path:
    if models_dir:
        return Path(models_dir).expanduser().resolve()
    env_dir = os.environ.get("NOROGELISIM_MODELS", "").strip()
    if env_dir:
        return Path(env_dir).expanduser().resolve()
    repo_parent = Path(__file__).resolve().parents[3]
    return (repo_parent / "calisma" / "models").resolve()


def _resolve_hf_cache(models_dir: str | Path | None = None) -> Path:
    if models_dir:
        return (_resolve_models_root(models_dir) / "hf_cache").resolve()
    return _default_hf_cache_dir()


def _download_file(url: str, dest: Path, label: str) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.is_file() and dest.stat().st_size > 1024:
        print(f"[{label}] Zaten mevcut: {dest}")
        return dest
    tmp = dest.with_suffix(dest.suffix + ".tmp")
    print(f"[{label}] İndiriliyor: {url}")
    req = urllib.request.Request(url, headers={"User-Agent": "norogelisim-model-setup/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=180) as resp, open(tmp, "wb") as out:
            shutil.copyfileobj(resp, out, length=1024 * 256)
        if not tmp.is_file() or tmp.stat().st_size < 1024:
            raise RuntimeError(f"İndirilen dosya beklenenden küçük: {dest.name}")
        tmp.replace(dest)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass
    print(f"[{label}] Hazır ({dest.stat().st_size / (1024 * 1024):.1f} MB): {dest}")
    return dest


def inspect_local_models(models_dir: str | Path | None = None) -> list[dict[str, Any]]:
    """Tüm 9 yerel analiz modelinin (çekirdek + GPU yükseltme) hazırlık durumunu döndürür."""
    repo_parent = Path(__file__).resolve().parents[3]
    root = _resolve_models_root(models_dir)
    hf_cache = _resolve_hf_cache(models_dir)

    face = _first_existing([
        os.environ.get("ANALYSIS_FACE_MODEL", ""),
        str(root / "face_landmarker.task"),
        str(repo_parent / "calisma" / "Video Analizinin Feasibility Testi" / "face_landmarker.task"),
        "/opt/norogelisim/models/face_landmarker.task",
    ])
    pose = _first_existing([
        os.environ.get("ANALYSIS_POSE_MODEL", ""),
        str(root / "pose_landmarker_lite.task"),
        str(repo_parent / "calisma" / "models" / "pose_landmarker_lite.task"),
        "/opt/norogelisim/models/pose_landmarker_lite.task",
    ])
    hand = _first_existing([
        os.environ.get("ANALYSIS_HAND_MODEL", ""),
        str(root / "hand_landmarker.task"),
        str(repo_parent / "calisma" / "models" / "hand_landmarker.task"),
        "/opt/norogelisim/models/hand_landmarker.task",
    ])
    whisper = _first_existing([
        os.environ.get("ANALYSIS_WHISPER_MODEL", ""),
        str(root / "d01_faster_whisper_small"),
        str(repo_parent / "calisma" / "models" / "d01_faster_whisper_small"),
        "/opt/norogelisim/models/d01_faster_whisper_small",
    ])
    page_snaps = hf_cache / "hub" / "models--Octopus1--page-vitb" / "snapshots"
    page_ready = page_snaps.is_dir() and any(page_snaps.iterdir())
    repnet = _first_existing([
        os.environ.get("REPNET360_WEIGHTS", ""),
        str(root / REPNET360_FILENAME),
        find_repnet360_weights() or "",
        f"/opt/norogelisim/models/{REPNET360_FILENAME}",
    ])
    gdino = _resolve_local_gdino_dir(DEFAULT_GDINO_MODEL, hf_cache)
    ollama_vlm = detect_ollama_vision_model(timeout_s=1.0)
    rtmw_det, rtmw_pose = find_rtmw_models()

    return [
        {
            "id": "face_landmarker",
            "name": "MediaPipe FaceLandmarker",
            "role": "Çocuk/yetişkin yüz takibi, D01/D02/D07",
            "required": True,
            "ready": bool(face),
            "location": face,
            "install_hint": "python research/analysis/setup_local_models.py --download core",
        },
        {
            "id": "pose_landmarker",
            "name": "MediaPipe PoseLandmarker",
            "role": "Temel iskelet (D02/D03/D05/D06/D08/D09)",
            "required": True,
            "ready": bool(pose),
            "location": pose,
            "install_hint": "python research/analysis/setup_local_models.py --download core",
        },
        {
            "id": "hand_landmarker",
            "name": "MediaPipe HandLandmarker",
            "role": "D03 21-nokta işaret parmağı doğrulama",
            "required": True,
            "ready": bool(hand),
            "location": hand,
            "install_hint": "python research/analysis/setup_local_models.py --download core",
        },
        {
            "id": "faster_whisper",
            "name": "Faster-Whisper small (CUDA/CPU)",
            "role": "Türkçe seslenme ve sözel yönerge (D01/D02/D08/D09)",
            "required": True,
            "ready": bool(whisper),
            "location": whisper,
            "install_hint": "python research/analysis/setup_local_models.py --download core",
        },
        {
            "id": "page_gaze",
            "name": "PaGE (Octopus1/page-vitb, GPU)",
            "role": "D01/D02/D03/D05 gerçek bakış hedefi doğrulaması",
            "required": False,
            "ready": bool(page_ready),
            "location": str(page_snaps) if page_ready else None,
            "install_hint": "python research/analysis/setup_local_models.py --download page",
        },
        {
            "id": "repnet360",
            "name": "6DRepNet360 (GPU)",
            "role": "D01/D02 seçici yan-profil yüz kaybı kurtarma",
            "required": False,
            "ready": bool(repnet),
            "location": repnet,
            "install_hint": "python research/analysis/setup_local_models.py --download repnet",
        },
        {
            "id": "grounding_dino",
            "name": "Grounding DINO tiny (GPU, ~690 MB)",
            "role": "D05/D08/D09/D10 gerçek nesne doğrulama",
            "required": False,
            "ready": bool(gdino),
            "location": gdino,
            "install_hint": "python research/analysis/setup_local_models.py --download gdino",
        },
        {
            "id": "ollama_vlm",
            "name": f"Ollama Vision VLM ({DEFAULT_OLLAMA_VLM}, ~2.5 GB)",
            "role": "D04 (Hayali/Sembolik Oyun — 10. kart) ve VLM doğrulama",
            "required": False,
            "ready": bool(ollama_vlm),
            "location": f"ollama:{ollama_vlm}" if ollama_vlm else None,
            "install_hint": f"ollama pull {DEFAULT_OLLAMA_VLM} (veya --download vlm)",
        },
        {
            "id": "rtmw_wholebody",
            "name": "Celil RTMW-x 133-nokta ONNX (opsiyonel)",
            "role": "Çok kişili sahnede yüksek doğruluklu tüm-vücut/el iskeleti",
            "required": False,
            "ready": bool(rtmw_det and rtmw_pose),
            "location": rtmw_pose if (rtmw_det and rtmw_pose) else None,
            "install_hint": "RTMW_DET_MODEL ve RTMW_POSE_MODEL (opsiyonel)",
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


def format_env_snippet(items: list[dict[str, Any]], models_dir: str | Path | None = None) -> str:
    by_id = {it["id"]: it.get("location") for it in items}
    root = _resolve_models_root(models_dir)
    hf_cache = _resolve_hf_cache(models_dir)
    lines = [
        "# backend/.env içine yapıştırılacak analiz modeli yolları:",
        f"NOROGELISIM_MODELS={root}",
        f"HF_HOME={hf_cache}",
        f"ANALYSIS_FACE_MODEL={by_id.get('face_landmarker') or (root / 'face_landmarker.task')}",
        f"ANALYSIS_POSE_MODEL={by_id.get('pose_landmarker') or (root / 'pose_landmarker_lite.task')}",
        f"ANALYSIS_HAND_MODEL={by_id.get('hand_landmarker') or (root / 'hand_landmarker.task')}",
        f"ANALYSIS_WHISPER_MODEL={by_id.get('faster_whisper') or (root / 'd01_faster_whisper_small')}",
    ]
    if by_id.get("repnet360"):
        lines.append(f"REPNET360_WEIGHTS={by_id['repnet360']}")
    return "\n".join(lines)


def download_core(models_dir: str | Path | None = None) -> None:
    os.environ["HF_HUB_DISABLE_XET"] = "1"
    root = _resolve_models_root(models_dir)
    root.mkdir(parents=True, exist_ok=True)
    for filename, url in MEDIAPIPE_MODEL_URLS.items():
        _download_file(url, root / filename, filename)
    whisper_dir = root / "d01_faster_whisper_small"
    if (whisper_dir / "model.bin").is_file():
        print(f"[faster_whisper] Zaten mevcut: {whisper_dir}")
    else:
        from huggingface_hub import snapshot_download

        print(f"[faster_whisper] {DEFAULT_WHISPER_REPO} indiriliyor -> {whisper_dir}")
        snapshot_download(
            repo_id=DEFAULT_WHISPER_REPO,
            local_dir=str(whisper_dir),
        )
        print(f"[faster_whisper] Hazır: {whisper_dir}")


def download_page(models_dir: str | Path | None = None) -> None:
    os.environ["HF_HUB_DISABLE_XET"] = "1"
    cache = _resolve_hf_cache(models_dir)
    cache.mkdir(parents=True, exist_ok=True)
    hub_dir = cache / "hub"
    hub_dir.mkdir(parents=True, exist_ok=True)
    os.environ["HF_HOME"] = str(cache)
    from huggingface_hub import snapshot_download

    print(f"[page_gaze] {DEFAULT_PAGE_MODEL} indiriliyor -> {cache}")
    snapshot_download(repo_id=DEFAULT_PAGE_MODEL, cache_dir=str(hub_dir))
    # trust_remote_code=True Python modullerini (transformers_modules) de onbellege al:
    try:
        from transformers import AutoImageProcessor, AutoModel

        AutoImageProcessor.from_pretrained(DEFAULT_PAGE_MODEL, trust_remote_code=True, cache_dir=str(hub_dir))
        AutoModel.from_pretrained(DEFAULT_PAGE_MODEL, trust_remote_code=True, cache_dir=str(hub_dir))
        print(f"[page_gaze] Ağırlık + uzak kod önbelleği hazır: {cache}")
    except Exception as exc:
        print(f"[page_gaze] Ağırlık indi; uzak kod ön yüklemesi uyarı verdi ({exc})")


def download_gdino(models_dir: str | Path | None = None) -> None:
    os.environ["HF_HUB_DISABLE_XET"] = "1"
    cache = _resolve_hf_cache(models_dir)
    cache.mkdir(parents=True, exist_ok=True)
    os.environ["HF_HOME"] = str(cache)
    print(f"[gdino] {DEFAULT_GDINO_MODEL} indiriliyor -> {cache}")
    _load_gdino_model(DEFAULT_GDINO_MODEL, "cpu", cache, allow_download=True)
    print("[gdino] İndirme tamamlandı ve doğrulandı.")


def download_repnet(models_dir: str | Path | None = None) -> None:
    root = _resolve_models_root(models_dir)
    _download_file(REPNET360_URL, root / REPNET360_FILENAME, "repnet360")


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
    parser.add_argument("--models-dir", default=None, help="Modellerin indirileceği/aranacağı kök dizin")
    parser.add_argument("--print-env", action="store_true", help="backend/.env için hazır model yolu satırlarını yazdır")
    parser.add_argument(
        "--download",
        choices=("core", "page", "gdino", "repnet", "vlm", "all"),
        default=None,
        help="Eksik çekirdek veya GPU modellerini indir",
    )
    parser.add_argument("--vlm-model", default=DEFAULT_OLLAMA_VLM, help="Ollama vision model etiketi")
    args = parser.parse_args(argv)

    if args.download in ("core", "all"):
        download_core(args.models_dir)
    if args.download in ("page", "all"):
        download_page(args.models_dir)
    if args.download in ("gdino", "all"):
        download_gdino(args.models_dir)
    if args.download in ("repnet", "all"):
        try:
            download_repnet(args.models_dir)
        except Exception as exc:
            if args.download == "repnet":
                raise
            print(f"[uyarı] 6DRepNet360 indirilemedi (opsiyonel, daha sonra tekrar deneyebilirsiniz): {exc}")
    if args.download in ("vlm", "all"):
        try:
            download_vlm(args.vlm_model)
        except Exception as exc:
            if args.download == "vlm":
                raise
            print(f"[uyarı] Ollama VLM atlandı ({exc})")

    items = inspect_local_models(args.models_dir)
    if args.json:
        print(json.dumps(items, ensure_ascii=False, indent=2))
    else:
        print_status_table(items)
        if args.print_env:
            print(format_env_snippet(items, args.models_dir))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
