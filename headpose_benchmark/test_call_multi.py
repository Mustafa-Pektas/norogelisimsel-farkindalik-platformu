"""common/call_multi: çoklu seslenme + perde kapısı (eskiden yerel research/d01/test_automatic_call.py içindeydi)."""
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as N
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common.call_multi import evaluate_words_multi, detect_calls  # noqa: E402
from automatic_call import evaluate_words  # noqa: E402  (uzak pilot sürümü)


def segment(words):
    return N(words=words, no_speech_prob=.01, avg_logprob=-.2)


def word(name="Deniz!", a=.4, b=1.1, p=.95):
    return N(word=name, start=a, end=b, probability=p)


class CallMultiTests(unittest.TestCase):
    def test_multi_call_each_match_is_a_trial(self):
        segs = [segment([word("Deniz!", a=1.0, b=1.4), word("Deniz.", a=7.0, b=7.5, p=.70), word("Deniz", a=12.0, b=12.4)])]
        r = evaluate_words_multi(segs, 20)
        self.assertEqual((r["status"], r["matchCount"], r["acceptedCount"]), ("accepted", 3, 2))
        self.assertEqual([c["status"] for c in r["calls"]], ["accepted", "low_confidence", "accepted"])
        self.assertEqual((r["startS"], r["endS"]), (1.0, 1.4))
        self.assertIsNone(r["calls"][1]["startS"])          # kapıdan geçmeyen çağrıya zaman verilmez
        self.assertEqual(evaluate_words(segs, 20)["status"], "ambiguous")  # pilot (tek çağrı) davranışı değişmedi
        self.assertEqual(evaluate_words_multi([segment([word(p=.5)])], 7)["status"], "low_confidence")
        self.assertEqual(evaluate_words_multi([], 7)["status"], "not_found")

    def test_multi_voiced_gate_replaces_no_speech(self):
        quiet = N(words=[word("Deniz?", a=2.0, b=2.6, p=.97)], no_speech_prob=.87, avg_logprob=-.26)
        self.assertEqual(evaluate_words_multi([quiet], 10)["status"], "low_confidence")
        r = evaluate_words_multi([quiet], 10, voiced_check=lambda a, b: True)
        self.assertEqual((r["status"], r["startS"], r["calls"][0]["gate"]), ("accepted", 2.0, "perde"))
        self.assertEqual(evaluate_words_multi([quiet], 10, voiced_check=lambda a, b: False)["status"], "low_confidence")
        low = N(words=[word("Deniz", a=2.0, b=2.6, p=.71)], no_speech_prob=.1, avg_logprob=-.2)
        self.assertEqual(evaluate_words_multi([low], 10, voiced_check=lambda a, b: True)["status"], "low_confidence")

    def test_name_is_parameter(self):
        segs = [segment([word("Elif", a=1.0, b=1.4), word("Deniz", a=3.0, b=3.4)])]
        self.assertEqual(evaluate_words_multi(segs, 7, name="Elif")["startS"], 1.0)
        self.assertEqual(evaluate_words_multi(segs, 7, name="İpek")["status"], "not_found")
        for bad in ("", "  ", None):
            with self.assertRaises(ValueError):
                evaluate_words_multi(segs, 7, name=bad)

    def test_cuda_env_requests_float16_cuda_while_default_stays_cpu_int8(self):
        with TemporaryDirectory() as root:
            path = Path(root)
            for f in ("model.bin", "config.json", "tokenizer.json"):
                (path / f).touch()
            seen = []

            def factory(model_path, **kwargs):
                seen.append(kwargs)
                return N(transcribe=lambda *a, **k: (iter([segment([word()])]), None))
            with patch.dict("os.environ", {}, clear=False):
                os.environ.pop("PILOT_D01_DEVICE", None)
                os.environ.pop("PILOT_D01_AUDIO_DEVICE", None)
                r_cpu = detect_calls("video", path, 7, model_factory=factory)
            self.assertEqual((seen[-1]["device"], seen[-1]["compute_type"]), ("cpu", "int8"))
            self.assertEqual(r_cpu["status"], "accepted")
            with patch.dict("os.environ", {"PILOT_D01_DEVICE": "cuda"}, clear=False), \
                    patch("common.call_multi.preload_cuda_dlls"):
                r_gpu = detect_calls("video", path, 7, model_factory=factory)
            self.assertEqual((seen[-1]["device"], seen[-1]["compute_type"]), ("cuda", "float16"))
            self.assertEqual(r_gpu["timings"]["device"], "cuda")

    def test_missing_model_is_unavailable(self):
        self.assertEqual(detect_calls("video", None, 7)["status"], "unavailable")


if __name__ == "__main__":
    unittest.main()
