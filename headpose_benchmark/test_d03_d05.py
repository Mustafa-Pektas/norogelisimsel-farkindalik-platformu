"""common/hands.py, d03.py, d05.py birim testleri (sentetik iskelet; model gerekmez).
Çalıştırma: python -m unittest test_d03_d05"""
import unittest

import numpy as np

from common import d03, d05, hands


def body(cx=300.0):
    k = np.full((133, 2), np.nan)
    k[5], k[6] = [cx - 40, 200], [cx + 40, 200]          # omuzlar
    k[11], k[12] = [cx - 30, 300], [cx + 30, 300]        # kalçalar
    for side, sh, el, wr in (("sol", 5, 7, 9), ("sag", 6, 8, 10)):
        k[el] = k[sh] + [0, 50]; k[wr] = k[sh] + [0, 95]  # kollar aşağıda (dinlenme)
        _hand(k, side, k[wr], np.array([0.0, 1.0]), index_only=False, curled=True)
    return k


def _hand(k, side, wrist, d, index_only, curled=False):
    b = hands.HAND_BASE[side]
    k[b] = wrist
    for f, (mcp, tip) in hands.FINGERS.items():
        k[b + mcp] = wrist + 10 * d
        ext = 10 * (1.1 if curled or (index_only and f != "isaret") else 1.9)
        k[b + tip] = wrist + ext * d
        for j in range(mcp + 1, tip):
            k[b + j] = (k[b + mcp] + k[b + tip]) / 2


def point(k, side="sag", toward=(1.0, -0.3), index_only=True):
    k = k.copy()
    sh = {"sol": 5, "sag": 6}[side]; el = sh + 2; wr = sh + 4
    d = np.array(toward) / np.linalg.norm(toward)
    k[el] = k[sh] + 50 * d; k[wr] = k[sh] + 100 * d
    _hand(k, side, k[wr], d, index_only=index_only)
    return k


class HandTests(unittest.TestCase):
    def test_hand_shape(self):
        self.assertEqual(hands.hand_shape(point(body(), index_only=True), "sag"), "isaret_parmagi")
        self.assertEqual(hands.hand_shape(point(body(), index_only=False), "sag"), "acik_el")
        self.assertEqual(hands.hand_shape(body(), "sag"), "kapali_el")
        self.assertIsNone(hands.hand_shape(None, "sag"))


class D03Tests(unittest.TestCase):
    fps = 10

    def seq(self, frames_on, **kw):
        return np.array([point(body(), **kw) if a <= i < b else body() for i in range(60)
                         for a, b in [frames_on]])

    def test_index_point_toward_target(self):
        child = self.seq((20, 30), index_only=True)
        adult = np.array([body(700.0)] * 60)
        target = [700.0, 50.0]                                 # sağ-yukarı
        r = d03.evaluate_d03(child, adult, self.fps, target_center=target)
        self.assertEqual((r["jest"], r["ilk_jest_s"]), ("isaret_parmagi", 2.0))
        r = d03.evaluate_d03(child, adult, self.fps, target_center=[-400.0, 50.0])   # ters yöndeki hedef
        self.assertEqual(r["jest"], "jest_yok")

    def test_automatic_target_and_reachability(self):
        child = self.seq((20, 30), index_only=True)        # omuz (340,200) → bilek ~(435,170), kol 100 px
        adult = np.array([body(700.0)] * 60)
        far = [(t / 2, [[640.0, 50.0, 700.0, 110.0]]) for t in range(12)]    # doğrultuda, uzakta (raf)
        r = d03.evaluate_d03(child, adult, self.fps, scene=far)
        self.assertEqual(r["jest"], "isaret_parmagi")
        self.assertFalse(r["jestler"][0]["hedef"]["erisilebilir"])
        near = [(t / 2, [[425.0, 150.0, 470.0, 190.0]]) for t in range(12)]  # elin hemen altında
        r = d03.evaluate_d03(child, adult, self.fps, scene=near)
        self.assertEqual((r["jest"], len(r["erisilebilir_nesneye_uzanma"])), ("jest_yok", 1))
        off = [(t / 2, [[100.0, 500.0, 150.0, 550.0]]) for t in range(12)]   # başka yönde
        r = d03.evaluate_d03(child, adult, self.fps, scene=off)
        # Hedef bulunamaması jesti silmez: jest sayılır, hedef "belirsiz" (çocuk oyuncak dışında şey de isteyebilir)
        self.assertEqual((r["jest"], len(r["hedefsiz_uzanma"])), ("isaret_parmagi", 1))
        self.assertEqual((r["jestler"][0]["hedef"], r["jestler"][0]["hedef_durumu"]), (None, "belirsiz"))
        self.assertEqual(self._d03_empty_scene(child, adult)["jestler"][0]["hedef_durumu"], "belirsiz")

    def _d03_empty_scene(self, child, adult):
        return d03.evaluate_d03(child, adult, self.fps, scene=[])   # sahnede hiç nesne bulunamadı

    def test_whole_hand_and_holding_excluded(self):
        child = self.seq((20, 30), index_only=False)
        adult = np.array([body(700.0)] * 60)
        self.assertEqual(d03.evaluate_d03(child, adult, self.fps)["jest"], "tum_el_uzanma")
        hold = {"sag": [(t / 2, True) for t in range(12)], "sol": []}
        r = d03.evaluate_d03(child, adult, self.fps, hold=hold)
        self.assertEqual(r["jest"], "jest_yok"); self.assertEqual(len(r["elde_nesneyle_uzanma"]), 1)


class D05Tests(unittest.TestCase):
    def test_show_vs_give(self):
        fps, n = 10, 80
        child = np.array([point(body(), toward=(1.0, -0.6), index_only=False) if 20 <= i < 30 else body() for i in range(n)])
        adult = np.array([body(700.0)] * n)
        for a in adult:          # yetişkin yüzü (sağ-yukarı) — yön hedefi
            a[23:91] = np.array([700.0, 120.0]) + np.random.RandomState(0).uniform(-15, 15, (68, 2))

        def objects(held_until):
            recs = []
            for i in range(0, n, 5):
                t = i / fps
                h = {}
                for side in ("sol", "sag"):
                    c = hands.hand_center(child[i], side)
                    objs = [dict(label="toy", box=[c[0] - 8, c[1] - 8, c[0] + 8, c[1] + 8], score=0.5)] \
                        if side == "sag" and t <= held_until else []
                    h[side] = dict(center=[float(c[0]), float(c[1])], objects=objs)
                recs.append(dict(t=t, scene=[], hands=h))
            return recs
        r = d05.evaluate_d05(child, adult, fps, objects(held_until=99))
        self.assertEqual((r["gosterme"], r["ilk_gosterme_s"]), ("gosterdi", 2.0))
        # Teslim: yetişkinin eli çocuğun eline değiyor ve sonra çocuk nesneyi tutmuyor
        adult2 = adult.copy()
        for i in range(25, 35):
            for side in ("sol", "sag"):
                b = hands.HAND_BASE[side]
                adult2[i][b:b + 21] = child[25][hands.HAND_BASE["sag"]:hands.HAND_BASE["sag"] + 21]
        r = d05.evaluate_d05(child, adult2, fps, objects(held_until=3.0))
        self.assertEqual(r["olaylar"][0]["tur"], "teslim")
        self.assertEqual(d05.evaluate_d05(child, adult, fps, objects(held_until=-1))["gosterme"], "gostermedi")


if __name__ == "__main__":
    unittest.main()
