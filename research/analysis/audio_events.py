"""Otonom Türkçe konuşma dökümü ve davranış uyaranı (D01, D02, D08/D09) tarayıcısı.

backend/video_audio_probe.py ile aynı ampirik Whisper sessizlik halüsinasyon
filtresini uygular (no_speech_prob > 0.50, avg_logprob < -1.50, süre < 0.05 sn)
ve sabit tek isim ("Deniz") zorunluluğu olmadan çağrı/yönerge anlarını çıkarır.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
import os
from pathlib import Path
import re
from typing import Any, Optional
import unicodedata


MAX_NO_SPEECH_PROB = 0.50
MIN_AVG_LOGPROB = -1.50
MIN_WORD_DURATION_S = 0.04
UTTERANCE_GAP_S = 1.25

# D02 dikkat/işaret çağrısı anahtar kelimeleri
ATTENTION_TOKENS = {"bak", "baksana", "bakalim", "bakalım", "şuraya", "suraya", "oraya"}

# D08/D09 tek basamaklı sözel yönerge fiil/kalıpları
INSTRUCTION_TOKENS = {
    "ver", "verir", "uzat", "koy", "koyar", "bırak", "birak", "at", "getir", "al",
}
CONTAINER_TOKENS = {"kutuya", "kaba", "sepete", "kutu", "kap"}

# İsim çağrısı (D01) olarak yanlışlıkla seçilmemesi gereken genel Türkçe dolgu/fiil sözcükleri
NON_NAME_TOKENS = (
    ATTENTION_TOKENS
    | INSTRUCTION_TOKENS
    | CONTAINER_TOKENS
    | {
        "bana", "onu", "bunu", "şunu", "sunu", "hadi", "gel", "evet", "hayır", "hayir",
        "tamam", "aferin", "bravo", "güzel", "guzel", "alkış", "alkis", "şimdi", "simdi",
        "burada", "orada", "işte", "iste", "ne", "bu", "şu", "su", "o", "çok", "cok",
        "bir", "iki", "üç", "uc", "anne", "baba", "abla", "abi", "teyze", "anneanne",
        "arabayı", "araba", "kalemi", "kalem", "blokları", "blok", "topu", "top", "küp", "kup",
    }
)

# Yaygın Türkçe çocuk isimleri (ek ipucu; bilinmeyen özel adlar da kısa tekil hitapla yakalanır)
COMMON_CHILD_NAMES = {
    "deniz", "mert", "elif", "ada", "ege", "ela", "zeynep", "ali", "ayşe", "ayse",
    "can", "efe", "defne", "ömer", "omer", "yusuf", "miray", "kerem", "asya", "lina",
}


@dataclass(frozen=True)
class WordToken:
    word: str
    norm: str
    start_s: float
    end_s: float
    probability: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "word": self.word,
            "norm": self.norm,
            "start_s": round(self.start_s, 3),
            "end_s": round(self.end_s, 3),
            "probability": round(self.probability, 3),
        }


@dataclass(frozen=True)
class SpeechStimulus:
    """Konuşmadan otomatik çıkarılan davranış uyaranı adayı."""

    card_id: str  # "D01" | "D02" | "D08" | "D09"
    start_s: float
    end_s: float
    text: str
    confidence: float
    source: str = "automatic_asr"

    def to_dict(self) -> dict[str, Any]:
        return {
            "card_id": self.card_id,
            "start_s": round(self.start_s, 3),
            "end_s": round(self.end_s, 3),
            "text": self.text,
            "confidence": round(self.confidence, 3),
            "source": self.source,
        }


def normalize_tr(text: str) -> str:
    text = unicodedata.normalize("NFC", text).replace("İ", "i").replace("I", "ı")
    return re.sub(r"[^\wçğıöşü]", "", text.casefold())


def filter_whisper_segments(
    segments: Any,
    duration_s: Optional[float] = None,
) -> list[WordToken]:
    """Whisper segmentlerinden sessizlik halüsinasyonlarını temizler."""
    tokens: list[WordToken] = []
    for seg in segments:
        no_speech = getattr(seg, "no_speech_prob", 0.0)
        avg_logprob = getattr(seg, "avg_logprob", 0.0)
        if not math.isfinite(no_speech) or no_speech > MAX_NO_SPEECH_PROB:
            continue
        if not math.isfinite(avg_logprob) or avg_logprob < MIN_AVG_LOGPROB:
            continue
        for w in getattr(seg, "words", None) or []:
            start = float(getattr(w, "start", -1.0))
            end = float(getattr(w, "end", -1.0))
            prob = float(getattr(w, "probability", 0.0))
            raw = str(getattr(w, "word", "")).strip()
            norm = normalize_tr(raw)
            if not norm:
                continue
            if not (math.isfinite(start) and math.isfinite(end) and math.isfinite(prob)):
                continue
            if start < 0.0 or end <= start or (end - start) < MIN_WORD_DURATION_S:
                continue
            if duration_s is not None and start > duration_s + 0.25:
                continue
            if prob < 0.35:
                continue
            tokens.append(WordToken(word=raw, norm=norm, start_s=start, end_s=end, probability=prob))
    tokens.sort(key=lambda t: t.start_s)
    return tokens


def group_utterances(tokens: list[WordToken], max_gap_s: float = UTTERANCE_GAP_S) -> list[list[WordToken]]:
    if not tokens:
        return []
    groups: list[list[WordToken]] = [[tokens[0]]]
    for tok in tokens[1:]:
        if tok.start_s - groups[-1][-1].end_s <= max_gap_s:
            groups[-1].append(tok)
        else:
            groups.append([tok])
    return groups


def classify_speech_stimuli(
    tokens: list[WordToken],
    *,
    child_name: Optional[str] = None,
) -> list[SpeechStimulus]:
    """Konuşma dökümünden D01, D02, D08 ve D09 uyaran zamanlarını otomatik çıkarır."""
    stimuli: list[SpeechStimulus] = []
    target_name_norm = normalize_tr(child_name) if child_name else None

    for utt in group_utterances(tokens):
        norms = [t.norm for t in utt]
        text = " ".join(t.word for t in utt)
        mean_prob = sum(t.probability for t in utt) / len(utt)

        # 1) D08 / D09: Tek basamaklı sözel yönerge (en az 2 kelime + yönerge fiili)
        has_instruction_verb = any(n in INSTRUCTION_TOKENS for n in norms)
        has_container = any(n in CONTAINER_TOKENS for n in norms)
        if has_instruction_verb and len(utt) >= 2:
            card_id = "D09" if has_container else "D08"
            stimuli.append(
                SpeechStimulus(
                    card_id=card_id,
                    start_s=utt[0].start_s,
                    end_s=utt[-1].end_s,
                    text=text,
                    confidence=mean_prob,
                )
            )
            continue

        # 2) D02: Dikkat çekme ("Bak", "Baksana", "Şuraya bak")
        if any(n in ATTENTION_TOKENS for n in norms):
            # Aynı cümlede hem isim hem "Bak" varsa (ör. "Mert, bak") her ikisini ayır.
            bak_tok = next(t for t in utt if t.norm in ATTENTION_TOKENS)
            stimuli.append(
                SpeechStimulus(
                    card_id="D02",
                    start_s=bak_tok.start_s,
                    end_s=bak_tok.end_s,
                    text=bak_tok.word,
                    confidence=bak_tok.probability,
                )
            )
            if len(utt) >= 2:
                first = utt[0]
                if first is not bak_tok and (
                    (target_name_norm and first.norm == target_name_norm)
                    or first.norm in COMMON_CHILD_NAMES
                    or (first.norm not in NON_NAME_TOKENS and len(first.norm) >= 3 and first.probability >= 0.70)
                ):
                    stimuli.append(
                        SpeechStimulus(
                            card_id="D01",
                            start_s=first.start_s,
                            end_s=first.end_s,
                            text=first.word,
                            confidence=first.probability,
                        )
                    )
            continue

        # 3) D01: Açık çocuk adı verilmişse tam eşleşme
        if target_name_norm:
            for t in utt:
                if t.norm == target_name_norm and t.probability >= 0.55:
                    stimuli.append(
                        SpeechStimulus(
                            card_id="D01",
                            start_s=t.start_s,
                            end_s=t.end_s,
                            text=t.word,
                            confidence=t.probability,
                        )
                    )
            continue

        # 4) D01 (otonom): Çocuk adı verilmediyse bilinen isim veya 1-2 kelimelik tekil hitap
        matched_known = [t for t in utt if t.norm in COMMON_CHILD_NAMES and t.probability >= 0.55]
        if matched_known:
            t = matched_known[0]
            stimuli.append(
                SpeechStimulus(
                    card_id="D01",
                    start_s=t.start_s,
                    end_s=t.end_s,
                    text=t.word,
                    confidence=t.probability,
                )
            )
        elif len(utt) == 1:
            t = utt[0]
            if t.norm not in NON_NAME_TOKENS and len(t.norm) >= 3 and t.probability >= 0.65:
                stimuli.append(
                    SpeechStimulus(
                        card_id="D01",
                        start_s=t.start_s,
                        end_s=t.end_s,
                        text=t.word,
                        confidence=t.probability,
                    )
                )

    stimuli.sort(key=lambda s: s.start_s)
    return stimuli


def extract_speech_events(
    video_path: str | Path,
    whisper_model_dir: str | Path,
    *,
    duration_s: Optional[float] = None,
    child_name: Optional[str] = None,
    device: str = "cpu",
) -> dict[str, Any]:
    """Videodan offline faster-whisper ile kelimeleri ve uyaran adaylarını çıkarır."""
    os.environ["HF_HUB_OFFLINE"] = "1"
    model_dir = Path(whisper_model_dir)
    if not model_dir.is_dir():
        return {
            "status": "unavailable",
            "reason": f"Whisper model klasörü bulunamadı: {model_dir}",
            "words": [],
            "stimuli": [],
        }

    try:
        from faster_whisper import WhisperModel
    except ImportError as exc:
        return {
            "status": "unavailable",
            "reason": f"faster-whisper kurulu değil: {exc}",
            "words": [],
            "stimuli": [],
        }

    compute_type = "int8_float16" if device == "cuda" else "int8"
    kw = {"cpu_threads": 4} if device == "cpu" else {}
    model = WhisperModel(str(model_dir), device=device, compute_type=compute_type, local_files_only=True, **kw)
    # Duyarlı Silero VAD (threshold=0.15): sessiz oyun aralıklarını atlayarak CPU'da ~15-20x hızlanır;
    # yumuşak Türkçe hitapları ("Bak.", "Mert.") kesmemek için eşik düşük tutulur, 0 kelime dönerse VAD'sız yenilenir.
    segments, _ = model.transcribe(
        str(video_path),
        language="tr",
        task="transcribe",
        word_timestamps=True,
        condition_on_previous_text=False,
        beam_size=5,
        vad_filter=True,
        vad_parameters={
            "threshold": 0.15,
            "min_speech_duration_ms": 80,
            "min_silence_duration_ms": 400,
            "speech_pad_ms": 200,
        },
    )
    tokens = filter_whisper_segments(segments, duration_s=duration_s)
    if not tokens and (duration_s is None or duration_s >= 6.0):
        segments, _ = model.transcribe(
            str(video_path),
            language="tr",
            task="transcribe",
            word_timestamps=True,
            condition_on_previous_text=False,
            beam_size=5,
            vad_filter=False,
        )
        tokens = filter_whisper_segments(segments, duration_s=duration_s)
    stimuli = classify_speech_stimuli(tokens, child_name=child_name)
    return {
        "status": "ok",
        "word_count": len(tokens),
        "words": [t.to_dict() for t in tokens],
        "stimuli": [s.to_dict() for s in stimuli],
    }
