"""Adım 1 ve Adım 2 (otonom kişi/çocuk takibi, ASR uyaran tarama ve kart değerlendiricileri) birim testleri."""

from types import SimpleNamespace
import unittest

import numpy as np

from research.analysis.audio_events import (
    SpeechStimulus,
    WordToken,
    classify_speech_stimuli,
    filter_whisper_segments,
    normalize_tr,
)
from research.analysis.evaluators import (
    STATUS_NOT_ASSESSABLE,
    STATUS_NOT_OBSERVED,
    STATUS_OBSERVED,
    STATUS_UNCERTAIN,
    detect_white_paper_roi,
    evaluate_d01,
    evaluate_d02,
    evaluate_d07,
)
from research.analysis.person_tracker import (
    FaceObservation,
    PersonTrack,
    SceneTrackingResult,
    assign_roles,
    deduplicate_observations,
)
from research.analysis.video_validator import (
    check_observation_relevance,
    check_post_analysis_relevance,
)


def _rot_y(deg: float) -> list[list[float]]:
    rad = np.radians(deg)
    c, s = float(np.cos(rad)), float(np.sin(rad))
    return [[c, 0.0, s], [0.0, 1.0, 0.0], [-s, 0.0, c]]


class TestPersonTrackerRoles(unittest.TestCase):
    def test_three_person_scene_identifies_child_regardless_of_left_right(self):
        # Elif benzeri 3 kişili sahne: anneanne solda (yukarıda), Elif ortada (aşağıda), teyze sağda (yukarıda)
        anchors = [
            (0.20, 0.17, 0.28, 0.30),  # adult left, cy=0.235
            (0.47, 0.35, 0.53, 0.46),  # child center, cy=0.405
            (0.76, 0.13, 0.84, 0.27),  # adult right, cy=0.200
        ]
        status, _, child_idx, adults = assign_roles(anchors)
        self.assertEqual(status, "ok")
        self.assertEqual(child_idx, 1)
        self.assertEqual(adults, [0, 2])

    def test_two_person_scene_adult_left_child_right(self):
        # Mert benzeri: baba solda (yukarıda), çocuk sağda (aşağıda) — eski sağ/sol kuralı bunu bozuyordu!
        anchors = [
            (0.22, 0.14, 0.30, 0.28),  # adult left, cy=0.21
            (0.51, 0.29, 0.57, 0.40),  # child right, cy=0.345
        ]
        status, _, child_idx, adults = assign_roles(anchors)
        self.assertEqual(status, "ok")
        self.assertEqual(child_idx, 1)
        self.assertEqual(adults, [0])

    def test_ambiguous_same_height_same_size_abstains(self):
        anchors = [
            (0.20, 0.30, 0.28, 0.42),
            (0.65, 0.31, 0.73, 0.43),
        ]
        status, _, child_idx, _ = assign_roles(anchors)
        self.assertEqual(status, "ambiguous_roles")
        self.assertIsNone(child_idx)

    def test_deduplicate_overlapping_grid_faces(self):
        f1 = FaceObservation(0, 0.0, (0.47, 0.35, 0.53, 0.46), 48.0, rotation_matrix=_rot_y(0))
        f2 = FaceObservation(0, 0.0, (0.475, 0.355, 0.535, 0.465), 46.0)
        kept = deduplicate_observations([f1, f2])
        self.assertEqual(len(kept), 1)
        self.assertIsNotNone(kept[0].rotation_matrix)


