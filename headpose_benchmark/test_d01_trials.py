"""common/d01_trials.py birim testleri (sahte kinematik; model gerekmez). Çalıştırma: python -m unittest test_d01_trials"""
import unittest
from types import SimpleNamespace


def frames(n, fps):
    return [SimpleNamespace(t=i / fps) for i in range(n)]

from common import d01_trials


def fake_eval(turn_starts):
    """Verilen anlarda baş dönüşü başlayan sahte kinematik: çağrıdan sonraki ve pencere içindeki ilk dönüşü döner."""
    def ev(results, fps, calls):
        c0 = calls[0]["start_s"]
        end = results[-1].t + 1 / fps          # dilimlenmiş listede de mutlak zaman
        hits = [t for t in turn_starts if c0 - 0.15 <= t < end]
        if not hits:
            return dict(d01_events=dict(bakti_s=None, durum="bakis_yok"))
        return dict(d01_events=dict(bakti_s=hits[0], durdu_s=hits[0] + 0.5, durum="geri_donus_yok"))
    return ev


class TrialTests(unittest.TestCase):
    fps = 10

    def test_turn_after_second_call_not_credited_to_first(self):
        res = frames(200, self.fps)                                   # 20 sn
        calls = [dict(start_s=2.0, end_s=2.4), dict(start_s=8.0, end_s=8.4)]
        r = d01_trials.evaluate_trials(res, self.fps, calls, evaluate=fake_eval([9.1]), age_band="12-18")
        self.assertEqual([d["yanit"] for d in r["denemeler"]], ["yok", "var"])
        self.assertAlmostEqual(r["denemeler"][1]["tepki_gecikmesi_s"], 1.1)
        self.assertEqual((r["yanit_sayisi"], r["deneme_sayisi"], r["yanit_orani"]), (1, 2, 0.5))
        self.assertEqual(r["protokol_notlari"][-1][:5], "Bazı ")   # 1. pencere 2. çağrıyla kısaldı
        self.assertFalse(any("yanıt varken" in n for n in r["protokol_notlari"]))

    def test_protocol_notes(self):
        res = frames(200, self.fps)
        two = [dict(start_s=2.0, end_s=2.4), dict(start_s=4.0, end_s=4.4)]
        r = d01_trials.evaluate_trials(res, self.fps, two, evaluate=fake_eval([2.8]), age_band="12-18")
        notes = " ".join(r["protokol_notlari"])
        self.assertIn("yanıt varken", notes); self.assertIn("2.0 sn sonra", notes)
        r = d01_trials.evaluate_trials(res, self.fps, two, evaluate=fake_eval([]), age_band="24-36")
        self.assertIn("tek çağrı esastır", r["protokol_notlari"][0])
        one = d01_trials.evaluate_trials(res, self.fps, two[:1], evaluate=fake_eval([3.0]), age_band="24-36")
        self.assertEqual((one["deneme_sayisi"], one["yanit_orani"], one["protokol_notlari"]), (1, 1.0, []))

    def test_sustained_turn_and_direction(self):
        """Titreme (kalıcı değil) ve anneden uzağa dönüş yanıt sayılmaz (2026-11-29, atipik video)."""
        fps = self.fps

        def yaw_frames(change_at, before, after, n=200):
            return [SimpleNamespace(t=i / fps, yaw=(before if i / fps < change_at else after), rotation_matrix=1)
                    for i in range(n)]
        call = [dict(start_s=2.0, end_s=2.4)]
        # yetişkin sağda (+1); görüntüde sağa dönüş yaw'ı azaltır → -50 → -90 yetişkine
        ev = fake_eval([3.0])
        r = d01_trials.evaluate_trials(yaw_frames(3.0, -50, -90), fps, call, evaluate=ev, adult_side=1)
        self.assertEqual((r["denemeler"][0]["yanit"], r["denemeler"][0]["yon"]), ("var", "yetiskine"))
        r = d01_trials.evaluate_trials(yaw_frames(3.0, -50, -45), fps, call, evaluate=ev, adult_side=1)
        self.assertEqual((r["denemeler"][0]["yanit"], r["denemeler"][0]["durum"]), ("yok", "kalici_olmayan_hareket"))
        r = d01_trials.evaluate_trials(yaw_frames(3.0, -75, -50), fps, call, evaluate=ev, adult_side=1)
        self.assertEqual((r["denemeler"][0]["yanit"], r["denemeler"][0]["durum"]), ("yok", "yetiskinden_uzaga"))

    def test_window_capped_at_10s(self):
        w = d01_trials.trial_windows([dict(start_s=1.0, end_s=1.4)], 400, self.fps, 10.0)
        self.assertEqual((w[0]["end_s"], w[0]["kesildi"]), (11.0, False))


if __name__ == "__main__":
    unittest.main()
