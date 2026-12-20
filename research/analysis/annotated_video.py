"""Sesli işaretli analiz videosu üretici (PyAV H.264 + AAC + PIL Türkçe HUD).

Celil'in `headpose_benchmark/tools/isaretli_video.py` PyAV/PIL mimarisini canlı otonom analiz
hattına (`video-analysis-1.0`) uyarlar. Analiz sırasında zaten hesaplanmış verileri kullanarak
(ek yapay zekâ çıkarımı yapmadan) orijinal sesi koruyan `annotated.mp4` üretir:
  - Çocuk yüz kutusu (yeşil) + 3B baş yönü oku (altın sarısı) + canlı yaw/pitch,
  - Yetişkin yüz kutuları (mavi) + konuşmacı vurgusu,
  - Canlı PaGE gerçek bakış oku ve çift halkalı hedef noktası (pembe/eflatun),
  - Aktif D02/D03/D05/D06/D07/D08/D09/D10 kart pencerelerinde ilgili kol/el/kap/kâğıt çizimleri,
  - Tam zamanlı ASR + perde-düzeltmeli ses uyaranı altyazı bandı,
  - Alt bölümde çok satırlı canlı zaman çizelgesi ve beyaz oynatma imleci.

Yalnız görsel doğrulama ve şeffaflık aracıdır; tıbbi/klinik tanı içermez.
"""

from __future__ import annotations

from fractions import Fraction
import math
from pathlib import Path
from typing import Any, Optional

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .gaze_tracker import GazeTrackResult
from .person_tracker import FaceObservation, PersonTrack, SceneTrackingResult
from .pose_tracker import PoseTrackResult


CARD_COLORS_RGB: dict[str, tuple[int, int, int]] = {
    "D01": (66, 153, 225),
    "D02": (245, 158, 11),
    "D03": (168, 85, 247),
    "D04": (236, 72, 153),
    "D05": (20, 184, 166),
    "D06": (132, 204, 22),
    "D07": (250, 204, 21),
    "D08": (244, 114, 182),
    "D09": (249, 115, 22),
    "D10": (148, 163, 184),
}

STATUS_TR: dict[str, str] = {
    "observed": "Gözlendi",
    "not_observed": "Gözlenmedi",
    "uncertain": "Belirsiz",
    "not_assessable": "Değerlendirilemedi",
}

STATUS_COLORS_RGB: dict[str, tuple[int, int, int]] = {
    "observed": (34, 197, 94),
    "not_observed": (239, 68, 68),
    "uncertain": (245, 158, 11),
    "not_assessable": (148, 163, 184),
}

ARM_EDGES = ((5, 7), (7, 9), (6, 8), (8, 10))
TORSO_EDGES = ((5, 6), (5, 11), (6, 12), (11, 12))


def _load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = (
        [r"C:\Windows\Fonts\arialbd.ttf", r"C:\Windows\Fonts\segoeui.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"]
        if bold
        else [r"C:\Windows\Fonts\arial.ttf", r"C:\Windows\Fonts\segoeui.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"]
    )
    for fp in candidates:
        if Path(fp).is_file():
            try:
                return ImageFont.truetype(fp, size)
            except Exception:
                continue
    return ImageFont.load_default()


def _nearest_obs(track: Optional[PersonTrack], t_s: float, max_gap_s: float = 0.45) -> Optional[FaceObservation]:
    if track is None or not track.observations:
        return None
    obs = track.observations
    lo, hi = 0, len(obs) - 1
    while lo < hi:
        mid = (lo + hi) // 2
        if obs[mid].time_s < t_s:
            lo = mid + 1
        else:
            hi = mid
    best = obs[lo]
    if lo > 0 and abs(obs[lo - 1].time_s - t_s) < abs(best.time_s - t_s):
        best = obs[lo - 1]
    return best if abs(best.time_s - t_s) <= max_gap_s else None


