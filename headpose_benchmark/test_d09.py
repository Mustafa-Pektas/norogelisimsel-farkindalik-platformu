"""common/d09.py birim testleri (sentetik; model gerekmez). Çalıştırma: python -m unittest test_d09"""
import unittest

from common import d09

BOX = [700, 500, 900, 650]                 # kutu (x1, y1, x2, y2), yükseklik 150
IN_BOX = (800, 540)                         # kutu ağzında el
OUT = (600, 600)                            # kutudan uzak el
LAP_BEHIND = (850, 470)                     # kutunun arkasında oturan yetişkinin kucaktaki eli (2B'de kutunun üstü)


def series(visits, hand, step=0.125, dur=20.0):
    ts = [round(i * step, 3) for i in range(int(dur / step))]
    return ts, [[hand if any(a <= t <= b for a, b in visits) else OUT] for t in ts]


def counts(drops, step=0.5, dur=20.0, start=3):
    ts = [i * step for i in range(int(dur / step))]
    return ts, [start - sum(1 for d in drops if t >= d) for t in ts]


class D09Tests(unittest.TestCase):
    def test_nms_merges_nested_duplicates(self):
        boxes = [[10, 10, 50, 50], [12, 14, 52, 55], [200, 10, 240, 50]]
        self.assertEqual(sorted(d09.nms(boxes, [0.6, 0.4, 0.5])), [0, 2])

    def test_zone_excludes_adult_lap_behind_box(self):
        z = d09.mouth_zone(BOX)
        self.assertTrue(d09.in_zone(IN_BOX, z))
        self.assertFalse(d09.in_zone(LAP_BEHIND, z))

    def test_placement_vs_reach_vs_none(self):
        ht, ch = series([(8.0, 9.0)], IN_BOX)
        _, ah = series([], IN_BOX)
        dt, dc = counts([7.0])            # blok elde (7,0) → dışarıdaki sayı ziyaretten önce düşer
        r = d09.evaluate_d09(BOX, dt, dc, ht, ch, ah)
        self.assertEqual((r["yerlestirme"], r["ilk_yerlestirme_s"], r["gecerlilik"]), ("kutuya_koydu", 8.0, "gecerli"))
        dt, dc = counts([])
        self.assertEqual(d09.evaluate_d09(BOX, dt, dc, ht, ch, ah)["yerlestirme"], "uzandi_birakmadi")
        _, none = series([], IN_BOX)
        self.assertEqual(d09.evaluate_d09(BOX, dt, dc, ht, none, ah)["yerlestirme"], "kutuya_yonelmedi")
        self.assertEqual(d09.evaluate_d09(None, dt, dc, ht, ch, ah)["gecerlilik"], "kutu_yok")

    def test_child_drops_from_above_and_interior_evidence(self):
        """Çocuk bloğu yukarıdan bırakır; sayım değişmese de kutu içi görünüm değişimi yerleştirme sayılır."""
        above = (800, 500 - 0.6 * 150)                              # kenarın 0,6 kutu boyu üstünde
        ht, ch = series([(8.0, 9.0)], above)
        _, ah = series([], IN_BOX)
        dt, dc = counts([])                                         # bitişik bloklar tek görüldüğü için sayım değişmiyor
        r = d09.evaluate_d09(BOX, dt, dc, ht, ch, ah, interior_change=lambda a, b: 11.0)
        self.assertEqual(r["yerlestirme"], "kutuya_koydu")
        r = d09.evaluate_d09(BOX, dt, dc, ht, ch, ah, interior_change=lambda a, b: 3.5)
        self.assertEqual(r["yerlestirme"], "uzandi_birakmadi")
        self.assertFalse(d09.in_zone(above, d09.mouth_zone(BOX)))   # yetişkin bölgesi dar kaldı

    def test_adult_demonstration_invalidates(self):
        ht, ch = series([(12.0, 13.0)], IN_BOX)
        _, ah = series([(5.0, 6.0)], IN_BOX)
        dt, dc = counts([5.5, 11.0])      # önce yetişkin, sonra çocuk birer blok koyuyor
        r = d09.evaluate_d09(BOX, dt, dc, ht, ch, ah)
        self.assertEqual((r["gecerlilik"], r["yerlestirme"]), ("gecersiz", "kutuya_koydu"))


if __name__ == "__main__":
    unittest.main()
