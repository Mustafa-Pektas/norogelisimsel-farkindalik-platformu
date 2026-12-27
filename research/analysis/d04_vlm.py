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
import uuid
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
    "bowl", "phone", "telephone", "teddy", "bear", "plush", "stuffed",
    "bebek", "fincan", "bardak", "kaşık", "biberon", "telefon",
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
    "qwen3-vl:4b-instruct",
    "qwen3-vl:8b-instruct",
    "qwen2-vl",
    "gemma3",
    "minicpm-v",
    "llava",
    "llama3.2-vision",
    "granite3.2-vision",
    "moondream",
    "pixtral",
    "bakllava",
    "qwen3-vl",
)

DIAGNOSTIC_BANNED_RE = re.compile(
    r"\b(otizm\w*|autis\w*|tanı\w*|teşhis\w*|hastalık\w*|bozukluk\w*|klinik\s+olarak)\b",
    re.IGNORECASE,
)

D04_SYSTEM_PROMPT = (
    "You are an objective visual action analyst for child play videos. Never use medical or diagnostic terms. "
    "You are given a numbered 2x2 chronological grid [1]..[4] cropped around a toddler and the play surface. "
    "Decide objectively whether the child is actively performing SYMBOLIC / PRETEND PLAY (D04) or ordinary non-symbolic play.\n"
    "Strict classification rules:\n"
    "- pretend_feeding: child holds a cup, mug, bottle, or spoon and tilts/brings it toward a baby doll or stuffed animal's mouth.\n"
    "- self_drinking: child brings an empty toy cup/mug to their own mouth as if drinking.\n"
    "- pretend_phone: child holds a toy phone/object to their ear as if talking.\n"
    "- pretend_caring: child actively rocks or puts a baby doll to sleep (simply sitting and holding a plush toy on the lap is functional_manipulation).\n"
    "- functional_manipulation: pushing a toy car, stacking blocks/rings, placing blocks in a box, drawing on paper with a crayon, or simply sitting and holding a plush toy/bunny on the lap while cups/bottles sit UNTOUCHED on the floor/table.\n"
    "- none: child is sitting, looking around, clapping, or hands are idle.\n"
    "- unclear: objects or hand action are occluded or too blurry to tell.\n"
    "IMPORTANT: Do NOT guess pretend play if only a toy car, blocks, or paper/crayon are present. "
    "CRITICAL: Only output pretend_feeding or self_drinking if the cup/spoon/bottle is ACTUALLY HELD IN THE CHILD'S HAND and actively moved/tilted toward a doll's or child's mouth across the frames! If the cups remain sitting untouched on the floor/table and the child merely holds a stuffed toy on their lap, set held_object='stuffed_toy' and interaction_type='functional_manipulation'.\n"
    "List ONLY 1-4 objects actually visible in the scene. "
    "Only output a pretend_* type if you clearly see BOTH a symbolic prop AND the pretend gesture in at least 2 frames.\n"
    "Return ONLY valid JSON with exact keys:\n"
    '{"visible_objects": ["list of visible toys/props in English"], "held_object": "object in child hand or none", '
    '"interaction_type": "pretend_feeding|self_drinking|pretend_phone|pretend_caring|functional_manipulation|banging_throwing|none|unclear", '
    '"target": "doll_mouth|child_mouth|child_ear|table_floor|none|unclear", '
    '"confidence": 0.0, "evidence_frame_indices": [1, 2], "summary_en": "one factual sentence describing what the child actually does"}'
)

OBJECT_TR_MAP: dict[str, str] = {
    "doll": "oyuncak bebek",
    "baby": "oyuncak bebek",
    "cup": "oyuncak fincan/bardak",
    "mug": "oyuncak fincan/bardak",
    "spoon": "kaşık",
    "bottle": "biberon",
    "teapot": "çaydanlık",
    "phone": "telefon",
    "teddy": "peluş oyuncak",
    "bear": "peluş ayı",
    "plush": "peluş oyuncak",
    "stuffed": "peluş oyuncak",
}

