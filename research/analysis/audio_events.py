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
import sys
from typing import Any, Optional
import unicodedata

import numpy as np

_HEADPOSE_BENCH_DIR = str(Path(__file__).resolve().parents[2] / "headpose_benchmark")
if _HEADPOSE_BENCH_DIR not in sys.path:
    sys.path.insert(0, _HEADPOSE_BENCH_DIR)


MAX_NO_SPEECH_PROB = 0.50
MIN_AVG_LOGPROB = -1.50
MIN_WORD_DURATION_S = 0.04
UTTERANCE_GAP_S = 1.25

# D02 dikkat/işaret çağrısı anahtar kelimeleri (Türkçe + İngilizce)
ATTENTION_TOKENS = {"bak", "baksana", "bakalim", "bakalım", "şuraya", "suraya", "oraya", "look"}

# D08/D09 tek basamaklı sözel yönerge fiil/kalıpları (Türkçe + İngilizce)
INSTRUCTION_TOKENS = {
    "ver", "verir", "uzat", "koy", "koyar", "bırak", "birak", "at", "getir", "al",
    "give", "hand", "pass", "put", "place", "drop",
}
CONTAINER_TOKENS = {
    "kutuya", "kaba", "sepete", "kutu", "kap",
    "box", "basket", "bucket", "bin", "bowl", "container",
}

# Whisper'ın tek kelime halinde birleştirebildiği kısa Türkçe yönerge kökleri (ör. "Küpü ver" -> "Köpüver")
FUSED_INSTRUCTION_VERBS = ("ver", "uzat", "koy", "bırak", "birak", "getir")
FUSED_D08_PREFIXES = (
    "küpü", "kupu", "küp", "kup", "topu", "top", "arabayı", "arabayi", "araba",
    "bloğu", "blogu", "blok", "kalemi", "kalem", "bardağı", "bardagi", "fincanı", "fincani",
    "oyuncağı", "oyuncagi", "bebeği", "bebegi", "bana", "onu", "bunu", "şunu", "sunu",
)
FUSED_D09_PREFIXES = ("kutuya", "kaba", "sepete", "kutuyu", "kovaya")


def _match_fused_instruction(norm: str) -> Optional[str]:
    """Whisper'ın birleşik yazdığı Türkçe tek basamaklı yönergeleri ('köpüver', 'kutuyakoy') yakalar."""
    if len(norm) < 6:
        return None
    for verb in FUSED_INSTRUCTION_VERBS:
        if not norm.endswith(verb):
            continue
        prefix = norm[: -len(verb)]
        if len(prefix) < 3:
            continue
        if any(prefix == p or (len(prefix) >= 4 and levenshtein_distance(prefix, p) <= 1) for p in FUSED_D09_PREFIXES):
            return "D09"
        if any(prefix == p or (len(prefix) >= 4 and levenshtein_distance(prefix, p) <= 1) for p in FUSED_D08_PREFIXES):
            return "D08"
    return None

# İsim çağrısı (D01) olarak yanlışlıkla seçilmemesi gereken genel Türkçe/İngilizce dolgu/fiil/halüsinasyon sözcükleri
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
        # Whisper sessiz/YouTube eğitim verisi halüsinasyon kelimeleri
        "abone", "izlediğiniz", "izlediginiz", "teşekkürler", "tesekkurler",
        "altyazı", "altyazi", "beğenmeyi", "begenmeyi", "kanalıma", "kanalima",
        "müzik", "muzik", "hoşçakal", "hoscakal", "hoşçakalın", "hoscakalin",
        # İngilizce dolgu / nesne / halüsinasyon kelimeleri
        "the", "and", "you", "your", "this", "that", "here", "there", "yes", "yeah",
        "yep", "nope", "okay", "good", "great", "nice", "well", "hey", "hello", "come",
        "now", "let", "lets", "want", "see", "what", "where", "who", "how", "mama",
        "mommy", "mom", "dada", "daddy", "dad", "baby", "please", "thank", "thanks",
        "sorry", "wow", "yay", "clap", "smile", "play", "toy", "toys", "car", "ball",
        "book", "block", "blocks", "cup", "spoon", "paper", "crayon",
        "subscribe", "watching", "music", "subtitles", "bye", "goodbye",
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
    no_speech_prob: float = 0.0
    avg_logprob: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "word": self.word,
            "norm": self.norm,
            "start_s": round(self.start_s, 3),
            "end_s": round(self.end_s, 3),
            "probability": round(self.probability, 3),
            "no_speech_prob": round(self.no_speech_prob, 3),
            "avg_logprob": round(self.avg_logprob, 3),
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
    asr_start_s: Optional[float] = None
    asr_end_s: Optional[float] = None
    onset_status: str = "asr_only"  # "refined" | "no_voiced_onset" | "asr_only"
    onset_shift_ms: Optional[int] = None
    noise_floor_db: Optional[float] = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "card_id": self.card_id,
            "start_s": round(self.start_s, 3),
            "end_s": round(self.end_s, 3),
            "text": self.text,
            "confidence": round(self.confidence, 3),
            "source": self.source,
            "asr_start_s": round(self.asr_start_s if self.asr_start_s is not None else self.start_s, 3),
            "asr_end_s": round(self.asr_end_s if self.asr_end_s is not None else self.end_s, 3),
            "onset_status": self.onset_status,
            "onset_shift_ms": self.onset_shift_ms,
            "noise_floor_db": self.noise_floor_db,
        }


