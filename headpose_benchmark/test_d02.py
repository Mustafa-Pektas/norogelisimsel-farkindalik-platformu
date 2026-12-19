"""common/d02.py birim testleri (sentetik iskelet; model gerekmez). Çalıştırma: python -m unittest test_d02"""
import unittest

import numpy as np

from common import d02


def skeleton(pointing=False, side=+1):
    """Görüntü koordinatları (y aşağı). Gövde boyu 100 px; işaret kolu yatay ve düz, dinlenen kol bükük ve aşağıda."""
    k = np.full((133, 2), np.nan)
    k[d02.L_SH], k[d02.R_SH] = [300, 200], [400, 200]
    k[d02.L_HIP], k[d02.R_HIP] = [310, 300], [390, 300]
    k[d02.L_EL], k[d02.L_WR], k[d02.L_INDEX_TIP] = [290, 260], [330, 290], [335, 295]
    if pointing:
        k[d02.R_EL], k[d02.R_WR] = [400 + side * 60, 200], [400 + side * 125, 202]
        k[d02.R_INDEX_TIP] = [400 + side * 145, 203]
    else:
        k[d02.R_EL], k[d02.R_WR], k[d02.R_INDEX_TIP] = [410, 260], [380, 290], [375, 295]
    return k


class D02Tests(unittest.TestCase):
    def test_arm_signal_rest_vs_point(self):
        self.assertFalse(d02.arm_signal(skeleton())["pointing"])
        s = d02.arm_signal(skeleton(True, +1))
        self.assertTrue(s["pointing"]); self.assertGreater(s["dir_x"], 0)
        self.assertLess(d02.arm_signal(skeleton(True, -1))["dir_x"], 0)
        self.assertFalse(d02.arm_signal(None)["pointing"])

    def test_profile_pointing_and_forward_reach(self):
        """Yan profilde kısa görünen ama düz ve kalkık kol işarettir; nesne almak için öne-aşağı uzanma değildir."""
        k = skeleton()
        k[d02.L_HIP], k[d02.R_HIP] = [310, 340], [390, 340]          # uzun görünen gövde (yan profil)
        k[d02.R_EL], k[d02.R_WR], k[d02.R_INDEX_TIP] = [445, 205], [490, 210], [505, 211]   # kısa ama düz, kalkık
        self.assertTrue(d02.arm_signal(k)["pointing"])
        k[d02.R_EL], k[d02.R_WR], k[d02.R_INDEX_TIP] = [440, 235], [480, 270], [490, 278]   # öne-aşağı (düşüş ~0,4)
        self.assertFalse(d02.arm_signal(k)["pointing"])

    def test_detect_pointing_trigger_and_invalid_start(self):
        fps = 10
        sig = [d02.arm_signal(skeleton(i >= 12, +1)) for i in range(40)]
        tr = d02.detect_pointing(sig, fps)
        self.assertEqual((tr["status"], tr["trigger_s"], tr["side"]), ("tetik_bulundu", 1.2, "sag"))
        self.assertEqual(d02.detect_pointing([d02.arm_signal(skeleton(True)) for _ in range(5)], fps)["status"],
                         "gecersiz_isaret_videonun_basinda")
        self.assertEqual(d02.detect_pointing([d02.arm_signal(skeleton()) for _ in range(5)], fps)["status"], "tetik_yok")

    def test_response_direction_uses_image_side(self):
        times = [i / 10 for i in range(60)]
        trig = dict(status="tetik_bulundu", trigger_s=1.0, side="sag")
        toward = d02.YAW_SIGN_IMAGE_RIGHT * 40.0
        yaws = [0.0 if t < 2.0 else toward for t in times]
        ev = dict(bakti_s=1.8, durdu_s=2.2)
        r = d02.evaluate_d02_response(trig, yaws, times, ev)
        self.assertEqual((r["yonelim"], r["tepki_gecikmesi_s"]), ("isaret_yonune_dondu", 0.8))
        r = d02.evaluate_d02_response(trig, [-y for y in yaws], times, ev)
        self.assertEqual((r["yonelim"], r["tepki_gecikmesi_s"]), ("ters_yone_dondu", None))
        r = d02.evaluate_d02_response(trig, [0.0] * 60, times, dict(bakti_s=None, durdu_s=None))
        self.assertEqual(r["yonelim"], "donmedi")
        r = d02.evaluate_d02_response(trig, [toward] * 60, times, dict(bakti_s=None, durdu_s=None))
        self.assertEqual(r["gecerlilik"], "gecersiz")  # çocuk zaten o tarafa dönük
        self.assertEqual(d02.evaluate_d02_response(dict(status="tetik_yok", trigger_s=None), yaws, times, ev)["gecerlilik"],
                         "tetik_yok")


if __name__ == "__main__":
    unittest.main()