ACTION_TR_MAP: dict[str, str] = {
    "pretend_feeding": "oyuncak bebeği fincan/kaşıkla besleme veya su içirme taklidi",
    "self_drinking": "boş fincandan kendi içiyormuş gibi yapma",
    "pretend_phone": "oyuncağı telefon gibi kulağa tutma",
    "pretend_cooking": "yemek pişirme/hazırlama taklidi",
    "pretend_caring": "oyuncak bebeğe bakım/uyutma taklidi",
    "symbolic_play": "sembolik/hayali oyun",
}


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
    """Çocuk + önündeki ve yanındaki masa/halı oyun alanını kapsayan kırpım kutusu.

    Çocuğun uzandığı bilek konumlarını da kapsayarak halı/masa kenarındaki peluş/bebek
    veya fincanın kırpım kenarında kesilmesini önler.
    """
    cx, cy = 0.5 * w, 0.62 * h
    side_w, side_h = int(0.62 * w), int(0.60 * h)
    child_top_y = int(0.32 * h)
    if tracking.child_track is not None:
        bx1, by1, bx2, by2 = tracking.child_track.anchor_bbox
        cx = 0.5 * (bx1 + bx2) * w
        cy = min(0.76 * h, (by2 + 0.16) * h)
        child_top_y = max(0, int((by1 - 0.08) * h))
        bw = max(0.10 * w, (bx2 - bx1) * w)
        bh = max(0.10 * h, (by2 - by1) * h)
        side_w = int(max(0.60 * w, min(0.84 * w, bw * 4.8)))
        side_h = int(max(0.56 * h, min(0.68 * h, bh * 4.5)))
    wrist_xs: list[float] = []
    wrist_ys: list[float] = []
    if pose_tracks is not None and pose_tracks.frame_count > 0:
        pi = min(pose_tracks.frame_count - 1, max(0, int(round(t_s * pose_tracks.sample_fps))))
        k = pose_tracks.child[pi]
        pts = k[[5, 6, 7, 8, 9, 10]]
        valid = pts[np.all(np.isfinite(pts), axis=1)]
        if len(valid) >= 2:
            cx = 0.5 * cx + 0.5 * float(np.mean(valid[:, 0]))
            cy = 0.4 * cy + 0.6 * float(np.max(valid[:, 1]))
        for wi in (9, 10):
            if np.all(np.isfinite(k[wi])):
                wrist_xs.append(float(k[wi, 0]))
                wrist_ys.append(float(k[wi, 1]))
    x1 = max(0, int(round(cx - 0.5 * side_w)))
    y1 = max(child_top_y, int(round(cy - 0.42 * side_h)))
    x2 = min(w, x1 + side_w)
    y2 = min(h, y1 + side_h)
    x1 = max(0, x2 - side_w)
    y1 = max(child_top_y, y2 - side_h)
    if wrist_xs:
        pad_x = max(90, int(0.14 * w))
        pad_y = max(70, int(0.16 * h))
        x1 = max(0, min(x1, int(round(min(wrist_xs) - pad_x))))
        x2 = min(w, max(x2, int(round(max(wrist_xs) + pad_x))))
        y2 = min(h, max(y2, int(round(max(wrist_ys) + pad_y))))
    return (x1, y1, x2, y2)