def normalize_tr(text: str) -> str:
    text = unicodedata.normalize("NFC", text).replace("İ", "i").replace("I", "ı")
    return re.sub(r"[^\wçğıöşü]", "", text.casefold())


def levenshtein_distance(a: str, b: str) -> int:
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        curr = [i]
        for j, cb in enumerate(b, 1):
            cost = 0 if ca == cb else 1
            curr.append(min(prev[j] + 1, curr[j - 1] + 1, prev[j - 1] + cost))
        prev = curr
    return prev[-1]


def _consonant_skeleton(word: str) -> str:
    return re.sub(r"[aeıioöuü]", "", word)


def name_matches_target(token_norm: str, target_norm: str) -> bool:
    """Fonetik yazım sapmalarını (ör. Brandon <-> Brendan, Ella <-> Ela) güvenli biçimde eşler."""
    if not token_norm or not target_norm:
        return False
    if token_norm == target_norm:
        return True
    if token_norm in NON_NAME_TOKENS:
        return False
    dist = levenshtein_distance(token_norm, target_norm)
    if len(target_norm) >= 5:
        if len(token_norm) < 4:
            return False
        if dist <= 1:
            return True
        if dist <= 2 and (
            token_norm[0] == target_norm[0]
            or _consonant_skeleton(token_norm) == _consonant_skeleton(target_norm)
        ):
            return True
        return False
    return dist <= 1 and len(token_norm) >= 3 and token_norm[0] == target_norm[0]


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
            # Çok temiz konuşma segmentlerinde (no_speech <= 0.15, avg_logprob >= -1.30)
            # kısa 3 harfli özel adların ("Ela" -> "Ella.", "Ada" -> "Adı.") yazım kararsızlığı
            # nedeniyle prob 0.30-0.35 bandına düşebildiği için eşiği 0.30'a indir.
            min_word_prob = 0.30 if (no_speech <= 0.15 and avg_logprob >= -1.30) else 0.35
            if prob < min_word_prob:
                continue
            tokens.append(
                WordToken(
                    word=raw,
                    norm=norm,
                    start_s=start,
                    end_s=end,
                    probability=prob,
                    no_speech_prob=float(no_speech),
                    avg_logprob=float(avg_logprob),
                )
            )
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

        # 1) D08 / D09: Tek basamaklı sözel yönerge (en az 2 kelime + yönerge fiili,
        #    veya Whisper'ın tek kelime birleştirdiği 'köpüver' / 'kutuyakoy' biçimleri)
        has_instruction_verb = any(n in INSTRUCTION_TOKENS for n in norms)
        has_container = any(n in CONTAINER_TOKENS for n in norms)
        fused_cards = [c for c in (_match_fused_instruction(n) for n in norms) if c is not None]
        if (has_instruction_verb and len(utt) >= 2) or fused_cards:
            if has_container or "D09" in fused_cards:
                card_id = "D09"
            else:
                card_id = "D08"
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
                clean_short_call = (
                    first.norm not in NON_NAME_TOKENS
                    and len(first.norm) >= 3
                    and (
                        first.probability >= 0.70
                        or (first.probability >= 0.42 and first.no_speech_prob <= 0.15 and first.avg_logprob >= -1.30)
                    )
                )
                if first is not bak_tok and (
                    (target_name_norm and name_matches_target(first.norm, target_name_norm))
                    or first.norm in COMMON_CHILD_NAMES
                    or clean_short_call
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

        # 3) D01: Açık çocuk adı verilmişse tam veya fonetik yakın eşleşme
        if target_name_norm:
            for t in utt:
                if name_matches_target(t.norm, target_name_norm) and t.probability >= 0.45:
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
            strong_isolated = t.probability >= 0.65
            # Kısa / nadir 3+ harfli özel adlar ("Ela" -> "Ella.", "Ada" -> "Adı."):
            # Segment kesin konuşmaysa (no_speech <= 0.15, avg_logprob >= -1.25) kabul et;
            # ardından refine_stimuli_onsets içinde 70-600 Hz gerçek ses perdesi ile doğrulanır.
            voiced_name_candidate = (
                t.probability >= 0.30
                and t.no_speech_prob <= 0.15
                and t.avg_logprob >= -1.25
            )
            if t.norm not in NON_NAME_TOKENS and len(t.norm) >= 3 and (strong_isolated or voiced_name_candidate):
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


def refine_stimuli_onsets(
    stimuli: list[SpeechStimulus],
    pcm: np.ndarray,
    *,
    sr: int = 16000,
    min_abs_energy_db: float = -55.0,
) -> list[SpeechStimulus]:
    """Celil common/call_onset.py (10 ms enerji + 70-600 Hz perde/voicing) ile Whisper zamanlarını düzeltir.

    Dijital sıfır (-180 dB) sessiz kliplerde kuantizasyon gürültüsüne erken kaymamak için
    etkin eşik en az `min_abs_energy_db` (-55 dB) seviyesinde tutulur.
    """
    if not stimuli or pcm is None or len(pcm) < int(0.1 * sr):
        return list(stimuli)
    try:
        from common.call_onset import refine_call
    except Exception:
        return list(stimuli)

    x = np.asarray(pcm, dtype=np.float32)
    hop = int(sr * 0.010)
    rms_all = np.array(
        [np.sqrt(np.mean(x[i : i + hop] ** 2)) + 1e-9 for i in range(0, max(0, len(x) - hop), hop)],
        dtype=np.float32,
    )
    floor_db = float(np.percentile(20.0 * np.log10(rms_all), 20)) if len(rms_all) else -90.0
    # Dijital sessizlik (-180 dB) durumunda mutlak eşik en az -55 dB olacak şekilde energy_db yükseltilir
    eff_energy_db = max(10.0, min_abs_energy_db - floor_db) if floor_db < -70.0 else 10.0

    refined: list[SpeechStimulus] = []
    for s in stimuli:
        ref = refine_call(x, sr, s.start_s, s.end_s, config={"energy_db": eff_energy_db})
        asr_s = s.asr_start_s if s.asr_start_s is not None else s.start_s
        asr_e = s.asr_end_s if s.asr_end_s is not None else s.end_s
        if ref.get("status") == "refined" and ref.get("startS") is not None:
            new_s = float(ref["startS"])
            new_e = max(new_s + 0.05, float(ref["endS"] if ref.get("endS") is not None else asr_e))
            shift_ms = int(round((new_s - asr_s) * 1000.0))
            refined.append(
                SpeechStimulus(
                    card_id=s.card_id,
                    start_s=new_s,
                    end_s=new_e,
                    text=s.text,
                    confidence=s.confidence,
                    source="asr_plus_call_onset",
                    asr_start_s=asr_s,
                    asr_end_s=asr_e,
                    onset_status="refined",
                    onset_shift_ms=shift_ms,
                    noise_floor_db=ref.get("noiseFloorDb"),
                )
            )
        else:
            # Düşük kelime olasılıklı (<0.55) ve bilinen isim listesinde olmayan D01 adayı
            # 70-600 Hz gerçek insan sesi başlangıcıyla doğrulanamadıysa sessizlik halüsinasyonu sayıp ele.
            if (
                s.card_id == "D01"
                and s.confidence < 0.55
                and normalize_tr(s.text) not in COMMON_CHILD_NAMES
            ):
                continue
            refined.append(
                SpeechStimulus(
                    card_id=s.card_id,
                    start_s=s.start_s,
                    end_s=s.end_s,
                    text=s.text,
                    confidence=s.confidence,
                    source=s.source,
                    asr_start_s=asr_s,
                    asr_end_s=asr_e,
                    onset_status=str(ref.get("status", "no_voiced_onset")),
                    onset_shift_ms=0,
                    noise_floor_db=ref.get("noiseFloorDb"),
                )
            )
    refined.sort(key=lambda item: item.start_s)
    return refined


def audio_levels_db(pcm: np.ndarray, timestamps_s: list[float], *, sr: int = 16000) -> np.ndarray:
    """Mustafa konusmaci.py ile aynı ±30 ms RMS ses seviyesi (dB) profili."""
    levels = np.full(len(timestamps_s), np.nan, dtype=np.float64)
    radius = int(round(0.03 * sr))
    n_pcm = len(pcm)
    for i, ts in enumerate(timestamps_s):
        center = int(round(ts * sr))
        lo, hi = max(0, center - radius), min(n_pcm, center + radius)
        if hi - lo >= max(1, radius):
            rms = float(np.sqrt(np.mean(np.asarray(pcm[lo:hi], dtype=np.float64) ** 2)))
            levels[i] = 20.0 * math.log10(max(rms, 1e-6))
    return levels


def match_speaker_mouth_audio(
    levels: np.ndarray,
    openings_by_id: dict[str, np.ndarray],
    *,
    min_delta: float = 0.025,
    min_corr: float = 0.55,
    min_margin: float = 0.18,
) -> dict[str, Any]:
    """Mustafa isme_tepki/konusmaci.py dudak açıklığı–ses seviyesi korelasyon eşleştiricisi.

    Belirsiz veya iki yüzün benzer korelasyon verdiği durumlarda zorunlu karar vermez
    ('uncertain' veya 'ambiguous' döndürür).
    """
    usable_audio = np.isfinite(levels)
    expected_samples = len(levels)
    minimum_samples = max(6, int(math.floor(0.65 * expected_samples)))
    if int(usable_audio.sum()) < minimum_samples:
        return {"status": "insufficient_audio", "matched_id": None, "candidates": []}
    low, high = np.percentile(levels[usable_audio], [20, 80])
    if high < -45.0 or (high - low) < 10.0:
        return {"status": "insufficient_audio", "matched_id": None, "candidates": []}
    quiet = levels <= (low + 3.0)
    loud = levels >= (high - 3.0)

    candidates: list[dict[str, Any]] = []
    for pid, aperture in openings_by_id.items():
        ap = np.asarray(aperture, dtype=np.float64)
        valid = usable_audio & np.isfinite(ap)
        if int(valid.sum()) < minimum_samples or int((valid & quiet).sum()) < 3 or int((valid & loud).sum()) < 3:
            candidates.append({"person_id": pid, "sample_count": int(valid.sum()), "correlation": None, "mouth_delta": None})
            continue
        delta = float(np.median(ap[valid & loud]) - np.median(ap[valid & quiet]))
        corr = float(np.corrcoef(levels[valid], ap[valid])[0, 1]) if float(np.ptp(ap[valid])) > 1e-6 else 0.0
        candidates.append({
            "person_id": pid,
            "sample_count": int(valid.sum()),
            "correlation": round(corr, 4),
            "mouth_delta": round(delta, 4),
        })

    scored = [c for c in candidates if c["correlation"] is not None]
    if not scored:
        return {"status": "insufficient_face_data", "matched_id": None, "candidates": candidates}
    moving = sorted(
        (c for c in scored if c["mouth_delta"] >= min_delta),
        key=lambda c: c["correlation"],
        reverse=True,
    )
    if not moving or moving[0]["correlation"] < min_corr:
        return {"status": "uncertain", "matched_id": None, "candidates": candidates}
    best = moving[0]
    if len(moving) > 1 and (best["correlation"] - moving[1]["correlation"]) < min_margin:
        return {"status": "ambiguous", "matched_id": None, "candidates": candidates}
    return {"status": "matched", "matched_id": best["person_id"], "candidates": candidates}


def detect_call_speaker(
    video_path: str | Path,
    tracking: Any,
    call_start_s: float,
    call_end_s: float,
    face_model_path: str | Path,
    *,
    pcm: Optional[np.ndarray] = None,
    sr: int = 16000,
    pad_s: float = 0.75,
) -> dict[str, Any]:
    """Çok yetişkinli sahnede çağrı aralığındaki konuşmacıyı Mustafa dudak–ses korelasyonuyla sınar."""
    adults = getattr(tracking, "adult_tracks", None) or []
    if len(adults) < 2:
        return {"status": "not_needed_single_adult", "matched_id": None, "candidates": []}

    if pcm is None:
        try:
            from faster_whisper.audio import decode_audio
            pcm = decode_audio(str(video_path), sampling_rate=sr)
        except Exception:
            return {"status": "audio_unavailable", "matched_id": None, "candidates": []}

    import contextlib
    import cv2
    import mediapipe as mp
    from mediapipe.tasks.python import BaseOptions
    from mediapipe.tasks.python.vision import FaceLandmarker, FaceLandmarkerOptions, RunningMode

    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return {"status": "video_unavailable", "matched_id": None, "candidates": []}

    w, h = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    fps = float(cap.get(cv2.CAP_PROP_FPS) or getattr(tracking, "fps", 24.0) or 24.0)
    dur = float(getattr(tracking, "duration_s", 0.0) or (cap.get(cv2.CAP_PROP_FRAME_COUNT) / max(fps, 1.0)))
    t0 = max(0.0, call_start_s - pad_s)
    t1 = min(dur, max(call_end_s, call_start_s + 0.4) + pad_s)
    f0 = max(0, int(round(t0 * fps)))
    f1 = max(f0 + 1, int(round(t1 * fps)))
    step = max(1, int(round(fps / 12.0)))

    # Her yetişkin için odak kırpma penceresi
    crops: dict[str, tuple[int, int, int, int]] = {}
    for ad in adults:
        ax1, ay1, ax2, ay2 = ad.anchor_bbox
        cx, cy = 0.5 * (ax1 + ax2), 0.5 * (ay1 + ay2)
        cw, ch = 0.34, 0.48
        nx1 = max(0.0, min(1.0 - cw, cx - 0.5 * cw))
        ny1 = max(0.0, min(1.0 - ch, cy - 0.5 * ch))
        crops[ad.person_id] = (
            int(nx1 * w),
            int(ny1 * h),
            int(min(1.0, nx1 + cw) * w),
            int(min(1.0, ny1 + ch) * h),
        )

    @contextlib.contextmanager
    def _quiet():
        try:
            saved = os.dup(2)
            dn = os.open(os.devnull, os.O_WRONLY)
            try:
                os.dup2(dn, 2)
                yield
            finally:
                os.dup2(saved, 2)
                os.close(saved)
                os.close(dn)
        except Exception:
            yield

    from .person_tracker import load_mediapipe_base_options

    opts = FaceLandmarkerOptions(
        base_options=load_mediapipe_base_options(face_model_path),
        running_mode=RunningMode.IMAGE,
        num_faces=2,
        min_face_detection_confidence=0.35,
        min_face_presence_confidence=0.35,
    )

    timestamps: list[float] = []
    openings: dict[str, list[float]] = {pid: [] for pid in crops}
    try:
        with _quiet():
            lm = FaceLandmarker.create_from_options(opts)
        try:
            cap.set(cv2.CAP_PROP_POS_FRAMES, f0)
            for fi in range(f0, f1):
                if (fi - f0) % step != 0:
                    if not cap.grab():
                        break
                    continue
                ok, fr = cap.read()
                if not ok:
                    break
                timestamps.append(fi / fps)
                rgb = cv2.cvtColor(fr, cv2.COLOR_BGR2RGB)
                for pid, (x1, y1, x2, y2) in crops.items():
                    if x2 - x1 < 24 or y2 - y1 < 24:
                        openings[pid].append(float("nan"))
                        continue
                    crop = np.ascontiguousarray(rgb[y1:y2, x1:x2])
                    res = lm.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=crop))
                    val = float("nan")
                    if res.face_landmarks:
                        pts = np.array([[p.x * (x2 - x1), p.y * (y2 - y1)] for p in res.face_landmarks[0]], dtype=np.float64)
                        scale = float(np.linalg.norm(pts[33] - pts[263]))
                        if np.isfinite(scale) and scale >= 10.0:
                            gaps = np.linalg.norm(pts[[13, 82, 312]] - pts[[14, 87, 317]], axis=1)
                            val = float(np.median(gaps) / scale)
                    openings[pid].append(val)
        finally:
            lm.close()
    finally:
        cap.release()

    if len(timestamps) < 6:
        return {"status": "insufficient_face_data", "matched_id": None, "candidates": []}

    levels = audio_levels_db(pcm, timestamps, sr=sr)
    return match_speaker_mouth_audio(levels, {pid: np.asarray(vals, dtype=np.float64) for pid, vals in openings.items()})


