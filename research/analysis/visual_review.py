"""Görsel doğrulama modülü: contact-sheet PNG ve işaretli inceleme videosu üretir.

Kullanıcının/araştırmacının:
  - Otomatik seçilen çocuk (YEŞİL) ve yetişkin (MAVİ) yüz kutularını,
  - Varsa D10 kâğıt ROI'sini (SARI),
  - Tespit edilen her davranış kartının (D01, D02, D07, D08, D10) önce/orta/son
    anlarını ve WP5 Yeşil/Sarı/Kırmızı farkındalık şeridini
kendi gözüyle hızlıca doğrulaması için tasarlanmıştır.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Optional

import cv2
import numpy as np

from .person_tracker import FaceObservation, SceneTrackingResult


STATUS_COLORS_BGR = {
    "observed": (80, 185, 16),       # green
    "not_observed": (38, 38, 220),   # red
    "uncertain": (6, 155, 217),      # amber/yellow
    "not_assessable": (120, 110, 100),  # slate
}

WP5_COLORS_BGR = {
    "green": (80, 185, 16),
    "yellow": (6, 155, 217),
    "red": (38, 38, 220),
    "inconclusive": (120, 110, 100),
}


def _ascii(text: str) -> str:
    """OpenCV putText için Türkçe karakterleri okunaklı ASCII karşılıklarına çevirir."""
    table = str.maketrans("çğıöşüÇĞİÖŞÜ—–", "cgiosuCGIOSU--")
    return text.translate(table)


def _nearest_obs(observations: list[FaceObservation], time_s: float, max_diff_s: float = 0.6) -> Optional[FaceObservation]:
    if not observations:
        return None
    best = min(observations, key=lambda o: abs(o.time_s - time_s))
    return best if abs(best.time_s - time_s) <= max_diff_s else None


def _draw_overlays_on_frame(
    frame: np.ndarray,
    time_s: float,
    tracking: SceneTrackingResult,
    paper_box_px: Optional[list[int]] = None,
    banner: str = "",
) -> np.ndarray:
    img = frame.copy()
    h, w = img.shape[:2]

    # Çocuk ve yetişkin kutularını çiz
    for track in tracking.all_tracks:
        obs = _nearest_obs(track.observations, time_s)
        box = obs.bbox if obs is not None else track.anchor_bbox
        is_live = obs is not None
        x1, y1 = int(round(box[0] * w)), int(round(box[1] * h))
        x2, y2 = int(round(box[2] * w)), int(round(box[3] * h))
        if track.role == "child":
            color = (70, 220, 70) if is_live else (70, 140, 70)
            tag = f"COCUK ({obs.face_width_px:.0f}px)" if is_live else "COCUK (capa)"
        elif track.role == "adult":
            color = (235, 160, 50) if is_live else (150, 100, 40)
            tag = f"YETISKIN" if is_live else "YETISKIN (capa)"
        else:
            color = (180, 180, 180)
            tag = track.person_id.upper()
        thickness = 2 if is_live else 1
        cv2.rectangle(img, (x1, y1), (x2, y2), color, thickness)
        cv2.putText(img, _ascii(tag), (max(2, x1), max(16, y1 - 5)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.45, color, 1, cv2.LINE_AA)

    if paper_box_px and len(paper_box_px) == 4:
        px, py, pw, ph = [int(v) for v in paper_box_px]
        cv2.rectangle(img, (px, py), (px + pw, py + ph), (0, 220, 255), 2)
        cv2.putText(img, "D10 KAGIT", (max(2, px), max(16, py - 5)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.42, (0, 220, 255), 1, cv2.LINE_AA)

    # Üst bilgi şeridi
    cv2.rectangle(img, (0, 0), (w, 28), (24, 24, 24), -1)
    top_text = f"t={time_s:05.2f}s" + (f" | {banner}" if banner else "")
    cv2.putText(img, _ascii(top_text), (8, 19), cv2.FONT_HERSHEY_SIMPLEX, 0.50, (245, 245, 245), 1, cv2.LINE_AA)
    return img


def _read_frame_at(cap: cv2.VideoCapture, fps: float, total_frames: int, time_s: float) -> Optional[np.ndarray]:
    idx = max(0, min(max(0, total_frames - 1), int(round(time_s * fps))))
    cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
    ok, frame = cap.read()
    return frame if ok else None


def _compute_wp5_level(result: dict[str, Any]) -> tuple[str, str]:
    scene_status = result.get("scene", {}).get("status", "unknown")
    findings = result.get("findings", [])
    counts = {"observed": 0, "not_observed": 0, "uncertain": 0, "not_assessable": 0}
    for f in findings:
        st = f.get("status", "not_assessable")
        if st in counts:
            counts[st] += 1
    assessable = counts["observed"] + counts["not_observed"] + counts["uncertain"]
    if assessable == 0 or (scene_status in ("no_faces", "ambiguous_roles") and assessable == 0):
        return ("inconclusive", "DEGERLENDIRILEMEDI")
    if counts["not_observed"] > 0:
        return ("red", "KIRMIZI - Uzman Degerlendirmesi Dusunulmeli")
    if counts["uncertain"] > 0 or counts["not_assessable"] > 0 or scene_status == "single_person_assumed_child":
        return ("yellow", "SARI - Belirsiz veya Izlem Gerektiren Bulgular")
    return ("green", "YESIL - Belirgin Uyari Gostergesi Gozlenmedi")


def build_review_contact_sheet(
    video_path: str | Path,
    tracking: SceneTrackingResult,
    result: dict[str, Any],
    output_png: str | Path,
) -> Path:
    """Her video için 3 sütunlu görsel doğrulama contact-sheet PNG üretir."""
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise RuntimeError(f"Video açılamadı: {video_path}")

    paper_box = None
    for f in result.get("findings", []):
        if f.get("code") == "D10" and isinstance(f.get("metrics", {}).get("paper_box_px"), list):
            paper_box = f["metrics"]["paper_box_px"]
            break

    tile_w, tile_h = 420, 236
    pad = 10
    header_h = 74
    row_label_h = 28

    try:
        fps = tracking.fps
        total_frames = max(1, int(round(tracking.duration_s * fps)))
        rows: list[tuple[str, tuple[int, int, int], list[np.ndarray]]] = []

        # Satır 0: Otomatik kişi/yüz tespiti (baş, orta, son)
        scene_times = [
            min(1.5, tracking.duration_s * 0.1),
            tracking.duration_s * 0.5,
            max(0.0, tracking.duration_s - 3.0),
        ]
        scene_imgs = []
        for idx, t_s in enumerate(scene_times):
            fr = _read_frame_at(cap, fps, total_frames, t_s)
            if fr is None:
                fr = np.zeros((tile_h, tile_w, 3), dtype=np.uint8)
            else:
                fr = _draw_overlays_on_frame(fr, t_s, tracking, paper_box, f"Sahne {idx + 1}/3")
                fr = cv2.resize(fr, (tile_w, tile_h))
            scene_imgs.append(fr)
        child_cov = tracking.child_track.coverage_ratio * 100 if tracking.child_track else 0.0
        child_px = tracking.child_track.median_face_width_px or 0.0 if tracking.child_track else 0.0
        rows.append((
            f"OTOMATIK KISI TESPITI | status={tracking.status} | Cocuk kapsama=%{child_cov:.1f} ({child_px:.0f}px) | Yetiskin={len(tracking.adult_tracks)}",
            (70, 140, 210),
            scene_imgs,
        ))

        # Her davranış kartı için 3 kare (uyaran anı, tepki/orta an, pencere sonu)
        for f in result.get("findings", []):
            s_t = float(f.get("start_s") or 0.0)
            e_t = float(f.get("end_s") or min(tracking.duration_s, s_t + 5.0))
            lat = f.get("latency_s")
            mid_t = min(e_t, s_t + float(lat) + 0.4) if isinstance(lat, (int, float)) else (s_t + e_t) * 0.5
            tri = [s_t, mid_t, max(s_t, e_t - 0.5)]
            labels = ["Uyaran / Baslangic", "Tepki / Orta An", "Pencere Sonu"]
            imgs = []
            for t_s, lbl in zip(tri, labels):
                fr = _read_frame_at(cap, fps, total_frames, t_s)
                if fr is None:
                    fr = np.zeros((tile_h, tile_w, 3), dtype=np.uint8)
                else:
                    fr = _draw_overlays_on_frame(fr, t_s, tracking, paper_box if f.get("code") == "D10" else None, f"{f.get('code')} - {lbl}")
                    fr = cv2.resize(fr, (tile_w, tile_h))
                imgs.append(fr)
            st = str(f.get("status", "not_assessable"))
            lat_txt = f" | gecikme={lat:.2f}s" if isinstance(lat, (int, float)) else ""
            title = f"{f.get('code')} {f.get('name')} | {st.upper()} [{s_t:.1f}-{e_t:.1f}s]{lat_txt}"
            rows.append((title, STATUS_COLORS_BGR.get(st, (120, 110, 100)), imgs))
    finally:
        cap.release()

    canvas_w = pad * 4 + tile_w * 3
    canvas_h = header_h + pad + len(rows) * (row_label_h + tile_h + pad)
    canvas = np.full((canvas_h, canvas_w, 3), 245, dtype=np.uint8)

    # Üst WP5 başlık bandı
    wp5_level, wp5_title = _compute_wp5_level(result)
    wp5_bgr = WP5_COLORS_BGR[wp5_level]
    cv2.rectangle(canvas, (0, 0), (canvas_w, header_h), (24, 30, 42), -1)
    cv2.rectangle(canvas, (0, 0), (14, header_h), wp5_bgr, -1)
    video_name = result.get("video", {}).get("path", Path(video_path).name)
    dur_s = result.get("video", {}).get("duration_s", tracking.duration_s)
    cv2.putText(canvas, _ascii(f"OTONOM ANALIZ GORSEL DOGRULAMA | {video_name} ({dur_s:.1f}s)"),
                (26, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (255, 255, 255), 2, cv2.LINE_AA)
    cv2.putText(canvas, _ascii(f"WP5 GOSTERGE: {wp5_title}  (Klinik tani degildir)"),
                (26, 56), cv2.FONT_HERSHEY_SIMPLEX, 0.56, wp5_bgr, 2, cv2.LINE_AA)

    y = header_h + pad
    for title, color, imgs in rows:
        cv2.rectangle(canvas, (pad, y), (canvas_w - pad, y + row_label_h), color, -1)
        cv2.putText(canvas, _ascii(title), (pad + 10, y + 19),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.52, (255, 255, 255), 1, cv2.LINE_AA)
        y += row_label_h
        for col, im in enumerate(imgs):
            x = pad + col * (tile_w + pad)
            canvas[y:y + tile_h, x:x + tile_w] = im
        y += tile_h + pad

    out = Path(output_png)
    out.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out), canvas)
    return out
