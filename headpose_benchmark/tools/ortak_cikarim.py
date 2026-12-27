"""
Ortak çıkarım (GPU): bir videonun bütün kart hatlarının (D01–D10) ihtiyaç duyduğu ağır model çıktılarını BİR KEZ
hesaplayıp ORTAK klasörüne kaydeder; kartlar yalnız bu kaydı okur (2026-11-30: önceden her kart RTMW'yi, baş pozunu
ve PaGE'i baştan çalıştırıyordu; 104 sn videoda ~35 dk'nın çoğu tekrar eden hesaptı).

Çekirdek (core):  her kare RTMW iskeleti (yetişkin + çocuk, 133 nokta) ve çocuğun baş pozu (Stride4 ONNX, tam
                  rotasyon matrisi dahil) → ORTAK/cikarim.npz + ORTAK/cekirdek.json (olaylar, sayaçlar, süreler).
El nesneleri:     her N karede çocuğun iki eli çevresindeki büyütülmüş kırpıntıda Grounding DINO `metin` aramaları,
                  metin başına ayrı önbellek → ORTAK/el_nesneleri.json (yeni nesne istemi iskeleti yeniden hesaplatmaz).
Sahne nesneleri:  tüm karede Grounding DINO, metin başına önbellek → ORTAK/sahne_nesneleri.json.
Bakış (PaGE):     common.gaze_track.page_track(cache=ORTAK/bakis_page.npz).
`load_or_extract()` eski çağrı biçimini korur (iskelet + yaw/pitch + 'objects').
"""
import argparse
import json
import os
import sys
import time

try:
    import onnxruntime as _ort
    if hasattr(_ort, "preload_dlls"):
        _ort.preload_dlls()
except Exception:
    pass

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from common import hands  # noqa: E402
from common.d06 import body_scale  # noqa: E402

CORE_FILE, CORE_META = "cikarim.npz", "cekirdek.json"
_DET = None


def _detector():
    """Grounding DINO tek kez yüklenir (aynı süreçte el + sahne aramaları)."""
    global _DET
    if _DET is None:
        from estimators.open_vocab import OpenVocabDetector
        _DET = OpenVocabDetector()
    return _DET


def skel_or_none(k):
    """Kayıtlı iskelet (bulunamayan kişi NaN dizisi) → None ya da dizi (RTMWPeople çıktısıyla aynı anlam)."""
    return None if k is None or not np.any(np.isfinite(k)) else k


# ---------------------------------------------------------------- çekirdek: iskelet + baş pozu
def _core_ok(out_dir) -> bool:
    p = os.path.join(out_dir, CORE_FILE)
    if not (os.path.exists(p) and os.path.exists(os.path.join(out_dir, CORE_META))):
        return False
    with np.load(p) as z:
        return "R" in z.files


