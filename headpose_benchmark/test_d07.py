"""common/d07.py birim testleri (sentetik puanlar; model gerekmez). Çalıştırma: python -m unittest test_d07"""
import unittest

import numpy as np

from common import d07


def ramp(fps, n, on_s=None, level=0.8):
    s = np.full(n, 0.05)
    if on_s is not None:
        i = int(on_s * fps)
        s[i:i + 4] = np.linspace(0.1, level, 4)
        s[i + 4:] = level
    return list(s)


class D07Tests(unittest.TestCase):
    fps, n = 24, 24 * 8

    def test_smile_onsets(self):
        ev = d07.smile_onsets(ramp(self.fps, self.n, 2.0), self.fps)
        self.assertEqual(len(ev), 1)
        self.assertAlmostEqual(ev[0]["onset_s"], 2.0, delta=0.1)
        self.assertEqual(d07.smile_onsets(ramp(self.fps, self.n), self.fps), [])

    def test_response_latency_and_invalid_cases(self):
        f, n = self.fps, self.n
        r = d07.evaluate_d07(ramp(f, n, 1.0), ramp(f, n, 2.5), f)
        self.assertEqual((r["gecerlilik"], r["karsilik"]), ("gecerli", "gulumsedi"))
        self.assertAlmostEqual(r["tepki_gecikmesi_s"], 1.5, delta=0.1)
        self.assertEqual(d07.evaluate_d07(ramp(f, n, 1.0), ramp(f, n), f)["karsilik"], "gulumsemedi")
        self.assertEqual(d07.evaluate_d07(ramp(f, n), ramp(f, n, 2.0), f)["gecerlilik"], "uyaran_yok")
        self.assertEqual(d07.evaluate_d07(ramp(f, n, 3.0), ramp(f, n, 0.5), f)["gecerlilik"], "gecersiz")  # çocuk önceden

    def test_unmeasurable_face_is_not_no_smile(self):
        f, n = self.fps, self.n
        hidden = ramp(f, n)
        hidden[int(1.5 * f):] = [float("nan")] * (n - int(1.5 * f))   # çocuk profile döndü, yüz görünmüyor
        r = d07.evaluate_d07(ramp(f, n, 1.0), hidden, f)
        self.assertEqual(r["karsilik"], "olculemedi")
        # Gülümseme görünmez aralığın hemen ardından ilk kez görülüyor → gecikme üst sınır
        late = ramp(f, n, 3.0)
        late[int(2.0 * f): int(3.0 * f)] = [float("nan")] * f
        r = d07.evaluate_d07(ramp(f, n, 1.0), late, f)
        self.assertEqual((r["karsilik"], r["baslangic_ust_sinir"]), ("gulumsedi", True))
        r = d07.evaluate_d07(ramp(f, n, 1.0), ramp(f, n, 3.0), f)
        self.assertFalse(r["baslangic_ust_sinir"])

    def test_looking_requirement(self):
        f, n = self.fps, self.n
        side = [1] * n
        toward = d07.LOOK_MIN_DEG + 10
        yaw_look = [-toward] * n  # YAW_SIGN_IMAGE_RIGHT = -1 → görüntüde sağa
        look = d07.looking_at_adult(yaw_look, side, -1, [0.0] * n)
        self.assertTrue(all(look))
        self.assertFalse(any(d07.looking_at_adult(yaw_look, side, -1, [-50.0] * n)))  # aşağı (nesneye) bakıyor
        self.assertIsNone(d07.looking_at_adult(yaw_look, side, -1, [160.0] * n)[0])   # açı taklası → bilinmiyor
        # Uyaran penceresinin (±0,25 sn) tamamında bakmıyor, sonra bakmaya başlıyor → geçersiz; ilk bakış 1,5 sn
        r = d07.evaluate_d07(ramp(f, n, 1.0), ramp(f, n, 2.5), f, looking=[False] * 36 + [True] * (n - 36))
        self.assertEqual((r["gecerlilik"], r["uyaranda_bakiyor"]), ("gecersiz", False))
        self.assertAlmostEqual(r["ilk_bakis_s"], 1.5, delta=0.05)
        r = d07.evaluate_d07(ramp(f, n, 1.0), ramp(f, n, 2.5), f, looking=look)
        self.assertEqual((r["gecerlilik"], r["uyaranda_bakiyor"]), ("gecerli", True))

    def test_soft_smile_is_marked_uncertain_instead_of_no_smile(self):
        """Rapor-8 regresyonu: hafif/sınırda gülümseme (0,25–0,45) kesin 'gulumsemedi' yerine 'belirsiz' olmalı."""
        f, n = self.fps, self.n
        r = d07.evaluate_d07(ramp(f, n, 1.0, level=0.8), ramp(f, n, 2.5, level=0.34), f)
        self.assertEqual(r["gecerlilik"], "gecerli")
        self.assertEqual(r["karsilik"], "belirsiz")
        self.assertAlmostEqual(r["cocuk_tepe_gulumseme"], 0.34, delta=0.02)


if __name__ == "__main__":
    unittest.main()