class TestAudioEvents(unittest.TestCase):
    def test_hallucination_filter_drops_silence_and_keeps_real_turkish_calls(self):
        segs = [
            SimpleNamespace(
                no_speech_prob=0.02,
                avg_logprob=-0.45,
                words=[SimpleNamespace(word=" Mert.", start=3.0, end=3.45, probability=0.94)],
            ),
            SimpleNamespace(
                no_speech_prob=0.82,  # silence hallucination
                avg_logprob=-0.60,
                words=[SimpleNamespace(word=" Abone", start=88.0, end=88.5, probability=0.91)],
            ),
            SimpleNamespace(
                no_speech_prob=0.10,
                avg_logprob=-1.80,  # low logprob hallucination
                words=[SimpleNamespace(word=" kek", start=89.0, end=89.2, probability=0.85)],
            ),
        ]
        tokens = filter_whisper_segments(segs, duration_s=90.0)
        self.assertEqual([t.norm for t in tokens], ["mert"])

    def test_autonomous_stimulus_classification_mert_scenario(self):
        tokens = [
            WordToken("Mert.", "mert", 3.0, 3.4, 0.94),
            WordToken("Bak.", "bak", 31.0, 31.3, 0.92),
            WordToken("Arabayı", "arabayı", 69.0, 69.5, 0.95),
            WordToken("bana", "bana", 69.6, 69.8, 0.96),
            WordToken("ver.", "ver", 69.9, 70.2, 0.95),
        ]
        stimuli = classify_speech_stimuli(tokens)
        self.assertEqual([s.card_id for s in stimuli], ["D01", "D02", "D08"])
        self.assertAlmostEqual(stimuli[0].start_s, 3.0)
        self.assertAlmostEqual(stimuli[2].start_s, 69.0)


class TestEvaluators(unittest.TestCase):
    def _make_tracking(self, child_obs, adult_obs=None, duration_s=20.0, sample_fps=4.0):
        child = PersonTrack("child", "child", (0.45, 0.35, 0.55, 0.48), child_obs, int(duration_s * sample_fps))
        adults = []
        if adult_obs is not None:
            adults.append(PersonTrack("adult_1", "adult", (0.20, 0.15, 0.30, 0.28), adult_obs, int(duration_s * sample_fps)))
        return SceneTrackingResult(
            status="ok",
            role_reason="test",
            video_width=854,
            video_height=480,
            fps=24.0,
            duration_s=duration_s,
            sample_fps=sample_fps,
            sampled_frame_count=int(duration_s * sample_fps),
            child_track=child,
            adult_tracks=adults,
            all_tracks=[child] + adults,
        )

    def test_d01_observed_with_sustained_head_turn(self):
        obs = []
        for i in range(40):
            t = i * 0.25
            yaw = 0.0 if t < 4.0 else 28.0 if t < 6.5 else 5.0
            obs.append(FaceObservation(i * 6, t, (0.45, 0.35, 0.55, 0.48), 50.0, yaw_deg=yaw, rotation_matrix=_rot_y(yaw)))
        tracking = self._make_tracking(obs, duration_s=15.0)
        stimuli = [SpeechStimulus("D01", 3.0, 3.4, "Mert", 0.94)]
        finding = evaluate_d01(tracking, stimuli)
        self.assertIsNotNone(finding)
        self.assertEqual(finding.status, STATUS_OBSERVED)
        self.assertAlmostEqual(finding.latency_s, 1.0, places=1)

    def test_d01_abstains_when_child_face_visibility_is_low(self):
        obs = [FaceObservation(0, 3.5, (0.45, 0.35, 0.55, 0.48), 48.0, yaw_deg=0.0, rotation_matrix=_rot_y(0.0))]
        tracking = self._make_tracking(obs, duration_s=15.0)
        stimuli = [SpeechStimulus("D01", 3.0, 3.4, "Mert", 0.94)]
        finding = evaluate_d01(tracking, stimuli)
        self.assertEqual(finding.status, STATUS_NOT_ASSESSABLE)

    def test_d07_reciprocal_smile_observed_and_soft_smile_uncertain(self):
        adult_obs = []
        child_obs_yes = []
        child_obs_soft = []
        for i in range(48):
            t = i * 0.25
            a_smile = 0.72 if 5.0 <= t <= 6.5 else 0.12
            c_yes = 0.52 if 5.75 <= t <= 7.5 else 0.10
            c_soft = 0.26 if 5.75 <= t <= 7.0 else 0.10
            adult_obs.append(FaceObservation(i * 6, t, (0.2, 0.15, 0.3, 0.28), 52.0, smile_score=a_smile))
            child_obs_yes.append(FaceObservation(i * 6, t, (0.45, 0.35, 0.55, 0.48), 48.0, smile_score=c_yes))
            child_obs_soft.append(FaceObservation(i * 6, t, (0.45, 0.35, 0.55, 0.48), 48.0, smile_score=c_soft))

        f_yes = evaluate_d07(self._make_tracking(child_obs_yes, adult_obs, duration_s=12.0))
        f_soft = evaluate_d07(self._make_tracking(child_obs_soft, adult_obs, duration_s=12.0))
        self.assertEqual(f_yes.status, STATUS_OBSERVED)
        self.assertEqual(f_soft.status, STATUS_UNCERTAIN)

    def test_d10_white_paper_roi_excludes_dark_background(self):
        frame = np.full((480, 854, 3), 60, dtype=np.uint8)
        frame[280:380, 340:500] = (235, 235, 235)  # white paper on lower half
        box = detect_white_paper_roi(frame)
        self.assertIsNotNone(box)
        x, y, bw, bh = box
        self.assertGreater(x, 340)
        self.assertGreater(y, 280)
        self.assertLess(x + bw, 500)


