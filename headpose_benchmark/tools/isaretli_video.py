"""
İşaretli kontrol videoları: kart hatlarının çıktılarını (D01, D02, D03, D05, D06, D08) videonun üstüne çizer.

Tek geçişte yazar:
  - kart başına bir video (yalnız o kartın bölümü; yalnız o kartın işaretleri),
  - birleşik video (tam uzunluk; tüm işaretler + 6 satırlık zaman çizelgesi).
Ses orijinal videodan alınır (H.264 + AAC, PyAV). Türkçe yazı PIL ile.

Kullanım:
  python tools/isaretli_video.py --video V.mp4 --root OUT_ROOT --out-dir VIDEO_OUT
  OUT_ROOT altında: d01/, d02/, d06/, ortak/ (cikarim.npz, nesneler.json, sahne_nesneleri.json, bakis_page.npz,
  sonuc_D03.json, sonuc_D05.json, sonuc_D08.json).
Yalnız görselleştirmedir; klinik yorum içermez.
"""
import argparse
import json
import os
import sys
from fractions import Fraction

import av
import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from common.d02 import YAW_SIGN_IMAGE_RIGHT  # noqa: E402

FONT = r"C:\Windows\Fonts\arial.ttf"
FONT_B = r"C:\Windows\Fonts\arialbd.ttf"
CARDS = ["D01", "D02", "D03", "D05", "D08", "D06", "D07", "D09", "D10"]
TITLES = {"D01": "D01 İsme tepki", "D02": "D02 İşaret takibi", "D03": "D03 İstemek için işaret",
          "D05": "D05 Nesne gösterme", "D08": "D08 Jestsiz yönerge", "D06": "D06 Motor taklit",
          "D07": "D07 Gülümsemeye karşılık", "D09": "D09 Kaba yerleştirme", "D10": "D10 Karalama"}
COL = {"D01": (66, 135, 245), "D02": (245, 158, 11), "D03": (168, 85, 247), "D05": (20, 184, 166),
       "D08": (236, 72, 153), "D06": (132, 204, 22), "D07": (250, 204, 21), "D09": (239, 68, 68),
       "D10": (148, 163, 184)}                                              # RGB
CHILD, ADULT = (0, 210, 0), (0, 0, 235)                                    # BGR
BODY = [(5, 7), (7, 9), (6, 8), (8, 10), (5, 6), (5, 11), (6, 12), (11, 12), (11, 13), (13, 15), (12, 14), (14, 16)]
HAND = [(0, 1), (1, 2), (2, 3), (3, 4), (0, 5), (5, 6), (6, 7), (7, 8), (0, 9), (9, 10), (10, 11), (11, 12),
        (0, 13), (13, 14), (14, 15), (15, 16), (0, 17), (17, 18), (18, 19), (19, 20)]
ARM_L, ARM_R = [(5, 7), (7, 9)], [(6, 8), (8, 10)]


def jload(p):
    return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else None


def ok(p):
    return p is not None and np.all(np.isfinite(p))


def P(p):
    return int(round(p[0])), int(round(p[1]))


