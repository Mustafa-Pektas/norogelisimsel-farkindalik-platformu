"""common/d08.py birim testleri (sentetik; model gerekmez). Çalıştırma: python -m unittest test_d08"""
import unittest

import numpy as np

from common import d08, hands
from test_d03_d05 import _hand, body


def W(word, s, e, p=0.95):
    return dict(word=word, start=s, end=e, probability=p)


class InstructionTests(unittest.TestCase):
    def test_full_partial_missing_and_unclear(self):
        words = [W(" Bak,", 1.0, 1.3), W(" arabayı", 4.0, 4.5), W(" bana", 4.5, 4.8), W(" ver!", 4.8, 5.1)]
        r = d08.find_instruction(words, "Arabayı bana ver")
        self.assertEqual((r["status"], r["startS"], r["endS"]), ("bulundu", 4.0, 5.1))
        r = d08.find_instruction(words, "Topu bana ver")           # nesne farklı → yalnız fiil
        self.assertEqual(r["status"], "kismi")
        self.assertEqual(d08.find_instruction(words, "otur")["status"], "bulunamadi")
        low = [W(" arabayı", 4.0, 4.5, 0.4), W(" bana", 4.5, 4.8, 0.5), W(" ver", 4.8, 5.1, 0.6)]
        self.assertEqual(d08.find_instruction(low, "arabayı bana ver")["status"], "ses_anlasilmaz")
        with self.assertRaises(ValueError):
            d08.find_instruction(words, " ! ")

    def test_words_far_apart_are_not_one_instruction(self):
        # 'kalemi' 26,7 sn'de, 'bana ver' 40,7 sn'de: tek yönerge sayılmamalı; doğru eşleşme sonraki tam ifadedir
        far = [W(" kalemi", 26.67, 27.1, 0.99), W(" bana", 40.68, 40.9, 1.0), W(" ver.", 40.88, 41.2, 1.0)]
        r = d08.find_instruction(far, "Kalemi bana ver")
        self.assertEqual(r["status"], "kismi")                      # yalnız fiil bulundu
        both = far + [W(" Kalemi", 50.0, 50.4, 0.98), W(" bana", 50.5, 50.7, 1.0), W(" ver", 50.7, 51.0, 1.0)]
        r = d08.find_instruction(both, "Kalemi bana ver")
        self.assertEqual((r["status"], r["startS"]), ("bulundu", 50.0))


class D08Tests(unittest.TestCase):
    fps, n = 10, 120

    def scene(self, extend_from=None):
        child = []
        adult = []
        for i in range(self.n):
            c = body(300.0)
            c[23:91] = np.array([300.0, 150.0])                        # çocuk yüzü (soldaki kişi)
            a = body(700.0)
            if extend_from is not None and i >= extend_from:
                for side in ("sol", "sag"):                            # açık el, çocuğa doğru kayar (sola)
                    b = hands.HAND_BASE[side]
                    _hand(a, side, a[b] - [60.0, 0.0], np.array([-1.0, 0.0]), index_only=False)
            child.append(c); adult.append(a)
        return np.array(child), np.array(adult)

    def run_case(self, extend_from=None, events=None):
        child, adult = self.scene(extend_from)
        instr = dict(status="bulundu", startS=5.0, endS=5.5, asr_olasilik=0.95, bulunan="ver")
        d5 = dict(olaylar=events if events is not None else [dict(baslangic_s=7.0, bitis_s=8.0, tur="teslim")])
        hold = {"sag": [(6.5, True)], "sol": []}
        return d08.evaluate_d08(instr, adult, child, self.fps, d5, hold)

    def test_valid_handover_latency_from_instruction_end(self):
        r = self.run_case()
        self.assertEqual((r["gecerlilik"], r["yanit"], r["gecikme_uzatma_s"], r["gecikme_kavrama_s"]),
                         ("gecerli", "teslim", 1.5, 1.0))

    def test_adult_hand_extension_before_response_invalidates(self):
        r = self.run_case(extend_from=52)                              # yönergeyle birlikte el uzatma
        self.assertEqual(r["gecerlilik"], "gecersiz")
        self.assertEqual(r["jest_destegi"][0]["tur"], "el_uzatma")
        r = self.run_case(extend_from=75)                              # çocuk uzattıktan (7,0) sonra almak için
        self.assertEqual(r["gecerlilik"], "gecerli")

    def test_orientation_to_object(self):
        child, _ = self.scene()
        # Nesne çocuğun sağ-altında; yüz merkezi (300,150). Baş yönü: önce kameraya (yaw 0), 6,0 s'den sonra nesneye.
        scene = [(t / 2, [[420.0, 280.0, 460.0, 320.0]]) for t in range(24)]
        yaw = [0.0 if i < 60 else -45.0 for i in range(self.n)]       # −yaw = görüntüde sağ (S = −1)
        pitch = [0.0 if i < 60 else -45.0 for i in range(self.n)]
        look = d08.looking_at_objects(yaw, pitch, child, scene, self.fps, -1)
        self.assertFalse(look[30]); self.assertTrue(look[70])
        adult_look = [i >= 60 for i in range(self.n)]                  # o sırada yetişkine bakıyorsa nesne sayılmaz
        self.assertFalse(d08.looking_at_objects(yaw, pitch, child, scene, self.fps, -1, adult_look)[70])
        r = self.run_case_with(look)
        self.assertEqual((r["yonelme_s"], r["gecikme_yonelme_s"]), (6.0, 0.5))

    def run_case_with(self, obj_look):
        child, adult = self.scene()
        instr = dict(status="bulundu", startS=5.0, endS=5.5, asr_olasilik=0.95, bulunan="ver")
        return d08.evaluate_d08(instr, adult, child, self.fps, dict(olaylar=[]), {"sag": [], "sol": []}, obj_look=obj_look)

    def test_no_response_and_early_response(self):
        self.assertEqual(self.run_case(events=[])["yanit"], "kavradi_vermedi")
        r = self.run_case(events=[dict(baslangic_s=3.5, bitis_s=6.0, tur="teslim")])
        self.assertEqual(r["gecerlilik"], "gecersiz")


if __name__ == "__main__":
    unittest.main()