def _draw_corner_box(
    bgr: np.ndarray,
    x1: int,
    y1: int,
    x2: int,
    y2: int,
    color_bgr: tuple[int, int, int],
    *,
    thick: int = 2,
) -> None:
    cv2.rectangle(bgr, (x1, y1), (x2, y2), color_bgr, 1, cv2.LINE_AA)
    clen = max(8, min(18, (x2 - x1) // 4, (y2 - y1) // 4))
    cv2.line(bgr, (x1, y1), (x1 + clen, y1), color_bgr, thick, cv2.LINE_AA)
    cv2.line(bgr, (x1, y1), (x1, y1 + clen), color_bgr, thick, cv2.LINE_AA)
    cv2.line(bgr, (x2, y1), (x2 - clen, y1), color_bgr, thick, cv2.LINE_AA)
    cv2.line(bgr, (x2, y1), (x2, y1 + clen), color_bgr, thick, cv2.LINE_AA)
    cv2.line(bgr, (x1, y2), (x1 + clen, y2), color_bgr, thick, cv2.LINE_AA)
    cv2.line(bgr, (x1, y2), (x1, y2 - clen), color_bgr, thick, cv2.LINE_AA)
    cv2.line(bgr, (x2, y2), (x2 - clen, y2), color_bgr, thick, cv2.LINE_AA)
    cv2.line(bgr, (x2, y2), (x2, y2 - clen), color_bgr, thick, cv2.LINE_AA)


def _draw_head_arrow(
    bgr: np.ndarray,
    cx: float,
    cy: float,
    yaw_deg: Optional[float],
    pitch_deg: Optional[float],
    length: float = 68.0,
) -> None:
    """MediaPipe işaret konvansiyonuyla (+yaw = görüntü sağa, +pitch = aşağı) baş yönü oku çizer."""
    if yaw_deg is None or pitch_deg is None:
        return
    if not (math.isfinite(yaw_deg) and math.isfinite(pitch_deg)):
        return
    yr, pr = math.radians(yaw_deg), math.radians(pitch_deg)
    dx = math.sin(yr) * math.cos(pr)
    dy = math.sin(pr)
    p0 = (int(round(cx)), int(round(cy)))
    p1 = (int(round(cx + dx * length)), int(round(cy + dy * length)))
    cv2.arrowedLine(bgr, p0, p1, (15, 15, 15), 4, cv2.LINE_AA, tipLength=0.25)
    cv2.arrowedLine(bgr, p0, p1, (0, 215, 255), 2, cv2.LINE_AA, tipLength=0.25)


def _draw_gaze_arrow(
    bgr: np.ndarray,
    hb: np.ndarray,
    pt: np.ndarray,
    io: float,
    color_bgr: tuple[int, int, int] = (235, 70, 250),
) -> None:
    if not (np.all(np.isfinite(hb)) and np.all(np.isfinite(pt)) and math.isfinite(io)):
        return
    cx = int(round(0.5 * (float(hb[0]) + float(hb[2]))))
    cy = int(round(0.45 * float(hb[1]) + 0.55 * float(hb[3])))
    if io < 0.50:
        cv2.circle(bgr, (cx, cy), 8, (170, 170, 170), 2, cv2.LINE_AA)
        return
    gx, gy = int(round(float(pt[0]))), int(round(float(pt[1])))
    cv2.arrowedLine(bgr, (cx, cy), (gx, gy), (35, 0, 45), 4, cv2.LINE_AA, tipLength=0.05)
    cv2.arrowedLine(bgr, (cx, cy), (gx, gy), color_bgr, 2, cv2.LINE_AA, tipLength=0.05)
    cv2.circle(bgr, (gx, gy), 11, (35, 0, 45), 3, cv2.LINE_AA)
    cv2.circle(bgr, (gx, gy), 11, color_bgr, 2, cv2.LINE_AA)
    cv2.circle(bgr, (gx, gy), 3, (255, 255, 255), -1, cv2.LINE_AA)


def _draw_arms(
    bgr: np.ndarray,
    k: Optional[np.ndarray],
    color_bgr: tuple[int, int, int],
    *,
    thick: int = 3,
    include_torso: bool = False,
) -> None:
    if k is None:
        return
    edges = (ARM_EDGES + TORSO_EDGES) if include_torso else ARM_EDGES
    for a, b in edges:
        if np.all(np.isfinite(k[a])) and np.all(np.isfinite(k[b])):
            p0 = (int(round(float(k[a, 0]))), int(round(float(k[a, 1]))))
            p1 = (int(round(float(k[b, 0]))), int(round(float(k[b, 1]))))
            cv2.line(bgr, p0, p1, color_bgr, thick, cv2.LINE_AA)
    for wr in (9, 10):
        if np.all(np.isfinite(k[wr])):
            pw = (int(round(float(k[wr, 0]))), int(round(float(k[wr, 1]))))
            cv2.circle(bgr, pw, 5, color_bgr, -1, cv2.LINE_AA)


def _draw_pointing_ray(
    bgr: np.ndarray,
    k: Optional[np.ndarray],
    arm: str,
    color_bgr: tuple[int, int, int] = (0, 165, 255),
) -> None:
    if k is None:
        return
    el_i, tip_i, wr_i = (7, 99, 9) if arm == "sol" else (8, 120, 10)
    el = k[el_i]
    tip = k[tip_i] if np.all(np.isfinite(k[tip_i])) else k[wr_i]
    if not (np.all(np.isfinite(el)) and np.all(np.isfinite(tip))):
        return
    d = tip - el
    norm = float(np.linalg.norm(d))
    if norm < 6.0:
        return
    u = d / norm
    h, w = bgr.shape[:2]
    ray_len = min(w, h) * 0.55
    p_start = (int(round(float(tip[0]))), int(round(float(tip[1]))))
    p_end = (
        int(round(max(0, min(w - 1, float(tip[0] + u[0] * ray_len))))),
        int(round(max(0, min(h - 1, float(tip[1] + u[1] * ray_len))))),
    )
    cv2.arrowedLine(bgr, p_start, p_end, (20, 20, 20), 4, cv2.LINE_AA, tipLength=0.06)
    cv2.arrowedLine(bgr, p_start, p_end, color_bgr, 2, cv2.LINE_AA, tipLength=0.06)


def _load_audio_pcm(video_path: str | Path, sr: int = 16000) -> Optional[np.ndarray]:
    try:
        from faster_whisper.audio import decode_audio
        pcm = decode_audio(str(video_path), sampling_rate=sr)
        return np.asarray(pcm, dtype=np.float32) if pcm is not None and len(pcm) > 0 else None
    except Exception:
        return None


def _fmt_mmss(sec: float) -> str:
    sec = max(0.0, sec)
    mm = int(sec // 60)
    ss = sec - mm * 60
    return f"{mm:02d}:{ss:05.2f}"


def render_annotated_video(
    video_path: str | Path,
    tracking: SceneTrackingResult,
    analysis_result: dict[str, Any],
    output_path: str | Path,
    *,
    pose_tracks: Optional[PoseTrackResult] = None,
    gaze_tracks: Optional[GazeTrackResult] = None,
    max_width: int = 854,
    max_fps: float = 12.0,
) -> Path:
    """Orijinal sesi koruyarak (H.264 + AAC) işaretli doğrulama videosunu üretir."""
    import av

    src_path = Path(video_path)
    out_path = Path(output_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    cap = cv2.VideoCapture(str(src_path))
    if not cap.isOpened():
        raise RuntimeError(f"Video açılamadı: {src_path}")

    try:
        src_fps = float(cap.get(cv2.CAP_PROP_FPS) or tracking.fps or 24.0)
        if not math.isfinite(src_fps) or src_fps <= 0:
            src_fps = 24.0
        src_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or tracking.video_width or 640)
        src_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or tracking.video_height or 360)
        # Telefon dikey (rotation=90) MP4'lerinde cap.get() ham yatay boyutu döndürebilir;
        # ilk kareden gerçek decode boyutunu oku ve başa sar.
        ok_probe, first_fr = cap.read()
        if ok_probe and first_fr is not None and first_fr.ndim >= 2:
            src_h, src_w = int(first_fr.shape[0]), int(first_fr.shape[1])
        cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or round(tracking.duration_s * src_fps))
        dur = max(0.1, tracking.duration_s if tracking.duration_s > 0 else (total_frames / src_fps))

        # H.264 yuv420p çift boyut gerektirir; yatay (16:9) veya dikey (9:16) 1080p/4K kayıtlarda uzun kenarı ölçekle
        long_side = float(max(1, src_w, src_h))
        scale = min(1.0, max_width / long_side)
        out_w = max(2, int(round(src_w * scale)) & ~1)
        out_h = max(2, int(round(src_h * scale)) & ~1)
        sx = out_w / float(max(1, src_w))
        sy = out_h / float(max(1, src_h))

        findings: list[dict[str, Any]] = list(analysis_result.get("findings") or [])
        stimuli: list[dict[str, Any]] = list((analysis_result.get("speech") or {}).get("stimuli") or [])
        present_cards = [f["code"] for f in findings]

        # Kart bazlı görsel yardımcı bilgiler
        finding_by_code = {f["code"]: f for f in findings}
        d01_speaker_id = None
        if "D01" in finding_by_code:
            sp_det = (finding_by_code["D01"].get("metrics") or {}).get("speaker_detection") or {}
            if sp_det.get("status") == "matched":
                d01_speaker_id = sp_det.get("matched_id")
        d10_paper_box = (finding_by_code.get("D10", {}).get("metrics") or {}).get("paper_box_px")
        d09_drop_center = (finding_by_code.get("D09", {}).get("metrics") or {}).get("drop_center_px")
        d02_metrics = finding_by_code.get("D02", {}).get("metrics") or {}

        # Fontlar (çözünürlüğe uyarlı)
        f_scale = max(0.75, out_w / 854.0)
        font_title = _load_font(int(round(18 * f_scale)), bold=True)
        font_body = _load_font(int(round(15 * f_scale)), bold=False)
        font_small = _load_font(int(round(12 * f_scale)), bold=False)
        font_badge = _load_font(int(round(13 * f_scale)), bold=True)

        # Zaman çizelgesi satırları ve tek seferlik önceden çizilmiş şerit (kare döngüsünde 50x hızlı)
        timeline_rows = []
        for f in findings:
            timeline_rows.append((f["code"], f["status"], float(f.get("start_s", 0.0)), float(f.get("end_s", 0.0))))
        tl_row_h = max(12, int(round(13 * f_scale)))
        tl_h = (18 + len(timeline_rows) * tl_row_h) if timeline_rows else 0
        tx0, tx1 = int(round(46 * f_scale)), out_w - 14
        tl_bgr_static: Optional[np.ndarray] = None
        if timeline_rows:
            tl_im = Image.new("RGB", (out_w, tl_h), (8, 13, 24))
            tl_draw = ImageDraw.Draw(tl_im)
            tick_step = 15 if dur > 60 else (5 if dur > 20 else 2)
            for sec_tick in range(0, int(dur) + 1, tick_step):
                xx = tx0 + (tx1 - tx0) * max(0.0, min(1.0, sec_tick / dur))
                tl_draw.line([xx, 2, xx, tl_h], fill=(70, 82, 102), width=1)
                tl_draw.text((xx + 2, 1), f"{sec_tick}s", font=font_small, fill=(180, 192, 210))
            for r_idx, (code, st, s_start, s_end) in enumerate(timeline_rows):
                yy = 15 + r_idx * tl_row_h
                c_rgb = CARD_COLORS_RGB.get(code, (180, 190, 210))
                tl_draw.text((6, yy - 2), code, font=font_small, fill=c_rgb)
                ax = tx0 + (tx1 - tx0) * max(0.0, min(1.0, s_start / dur))
                bx = max(ax + 4, tx0 + (tx1 - tx0) * max(0.0, min(1.0, s_end / dur)))
                st_rgb = STATUS_COLORS_RGB.get(st, c_rgb)
                tl_draw.rectangle([ax, yy + 1, bx, yy + tl_row_h - 3], fill=st_rgb)
            tl_bgr_static = cv2.cvtColor(np.asarray(tl_im), cv2.COLOR_RGB2BGR)

        # Ses PCM (16 kHz mono AAC; orijinal ses korunur)
        pcm = _load_audio_pcm(src_path, sr=16000)

        # Uzun kayıtlarda 10 FPS, kısa kayıtlarda 12 FPS ile akıcı ve hızlı doğrulama videosu
        eff_max_fps = min(max_fps, 10.0) if dur > 60.0 else max_fps
        frame_step = max(1, int(round(src_fps / max(1.0, eff_max_fps)))) if src_fps > eff_max_fps + 1.0 else 1
        out_fps = src_fps / frame_step

        container = av.open(str(out_path), mode="w", options={"movflags": "+faststart"})
        v_stream = container.add_stream("libx264", rate=Fraction(out_fps).limit_denominator(1001))
        v_stream.width = out_w
        v_stream.height = out_h
        v_stream.pix_fmt = "yuv420p"
        v_stream.options = {"crf": "24", "preset": "ultrafast"}

        a_stream = None
        if pcm is not None:
            a_stream = container.add_stream("aac", rate=16000)
            a_stream.layout = "mono"

        gaze_times = gaze_tracks.times_s if gaze_tracks is not None and len(gaze_tracks.times_s) else None
        valid_adults = [ad for ad in tracking.adult_tracks if ad.coverage_ratio >= 0.20]

        frame_idx = 0
        try:
            while True:
                if frame_idx % frame_step != 0:
                    if not cap.grab():
                        break
                    frame_idx += 1
                    continue
                ok, frame = cap.read()
                if not ok:
                    break
                t = frame_idx / src_fps
                bgr = cv2.resize(frame, (out_w, out_h)) if (out_w != src_w or out_h != src_h) else frame.copy()

                labels_to_draw: list[tuple[tuple[int, int], str, tuple[int, int, int]]] = []

                # Aktif kartlar ve aktif ses uyaranı
                active_findings = [
                    f for f in findings
                    if float(f.get("start_s", -999.0)) - 0.10 <= t <= float(f.get("end_s", -999.0)) + 0.35
                ]
                active_codes = {f["code"] for f in active_findings}
                active_stims = [
                    s for s in stimuli
                    if float(s.get("start_s", -999.0)) - 0.10 <= t <= max(float(s.get("end_s", 0.0)) + 0.6, float(s.get("start_s", 0.0)) + 1.5)
                ]

                # 1) Çocuk yüz kutusu (yeşil) + 3B baş yönü oku
                c_obs = _nearest_obs(tracking.child_track, t)
                if c_obs is not None:
                    cx1 = int(round(c_obs.bbox[0] * out_w))
                    cy1 = int(round(c_obs.bbox[1] * out_h))
                    cx2 = int(round(c_obs.bbox[2] * out_w))
                    cy2 = int(round(c_obs.bbox[3] * out_h))
                    _draw_corner_box(bgr, cx1, cy1, cx2, cy2, (80, 220, 80), thick=2)
                    _draw_head_arrow(bgr, 0.5 * (cx1 + cx2), 0.5 * (cy1 + cy2), c_obs.yaw_deg, c_obs.pitch_deg, length=62.0 * f_scale)
                    tag = "ÇOCUK"
                    if c_obs.yaw_deg is not None:
                        tag += f" yaw:{c_obs.yaw_deg:+.0f}°"
                    if "D07" in active_codes and c_obs.smile_score is not None:
                        tag += f" gül:{c_obs.smile_score:.2f}"
                    labels_to_draw.append(((cx1, max(42, cy1 - 18)), tag, (110, 255, 130)))

                # 2) Yetişkin yüz kutuları (mavi; konuşmacı eşleştiyse çağrı anında altın sarısı vurgu)
                for ad in valid_adults:
                    a_obs = _nearest_obs(ad, t)
                    if a_obs is None:
                        continue
                    # Profilde çocuk kutusuyla örtüşen geçici yetişkin kaymasını çizme
                    if c_obs is not None:
                        ccx, ccy = c_obs.center
                        acx, acy = a_obs.center
                        if math.hypot(ccx - acx, ccy - acy) < 0.08:
                            continue
                    ax1 = int(round(a_obs.bbox[0] * out_w))
                    ay1 = int(round(a_obs.bbox[1] * out_h))
                    ax2 = int(round(a_obs.bbox[2] * out_w))
                    ay2 = int(round(a_obs.bbox[3] * out_h))
                    is_speaking = bool(active_stims and d01_speaker_id == ad.person_id)
                    box_col = (0, 215, 255) if is_speaking else (245, 175, 55)
                    _draw_corner_box(bgr, ax1, ay1, ax2, ay2, box_col, thick=3 if is_speaking else 2)
                    atag = "YETİŞKİN · KONUŞUYOR" if is_speaking else "YETİŞKİN"
                    if "D07" in active_codes and a_obs.smile_score is not None:
                        atag += f" gül:{a_obs.smile_score:.2f}"
                    labels_to_draw.append(((ax1, max(42, ay1 - 18)), atag, (255, 225, 90) if is_speaking else (120, 205, 255)))

                # 3) Canlı PaGE gerçek bakış oku + çift halkalı hedef noktası
                if gaze_tracks is not None and gaze_times is not None:
                    gj = int(np.argmin(np.abs(gaze_times - t)))
                    if abs(float(gaze_times[gj]) - t) <= max(0.55, 1.2 / max(0.5, gaze_tracks.sample_fps)):
                        c_hb = gaze_tracks.child_hb[gj].copy()
                        c_pt = gaze_tracks.child_pt[gj].copy()
                        if np.all(np.isfinite(c_hb)) and np.all(np.isfinite(c_pt)):
                            c_hb[[0, 2]] *= sx
                            c_hb[[1, 3]] *= sy
                            c_pt[0] *= sx
                            c_pt[1] *= sy
                            _draw_gaze_arrow(bgr, c_hb, c_pt, float(gaze_tracks.child_io[gj]), color_bgr=(240, 80, 255))
                            if float(gaze_tracks.child_io[gj]) >= 0.50:
                                labels_to_draw.append(((int(c_pt[0]) + 12, max(44, int(c_pt[1]) - 10)), "PaGE Bakış", (255, 130, 255)))

                # 4) Aktif kartlara özel iskelet / bölge çizimleri
                if pose_tracks is not None and pose_tracks.frame_count > 0:
                    pi = min(pose_tracks.frame_count - 1, max(0, int(round(t * pose_tracks.sample_fps))))
                    c_k = pose_tracks.child[pi].copy()
                    c_k[:, 0] *= sx
                    c_k[:, 1] *= sy
                    a_ks = []
                    for arr in pose_tracks.adults:
                        ak = arr[pi].copy()
                        ak[:, 0] *= sx
                        ak[:, 1] *= sy
                        a_ks.append(ak)

                    if "D02" in active_codes and a_ks:
                        arm = str(d02_metrics.get("pointing_arm") or "sag")
                        for ak in a_ks:
                            _draw_arms(bgr, ak, (0, 165, 255), thick=3)
                            _draw_pointing_ray(bgr, ak, arm, color_bgr=(0, 180, 255))
                    if "D03" in active_codes:
                        _draw_arms(bgr, c_k, (235, 95, 180), thick=3)
                    if "D05" in active_codes:
                        _draw_arms(bgr, c_k, (180, 200, 30), thick=3)
                    if "D06" in active_codes:
                        _draw_arms(bgr, c_k, (70, 230, 120), thick=3)
                        if np.all(np.isfinite(c_k[9])) and np.all(np.isfinite(c_k[10])):
                            p9 = (int(round(float(c_k[9, 0]))), int(round(float(c_k[9, 1]))))
                            p10 = (int(round(float(c_k[10, 0]))), int(round(float(c_k[10, 1]))))
                            cv2.line(bgr, p9, p10, (70, 255, 150), 2, cv2.LINE_AA)
                        for ak in a_ks:
                            _draw_arms(bgr, ak, (80, 120, 255), thick=3)
                            if np.all(np.isfinite(ak[9])) and np.all(np.isfinite(ak[10])):
                                q9 = (int(round(float(ak[9, 0]))), int(round(float(ak[9, 1]))))
                                q10 = (int(round(float(ak[10, 0]))), int(round(float(ak[10, 1]))))
                                cv2.line(bgr, q9, q10, (100, 140, 255), 2, cv2.LINE_AA)
                    if "D08" in active_codes:
                        _draw_arms(bgr, c_k, (180, 100, 245), thick=3)
                        for ak in a_ks:
                            _draw_arms(bgr, ak, (240, 130, 180), thick=3)
                        hc = (finding_by_code.get("D08", {}).get("metrics") or {}).get("handover_contact_s")
                        if hc and len(hc) == 2 and hc[0] <= t <= hc[1] and np.all(np.isfinite(c_k[9])):
                            p_mid = (int(round(float(c_k[9, 0]))), int(round(float(c_k[9, 1]))))
                            cv2.circle(bgr, p_mid, 18, (235, 80, 245), 3, cv2.LINE_AA)
                    if "D09" in active_codes:
                        _draw_arms(bgr, c_k, (30, 145, 255), thick=3)

                if "D09" in active_codes and d09_drop_center and len(d09_drop_center) == 2:
                    dx = int(round(float(d09_drop_center[0]) * sx))
                    dy = int(round(float(d09_drop_center[1]) * sy))
                    rx, ry = int(round(38 * sx)), int(round(28 * sy))
                    cv2.rectangle(bgr, (dx - rx, dy - ry + int(10 * sy)), (dx + rx, dy + ry + int(10 * sy)), (30, 145, 255), 2, cv2.LINE_AA)
                    labels_to_draw.append(((max(6, dx - rx), max(44, dy - ry - 8)), "D09 Bırakma Bölgesi", (255, 165, 60)))

                if "D10" in active_codes and d10_paper_box and len(d10_paper_box) == 4:
                    px, py, pw, ph = [float(v) for v in d10_paper_box]
                    x1, y1 = int(round(px * sx)), int(round(py * sy))
                    x2, y2 = int(round((px + pw) * sx)), int(round((py + ph) * sy))
                    cv2.rectangle(bgr, (x1, y1), (x2, y2), (235, 235, 235), 2, cv2.LINE_AA)
                    labels_to_draw.append(((x1, max(44, y1 - 16)), "D10 Kâğıt Alanı (Lab ΔE)", (235, 245, 255)))

                # Grounding DINO doğrulanan nesne kutuları (D05, D08, D09, D10)
                for af in active_findings:
                    ov = (af.get("metrics") or {}).get("object_verification")
                    if isinstance(ov, dict) and ov.get("verified") and isinstance(ov.get("best_box_px"), list) and len(ov["best_box_px"]) == 4:
                        ox1, oy1, ox2, oy2 = [float(v) for v in ov["best_box_px"]]
                        bx1, by1 = int(round(ox1 * sx)), int(round(oy1 * sy))
                        bx2, by2 = int(round(ox2 * sx)), int(round(oy2 * sy))
                        _draw_corner_box(bgr, bx1, by1, bx2, by2, (255, 220, 40), thick=2)
                        olbl = f"{af['code']} NESNE: {ov.get('best_label', '')} ({int(round(float(ov.get('best_score') or 0) * 100))}%)"
                        labels_to_draw.append(((max(6, bx1), max(44, by1 - 16)), olbl, (80, 235, 255)))

                # 5) Hızlı OpenCV yarı-saydam paneller + PIL RGB Türkçe metin (sıfır tam-kare RGBA kopyası)
                top_lines = 1 + min(2, len(active_findings))
                top_h = min(out_h, int(round((28 + 20 * (top_lines - 1)) * f_scale)))
                if top_h > 0:
                    bgr[0:top_h] = (bgr[0:top_h].astype(np.uint16) * 80 // 255 + np.array([28, 16, 10], dtype=np.uint16) * 175 // 255).astype(np.uint8)

                banner_info = None
                if active_stims:
                    s0 = active_stims[0]
                    shift = s0.get("onset_shift_ms")
                    shift_txt = f" · perde {shift:+d} ms" if isinstance(shift, int) and s0.get("onset_status") == "refined" else ""
                    s_txt = str(s0.get("text") or "").strip()
                    s_disp = s_txt if len(s_txt) <= 36 else (s_txt[:33] + "...")
                    banner = f"SES UYARANI [{s0['card_id']}] \"{s_disp}\"  ({_fmt_mmss(float(s0['start_s']))}{shift_txt})"
                    by2 = max(top_h + 6, out_h - tl_h - 6)
                    by1 = max(top_h + 4, by2 - int(round(28 * f_scale)))
                    if by2 > by1:
                        bgr[by1:by2, 10 : out_w - 10] = (
                            bgr[by1:by2, 10 : out_w - 10].astype(np.uint16) * 35 // 255
                            + np.array([11, 158, 245], dtype=np.uint16) * 220 // 255
                        ).astype(np.uint8)
                        banner_info = (by1, banner)

                if tl_bgr_static is not None and tl_h > 0:
                    y0 = out_h - tl_h
                    cv2.addWeighted(tl_bgr_static, 0.80, bgr[y0:out_h], 0.20, 0.0, dst=bgr[y0:out_h])
                    px_now = int(round(tx0 + (tx1 - tx0) * max(0.0, min(1.0, t / dur))))
                    cv2.line(bgr, (px_now, y0), (px_now, out_h - 1), (255, 255, 255), 2)

                im = Image.fromarray(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))
                draw = ImageDraw.Draw(im)
                gaze_tag = " · PaGE Bakış Aktif" if gaze_tracks is not None else ""
                draw.text(
                    (12, 5),
                    f"İşaretli Analiz   {_fmt_mmss(t)} / {_fmt_mmss(dur)}{gaze_tag}",
                    font=font_title,
                    fill=(245, 248, 255),
                )
                for row_i, af in enumerate(active_findings[:2]):
                    code = af["code"]
                    st_lbl = STATUS_TR.get(af["status"], af["status"])
                    lat_txt = f" · gecikme {af['latency_s']:.2f} sn" if af.get("latency_s") is not None else ""
                    col_rgb = STATUS_COLORS_RGB.get(af["status"], (200, 210, 225))
                    draw.text(
                        (14, int(round((26 + 20 * row_i) * f_scale))),
                        f"● {code} {af.get('name', '')} [{st_lbl}]{lat_txt}",
                        font=font_body,
                        fill=col_rgb,
                    )

                if banner_info is not None:
                    by1, banner = banner_info
                    draw.text((20, by1 + int(round(5 * f_scale))), banner, font=font_badge, fill=(15, 23, 42))

                for (lx, ly), ltxt, lcol in labels_to_draw:
                    draw.text((lx, ly), ltxt, font=font_small, fill=lcol, stroke_width=2, stroke_fill=(10, 15, 25))

                vf = av.VideoFrame.from_ndarray(np.asarray(im), format="rgb24")
                for pkt in v_stream.encode(vf):
                    container.mux(pkt)
                frame_idx += 1

            # Video kodlayıcıyı boşalt
            for pkt in v_stream.encode():
                container.mux(pkt)

            # Orijinal sesi (16 kHz mono AAC) videoyla birleştir
            if a_stream is not None and pcm is not None:
                n_samples = a_stream.codec_context.frame_size or 1024
                max_samples = min(len(pcm), int(round((frame_idx / src_fps) * 16000)))
                seg = pcm[:max_samples]
                for offset in range(0, len(seg), n_samples):
                    chunk = seg[offset : offset + n_samples]
                    if len(chunk) < n_samples:
                        chunk = np.pad(chunk, (0, n_samples - len(chunk)))
                    af = av.AudioFrame.from_ndarray(chunk[None, :], format="fltp", layout="mono")
                    af.sample_rate = 16000
                    af.pts = offset
                    for pkt in a_stream.encode(af):
                        container.mux(pkt)
                for pkt in a_stream.encode():
                    container.mux(pkt)
        finally:
            container.close()
    finally:
        cap.release()

    return out_path