def propose_d04_candidate_windows(
    tracking: SceneTrackingResult,
    pose_tracks: Optional[PoseTrackResult],
    stimuli: list[SpeechStimulus],
    existing_findings: list[Any],
    *,
    speech_words: Optional[list[dict[str, Any]]] = None,
    symbolic_prop_boxes: Optional[list[list[float]]] = None,
    max_windows: int = 6,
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
                        # Kontrollü sürekli el manipülasyonu (6 FPS iskelet örneklemesinde aktif oyuncak/fincan
                        # hareketi 18–48 px/kare civarındadır; 12–17 px sabit oturma gürültüsüdür).
                        if 18.0 <= med_sp <= 48.0:
                            sp_score = 1.50
                        elif 4.0 <= med_sp < 18.0:
                            sp_score = 1.10
                        elif med_sp < 4.0:
                            sp_score = 0.65 if max_sp >= 25.0 else 0.35
                        else:
                            sp_score = 0.85
                        act_score = 0.40 + 1.35 * min(1.0, active)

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
                        # Yerdeki bebeği/peluşu beslerken eller kalça/zemin hizasında kalır; aşırı cezalandırma yapma
                        elev_score = max(0.65, min(1.20, 0.70 + 0.45 * max(0.0, max_raise)))
                        prox_score = 1.15 if min_dnose <= 0.72 else (1.05 if min_dnose <= 1.05 else 0.90)

                        pitches = [o.pitch_deg for o in child_obs if a <= o.time_s <= b and o.pitch_deg is not None]
                        med_pitch = float(np.median(pitches)) if pitches else 0.0
                        focus_score = 1.40 if med_pitch >= 20.0 else (1.15 if med_pitch >= 8.0 else 0.85)

                        mid_t = 0.5 * (a + b)
                        g_idx, g_lo, g_hi = _gap_bounds(mid_t)
                        # Uzun boş oyun aralıklarını (20+ sn) ~18 sn'lik alt dilimlere böl ki
                        # tek bir erken oturma penceresi 40 sn'lik boşluğun sonundaki gerçek hayali oyunu gizlemesin.
                        sub_slot = int(max(0.0, mid_t - g_lo) // 18.0)
                        bucket_key = g_idx * 10 + sub_slot
                        edge_margin = min(mid_t - g_lo, g_hi - mid_t)
                        center_bonus = 0.92 + 0.08 * max(0.0, min(1.0, edge_margin / 5.0))

                        # Grounding DINO sembolik oyun nesnesi (bebek/fincan/biberon/kaşık/telefon) yakınlığı bonusu
                        prop_bonus = 1.0
                        if symbolic_prop_boxes:
                            near_hits = 0
                            for row in seg_c:
                                for hi in (9, 10):
                                    if np.all(np.isfinite(row[hi])):
                                        wx, wy = float(row[hi, 0]), float(row[hi, 1])
                                        for pb in symbolic_prop_boxes:
                                            if len(pb) == 4 and (pb[0] - 65.0) <= wx <= (pb[2] + 65.0) and (pb[1] - 65.0) <= wy <= (pb[3] + 65.0):
                                                near_hits += 1
                                                break
                            if near_hits >= 3:
                                prop_bonus = 1.75

                        total_score = sp_score * act_score * elev_score * prox_score * focus_score * center_bonus * prop_bonus
                        scored_by_gap.setdefault(bucket_key, []).append((total_score, a, b))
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
            if any(max(a, c["start_s"]) < min(b, c["end_s"]) - 1.0 for c in candidates):
                continue
            i0, i1 = int(round(a * pfps)), min(len(speed), int(round(b * pfps)))
            seg_sp = speed[i0:i1]
            peak_sp = round(float(np.max(seg_sp)), 2) if len(seg_sp) else 0.0
            candidates.append({
                "start_s": round(a, 2),
                "end_s": round(b, 2),
                "trigger": "focused_play_motion",
                "peak_wrist_speed": peak_sp,
            })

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


def _compose_temporal_grid_jpeg(
    jpegs: list[bytes],
    times_s: list[float],
    *,
    tile_w: int = 360,
    tile_h: int = 270,
) -> bytes:
    """Ardışık kırpılmış kareleri numaralı tek bir zaman şeridi (grid) JPEG'ine birleştirir.

    Ollama'nın 6 GB VRAM'deki 4096-token bağlam sınırına (~1200 token) rahatça sığar,
    4x hızlı çalışır ve VLM'nin ardışık hareket sırasını [1]..[N] tek bakışta görmesini sağlar.
    """
    decoded: list[np.ndarray] = []
    for raw in jpegs:
        arr = np.frombuffer(raw, dtype=np.uint8)
        im = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if im is not None:
            decoded.append(im)
    if not decoded:
        return jpegs[0]
    if len(decoded) == 1:
        return jpegs[0]

    n = len(decoded)
    cols = 2 if n <= 4 else 3
    rows = int(math.ceil(n / cols))
    pad = 6
    canvas_h = rows * tile_h + (rows + 1) * pad
    canvas_w = cols * tile_w + (cols + 1) * pad
    canvas = np.full((canvas_h, canvas_w, 3), 18, dtype=np.uint8)

    for idx, im in enumerate(decoded):
        r, c = divmod(idx, cols)
        y0 = pad + r * (tile_h + pad)
        x0 = pad + c * (tile_w + pad)
        tile = cv2.resize(im, (tile_w, tile_h), interpolation=cv2.INTER_AREA)
        t_lbl = f"[{idx + 1}] {times_s[idx]:.1f}s" if idx < len(times_s) else f"[{idx + 1}]"
        cv2.rectangle(tile, (4, 4), (118, 28), (15, 23, 42), -1)
        cv2.putText(tile, t_lbl, (10, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.56, (255, 240, 120), 2, cv2.LINE_AA)
        canvas[y0 : y0 + tile_h, x0 : x0 + tile_w] = tile

    ok_enc, buf = cv2.imencode(".jpg", canvas, [int(cv2.IMWRITE_JPEG_QUALITY), 88])
    return buf.tobytes() if ok_enc else jpegs[0]


def _call_ollama_vision(
    model_name: str,
    jpegs: list[bytes],
    times_s: list[float],
    *,
    base_url: Optional[str] = None,
    timeout_s: float = 90.0,
) -> Optional[dict[str, Any]]:
    url = (base_url or os.environ.get("ANALYSIS_OLLAMA_URL") or "http://127.0.0.1:11434").rstrip("/")
    user_msg = (
        f"This image is a numbered chronological grid [1]..[{len(jpegs)}] sampled at {times_s} seconds. "
        "First list only the actual visible toys/objects in visible_objects and what is in the child's hand in held_object. "
        "Then classify interaction_type objectively as JSON only."
    )
    # Qwen3-VL akıl yürütme (thinking) tokenları num_predict'ten düştüğü için JSON kesilmesini önle;
    # Qwen2.5-VL GGUF nadir görüntü ızgaralarında 'piece: 8' gramer hatası verirse 2. denemede
    # ızgara çözünürlüğünü (336x252) değiştirip temiz oturumla yeniden dener.
    pred_tokens = 1024 if model_name.lower().startswith("qwen3") else 420
    for attempt in range(2):
        tw, th = (360, 270) if attempt == 0 else (336, 252)
        grid_jpg = _compose_temporal_grid_jpeg(jpegs, times_s, tile_w=tw, tile_h=th)
        b64_imgs = [base64.b64encode(grid_jpg).decode("ascii")]
        payload = {
            "model": model_name,
            "stream": False,
            "format": "json",
            "keep_alive": "5m",
            "options": {
                "temperature": 0.0 if attempt == 0 else 0.15,
                "num_predict": pred_tokens,
                "num_ctx": 4096,
            },
            "messages": [
                {"role": "system", "content": f"[Eval {uuid.uuid4().hex[:8]}]\n{D04_SYSTEM_PROMPT}"},
                {"role": "user", "content": user_msg, "images": b64_imgs},
            ],
        }
        req = urllib.request.Request(
            f"{url}/api/chat",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout_s) as resp:
                raw = json.loads(resp.read().decode("utf-8"))
            content = str(((raw.get("message") or {}).get("content")) or "").strip()
            parsed = _parse_json_object(content)
            if parsed is not None:
                return parsed
        except Exception:
            if attempt == 1:
                raise
        if attempt == 0:
            _unload_ollama_model(model_name, base_url=url)
    return None


def _unload_ollama_model(
    model_name: str,
    *,
    base_url: Optional[str] = None,
    timeout_s: float = 5.0,
) -> None:
    """6 GB VRAM GPU'larda ardışık video/PaGE hızını korumak için VLM modelini bellekten boşaltır."""
    url = (base_url or os.environ.get("ANALYSIS_OLLAMA_URL") or "http://127.0.0.1:11434").rstrip("/")
    payload = {"model": model_name, "keep_alive": 0}
    req = urllib.request.Request(
        f"{url}/api/chat",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_s):
            pass
    except Exception:
        pass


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
    low = clean.lower()
    if (
        not clean
        or len(clean) < 12
        or "kısa nesnel türkçe görsel özet" in low
        or "one factual sentence" in low
        or DIAGNOSTIC_BANNED_RE.search(clean)
    ):
        return fallback
    return clean[:240]


def _describe_props_tr(vis_objs: list[str]) -> str:
    found: list[str] = []
    for o in vis_objs:
        for kw, tr_lbl in OBJECT_TR_MAP.items():
            if kw in o and tr_lbl not in found:
                found.append(tr_lbl)
    return ", ".join(found[:3])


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
    held_obj = str(raw.get("held_object") or "").strip().lower()
    if held_obj and held_obj not in ("none", "nothing", "empty", "unclear") and held_obj not in vis_objs:
        vis_objs.append(held_obj)
    action = str(raw.get("interaction_type") or raw.get("action_category") or "unclear").strip().lower()
    target = str(raw.get("target") or "unclear").strip().lower()
    summary_en = str(raw.get("summary_en") or "").strip().lower()
    if (
        action == "functional_manipulation"
        and ("mouth" in target)
        and ("doll" in target or "stuffed" in target or "plush" in target or "baby" in target)
        and ("pretend" in summary_en and ("feed" in summary_en or "drink" in summary_en))
    ):
        action = "pretend_feeding"
    try:
        conf = float(raw.get("confidence", 0.0))
        if not math.isfinite(conf):
            conf = 0.0
    except Exception:
        conf = 0.0
    conf = max(0.0, min(1.0, conf))

    ev_idx = raw.get("evidence_frame_indices")
    ev_times = raw.get("evidence_frames_s")
    valid_ev: list[float] = []
    if isinstance(ev_idx, list):
        seen_idx: set[int] = set()
        for i in ev_idx:
            if isinstance(i, (int, float)):
                idx_int = int(i)
                if 1 <= idx_int <= len(frame_times_s) and idx_int not in seen_idx:
                    seen_idx.add(idx_int)
                    valid_ev.append(frame_times_s[idx_int - 1])
    elif isinstance(ev_times, list):
        seen_t: set[float] = set()
        for t in ev_times:
            if isinstance(t, (int, float)):
                t_val = float(t)
                if not math.isfinite(t_val):
                    continue
                if t_val < window_start_s - 0.5 or t_val > window_end_s + 0.5:
                    continue
                t_key = round(t_val, 2)
                if t_key not in seen_t:
                    seen_t.add(t_key)
                    valid_ev.append(t_val)

    has_pretend_material = any(any(kw in o for kw in PRETEND_OBJECT_KEYWORDS) for o in vis_objs)
    reason_raw = str(raw.get("reason_tr") or "")
    props_tr = _describe_props_tr(vis_objs)
    act_tr = ACTION_TR_MAP.get(action, action)

    # 1) Sembolik oyun nesnesi (bebek/fincan/kaşık/telefon vb.) yoksa ASLA D04 üretme (Mert gibi araba/kalem videoları korunur)
    if not has_pretend_material:
        return None

    # 1b) Küçük VLM halüsinasyon / şablon yankısı koruması:
    # - 6+ nesne yığarak aynı anda biberon+kaşık+telefon sıralayan şablon kopyalarını reddet
    # - pretend_caring iken hedef child_mouth gibi çelişkili çıktıları reddet
    if len(vis_objs) >= 6:
        dump_hits = sum(
            1 for kw in ("bottle", "spoon", "phone", "teapot", "mug") if any(kw in o for o in vis_objs)
        )
        if dump_hits >= 3:
            return None
    if action == "pretend_caring" and target in ("child_mouth", "child_ear", "table_floor", "none"):
        return None

    metrics = {
        "vlm_backend": "local_vlm",
        "vlm_model": vlm_model,
        "trigger": trigger,
        "visible_objects": vis_objs,
        "held_object": held_obj or None,
        "interaction_type": action,
        "target": target,
        "vlm_confidence": round(conf, 3),
        "evidence_frames_s": [round(t, 2) for t in valid_ev],
        "has_pretend_material": has_pretend_material,
    }

    # 2) Sembolik eylem tespit edildi -> sembolik materyal + yüksek güven (>=0.70) + >=2 kare kanıtı zorunlu
    if action in PRETEND_ACTION_TYPES:
        prop_note = f" ({props_tr})" if props_tr else ""
        if conf >= min_confidence and len(valid_ev) >= 2:
            reason = _sanitize_reason(
                reason_raw,
                f"{window_start_s:.1f}–{window_end_s:.1f} sn aralığında {act_tr}{prop_note} gözlendi.",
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
                f"{window_start_s:.1f}–{window_end_s:.1f} sn aralığında olası hayali oyun hareketi{prop_note} görüldü ancak güven/kare kanıtı kesin onay eşiğinin altında kaldı.",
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
    symbolic_prop_boxes: Optional[list[list[float]]] = None,
    vlm_backend: str = "auto",
    ollama_url: Optional[str] = None,
    ollama_model: Optional[str] = None,
    unload_after: bool = True,
    vlm_fn: Optional[Callable[[list[bytes], list[float]], Optional[dict[str, Any]]]] = None,
) -> tuple[Optional[Any], dict[str, Any]]:
    """D04 Hayali Oyun iki aşamalı yerel VLM değerlendirmesini yürütür.

    Returns: `(CardFinding | None, vlm_status_summary)`
    """
    from .evaluators import CardFinding

    if vlm_backend == "off":
        return None, {"status": "off", "candidates_checked": 0}

    candidates = propose_d04_candidate_windows(
        tracking,
        pose_tracks,
        stimuli,
        existing_findings,
        speech_words=speech_words,
        symbolic_prop_boxes=symbolic_prop_boxes,
    )
    if not candidates:
        return None, {"status": "skipped", "reason": "no_candidate_windows", "candidates_checked": 0}

    active_model = "custom_vlm"
    used_ollama_model: Optional[str] = None
    runner = vlm_fn
    if runner is None:
        if vlm_backend in ("auto", "ollama"):
            found = detect_ollama_vision_model(base_url=ollama_url, preferred_model=ollama_model)
            if found:
                active_model = f"ollama:{found}"
                used_ollama_model = found
                runner = lambda jpegs, ts: _call_ollama_vision(found, jpegs, ts, base_url=ollama_url)
        if runner is None:
            return None, {
                "status": "no_local_vision_model",
                "reason": "Yerel Ollama vision modeli kurulu değil (kurulum: ollama pull qwen2.5vl:3b).",
                "candidates_found": len(candidates),
            }

    best_outcome: Optional[dict[str, Any]] = None
    rank = {"observed": 4, "not_observed": 3, "uncertain": 2, "not_assessable": 1}
    strong_actions = {"pretend_feeding", "self_drinking", "pretend_phone", "pretend_cooking"}

    def _outcome_priority(o: dict[str, Any]) -> tuple[int, int, int, float, float]:
        m = o.get("metrics") or {}
        act = str(m.get("interaction_type") or "")
        act_tier = 2 if act in strong_actions else 1
        trig_tier = 1 if m.get("trigger") == "speech_cue" else 0
        peak_sp = float(m.get("peak_wrist_speed") or 0.0)
        return (rank.get(o["status"], 0), trig_tier, act_tier, float(o.get("confidence", 0.0)), peak_sp)

    checked = 0
    errors: list[str] = []
    try:
        for cand in candidates:
            frame_ts, jpegs = _extract_cropped_jpegs(
                video_path, tracking, pose_tracks, cand["start_s"], cand["end_s"], n_frames=4
            )
            if len(jpegs) < 2:
                continue
            checked += 1
            try:
                raw = runner(jpegs, frame_ts)
            except Exception as exc:
                errors.append(str(exc)[:120])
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
            if "peak_wrist_speed" in cand and isinstance(parsed.get("metrics"), dict):
                parsed["metrics"]["peak_wrist_speed"] = cand["peak_wrist_speed"]
            if best_outcome is None or _outcome_priority(parsed) > _outcome_priority(best_outcome):
                best_outcome = parsed
                act_best = str((best_outcome.get("metrics") or {}).get("interaction_type") or "")
                # Konuşma ipucuyla doğrulandıysa veya en az 3 aday denetlendiyse erken bitir;
                # ilk boş penceredeki sabit oturma/tutma anının gerçek aktif besleme sahnesini gölgelemesini önle.
                if (
                    best_outcome["status"] == "observed"
                    and act_best in strong_actions
                    and (cand["trigger"] == "speech_cue" or checked >= 3)
                ):
                    break
    finally:
        if unload_after and used_ollama_model and checked > 0:
            _unload_ollama_model(used_ollama_model, base_url=ollama_url)

    if best_outcome is None:
        return None, {
            "status": "error" if (checked > 0 and len(errors) == checked) else "ok",
            "model": active_model,
            "candidates_checked": checked,
            "result": "vlm_request_failed" if (checked > 0 and len(errors) == checked) else "no_pretend_play_context",
            **({"errors": errors} if errors else {}),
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