# ---------------------------------------------------------------- olaylar
def collect_events(root):
    """→ {kart: [dict(t0, t1, label)]} (t1 == t0 → anlık olay). Hat çıktılarındaki zamanlar aynen kullanılır."""
    ev = {k: [] for k in CARDS}

    def add(k, t0, label, t1=None):
        if t0 is not None:
            ev[k].append(dict(t0=float(t0), t1=float(t1 if t1 is not None else t0), label=label))

    d01 = jload(os.path.join(root, "d01", "sonuc.json")) or {}
    for c in d01.get("calls") or []:
        add("D01", c.get("start_s"), "SESLENME: 'Deniz'", c.get("end_s"))
    for tr in (d01.get("cagri_denemeleri") or {}).get("denemeler", []):
        add("D01", tr.get("bakti_s"), f"BAŞ DÖNÜŞÜ BAŞLADI (gecikme {tr.get('tepki_gecikmesi_s')} sn)")
        add("D01", tr.get("durdu_s"), "DÖNÜŞ BİTTİ")
        add("D01", tr.get("geri_dondu_s"), "GERİ DÖNDÜ")

    d02 = jload(os.path.join(root, "d02", "sonuc.json")) or {}
    tg = d02.get("tetik") or {}
    add("D02", tg.get("arm_raise_s"), "ANNENİN KOLU KALKIYOR")
    add("D02", tg.get("trigger_s"), "İŞARET TETİĞİ (kol tam uzandı)", tg.get("point_end_s"))
    yo, bo = d02.get("yonelim") or {}, d02.get("cocuk_bas_olaylari") or {}
    add("D02", bo.get("bakti_s"), f"ÇOCUK DÖNDÜ ({yo.get('yonelim')}, gecikme {yo.get('tepki_gecikmesi_s')} sn)")
    for s in (d02.get("bakis_hedefi") or {}).get("sira", []):
        lab, t = s.split("@")
        add("D02", float(t), f"BAKIŞ: {lab.upper()}")

    def sonuc(name):
        j = jload(os.path.join(root, "ortak", name)) or {}
        r = j.get("sonuc") or j.get("d08") or {}
        return r[0] if isinstance(r, list) else r

    d03 = sonuc("sonuc_D03.json")
    for j in d03.get("jestler", []):
        extra = "" if j.get("bakis_koordinasyonu") is None else f", bakış koord.: {'var' if j['bakis_koordinasyonu'] else 'yok'}"
        add("D03", j.get("baslangic_s"), f"JEST: {j.get('tur', 'işaret')}{extra}", j.get("bitis_s"))
    for u in d03.get("erisilebilir_nesneye_uzanma", []):
        add("D03", u.get("baslangic_s"), "erişilebilir nesneye uzanma (isteme sayılmaz)", u.get("bitis_s"))
    for u in d03.get("elde_nesneyle_uzanma", []):
        add("D03", u.get("baslangic_s"), "elde nesneyle uzanma (isteme sayılmaz)", u.get("bitis_s"))

    d05 = sonuc("sonuc_D05.json")
    for o in d05.get("olaylar", []):
        lab = {"gosterme": "GÖSTERME", "teslim": "TESLİM"}.get(o.get("tur"), str(o.get("tur")).upper())
        bak = o.get("yetiskine_bakis")
        add("D05", o.get("baslangic_s"), f"{lab} (anneye bakış: {'var' if bak else 'yok' if bak is False else '?'})", o.get("bitis_s"))

    d08 = (jload(os.path.join(root, "ortak", "sonuc_D08.json")) or {}).get("d08") or {}
    y = d08.get("yonerge") or {}
    add("D08", y.get("startS"), f"YÖNERGE: '{y.get('metin') or y.get('bulunan') or ''}'", y.get("endS"))
    for g in d08.get("jest_destegi", []):
        add("D08", g.get("baslangic_s"), f"JEST DESTEĞİ: {g.get('tur')}", g.get("bitis_s"))
    add("D08", d08.get("yonelme_s"), "NESNEYE YÖNELME")
    add("D08", d08.get("kavrama_s"), "KAVRAMA")
    add("D08", d08.get("uzatma_s"), "ÇOCUK UZATTI" + (" → TESLİM" if d08.get("teslim") else ""))

    d06 = jload(os.path.join(root, "d06", "sonuc.json")) or {}
    for tr in d06.get("d06_denemeler", []):
        kos = "sözel destekli" if tr.get("kosul") == "sozel_destekli" else "sessiz"
        add("D06", tr.get("sozel_davet_s"), "SÖZEL DAVET: 'Alkış!'")
        add("D06", tr.get("model_baslangic_s"), f"MODEL {tr['deneme']} ({kos}): anne çırpıyor", tr.get("model_bitis_s"))
        if tr.get("cocuk_ilk_cirpma_s") is not None:
            add("D06", tr["cocuk_ilk_cirpma_s"], f"ÇOCUK ÇIRPTI (deneme {tr['deneme']}, gecikme {tr.get('gecikme_s')} sn)")
        else:
            add("D06", (tr.get("pencere_s") or [None])[0], f"deneme {tr['deneme']}: {tr.get('taklit')}")
    for t in d06.get("sozel_davet_anlari_s") or []:
        if not d06.get("d06_denemeler"):
            add("D06", t, "SÖZEL DAVET: 'Alkış!'")

    d07 = (jload(os.path.join(root, "d07", "sonuc.json")) or {}).get("d07") or {}
    for e in d07.get("yetiskin_olaylari", []):
        add("D07", e.get("onset_s"), f"ANNE GÜLÜMSÜYOR (puan {e.get('peak', 0):.2f})")
    for e in d07.get("cocuk_olaylari", []):
        add("D07", e.get("onset_s"), f"ÇOCUK GÜLÜMSÜYOR (puan {e.get('peak', 0):.2f})")

    d09 = (jload(os.path.join(root, "d09", "sonuc.json")) or {}).get("d09") or {}
    for v in d09.get("cocuk_ziyaretleri", []):
        add("D09", v.get("start_s"), f"ÇOCUK ELİ KUTUDA (dışarıda {v.get('dis_blok_once')}→{v.get('dis_blok_sonra')})", v.get("end_s"))
    for v in d09.get("yetiskin_ziyaretleri", []):
        add("D09", v.get("start_s"), "YETİŞKİN ELİ KUTUDA", v.get("end_s"))
    add("D09", d09.get("ilk_yerlestirme_s"), "YERLEŞTİRME")

    d10 = (jload(os.path.join(root, "d10", "sonuc_D10.json")) or {}).get("d10") or {}
    add("D10", d10.get("ilk_iz_s"), f"KÂĞITTA İZ BAŞLADI (alan {d10.get('iz_alani')})")
    return ev


