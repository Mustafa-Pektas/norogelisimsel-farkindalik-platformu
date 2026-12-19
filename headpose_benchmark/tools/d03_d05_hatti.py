"""
D03 (istemek için işaret) ve D05 (nesne gösterme) hattı — ortak çıkarım üzerinden (tools/ortak_cikarim.py).

Kullanım:
  python tools/d03_d05_hatti.py --video V.mp4 --out-dir OUT --kart D03 [--target-text "a red toy car."]
  python tools/d03_d05_hatti.py --video V.mp4 --out-dir OUT --kart D05 [--object-text "a toy."]
  [--segment a,b ...] [--no-reuse]
Hedef/nesne metni senaryodan gelir (koda sabit değildir). Yalnız ölçümdür; klinik tanı aracı değildir.
"""
import argparse
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from common import d03, d05, d07  # noqa: E402
from common.d02 import YAW_SIGN_IMAGE_RIGHT  # noqa: E402


def page_series(data, video, out_dir):
    """PaGE bakış kaydı (önbellekli) → (track, çocuk→yetişkin yüzü kare serisi)."""
    from common.gaze_track import child_looks_at_adult, page_track
    track = page_track(video, data["adult"], data["child"], every=3, cache=os.path.join(out_dir, "bakis_page.npz"))
    return track, child_looks_at_adult(track, len(data["child"]), data["fps"])


def looking_series(data):
    """(Eski) baş yönüne dayalı çocuk→yetişkin kararı; PaGE kullanılmadığında yedek."""
    side = []
    for a, c in zip(data["adult"], data["child"]):
        ba, bc = d07.face_box(a), d07.face_box(c)
        side.append(None if ba is None or bc is None else (1 if (ba[0] + ba[2]) > (bc[0] + bc[2]) else -1))
    f = lambda arr: [None if not np.isfinite(v) else float(v) for v in arr]
    return d07.looking_at_adult(f(data["yaw"]), side, YAW_SIGN_IMAGE_RIGHT, f(data["pitch"]))


def target_center(data):
    boxes = [o["box"] for rec in data["objects"] for o in rec["scene"]]
    if not boxes:
        return None
    b = np.median(np.array(boxes), axis=0)
    return [(b[0] + b[2]) / 2, (b[1] + b[3]) / 2]


def main():
    ap = argparse.ArgumentParser(description="D03 / D05 hattı")
    ap.add_argument("--video", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--kart", choices=["D03", "D05"], required=True)
    ap.add_argument("--target-text", default=None,
                    help="D03 (isteğe bağlı): hedef nesnenin İngilizce tarifi; verilmezse --candidate-text ile tüm "
                         "oyuncaklar aranır ve jestin doğrultusundaki seçilir")
    ap.add_argument("--candidate-text", default="an object.", help="D03: otomatik hedef için aday nesne tarifi (genel; belirli nesne verilmez)")
    ap.add_argument("--object-text", default="an object.", help="çocuğun elindeki nesnenin İngilizce tarifi (D03 tutma kontrolü + D05; genel)")
    ap.add_argument("--segment", action="append", default=[])
    ap.add_argument("--look", choices=["page", "head"], default="page",
                    help="çocuk→yetişkin bakış kararı: PaGE (varsayılan) ya da eski baş yönü kuralı")
    ap.add_argument("--no-reuse", action="store_true")
    args = ap.parse_args()
    from tools.ortak_cikarim import load_or_extract
    scene = None  # D03 sahne nesneleri ayrı önbellekte (scene_objects); iskelet çıkarımı yeniden yapılmaz
    # D03 de eldeki nesneyi bilmek ister (elde nesneyle uzanma isteme değildir); varsayılan "a toy." ile aranır
    hand = args.object_text
    data = load_or_extract(args.video, args.out_dir, scene_text=scene, hand_text=hand, reuse=not args.no_reuse)
    fps = data["fps"]
    track = None
    if args.look == "page":
        track, looking = page_series(data, args.video, args.out_dir)
    else:
        looking = looking_series(data)
    segs = [tuple(map(float, s.split(","))) for s in args.segment] or [None]
    res = []
    for seg in segs:
        if args.kart == "D03":
            hold = d05.holding_samples(data["objects"]) if any(rec.get("hands") for rec in data["objects"]) else None
            # Hedef önceden bilinmez: sahnedeki aday nesneler bulunur, jestin doğrultusundaki seçilir
            from tools.ortak_cikarim import scene_objects
            scene = scene_objects(args.video, args.out_dir, args.target_text or args.candidate_text)
            r = d03.evaluate_d03(data["child"], data["adult"], fps, looking, window=seg, hold=hold, scene=scene)
            if track is not None:
                # Bakış koordinasyonu (kart 18–24 ay): jest çevresinde (−1 … +2 sn) çocuk hem yetişkine hem hedefe baktı mı
                from common.gaze_track import child_looks_at_boxes, fraction
                n = len(data["child"])
                for j in r["jestler"]:
                    hb = (j.get("hedef") or {}).get("kutu")
                    a, b = int((j["baslangic_s"] - 1) * fps), int((j["bitis_s"] + 2) * fps)
                    tgt = child_looks_at_boxes(track, n, fps, lambda f, hb=hb: [hb] if hb else [])
                    j["yetiskine_bakis_orani"] = fraction(looking, a, b)
                    j["hedefe_bakis_orani"] = fraction(tgt, a, b) if hb else None
                    j["bakis_koordinasyonu"] = (None if j["yetiskine_bakis_orani"] is None or j["hedefe_bakis_orani"] is None
                                                else bool(j["yetiskine_bakis_orani"] > 0 and j["hedefe_bakis_orani"] > 0))
        else:
            from tools.ortak_cikarim import scene_objects
            scene5 = scene_objects(args.video, args.out_dir, args.object_text)   # teslim: nesnenin yetişkine geçişi
            r = d05.evaluate_d05(data["child"], data["adult"], fps, data["objects"], looking, window=seg, scene=scene5)
        r["bolum_s"] = list(seg) if seg else None
        res.append(r)
        print(args.kart, r["bolum_s"], json.dumps({k: v for k, v in r.items() if k not in ("bolum_s",)}, ensure_ascii=False))
    json.dump(dict(video=os.path.basename(args.video), kart=args.kart, sonuc=res if len(res) > 1 else res[0],
                   cikarim_sureleri=data.get("timings_s")),
              open(os.path.join(args.out_dir, f"sonuc_{args.kart}.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
