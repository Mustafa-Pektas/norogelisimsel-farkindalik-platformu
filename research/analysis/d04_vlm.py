"""D04 (Hayali / Sembolik Oyun — Mış Gibi Yapma) iki aşamalı yerel açık-ağırlıklı VLM değerlendiricisi.

`docs/D04_VLM_FIZIBILITE.md` belgesindeki iki aşamalı (gated) mimariyi ve kanıt-sınırı
disiplinini birebir uygular:
  - Aşama 1 (Ücretsiz/Yerel CPU): Mevcut 9 kartın (`D01–D03, D05–D10`) dışındaki
    odaklanmış çocuk oyun pencerelerini veya sembolik oyun ipucu içeren konuşma anlarını
    seçer (videoda en fazla 3 aday pencere, çocuk + oyun alanı kırpılmış 4 ardışık kare).
  - Aşama 2 (Yerel Açık-Ağırlıklı VLM — $0 API, tam KVKK uyumu):
      1) Yerel Ollama Vision HTTP API (`http://127.0.0.1:11434`, ör. `qwen2.5vl:3b`, `gemma3:4b`, `minicpm-v`)
      2) Yerel HuggingFace önbelleği (`local_files_only=True`, ör. `SmolVLM-500M-Instruct`)
  - Zorunlu güvenlik ve çekinme kuralları:
      * Sembolik oyun nesnesi (bebek/fincan/kaşık/telefon vb.) yoksa ASLA yanlış Kırmızı
        üretmez (`None` döner — Mert gibi yalnızca araba/kalem videoları korunur).
      * Güven skoru < 0.70 veya < 2 kanıt karesi varsa zorunlu karar vermez (`uncertain`).
      * Yerel vision modeli kurulu değilse 0 sn ek yükle temizce `None` döner.
      * Klinik tanı / otizm iddiası içeren çıktı metinleri güvenlik filtresinden geçirilir.
"""
from __future__ import annotations

import base64
import json
import math
import os
import re
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable, Optional

import cv2
import numpy as np

from .audio_events import SpeechStimulus
from .person_tracker import SceneTrackingResult
from .pose_tracker import PoseTrackResult

PRETEND_SPEECH_KEYWORDS = (
    "bebek", "bebeğ", "mama", "yedir", "içir", "icir", "uyut", "uyu",
    "pişir", "pisir", "çay", "cay", "kahve", "telefon", "alo", "doktor",
    "fincan", "biberon", "kaşık", "kasik", "süt", "sut",
)

PRETEND_OBJECT_KEYWORDS = (
    "doll", "baby", "cup", "mug", "spoon", "bottle", "teapot", "plate",
    "bowl", "phone", "telephone", "teddy", "bear", "plush", "bebek",
    "fincan", "bardak", "kaşık", "biberon", "telefon",
)

PRETEND_ACTION_TYPES = {
    "pretend_feeding",
    "self_drinking",
    "pretend_phone",
    "pretend_cooking",
    "pretend_caring",
    "symbolic_play",
}

NON_PRETEND_ACTION_TYPES = {
    "functional_manipulation",
    "banging_throwing",
    "none",
}

OLLAMA_VISION_PREFIXES = (
    "qwen2.5vl",
    "qwen2.5-vl",
    "qwen2-vl",
    "gemma3",
    "minicpm-v",
    "llava",
    "llama3.2-vision",
    "granite3.2-vision",
    "moondream",
    "pixtral",
    "bakllava",
)

DIAGNOSTIC_BANNED_RE = re.compile(
    r"\b(otizm\w*|autis\w*|tanı\w*|teşhis\w*|hastalık\w*|bozukluk\w*|klinik\s+olarak)\b",
    re.IGNORECASE,
)