def card_results(root):
    """Kart videolarının üstünde sürekli gösterilecek tek satırlık hat sonucu."""
    g = lambda *p: jload(os.path.join(root, *p)) or {}
    r = {}
    tr = (g("d01", "sonuc.json").get("cagri_denemeleri") or {})
    if tr:
        r["D01"] = f"yanıt {tr.get('yanit_sayisi')}/{tr.get('deneme_sayisi')} çağrı"
    if g("d02", "sonuc.json"):
        y = g("d02", "sonuc.json").get("yonelim") or {}
        r["D02"] = f"{y.get('gecerlilik')} / {y.get('yonelim')}"
    for k, f, key in (("D03", "sonuc_D03.json", "jest"), ("D05", "sonuc_D05.json", "gosterme")):
        s = g("ortak", f).get("sonuc") or {}
        if s:
            r[k] = f"{s.get('gecerlilik')} / {s.get(key)}"
    s = g("ortak", "sonuc_D08.json").get("d08") or {}
    if s:
        r["D08"] = f"{s.get('gecerlilik')} / {s.get('yanit')}"
    s = g("d06", "sonuc.json")
    if s:
        tr6 = s.get("d06_denemeler") or []
        r["D06"] = ", ".join(f"deneme {t['deneme']}: {t.get('taklit')}" for t in tr6) or (s.get("d06") or {}).get("gecerlilik")
    s = g("d07", "sonuc.json").get("d07") or {}
    if s:
        r["D07"] = f"{s.get('gecerlilik')} / karşılık: {s.get('karsilik')}"
    s = g("d09", "sonuc.json").get("d09") or {}
    if s:
        r["D09"] = f"{s.get('gecerlilik')} / {s.get('yerlestirme')}"
    s = g("d10", "sonuc_D10.json").get("d10") or {}
    if s:
        r["D10"] = f"{s.get('gecerlilik')} / {s.get('karalama')}"
    return r


# ---------------------------------------------------------------- çizimler
def draw_skel(img, k, color, body=True, hands=True, arms_only=False, thick=3):
    if k is None:
        return
    edges = (ARM_L + ARM_R) if arms_only else (BODY if body else [])
    for a, b in edges:
        if ok(k[a]) and ok(k[b]):
            cv2.line(img, P(k[a]), P(k[b]), color, thick, cv2.LINE_AA)
    if hands:
        for base in (91, 112):
            for a, b in HAND:
                if ok(k[base + a]) and ok(k[base + b]):
                    cv2.line(img, P(k[base + a]), P(k[base + b]), color, 2, cv2.LINE_AA)


def face_center(k):
    if k is None:
        return None
    f = k[23:91]
    f = f[np.all(np.isfinite(f), axis=1)]
    return f.mean(axis=0) if len(f) >= 20 else None


def head_arrow(img, k, yaw, pitch, color=(255, 255, 0), length=140):
    c = face_center(k)
    if c is None or not (np.isfinite(yaw) and np.isfinite(pitch)) or abs(pitch) > 90:
        return
    yr, pr = np.radians(yaw), np.radians(pitch)
    d = np.array([YAW_SIGN_IMAGE_RIGHT * np.sin(yr) * np.cos(pr), -np.sin(pr)])
    cv2.arrowedLine(img, P(c), P(c + length * d), color, 4, cv2.LINE_AA, tipLength=0.25)


