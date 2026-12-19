"""common/d06.py birim testleri (sentetik iskelet; model gerekmez). Çalıştırma: python -m unittest test_d06"""
import unittest

import numpy as np

from common import d06


def person(gap, raise_torso=1.2, cx=400.0):
    """Gövde boyu 100 px; eller kalçanın `raise_torso` gövde boyu üstünde, aralık = gap × ölçek (ölçek = 100 px)."""
    k = np.full((133, 2), np.nan)
    k[d06.L_SH], k[d06.R_SH] = [cx - 50, 200], [cx + 50, 200]
    k[d06.L_HIP], k[d06.R_HIP] = [cx - 40, 300], [cx + 40, 300]
    y = 300 - raise_torso * 100
    k[d06.L_WR], k[d06.R_WR] = [cx - gap * 50, y], [cx + gap * 50, y]
    return k


def series(fps, claps_at, n, raise_torso=1.2):
    g = []
    for i in range(n):
        t = i / fps
        closed = any(abs(t - c) < 0.06 for c in claps_at)
        g.append(d06.hand_gap(person(0.1 if closed else 1.0, raise_torso)))
    return g


class D06Tests(unittest.TestCase):
    def test_hand_gap_needs_raised_hands_in_front(self):
        # el noktası yoksa birim 0,5 × gövde ölçeği (= 50 px): 100 px aralık → 2,0 el boyu
        self.assertAlmostEqual(d06.hand_gap(person(1.0)), 2.0, places=2)
        self.assertTrue(np.isnan(d06.hand_gap(person(1.0, raise_torso=0.5))))   # masa/kucak hizası
        k = person(0.2); k[d06.L_WR] += [300, 0]; k[d06.R_WR] += [300, 0]        # gövdeden uzakta (nesne uzatma)
        self.assertTrue(np.isnan(d06.hand_gap(k)))
        self.assertTrue(np.isnan(d06.hand_gap(None)))

    def test_hand_units_and_reach(self):
        """El noktaları varsa aralık el boyu cinsinden; kol boyundan uzağa uzatılan eller (nesne verme) çırpma değil."""
        k = person(0.4)
        k[7], k[8] = [355, 190], [445, 190]                        # dirsekler → kol boyu ≈ 100 px
        for base, wr in ((91, d06.L_WR), (112, d06.R_WR)):          # 20 px'lik eller
            k[base:base + 21] = k[wr] + np.random.RandomState(base).uniform(-10, 10, (21, 2))
        g = d06.hand_gap(k)
        self.assertTrue(1.0 < g < 3.0)                               # ~40 px / ~20 px
        k2 = k.copy()
        k2[91:133] += [0, -150]; k2[[d06.L_WR, d06.R_WR]] += [0, -150]   # eller omuzdan > kol boyu uzakta
        self.assertTrue(np.isnan(d06.hand_gap(k2)))

    def test_model_then_imitation(self):
        fps, n = 24, 24 * 8
        r = d06.evaluate_d06(series(fps, [1.0, 1.5], n), series(fps, [3.0, 3.5], n), fps)
        self.assertEqual((r["gecerlilik"], r["taklit"]), ("gecerli", "el_cirpti"))
        self.assertEqual(r["model_sunumu"]["cirpma_sayisi"], 2)
        self.assertAlmostEqual(r["sunum_sonrasi_gecikme_s"], 1.5, delta=0.1)

    def test_no_model_no_imitation_and_child_first(self):
        fps, n = 24, 24 * 8
        self.assertEqual(d06.evaluate_d06(series(fps, [], n), series(fps, [3.0], n), fps)["gecerlilik"], "model_yok")
        self.assertEqual(d06.evaluate_d06(series(fps, [1.0, 1.5], n), series(fps, [], n), fps)["taklit"], "taklit_yok")
        # sunumdan önce art arda çırpma → geçersiz; tek sahte birleşme (nesne tutarken) geçersiz kılmaz
        self.assertEqual(d06.evaluate_d06(series(fps, [2.0, 2.5], n), series(fps, [0.3, 0.8, 4.0], n), fps)["gecerlilik"], "gecersiz")
        self.assertEqual(d06.evaluate_d06(series(fps, [2.0, 2.5], n), series(fps, [0.5, 4.0], n), fps)["gecerlilik"], "gecerli")
        # masa hizasında el birleştirme (blok oyunu) çırpma sayılmaz
        self.assertEqual(d06.evaluate_d06(series(fps, [1.0, 1.5], n), series(fps, [3.0, 3.5], n, raise_torso=0.5), fps)["taklit"],
                         "taklit_yok")


    def test_two_trials_silent_then_verbal(self):
        # 1. deneme sessiz model (1,0–1,5 sn), taklit yok; 2. deneme "Alkış" (5,8 sn) + model (6,0–6,5 sn), çocuk 8,0 sn'de çırpar
        fps, n = 24, 24 * 12
        r = d06.evaluate_d06_trials(series(fps, [1.0, 1.5, 6.0, 6.5], n), series(fps, [8.0, 8.5], n), fps, verbal_times=[5.8])
        self.assertEqual(r["deneme_sayisi"], 2)
        t1, t2 = r["denemeler"]
        self.assertEqual((t1["kosul"], t1["taklit"]), ("sessiz_model", "taklit_yok"))
        self.assertAlmostEqual(t1["pencere_s"][1], 6.0, delta=0.1)        # pencere 2. sunumla kesilir
        self.assertEqual((t2["kosul"], t2["taklit"], t2["gecerlilik"]), ("sozel_destekli", "el_cirpti", "gecerli"))
        self.assertAlmostEqual(t2["gecikme_s"], 1.5, delta=0.1)
        self.assertEqual(r["taklit_edilen_deneme"], 1)


if __name__ == "__main__":
    unittest.main()
