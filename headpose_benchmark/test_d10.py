"""common/d10.py birim testleri (sentetik görüntü; model gerekmez). Çalıştırma: python -m unittest test_d10"""
import unittest

import cv2
import numpy as np

from common import d10


def paper_img():
    im = np.full((200, 300, 3), (90, 120, 160), np.uint8)   # masa (kahverengi)
    im[20:180, 30:270] = (245, 245, 245)                     # kâğıt
    return im


class InkTests(unittest.TestCase):
    def test_stroke_is_ink_shadow_and_occlusion_are_not(self):
        tr = d10.InkTracker()
        none = np.zeros((200, 300), bool)
        im = paper_img()
        tr.update(0.0, im, none)
        # 1) el kâğıdın üstünde (örtülü) + elin gölgesi: gölge örtü maskesinin dışında ama geçici
        occ = none.copy(); occ[60:120, 100:160] = True
        shadow = im.copy(); shadow[60:130, 90:175] = (200, 200, 200)
        tr.update(0.25, shadow, occ)
        # 2) el kalkar, gölge gider; bu arada örtülü alanda çizgi çizilmiş
        drawn = im.copy(); cv2.line(drawn, (100, 90), (160, 90), (40, 40, 200), 4)
        tr.update(0.5, drawn, none)
        f1 = tr.update(0.75, drawn, none)
        self.assertGreater(f1, d10.MIN_INK_FRAC)                 # kalıcı iz
        self.assertLess(f1, 0.02)                                # gölge iz sayılmadı (yalnız ince çizgi)
        # 3) yalnız gölge düşen yeni bir sahne: iz artmamalı
        tr2 = d10.InkTracker(); tr2.update(0.0, im, none)
        tr2.update(0.25, shadow, none); f = tr2.update(0.5, im, none); f = tr2.update(0.75, im, none)
        self.assertEqual(f, 0.0)

    def test_crayon_jitter_and_edge_are_not_ink(self):
        """Kâğıttaki kalem birkaç piksel kıpırdasa ya da görüntü hafif kaysa da iz oluşmaz; ince çizgi yine iz."""
        none = np.zeros((200, 300), bool)
        im = paper_img(); cv2.rectangle(im, (120, 90), (200, 112), (40, 40, 200), -1)       # kalın kalem
        tr = d10.InkTracker(); tr.update(0.0, im, none)
        moved = paper_img(); cv2.rectangle(moved, (126, 94), (206, 116), (40, 40, 200), -1)
        for t in (0.25, 0.5, 0.75):
            f = tr.update(t, moved, none)
        self.assertLess(f, d10.MIN_INK_FRAC)
        shifted = np.roll(moved, 2, axis=0)                                                 # hafif kayma (kenar)
        for t in (1.0, 1.25):
            f = tr.update(t, shifted, none)
        f = tr.update(1.5, moved, none); f = tr.update(1.75, moved, none)
        self.assertLess(f, d10.MIN_INK_FRAC)
        drawn = moved.copy(); cv2.line(drawn, (60, 150), (140, 150), (40, 40, 200), 3)      # ince karalama
        tr.update(2.0, drawn, none); f = tr.update(2.25, drawn, none)
        self.assertGreater(f, d10.MIN_INK_FRAC)

    def test_paper_check_and_dark_frame(self):
        self.assertTrue(d10.is_paper(paper_img()[20:180, 30:270])[0])
        wood = np.full((100, 150, 3), (110, 160, 205), np.uint8)              # açık ahşap (BGR)
        self.assertFalse(d10.is_paper(wood)[0])
        tr = d10.InkTracker()
        self.assertIsNone(tr.update(0.0, np.zeros((200, 300, 3), np.uint8), np.zeros((200, 300), bool)))
        self.assertIsNone(tr.ref)                                             # siyah kare referans olmadı
        self.assertEqual(tr.update(0.25, paper_img(), np.zeros((200, 300), bool)), 0.0)

    def test_occluder_mask_and_hand_over(self):
        k = np.full((133, 2), np.nan)
        k[6], k[8], k[10] = [50, 20], [80, 60], [120, 90]
        k[112:133] = np.array([125, 95]) + np.random.RandomState(1).uniform(-8, 8, (21, 2))
        m = d10.occluder_mask((200, 300), [k], 40)
        self.assertTrue(m[90, 120]); self.assertFalse(m[190, 290])
        self.assertTrue(d10.hand_over_paper(k, [100, 80, 200, 150]))
        self.assertFalse(d10.hand_over_paper(k, [200, 150, 290, 190]))


class D10Tests(unittest.TestCase):
    def hist(self, rise_at=3.0):
        return [(t / 4, 0.0 if t / 4 < rise_at else min(0.05, 0.01 * (t / 4 - rise_at + 0.25))) for t in range(40)]

    def test_child_marks_vs_adult_model_and_hand_holding(self):
        ts = [t / 4 for t in range(40)]
        child_on = {t: t >= 2.5 for t in ts}
        none = {t: False for t in ts}
        r = d10.evaluate_d10(self.hist(), child_on, none)
        self.assertEqual((r["gecerlilik"], r["karalama"]), ("gecerli", "iz_olusturdu"))
        self.assertAlmostEqual(r["ilk_iz_s"], 3.0, delta=0.3)
        r = d10.evaluate_d10(self.hist(), none, child_on)               # iz yetişkinin eli kâğıttayken
        self.assertEqual((r["gecerlilik"], r["karalama"]), ("gecersiz", "iz_yok"))
        r = d10.evaluate_d10(self.hist(), child_on, none, contact_times=[(2.5, 6.0)])
        self.assertEqual(r["gecerlilik"], "gecersiz")
        r = d10.evaluate_d10([(t, 0.0) for t in ts], child_on, none, mouthing=[(4.0, 5.0)])
        self.assertEqual((r["karalama"], len(r["agza_goturme"])), ("iz_yok", 1))
        self.assertEqual(d10.evaluate_d10(self.hist(), child_on, none, initial_marks=True)["gecerlilik"], "gecersiz")


if __name__ == "__main__":
    unittest.main()