D04_SYSTEM_PROMPT = (
    "Sen çocuk oyun videolarında YALNIZCA görsel gözlem yapan nesnel bir video analiz yardımcısısın. "
    "Asla tıbbi/klinik tanı veya 'otizm' kelimesi kullanma. "
    "Sana aynı pencereden 4 ardışık video karesi veriliyor. Görevin çocuğun sembolik / hayali oyun "
    "(ör. boş fincan/kaşıkla oyuncak bebeğe su içirme veya yemek yedirme, boş fincanı kendi ağzına götürüp "
    "içiyormuş gibi yapma, oyuncağı telefon gibi kulağa tutma, bebeği uyutma) yapıp yapmadığını değerlendirmek.\n"
    "Kurallar:\n"
    "1. Yalnız araba sürme, blok dizme, kutuya koyma veya kalemle çizme sembolik oyun DEĞİLDİR -> functional_manipulation.\n"
    "2. Görüntü bulanık/kapatılmışsa veya nesne seçilemiyorsa -> unclear.\n"
    "3. SADECE aşağıdaki JSON nesnesini döndür (başka metin ekleme):\n"
    '{"visible_objects": ["..."], "interaction_type": "pretend_feeding|self_drinking|pretend_phone|pretend_cooking|pretend_caring|symbolic_play|functional_manipulation|banging_throwing|none|unclear", '
    '"target": "doll_mouth|child_mouth|child_ear|table_floor|none|unclear", '
    '"confidence": 0.0, "evidence_frame_indices": [1, 2], "reason_tr": "Kısa nesnel Türkçe görsel özet."}'
)