def core(video, out_dir, reuse=True):
    """→ dict(adult, child [N,133,2], yaw, pitch, roll, R [N,3,3], face, flag, t, fps, frames, events, counts,
    timings_s, video). Kayıt varsa (ve `reuse`) yeniden hesaplamaz."""
    if reuse and _core_ok(out_dir):
        return load_core(out_dir)
    from estimators.child_target import ChildSelector
    from estimators.rtmw_people import RTMWPeople
    from tools.cocuk_takip_motoru import build_estimator, track_child
    os.makedirs(out_dir, exist_ok=True)
    t_all = time.perf_counter()
    selector = ChildSelector()
    people = RTMWPeople(selector)
    est = build_estimator("stride4_onnx")
    load_s = time.perf_counter() - t_all
    cap = cv2.VideoCapture(video)
    fps = cap.get(cv2.CAP_PROP_FPS) or 24.0
    adult, child = [], []
    rtmw_s = [0.0]

    def on_frame(i, frame):
        t0 = time.perf_counter(); p = people(frame, i); rtmw_s[0] += time.perf_counter() - t0
        nan = np.full((133, 2), np.nan)
        adult.append(nan if p["adult"] is None else p["adult"]); child.append(nan if p["child"] is None else p["child"])

    results, events, counts, ttm = track_child(cap, fps, int(cap.get(3)), int(cap.get(4)), selector, est, on_frame=on_frame)
    cap.release()
    n = len(results)
    f = lambda v: np.nan if v is None else float(v)
    R = np.full((n, 3, 3), np.nan)
    for i, r in enumerate(results):
        if r.rotation_matrix is not None:
            R[i] = r.rotation_matrix
    ok = [r.rotation_matrix is not None for r in results]
    np.savez_compressed(
        os.path.join(out_dir, CORE_FILE), adult=np.array(adult), child=np.array(child), fps=fps,
        yaw=np.array([f(r.yaw) if o else np.nan for r, o in zip(results, ok)]),
        pitch=np.array([f(r.pitch) if o else np.nan for r, o in zip(results, ok)]),
        roll=np.array([f(r.roll) if o else np.nan for r, o in zip(results, ok)]), R=R,
        face=np.array([bool(r.face_detected) for r in results]), flag=np.array([str(r.flag) for r in results]),
        conf=np.array([float(r.confidence or 0.0) for r in results]),
        fb6d=np.array([r.metadata.get("used_6d_fallback") is True for r in results]),
        kpb=np.array([r.metadata.get("used_kp_bridge") is True for r in results]),
        t=np.array([r.metadata.get("decoder_time_s", i / fps) for i, r in enumerate(results)], dtype=float))
    meta = dict(video=os.path.abspath(video), fps=fps, frames=n, events=events, counts=counts,
                timings_s=dict(load_s=round(load_s, 2), rtmw_s=round(rtmw_s[0], 2),
                               **{k: round(v, 2) for k, v in ttm.items()}, total_s=round(time.perf_counter() - t_all, 2)))
    json.dump(meta, open(os.path.join(out_dir, CORE_META), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return load_core(out_dir)


def load_core(out_dir):
    with np.load(os.path.join(out_dir, CORE_FILE)) as z:
        d = {k: z[k] for k in z.files}
    d["fps"] = float(d["fps"])
    d.update(json.load(open(os.path.join(out_dir, CORE_META), encoding="utf-8")))
    return d


def pose_results(d):
    """Kayıttan PoseResult listesi (D01/D02 kinematiği motorun canlı çıktısıyla aynı alanları okur)."""
    from common.types import PoseResult
    out = []
    for i in range(len(d["yaw"])):
        has = bool(np.all(np.isfinite(d["R"][i])))
        md = {"decoder_time_s": round(float(d["t"][i]), 6)}
        if d["fb6d"][i]:
            md["used_6d_fallback"] = True
        if d["kpb"][i]:
            md["used_kp_bridge"] = True
        out.append(PoseResult(frame_index=i, face_detected=bool(d["face"][i]),
                              yaw=float(d["yaw"][i]) if has else None, pitch=float(d["pitch"][i]) if has else None,
                              roll=float(d["roll"][i]) if has else None,
                              rotation_matrix=d["R"][i].copy() if has else None,
                              confidence=float(d["conf"][i]), flag=str(d["flag"][i]), metadata=md))
    return out


# ---------------------------------------------------------------- Grounding DINO aramaları (metin başına önbellek)
def _cache(path):
    return json.load(open(path, encoding="utf-8")) if os.path.exists(path) else {}


def hand_objects(video, out_dir, text, child, fps, det_every=12, crop_scale=2.2):
    """Çocuğun elleri çevresinde `text` nesneleri → [{t, scene: [], hands: {sol|sag: {center, objects}}}]."""
    p = os.path.join(out_dir, "el_nesneleri.json")
    cache = _cache(p)
    key = f"{text}|{det_every}|{crop_scale}"
    if key not in cache:
        from estimators.open_vocab import square_crop
        det = _detector()
        cap = cv2.VideoCapture(video)
        recs, i = [], 0
        while True:
            ok, frame = cap.read()
            if not ok or i >= len(child):
                break
            if i % det_every == 0:
                rec = dict(t=round(i / fps, 4), scene=[], hands={})
                k = skel_or_none(child[i])
                if k is not None:
                    s = body_scale(k) if np.all(np.isfinite(k[[5, 6, 11, 12]])) else 80.0
                    crops, meta = [], []
                    for side in ("sol", "sag"):
                        c = hands.hand_center(k, side)
                        if c is not None:
                            im, off = square_crop(frame, c, crop_scale * s)
                            crops.append(im); meta.append((side, off, c))
                    for (side, off, c), found in zip(meta, det.detect(crops, text) if crops else []):
                        for o in found:
                            o["box"] = [o["box"][0] + off[0], o["box"][1] + off[1], o["box"][2] + off[0], o["box"][3] + off[1]]
                        rec["hands"][side] = dict(center=[float(c[0]), float(c[1])], objects=found)
                recs.append(rec)
            i += 1
        cap.release()
        cache = _cache(p)          # başka süreç arada yazmış olabilir
        cache[key] = recs
        json.dump(cache, open(p, "w", encoding="utf-8"), ensure_ascii=False)
    return cache[key]


def scene_objects(video, out_dir, text, det_every=12):
    """Tüm karede `text` nesneleri: ORTAK/sahne_nesneleri.json {metin|N: [{t, objects:[{label, box, score}]}]}
    → [(t, [kutu, ...])]"""
    p = os.path.join(out_dir, "sahne_nesneleri.json")
    cache = _cache(p)
    key = f"{text}|{det_every}"
    if key not in cache:
        det = _detector()
        cap = cv2.VideoCapture(video)
        fps = cap.get(cv2.CAP_PROP_FPS) or 24.0
        recs, i = [], 0
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            if i % det_every == 0:
                recs.append(dict(t=round(i / fps, 4), objects=det.detect([frame], text)[0]))
            i += 1
        cap.release()
        cache = _cache(p)
        cache[key] = recs
        json.dump(cache, open(p, "w", encoding="utf-8"), ensure_ascii=False)
    return [(r["t"], [o["box"] for o in r["objects"]]) for r in cache[key]]


# ---------------------------------------------------------------- eski arayüz
def load_or_extract(video, out_dir, scene_text=None, hand_text=None, det_every=12, reuse=True):
    """→ dict(adult, child, yaw, pitch, fps, frames, objects=[{t, scene, hands}], ...) — çekirdek kayıttan; yalnız
    istenen nesne aramaları (yoksa) çalıştırılır."""
    d = core(video, out_dir, reuse=reuse)
    objs = hand_objects(video, out_dir, hand_text, d["child"], d["fps"], det_every) if hand_text else []
    if scene_text:
        sc = {round(t, 4): bs for t, bs in scene_objects(video, out_dir, scene_text, det_every)}
        if not objs:
            objs = [dict(t=t, scene=[], hands={}) for t in sc]
        for rec in objs:
            rec["scene"] = [dict(box=b) for b in sc.get(round(rec["t"], 4), [])]
    return {**d, "objects": objs, "scene_text": scene_text, "hand_text": hand_text, "det_every": det_every}


def load(out_dir):
    return load_core(out_dir)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Ortak çıkarım: iskelet + baş pozu (+ isteğe bağlı nesne/bakış önbellekleri)")
    ap.add_argument("--video", required=True)
    ap.add_argument("--out-dir", required=True, help="ORTAK klasör (kartlar --ortak ile buraya bakar)")
    ap.add_argument("--hand-text", action="append", default=[], help="el çevresi nesne istemi (birden çok verilebilir)")
    ap.add_argument("--scene-text", action="append", default=[], help="tüm kare nesne istemi (birden çok verilebilir)")
    ap.add_argument("--page", action="store_true", help="PaGE bakış kaydını da hazırla")
    ap.add_argument("--det-every", type=int, default=12)
    ap.add_argument("--no-reuse", action="store_true")
    a = ap.parse_args()
    t0 = time.perf_counter()
    d = core(a.video, a.out_dir, reuse=not a.no_reuse)
    for txt in a.hand_text:
        hand_objects(a.video, a.out_dir, txt, d["child"], d["fps"], a.det_every)
    for txt in a.scene_text:
        scene_objects(a.video, a.out_dir, txt, a.det_every)
    if a.page:
        from common.gaze_track import page_track
        page_track(a.video, d["adult"], d["child"], every=3, cache=os.path.join(a.out_dir, "bakis_page.npz"))
    print("kare:", d["frames"], "| çekirdek süreleri:", d["timings_s"], "| bu koşu:", round(time.perf_counter() - t0, 1), "sn")
