"""Birleşik yerel açık-ağırlıklı VLM (Ollama qwen3-vl:4b / qwen2.5vl:3b) semantik doğrulama katmanı.

Mimari ilke (Nöro-Sembolik İki Aşamalı Analiz):
  - Aşama 1 (deterministik fiziksel/işitsel önericiler): Yüz/iskelet/el/ses/PaGE/Grounding DINO
    aday zaman pencerelerini ve odak kırpımlarını çıkarır.
  - Aşama 2 (bu modül — seçici yerel VLM): Yalnızca belirsiz veya yüksek riskli aday pencerelerde
    4 karelik zaman şeridiyle tek-oturumda (tek model yükleme, sonunda `keep_alive: 0` ile boşaltma)
    görsel doğrulama yapar:
      * D06: Yetişkin gerçekten el çırptı mı (kutu açma/çene yaslama/nesne tutma elenir) + çocuk taklidi
      * D07: 90° yan-profil yetişkin gülümsedi mi + çocuk bakarak karşılık verdi mi
      * D08: Sözel yönerge sonrası çocuk nesneyi gerçekten yetişkine teslim etti mi
      * D09: Çocuk nesneyi kabın İÇİNE mi bıraktı (kutu yanından nesne kaldırma/çıkarma elenir)
      * D10: Beyaz kâğıt üzerinde gerçekten kalem/boya karalama izi mi oluştu (kitap/araba/gölge elenir)

Yerel Ollama vision modeli kapalı veya kurulu değilse tüm doğrulayıcılar temizce `None` döner
ve çekirdek kural motoru kesintisiz çalışmaya devam eder.
"""
from __future__ import annotations

import base64
import json
import math
import os
import urllib.request
import uuid
from pathlib import Path
from typing import Any, Callable, Optional

import cv2
import numpy as np

from .d04_vlm import (
    _compose_temporal_grid_jpeg,
    _parse_json_object,
    _unload_ollama_model,
    detect_ollama_vision_model,
)


def resolve_local_vlm(
    vlm_backend: str = "auto",
    *,
    base_url: Optional[str] = None,
    preferred_model: Optional[str] = None,
) -> Optional[str]:
    """Aktif yerel Ollama vision modeli adını döndürür; `vlm_backend='off'` veya kurulu değilse `None`."""
    if vlm_backend == "off":
        return None
    if vlm_backend in ("auto", "ollama"):
        return detect_ollama_vision_model(base_url=base_url, preferred_model=preferred_model)
    return None


def unload_local_vlm(model_name: Optional[str], *, base_url: Optional[str] = None) -> None:
    """Video analizi bittiğinde VRAM'i tek seferde serbest bırakır."""
    if model_name:
        _unload_ollama_model(model_name, base_url=base_url)


def _num_predict_for(model_name: str, base_tokens: int = 320) -> int:
    """Qwen3-VL gibi içsel akıl yürütme (thinking) tokenı kullanan modellerde JSON kesilmesini önler."""
    low = (model_name or "").lower()
    if low.startswith("qwen3"):
        return max(1024, base_tokens * 3)
    return base_tokens


