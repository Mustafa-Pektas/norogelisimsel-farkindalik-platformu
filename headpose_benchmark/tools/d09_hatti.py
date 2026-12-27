"""
D09 hattı (prototip, GPU): bloğu kutuya yerleştirme — tek komut.

  - Grounding DINO tiny (IDEA-Research, Apache-2.0; transformers) her `--det-every` karede: "a small toy block. an
    open wooden box." → kutu (medyan) ve kutu dışındaki blok sayısı,
  - RTMW her `--hand-every` karede: çocuk ve yetişkinin el merkezleri,
  → common/d09.py (kutu ağzına el ziyaretleri + dışarıdaki blok sayısı azalması).
Kullanım: python tools/d09_hatti.py --video V.mp4 --out-dir OUT [--segment a,b ...] [--plot] [--reuse]
Yalnız ölçümdür; tipik/atipik sınıflaması yapmaz. Eşikler mühendislik parametresidir; klinik tanı aracı değildir.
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
from common import d09  # noqa: E402
from common.d06 import L_HAND, L_WR, R_HAND, R_WR, _hand_center  # noqa: E402

# Model klasörü NOROGELISIM_MODELS ortam değişkeniyle değiştirilebilir; varsayılan yerel GPU kurulumu.
MODELS_ROOT = os.environ.get("NOROGELISIM_MODELS", r"C:\Norogelisim_GPU\models")
GDINO = os.environ.get("GROUNDING_DINO_DIR", os.path.join(MODELS_ROOT, "grounding_dino_tiny"))
TEXT = "a small toy block. an open wooden box."


class ObjectDetector:
    def __init__(self, box_thr=0.35, block_thr=0.30):
        import torch
        from transformers import AutoModelForZeroShotObjectDetection, AutoProcessor
        self.torch = torch
        self.proc = AutoProcessor.from_pretrained(GDINO)
        self.model = AutoModelForZeroShotObjectDetection.from_pretrained(GDINO).to("cuda").eval()
        self.box_thr, self.block_thr = box_thr, block_thr

    def __call__(self, frame_bgr):
        rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
        inp = self.proc(images=rgb, text=TEXT, return_tensors="pt").to("cuda")
        with self.torch.no_grad():
            out = self.model(**inp)
        r = self.proc.post_process_grounded_object_detection(out, inp.input_ids, threshold=self.block_thr,
                                                             text_threshold=0.25, target_sizes=[rgb.shape[:2]])[0]
        labels = r.get("text_labels", r.get("labels"))
        boxes, blocks, bscores = [], [], []
        for b, s, l in zip(r["boxes"].cpu().numpy().tolist(), r["scores"].cpu().numpy().tolist(), labels):
            if "box" in str(l):
                if s >= self.box_thr:
                    boxes.append((s, b))
            else:
                blocks.append(b); bscores.append(s)
        keep = d09.nms(blocks, bscores)
        return (max(boxes)[1] if boxes else None), [blocks[i] for i in keep]


def hands_of(k):
    if k is None:
        return []
    return [tuple(map(float, h)) for h in (_hand_center(k, L_HAND, L_WR), _hand_center(k, R_HAND, R_WR)) if h is not None]


def main():
    ap = argparse.ArgumentParser(description="D09: bloğu kutuya yerleştirme (Grounding DINO + RTMW)")
    ap.add_argument("--video", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--det-every", type=int, default=12, help="nesne tespiti aralığı (kare)")
    ap.add_argument("--hand-every", type=int, default=3, help="el takibi aralığı (kare)")
    ap.add_argument("--segment", action="append", default=[], help="ayrı değerlendirilecek aralık 'baş,bitiş' (sn)")
    ap.add_argument("--plot", action="store_true")
    ap.add_argument("--reuse", action="store_true")
    ap.add_argument("--ortak", default=None, help="ortak çıkarım klasörü (el konumları oradan okunur)")
    args = ap.parse_args()
    os.makedirs(args.out_dir, exist_ok=True)
    t_all = time.perf_counter()
    run(args, t_all)


def make_interior_change(video, raw, med_box):
    """→ f(t_once, t_sonra): kutu iç yüzünün (üst kenarın altındaki bant) iki an arasındaki ortalama görünüm farkı.
    Her an kutu o ana en yakın tespitten kırpılıp aynı boyuta getirilir (Veo görüntüsü hafif kayıp yakınlaşıyor);
    kareler, hiçbir elin kutu üstünde olmadığı anlardan seçilir (el örtüsü fark sayılmasın)."""
    if med_box is None:
        return None
    dets = [d for d in raw["det"] if d["box"] is not None and
            (d["box"][2] - d["box"][0]) < 1.5 * (med_box[2] - med_box[0])]
    if not dets:
        return None
    mw, mh = med_box[2] - med_box[0], med_box[3] - med_box[1]
    near = (med_box[0] - .15 * mw, med_box[1] - 1.0 * mh, med_box[2] + .15 * mw, med_box[3] + .15 * mh)
    free_t = [h["t"] for h in raw["hands"]
              if not any(p is not None and near[0] <= p[0] <= near[2] and near[1] <= p[1] <= near[3]
                         for p in (h["child"] or []) + (h["adult"] or []))]
    cap = cv2.VideoCapture(video)

    def crop(t):
        d = min(dets, key=lambda d: abs(d["t"] - t))
        x1, y1, x2, y2 = d["box"]; h, w = y2 - y1, x2 - x1
        cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
        ok, f = cap.read()
        if not ok:
            return None
        r = f[int(y1 + .05 * h):int(y1 + .45 * h), int(x1 + .08 * w):int(x2 - .08 * w)]
        return None if r.size == 0 else cv2.GaussianBlur(cv2.resize(r, (120, 40)).astype(np.float32), (3, 3), 0)

    def pick(t, back):
        c = [x for x in free_t if (t - 1.5 <= x <= t if back else t <= x <= t + 2.5)]
        return (max(c) if back else min(c)) if c else None

    def f(t0, t1):
        a, b = pick(t0, True), pick(t1, False)
        if a is None or b is None:
            return None
        ca, cb = crop(a), crop(b)
        return None if ca is None or cb is None else float(np.abs(ca - cb).mean())
    return f


def run(args, t_all):
    cache = os.path.join(args.out_dir, "d09_ham.json")
    tm = dict(det_s=0.0, rtmw_s=0.0)
    if args.reuse and os.path.exists(cache):
        raw = json.load(open(cache, encoding="utf-8"))
        fps = raw["fps"]
        load_s = 0.0
    else:
        from estimators.child_target import ChildSelector
        from estimators.rtmw_people import RTMWPeople
        t = time.perf_counter()
        det = ObjectDetector()
        if args.ortak:   # el konumları ortak çıkarım kaydından (her kare RTMW; yoksa bir kez hesaplanıp yazılır)
            from tools.ortak_cikarim import core, skel_or_none
            d = core(args.video, args.ortak)
            people = lambda frame, i: dict(child=skel_or_none(d["child"][i]) if i < len(d["child"]) else None,
                                           adult=skel_or_none(d["adult"][i]) if i < len(d["adult"]) else None)
        else:
            people = RTMWPeople(ChildSelector())
        load_s = time.perf_counter() - t
        cap = cv2.VideoCapture(args.video)
        fps = cap.get(cv2.CAP_PROP_FPS) or 24.0
        raw = dict(fps=fps, det=[], hands=[])
        i = 0
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            ts = round(i / fps, 4)
            if i % args.det_every == 0:
                t = time.perf_counter(); box, blocks = det(frame); tm["det_s"] += time.perf_counter() - t
                raw["det"].append(dict(t=ts, box=box, blocks=blocks))
            if i % args.hand_every == 0:
                t = time.perf_counter(); p = people(frame, i); tm["rtmw_s"] += time.perf_counter() - t
                raw["hands"].append(dict(t=ts, child=hands_of(p["child"]), adult=hands_of(p["adult"])))
            i += 1
        cap.release()
        raw["frames"] = i
        json.dump(raw, open(cache, "w", encoding="utf-8"))
    boxes = [d["box"] for d in raw["det"] if d["box"] is not None]
    box = list(np.median(np.array(boxes), axis=0)) if boxes else None
    det_t = [d["t"] for d in raw["det"]]
    counts = [None if box is None else d09.blocks_outside(d["blocks"], box) for d in raw["det"]]
    ht = [h["t"] for h in raw["hands"]]
    ch, ah = [h["child"] for h in raw["hands"]], [h["adult"] for h in raw["hands"]]
    segs = [tuple(map(float, s.split(","))) for s in args.segment] or [None]
    interior = make_interior_change(args.video, raw, box)
    results = []
    for seg in segs:
        r = d09.evaluate_d09(box, det_t, counts, ht, ch, ah, window=seg, interior_change=interior)
        r["bolum_s"] = list(seg) if seg else None
        results.append(r)
    total_s = time.perf_counter() - t_all
    n = raw.get("frames", 0)
    out = dict(video=os.path.basename(args.video), frames=n, fps=fps, d09=results[0] if len(results) == 1 else results,
               dis_blok_sayisi=[[t, c] for t, c in zip(det_t, counts)],
               timings_s=dict(load_s=round(load_s, 2), **{k: round(v, 2) for k, v in tm.items()}, total_s=round(total_s, 2)))
    json.dump(out, open(os.path.join(args.out_dir, "sonuc.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    if args.plot and box is not None:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        zone = d09.mouth_zone(box)
        fig, ax = plt.subplots(figsize=(12, 2.4))
        ax.step(det_t, [np.nan if c is None else c for c in counts], where="mid", color="#7c3aed", label="kutu dışındaki blok")
        cin = [1 if any(d09.in_zone(h, zone) for h in hs) else np.nan for hs in ch]
        ain = [1 if any(d09.in_zone(h, zone) for h in hs) else np.nan for hs in ah]
        ax.plot(ht, [-0.3 * v for v in cin], "|", color="#16a34a", ms=10, label="çocuğun eli kutu ağzında")
        ax.plot(ht, [-0.6 * v for v in ain], "|", color="#dc2626", ms=10, label="yetişkinin eli kutu ağzında")
        for r in results:
            for v in r["cocuk_ziyaretleri"]:
                if v["blok_birakti"]:
                    ax.axvspan(v["start_s"], v["end_s"], color="#bbf7d0", alpha=0.7)
        ax.set_xlabel("Zaman (s)"); ax.set_ylim(-1, max([c for c in counts if c is not None] + [3]) + 1)
        ax.grid(alpha=0.25); ax.legend(fontsize=7, loc="upper right")
        fig.tight_layout(); fig.savefig(os.path.join(args.out_dir, "d09.png"), dpi=90)
    for r in results:
        print("d09", r["bolum_s"], {k: r[k] for k in ("gecerlilik", "yerlestirme", "ilk_yerlestirme_s", "yerlestirme_sayisi", "notlar")})
        print("   çocuk ziyaretleri:", [(v["start_s"], v["end_s"], v["dis_blok_once"], v["dis_blok_sonra"]) for v in r["cocuk_ziyaretleri"]])
        print("   yetişkin ziyaretleri:", [(v["start_s"], v["end_s"], v["dis_blok_once"], v["dis_blok_sonra"]) for v in r["yetiskin_ziyaretleri"]])
    print("süre:", out["timings_s"])


if __name__ == "__main__":
    main()
