"""Çoklu seslenme (D01 denemeleri) — headpose_benchmark'a özel yerel katman.

research/d01/automatic_call.py (uzak entegrasyon sürümü) tek çağrılık pilot hattıdır ve değiştirilmez.
Buradaki kod, eskiden yerel automatic_call.py içinde duran çoklu mod + perde kapısını taşır:
  - ismin her geçişi ayrı çağrı olarak döner (12–18 ayda 2. çağrı protokolde var),
  - voiced_check verilirse segmentin no_speech_prob şartı yerine sesin kendisinden kanıt kullanılır
    (kısa tek kelimelik "Deniz?" segmentlerinde whisper no_speech_prob 0,80–0,87 veriyor; 2026-11-22 kararı).
ASR kapı eşikleri automatic_call ile aynıdır (olasılık ≥ 0,80, avg_logprob ≥ −1,0, no_speech ≤ 0,50).
"""
import math
import os
import sys
import time
from pathlib import Path

_D01 = Path(__file__).resolve().parents[2] / "research" / "d01"
if str(_D01) not in sys.path:
    sys.path.insert(0, str(_D01))
from automatic_call import normalize  # noqa: E402  (uzak sürüm; Türkçe İ/I ve noktalama)

DEFAULT_NAME = "Deniz"
_CUDA_DLL_HANDLES = []


def preload_cuda_dlls():
    """Tek cuDNN/cuBLAS takımı tam yoldan yüklenir; ctranslate2'nin kendi cudnn64_9.dll'i ile ONNX Runtime/PyTorch'un
    farklı cuDNN sürümleri aynı süreçte karışınca 0xC0000409 çöküşü oluyordu."""
    try:
        import onnxruntime as ort
        if hasattr(ort, "preload_dlls"):
            ort.preload_dlls()
    except Exception:
        pass
    if os.name != "nt" or not hasattr(os, "add_dll_directory"):
        return
    root = Path(sys.prefix) / "Lib" / "site-packages"
    for dll_dir in list((root / "nvidia").glob("*/bin")) + [root / "torch" / "lib"]:
        if dll_dir.is_dir():
            try:
                _CUDA_DLL_HANDLES.append(os.add_dll_directory(str(dll_dir)))
            except OSError:
                pass


def resolve_audio_device():
    """PILOT_D01_AUDIO_DEVICE / PILOT_D01_DEVICE: cpu | cuda | auto → (device, compute_type, ek argümanlar)."""
    mode = (os.environ.get("PILOT_D01_AUDIO_DEVICE") or os.environ.get("PILOT_D01_DEVICE") or "cpu").strip().lower()
    if mode not in ("cpu", "cuda", "auto"):
        raise ValueError("Unsupported audio device mode")
    if mode == "cpu":
        return "cpu", "int8", {"cpu_threads": 4}
    preload_cuda_dlls()
    if mode == "cuda":
        return "cuda", "float16", {}
    try:
        import ctranslate2
        if ctranslate2.get_cuda_device_count() > 0:
            return "cuda", "float16", {}
    except Exception:
        pass
    return "cpu", "int8", {"cpu_threads": 4}


def _valid_name(name):
    if not isinstance(name, str) or not normalize(name):
        raise ValueError("Child name must be a non-empty word")
    return name.strip()


def _finite(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def passes_gate(w, s, duration, voiced_check=None):
    """Sabit ASR kapıları (kalibrasyon değil). Olasılık davranışsal güven değildir."""
    if not all(_finite(v) for v in (w.start, w.end, w.probability, s.avg_logprob)):
        return False
    if not 0 <= w.start < w.end <= duration or not .80 <= w.probability <= 1 or s.avg_logprob < -1.0:
        return False
    if voiced_check is not None:
        return bool(voiced_check(float(w.start), float(w.end)))
    return _finite(s.no_speech_prob) and s.no_speech_prob <= .50


def evaluate_words_multi(segments, duration, name=DEFAULT_NAME, voiced_check=None):
    """Her eşleşme ayrı çağrı. status: en az bir kabul → 'accepted'; eşleşme var hiçbiri geçmedi → 'low_confidence'.
    startS/endS: ilk kabul edilen çağrı (tek çağrı bekleyen kodla uyum için)."""
    name = _valid_name(name)
    target = normalize(name)
    matches = [(w, s) for s in segments for w in (s.words or []) if normalize(w.word) == target]
    calls = []
    for w, s in matches:
        ok = passes_gate(w, s, duration, voiced_check)
        calls.append(dict(startS=float(w.start) if ok else None, endS=float(w.end) if ok else None,
                          asrStartS=float(w.start) if isinstance(w.start, (int, float)) else None,
                          probability=float(w.probability) if isinstance(w.probability, (int, float)) else None,
                          noSpeechProb=float(s.no_speech_prob) if isinstance(s.no_speech_prob, (int, float)) else None,
                          gate="perde" if voiced_check is not None else "no_speech",
                          status="accepted" if ok else "low_confidence"))
    calls.sort(key=lambda c: (c["asrStartS"] is None, c["asrStartS"]))
    accepted = [c for c in calls if c["status"] == "accepted"]
    status = "accepted" if accepted else ("low_confidence" if calls else "not_found")
    return dict(status=status, startS=accepted[0]["startS"] if accepted else None,
                endS=accepted[0]["endS"] if accepted else None, matchCount=len(matches),
                acceptedCount=len(accepted), calls=calls, name=name, language="tr")


def detect_calls(video, model_path, duration, name=DEFAULT_NAME, voiced_check=None, model_factory=None):
    """Videodaki tüm seslenmeleri arar (faster-whisper, yerel model klasörü)."""
    name = _valid_name(name)
    begin = time.perf_counter()
    load_s = transcribe_s = device = compute_type = None
    result = dict(status="unavailable", startS=None, endS=None, matchCount=None, name=name, language="tr",
                  code="audio_not_configured")
    try:
        path = None if model_path is None else Path(model_path)
        if path is None or not path.is_absolute() or not all(
                (path / f).is_file() for f in ("model.bin", "config.json", "tokenizer.json")):
            return result
        # Cihaz (ve CUDA'da cuDNN ön yüklemesi) faster_whisper içe aktarılmadan ÖNCE belirlenir.
        device, compute_type, extra_kw = resolve_audio_device()
        if model_factory is None:
            try:
                from faster_whisper import WhisperModel
            except ImportError:
                result = dict(result, code="audio_dependency_missing")
                return result
            model_factory = WhisperModel
        t = time.perf_counter()
        model = model_factory(str(path), device=device, compute_type=compute_type, local_files_only=True, **extra_kw)
        load_s = time.perf_counter() - t
        t = time.perf_counter()
        segments, _ = model.transcribe(str(video), language="tr", task="transcribe", word_timestamps=True,
                                       vad_filter=True, condition_on_previous_text=False)
        result = evaluate_words_multi(segments, duration, name, voiced_check)
        transcribe_s = time.perf_counter() - t
        return result
    except Exception:
        result = dict(status="failed", startS=None, endS=None, matchCount=None, name=name, language="tr",
                      code="audio_step_failed")
        return result
    finally:
        result["timings"] = dict(total_s=time.perf_counter() - begin, model_load_s=load_s,
                                 transcribe_s=transcribe_s, device=device, compute_type=compute_type)