def call_ollama_grid_json(
    model_name: str,
    jpegs: list[bytes],
    times_s: list[float],
    *,
    system_prompt: str,
    user_prompt: str,
    base_url: Optional[str] = None,
    timeout_s: float = 90.0,
    base_tokens: int = 420,
) -> Optional[dict[str, Any]]:
    """Ardışık JPEG kırpımlarını numaralı zaman şeridi olarak Ollama Vision'a gönderip JSON döndürür.

    llama.cpp multimodal KV-önbellek bozulmasında ('8888...' tekrar döngüsü / HTTP 500) modeli
    otomatik boşaltıp 1 kez taze oturumla yeniden dener.
    """
    if not jpegs:
        return None
    url = (base_url or os.environ.get("ANALYSIS_OLLAMA_URL") or "http://127.0.0.1:11434").rstrip("/")
    for attempt in range(2):
        tw, th = (360, 270) if attempt == 0 else (336, 252)
        grid_jpg = _compose_temporal_grid_jpeg(jpegs, times_s, tile_w=tw, tile_h=th)
        b64_img = base64.b64encode(grid_jpg).decode("ascii")
        payload: dict[str, Any] = {
            "model": model_name,
            "stream": False,
            "format": "json",
            "keep_alive": "5m",
            "options": {
                "temperature": 0.0 if attempt == 0 else 0.15,
                "num_predict": _num_predict_for(model_name, base_tokens),
                "num_ctx": 4096,
            },
            "messages": [
                {"role": "system", "content": f"[Eval {uuid.uuid4().hex[:8]}]\n{system_prompt}"},
                {"role": "user", "content": user_prompt, "images": [b64_img]},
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
            pass
        if attempt == 0:
            _unload_ollama_model(model_name, base_url=url)
    return None


def _extract_box_jpegs(
    video_path: str | Path,
    times_s: list[float],
    crop_box_xyxy: Optional[tuple[int, int, int, int]] = None,
    *,
    max_width: int = 440,
) -> tuple[list[float], list[bytes]]:
    if not times_s:
        return [], []
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return [], []
    out_ts: list[float] = []
    out_jpgs: list[bytes] = []
    try:
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 24.0)
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        for t in times_s:
            fi = int(round(max(0.0, float(t)) * fps))
            if total > 0:
                fi = min(total - 1, max(0, fi))
            cap.set(cv2.CAP_PROP_POS_FRAMES, fi)
            ok, fr = cap.read()
            if not ok or fr is None:
                continue
            fh, fw = fr.shape[:2]
            if crop_box_xyxy is not None:
                x1, y1, x2, y2 = crop_box_xyxy
                x1 = max(0, min(fw - 1, int(x1)))
                y1 = max(0, min(fh - 1, int(y1)))
                x2 = max(x1 + 1, min(fw, int(x2)))
                y2 = max(y1 + 1, min(fh, int(y2)))
                crop = fr[y1:y2, x1:x2]
            else:
                crop = fr
            if crop.size == 0:
                crop = fr
            ch, cw = crop.shape[:2]
            if cw > max_width:
                nh = max(48, int(round(ch * max_width / cw)))
                crop = cv2.resize(crop, (max_width, nh), interpolation=cv2.INTER_AREA)
            ok_enc, buf = cv2.imencode(".jpg", crop, [int(cv2.IMWRITE_JPEG_QUALITY), 88])
            if ok_enc:
                out_ts.append(round(float(t), 2))
                out_jpgs.append(buf.tobytes())
    finally:
        cap.release()
    return out_ts, out_jpgs


def _safe_conf(raw: dict[str, Any], default: float = 0.0) -> float:
    try:
        val = float(raw.get("confidence", default))
        return max(0.0, min(1.0, val)) if math.isfinite(val) else default
    except Exception:
        return default


def _run_verifier(
    video_path: str | Path,
    times_s: list[float],
    crop_box: Optional[tuple[int, int, int, int]],
    *,
    system_prompt: str,
    user_prompt_fn: Callable[[list[float]], str],
    model_name: Optional[str],
    base_url: Optional[str] = None,
    vlm_fn: Optional[Callable[[list[bytes], list[float]], Optional[dict[str, Any]]]] = None,
) -> Optional[dict[str, Any]]:
    if vlm_fn is None and not model_name:
        return None
    ts, jpgs = _extract_box_jpegs(video_path, times_s, crop_box)
    if len(jpgs) < 2:
        return None
    try:
        if vlm_fn is not None:
            raw = vlm_fn(jpgs, ts)
        else:
            raw = call_ollama_grid_json(
                str(model_name),
                jpgs,
                ts,
                system_prompt=system_prompt,
                user_prompt=user_prompt_fn(ts),
                base_url=base_url,
            )
    except Exception:
        return None
    return raw if isinstance(raw, dict) else None


# ---------------------------------------------------------------------------
# D06: Yetişkin el çırpma ve çocuk taklit görsel doğrulaması
# ---------------------------------------------------------------------------
_D06_ADULT_SYS = (
    "You are an objective visual action verifier. You see a numbered chronological grid [1]..[N] "
    "cropped around an ADULT caregiver sitting with a child. Decide strictly whether the adult is "
    "actively CLAPPING their two palms/hands together in mid-air at chest/torso height.\n"
    "Do NOT mark clapping if the adult is: opening a box/container, holding a toy/book/cup, "
    "resting a hand on their chin/lap/table, pointing with one hand, or sitting still.\n"
    'Return ONLY JSON: {"adult_clapping": true/false, '
    '"adult_hands_activity": "clapping|opening_box|holding_object|resting_hands|pointing|other", '
    '"confidence": 0.0, "summary_en": "short factual description"}'
)

_D06_CHILD_SYS = (
    "You are an objective visual action verifier. You see a numbered chronological grid [1]..[N] "
    "cropped around a TODDLER child. Decide strictly whether the child is actively CLAPPING "
    "their two hands together in mid-air at chest height (imitating clapping).\n"
    "Do NOT mark clapping if the child is: playing with toys on the floor/table, holding a cup/car/doll, "
    "reaching out, or sitting with hands resting.\n"
    'Return ONLY JSON: {"child_clapping": true/false, '
    '"child_hands_activity": "clapping|playing_with_toy|reaching|resting_hands|other", '
    '"confidence": 0.0, "summary_en": "short factual description"}'
)


def verify_d06_adult_clapping_vlm(
    video_path: str | Path,
    times_s: list[float],
    adult_crop: Optional[tuple[int, int, int, int]],
    *,
    model_name: Optional[str] = None,
    base_url: Optional[str] = None,
    vlm_fn: Optional[Callable[[list[bytes], list[float]], Optional[dict[str, Any]]]] = None,
) -> Optional[dict[str, Any]]:
    raw = _run_verifier(
        video_path,
        times_s,
        adult_crop,
        system_prompt=_D06_ADULT_SYS,
        user_prompt_fn=lambda ts: (
            f"Chronological frames [1]..[{len(ts)}] at {ts}s cropped around the adult. "
            "Is the adult clearly clapping their two hands together at chest height? Return JSON only."
        ),
        model_name=model_name,
        base_url=base_url,
        vlm_fn=vlm_fn,
    )
    if raw is None:
        return None
    act = str(raw.get("adult_hands_activity") or "other").strip().lower()
    clapping = bool(raw.get("adult_clapping")) and act == "clapping"
    return {
        "adult_clapping": clapping,
        "activity": act,
        "confidence": round(_safe_conf(raw), 3),
        "model": f"ollama:{model_name}" if model_name else "custom_vlm",
        "summary_en": str(raw.get("summary_en") or "")[:200],
    }


def verify_d06_child_clapping_vlm(
    video_path: str | Path,
    times_s: list[float],
    child_crop: Optional[tuple[int, int, int, int]],
    *,
    model_name: Optional[str] = None,
    base_url: Optional[str] = None,
    vlm_fn: Optional[Callable[[list[bytes], list[float]], Optional[dict[str, Any]]]] = None,
) -> Optional[dict[str, Any]]:
    raw = _run_verifier(
        video_path,
        times_s,
        child_crop,
        system_prompt=_D06_CHILD_SYS,
        user_prompt_fn=lambda ts: (
            f"Chronological frames [1]..[{len(ts)}] at {ts}s cropped around the toddler child. "
            "Is the child actively clapping their two hands together at chest height? Return JSON only."
        ),
        model_name=model_name,
        base_url=base_url,
        vlm_fn=vlm_fn,
    )
    if raw is None:
        return None
    act = str(raw.get("child_hands_activity") or "other").strip().lower()
    clapping = bool(raw.get("child_clapping")) and act == "clapping"
    return {
        "child_clapping": clapping,
        "activity": act,
        "confidence": round(_safe_conf(raw), 3),
        "model": f"ollama:{model_name}" if model_name else "custom_vlm",
        "summary_en": str(raw.get("summary_en") or "")[:200],
    }


# ---------------------------------------------------------------------------
# D07: 90° yan-profil yetişkin gülümsemesi + karşılıklı çocuk gülümsemesi
# ---------------------------------------------------------------------------
_D07_SMILE_SYS = (
    "You are an objective facial-expression verifier. You see a numbered chronological grid [1]..[N] "
    "showing a toddler and an adult caregiver (who may be in side profile). "
    "Decide objectively:\n"
    "1) Is the adult visibly smiling warmly toward the child (mouth corners upturned / open warm smile, even in side profile)?\n"
    "2) Is the child looking toward the adult's face?\n"
    "3) Is the child clearly smiling back at the adult?\n"
    "Do NOT guess smiling if the adult looks neutral, serious, or focused only on a book/object.\n"
    'Return ONLY JSON: {"adult_smiling_at_child": true/false, "child_looking_at_adult": true/false, '
    '"child_smiling_back": true/false, "confidence": 0.0, "summary_en": "short factual description"}'
)


def verify_d07_reciprocal_smile_vlm(
    video_path: str | Path,
    times_s: list[float],
    pair_crop: Optional[tuple[int, int, int, int]],
    *,
    model_name: Optional[str] = None,
    base_url: Optional[str] = None,
    vlm_fn: Optional[Callable[[list[bytes], list[float]], Optional[dict[str, Any]]]] = None,
) -> Optional[dict[str, Any]]:
    raw = _run_verifier(
        video_path,
        times_s,
        pair_crop,
        system_prompt=_D07_SMILE_SYS,
        user_prompt_fn=lambda ts: (
            f"Chronological frames [1]..[{len(ts)}] at {ts}s showing child and caregiver. "
            "Check adult_smiling_at_child, child_looking_at_adult, and child_smiling_back as JSON only."
        ),
        model_name=model_name,
        base_url=base_url,
        vlm_fn=vlm_fn,
    )
    if raw is None:
        return None
    a_sm = bool(raw.get("adult_smiling_at_child"))
    c_lk = bool(raw.get("child_looking_at_adult"))
    c_sm = bool(raw.get("child_smiling_back"))
    conf = _safe_conf(raw)
    return {
        "confirmed": bool(a_sm and c_lk and c_sm and conf >= 0.65),
        "adult_smiling_at_child": a_sm,
        "child_looking_at_adult": c_lk,
        "child_smiling_back": c_sm,
        "confidence": round(conf, 3),
        "model": f"ollama:{model_name}" if model_name else "custom_vlm",
        "summary_en": str(raw.get("summary_en") or "")[:200],
    }


# ---------------------------------------------------------------------------
# D08: Sözel yönerge sonrası nesne teslimi (handover) doğrulaması
# ---------------------------------------------------------------------------
_D08_HANDOVER_SYS = (
    "You are an objective visual action verifier. An adult just gave a verbal request (e.g., asking for a toy car/object). "
    "You see a numbered chronological grid [1]..[N] after the request. Decide objectively whether the CHILD picks up or "
    "extends an object and HANDS IT OVER / PASSES IT into the adult's hand or directly to the adult.\n"
    "Do NOT mark handover if the child just keeps playing on the floor/table or never passes an object to the adult.\n"
    'Return ONLY JSON: {"child_handed_object_to_adult": true/false, "object_transferred": "car|block|toy|cup|none|unclear", '
    '"confidence": 0.0, "summary_en": "short factual description"}'
)


def verify_d08_handover_vlm(
    video_path: str | Path,
    times_s: list[float],
    instruction_text: str,
    scene_crop: Optional[tuple[int, int, int, int]] = None,
    *,
    model_name: Optional[str] = None,
    base_url: Optional[str] = None,
    vlm_fn: Optional[Callable[[list[bytes], list[float]], Optional[dict[str, Any]]]] = None,
) -> Optional[dict[str, Any]]:
    raw = _run_verifier(
        video_path,
        times_s,
        scene_crop,
        system_prompt=_D08_HANDOVER_SYS,
        user_prompt_fn=lambda ts: (
            f"Chronological frames [1]..[{len(ts)}] at {ts}s after verbal instruction '{instruction_text}'. "
            "Did the child pass/hand over an object directly to the adult? Return JSON only."
        ),
        model_name=model_name,
        base_url=base_url,
        vlm_fn=vlm_fn,
    )
    if raw is None:
        return None
    handed = bool(raw.get("child_handed_object_to_adult"))
    obj = str(raw.get("object_transferred") or "unclear").strip().lower()
    conf = _safe_conf(raw)
    return {
        "confirmed": bool(handed and obj not in ("none", "nothing") and conf >= 0.65),
        "child_handed_object_to_adult": handed,
        "object_transferred": obj,
        "confidence": round(conf, 3),
        "model": f"ollama:{model_name}" if model_name else "custom_vlm",
        "summary_en": str(raw.get("summary_en") or "")[:200],
    }


# ---------------------------------------------------------------------------
# D09: Kaba nesne yerleştirme (içine bırakma vs yanından kaldırma/çıkarma)
# ---------------------------------------------------------------------------
_D09_CONTAINER_SYS = (
    "You are an objective visual action verifier. You see a numbered chronological grid [1]..[N] "
    "zoomed around a box/tray/bin/container and a toddler's hand: [1] BEFORE the reach, [2] DURING the reach, "
    "[3]-[4] AFTER the child's hand withdraws.\n"
    "Decide strictly whether the child PLACED/DROPPED a toy/block INTO the container so that it stays INSIDE in [3]-[4].\n"
    "Distinguish carefully:\n"
    "- placed_object_into_container: child puts/drops a block or small toy INSIDE the box/tray/bin and leaves it inside.\n"
    "- lifted_object_near_container: child picks up/lifts a toy OFF the floor/table or holds a toy up near/above the box WITHOUT dropping anything inside.\n"
    "- took_object_out_of_container: child removes an object FROM the container.\n"
    "- touched_without_placing: hand passes over or touches the box rim without placing a new object inside.\n"
    "- no_container_visible: no box/bin/tray/container is present.\n"
    'Return ONLY JSON: {"action": "placed_object_into_container|lifted_object_near_container|took_object_out_of_container|touched_without_placing|no_container_visible", '
    '"new_object_inside_after": true/false, "confidence": 0.0, "summary_en": "short factual description"}'
)


def verify_d09_container_drop_vlm(
    video_path: str | Path,
    times_s: list[float],
    container_crop: Optional[tuple[int, int, int, int]],
    *,
    model_name: Optional[str] = None,
    base_url: Optional[str] = None,
    vlm_fn: Optional[Callable[[list[bytes], list[float]], Optional[dict[str, Any]]]] = None,
) -> Optional[dict[str, Any]]:
    raw = _run_verifier(
        video_path,
        times_s,
        container_crop,
        system_prompt=_D09_CONTAINER_SYS,
        user_prompt_fn=lambda ts: (
            f"Chronological frames [1]..[{len(ts)}] at {ts}s zoomed on the container/play area. "
            "Compare frame [1] (before) vs frames [3]-[4] (after hand withdraws). "
            "Did the child place/drop a new object INTO the container? Return JSON only."
        ),
        model_name=model_name,
        base_url=base_url,
        vlm_fn=vlm_fn,
    )
    if raw is None:
        return None
    act = str(raw.get("action") or "touched_without_placing").strip().lower()
    inside = bool(raw.get("new_object_inside_after"))
    summary_low = str(raw.get("summary_en") or "").lower()
    if any(
        phrase in summary_low
        for phrase in ("container is empty", "box is empty", "tray is empty", "bin is empty", "remains empty", "stays empty")
    ):
        inside = False
    conf = _safe_conf(raw)
    return {
        "confirmed": bool(act == "placed_object_into_container" and inside and conf >= 0.60),
        "rejected": bool(
            (
                act in ("lifted_object_near_container", "took_object_out_of_container", "no_container_visible")
                or not inside
            )
            and (conf >= 0.60 or (not inside and act != "placed_object_into_container" and conf <= 0.15))
        ),
        "action": act,
        "new_object_inside_after": inside,
        "confidence": round(conf, 3),
        "model": f"ollama:{model_name}" if model_name else "custom_vlm",
        "summary_en": str(raw.get("summary_en") or "")[:200],
    }


# ---------------------------------------------------------------------------
# D10: Beyaz kâğıtta gerçek kalem/boya karalaması vs kitap/araba/gölge
# ---------------------------------------------------------------------------
_D10_SCRIBBLE_SYS = (
    "You are an objective visual verifier for child scribbling on paper. You see a numbered chronological grid [1]..[N] "
    "showing a toddler and their play surface: [1] start of video, [2]-[3] mid/activity, [4] end of video.\n"
    "Answer strictly from what is actually visible:\n"
    "1) object_type: Is there a real flat rectangular white DRAWING PAPER sheet lying on the table/floor, "
    "or is it actually a stuffed_plush_toy (plush lamb/bunny/bear), wooden_cube_or_block, open_book, cardboard_box, or carpet_or_floor?\n"
    "2) child_drawing_with_crayon_or_pencil: In [2]-[3], is the child actively holding/moving a crayon, pencil, or marker on white paper?\n"
    "3) drawn_scribble_marks_visible_at_end: At [3]-[4], are real drawn crayon/pencil scribble lines visible on the white paper?\n"
    "Do NOT mark scribbling if a wooden block or plush toy moved away exposing carpet, a toy car rolled onto paper, "
    "a book page turned, or only a shadow/hand appeared.\n"
    'Return ONLY JSON: {"object_type": "flat_white_drawing_paper|stuffed_plush_toy|wooden_cube_or_block|cardboard_box|open_book|carpet_or_floor|other", '
    '"child_drawing_with_crayon_or_pencil": true/false, "drawn_scribble_marks_visible_at_end": true/false, '
    '"change_cause": "crayon_or_pencil_scribble|plush_or_toy_moved|toy_or_car_on_paper|book_page_turned|hand_or_shadow_only|no_change", '
    '"confidence": 0.0, "summary_en": "max 15 words"}'
)


def verify_d10_scribble_vlm(
    video_path: str | Path,
    times_s: list[float],
    paper_crop: Optional[tuple[int, int, int, int]],
    *,
    model_name: Optional[str] = None,
    base_url: Optional[str] = None,
    vlm_fn: Optional[Callable[[list[bytes], list[float]], Optional[dict[str, Any]]]] = None,
) -> Optional[dict[str, Any]]:
    raw = _run_verifier(
        video_path,
        times_s,
        paper_crop,
        system_prompt=_D10_SCRIBBLE_SYS,
        user_prompt_fn=lambda ts: (
            f"Chronological frames [1]..[{len(ts)}] at {ts}s showing the child and play surface. "
            "Compare [1] (start) with [2]-[4]. Is there flat white drawing paper with the child drawing "
            "crayon/pencil scribbles on it? Return JSON only."
        ),
        model_name=model_name,
        base_url=base_url,
        vlm_fn=vlm_fn,
    )
    if raw is None:
        return None
    obj_type = str(raw.get("object_type") or "").strip().lower()
    if obj_type:
        is_paper = obj_type == "flat_white_drawing_paper"
    else:
        is_paper = bool(raw.get("is_drawing_paper"))
    # Eski veya özel mock şemalarında is_drawing_paper açıkça False verilmişse saygı göster
    if "is_drawing_paper" in raw and not bool(raw.get("is_drawing_paper")) and not obj_type:
        is_paper = False
    has_marks = bool(raw.get("drawn_scribble_marks_visible_at_end"))
    has_tool = bool(raw.get("child_drawing_with_crayon_or_pencil")) if "child_drawing_with_crayon_or_pencil" in raw else True
    cause = str(raw.get("change_cause") or "no_change").strip().lower()
    conf = _safe_conf(raw)
    explicit_no_tool = ("child_drawing_with_crayon_or_pencil" in raw) and (not has_tool)
    return {
        "confirmed": bool(is_paper and has_marks and has_tool and cause == "crayon_or_pencil_scribble" and conf >= 0.60),
        "rejected": bool(
            (not is_paper and not has_marks)
            or (not is_paper and (conf >= 0.55 or conf <= 0.15))
            or (not has_marks and (conf >= 0.55 or conf <= 0.15))
            or (explicit_no_tool and cause != "crayon_or_pencil_scribble" and (conf >= 0.55 or conf <= 0.15))
        ),
        "object_type": obj_type or ("flat_white_drawing_paper" if is_paper else "other"),
        "is_drawing_paper": is_paper,
        "child_drawing_with_crayon_or_pencil": has_tool,
        "drawn_scribble_marks_visible_at_end": has_marks,
        "change_cause": cause,
        "confidence": round(conf, 3),
        "model": f"ollama:{model_name}" if model_name else "custom_vlm",
        "summary_en": str(raw.get("summary_en") or "")[:200],
    }
