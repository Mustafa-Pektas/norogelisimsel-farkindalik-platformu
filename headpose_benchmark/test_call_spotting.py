"""common/call_spotting.py birim testleri (sentetik ses, sahte whisper). Çalıştırma: python -m unittest test_call_spotting"""
import sys, os, unittest

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "research", "d01"))
from automatic_call import normalize  # noqa: E402
from common import call_spotting as cs  # noqa: E402

SR = 16000


def audio():
    rng = np.random.RandomState(0)
    x = rng.normal(0, 0.001, 9 * SR).astype(np.float32)          # oda gürültüsü
    t = np.arange(int(0.6 * SR)) / SR
    voice = 0.2 * (np.sin(2 * np.pi * 220 * t) + 0.5 * np.sin(2 * np.pi * 440 * t))  # perdeli "konuşma"
    x[int(2.0 * SR): int(2.6 * SR)] += voice
    x[int(6.0 * SR): int(6.6 * SR)] += voice
    x[int(4.0 * SR): int(4.08 * SR)] += rng.normal(0, 0.3, int(0.08 * SR))   # perdesiz tıkırtı (blok sesi)
    return x


class SpotTests(unittest.TestCase):
    def test_candidates_are_voiced_only(self):
        segs = cs.voiced_segments(audio())
        self.assertEqual(len(segs), 2)
        self.assertAlmostEqual(segs[0]["start_s"], 2.0, delta=0.05)
        self.assertAlmostEqual(segs[1]["start_s"], 6.0, delta=0.05)

    def test_verification_and_gate(self):
        x = audio()
        seen = []

        def fake(clip):                      # 1. adayda "Deniz!" (0,95), 2. adayda "Deniz." (0,70)
            seen.append(len(clip) / SR)
            p = 0.95 if len(seen) == 1 else 0.70
            return [(" Deniz!", 0.30, 0.85, p, -0.3)]
        r = cs.spot_calls(x, "Deniz", fake, normalize)
        self.assertEqual((r["status"], r["acceptedCount"], len(r["reddedilen"]), r["aday_sayisi"]), ("accepted", 1, 1, 2))
        self.assertAlmostEqual(r["calls"][0]["startS"], 2.0, delta=0.06)   # perdeli başlangıç
        self.assertTrue(all(s < 1.5 for s in seen))                        # whisper yalnız kısa kliplerle çağrıldı
        r = cs.spot_calls(x, "Elif", fake, normalize)
        self.assertEqual((r["status"], r["acceptedCount"]), ("not_found", 0))


if __name__ == "__main__":
    unittest.main()