def detect_ollama_vision_model(
    base_url: Optional[str] = None,
    preferred_model: Optional[str] = None,
    timeout_s: float = 1.0,
) -> Optional[str]:
    """Yerel Ollama sunucusunda kurulu bir vision (görsel-dil) modeli varsa adını döndürür."""
    url = (base_url or os.environ.get("ANALYSIS_OLLAMA_URL") or "http://127.0.0.1:11434").rstrip("/")
    try:
        req = urllib.request.Request(f"{url}/api/tags", headers={"Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except Exception:
        return None

    names = [str(m.get("name") or "") for m in data.get("models") or [] if m.get("name")]
    if not names:
        return None
    if preferred_model:
        for n in names:
            if n == preferred_model or n.startswith(preferred_model + ":"):
                return n
    for pref in OLLAMA_VISION_PREFIXES:
        for n in names:
            low = n.lower()
            if low.startswith(pref):
                # gemma3:1b metin-yalnızdır (vision >=4b)
                if pref == "gemma3" and (":1b" in low or ":270m" in low):
                    continue
                return n
    return None


def _child_play_crop_box(
    tracking: SceneTrackingResult,
    pose_tracks: Optional[PoseTrackResult],
    t_s: float,
    w: int,
    h: int,
) -> tuple[int, int, int, int]:
    """Çocuk + önündeki masa/halı oyun alanını kapsayan geniş kırpım kutusu (küçük fincan/bebek görünürlüğü için)."""
    cx, cy = 0.5 * w, 0.55 * h
    side_w, side_h = int(0.55 * w), int(0.65 * h)
    if tracking.child_track is not None:
        bx1, by1, bx2, by2 = tracking.child_track.anchor_bbox
        cx = 0.5 * (bx1 + bx2) * w
        cy = min(0.72 * h, (by2 + 0.14) * h)
        bw = max(0.12 * w, (bx2 - bx1) * w)
        side_w = int(max(0.44 * w, min(0.78 * w, bw * 4.2)))
        side_h = int(max(0.52 * h, min(0.82 * h, bw * 3.8)))
    if pose_tracks is not None and pose_tracks.frame_count > 0:
        pi = min(pose_tracks.frame_count - 1, max(0, int(round(t_s * pose_tracks.sample_fps))))
        k = pose_tracks.child[pi]
        pts = k[[5, 6, 7, 8, 9, 10]]
        valid = pts[np.all(np.isfinite(pts), axis=1)]
        if len(valid) >= 2:
            cx = 0.5 * cx + 0.5 * float(np.mean(valid[:, 0]))
            cy = 0.4 * cy + 0.6 * float(np.max(valid[:, 1]))
    x1 = max(0, int(round(cx - 0.5 * side_w)))
    y1 = max(0, int(round(cy - 0.45 * side_h)))
    x2 = min(w, x1 + side_w)
    y2 = min(h, y1 + side_h)
    x1 = max(0, x2 - side_w)
    y1 = max(0, y2 - side_h)
    return (x1, y1, x2, y2)


def propose_d04_candidate_windows(
    tracking: SceneTrackingResult,
    pose_tracks: Optional[PoseTrackResult],
    stimuli: list[SpeechStimulus],
    existing_findings: list[Any],
    *,
    speech_words: Optional[list[dict[str, Any]]] = None,
    max_windows: int = 4,
    window_s: float = 7.0,
) -> list[dict[str, Any]]:
    """Aşama 1: Mevcut 9 kartın dışındaki aday hayali oyun pencerelerini çıkarır.

    Ham kol savurma hızı yerine sembolik oyunun kinematik imzasını puanlar:
      - Kontrollü el manipülasyonu (fincan/kaşık tutma ve eğme: orta hız, aşırı savurma değil),
      - Elin gövde/yüz/oyuncak bebek hizasına kalkması (`max_raise` ve `min_dnose`),
      - Çocuğun başının oyun alanına/bebeğe odaklanması (`pitch_deg >= 8°`),
      - Mevcut kartlar arasındaki farklı boş oyun aralıklarından dengeli seçim (gap diversity).
    """
    dur = float(tracking.duration_s)
    if dur < 4.0:
        return []

    eff_win = min(window_s, max(4.0, dur - 1.0))
    candidates: list[dict[str, Any]] = []
    # 1) Konuşma içinde hayali oyun ipucu (bebek, mama, içir, uyut, telefon...)
    for w_item in speech_words or []:
        tok = str(w_item.get("word") or w_item.get("text") or "").lower()
        if any(kw in tok for kw in PRETEND_SPEECH_KEYWORDS):
            ws = max(0.0, float(w_item.get("start_s", 0.0)) - 0.5)
            we = min(dur, ws + eff_win)
            if not any(abs(ws - c["start_s"]) < 4.0 for c in candidates):
                candidates.append({"start_s": round(ws, 2), "end_s": round(we, 2), "trigger": "speech_cue", "cue_word": tok})

    # 2) Mevcut 9 kartın aktif olmadığı boş oyun aralıklarını (free gaps) bul
    # Uzun videolarda diğer kartların hemen önü/arkasındaki kol indirme/kaldırma geçişlerini (1.8 sn) dışla
    pad_busy = 1.8 if dur > 25.0 else 0.5
    busy_raw: list[tuple[float, float]] = []
    for f in existing_findings:
        if f.start_s is not None and f.end_s is not None:
            busy_raw.append((max(0.0, float(f.start_s) - pad_busy), min(dur, float(f.end_s) + pad_busy)))
    busy_raw.sort()
    busy: list[tuple[float, float]] = []
    for ba, bb in busy_raw:
        if busy and ba <= busy[-1][1]:
            busy[-1] = (busy[-1][0], max(busy[-1][1], bb))
        else:
            busy.append((ba, bb))

    def _overlaps_busy(a: float, b: float) -> bool:
        return any(max(a, ba) < min(b, bb) for ba, bb in busy)

    def _gap_bounds(mid_t: float) -> tuple[int, float, float]:
        idx = 0
        g_start = 0.0
        for ba, bb in busy:
            if mid_t >= bb:
                idx += 1
                g_start = bb
            elif mid_t <= ba:
                return idx, g_start, ba
        return idx, g_start, dur

    if pose_tracks is not None and pose_tracks.frame_count >= 12:
        pfps = max(1.0, float(pose_tracks.sample_fps))
        c_arr = pose_tracks.child
        wrists = c_arr[:, [9, 10], :]
        speed = np.zeros(len(wrists), dtype=np.float64)
        for i in range(1, len(wrists)):
            ds = [
                float(np.linalg.norm(wrists[i, hi] - wrists[i - 1, hi]))
                for hi in (0, 1)
                if np.all(np.isfinite(wrists[i, hi])) and np.all(np.isfinite(wrists[i - 1, hi]))
            ]
            speed[i] = max(ds) if ds else 0.0

        child_obs = tracking.child_track.observations if tracking.child_track is not None else []
        scored_by_gap: dict[int, list[tuple[float, float, float]]] = {}
        step_s = 2.5
        t = 1.5
        while t + eff_win <= dur - 0.5:
            a, b = t, min(dur, t + eff_win)
            if not _overlaps_busy(a, b):
                i0, i1 = int(round(a * pfps)), min(len(speed), int(round(b * pfps)))
                seg_sp = speed[i0:i1]
                seg_c = c_arr[i0:i1]
                if len(seg_sp) >= 4:
                    active = float(np.mean(seg_sp > 2.0))
                    med_sp = float(np.median(seg_sp))
                    max_sp = float(np.max(seg_sp))
                    if max_sp >= 8.0 and (active >= 0.20 or max_sp >= 25.0):
                        # Kontrollü manipülasyon eğrisi: nazik fincan/bebek tutma (3..18 px/kare) > aşırı kol savurma (>32 px)
                        if 2.5 <= med_sp <= 18.0:
                            sp_score = 1.35
                        elif med_sp < 2.5:
                            sp_score = 0.85 if max_sp >= 25.0 else 0.45
                        elif med_sp <= 30.0:
                            sp_score = 1.0
                        else:
                            sp_score = 0.55

                        d_nose_vals: list[float] = []
                        raise_vals: list[float] = []
                        for row in seg_c:
                            has_torso = np.all(np.isfinite(row[[5, 6, 11, 12]]))
                            sh_mid = 0.5 * (row[5] + row[6]) if has_torso else None
                            hip_mid = 0.5 * (row[11] + row[12]) if has_torso else None
                            torso = max(20.0, float(hip_mid[1] - sh_mid[1])) if has_torso else 70.0
                            for hi in (9, 10):
                                if np.all(np.isfinite(row[hi])):
                                    if np.all(np.isfinite(row[0])):
                                        d_nose_vals.append(float(np.linalg.norm(row[hi] - row[0])) / torso)
                                    if hip_mid is not None:
                                        raise_vals.append(float(hip_mid[1] - row[hi, 1]) / torso)

                        max_raise = max(raise_vals) if raise_vals else 0.2
                        min_dnose = min(d_nose_vals) if d_nose_vals else 1.2
                        elev_score = max(0.25, min(1.35, 0.35 + 0.85 * max(0.0, max_raise)))
                        prox_score = 1.25 if min_dnose <= 0.72 else (1.05 if min_dnose <= 0.95 else 0.70)

                        pitches = [o.pitch_deg for o in child_obs if a <= o.time_s <= b and o.pitch_deg is not None]
                        focus_score = 1.20 if (pitches and float(np.median(pitches)) >= 8.0) else 0.90

                        mid_t = 0.5 * (a + b)
                        g_idx, g_lo, g_hi = _gap_bounds(mid_t)
                        g_span = max(1.0, g_hi - g_lo)
                        edge_dist = min(mid_t - g_lo, g_hi - mid_t) / (0.5 * g_span)
                        center_bonus = 0.85 + 0.30 * max(0.0, min(1.0, edge_dist))

                        total_score = sp_score * elev_score * prox_score * focus_score * center_bonus
                        scored_by_gap.setdefault(g_idx, []).append((total_score, a, b))
            t += step_s

        for g_list in scored_by_gap.values():
            g_list.sort(key=lambda x: x[0], reverse=True)

        # Önce her bağımsız oyun boşluğunun (gap) en güçlü adayını al (zamansal çeşitlilik)
        gap_winners = sorted(
            (g_list[0] for g_list in scored_by_gap.values() if g_list),
            key=lambda x: x[0],
            reverse=True,
        )
        all_remaining = sorted(
            (item for g_list in scored_by_gap.values() for item in g_list[1:]),
            key=lambda x: x[0],
            reverse=True,
        )
        for _, a, b in gap_winners + all_remaining:
            if len(candidates) >= max_windows:
                break
            if any(max(a, c["start_s"]) < min(b, c["end_s"]) + 1.5 for c in candidates):
                continue
            candidates.append({"start_s": round(a, 2), "end_s": round(b, 2), "trigger": "focused_play_motion"})

    return candidates[:max_windows]


def _extract_cropped_jpegs(
    video_path: str | Path,
    tracking: SceneTrackingResult,
    pose_tracks: Optional[PoseTrackResult],
    start_s: float,
    end_s: float,
    n_frames: int = 5,
) -> tuple[list[float], list[bytes]]:
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return [], []
    times_out: list[float] = []
    jpegs_out: list[bytes] = []
    try:
        fps = float(cap.get(cv2.CAP_PROP_FPS) or tracking.fps or 24.0)
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        w = tracking.video_width or int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        h = tracking.video_height or int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        sample_ts = [round(start_s + (end_s - start_s) * (i + 0.5) / n_frames, 2) for i in range(n_frames)]
        for t in sample_ts:
            fi = int(round(t * fps))
            if total > 0:
                fi = min(total - 1, max(0, fi))
            cap.set(cv2.CAP_PROP_POS_FRAMES, fi)
            ok, fr = cap.read()
            if not ok or fr is None:
                continue
            x1, y1, x2, y2 = _child_play_crop_box(tracking, pose_tracks, t, w, h)
            crop = fr[y1:y2, x1:x2]
            if crop.size == 0:
                crop = fr
            # En fazla 512px genişlik (VLM token ve hız dengesi)
            ch, cw = crop.shape[:2]
            if cw > 512:
                nh = max(64, int(round(ch * 512 / cw)))
                crop = cv2.resize(crop, (512, nh), interpolation=cv2.INTER_AREA)
            ok_enc, buf = cv2.imencode(".jpg", crop, [int(cv2.IMWRITE_JPEG_QUALITY), 88])
            if ok_enc:
                times_out.append(t)
                jpegs_out.append(buf.tobytes())
    finally:
        cap.release()
    return times_out, jpegs_out


def _call_ollama_vision(
    model_name: str,
    jpegs: list[bytes],
    times_s: list[float],
    *,
    base_url: Optional[str] = None,
    timeout_s: float = 90.0,
) -> Optional[dict[str, Any]]:
    url = (base_url or os.environ.get("ANALYSIS_OLLAMA_URL") or "http://127.0.0.1:11434").rstrip("/")
    b64_imgs = [base64.b64encode(b).decode("ascii") for b in jpegs]
    user_msg = (
        f"Bu {len(jpegs)} ardışık kare video zamanları {times_s} sn aralığından alınmıştır. "
        "Çocuğun sembolik / hayali oyun (D04) yapıp yapmadığını yalnızca JSON formatında değerlendir."
    )
    payload = {
        "model": model_name,
        "stream": False,
        "format": "json",
        "options": {"temperature": 0.0, "num_predict": 260},
        "messages": [
            {"role": "system", "content": D04_SYSTEM_PROMPT},
            {"role": "user", "content": user_msg, "images": b64_imgs},
        ],
    }
    req = urllib.request.Request(
        f"{url}/api/chat",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
        raw = json.loads(resp.read().decode("utf-8"))
    content = str(((raw.get("message") or {}).get("content")) or "").strip()
    return _parse_json_object(content)


def _parse_json_object(text: str) -> Optional[dict[str, Any]]:
    if not text:
        return None
    s = text.strip()
    if s.startswith("```"):
        s = re.sub(r"^```[a-zA-Z]*\s*", "", s)
        s = re.sub(r"\s*```$", "", s)
    try:
        obj = json.loads(s)
        return obj if isinstance(obj, dict) else None
    except Exception:
        m = re.search(r"\{.*\}", s, flags=re.DOTALL)
        if not m:
            return None
        try:
            obj = json.loads(m.group(0))
            return obj if isinstance(obj, dict) else None
        except Exception:
            return None


def _sanitize_reason(text: str, fallback: str) -> str:
    clean = (text or "").strip()
    if not clean or DIAGNOSTIC_BANNED_RE.search(clean):
        return fallback
    return clean[:240]


def interpret_d04_vlm_response(
    raw: Optional[dict[str, Any]],
    *,
    window_start_s: float,
    window_end_s: float,
    frame_times_s: list[float],
    trigger: str,
    vlm_model: str,
    min_confidence: float = 0.70,
) -> Optional[dict[str, Any]]:
    """VLM JSON yanıtını `D04_VLM_FIZIBILITE.md` kanıt ve çekinme kurallarıyla doğrular."""
    if not isinstance(raw, dict):
        return None

    vis_objs = [str(o).strip().lower() for o in (raw.get("visible_objects") or []) if str(o).strip()]
    action = str(raw.get("interaction_type") or raw.get("action_category") or "unclear").strip().lower()
    target = str(raw.get("target") or "unclear").strip().lower()
    try:
        conf = float(raw.get("confidence", 0.0))
        if not math.isfinite(conf):
            conf = 0.0
    except Exception:
        conf = 0.0
    conf = max(0.0, min(1.0, conf))

    ev_idx = raw.get("evidence_frame_indices")
    ev_times = raw.get("evidence_frames_s")
    if isinstance(ev_idx, list):
        valid_ev = [
            frame_times_s[int(i) - 1]
            for i in ev_idx
            if isinstance(i, (int, float)) and 1 <= int(i) <= len(frame_times_s)
        ]
    elif isinstance(ev_times, list):
        valid_ev = [float(t) for t in ev_times if isinstance(t, (int, float))]
    else:
        valid_ev = []

    has_pretend_material = any(any(kw in o for kw in PRETEND_OBJECT_KEYWORDS) for o in vis_objs)
    reason_raw = str(raw.get("reason_tr") or "")

    # 1) Sembolik oyun nesnesi ve hayali eylem yoksa -> uygulanabilir D04 bağlamı yok (Mert gibi videolar korunur)
    if action not in PRETEND_ACTION_TYPES and not has_pretend_material:
        return None

    metrics = {
        "vlm_backend": "local_vlm",
        "vlm_model": vlm_model,
        "trigger": trigger,
        "visible_objects": vis_objs,
        "interaction_type": action,
        "target": target,
        "vlm_confidence": round(conf, 3),
        "evidence_frames_s": [round(t, 2) for t in valid_ev],
        "has_pretend_material": has_pretend_material,
    }

    # 2) Sembolik eylem tespit edildi -> yüksek güven (>=0.70) + >=2 kare kanıtı zorunlu
    if action in PRETEND_ACTION_TYPES:
        if conf >= min_confidence and len(valid_ev) >= 2 and (has_pretend_material or target in ("doll_mouth", "child_mouth", "child_ear")):
            reason = _sanitize_reason(
                reason_raw,
                f"Yerel görsel-dil modeli ({vlm_model}) {window_start_s:.1f}–{window_end_s:.1f} sn aralığında sembolik oyun eylemi ({action}) gözledi.",
            )
            return {
                "status": "observed",
                "start_s": window_start_s,
                "end_s": window_end_s,
                "confidence": round(conf, 3),
                "explanation": f"{reason} (Yerel VLM: {vlm_model}; kesin yargı insan incelemesiyle desteklenebilir.)",
                "metrics": metrics,
            }
        if conf >= 0.45:
            reason = _sanitize_reason(
                reason_raw,
                f"{window_start_s:.1f}–{window_end_s:.1f} sn aralığında olası hayali oyun hareketi görüldü ancak güven/kare kanıtı kesin onay eşiğinin altında kaldı.",
            )
            return {
                "status": "uncertain",
                "start_s": window_start_s,
                "end_s": window_end_s,
                "confidence": round(conf, 3),
                "explanation": f"{reason} (Yerel VLM: {vlm_model}, güven %{round(conf * 100)}.)",
                "metrics": metrics,
            }
        return None

    # 3) Açık sözel hayali oyun çağrısı + sembolik materyal varken yalnızca işlevsel/vurma manipülasyonu -> not_observed
    if trigger == "speech_cue" and has_pretend_material and action in NON_PRETEND_ACTION_TYPES and conf >= min_confidence:
        reason = _sanitize_reason(
            reason_raw,
            f"Sembolik oyun materyalleri ve sözel ipucu olmasına karşın {window_start_s:.1f}–{window_end_s:.1f} sn aralığında hayali oyun gözlenmedi ({action}).",
        )
        return {
            "status": "not_observed",
            "start_s": window_start_s,
            "end_s": window_end_s,
            "confidence": round(conf, 3),
            "explanation": f"{reason} (Yerel VLM: {vlm_model}.)",
            "metrics": metrics,
        }

    # 4) Materyal var ama görüntü belirsiz/kapatılmış -> yalnızca açık ipucu varsa not_assessable
    if trigger == "speech_cue" and action == "unclear":
        return {
            "status": "not_assessable",
            "start_s": window_start_s,
            "end_s": window_end_s,
            "confidence": round(conf, 3),
            "explanation": (
                f"{window_start_s:.1f}–{window_end_s:.1f} sn aralığında hayali oyun nesnesi/eylemi "
                f"çözünürlük veya kapatılma nedeniyle değerlendirilemedi (Yerel VLM: {vlm_model})."
            ),
            "metrics": metrics,
        }

    return None


def evaluate_d04_vlm(
    video_path: str | Path,
    tracking: SceneTrackingResult,
    pose_tracks: Optional[PoseTrackResult],
    stimuli: list[SpeechStimulus],
    existing_findings: list[Any],
    *,
    speech_words: Optional[list[dict[str, Any]]] = None,
    vlm_backend: str = "auto",
    ollama_url: Optional[str] = None,
    ollama_model: Optional[str] = None,
    vlm_fn: Optional[Callable[[list[bytes], list[float]], Optional[dict[str, Any]]]] = None,
) -> tuple[Optional[Any], dict[str, Any]]:
    """D04 Hayali Oyun iki aşamalı yerel VLM değerlendirmesini yürütür.

    Returns: `(CardFinding | None, vlm_status_summary)`
    """
    from .evaluators import CardFinding

    if vlm_backend == "off":
        return None, {"status": "off", "candidates_checked": 0}

    candidates = propose_d04_candidate_windows(
        tracking, pose_tracks, stimuli, existing_findings, speech_words=speech_words
    )
    if not candidates:
        return None, {"status": "skipped", "reason": "no_candidate_windows", "candidates_checked": 0}

    active_model = "custom_vlm"
    runner = vlm_fn
    if runner is None:
        if vlm_backend in ("auto", "ollama"):
            found = detect_ollama_vision_model(base_url=ollama_url, preferred_model=ollama_model)
            if found:
                active_model = f"ollama:{found}"
                runner = lambda jpegs, ts: _call_ollama_vision(found, jpegs, ts, base_url=ollama_url)
        if runner is None:
            return None, {
                "status": "no_local_vision_model",
                "reason": "Yerel Ollama vision modeli kurulu değil (kurulum: ollama pull qwen2.5vl:3b).",
                "candidates_found": len(candidates),
            }

    best_outcome: Optional[dict[str, Any]] = None
    rank = {"observed": 4, "not_observed": 3, "uncertain": 2, "not_assessable": 1}
    checked = 0
    for cand in candidates:
        frame_ts, jpegs = _extract_cropped_jpegs(
            video_path, tracking, pose_tracks, cand["start_s"], cand["end_s"], n_frames=5
        )
        if len(jpegs) < 2:
            continue
        checked += 1
        try:
            raw = runner(jpegs, frame_ts)
        except Exception:
            continue
        parsed = interpret_d04_vlm_response(
            raw,
            window_start_s=cand["start_s"],
            window_end_s=cand["end_s"],
            frame_times_s=frame_ts,
            trigger=cand["trigger"],
            vlm_model=active_model,
        )
        if parsed is None:
            continue
        if best_outcome is None or rank[parsed["status"]] > rank[best_outcome["status"]]:
            best_outcome = parsed
            if best_outcome["status"] == "observed":
                break

    if best_outcome is None:
        return None, {
            "status": "ok",
            "model": active_model,
            "candidates_checked": checked,
            "result": "no_pretend_play_context",
        }

    finding = CardFinding(
        code="D04",
        name="Hayali Oyun (Mış Gibi Yapma)",
        status=best_outcome["status"],
        start_s=best_outcome["start_s"],
        end_s=best_outcome["end_s"],
        confidence=best_outcome["confidence"],
        explanation=best_outcome["explanation"],
        metrics=best_outcome["metrics"],
    )
    return finding, {
        "status": "ok",
        "model": active_model,
        "candidates_checked": checked,
        "result": best_outcome["status"],
    }