class Gaze:
    """PaGE kaydı (bakis_page.npz): en yakın örnek karedeki bakış noktası."""
    def __init__(self, path):
        self.z = dict(np.load(path)) if os.path.exists(path) else None

    def draw(self, img, i, who, color):
        if self.z is None:
            return
        fr = self.z["frames"]
        j = int(np.argmin(np.abs(fr - i)))
        if abs(int(fr[j]) - i) > 3:
            return
        hb, p, io = self.z[who + "_hb"][j], self.z[who + "_pt"][j], self.z[who + "_io"][j]
        if not (ok(hb) and ok(p)):
            return
        c = ((hb[0] + hb[2]) / 2, (hb[1] + hb[3]) / 2)
        if io < 0.5:                                   # kadraj dışına bakıyor
            cv2.circle(img, P(c), 10, (160, 160, 160), 2)
            return
        cv2.arrowedLine(img, P(c), P(p), color, 3, cv2.LINE_AA, tipLength=0.04)
        cv2.circle(img, P(p), 11, color, -1, cv2.LINE_AA)
        cv2.circle(img, P(p), 11, (255, 255, 255), 2, cv2.LINE_AA)


class Objects:
    """el_nesneleri.json (eldeki nesne, metin başına, 2 Hz; eski kayıtta nesneler.json) + sahne_nesneleri.json."""
    def __init__(self, ortak):
        e = jload(os.path.join(ortak, "el_nesneleri.json"))
        recs = [r for v in e.values() for r in v] if e else (jload(os.path.join(ortak, "nesneler.json")) or {}).get("objects", [])
        self.hand = [(r["t"], [o for h in r.get("hands", {}).values() for o in h.get("objects", [])]) for r in recs]
        s = jload(os.path.join(ortak, "sahne_nesneleri.json")) or {}
        self.scene = [(r["t"], r["objects"]) for v in s.values() for r in v]

    @staticmethod
    def _near(lst, t, tol=0.6):
        if not lst:
            return []
        j = int(np.argmin([abs(x[0] - t) for x in lst]))
        return lst[j][1] if abs(lst[j][0] - t) <= tol else []

    def draw(self, img, t, hand=True, scene=True):
        if scene:
            for o in self._near(self.scene, t):
                b = o["box"]
                cv2.rectangle(img, P(b[:2]), P(b[2:]), (255, 0, 255), 2)
        if hand:
            for o in self._near(self.hand, t):
                b = o["box"]
                cv2.rectangle(img, P(b[:2]), P(b[2:]), (0, 200, 255), 3)


def hand_gap_line(img, k, gap, color):
    from common.d06 import L_HAND, R_HAND, L_WR, R_WR, _hand_center
    if k is None:
        return None
    a, b = _hand_center(k, L_HAND, L_WR), _hand_center(k, R_HAND, R_WR)
    if a is None or b is None:
        return None
    cv2.line(img, P(a), P(b), color, 2, cv2.LINE_AA)
    return (a + b) / 2, gap