class TestChildPresenceValidation(unittest.TestCase):
    def _track(self, pid, role, bbox, width_px, n=20, total=25):
        obs = [FaceObservation(i, i * 0.25, bbox, width_px) for i in range(n)]
        return PersonTrack(pid, role, bbox, obs, total)

    def test_two_adults_same_height_rejected_as_no_child_detected(self):
        t1 = self._track("person_1", "unknown", (0.20, 0.22, 0.28, 0.34), 65.0)
        t2 = self._track("person_2", "unknown", (0.65, 0.23, 0.73, 0.35), 64.0)
        scene = SceneTrackingResult("ambiguous_roles", "same height", 854, 480, 24.0, 10.0, 4.0, 25, None, [], [t1, t2])
        rep = check_observation_relevance(scene)
        self.assertFalse(rep.valid)
        self.assertEqual(rep.code, "no_child_detected")

    def test_single_adult_portrait_or_upper_frame_rejected(self):
        # Yakın çekim yetişkin portresi (yüz 240px / 854 = 0.28)
        t_big = self._track("child", "child", (0.36, 0.20, 0.64, 0.56), 240.0)
        scene_big = SceneTrackingResult("single_person_assumed_child", "1 face", 854, 480, 24.0, 10.0, 4.0, 25, t_big, [], [t_big])
        rep_big = check_observation_relevance(scene_big)
        self.assertFalse(rep_big.valid)
        self.assertEqual(rep_big.code, "no_child_detected")

        # Üst bantta tek yetişkin (cy = 0.19)
        t_high = self._track("child", "child", (0.45, 0.13, 0.53, 0.25), 65.0)
        scene_high = SceneTrackingResult("single_person_assumed_child", "1 face", 854, 480, 24.0, 10.0, 4.0, 25, t_high, [], [t_high])
        rep_high = check_observation_relevance(scene_high)
        self.assertFalse(rep_high.valid)
        self.assertEqual(rep_high.code, "no_child_detected")

    def test_single_person_with_zero_stimuli_and_zero_findings_rejected_post_analysis(self):
        t = self._track("child", "child", (0.45, 0.32, 0.52, 0.43), 50.0)
        scene = SceneTrackingResult("single_person_assumed_child", "1 face", 854, 480, 24.0, 20.0, 4.0, 25, t, [], [t])
        rep = check_post_analysis_relevance(scene, [], [])
        self.assertFalse(rep.valid)
        self.assertEqual(rep.code, "no_child_or_interaction_detected")


if __name__ == "__main__":
    unittest.main()
