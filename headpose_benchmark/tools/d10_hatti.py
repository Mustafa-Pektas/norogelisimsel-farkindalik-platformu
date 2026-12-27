"""
D10 hattı (prototip): kalemle kendiliğinden karalama — tek komut.

  - ortak çıkarım (tools/ortak_cikarim.py): iskeletler + çocuğun elindeki boya ("a crayon."),
  - kâğıt: Grounding DINO "a sheet of white paper." (sahne nesneleri önbelleği), medyan kutu,
  - her `--ink-every` karede kâğıt bölgesinde kalıcı iz birikimi (common/d10.InkTracker; el/kol örtüsü dışlanır),
  - kimin eli kâğıtta, el teması (elini tutarak çizdirme), boyayı ağza götürme → common/d10.evaluate_d10.
Kullanım: python tools/d10_hatti.py --video V.mp4 --out-dir OUT [--paper-text ..] [--tool-text ..] [--plot]
Yalnız ölçümdür; klinik tanı aracı değildir.
"""
import argparse
import json
import os
import sys

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def main():
    ap = argparse.ArgumentParser(description="D10: kendiliğinden karalama")
    ap.add_argument("--video", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--paper-text", default="a sheet of white paper.")
    ap.add_argument("--tool-text", default="a crayon.")
    ap.add_argument("--ink-every", type=int, default=6)
    ap.add_argument("--plot", action="store_true")
    ap.add_argument("--ortak", default=None, help="ortak çıkarım klasörü (verilmezse out-dir kullanılır)")
    args = ap.parse_args()
    os.makedirs(args.out_dir, exist_ok=True)
    from common import d03, d05, d10
    from common.d06 import body_scale
    from common.d07 import face_box
    from tools.ortak_cikarim import load_or_extract, scene_objects
    ortak = args.ortak or args.out_dir
    data = load_or_extract(args.video, ortak, hand_text=args.tool_text)
    fps, A, C = data["fps"], data["adult"], data["child"]
    papers = [b for _, bs in scene_objects(args.video, ortak, args.paper_text) for b in bs]
    out = dict(video=os.path.basename(args.video))
    if not papers:
        out["d10"] = dict(gecerlilik="kagit_yok", notlar=["Kâğıt görüntüde bulunamadı."])
        json.dump(out, open(os.path.join(args.out_dir, "sonuc_D10.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print("D10:", out["d10"])
        return
    box = np.median(np.array(papers), axis=0)
    x1, y1, x2, y2 = [int(round(v)) for v in box]
    # Bulunan kutu gerçekten kâğıt mı? (bulucu her istemde en benzer nesneyi döndürür) — videonun ortasındaki karede
    cap = cv2.VideoCapture(args.video)
    cap.set(cv2.CAP_PROP_POS_FRAMES, len(C) // 2)
    ok, mid = cap.read()
    cap.release()
    paper_ok, frac = d10.is_paper(mid[y1:y2, x1:x2]) if ok else (False, 0.0)
    if not paper_ok:
        out["d10"] = dict(gecerlilik="kagit_yok", kagit_rengi_orani=frac, aday_kutu=[x1, y1, x2, y2],
                          notlar=[f"'{args.paper_text}' için bulunan kutu kâğıt renginde değil (açık-renksiz piksel "
                                  f"oranı {frac}); kâğıt yok sayıldı."])
        json.dump(out, open(os.path.join(args.out_dir, "sonuc_D10.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print("D10:", json.dumps(out["d10"], ensure_ascii=False))
        return
    tr = d10.InkTracker()
    child_over, adult_over = {}, {}
    initial_marks = False
    cap = cv2.VideoCapture(args.video)
    i = 0
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        if i % args.ink_every == 0 and i < len(C):
            t = round(i / fps, 4)
            roi = frame[y1:y2, x1:x2]
            sc = body_scale(C[i]) if np.all(np.isfinite(C[i][[5, 6, 11, 12]])) else 60.0
            occ = d10.occluder_mask(roi.shape, [A[i], C[i]], sc, offset=(x1, y1))
            first = tr.ref is None
            r_ = tr.update(t, roi, occ)
            if first and r_ is not None:
                h, w = roi.shape[:2]
                inner = np.zeros((h, w), bool); inner[int(.15 * h):int(.85 * h), int(.15 * w):int(.85 * w)] = True
                vis_in = inner & ~occ & ~tr.tool          # kâğıdın üstünde duran kalem "önceden çizim" sayılmaz
                initial_marks = bool(vis_in.any() and (vis_in & ~tr.paper).sum() / vis_in.sum() > 0.03)
            child_over[t] = d10.hand_over_paper(C[i], box)
            adult_over[t] = d10.hand_over_paper(A[i], box)
        i += 1
    cap.release()
    contacts = [(a / fps, b / fps) for a, b in d03._runs(d03.contact_frames(C, A), fps, d03.CONTACT_MIN_S, d03.GAP_S)]
    hold = d05.holding_samples(data["objects"])
    mouth = []
    for j in range(len(C)):
        fb = face_box(C[j])
        near = False
        if fb is not None:
            fc = np.array([(fb[0] + fb[2]) / 2, (fb[1] + fb[3]) / 2]); fs = max(fb[2] - fb[0], 1.0)
            from common import hands
            for side in ("sol", "sag"):
                hc = hands.hand_center(C[j], side)
                if hc is not None and np.linalg.norm(hc - fc) / fs <= d10.MOUTH_DIST and \
                        any(v for t, v in hold[side] if v and abs(t - j / fps) <= 0.5):
                    near = True
        mouth.append(near)
    mouthing = [(round(a / fps, 3), round(b / fps, 3)) for a, b in d03._runs(mouth, fps, 0.5, 0.25)]
    res = d10.evaluate_d10(tr.history, child_over, adult_over, contacts, mouthing, initial_marks)
    res["kagit_kutusu"] = [x1, y1, x2, y2]
    out["d10"] = res
    out["iz_alani"] = tr.history
    json.dump(out, open(os.path.join(args.out_dir, "sonuc_D10.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    if args.plot:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        fig, ax = plt.subplots(figsize=(11, 2.4))
        ax.plot([t for t, _ in tr.history], [100 * f for _, f in tr.history], color="#1d4ed8", label="kalıcı iz (% kâğıt)")
        ax.plot(list(child_over), [-0.3 if v else np.nan for v in child_over.values()], "|", color="#16a34a", label="çocuğun eli kâğıtta")
        ax.plot(list(adult_over), [-0.6 if v else np.nan for v in adult_over.values()], "|", color="#dc2626", label="yetişkinin eli kâğıtta")
        ax.set_xlabel("Zaman (s)"); ax.grid(alpha=0.25); ax.legend(fontsize=7)
        fig.tight_layout(); fig.savefig(os.path.join(args.out_dir, "d10.png"), dpi=90)
        ink = (tr.ink * 255).astype(np.uint8)
        cv2.imwrite(os.path.join(args.out_dir, "d10_iz_maskesi.png"), ink)
    print("D10:", json.dumps(res, ensure_ascii=False))


if __name__ == "__main__":
    main()