# ---------------------------------------------------------------- yazı + zaman çizelgesi (PIL)
class Text:
    def __init__(self):
        self.f = ImageFont.truetype(FONT, 26)
        self.fb = ImageFont.truetype(FONT_B, 30)
        self.fs = ImageFont.truetype(FONT, 18)

    def panel(self, bgr, title, t, active, timeline, t0, t1, labels_at=()):
        """active: [(kart, etiket)]; timeline: [(kart, [olaylar])]; labels_at: [((x, y), metin, renk)]."""
        H, W = bgr.shape[:2]
        rows = len(timeline)
        tl_h = 26 + rows * 22
        im = Image.fromarray(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))
        d = ImageDraw.Draw(im, "RGBA")
        d.rectangle([0, 0, W, 52 + 40 * len(active)], fill=(0, 0, 0, 150))
        d.text((16, 10), f"{title}   t = {t:6.2f} sn", font=self.fb, fill=(255, 255, 255))
        for n, (k, lab) in enumerate(active):
            d.text((16, 52 + 40 * n), f"● {k}: {lab}", font=self.f, fill=COL[k] + (255,))
        for (x, y), s, c in labels_at:
            d.text((x, y), s, font=self.fs, fill=c + (255,), stroke_width=2, stroke_fill=(0, 0, 0))
        # zaman çizelgesi
        y0 = H - tl_h
        d.rectangle([0, y0, W, H], fill=(0, 0, 0, 170))
        x0, x1 = 120, W - 20
        X = lambda s: x0 + (x1 - x0) * (s - t0) / max(1e-6, (t1 - t0))
        for s in range(int(np.ceil(t0)), int(t1) + 1):
            if s % (10 if t1 - t0 > 40 else 2) == 0:
                d.line([X(s), y0 + 4, X(s), H], fill=(90, 90, 90, 255))
                d.text((X(s) + 2, y0 + 2), f"{s}", font=self.fs, fill=(200, 200, 200))
        for r, (k, evs) in enumerate(timeline):
            yy = y0 + 24 + r * 22
            d.text((10, yy - 2), k, font=self.fs, fill=COL[k] + (255,))
            for e in evs:
                if e["t1"] < t0 or e["t0"] > t1:
                    continue
                a, b = X(max(t0, e["t0"])), X(min(t1, e["t1"]))
                if b - a < 4:
                    d.polygon([(a, yy), (a - 6, yy + 16), (a + 6, yy + 16)], fill=COL[k] + (255,))
                else:
                    d.rectangle([a, yy + 2, b, yy + 16], fill=COL[k] + (230,))
        d.line([X(t), y0, X(t), H], fill=(255, 255, 255, 255), width=3)
        return cv2.cvtColor(np.asarray(im), cv2.COLOR_RGB2BGR)


def active_labels(ev, cards, t, hold=1.5):
    out = []
    for k in cards:
        for e in ev[k]:
            if e["t0"] - 0.05 <= t <= max(e["t1"], e["t0"] + hold):
                out.append((k, e["label"]))
    return out


# ---------------------------------------------------------------- yazıcı (H.264 + AAC)
class Writer:
    def __init__(self, path, fps, W, H, t0, t1, audio):
        self.c = av.open(path, "w")
        self.v = self.c.add_stream("libx264", rate=Fraction(fps).limit_denominator(1001))
        self.v.width, self.v.height, self.v.pix_fmt = W, H, "yuv420p"
        self.v.options = {"crf": "21", "preset": "veryfast"}
        self.t0, self.t1, self.audio = t0, t1, audio
        self.a = None
        if audio is not None:
            self.a = self.c.add_stream("aac", rate=audio["rate"])
            self.a.layout = "mono"

    def frame(self, bgr):
        for p in self.v.encode(av.VideoFrame.from_ndarray(bgr, format="bgr24")):
            self.c.mux(p)

    def close(self):
        for p in self.v.encode():
            self.c.mux(p)
        if self.a is not None:
            sr, x = self.audio["rate"], self.audio["pcm"]
            seg = x[int(self.t0 * sr): int(self.t1 * sr)].astype(np.float32)
            n = self.a.codec_context.frame_size or 1024
            for s in range(0, len(seg), n):
                chunk = seg[s: s + n]
                if len(chunk) < n:
                    chunk = np.pad(chunk, (0, n - len(chunk)))
                fr = av.AudioFrame.from_ndarray(chunk[None, :], format="fltp", layout="mono")
                fr.sample_rate, fr.pts = sr, s
                for p in self.a.encode(fr):
                    self.c.mux(p)
            for p in self.a.encode():
                self.c.mux(p)
        self.c.close()


def load_audio(video):
    try:
        from faster_whisper.audio import decode_audio
        return dict(rate=16000, pcm=decode_audio(video, sampling_rate=16000))
    except Exception:
        return None


# ---------------------------------------------------------------- ana akış
SEGMENTS = {"D01": (0.0, 20.0), "D02": (20.0, 36.0), "D03": (36.0, 50.0), "D05": (54.0, 73.0),
            "D08": (71.0, 82.0), "D06": (79.0, 104.0)}       # senaryo bölümleri (klip planı + kare kontrolü)


def parse_segments(s):
    """'D06=0,22;D02=22,31' → {kart: (baş, bitiş)}"""
    out = {}
    for part in filter(None, (p.strip() for p in s.split(";"))):
        k, v = part.split("=")
        a, b = v.split(",")
        out[k.strip()] = (float(a), float(b))
    return out


def series_at(pairs, t):
    """[(t, değer)] listesinde t'ye en yakın değer."""
    if not pairs:
        return None
    j = int(np.argmin([abs(p[0] - t) for p in pairs]))
    return pairs[j][1]