_CUDA_DLL_HANDLES: list[Any] = []


def _preload_cuda_dlls() -> None:
    """Windows'ta ctranslate2 CUDA için torch/lib ve nvidia/*/bin DLL dizinlerini kaydeder."""
    if os.name != "nt":
        return
    sp = Path(sys.prefix) / "Lib" / "site-packages"
    dirs = [sp / "torch" / "lib"]
    if (sp / "nvidia").is_dir():
        dirs.extend(sorted((sp / "nvidia").glob("*/bin")))
    cur_path = os.environ.get("PATH", "")
    for d in dirs:
        if not d.is_dir():
            continue
        ds = str(d)
        if hasattr(os, "add_dll_directory"):
            try:
                _CUDA_DLL_HANDLES.append(os.add_dll_directory(ds))
            except OSError:
                pass
        if ds not in cur_path:
            cur_path = ds + os.pathsep + cur_path
    os.environ["PATH"] = cur_path


def _resolve_asr_device(device: str) -> str:
    if device != "auto":
        return device
    _preload_cuda_dlls()
    try:
        import ctranslate2
        if ctranslate2.get_cuda_device_count() > 0:
            return "cuda"
    except Exception:
        pass
    return "cpu"


def _audio_has_speech_energy(pcm: Optional[np.ndarray], *, min_peak_db: float = -42.0) -> bool:
    """Ses kaydında sessizlik üstü gerçek konuşma enerjisi bulunup bulunmadığını hızlıca sınar."""
    if pcm is None or len(pcm) < 400:
        return False
    x = np.asarray(pcm, dtype=np.float32)
    win = 400  # 25 ms @ 16 kHz
    n_win = len(x) // win
    if n_win <= 0:
        return False
    frames = x[: n_win * win].reshape(n_win, win)
    rms = np.sqrt(np.mean(frames * frames, axis=1))
    peak = float(np.percentile(rms, 98))
    peak_db = 20.0 * math.log10(max(peak, 1e-9))
    return peak_db >= min_peak_db


