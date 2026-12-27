"""estimators/gaze_page.py yardımcıları + d07 üç sınıflı bakış kararı (model gerekmez).
Çalıştırma: python -m unittest test_gaze_page"""
import unittest

import numpy as np

from common import d07
from estimators import gaze_page as gp
from test_d07 import ramp


class GazePageHelperTests(unittest.TestCase):
    def test_head_box_and_looks_at(self):
        k = np.full((133, 2), np.nan)
        k[23:91] = np.array([100.0, 200.0]) + np.random.RandomState(0).uniform(0, 50, (68, 2))  # yüz 100–150 × 200–250
        hb = gp.head_box_from_face(k)
        self.assertLess(hb[1], 200 - 20)                 # alın/saç için yukarı genişledi
        self.assertIsNone(gp.head_box_from_face(None))
        self.assertTrue(gp.looks_at(dict(point=(125, 225), inout=0.9), hb))
        self.assertFalse(gp.looks_at(dict(point=(125, 225), inout=0.2), hb))   # çerçeve dışı
        self.assertFalse(gp.looks_at(dict(point=(400, 400), inout=0.9), hb))
        self.assertIsNone(gp.looks_at(None, hb))

    def test_fill_and_smooth(self):
        s = {0: False, 3: True, 6: True, 9: False, 12: None}
        out = gp.fill_and_smooth(s, 14, 1)
        self.assertEqual(len(out), 14)
        self.assertTrue(out[5]); self.assertFalse(out[0])
        self.assertEqual(gp.fill_and_smooth({}, 3, 1), [None, None, None])


class ThreeTierTests(unittest.TestCase):
    def test_incelenmeli_band(self):
        f, n = 24, 24 * 8
        look = [True if i % 3 == 0 else False for i in range(n)]      # ~%33 bakış → belirsiz bant
        r = d07.evaluate_d07(ramp(f, n, 1.0), ramp(f, n, 2.5), f, looking=look)
        self.assertEqual((r["gecerlilik"], r["uyaranda_bakiyor"]), ("incelenmeli", None))
        self.assertAlmostEqual(r["uyaranda_bakis_orani"], 0.33, delta=0.1)
        r = d07.evaluate_d07(ramp(f, n, 1.0), ramp(f, n, 2.5), f, looking=[True] * n)
        self.assertEqual((r["gecerlilik"], r["uyaranda_bakiyor"]), ("gecerli", True))
        r = d07.evaluate_d07(ramp(f, n, 1.0), ramp(f, n, 2.5), f, looking=[False] * n)
        self.assertEqual((r["gecerlilik"], r["uyaranda_bakiyor"]), ("gecersiz", False))


if __name__ == "__main__":
    unittest.main()