def main():
    ap = argparse.ArgumentParser(description="Kart çıktılarından işaretli kontrol videoları")
    ap.add_argument("--video", required=True)
    ap.add_argument("--root", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--segments", default=None, help="kart bölümleri, ör. 'D06=0,22;D02=22,31' (yoksa 104 sn videonun bölümleri)")
    args = ap.parse_args()
    os.makedirs(args.out_dir, exist_ok=True)
    R = args.root
    segs = parse_segments(args.segments) if args.segments else SEGMENTS
    ev = collect_events(R)
    res = card_results(R)
    json.dump(dict(olaylar=ev, sonuclar=res), open(os.path.join(args.out_dir, "olaylar.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    sk = next((p for p in (os.path.join(R, "ortak", "cikarim.npz"), os.path.join(R, "d10", "cikarim.npz"),
                           os.path.join(R, "d06", "iskelet.npz")) if os.path.exists(p)), None)
    z = np.load(sk)
    A, C = z["adult"], z["child"]
    yaw = z["yaw"] if "yaw" in z.files else np.full(len(A), np.nan)
    pitch = z["pitch"] if "pitch" in z.files else np.full(len(A), np.nan)
    sm = np.load(os.path.join(R, "d07", "gulumseme.npz")) if os.path.exists(os.path.join(R, "d07", "gulumseme.npz")) else None
    d09 = jload(os.path.join(R, "d09", "sonuc.json")) or {}
    box9, blok9 = (d09.get("d09") or {}).get("kutu"), d09.get("dis_blok_sayisi") or []
    d10 = jload(os.path.join(R, "d10", "sonuc_D10.json")) or {}
    box10, iz10 = (d10.get("d10") or {}).get("kagit_kutusu"), d10.get("iz_alani") or []
    present = [k for k in CARDS if ev[k] or k in res]
    z2 = np.load(os.path.join(R, "d02", "iskelet.npz")) if os.path.exists(os.path.join(R, "d02", "iskelet.npz")) else None
    gz = Gaze(os.path.join(R, "ortak", "bakis_page.npz"))
    gz2 = Gaze(os.path.join(R, "d02", "bakis_page.npz"))
    objs = Objects(os.path.join(R, "ortak"))
    eg = np.load(os.path.join(R, "d06", "el_araligi.npz")) if os.path.exists(os.path.join(R, "d06", "el_araligi.npz")) else None
    z6 = np.load(os.path.join(R, "d06", "iskelet.npz")) if os.path.exists(os.path.join(R, "d06", "iskelet.npz")) else None
    txt = Text()

    cap = cv2.VideoCapture(args.video)
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    W, H = int(cap.get(3)), int(cap.get(4))
    dur = n / fps
    audio = load_audio(args.video)
    writers = {"BIRLESIK": Writer(os.path.join(args.out_dir, "birlesik_tum_kartlar.mp4"), fps, W, H, 0.0, dur, audio)}
    for k, (a, b) in segs.items():
        writers[k] = Writer(os.path.join(args.out_dir, f"{k}_{TITLES[k].split(' ', 1)[1].replace(' ', '_')}.mp4"),
                            fps, W, H, a, min(b, dur), audio)
    i = 0
    while True:
        okf, frame = cap.read()
        if not okf:
            break
        t = i / fps
        a_k = A[i] if i < len(A) else None
        c_k = C[i] if i < len(C) else None
        y_, p_ = (yaw[i], pitch[i]) if i < len(yaw) else (np.nan, np.nan)

        # --- birleşik
        img = frame.copy()
        draw_skel(img, a_k, ADULT); draw_skel(img, c_k, CHILD)
        objs.draw(img, t)
        gz.draw(img, i, "child", (0, 230, 0)); gz.draw(img, i, "adult", (60, 60, 255))
        head_arrow(img, c_k, y_, p_)
        writers["BIRLESIK"].frame(txt.panel(img, "Tüm kartlar", t, active_labels(ev, present, t),
                                            [(k, ev[k]) for k in present], 0.0, dur))
        # --- kart videoları
        for k, (s0, s1) in segs.items():
            if not (s0 <= t < s1):
                continue
            img = frame.copy()
            labels = []
            if k == "D01":
                draw_skel(img, c_k, CHILD, body=False, hands=False)
                head_arrow(img, c_k, y_, p_)
            elif k == "D02":
                ak = z2["adult"][i] if z2 is not None and i < len(z2["adult"]) else a_k
                ck = z2["child"][i] if z2 is not None and i < len(z2["child"]) else c_k
                yy = z2["yaw"][i] if z2 is not None and i < len(z2["yaw"]) else y_
                draw_skel(img, ak, ADULT, arms_only=True, hands=True, thick=5)
                head_arrow(img, ck, yy, p_)
                gz2.draw(img, i, "child", (0, 230, 0))
            elif k == "D03":
                draw_skel(img, c_k, CHILD, arms_only=True, hands=True, thick=5)
                objs.draw(img, t, hand=False, scene=True)
                gz.draw(img, i, "child", (0, 230, 0))
            elif k == "D05":
                draw_skel(img, c_k, CHILD, arms_only=True, hands=True, thick=5)
                objs.draw(img, t, hand=True, scene=False)
                gz.draw(img, i, "child", (0, 230, 0)); gz.draw(img, i, "adult", (60, 60, 255))
            elif k == "D08":
                draw_skel(img, a_k, ADULT, arms_only=True, hands=True, thick=5)
                draw_skel(img, c_k, CHILD, arms_only=True, hands=True, thick=4)
                objs.draw(img, t, hand=True, scene=False)
                gz.draw(img, i, "child", (0, 230, 0))
            elif k == "D06":
                ak = z6["adult"][i] if z6 is not None and i < len(z6["adult"]) else a_k
                ck = z6["child"][i] if z6 is not None and i < len(z6["child"]) else c_k
                draw_skel(img, ak, ADULT, arms_only=True, hands=True, thick=4)
                draw_skel(img, ck, CHILD, arms_only=True, hands=True, thick=4)
                for who, kk, col in (("adult", ak, (60, 60, 255)), ("child", ck, (0, 230, 0))):
                    g = float(eg[who][i]) if eg is not None and i < len(eg[who]) else np.nan
                    r = hand_gap_line(img, kk, g, col)
                    if r is not None and np.isfinite(g):
                        labels.append(((int(r[0][0]) + 12, int(r[0][1]) - 30), f"el aralığı {g:.2f}",
                                       (255, 120, 120) if who == "adult" else (120, 255, 120)))
            elif k == "D07":
                head_arrow(img, c_k, y_, p_)
                for who, kk, col in (("adult", a_k, (255, 140, 140)), ("child", c_k, (140, 255, 140))):
                    fc = face_center(kk)
                    if fc is not None and sm is not None and i < len(sm[who]) and np.isfinite(sm[who][i]):
                        labels.append(((int(fc[0]) - 60, int(fc[1]) - 90), f"gülümseme {float(sm[who][i]):.2f}", col))
            elif k == "D09":
                draw_skel(img, c_k, CHILD, arms_only=True, hands=True, thick=4)
                draw_skel(img, a_k, ADULT, arms_only=True, hands=True, thick=3)
                if box9:
                    cv2.rectangle(img, P(box9[:2]), P(box9[2:]), (0, 140, 255), 3)
                    nb = series_at(blok9, t)
                    if nb is not None:
                        labels.append(((int(box9[0]), int(box9[1]) - 34), f"kutu dışındaki blok: {nb}", (255, 200, 80)))
            elif k == "D10":
                draw_skel(img, c_k, CHILD, arms_only=True, hands=True, thick=4)
                if box10:
                    cv2.rectangle(img, P(box10[:2]), P(box10[2:]), (200, 200, 200), 3)
                    a10 = series_at(iz10, t)
                    if a10 is not None:
                        labels.append(((int(box10[0]), int(box10[1]) - 34), f"iz alanı: {a10:.3f}", (230, 230, 230)))
            g = gz2 if (k == "D02" and gz2.z is not None) else gz      # bakış okları her kartta: çocuk yeşil, anne kırmızı
            g.draw(img, i, "child", (0, 230, 0)); g.draw(img, i, "adult", (60, 60, 255))
            act = active_labels(ev, [k], t)
            if k in res:
                act = [(k, f"SONUÇ: {res[k]}")] + act
            writers[k].frame(txt.panel(img, TITLES[k], t, act, [(k, ev[k])], s0, s1, labels))
        i += 1
        if i % 300 == 0:
            print(f"{i}/{n} kare", flush=True)
    cap.release()
    for w in writers.values():
        w.close()
    print("yazıldı:", sorted(os.listdir(args.out_dir)))


if __name__ == "__main__":
    main()