def extract_speech_events(
    video_path: str | Path,
    whisper_model_dir: str | Path,
    *,
    duration_s: Optional[float] = None,
    child_name: Optional[str] = None,
    device: str = "auto",
    refine_onsets: bool = True,
    language: Optional[str] = None,
) -> dict[str, Any]:
    """Videodan offline faster-whisper + Celil call_onset (10 ms perde) ile uyaranları çıkarır."""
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
        from faster_whisper.audio import decode_audio
    except ImportError as exc:
        return {
            "status": "unavailable",
            "reason": f"faster-whisper kurulu değil: {exc}",
            "words": [],
            "stimuli": [],
        }

    resolved_device = _resolve_asr_device(device)
    if resolved_device == "cuda":
        _preload_cuda_dlls()

    raw_lang = language if language is not None else os.environ.get("ANALYSIS_ASR_LANGUAGE", "tr")
    resolved_language = None if str(raw_lang).strip().lower() in ("auto", "none", "") else str(raw_lang).strip()
    detected_language = resolved_language or "auto"
    cached_pcm: Optional[np.ndarray] = None

    def _get_pcm() -> Optional[np.ndarray]:
        nonlocal cached_pcm
        if cached_pcm is None:
            try:
                cached_pcm = decode_audio(str(video_path), sampling_rate=16000)
            except Exception:
                cached_pcm = None
        return cached_pcm

    def _run_pass(model: Any, lang: Optional[str], *, vad: bool) -> tuple[list[WordToken], Any]:
        kw: dict[str, Any] = {
            "language": lang,
            "task": "transcribe",
            "word_timestamps": True,
            "condition_on_previous_text": False,
            "beam_size": 5,
            "vad_filter": vad,
        }
        if vad:
            kw["vad_parameters"] = {
                "threshold": 0.15,
                "min_speech_duration_ms": 80,
                "min_silence_duration_ms": 400,
                "speech_pad_ms": 300,
            }
        segments, info = model.transcribe(str(video_path), **kw)
        return filter_whisper_segments(segments, duration_s=duration_s), info

    class _AsrModelLoadError(RuntimeError):
        pass

    def _transcribe_with(dev: str):
        nonlocal detected_language
        compute_type = "int8_float16" if dev == "cuda" else "int8"
        kw = {"cpu_threads": 4} if dev == "cpu" else {}
        try:
            model = WhisperModel(str(model_dir), device=dev, compute_type=compute_type, local_files_only=True, **kw)
        except Exception as load_exc:
            raise _AsrModelLoadError(str(load_exc)) from load_exc
        # 1) Önce birincil dil (varsayılan 'tr') + duyarlı Silero VAD; 0 kelimeyse VAD'sız yenile.
        toks, info = _run_pass(model, resolved_language, vad=True)
        if not toks and (duration_s is None or duration_s >= 4.0):
            toks, info = _run_pass(model, resolved_language, vad=False)
        if toks:
            if resolved_language is None and info is not None and getattr(info, "language", None):
                detected_language = str(info.language)
            return toks

        # 2) Varsayılan 'tr' 0 kelime döndürdüyse VE ses kaydında gerçek konuşma enerjisi varsa
        #    Türkçe dışı gerçek videolar (ör. İngilizce) için otomatik dil algılama yedeği çalıştır.
        if resolved_language == "tr" and _audio_has_speech_energy(_get_pcm()):
            auto_toks, auto_info = _run_pass(model, None, vad=True)
            if not auto_toks:
                auto_toks, auto_info = _run_pass(model, None, vad=False)
            auto_lang = str(getattr(auto_info, "language", "") or "")
            auto_prob = float(getattr(auto_info, "language_probability", 0.0) or 0.0)
            if auto_toks and auto_lang and auto_lang != "tr" and auto_prob >= 0.55:
                detected_language = auto_lang
                return auto_toks
        return toks

    def _error_status_for(exc: Exception) -> tuple[str, str]:
        if isinstance(exc, _AsrModelLoadError):
            return "error", f"ASR modeli yüklenemedi: {exc}"
        msg = str(exc).lower()
        if any(k in msg for k in ("no audio", "audio stream", "invalid data", "averror", "does not contain any stream", "could not find codec")):
            return "no_audio", f"Ses akışı çözümlenemedi veya videoda ses kaydı yok: {exc}"
        return "error", f"ASR çözümleme hatası: {exc}"

    used_device = resolved_device
    try:
        tokens = _transcribe_with(resolved_device)
    except Exception as exc:
        if resolved_device == "cuda":
            used_device = "cpu"
            try:
                tokens = _transcribe_with("cpu")
            except Exception as cpu_exc:
                err_status, err_reason = _error_status_for(cpu_exc)
                return {
                    "status": err_status,
                    "device": used_device,
                    "reason": err_reason,
                    "word_count": 0,
                    "words": [],
                    "stimuli": [],
                }
        else:
            err_status, err_reason = _error_status_for(exc)
            return {
                "status": err_status,
                "device": used_device,
                "reason": err_reason,
                "word_count": 0,
                "words": [],
                "stimuli": [],
            }
    stimuli = classify_speech_stimuli(tokens, child_name=child_name)
    if refine_onsets and stimuli:
        pcm = _get_pcm()
        if pcm is not None:
            stimuli = refine_stimuli_onsets(stimuli, pcm, sr=16000)
    return {
        "status": "ok",
        "device": used_device,
        "language": detected_language,
        "word_count": len(tokens),
        "words": [t.to_dict() for t in tokens],
        "stimuli": [s.to_dict() for s in stimuli],
    }
