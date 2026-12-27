"""Adım 1 ve Adım 2 (otonom kişi/çocuk takibi, ASR uyaran tarama ve kart değerlendiricileri) birim testleri."""

from types import SimpleNamespace
import unittest

import numpy as np

from research.analysis.annotated_video import render_annotated_video
from research.analysis.audio_events import (
    SpeechStimulus,
    WordToken,
    classify_speech_stimuli,
    filter_whisper_segments,
    match_speaker_mouth_audio,
    normalize_tr,
    refine_stimuli_onsets,
)
from research.analysis.evaluators import (
    STATUS_NOT_ASSESSABLE,
    STATUS_NOT_OBSERVED,
    STATUS_OBSERVED,
    STATUS_UNCERTAIN,
    _cluster_d09_visits,
    detect_white_paper_roi,
    evaluate_d01,
    evaluate_d02,
    evaluate_d03,
    evaluate_d05,
    evaluate_d06,
    evaluate_d07,
    evaluate_d08,
    evaluate_d09,
    evaluate_d10,
)
from research.analysis.gaze_tracker import GazeTrackResult, child_gaze_at_adult_window, child_gaze_d02_targets
from research.analysis.pose_tracker import PoseTrackResult, mp_pose_to_coco133, observe_pointing_hand
from research.analysis.person_tracker import (
    FaceObservation,
    PersonTrack,
    SceneTrackingResult,
    assign_roles,
    deduplicate_observations,
    prune_spurious_low_coverage_tracks,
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

    def test_prune_spurious_low_coverage_phantom_child_recovers_real_child_and_adult(self):
        # Video 2 gerçek vakası: 0.117 kapsama sahip sahte diz/kitap izi çocuk seçilmişken
        # %97 dede ve %96 gerçek çocuk izleri kurtarılmalı.
        def _mk_obs(bbox, count):
            return [FaceObservation(i, i * 0.25, bbox, 64.0) for i in range(count)]

        phantom = PersonTrack("child", "child", (0.23, 0.59, 0.29, 0.73), _mk_obs((0.23, 0.59, 0.29, 0.73), 42), 360)
        adult = PersonTrack("adult_1", "adult", (0.41, 0.13, 0.49, 0.29), _mk_obs((0.41, 0.13, 0.49, 0.29), 350), 360)
        child = PersonTrack("adult_2", "adult", (0.58, 0.39, 0.66, 0.53), _mk_obs((0.58, 0.39, 0.66, 0.53), 345), 360)

        rebuilt, status, _, child_idx, adult_indices = prune_spurious_low_coverage_tracks(
            [phantom, adult, child], "ok", "initial", 0, [1, 2]
        )
        self.assertEqual(status, "ok")
        self.assertEqual(len(rebuilt), 2)
        self.assertEqual(child_idx, 1)
        self.assertEqual(adult_indices, [0])
        self.assertEqual(rebuilt[child_idx].person_id, "child")
        self.assertEqual(rebuilt[0].person_id, "adult_1")
        self.assertAlmostEqual(rebuilt[child_idx].coverage_ratio, 345 / 360, places=3)

    def test_prune_spurious_does_not_drop_real_low_coverage_child_in_two_person_scene(self):
        # Yalnızca 2 iz varsa (1 yetişkin + 1 düşük kapsama çocuk) asla çocuğu eleyip yetişkini çocuk yapma!
        def _mk_obs(bbox, count):
            return [FaceObservation(i, i * 0.25, bbox, 64.0) for i in range(count)]

        adult = PersonTrack("adult_1", "adult", (0.41, 0.13, 0.49, 0.29), _mk_obs((0.41, 0.13, 0.49, 0.29), 340), 360)
        child = PersonTrack("child", "child", (0.58, 0.39, 0.66, 0.53), _mk_obs((0.58, 0.39, 0.66, 0.53), 40), 360)

        rebuilt, status, _, child_idx, adult_indices = prune_spurious_low_coverage_tracks(
            [adult, child], "ok", "initial", 1, [0]
        )
        self.assertEqual(len(rebuilt), 2)
        self.assertEqual(child_idx, 1)
        self.assertEqual(adult_indices, [0])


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

    def test_fused_turkish_whisper_d08_and_d09_commands_matched_without_false_positives(self):
        tokens = [
            WordToken("Köpüver.", "köpüver", 71.2, 71.7, 0.90),
            WordToken("Kutuyakoy.", "kutuyakoy", 80.0, 80.6, 0.92),
            WordToken("Enver.", "enver", 12.0, 12.5, 0.91),
            WordToken("Sever.", "sever", 25.0, 25.4, 0.88),
        ]
        stimuli = classify_speech_stimuli(tokens, child_name="Asya")
        self.assertEqual([(s.card_id, round(s.start_s, 1)) for s in stimuli], [("D08", 71.2), ("D09", 80.0)])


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
        # Yan-profil yetişkin iskeleti varsa tek-kişi reddi tetiklenmez
        rep_with_adult = check_post_analysis_relevance(scene, [], [], pose_adult_count=1)
        self.assertTrue(rep_with_adult.valid)


def _synth_person_k133(
    cx: float,
    gap: float,
    *,
    raise_torso: float = 0.75,
    y_diff: float = 0.0,
) -> np.ndarray:
    """Sentetik COCO-133 iskeleti (gövde boyu 100 px, 0.5*ölçek = 50 px)."""
    k = np.full((133, 2), np.nan, dtype=np.float32)
    k[0] = [cx, 150.0]
    k[5], k[6] = [cx - 50.0, 200.0], [cx + 50.0, 200.0]
    k[7], k[8] = [cx - 60.0, 250.0], [cx + 60.0, 250.0]
    k[11], k[12] = [cx - 40.0, 300.0], [cx + 40.0, 300.0]
    y = 300.0 - raise_torso * 100.0
    k[9] = [cx - gap * 25.0, y]
    k[10] = [cx + gap * 25.0, y - y_diff * 100.0]
    for idx in range(23, 45):
        k[idx] = [cx, 150.0]
    return k


class TestPoseAndD06Evaluator(unittest.TestCase):
    def _tracking(self, duration_s: float = 12.0) -> SceneTrackingResult:
        obs = [FaceObservation(0, 0.0, (0.45, 0.35, 0.55, 0.48), 50.0)]
        child = PersonTrack("child", "child", (0.45, 0.35, 0.55, 0.48), obs, 10)
        adult = PersonTrack("adult_1", "adult", (0.20, 0.15, 0.30, 0.28), obs, 10)
        return SceneTrackingResult("ok", "test", 854, 480, 24.0, duration_s, 4.0, 10, child, [adult], [child, adult])

    def _clap_series(self, n: int, fps: float, cx: float, clap_times: list[float], *, open_g: float = 1.4, close_g: float = 0.22, y_diff: float = 0.0) -> np.ndarray:
        frames = []
        for i in range(n):
            t = i / fps
            closed = any(abs(t - ct) < 0.06 for ct in clap_times)
            frames.append(_synth_person_k133(cx, close_g if closed else open_g, raise_torso=0.75, y_diff=y_diff))
        return np.stack(frames, axis=0)

    def test_mp_pose_to_coco133_maps_palm_center_and_face(self):
        lms = [SimpleNamespace(x=0.5, y=0.5, visibility=0.9) for _ in range(33)]
        lms[0] = SimpleNamespace(x=0.4, y=0.2, visibility=0.95)
        lms[15] = SimpleNamespace(x=0.30, y=0.50, visibility=0.9)
        lms[17] = SimpleNamespace(x=0.33, y=0.50, visibility=0.9)
        lms[19] = SimpleNamespace(x=0.36, y=0.50, visibility=0.9)
        k = mp_pose_to_coco133(lms, 1000, 500)
        self.assertAlmostEqual(float(k[9, 0]), 330.0, places=1)
        self.assertTrue(np.isfinite(k[23, 0]))

    def test_d06_observed_on_rhythmic_adult_model_and_child_imitation(self):
        fps, n = 12.0, 12 * 12
        adult = self._clap_series(n, fps, 220.0, [2.0, 2.5, 3.0], open_g=0.65, close_g=0.22)
        child = self._clap_series(n, fps, 520.0, [5.0, 5.4, 5.8], open_g=1.60, close_g=0.55)
        pt = PoseTrackResult(fps=24.0, sample_fps=fps, frame_count=n, child=child, adults=[adult], adult_anchors_x=[0.26])
        finding = evaluate_d06(self._tracking(12.0), pt)
        self.assertIsNotNone(finding)
        self.assertEqual(finding.status, STATUS_OBSERVED)
        self.assertGreaterEqual(finding.metrics["adult_claps"], 3)
        self.assertGreaterEqual(finding.metrics["child_claps"], 2)

    def test_d06_rejects_asymmetric_chin_rest_and_static_jitter(self):
        fps, n = 12.0, 12 * 10
        # 1) Bir el çenede bir el masada (y_diff = 0.35 > 0.22) -> None dönmeli
        chin_adult = self._clap_series(n, fps, 220.0, [2.0, 2.5, 3.0], open_g=0.80, close_g=0.20, y_diff=0.35)
        child = self._clap_series(n, fps, 520.0, [], open_g=1.60, close_g=0.55)
        pt_chin = PoseTrackResult(fps=24.0, sample_fps=fps, frame_count=n, child=child, adults=[chin_adult], adult_anchors_x=[0.26])
        self.assertIsNone(evaluate_d06(self._tracking(10.0), pt_chin))

        # 2) Sabit kapalı ellerde (nesne tutma) tek karelik açılma sıçraması -> medyan düşük, None dönmeli
        jitter_frames = [_synth_person_k133(220.0, 0.10, raise_torso=0.60) for _ in range(n)]
        for spike_i in (24, 30, 36):
            jitter_frames[spike_i] = _synth_person_k133(220.0, 0.48, raise_torso=0.60)
        pt_jitter = PoseTrackResult(fps=24.0, sample_fps=fps, frame_count=n, child=child, adults=[np.stack(jitter_frames)], adult_anchors_x=[0.26])
        self.assertIsNone(evaluate_d06(self._tracking(10.0), pt_jitter))

        # 3) Masa hizasında nesne uzatma (peak raised=0.48 < 0.53) -> None dönmeli
        table_frames = self._clap_series(n, fps, 220.0, [2.0, 2.5, 3.0], open_g=0.65, close_g=0.22)
        table_frames[:, [9, 10], 1] = 300.0 - 0.48 * 100.0
        pt_table = PoseTrackResult(fps=24.0, sample_fps=fps, frame_count=n, child=child, adults=[table_frames], adult_anchors_x=[0.26])
        self.assertIsNone(evaluate_d06(self._tracking(10.0), pt_table))

    def test_d06_abstains_when_child_already_clapping_before_model(self):
        fps, n = 12.0, 12 * 10
        adult = self._clap_series(n, fps, 220.0, [3.0, 3.5, 4.0], open_g=0.65, close_g=0.22)
        child = self._clap_series(n, fps, 520.0, [1.2, 1.6, 5.5, 6.0], open_g=1.60, close_g=0.55)
        pt = PoseTrackResult(fps=24.0, sample_fps=fps, frame_count=n, child=child, adults=[adult], adult_anchors_x=[0.26])
        finding = evaluate_d06(self._tracking(10.0), pt)
        self.assertIsNotNone(finding)
        self.assertEqual(finding.status, STATUS_NOT_ASSESSABLE)
        self.assertEqual(finding.metrics["validity"], "gecersiz")


def _synth_hand21(pointing: bool = True) -> np.ndarray:
    """21 noktalı el iskeleti: pointing=True -> işaret parmağı düz (+x), diğer 3 parmak kıvrık."""
    pts = np.zeros((21, 2), dtype=np.float32)
    pts[0] = [0.0, 0.0]
    pts[9] = [20.0, 0.0]  # palm_len = 20
    # İşaret parmağı (5..8): +x yönünde düz (uzunluk 30 >= 0.42*20)
    pts[5], pts[6], pts[7], pts[8] = [18.0, -4.0], [28.0, -4.0], [38.0, -4.0], [48.0, -4.0]
    for base_y, start in ((0.0, 9), (4.0, 13), (8.0, 17)):
        if pointing:
            # Kıvrık parmak: ileri çıkıp geri dönen zincir (extension ~0.35 <= 0.82)
            pts[start] = [20.0, base_y]
            pts[start + 1] = [32.0, base_y]
            pts[start + 2] = [25.0, base_y + 4.0]
            pts[start + 3] = [15.0, base_y + 2.0]
        else:
            # Açık el: tüm parmaklar düz (+x)
            pts[start] = [20.0, base_y]
            pts[start + 1] = [30.0, base_y]
            pts[start + 2] = [40.0, base_y]
            pts[start + 3] = [50.0, base_y]
    return pts


class TestStep2CD02D03D05(unittest.TestCase):
    def _tracking(self, child_obs=None, duration_s: float = 12.0) -> SceneTrackingResult:
        obs = child_obs or [FaceObservation(i * 6, i * 0.25, (0.35, 0.40, 0.43, 0.50), 50.0, yaw_deg=0.0, rotation_matrix=_rot_y(0.0)) for i in range(int(duration_s * 4))]
        child = PersonTrack("child", "child", (0.35, 0.40, 0.43, 0.50), obs, len(obs))
        adult = PersonTrack("adult_1", "adult", (0.65, 0.15, 0.75, 0.28), obs[:4], len(obs))
        return SceneTrackingResult("ok", "test", 854, 480, 24.0, duration_s, 4.0, len(obs), child, [adult], [child, adult])

    def test_mustafa_observe_pointing_hand_distinguishes_index_from_open_hand(self):
        forearm = np.array([40.0, 0.0])
        yes = observe_pointing_hand(_synth_hand21(pointing=True), forearm)
        no_open = observe_pointing_hand(_synth_hand21(pointing=False), forearm)
        no_wrong_dir = observe_pointing_hand(_synth_hand21(pointing=True), np.array([-40.0, 0.0]))
        self.assertIsNotNone(yes)
        self.assertGreaterEqual(yes["index_extension"], 0.95)
        self.assertGreaterEqual(yes["folded_fingers"], 2)
        self.assertIsNone(no_open)
        self.assertIsNone(no_wrong_dir)

    def test_d02_silent_adult_pointing_triggers_and_records_side(self):
        fps, n = 6.0, 6 * 12
        child_frames = np.stack([_synth_person_k133(300.0, 1.0, raise_torso=0.3) for _ in range(n)])
        adult_frames = np.stack([_synth_person_k133(650.0, 1.0, raise_torso=0.3) for _ in range(n)])
        # Yetişkin 3.0–5.0 sn arasında sol kolunu sağa (+x) düz işaret ediyor
        for i in range(18, 30):
            k = adult_frames[i]
            k[5] = [600.0, 200.0]
            k[7] = [660.0, 200.0]
            k[9] = [720.0, 200.0]
        obs = []
        for i in range(48):
            t = i * 0.25
            yaw = 0.0 if t < 4.0 else 28.0 if t < 7.0 else 5.0
            obs.append(FaceObservation(i * 6, t, (0.35, 0.40, 0.43, 0.50), 50.0, yaw_deg=yaw, rotation_matrix=_rot_y(yaw)))
        pt = PoseTrackResult(fps=24.0, sample_fps=fps, frame_count=n, child=child_frames, adults=[adult_frames], adult_anchors_x=[0.76])
        finding = evaluate_d02(self._tracking(obs, 12.0), [], pose_tracks=pt)
        self.assertIsNotNone(finding)
        self.assertEqual(finding.status, STATUS_OBSERVED)
        self.assertEqual(finding.metrics["pointing_side"], "sag")

    def test_d03_confirmed_index_pointing_and_d05_excludes_d03_and_handover(self):
        fps, n = 6.0, 6 * 12
        child_frames = np.stack([_synth_person_k133(300.0, 1.0, raise_torso=0.25) for _ in range(n)])
        adult_frames = np.stack([_synth_person_k133(650.0, 1.0, raise_torso=0.25) for _ in range(n)])
        # 2.0–3.5 sn: çocuk sağa (+x) yatay düz kol + işaret parmağı -> D03
        hand21 = _synth_hand21(pointing=True)
        for i in range(12, 22):
            k = child_frames[i]
            k[5], k[7], k[9] = [250.0, 200.0], [310.0, 200.0], [370.0, 200.0]
            k[91:112] = hand21 + np.array([370.0, 200.0], dtype=np.float32)
        # 7.0–8.5 sn: çocuk yetişkin yüzüne doğru kolunu uzatıyor, el teması yok -> D05
        for i in range(42, 52):
            k = child_frames[i]
            k[5], k[7], k[9] = [250.0, 200.0], [310.0, 192.0], [370.0, 184.0]
        pt = PoseTrackResult(fps=24.0, sample_fps=fps, frame_count=n, child=child_frames, adults=[adult_frames], adult_anchors_x=[0.76])
        tr = self._tracking(duration_s=12.0)

        f_d03 = evaluate_d03(tr, pt, [])
        self.assertIsNotNone(f_d03)
        self.assertEqual(f_d03.status, STATUS_OBSERVED)
        self.assertEqual(f_d03.metrics["gesture_type"], "isaret_parmagi")

        f_d05 = evaluate_d05(tr, pt, [], d03_finding=f_d03)
        self.assertIsNotNone(f_d05)
        self.assertEqual(f_d05.status, STATUS_OBSERVED)
        self.assertGreaterEqual(f_d05.start_s, 6.5)  # D03 aralığını (2.0-3.5) dışladı


class TestFaz2DirectionAndD09(unittest.TestCase):
    def _tracking_with_side(self, child_obs, adult_cx: float, duration_s: float = 12.0) -> SceneTrackingResult:
        child = PersonTrack("child", "child", (0.25, 0.38, 0.33, 0.50), child_obs, len(child_obs))
        adult_obs = [FaceObservation(i * 6, i * 0.25, (adult_cx - 0.04, 0.15, adult_cx + 0.04, 0.28), 55.0) for i in range(len(child_obs))]
        adult = PersonTrack("adult_1", "adult", (adult_cx - 0.04, 0.15, adult_cx + 0.04, 0.28), adult_obs, len(child_obs))
        return SceneTrackingResult("ok", "test", 854, 480, 24.0, duration_s, 4.0, len(child_obs), child, [adult], [child, adult])

    def test_d01_rejects_opposite_direction_turn_away_from_single_adult(self):
        # Yetişkin SAĞDA (0.75), çocuk SOLDA (0.29): sağa dönmek +yaw, sola (ters) dönmek -yaw
        obs_away = []
        for i in range(40):
            t = i * 0.25
            yaw = 2.0 if t < 3.5 else -45.0 if t < 6.0 else 0.0
            obs_away.append(FaceObservation(i * 6, t, (0.25, 0.38, 0.33, 0.50), 50.0, yaw_deg=yaw, rotation_matrix=_rot_y(yaw)))
        tr = self._tracking_with_side(obs_away, adult_cx=0.75)
        f = evaluate_d01(tr, [SpeechStimulus("D01", 2.5, 2.9, "Deniz", 0.95)])
        self.assertIsNotNone(f)
        self.assertEqual(f.status, STATUS_NOT_OBSERVED)
        self.assertEqual(f.metrics["turn_direction"], "opposite_away_from_adult")

    def test_d02_already_on_target_and_opposite_pointing_return_uncertain(self):
        fps, n = 6.0, 6 * 12
        child_frames = np.stack([_synth_person_k133(300.0, 1.0, raise_torso=0.3) for _ in range(n)])
        adult_frames = np.stack([_synth_person_k133(650.0, 1.0, raise_torso=0.3) for _ in range(n)])
        # Yetişkin 3.0–5.0 sn arasında SAĞA (+x) işaret ediyor
        for i in range(18, 30):
            adult_frames[i, 5] = [600.0, 200.0]
            adult_frames[i, 7] = [660.0, 200.0]
            adult_frames[i, 9] = [720.0, 200.0]
        pt = PoseTrackResult(fps=24.0, sample_fps=fps, frame_count=n, child=child_frames, adults=[adult_frames], adult_anchors_x=[0.76])

        # 1) Çocuk işaret öncesi zaten +36° sağa dönük (Mustafa already_on_target) -> uncertain
        obs_pre = [FaceObservation(i * 6, i * 0.25, (0.25, 0.38, 0.33, 0.50), 50.0, yaw_deg=36.0, rotation_matrix=_rot_y(36.0)) for i in range(48)]
        f_pre = evaluate_d02(self._tracking_with_side(obs_pre, 0.76), [], pose_tracks=pt)
        self.assertEqual(f_pre.status, STATUS_UNCERTAIN)
        self.assertTrue(f_pre.metrics["already_on_target"])

        # 2) Çocuk işaret sonrası sola (-38°, işaret yönünün tersi) dönüyor -> uncertain (direction_match=False)
        obs_opp = [
            FaceObservation(i * 6, i * 0.25, (0.25, 0.38, 0.33, 0.50), 50.0, yaw_deg=(0.0 if i * 0.25 < 4.0 else -38.0), rotation_matrix=_rot_y(0.0 if i * 0.25 < 4.0 else -38.0))
            for i in range(48)
        ]
        f_opp = evaluate_d02(self._tracking_with_side(obs_opp, 0.76), [], pose_tracks=pt)
        self.assertEqual(f_opp.status, STATUS_UNCERTAIN)
        self.assertFalse(f_opp.metrics["direction_match"])

    def test_d02_downward_toy_play_without_head_lift_returns_not_observed(self):
        # Video 3 (Asya) gerçek vakası: 'Bak.' sonrası çocuk başını aşağıda (pitch ~20°)
        # tutarak oyuncağa bakıyor; küçük yaw+roll salınımı (geodesic ~17°) yanlış Yeşil vermemeli.
        def _rot_xyz(yaw_deg: float, pitch_deg: float, roll_deg: float) -> list[list[float]]:
            ry = np.asarray(_rot_y(yaw_deg))
            p, r = np.radians(pitch_deg), np.radians(roll_deg)
            rx = np.asarray([[1.0, 0.0, 0.0], [0.0, float(np.cos(p)), -float(np.sin(p))], [0.0, float(np.sin(p)), float(np.cos(p))]])
            rz = np.asarray([[float(np.cos(r)), -float(np.sin(r)), 0.0], [float(np.sin(r)), float(np.cos(r)), 0.0], [0.0, 0.0, 1.0]])
            return (ry @ rx @ rz).tolist()

        obs = []
        for i in range(48):
            t = i * 0.25
            yaw = 5.5 if t < 4.5 else -6.3
            pitch = 20.5 if t < 4.5 else 21.4
            roll = 0.0 if t < 4.5 else 13.5
            obs.append(
                FaceObservation(
                    i * 6, t, (0.41, 0.41, 0.48, 0.53), 60.0,
                    yaw_deg=yaw, pitch_deg=pitch, roll_deg=roll, rotation_matrix=_rot_xyz(yaw, pitch, roll),
                )
            )
        f = evaluate_d02(self._tracking_with_side(obs, 0.66), [SpeechStimulus("D02", 3.0, 3.4, "Bak.", 0.94)])
        self.assertIsNotNone(f)
        self.assertEqual(f.status, STATUS_NOT_OBSERVED)

    def test_d09_visit_clustering_accepts_localized_repeats_and_rejects_body_shifts(self):
        # Elif tipi 3 tekrarlı bırakma (aynı sabit bölge, düşük glob) -> kabul
        good = [
            {"t0": 119.7, "t1": 121.7, "xy": (581.0, 269.0), "withdrew": True, "d_post": 25.7, "d_late": 25.5, "glob": 5.6},
            {"t0": 128.7, "t1": 129.7, "xy": (610.0, 269.0), "withdrew": True, "d_post": 7.1, "d_late": 8.5, "glob": 6.1},
            {"t0": 130.5, "t1": 131.0, "xy": (568.0, 275.0), "withdrew": True, "d_post": 10.9, "d_late": 7.6, "glob": 4.6},
        ]
        cl = _cluster_d09_visits(good)
        self.assertIsNotNone(cl)
        self.assertEqual(len(cl), 3)

        # Deniz tipi tekil sürekli bırakma (3.2 sn, yerel/genel oran >= 1.8) -> kabul
        sustained = [
            {"t0": 101.2, "t1": 104.3, "xy": (443.0, 337.0), "withdrew": True, "d_post": 13.5, "d_late": 31.3, "glob": 5.9}
        ]
        cl_s = _cluster_d09_visits(sustained)
        self.assertIsNotNone(cl_s)
        self.assertEqual(len(cl_s), 1)

        # Büyük sahne kayması (glob > 9.0), düşük yerel/genel oran (11.4 / 7.9 < 1.8) veya kısa dokunuş -> red (None)
        noisy = [
            {"t0": 9.0, "t1": 9.5, "xy": (367.0, 259.0), "withdrew": True, "d_post": 18.9, "d_late": 17.7, "glob": 12.1},
            {"t0": 40.2, "t1": 42.0, "xy": (303.0, 280.0), "withdrew": True, "d_post": 11.4, "d_late": 11.3, "glob": 7.9},
            {"t0": 43.0, "t1": 43.3, "xy": (362.0, 248.0), "withdrew": True, "d_post": 6.7, "d_late": 32.0, "glob": 5.1},
        ]
        self.assertIsNone(_cluster_d09_visits(noisy))

    def test_d01_rejects_small_non_toward_motion_when_adult_side_known(self):
        # Yetişkin sağda (+1); çocuk çağrı sonrası yalnız sola/oyuncağa 16° hafif kıpırdıyor (max_toward_dyaw=-8°) -> not_observed
        def _rot_xy(pitch_deg: float, yaw_deg: float) -> list[list[float]]:
            ry = np.array(_rot_y(yaw_deg), dtype=float)
            pr = np.radians(pitch_deg)
            cp, sp = float(np.cos(pr)), float(np.sin(pr))
            rx = np.array([[1.0, 0.0, 0.0], [0.0, cp, -sp], [0.0, sp, cp]], dtype=float)
            return (ry @ rx).tolist()

        obs = []
        for i in range(40):
            t = i * 0.25
            yaw = 0.0 if t < 4.5 else -8.0 if t < 6.0 else -2.0
            pitch = 0.0 if t < 4.5 else 14.0 if t < 6.0 else 0.0
            obs.append(FaceObservation(i * 6, t, (0.25, 0.38, 0.33, 0.50), 50.0, yaw_deg=yaw, pitch_deg=pitch, rotation_matrix=_rot_xy(pitch, yaw)))
        f = evaluate_d01(self._tracking_with_side(obs, 0.76), [SpeechStimulus("D01", 2.0, 2.4, "Deniz", 0.95)])
        self.assertEqual(f.status, STATUS_NOT_OBSERVED)
        self.assertEqual(f.metrics["turn_direction"], "non_toward_motion")

    def test_d07_skips_call_overlap_and_abstains_in_profile(self):
        # 1) D01 çağrısı ile eşzamanlı (t=0.5..2.0 sn) yetişkin gülümsemesi izole D07 sayılmaz -> None
        a_obs = [FaceObservation(i * 6, i * 0.25, (0.7, 0.15, 0.8, 0.28), 50.0, smile_score=(0.80 if 0.5 <= i * 0.25 <= 2.0 else 0.10)) for i in range(32)]
        c_obs = [FaceObservation(i * 6, i * 0.25, (0.3, 0.38, 0.4, 0.50), 48.0, yaw_deg=0.0, smile_score=0.02) for i in range(32)]
        child = PersonTrack("child", "child", (0.3, 0.38, 0.4, 0.50), c_obs, 32)
        adult = PersonTrack("adult_1", "adult", (0.7, 0.15, 0.8, 0.28), a_obs, 32)
        tr = SceneTrackingResult("ok", "t", 854, 480, 24.0, 8.0, 4.0, 32, child, [adult], [child, adult])
        self.assertIsNone(evaluate_d07(tr, stimuli=[SpeechStimulus("D01", 0.2, 0.6, "Deniz", 0.95)]))

        # 2) İzole yetişkin gülümsemesinde çocuk 52° yan profilde kalıyorsa sahte not_observed değil not_assessable
        a_iso = [FaceObservation(i * 6, i * 0.25, (0.7, 0.15, 0.8, 0.28), 50.0, smile_score=(0.82 if 4.0 <= i * 0.25 <= 5.5 else 0.10)) for i in range(48)]
        c_prof = [FaceObservation(i * 6, i * 0.25, (0.3, 0.38, 0.4, 0.50), 48.0, yaw_deg=52.0, smile_score=0.02) for i in range(48)]
        tr2 = SceneTrackingResult("ok", "t", 854, 480, 24.0, 12.0, 4.0, 48, PersonTrack("child", "child", (0.3, 0.38, 0.4, 0.50), c_prof, 48), [PersonTrack("adult_1", "adult", (0.7, 0.15, 0.8, 0.28), a_iso, 48)], [])
        f_prof = evaluate_d07(tr2, stimuli=[])
        self.assertIsNotNone(f_prof)
        self.assertEqual(f_prof.status, STATUS_NOT_ASSESSABLE)

    def test_d10_returns_none_for_clean_white_surface_without_drawing(self):
        import os, tempfile, cv2
        with tempfile.TemporaryDirectory() as td:
            vp = os.path.join(td, "blank_paper.mp4")
            vw = cv2.VideoWriter(vp, cv2.VideoWriter_fourcc(*"mp4v"), 12.0, (480, 270))
            for _ in range(72):
                frame = np.full((270, 480, 3), 55, dtype=np.uint8)
                frame[160:230, 160:320] = (238, 238, 238)
                vw.write(frame)
            vw.release()
            obs = [FaceObservation(0, 0.0, (0.4, 0.2, 0.5, 0.35), 48.0)]
            tr = SceneTrackingResult("ok", "t", 480, 270, 12.0, 6.0, 4.0, 24, PersonTrack("child", "child", (0.4, 0.2, 0.5, 0.35), obs, 24), [], [])
            self.assertIsNone(evaluate_d10(vp, tr))

    def test_call_onset_refinement_strips_leading_silence_and_guards_digital_zero(self):
        sr = 16000
        t = np.arange(sr * 3, dtype=np.float32) / sr
        # 0.0..1.5s tamamen dijital sıfır, 1.50..2.00s arası 220 Hz perdeli ses ("Mert")
        pcm = np.zeros_like(t)
        voiced_mask = (t >= 1.50) & (t <= 2.00)
        pcm[voiced_mask] = 0.25 * np.sin(2.0 * np.pi * 220.0 * t[voiced_mask])
        # Ham Whisper 0.45 sn erken başlamış olsun (1.05..2.05s)
        raw = [SpeechStimulus("D01", 1.05, 2.05, "Mert", 0.94)]
        out = refine_stimuli_onsets(raw, pcm, sr=sr)
        self.assertEqual(out[0].onset_status, "refined")
        self.assertAlmostEqual(out[0].start_s, 1.50, delta=0.05)
        self.assertGreater(out[0].onset_shift_ms, 350)
        self.assertAlmostEqual(out[0].asr_start_s, 1.05, places=2)

    def test_speaker_mouth_audio_correlation_matches_and_abstains(self):
        # 20 örnek: ortadaki 8 örnekte yüksek ses (-15 dB), diğerlerinde sessiz (-42 dB)
        levels = np.array([-42.0] * 6 + [-18.0, -14.0, -12.0, -15.0, -13.0, -16.0, -19.0, -17.0] + [-42.0] * 6)
        adult_left_talks = np.array([0.02] * 6 + [0.09, 0.12, 0.14, 0.11, 0.13, 0.10, 0.08, 0.09] + [0.02] * 6)
        adult_right_silent = np.full(20, 0.02)
        res = match_speaker_mouth_audio(levels, {"adult_1": adult_left_talks, "adult_2": adult_right_silent})
        self.assertEqual(res["status"], "matched")
        self.assertEqual(res["matched_id"], "adult_1")

        # Her iki yetişkin aynı anda dudak oynatıyorsa 'ambiguous' (zorunlu karar yok)
        res_amb = match_speaker_mouth_audio(levels, {"adult_1": adult_left_talks, "adult_2": adult_left_talks * 0.95})
        self.assertEqual(res_amb["status"], "ambiguous")
        self.assertIsNone(res_amb["matched_id"])

    def test_d01_uses_matched_speaker_in_three_person_scene(self):
        # 3 kişili sahne: adult_1 solda (x=0.18), çocuk ortada (x=0.50), adult_2 sağda (x=0.82)
        obs = [
            FaceObservation(i * 6, i * 0.25, (0.45, 0.38, 0.55, 0.50), 48.0, yaw_deg=(0.0 if i * 0.25 < 3.0 else 36.0), rotation_matrix=_rot_y(0.0 if i * 0.25 < 3.0 else 36.0))
            for i in range(40)
        ]
        child = PersonTrack("child", "child", (0.45, 0.38, 0.55, 0.50), obs, 40)
        a_left = PersonTrack("adult_1", "adult", (0.14, 0.15, 0.22, 0.28), [FaceObservation(i * 6, i * 0.25, (0.14, 0.15, 0.22, 0.28), 52.0) for i in range(40)], 40)
        a_right = PersonTrack("adult_2", "adult", (0.78, 0.15, 0.86, 0.28), [FaceObservation(i * 6, i * 0.25, (0.78, 0.15, 0.86, 0.28), 52.0) for i in range(40)], 40)
        tr = SceneTrackingResult("ok", "3p", 854, 480, 24.0, 10.0, 4.0, 40, child, [a_left, a_right], [a_left, child, a_right])
        # Soldaki yetişkin (adult_1) konuştuğu halde çocuk sağa (+36°) dönüyorsa -> not_observed!
        f = evaluate_d01(
            tr,
            [SpeechStimulus("D01", 2.0, 2.4, "Elif", 0.95)],
            speaker_info={"status": "matched", "matched_id": "adult_1"},
        )
        self.assertEqual(f.status, STATUS_NOT_OBSERVED)
        self.assertEqual(f.metrics["expected_adult_side"], "sol")
        self.assertEqual(f.metrics["adult_side_source"], "audio_visual_speaker:adult_1")


class TestPaGEGazeVerification(unittest.TestCase):
    def _make_gaze(self, n: int, sample_fps: float, child_pts, adult_hb=(600, 100, 700, 220)):
        times = np.arange(n, dtype=np.float64) / sample_fps
        frames = (times * 24.0).astype(np.int32)
        c_pt = np.asarray(child_pts, dtype=np.float32)
        c_io = np.ones(n, dtype=np.float32)
        c_hb = np.tile(np.array([200, 200, 280, 290], dtype=np.float32), (n, 1))
        a_hb = np.tile(np.array(adult_hb, dtype=np.float32), (n, 1))
        return GazeTrackResult(
            model_name="Octopus1/page-vitb",
            device="cuda",
            fps=24.0,
            sample_fps=sample_fps,
            times_s=times,
            frames=frames,
            child_pt=c_pt,
            child_io=c_io,
            child_hb=c_hb,
            adult_ids=["adult_1"],
            adult_pts=[np.full((n, 2), np.nan, dtype=np.float32)],
            adult_ios=[np.ones(n, dtype=np.float32)],
            adult_hbs=[a_hb],
        )

    def test_child_gaze_at_adult_window_confirms_hits(self):
        # İlk 8 kare oyuncağa (250, 380), sonraki 8 kare yetişkin yüzüne (650, 160) bakıyor
        pts = [(250, 380)] * 8 + [(650, 160)] * 8
        gaze = self._make_gaze(16, 4.0, pts)
        res = child_gaze_at_adult_window(gaze, 1.0, 4.0)
        self.assertIsNotNone(res)
        self.assertTrue(res["gaze_confirmed"])
        self.assertGreaterEqual(res["adult_hits"], 4)
        self.assertAlmostEqual(res["first_hit_s"], 2.0, places=2)

    def test_child_gaze_d02_distinguishes_target_and_3point_vs_finger_only(self):
        # Yetişkin sol kolu sağa doğru işaret ediyor: omuz(5)=450,200; dirsek(7)=520,200; bilek(9)=580,200; uç(99)=600,200
        n_pose = 48
        adult_k = np.full((n_pose, 133, 2), np.nan, dtype=np.float32)
        for i in range(n_pose):
            adult_k[i, 5] = [450, 200]
            adult_k[i, 6] = [420, 200]
            adult_k[i, 7] = [520, 200]
            adult_k[i, 9] = [580, 200]
            adult_k[i, 99] = [600, 200]
            adult_k[i, 11] = [440, 320]
            adult_k[i, 12] = [420, 320]
        pt = PoseTrackResult(24.0, 6.0, n_pose, np.full((n_pose, 133, 2), np.nan, dtype=np.float32), [adult_k], [0.52])

        # 1) Önce hedefe (800, 210), sonra yetişkin yüzüne (430, 140) -> hedef + 3-noktalı ortak dikkat!
        pts_target = [(250, 380)] * 4 + [(800, 210)] * 6 + [(430, 140)] * 6 + [(250, 380)] * 16
        g_target = self._make_gaze(32, 4.0, pts_target, adult_hb=(390, 90, 470, 190))
        res_t = child_gaze_d02_targets(g_target, pt, adult_index=0, arm="sol", trigger_s=1.0, window_s=5.0)
        self.assertIsNotNone(res_t)
        self.assertIsNotNone(res_t["hedefe_ilk_bakis_s"])
        self.assertTrue(res_t["hedeften_yetiskine_dondu"])
        self.assertFalse(res_t["yalniz_parmaga_bakti"])

        # 2) Yalnız parmağa (605, 205) bakıyor, hedefe hiç geçmiyor -> yalniz_parmaga_bakti=True
        pts_finger = [(250, 380)] * 4 + [(605, 205)] * 10 + [(250, 380)] * 18
        g_finger = self._make_gaze(32, 4.0, pts_finger, adult_hb=(390, 90, 470, 190))
        res_f = child_gaze_d02_targets(g_finger, pt, adult_index=0, arm="sol", trigger_s=1.0, window_s=5.0)
        self.assertIsNone(res_f["hedefe_ilk_bakis_s"])
        self.assertTrue(res_f["yalniz_parmaga_bakti"])

    def test_render_annotated_video_produces_h264_mp4(self):
        import os, tempfile, av, cv2
        with tempfile.TemporaryDirectory() as td:
            src = os.path.join(td, "src.mp4")
            out = os.path.join(td, "annotated.mp4")
            vw = cv2.VideoWriter(src, cv2.VideoWriter_fourcc(*"mp4v"), 12.0, (480, 270))
            for _ in range(24):
                vw.write(np.full((270, 480, 3), 90, dtype=np.uint8))
            vw.release()
            c_obs = [FaceObservation(i, i / 12.0, (0.35, 0.35, 0.50, 0.55), 55.0, yaw_deg=20.0, pitch_deg=-5.0) for i in range(24)]
            child = PersonTrack("child", "child", (0.35, 0.35, 0.50, 0.55), c_obs, 24)
            tr = SceneTrackingResult("ok", "test", 480, 270, 12.0, 2.0, 4.0, 24, child, [], [child])
            gaze = self._make_gaze(8, 4.0, [(320, 120)] * 8)
            fake_res = {
                "speech": {"stimuli": [{"card_id": "D01", "text": "Mert", "start_s": 0.4, "end_s": 0.8, "onset_status": "refined", "onset_shift_ms": 200}]},
                "findings": [{"code": "D01", "name": "İsme Tepki Verme", "status": "observed", "start_s": 0.4, "end_s": 1.8, "latency_s": 0.6, "metrics": {}}],
            }
            p = render_annotated_video(src, tr, fake_res, out, gaze_tracks=gaze)
            self.assertTrue(p.is_file())
            self.assertGreater(p.stat().st_size, 1000)
            with av.open(str(p)) as c:
                self.assertEqual(len(c.streams.video), 1)
                self.assertEqual(c.streams.video[0].codec_context.name, "h264")


class TestAccuracyEvaluation(unittest.TestCase):
    def test_unreviewed_or_nameless_ground_truth_rejected(self):
        from research.analysis.evaluate_accuracy import evaluate_predictions, make_ground_truth_template

        tpl = make_ground_truth_template(["v1.mp4"])
        self.assertIs(tpl["reviewed"], False)
        with self.assertRaises(ValueError):
            evaluate_predictions(tpl, {"v1": {"scene": {"status": "ok"}, "findings": []}})

        tpl["reviewed"] = True
        tpl["reviewer"] = "   "
        with self.assertRaises(ValueError):
            evaluate_predictions(tpl, {"v1": {"scene": {"status": "ok"}, "findings": []}})

    def test_template_never_prefills_expected_fields(self):
        from research.analysis.evaluate_accuracy import make_ground_truth_template

        fake_pred = {
            "scene": {"status": "ok"},
            "speech": {"stimuli": [{"card_id": "D01", "text": "Mert", "start_s": 4.0}]},
            "findings": [{"code": "D01", "status": "observed", "start_s": 4.0, "end_s": 7.0, "latency_s": 1.0}],
        }
        tpl = make_ground_truth_template(["mert.mp4"], predictions_by_id={"mert": fake_pred})
        self.assertIs(tpl["reviewed"], False)
        self.assertIsNone(tpl["videos"][0]["expected_overall_level"])
        self.assertEqual(tpl["videos"][0]["cards"], [])
        self.assertEqual(tpl["videos"][0]["speech_stimuli"], [])
        self.assertIn("auto_suggestions_do_not_trust_blindly", tpl["videos"][0])

    def test_speech_timing_per_card_and_wp5_confusion_matrix(self):
        from research.analysis.evaluate_accuracy import evaluate_predictions, render_markdown_report

        gt = {
            "schema_version": "accuracy-ground-truth-1.0",
            "reviewed": True,
            "reviewer": "Test Hakemi",
            "reviewed_at": "2026-12-19",
            "videos": [
                {
                    "id": "clip_green",
                    "video_sha256": "aaa111",
                    "expected_overall_level": "green",
                    "speech_stimuli": [{"card": "D01", "text": "Mert", "start_s": 4.00}],
                    "cards": [{"code": "D01", "expected_status": "observed", "expected_latency_s": 1.0}],
                },
                {
                    "id": "clip_red",
                    "video_sha256": "bbb222",
                    "expected_overall_level": "red",
                    "speech_stimuli": [{"card": "D01", "text": "Mert", "start_s": 2.50}],
                    "cards": [{"code": "D01", "expected_status": "not_observed"}],
                },
            ],
        }
        preds = {
            "clip_green": {
                "video": {"sha256": "aaa111"},
                "scene": {"status": "ok"},
                "speech": {
                    "stimuli": [
                        {"card_id": "D01", "text": "Mert.", "start_s": 4.08, "asr_start_s": 3.40},
                    ]
                },
                "findings": [
                    {"code": "D01", "status": "observed", "start_s": 4.08, "end_s": 7.0, "latency_s": 1.15}
                ],
            },
            "clip_red": {
                "video": {"sha256": "bbb222"},
                "scene": {"status": "ok"},
                "speech": {
                    "stimuli": [
                        {"card_id": "D01", "text": "Mert.", "start_s": 2.42, "asr_start_s": 2.10},
                    ]
                },
                "findings": [
                    {"code": "D01", "status": "not_observed", "start_s": 2.42, "end_s": 7.0, "latency_s": None}
                ],
            },
        }
        rep = evaluate_predictions(gt, preds)
        self.assertEqual(rep["overall_wp5"]["exact_match"], 2)
        self.assertEqual(rep["overall_wp5"]["false_red_count"], 0)
        self.assertEqual(rep["overall_wp5"]["missed_red_count"], 0)
        self.assertEqual(rep["speech_timing"]["matched"], 2)
        self.assertAlmostEqual(rep["speech_timing"]["mean_abs_error_ms"], 80.0, places=1)
        self.assertAlmostEqual(rep["speech_timing"]["raw_asr_mean_abs_error_ms"], 500.0, places=1)
        self.assertAlmostEqual(rep["speech_timing"]["onset_improvement_ms"], 420.0, places=1)
        self.assertEqual(rep["per_card"]["D01"]["observed_precision"], 1.0)
        self.assertEqual(rep["per_card"]["D01"]["observed_recall"], 1.0)
        self.assertEqual(rep["per_card"]["D01"]["not_observed_recall"], 1.0)
        self.assertAlmostEqual(rep["per_card"]["D01"]["latency_mae_ms"], 150.0, places=1)

        md = render_markdown_report(rep)
        self.assertIn("420.0 ms", md)
        self.assertIn("Test Hakemi", md)

    def test_sha256_mismatch_raises(self):
        from research.analysis.evaluate_accuracy import evaluate_predictions

        gt = {
            "schema_version": "accuracy-ground-truth-1.0",
            "reviewed": True,
            "reviewer": "Test Hakemi",
            "videos": [
                {"id": "v1", "video_sha256": "deadbeef", "expected_overall_level": "green", "cards": []}
            ],
        }
        preds = {"v1": {"video": {"sha256": "cafebabe"}, "scene": {"status": "ok"}, "findings": []}}
        with self.assertRaises(ValueError):
            evaluate_predictions(gt, preds)


class TestMultiTrialAndSettlingD01(unittest.TestCase):
    def _make_tracking(self, obs_list, adult_cx=0.78):
        child = PersonTrack("child", "child", (0.35, 0.35, 0.50, 0.55), obs_list, len(obs_list))
        a_obs = [FaceObservation(o.frame_index, o.time_s, (adult_cx - 0.06, 0.25, adult_cx + 0.06, 0.45), 60.0) for o in obs_list]
        adult = PersonTrack("adult_1", "adult", (adult_cx - 0.06, 0.25, adult_cx + 0.06, 0.45), a_obs, len(obs_list))
        dur = max(1.0, obs_list[-1].time_s + 0.25)
        return SceneTrackingResult("ok", "test", 854, 480, 24.0, dur, 4.0, len(obs_list), child, [adult], [child, adult])

    def test_multi_call_missed_first_responded_second_returns_uncertain_with_rate(self):
        # t=0..16s @ 4 FPS: 1. çağrı t=2.0 (dönüş yok), 2. çağrı t=6.0 (t=7.0..9.5 arası sağa +28° sabit dönüş)
        obs = []
        for i in range(64):
            t = i * 0.25
            yaw = 28.0 if 7.0 <= t <= 9.5 else 0.0
            obs.append(FaceObservation(i * 6, t, (0.35, 0.35, 0.50, 0.55), 55.0, yaw_deg=yaw, pitch_deg=0.0))
        tr = self._make_tracking(obs, adult_cx=0.78)
        stims = [
            SpeechStimulus("D01", 2.0, 2.5, "Mert", 0.95),
            SpeechStimulus("D01", 6.0, 6.5, "Mert", 0.95),
        ]
        f = evaluate_d01(tr, stims)
        self.assertIsNotNone(f)
        self.assertEqual(f.status, "uncertain")
        self.assertEqual(f.metrics["trial_count"], 2)
        self.assertEqual(f.metrics["responded_trials"], 1)
        self.assertAlmostEqual(f.metrics["response_rate"], 0.5, places=2)
        self.assertTrue(len(f.metrics["protocol_notes"]) >= 1)

    def test_multi_call_zero_responses_returns_not_observed(self):
        obs = [FaceObservation(i * 6, i * 0.25, (0.35, 0.35, 0.50, 0.55), 55.0, yaw_deg=0.0, pitch_deg=0.0) for i in range(60)]
        tr = self._make_tracking(obs, adult_cx=0.78)
        stims = [
            SpeechStimulus("D01", 2.0, 2.5, "Mert", 0.95),
            SpeechStimulus("D01", 8.0, 8.5, "Mert", 0.95),
        ]
        f = evaluate_d01(tr, stims)
        self.assertEqual(f.status, "not_observed")
        self.assertEqual(f.metrics["trial_count"], 2)
        self.assertEqual(f.metrics["responded_trials"], 0)
        self.assertEqual(f.metrics["response_rate"], 0.0)

    def test_unsettled_brief_high_spread_wobble_downgrades_to_uncertain(self):
        # 2 karelik (0.25s..0.50s -> hold=0.40s) aşırı sallantı: +18° ve +60° (yayılım > 18°, sabitlenme yok)
        obs = []
        for i in range(28):
            t = i * 0.25
            yaw = 0.0
            if abs(t - 2.50) < 0.05:
                yaw = 18.0
            elif abs(t - 2.75) < 0.05:
                yaw = 62.0
            elif abs(t - 3.00) < 0.05:
                yaw = 16.0
            obs.append(FaceObservation(i * 6, t, (0.35, 0.35, 0.50, 0.55), 55.0, yaw_deg=yaw, pitch_deg=0.0))
        tr = self._make_tracking(obs, adult_cx=0.78)
        f = evaluate_d01(tr, [SpeechStimulus("D01", 1.5, 2.0, "Mert", 0.95)])
        self.assertEqual(f.status, "uncertain")
        self.assertFalse(f.metrics["settling_confirmed"])


class TestObjectVerifier(unittest.TestCase):
    def test_d08_turkish_instruction_prompt_mapping(self):
        from research.analysis.object_verifier import prompt_for_d08_instruction

        self.assertIn("car", prompt_for_d08_instruction("Arabayı bana ver."))
        self.assertIn("block", prompt_for_d08_instruction("Tahta küpü ver."))
        self.assertIn("ball", prompt_for_d08_instruction("Topu bana ver."))
        self.assertIn("cup", prompt_for_d08_instruction("Bardağı ver."))

    def test_verify_objects_skips_when_no_object_cards_or_off(self):
        from research.analysis.evaluators import CardFinding
        from research.analysis.object_verifier import verify_objects_for_findings

        tr = SceneTrackingResult("ok", "test", 640, 360, 24.0, 10.0, 4.0, 40, None, [], [])
        r1 = verify_objects_for_findings("dummy.mp4", [CardFinding("D01", "İsme", "observed", 1.0, 4.0)], tr)
        self.assertEqual(r1["status"], "skipped")
        r2 = verify_objects_for_findings(
            "dummy.mp4", [CardFinding("D08", "Yönerge", "observed", 1.0, 4.0)], tr, device="off"
        )
        self.assertEqual(r2["status"], "off")

    def test_verify_objects_end_to_end_d05_d08_d09_d10_with_mock_detector(self):
        import os, tempfile, cv2
        from research.analysis.evaluators import CardFinding
        from research.analysis.object_verifier import verify_objects_for_findings

        with tempfile.TemporaryDirectory() as td:
            src = os.path.join(td, "obj.mp4")
            vw = cv2.VideoWriter(src, cv2.VideoWriter_fourcc(*"mp4v"), 10.0, (480, 270))
            for _ in range(30):
                vw.write(np.full((270, 480, 3), 140, dtype=np.uint8))
            vw.release()

            tr = SceneTrackingResult("ok", "test", 480, 270, 10.0, 3.0, 4.0, 12, None, [], [])
            findings = [
                CardFinding("D05", "Nesne Gösterme", "observed", 0.2, 1.0, explanation="Gösterdi (eldeki nesne detayı insan doğrulamasıyla pekiştirilebilir).", metrics={}),
                CardFinding("D08", "Sözel Yönerge", "observed", 1.0, 1.8, metrics={"instruction_text": "Arabayı bana ver."}),
                CardFinding("D09", "Kaba Yerleştirme", "observed", 1.8, 2.4, metrics={"drop_center_px": [200.0, 150.0]}),
                CardFinding("D10", "Kalemle Karalama", "observed", 2.2, 2.9, metrics={}),
            ]

            def fake_det(images, prompt, threshold):
                if "toy car" in prompt and "red" in prompt:
                    return [[{"label": "red toy car", "box": [120.0, 100.0, 200.0, 160.0], "score": 0.72}] for _ in images]
                if "plastic bin" in prompt:
                    return [[{"label": "plastic bin", "box": [160.0, 110.0, 250.0, 190.0], "score": 0.65}] for _ in images]
                if "crayon" in prompt:
                    return [
                        [
                            {"label": "crayon", "box": [210.0, 130.0, 240.0, 170.0], "score": 0.58},
                            {"label": "white paper", "box": [150.0, 120.0, 300.0, 220.0], "score": 0.81},
                        ]
                        for _ in images
                    ]
                return [[{"label": "small toy", "box": [80.0, 80.0, 130.0, 130.0], "score": 0.61}] for _ in images]

            summary = verify_objects_for_findings(src, findings, tr, detector_fn=fake_det)
            self.assertEqual(summary["status"], "ok")
            self.assertEqual(summary["verified_cards"], ["D05", "D08", "D09", "D10"])
            self.assertTrue(findings[0].metrics["object_in_hand_verified"])
            self.assertIn("Grounding DINO", findings[0].explanation)
            self.assertEqual(findings[1].metrics["object_verification"]["best_label"], "red toy car")
            self.assertTrue(findings[2].metrics["object_verification"]["near_drop_zone"])
            self.assertTrue(findings[3].metrics["object_verification"]["tool_verified"])
            self.assertTrue(findings[3].metrics["object_verification"]["paper_verified"])

            # Yerel önbellek boşken internete çıkıp takılmamalı ve varsayılan C:\Norogelisim_GPU
            # klasörüne sızmamalı -> model_not_cached (veya torch yoksa unavailable)
            empty_cache = os.path.join(td, "empty_hf")
            prev = os.environ.pop("GROUNDING_DINO_DIR", None)
            prev_models = os.environ.pop("NOROGELISIM_MODELS", None)
            try:
                res_nc = verify_objects_for_findings(src, [findings[1]], tr, hf_cache_dir=empty_cache)
                self.assertIn(res_nc["status"], ("model_not_cached", "unavailable"))
            finally:
                if prev is not None:
                    os.environ["GROUNDING_DINO_DIR"] = prev
                if prev_models is not None:
                    os.environ["NOROGELISIM_MODELS"] = prev_models


class TestSelectiveHeadposeRecovery(unittest.TestCase):
    def test_d02_low_mp_coverage_recovers_via_pure_6drepnet_trajectory(self):
        from unittest.mock import patch
        from research.analysis.evaluators import evaluate_d02

        # MediaPipe yalnız 2 örnek veriyor (< min_coverage=0.30) -> kurtarma olmadan not_assessable
        mp_obs = [
            FaceObservation(0, 0.5, (0.3, 0.3, 0.45, 0.5), 55.0, yaw_deg=5.0, pitch_deg=0.0),
            FaceObservation(12, 1.0, (0.3, 0.3, 0.45, 0.5), 55.0, yaw_deg=5.0, pitch_deg=0.0),
        ]
        child = PersonTrack("child", "child", (0.3, 0.3, 0.45, 0.5), mp_obs, 40)
        tr = SceneTrackingResult("ok", "test", 854, 480, 24.0, 12.0, 4.0, 48, child, [], [child])
        stims = [SpeechStimulus("D02", 2.0, 2.5, "Bak!", 0.95)]

        # Yetişkinin 2.0-4.0 sn aralığında sağa (+x) işaret ettiği fiziksel poz takibi
        fps_p, n_p = 6.0, 6 * 12
        child_p = np.stack([_synth_person_k133(300.0, 1.0, raise_torso=0.3) for _ in range(n_p)])
        adult_p = np.stack([_synth_person_k133(650.0, 1.0, raise_torso=0.3) for _ in range(n_p)])
        for i in range(12, 24):
            adult_p[i, 5] = [600.0, 200.0]
            adult_p[i, 7] = [660.0, 200.0]
            adult_p[i, 9] = [720.0, 200.0]
        pt_right = PoseTrackResult(fps=24.0, sample_fps=fps_p, frame_count=n_p, child=child_p, adults=[adult_p], adult_anchors_x=[0.76])

        # 1) video_path verilmezse güvenli not_assessable
        f_no_rec = evaluate_d02(tr, stims, pose_tracks=pt_right)
        self.assertEqual(f_no_rec.status, "not_assessable")

        # 2) video_path verilir ve seçici 6DRepNet360 saf yörünge döndürürse (no_rotation_fusion=True) -> observed!
        rec_obs = [
            FaceObservation(int(round(t * 24)), t, (0.3, 0.3, 0.45, 0.5), 60.0, yaw_deg=(38.0 if 3.2 <= t <= 6.5 else 2.0), pitch_deg=0.0)
            for t in [round(0.5 + 0.25 * i, 2) for i in range(44)]
        ]
        fake_rec = {
            "status": "recovered",
            "backend": "6DRepNet360",
            "device": "cuda",
            "no_rotation_fusion": True,
            "sample_count": len(rec_obs),
            "observations": rec_obs,
        }
        with patch("research.analysis.evaluators.recover_child_headpose_window", return_value=fake_rec):
            f_rec = evaluate_d02(tr, stims, pose_tracks=pt_right, video_path="dummy.mp4")
        self.assertEqual(f_rec.status, "observed")
        self.assertIsNotNone(f_rec.metrics.get("headpose_recovery"))
        self.assertEqual(f_rec.metrics["headpose_recovery"]["backend"], "6DRepNet360")
        self.assertTrue(f_rec.metrics["headpose_recovery"]["no_rotation_fusion"])


class TestD04LocalVLM(unittest.TestCase):
    def test_interpret_pretend_feeding_observed_vs_low_conf_uncertain_vs_no_material_none(self):
        from research.analysis.d04_vlm import interpret_d04_vlm_response

        # 1) Geçerli bebek besleme (>=0.70, >=2 kare kanıtı, sembolik materyal var) -> observed
        ok = interpret_d04_vlm_response(
            {
                "visible_objects": ["toy_cup", "baby_doll"],
                "interaction_type": "pretend_feeding",
                "target": "doll_mouth",
                "confidence": 0.86,
                "evidence_frame_indices": [1, 2, 3],
                "reason_tr": "Çocuk boş oyuncak fincanı bebeğin ağzına eğerek içirme taklidi yapıyor.",
            },
            window_start_s=77.0,
            window_end_s=82.0,
            frame_times_s=[77.6, 78.9, 80.1, 81.4],
            trigger="focused_play_motion",
            vlm_model="ollama:qwen2.5vl:3b",
        )
        self.assertIsNotNone(ok)
        self.assertEqual(ok["status"], "observed")
        self.assertIn("fincanı", ok["explanation"])

        # 2) Düşük güven (<0.70) -> güvenli çekinme (uncertain)
        unc = interpret_d04_vlm_response(
            {
                "visible_objects": ["cup", "doll"],
                "interaction_type": "pretend_feeding",
                "target": "doll_mouth",
                "confidence": 0.54,
                "evidence_frame_indices": [2],
                "reason_tr": "Kısmi hareket göründü ancak bulanık.",
            },
            window_start_s=38.0,
            window_end_s=43.0,
            frame_times_s=[38.6, 39.9, 41.1, 42.4],
            trigger="focused_play_motion",
            vlm_model="ollama:qwen2.5vl:3b",
        )
        self.assertIsNotNone(unc)
        self.assertEqual(unc["status"], "uncertain")

        # 3) Sembolik nesne yok, yalnızca araba/kalem (Mert gibi) -> None (ASLA yanlış Kırmızı yok!)
        none_res = interpret_d04_vlm_response(
            {
                "visible_objects": ["toy_car", "paper"],
                "interaction_type": "functional_manipulation",
                "target": "table_floor",
                "confidence": 0.90,
                "evidence_frame_indices": [1, 2],
                "reason_tr": "Çocuk yalnızca oyuncak arabayı masada sürüyor.",
            },
            window_start_s=20.0,
            window_end_s=25.0,
            frame_times_s=[20.6, 21.9, 23.1, 24.4],
            trigger="focused_play_motion",
            vlm_model="ollama:qwen2.5vl:3b",
        )
        self.assertIsNone(none_res)

        # 4) Tanı dili güvenlik filtresi ("otizm" geçen metni reddedip temiz yedeğe düşer)
        sanitized = interpret_d04_vlm_response(
            {
                "visible_objects": ["baby_doll", "toy_cup"],
                "interaction_type": "pretend_feeding",
                "target": "doll_mouth",
                "confidence": 0.85,
                "evidence_frame_indices": [1, 2],
                "reason_tr": "Bu davranış çocuğun otizm olmadığını kanıtlar.",
            },
            window_start_s=38.0,
            window_end_s=43.0,
            frame_times_s=[38.6, 39.9, 41.1, 42.4],
            trigger="focused_play_motion",
            vlm_model="ollama:qwen2.5vl:3b",
        )
        self.assertEqual(sanitized["status"], "observed")
        self.assertNotIn("otizm", sanitized["explanation"].lower())

    def test_evaluate_d04_vlm_end_to_end_with_mock_runner(self):
        import os, tempfile, cv2
        from research.analysis.d04_vlm import evaluate_d04_vlm
        from research.analysis.evaluators import CardFinding

        with tempfile.TemporaryDirectory() as td:
            src = os.path.join(td, "d04.mp4")
            vw = cv2.VideoWriter(src, cv2.VideoWriter_fourcc(*"mp4v"), 10.0, (480, 270))
            for _ in range(120):
                vw.write(np.full((270, 480, 3), 130, dtype=np.uint8))
            vw.release()

            child = PersonTrack("child", "child", (0.35, 0.35, 0.55, 0.60), [], 48)
            tr = SceneTrackingResult("ok", "test", 480, 270, 10.0, 12.0, 4.0, 48, child, [], [child])
            existing = [CardFinding("D01", "İsme", "observed", 1.0, 4.0)]
            words = [{"word": "bebeğe", "start_s": 6.0, "end_s": 6.4}]

            def fake_vlm(jpegs, times):
                self.assertEqual(len(jpegs), 4)
                return {
                    "visible_objects": ["baby_doll", "toy_cup"],
                    "interaction_type": "pretend_feeding",
                    "target": "doll_mouth",
                    "confidence": 0.88,
                    "evidence_frame_indices": [1, 2, 3],
                    "reason_tr": "Çocuk oyuncak fincanı bebeğin ağzına götürerek içirme taklidi yaptı.",
                }

            f, summary = evaluate_d04_vlm(
                src, tr, None, [], existing, speech_words=words, vlm_fn=fake_vlm
            )
            self.assertIsNotNone(f)
            self.assertEqual(f.code, "D04")
            self.assertEqual(f.status, "observed")
            self.assertEqual(summary["status"], "ok")

    def test_rtmw_keypoint_normalization_preserves_hand_landmarks_and_filters_low_scores(self):
        from research.analysis.pose_tracker import rtmw_keypoints_to_coco133

        kps = np.zeros((133, 2), dtype=np.float32)
        kps[99] = (320.0, 210.0)   # sol işaret parmağı ucu
        kps[120] = (410.0, 200.0)  # sağ işaret parmağı ucu
        scores = np.full(133, 0.85, dtype=np.float32)
        scores[120] = 0.12         # düşük güven -> NaN olmalı
        out = rtmw_keypoints_to_coco133(kps, scores, min_score=0.30)
        self.assertEqual(out.shape, (133, 2))
        self.assertAlmostEqual(float(out[99, 0]), 320.0, places=1)
        self.assertTrue(np.isnan(out[120, 0]))

    def test_setup_local_models_inspect_returns_all_9_entries(self):
        from research.analysis.setup_local_models import inspect_local_models

        items = inspect_local_models()
        self.assertEqual(len(items), 9)
        ids = {it["id"] for it in items}
        self.assertTrue({"face_landmarker", "page_gaze", "repnet360", "grounding_dino", "ollama_vlm", "rtmw_wholebody"} <= ids)


class TestMicroscopicAuditFixes(unittest.TestCase):
    def test_portrait_9x16_smartphone_child_accepted_while_selfie_rejected_and_annotated_scaled(self):
        import os, tempfile, av, cv2

        # 1) 480x854 dikey telefon videosunda 115 px çocuk yüzü (115 / 854 = 0.135 <= 0.22) kabul edilmeli
        c_obs = [FaceObservation(i, i * 0.25, (0.38, 0.52, 0.62, 0.72), 115.0, yaw_deg=5.0, pitch_deg=10.0) for i in range(24)]
        c_track = PersonTrack("child", "child", (0.38, 0.52, 0.62, 0.72), c_obs, 24)
        tr_portrait = SceneTrackingResult("single_person_assumed_child", "1 face", 480, 854, 24.0, 6.0, 4.0, 24, c_track, [], [c_track])
        rep_ok = check_observation_relevance(tr_portrait)
        self.assertTrue(rep_ok.valid)

        # Aynı 480x854 dikey videoda 230 px yakın çekim yetişkin selfie (230 / 854 = 0.269 > 0.22) reddedilmeli
        s_obs = [FaceObservation(i, i * 0.25, (0.20, 0.25, 0.75, 0.65), 230.0) for i in range(24)]
        s_track = PersonTrack("child", "child", (0.20, 0.25, 0.75, 0.65), s_obs, 24)
        tr_selfie = SceneTrackingResult("single_person_assumed_child", "1 face", 480, 854, 24.0, 6.0, 4.0, 24, s_track, [], [s_track])
        rep_selfie = check_observation_relevance(tr_selfie)
        self.assertFalse(rep_selfie.valid)
        self.assertEqual(rep_selfie.code, "no_child_detected")

        # 2) 1080x1920 dikey video annotated_video.py içinde uzun kenarı <=854 (480x854) olacak şekilde ölçeklenmeli
        with tempfile.TemporaryDirectory() as td:
            src = os.path.join(td, "portrait_1080x1920.mp4")
            out = os.path.join(td, "portrait_annotated.mp4")
            vw = cv2.VideoWriter(src, cv2.VideoWriter_fourcc(*"mp4v"), 12.0, (1080, 1920))
            for _ in range(12):
                vw.write(np.full((1920, 1080, 3), 100, dtype=np.uint8))
            vw.release()
            tr_hd = SceneTrackingResult("ok", "t", 1080, 1920, 12.0, 1.0, 4.0, 12, c_track, [], [c_track])
            p = render_annotated_video(src, tr_hd, {"speech": {"stimuli": []}, "findings": []}, out)
            with av.open(str(p)) as container:
                vs = container.streams.video[0]
                self.assertEqual(vs.width, 480)
                self.assertEqual(vs.height, 854)

    def test_silent_no_audio_stream_video_returns_no_audio_without_crashing(self):
        import os, tempfile, cv2
        from unittest.mock import patch
        from research.analysis.audio_events import extract_speech_events

        with tempfile.TemporaryDirectory() as td:
            fake_model_dir = os.path.join(td, "whisper_dir")
            os.makedirs(fake_model_dir)
            silent_mp4 = os.path.join(td, "silent.mp4")
            vw = cv2.VideoWriter(silent_mp4, cv2.VideoWriter_fourcc(*"mp4v"), 10.0, (320, 240))
            for _ in range(10):
                vw.write(np.zeros((240, 320, 3), dtype=np.uint8))
            vw.release()

            class _RaisingWhisper:
                def __init__(self, *args, **kwargs):
                    pass

                def transcribe(self, *args, **kwargs):
                    raise ValueError("No audio stream found in container")

            import sys, types
            fw_mod = types.ModuleType("faster_whisper")
            fw_mod.WhisperModel = _RaisingWhisper
            fw_audio = types.ModuleType("faster_whisper.audio")
            fw_audio.decode_audio = lambda *a, **kw: (_ for _ in ()).throw(ValueError("No audio stream found in container"))
            fw_mod.audio = fw_audio
            with patch.dict(sys.modules, {"faster_whisper": fw_mod, "faster_whisper.audio": fw_audio}):
                res = extract_speech_events(silent_mp4, fake_model_dir, device="cuda")
            self.assertEqual(res["status"], "no_audio")
            self.assertEqual(res["words"], [])
            self.assertEqual(res["stimuli"], [])

    def test_card_finding_json_safe_handles_numpy_scalars_and_nan(self):
        import json
        from research.analysis.evaluators import CardFinding

        f = CardFinding(
            code="D01",
            name="İsme Tepki",
            status="observed",
            start_s=np.float32(2.345),
            end_s=np.float64(5.678),
            latency_s=np.float32(1.1),
            confidence=np.float32(0.85),
            metrics={
                "flag": np.bool_(True),
                "count": np.int64(4),
                "score": np.float32(0.75),
                "bad_nan": float("nan"),
                "bad_np_inf": np.float64("inf"),
                "arr": np.array([1.0, np.nan, 3.0], dtype=np.float32),
            },
        )
        dumped = json.dumps(f.to_dict(), allow_nan=False)
        parsed = json.loads(dumped)
        self.assertIs(parsed["metrics"]["flag"], True)
        self.assertEqual(parsed["metrics"]["count"], 4)
        self.assertIsNone(parsed["metrics"]["bad_nan"])
        self.assertIsNone(parsed["metrics"]["bad_np_inf"])
        self.assertEqual(parsed["metrics"]["arr"], [1.0, None, 3.0])

    def test_d07_flushes_adult_smile_continuing_to_end_of_clip(self):
        # Yetişkin 7.0 sn'den klibin sonuna (10.0 sn) kadar aralıksız gülümsüyor, çocuk 8.0 sn'de karşılık veriyor
        a_obs = [
            FaceObservation(i * 6, i * 0.25, (0.2, 0.15, 0.3, 0.28), 52.0, smile_score=(0.78 if i * 0.25 >= 7.0 else 0.10))
            for i in range(41)
        ]
        c_obs = [
            FaceObservation(i * 6, i * 0.25, (0.45, 0.35, 0.55, 0.48), 48.0, yaw_deg=0.0, smile_score=(0.55 if i * 0.25 >= 7.75 else 0.08))
            for i in range(41)
        ]
        child = PersonTrack("child", "child", (0.45, 0.35, 0.55, 0.48), c_obs, 41)
        adult = PersonTrack("adult_1", "adult", (0.2, 0.15, 0.3, 0.28), a_obs, 41)
        tr = SceneTrackingResult("ok", "t", 854, 480, 24.0, 10.0, 4.0, 41, child, [adult], [child, adult])
        f = evaluate_d07(tr, stimuli=[])
        self.assertIsNotNone(f)
        self.assertEqual(f.status, STATUS_OBSERVED)

    def test_d04_temporal_grid_strict_material_guard_and_gdino_label_cleanup(self):
        import cv2
        from research.analysis.d04_vlm import _compose_temporal_grid_jpeg, interpret_d04_vlm_response
        from research.analysis.object_verifier import _clean_gdino_label

        # 1) 4 kareden 2x2 zaman ızgarası tek JPEG'e birleştirilmeli
        jpegs = []
        for val in (60, 110, 160, 210):
            ok, buf = cv2.imencode(".jpg", np.full((180, 240, 3), val, dtype=np.uint8))
            self.assertTrue(ok)
            jpegs.append(buf.tobytes())
        grid = _compose_temporal_grid_jpeg(jpegs, [10.0, 12.0, 14.0, 16.0])
        dec = cv2.imdecode(np.frombuffer(grid, dtype=np.uint8), cv2.IMREAD_COLOR)
        self.assertIsNotNone(dec)
        self.assertGreater(dec.shape[0], 300)
        self.assertGreater(dec.shape[1], 400)

        # 2) Sembolik oyun nesnesi yoksa (yalnızca araba + kâğıt) model hayali eylem tahmin etse bile None dönmeli
        false_pos = interpret_d04_vlm_response(
            {
                "visible_objects": ["red toy car", "white paper"],
                "held_object": "red toy car",
                "interaction_type": "pretend_drinking",
                "target": "child_mouth",
                "confidence": 0.92,
                "evidence_frame_indices": [1, 2, 3],
                "reason_tr": "Kısa nesnel Türkçe görsel özet.",
            },
            window_start_s=10.0,
            window_end_s=17.0,
            frame_times_s=[10.5, 12.5, 14.5, 16.5],
            trigger="focused_play_motion",
            vlm_model="ollama:qwen2.5vl:3b",
        )
        self.assertIsNone(false_pos)

        # 3) Placeholder yankısı ("Kısa nesnel Türkçe görsel özet.") temiz Türkçe yedek metinle değiştirilmeli
        real_d04 = interpret_d04_vlm_response(
            {
                "visible_objects": ["baby doll", "toy cup"],
                "held_object": "toy cup",
                "interaction_type": "pretend_feeding",
                "target": "doll_mouth",
                "confidence": 0.88,
                "evidence_frame_indices": [1, 2, 3],
                "reason_tr": "Kısa nesnel Türkçe görsel özet.",
            },
            window_start_s=76.5,
            window_end_s=83.5,
            frame_times_s=[77.2, 79.0, 80.8, 82.6],
            trigger="focused_play_motion",
            vlm_model="ollama:qwen2.5vl:3b",
        )
        self.assertIsNotNone(real_d04)
        self.assertEqual(real_d04["status"], "observed")
        self.assertNotIn("Kısa nesnel Türkçe görsel özet", real_d04["explanation"])
        self.assertIn("oyuncak bebek", real_d04["explanation"])

        # 4) Grounding DINO birleşik etiket sadeleştirme
        self.assertEqual(_clean_gdino_label("a plastic bin a container"), "a plastic bin")
        self.assertEqual(_clean_gdino_label("a red toy car."), "a red toy car")

    def test_d04_rejects_prompt_echo_and_d09_accepts_high_contrast_single_drop(self):
        from research.analysis.d04_vlm import interpret_d04_vlm_response

        # 1) 6+ nesneli şablon kopyası (biberon+kaşık+telefon) reddedilmeli
        echo = interpret_d04_vlm_response(
            {
                "visible_objects": ["toy cup", "toy mug", "toy bottle", "toy spoon", "toy phone", "toy doll"],
                "held_object": "toy doll",
                "interaction_type": "pretend_caring",
                "target": "child_mouth",
                "confidence": 0.90,
                "evidence_frame_indices": [1, 2, 3],
            },
            window_start_s=31.5,
            window_end_s=38.5,
            frame_times_s=[32.0, 34.0, 36.0, 38.0],
            trigger="focused_play_motion",
            vlm_model="ollama:qwen2.5vl:3b",
        )
        self.assertIsNone(echo)

        # 2) Yüksek kontrastlı kalıcı tek blok bırakma (d_post=52.9, d_late=58.7, glob=11.4, ratio=4.64) kabul edilmeli
        hc = [{"t0": 118.7, "t1": 120.2, "xy": (552.0, 346.0), "withdrew": True, "d_post": 52.9, "d_late": 58.7, "glob": 11.4}]
        cl = _cluster_d09_visits(hc)
        self.assertIsNotNone(cl)
        self.assertEqual(len(cl), 1)

        # 3) D07: önceden yere bakarak gülümseyen epizod yerine nötrden başlayıp yetişkine dönen epizod seçilmeli
        a_obs = []
        c_obs = []
        for i in range(120):
            t = i * 0.25  # 0..30s
            # Ep1 (8..10s): yetişkin gülümsüyor (0.85), ama çocuk 4s'den beri zaten yere bakarak gülümsüyor
            # Ep2 (20..22s): yetişkin gülümsüyor (0.76), çocuk 18s'de nötr->yetişkine dönüyor (-45°) ve gülümsüyor
            a_sm = 0.85 if 8.0 <= t <= 10.0 else (0.76 if 20.0 <= t <= 22.0 else 0.05)
            if 4.0 <= t <= 11.0:
                c_sm, c_yaw, c_pitch = 0.85, -8.0, 21.0
            elif 18.5 <= t <= 22.5:
                c_sm = 0.02 if t < 19.25 else 0.82
                c_yaw = -45.0 if t < 20.5 else -12.0
                c_pitch = 6.0 if t < 20.5 else 10.0
            else:
                c_sm, c_yaw, c_pitch = 0.02, 0.0, 12.0
            a_obs.append(FaceObservation(i * 6, t, (0.18, 0.25, 0.28, 0.38), 50.0, smile_score=a_sm))
            c_obs.append(FaceObservation(i * 6, t, (0.45, 0.35, 0.55, 0.48), 46.0, yaw_deg=c_yaw, pitch_deg=c_pitch, smile_score=c_sm))
        child = PersonTrack("child", "child", (0.45, 0.35, 0.55, 0.48), c_obs, 120)
        adult = PersonTrack("adult_1", "adult", (0.18, 0.25, 0.28, 0.38), a_obs, 120)
        tr = SceneTrackingResult("ok", "t", 854, 480, 24.0, 30.0, 4.0, 120, child, [adult], [child, adult])
        f7 = evaluate_d07(tr, stimuli=[])
        self.assertIsNotNone(f7)
        self.assertEqual(f7.status, STATUS_OBSERVED)
        self.assertGreaterEqual(f7.start_s, 18.0)

    def test_audio_recovers_short_voiced_name_and_blocks_youtube_hallucinations(self):
        from types import SimpleNamespace
        from research.analysis.audio_events import (
            SpeechStimulus,
            WordToken,
            classify_speech_stimuli,
            filter_whisper_segments,
            refine_stimuli_onsets,
        )

        # 1) Temiz konuşmada kısa 3 harfli ad ("Ella." prob=0.33, no_speech=0.02, avg_logprob=-1.05) kabul edilmeli
        segs = [
            SimpleNamespace(
                no_speech_prob=0.02,
                avg_logprob=-1.05,
                words=[SimpleNamespace(start=2.3, end=2.65, probability=0.33, word=" Ella.")],
            ),
            # YouTube halüsinasyonu ("abone" prob=0.51) isim sayılmamalı
            SimpleNamespace(
                no_speech_prob=0.05,
                avg_logprob=-0.80,
                words=[SimpleNamespace(start=5.1, end=5.6, probability=0.51, word=" abone")],
            ),
            # Düşük logprob gürültüsü (-1.58) elenmeli
            SimpleNamespace(
                no_speech_prob=0.08,
                avg_logprob=-1.58,
                words=[SimpleNamespace(start=10.0, end=10.4, probability=0.45, word=" Yağmur.")],
            ),
        ]
        toks = filter_whisper_segments(segs, duration_s=30.0)
        norms = [t.norm for t in toks]
        self.assertIn("ella", norms)
        self.assertNotIn("yağmur", norms)

        stim = classify_speech_stimuli(toks)
        d01_texts = [s.text for s in stim if s.card_id == "D01"]
        self.assertEqual(d01_texts, ["Ella."])

        # 2) Sessiz PCM üzerinde düşük güvenli (prob<0.55) bilinmeyen D01 adayı call_onset doğrulayamazsa elenmeli
        silent_pcm = np.zeros(16000 * 6, dtype=np.float32)
        refined = refine_stimuli_onsets(
            [SpeechStimulus("D01", 2.3, 2.65, "Ella.", 0.33)],
            silent_pcm,
            sr=16000,
        )
        self.assertEqual(refined, [])

    def test_vlm_verifier_d06_d07_d08_d09_d10_contracts_and_empty_box_guard(self):
        from pathlib import Path
        import tempfile
        import cv2
        from research.analysis.vlm_verifier import (
            verify_d06_adult_clapping_vlm,
            verify_d07_reciprocal_smile_vlm,
            verify_d08_handover_vlm,
            verify_d09_container_drop_vlm,
            verify_d10_scribble_vlm,
        )

        with tempfile.TemporaryDirectory() as td:
            vpath = Path(td) / "tiny.mp4"
            wr = cv2.VideoWriter(str(vpath), cv2.VideoWriter_fourcc(*"mp4v"), 10.0, (160, 120))
            fr = np.full((120, 160, 3), 200, dtype=np.uint8)
            for _ in range(30):
                wr.write(fr)
            wr.release()

            # D06: kutu açma sahte alkışı reddedilmeli
            v6 = verify_d06_adult_clapping_vlm(
                vpath,
                [0.2, 0.8, 1.4, 2.0],
                (0, 0, 160, 120),
                vlm_fn=lambda j, t: {"adult_clapping": False, "adult_hands_activity": "opening_box", "confidence": 0.92},
            )
            self.assertIsNotNone(v6)
            self.assertFalse(v6["adult_clapping"])

            # D07: yan-profil karşılıklı gülümseme onayı
            v7 = verify_d07_reciprocal_smile_vlm(
                vpath,
                [0.2, 0.8, 1.4, 2.0],
                (0, 0, 160, 120),
                vlm_fn=lambda j, t: {
                    "adult_smiling_at_child": True,
                    "child_looking_at_adult": True,
                    "child_smiling_back": True,
                    "confidence": 0.88,
                },
            )
            self.assertTrue(v7["confirmed"])

            # D08: el-ele teslim onayı
            v8 = verify_d08_handover_vlm(
                vpath,
                [0.2, 0.8, 1.4, 2.0],
                "Arabayı bana ver",
                vlm_fn=lambda j, t: {"child_handed_object_to_adult": True, "object_transferred": "car", "confidence": 0.9},
            )
            self.assertTrue(v8["confirmed"])

            # D09: summary_en içinde "container is empty" geçen çelişkili VLM yanıtı reddedilmeli
            v9 = verify_d09_container_drop_vlm(
                vpath,
                [0.2, 0.8, 1.4, 2.0],
                (0, 0, 160, 120),
                vlm_fn=lambda j, t: {
                    "action": "placed_object_into_container",
                    "new_object_inside_after": True,
                    "confidence": 0.90,
                    "summary_en": "The teddy bear was lifted. The container is empty in the final frame.",
                },
            )
            self.assertFalse(v9["confirmed"])
            self.assertTrue(v9["rejected"])

            # D10: oyuncak araba veya kitap sayfası reddedilmeli, karalama onaylanmalı
            v10_rej = verify_d10_scribble_vlm(
                vpath,
                [0.2, 0.8, 1.4, 2.0],
                (0, 0, 160, 120),
                vlm_fn=lambda j, t: {
                    "is_drawing_paper": True,
                    "drawn_scribble_marks_visible_at_end": False,
                    "change_cause": "toy_or_car_on_paper",
                    "confidence": 0.9,
                },
            )
            self.assertTrue(v10_rej["rejected"])
            v10_ok = verify_d10_scribble_vlm(
                vpath,
                [0.2, 0.8, 1.4, 2.0],
                (0, 0, 160, 120),
                vlm_fn=lambda j, t: {
                    "is_drawing_paper": True,
                    "drawn_scribble_marks_visible_at_end": True,
                    "change_cause": "crayon_or_pencil_scribble",
                    "confidence": 0.9,
                },
            )
            self.assertTrue(v10_ok["confirmed"])

    def test_d06_vlm_vetoes_fake_adult_clapping_and_recovers_child_imitation(self):
        from pathlib import Path
        import tempfile
        import cv2
        from research.analysis.pose_tracker import PoseTrackResult

        fps = 12.0
        n = int(12.0 * fps)
        adult = np.full((n, 133, 2), np.nan, dtype=np.float32)
        child = np.full((n, 133, 2), np.nan, dtype=np.float32)
        for i in range(n):
            adult[i, 5], adult[i, 6] = (140, 100), (220, 100)
            adult[i, 11], adult[i, 12] = (145, 220), (215, 220)
            adult[i, 7], adult[i, 8] = (130, 155), (230, 155)
            child[i, 5], child[i, 6] = (440, 160), (490, 160)
            child[i, 11], child[i, 12] = (445, 240), (485, 240)
            child[i, 7], child[i, 8] = (430, 200), (500, 200)
            child[i, 9], child[i, 10] = (450, 235), (480, 235)
            # Yetişkin 1.0–2.4 sn arasında el çırpıyor gibi görünür (salınım)
            t = i / fps
            if 1.0 <= t <= 2.4:
                d = 35.0 if (i % 4 < 2) else 6.0
                adult[i, 9], adult[i, 10] = (180 - d, 145), (180 + d, 145)
            else:
                adult[i, 9], adult[i, 10] = (145, 215), (215, 215)

        pt = PoseTrackResult(fps=fps, sample_fps=fps, frame_count=n, child=child, adults=[adult], adult_anchors_x=[0.28])
        c_obs = [FaceObservation(i, i / 4.0, (0.65, 0.28, 0.78, 0.45), 40.0) for i in range(48)]
        ch_t = PersonTrack("child", "child", (0.65, 0.28, 0.78, 0.45), c_obs, 48)
        tr = SceneTrackingResult("ok", "t", 640, 360, fps, 12.0, 4.0, 48, ch_t, [], [ch_t])

        with tempfile.TemporaryDirectory() as td:
            vpath = Path(td) / "d06.mp4"
            wr = cv2.VideoWriter(str(vpath), cv2.VideoWriter_fourcc(*"mp4v"), 12.0, (640, 360))
            fr = np.full((360, 640, 3), 180, dtype=np.uint8)
            for _ in range(n):
                wr.write(fr)
            wr.release()

            # 1) VLM yetişkinin el çırpmadığını (kutu açma) söylerse sahte Kırmızı yerine None dönmeli!
            vetoed = evaluate_d06(
                tr,
                pt,
                video_path=vpath,
                vlm_adult_fn=lambda j, t: {"adult_clapping": False, "adult_hands_activity": "opening_box", "confidence": 0.9},
            )
            self.assertIsNone(vetoed)

            # 2) VLM hem yetişkin hem çocuk el çırpmasını doğrularsa observed dönmeli!
            recovered = evaluate_d06(
                tr,
                pt,
                video_path=vpath,
                vlm_adult_fn=lambda j, t: {"adult_clapping": True, "adult_hands_activity": "clapping", "confidence": 0.95},
                vlm_child_fn=lambda j, t: {"child_clapping": True, "child_hands_activity": "clapping", "confidence": 0.92},
            )
            self.assertIsNotNone(recovered)
            self.assertEqual(recovered.status, STATUS_OBSERVED)

    def test_d10_child_visit_filter_and_final_continuous_run_onset(self):
        from pathlib import Path
        import tempfile
        import cv2
        from research.analysis.pose_tracker import PoseTrackResult

        fps = 4.0
        dur = 20.0
        n = int(fps * dur)
        # 640x360 karede iki beyaz dikdörtgen: solda anne kitabı (40..130, 220..265), ortada gerçek kâğıt (270..400, 285..335)
        with tempfile.TemporaryDirectory() as td:
            vpath = Path(td) / "d10_book_vs_paper.mp4"
            wr = cv2.VideoWriter(str(vpath), cv2.VideoWriter_fourcc(*"mp4v"), fps, (640, 360))
            for i in range(n):
                t = i / fps
                fr = np.full((360, 640, 3), (90, 110, 120), dtype=np.uint8)
                # Anne kitabı (t>=4s'de sayfa çevrilmiş gibi renk değişir)
                book_col = (245, 245, 245) if t < 4.0 else (120, 120, 200)
                cv2.rectangle(fr, (40, 220), (130, 265), book_col, -1)
                # Gerçek beyaz kâğıt: t=5..7s'de geçici araba geçer, sonra temizlenir, t>=14s'de kalıcı kırmızı karalama!
                cv2.rectangle(fr, (270, 285), (400, 335), (248, 248, 248), -1)
                if 5.0 <= t <= 7.0:
                    cv2.rectangle(fr, (295, 295), (345, 325), (200, 80, 40), -1)
                if t >= 14.0:
                    cv2.line(fr, (290, 300), (370, 325), (30, 30, 220), 6)
                    cv2.line(fr, (295, 322), (375, 298), (30, 30, 220), 6)
                wr.write(fr)
            wr.release()

            # Çocuk bileği YALNIZCA ortadaki gerçek kâğıda (x=330, y=310) t=13..19s arasında yaklaşıyor (anne kitabına hiç gitmiyor!)
            child_p = np.full((n, 133, 2), np.nan, dtype=np.float32)
            for i in range(n):
                t = i / fps
                child_p[i, 5], child_p[i, 6] = (300, 160), (360, 160)
                child_p[i, 11], child_p[i, 12] = (305, 230), (355, 230)
                if 13.0 <= t <= 19.0:
                    child_p[i, 9], child_p[i, 10] = (325, 308), (340, 312)
                else:
                    child_p[i, 9], child_p[i, 10] = (320, 210), (345, 210)
            pt = PoseTrackResult(fps=fps, sample_fps=fps, frame_count=n, child=child_p, adults=[], adult_anchors_x=[])
            ch = PersonTrack("child", "child", (0.45, 0.25, 0.56, 0.40), [], n)
            tr = SceneTrackingResult("ok", "t", 640, 360, fps, dur, fps, n, ch, [], [ch])

            f10 = evaluate_d10(
                vpath,
                tr,
                pose_tracks=pt,
                paper_boxes_gdino=[[268.0, 283.0, 402.0, 337.0]],
                sample_interval_s=1.0,
            )
            self.assertIsNotNone(f10)
            self.assertEqual(f10.status, STATUS_OBSERVED)
            # Anne kitabı (4s) ve geçici araba (5-7s) atlanıp gerçek karalama başlangıcı (>=12.5s) bulunmalı!
            self.assertGreaterEqual(f10.start_s, 12.5)
            self.assertGreater(f10.metrics["paper_box_px"][0], 200)

            # VLM olumsuz yanıtta confidence=0.0 veya object_type='wooden_cube_or_block' döndürdüğünde
            # yüksek mürekkep oranında bile sahte D10 kesinlikle veto edilmeli!
            f10_veto_zero = evaluate_d10(
                vpath,
                tr,
                pose_tracks=pt,
                paper_boxes_gdino=[[268.0, 283.0, 402.0, 337.0]],
                sample_interval_s=1.0,
                vlm_fn=lambda j, t: {
                    "object_type": "stuffed_plush_toy",
                    "is_drawing_paper": False,
                    "drawn_scribble_marks_visible_at_end": False,
                    "change_cause": "no_change",
                    "confidence": 0.0,
                },
            )
            self.assertIsNone(f10_veto_zero)

            f10_veto_cube = evaluate_d10(
                vpath,
                tr,
                pose_tracks=pt,
                paper_boxes_gdino=[[268.0, 283.0, 402.0, 337.0]],
                sample_interval_s=1.0,
                vlm_fn=lambda j, t: {
                    "object_type": "wooden_cube_or_block",
                    "is_drawing_paper": True,
                    "drawn_scribble_marks_visible_at_end": True,
                    "change_cause": "crayon_or_pencil_scribble",
                    "confidence": 0.9,
                },
            )
            self.assertIsNone(f10_veto_cube)

    def test_d01_delayed_single_call_response_marked_uncertain_yellow(self):
        # Çocuk seslenmeden 6.25 sn sonra yetişkine doğru dönüp sabitleniyor -> Sarı (uncertain) + delayed_response=True
        # Ters yöne geç dönüşte ise hâlâ Kırmızı (not_observed) kalmalı!
        obs_toward = []
        obs_away = []
        for i in range(48):  # 0.0 .. 11.75s at 4 fps
            t = i * 0.25
            yaw_t = -28.0 if t >= 7.25 else 0.0  # yetişkin solda (x=0.20 < child 0.50 -> -yaw)
            yaw_a = 28.0 if t >= 7.25 else 0.0   # ters yön (+yaw)
            obs_toward.append(FaceObservation(i * 6, t, (0.45, 0.40, 0.55, 0.52), 50.0, yaw_deg=yaw_t, pitch_deg=0.0, roll_deg=0.0))
            obs_away.append(FaceObservation(i * 6, t, (0.45, 0.40, 0.55, 0.52), 50.0, yaw_deg=yaw_a, pitch_deg=0.0, roll_deg=0.0))

        adult = PersonTrack("adult_1", "adult", (0.15, 0.20, 0.25, 0.35), obs_toward[:30], 48)
        stim = [SpeechStimulus("D01", 1.0, 1.4, "Mert.", 0.95)]

        ch_t = PersonTrack("child", "child", (0.45, 0.40, 0.55, 0.52), obs_toward, 48)
        tr_t = SceneTrackingResult("ok", "test", 854, 480, 24.0, 12.0, 4.0, 48, ch_t, [adult], [ch_t, adult])
        f_delayed = evaluate_d01(tr_t, stim)
        self.assertIsNotNone(f_delayed)
        self.assertEqual(f_delayed.status, STATUS_UNCERTAIN)
        self.assertTrue(f_delayed.metrics.get("delayed_response"))
        self.assertIsNotNone(f_delayed.latency_s)
        self.assertGreater(f_delayed.latency_s, 5.0)

        ch_a = PersonTrack("child", "child", (0.45, 0.40, 0.55, 0.52), obs_away, 48)
        tr_a = SceneTrackingResult("ok", "test", 854, 480, 24.0, 12.0, 4.0, 48, ch_a, [adult], [ch_a, adult])
        f_opp = evaluate_d01(tr_a, stim)
        self.assertIsNotNone(f_opp)
        self.assertEqual(f_opp.status, STATUS_NOT_OBSERVED)

    def test_d07_no_false_red_when_child_never_looked_at_smiling_adult(self):
        # 1) Yetişkin sağda gülümsüyor, çocuk hep yere/masaya bakıyor (yaw=0, pitch=22 -> social_engaged=False)
        #    -> Görmediği gülümseme için yanlış Kırmızı (not_observed) değil None dönmeli!
        a_obs = [
            FaceObservation(i * 6, i * 0.25, (0.65, 0.20, 0.78, 0.35), 50.0, smile_score=(0.84 if i * 0.25 >= 4.0 else 0.05))
            for i in range(32)
        ]
        c_down = [
            FaceObservation(i * 6, i * 0.25, (0.20, 0.38, 0.32, 0.52), 48.0, yaw_deg=2.0, pitch_deg=22.0, smile_score=0.01)
            for i in range(32)
        ]
        tr_down = SceneTrackingResult(
            "ok", "test", 854, 480, 24.0, 8.0, 4.0, 32,
            PersonTrack("child", "child", (0.20, 0.38, 0.32, 0.52), c_down, 32),
            [PersonTrack("adult_1", "adult", (0.65, 0.20, 0.78, 0.35), a_obs, 32)],
            [],
        )
        self.assertIsNone(evaluate_d07(tr_down, stimuli=[]))

        # 2) Çocuk yetişkine doğru dönüp baktığı halde (yaw=+24, pitch=0 -> social_engaged=True) hiç gülümsemiyorsa -> Kırmızı!
        c_look = [
            FaceObservation(i * 6, i * 0.25, (0.20, 0.38, 0.32, 0.52), 48.0, yaw_deg=24.0, pitch_deg=0.0, smile_score=0.01)
            for i in range(32)
        ]
        tr_look = SceneTrackingResult(
            "ok", "test", 854, 480, 24.0, 8.0, 4.0, 32,
            PersonTrack("child", "child", (0.20, 0.38, 0.32, 0.52), c_look, 32),
            [PersonTrack("adult_1", "adult", (0.65, 0.20, 0.78, 0.35), a_obs, 32)],
            [],
        )
        f_red = evaluate_d07(tr_look, stimuli=[])
        self.assertIsNotNone(f_red)
        self.assertEqual(f_red.status, STATUS_NOT_OBSERVED)

    def test_mediapipe_buffer_loading_supports_turkish_unicode_path(self):
        import tempfile
        from pathlib import Path
        from research.analysis.person_tracker import load_mediapipe_base_options

        with tempfile.TemporaryDirectory() as td:
            tr_dir = Path(td) / "Ekran Kayıtları" / "Çözüm"
            tr_dir.mkdir(parents=True)
            model_file = tr_dir / "sahte_model.task"
            payload = b"MP_TASK_BYTES_TURKCE_YOL_TESTI"
            model_file.write_bytes(payload)
            opts = load_mediapipe_base_options(model_file)
            self.assertEqual(opts.model_asset_buffer, payload)
            self.assertFalse(opts.model_asset_path)

    def test_pillarbox_and_black_title_card_detection(self):
        import tempfile
        from pathlib import Path
        import cv2
        from research.analysis.person_tracker import (
            DISCOVERY_TILES,
            detect_content_region_and_start,
            map_tiles_to_content_region,
        )

        with tempfile.TemporaryDirectory() as td:
            vpath = Path(td) / "pillarbox_intro.mp4"
            fps = 10.0
            w, h = 320, 180
            wr = cv2.VideoWriter(str(vpath), cv2.VideoWriter_fourcc(*"mp4v"), fps, (w, h))
            # İlk 2.0 sn siyah başlık kartı, sonraki 6.0 sn ortada %40 genişliğinde içerik (%60 pillarbox)
            for i in range(80):
                fr = np.zeros((h, w, 3), dtype=np.uint8)
                if i >= 20:
                    cv2.rectangle(fr, (96, 10), (224, 170), (140, 160, 180), -1)
                wr.write(fr)
            wr.release()

            cap = cv2.VideoCapture(str(vpath))
            try:
                start_s, box = detect_content_region_and_start(cap, fps, 8.0)
            finally:
                cap.release()
            self.assertGreaterEqual(start_s, 1.5)
            self.assertLessEqual(start_s, 2.6)
            self.assertGreater(box[0], 0.20)
            self.assertLess(box[2], 0.80)
            mapped = map_tiles_to_content_region(DISCOVERY_TILES, box)
            self.assertTrue(all(t[0] >= box[0] - 1e-6 and t[2] <= box[2] + 1e-6 for t in mapped))

    def test_single_person_cluster_merges_moving_infant_without_fake_adult(self):
        from research.analysis.person_tracker import cluster_discovery_faces

        # Hiçbir tek karede aynı anda 2 yüz yok (max_concurrent=1), ama bebek soldan sağa hareket etmiş
        dets_single = [
            [FaceObservation(0, 0.0, (0.20, 0.45, 0.30, 0.58), 48.0)],
            [FaceObservation(12, 0.5, (0.22, 0.46, 0.32, 0.59), 48.0)],
            [FaceObservation(24, 1.0, (0.55, 0.44, 0.65, 0.57), 48.0)],
            [FaceObservation(36, 1.5, (0.56, 0.45, 0.66, 0.58), 48.0)],
        ]
        anchors_single = cluster_discovery_faces(dets_single)
        self.assertEqual(len(anchors_single), 1)

        # Aynı karede 2 yüz varsa (max_concurrent=2) iki ayrı kişi korunmalı!
        dets_pair = [
            [
                FaceObservation(0, 0.0, (0.20, 0.25, 0.30, 0.38), 52.0),
                FaceObservation(0, 0.0, (0.55, 0.45, 0.65, 0.58), 46.0),
            ],
            [
                FaceObservation(12, 0.5, (0.20, 0.25, 0.30, 0.38), 52.0),
                FaceObservation(12, 0.5, (0.55, 0.45, 0.65, 0.58), 46.0),
            ],
        ]
        anchors_pair = cluster_discovery_faces(dets_pair)
        self.assertEqual(len(anchors_pair), 2)

    def test_phonetic_levenshtein_child_name_matching(self):
        from research.analysis.audio_events import name_matches_target

        self.assertTrue(name_matches_target("brandon", "brendan"))
        self.assertTrue(name_matches_target("ella", "ela"))
        self.assertFalse(name_matches_target("araba", "brendan"))
        self.assertFalse(name_matches_target("bak", "ela"))

        tokens = [WordToken("Brandon!", "brandon", 2.0, 2.5, 0.72, no_speech_prob=0.05, avg_logprob=-0.4)]
        stims = classify_speech_stimuli(tokens, child_name="Brendan")
        self.assertEqual(len(stims), 1)
        self.assertEqual(stims[0].card_id, "D01")

    def test_english_stimuli_and_auto_language_fallback_without_silent_hallucinations(self):
        import os
        import tempfile
        from types import SimpleNamespace
        from unittest.mock import patch
        from research.analysis.audio_events import extract_speech_events

        # 1) Bilinmeyen İngilizce isim, Look!, Give/Put ve dolgu kelime filtresi (Okay/Good/Thank)
        en_tokens = [
            WordToken("Kyle!", "kyle", 2.6, 3.0, 0.88, no_speech_prob=0.04, avg_logprob=-0.3),
            WordToken("Okay!", "okay", 6.0, 6.4, 0.92, no_speech_prob=0.03, avg_logprob=-0.2),
            WordToken("Look!", "look", 10.0, 10.4, 0.90, no_speech_prob=0.05, avg_logprob=-0.3),
            WordToken("Give", "give", 15.0, 15.3, 0.85, no_speech_prob=0.05, avg_logprob=-0.3),
            WordToken("car", "car", 15.4, 15.8, 0.85, no_speech_prob=0.05, avg_logprob=-0.3),
            WordToken("Put", "put", 20.0, 20.3, 0.85, no_speech_prob=0.05, avg_logprob=-0.3),
            WordToken("box", "box", 20.4, 20.8, 0.85, no_speech_prob=0.05, avg_logprob=-0.3),
            WordToken("Good", "good", 25.0, 25.4, 0.91, no_speech_prob=0.04, avg_logprob=-0.2),
        ]
        stims = classify_speech_stimuli(en_tokens)
        self.assertEqual([s.card_id for s in stims], ["D01", "D02", "D08", "D09"])
        self.assertEqual(stims[0].text, "Kyle!")

        # 2) Varsayılan 'tr' 0 kelime döndürdüğünde ses enerjisi varsa language=None yedeği çalışmalı;
        #    sessiz klipte ise yedek geçiş çalışmayıp 0 kelime kalmalı.
        calls: list[tuple[object, bool]] = []

        class _FakeWhisper:
            def __init__(self, *args, **kwargs):
                pass

            def transcribe(self, path, **kwargs):
                lang = kwargs.get("language")
                vad = bool(kwargs.get("vad_filter"))
                calls.append((lang, vad))
                if lang == "tr":
                    return [], SimpleNamespace(language="tr", language_probability=0.40)
                seg = SimpleNamespace(
                    no_speech_prob=0.04,
                    avg_logprob=-0.25,
                    words=[SimpleNamespace(word="Kyle!", start=2.6, end=3.0, probability=0.89)],
                )
                return [seg], SimpleNamespace(language="en", language_probability=0.92)

        with tempfile.TemporaryDirectory() as td:
            fake_model = os.path.join(td, "whisper")
            os.makedirs(fake_model)
            dummy_vid = os.path.join(td, "v.mp4")
            with open(dummy_vid, "wb") as f:
                f.write(b"dummy")

            import sys, types
            fw_mod = types.ModuleType("faster_whisper")
            fw_mod.WhisperModel = _FakeWhisper
            fw_audio = types.ModuleType("faster_whisper.audio")
            fw_mod.audio = fw_audio

            audible_pcm = np.sin(2.0 * np.pi * 240.0 * np.arange(16000 * 5) / 16000.0).astype(np.float32) * 0.15
            fw_audio.decode_audio = lambda *a, **kw: audible_pcm
            with patch.dict(sys.modules, {"faster_whisper": fw_mod, "faster_whisper.audio": fw_audio}):
                res_en = extract_speech_events(dummy_vid, fake_model, duration_s=10.0, device="cpu", refine_onsets=False)
            self.assertEqual(res_en["status"], "ok")
            self.assertEqual(res_en["language"], "en")
            self.assertEqual(len(res_en["stimuli"]), 1)
            self.assertEqual(res_en["stimuli"][0]["card_id"], "D01")
            self.assertTrue(any(lang is None for lang, _ in calls))

            calls.clear()
            silent_pcm = np.zeros(16000 * 5, dtype=np.float32)
            fw_audio.decode_audio = lambda *a, **kw: silent_pcm
            with patch.dict(sys.modules, {"faster_whisper": fw_mod, "faster_whisper.audio": fw_audio}):
                res_silent = extract_speech_events(dummy_vid, fake_model, duration_s=10.0, device="cpu", refine_onsets=False)
            self.assertEqual(res_silent["status"], "ok")
            self.assertEqual(res_silent["words"], [])
            self.assertFalse(any(lang is None for lang, _ in calls))


class TestAnalyzeVideoCliValidation(unittest.TestCase):
    def test_cli_handles_unreadable_video_without_keyerror(self):
        import json
        import os
        import tempfile
        from pathlib import Path
        from research.analysis.analyze_video import main as cli_main

        with tempfile.TemporaryDirectory() as td:
            bad_mp4 = os.path.join(td, "corrupt.mp4")
            out_json = os.path.join(td, "result.json")
            with open(bad_mp4, "wb") as f:
                f.write(b"not-a-valid-mp4-header")
            rc = cli_main([
                "--video", bad_mp4,
                "--face-model", os.path.join(td, "unused.task"),
                "--output", out_json,
                "--gaze-device", "off",
                "--object-device", "off",
                "--vlm-backend", "off",
            ])
            self.assertEqual(rc, 0)
            payload = json.loads(Path(out_json).read_text(encoding="utf-8"))
            self.assertEqual(payload["validation"]["valid"], False)
            self.assertEqual(payload["validation"]["code"], "unreadable_video")

    def test_d01_truncated_observation_window_returns_not_assessable_not_red(self):
        # 4.5 sn'lik kayıtta 3.0-3.4 sn arası seslenme -> kalan 1.1 sn < 5.0 sn -> kesin not_observed (Kırmızı) verilemez
        obs = [
            FaceObservation(i * 6, i * 0.25, (0.35, 0.40, 0.45, 0.52), 55.0, yaw_deg=0.0, pitch_deg=0.0)
            for i in range(18)
        ]
        adult_obs = [
            FaceObservation(i * 6, i * 0.25, (0.70, 0.35, 0.80, 0.48), 55.0, yaw_deg=0.0, pitch_deg=0.0)
            for i in range(18)
        ]
        child = PersonTrack("child", "child", (0.35, 0.40, 0.45, 0.52), obs, 18)
        adult = PersonTrack("adult_1", "adult", (0.70, 0.35, 0.80, 0.48), adult_obs, 18)
        tr = SceneTrackingResult("ok", "test", 854, 480, 24.0, 4.5, 4.0, 18, child, [adult], [child, adult])
        finding = evaluate_d01(tr, [SpeechStimulus("D01", 3.0, 3.4, "Deniz", 0.94)])
        self.assertIsNotNone(finding)
        self.assertEqual(finding.status, STATUS_NOT_ASSESSABLE)

    def test_d04_duplicate_frame_indices_do_not_count_as_two_evidence_frames(self):
        from research.analysis.d04_vlm import interpret_d04_vlm_response

        dup = interpret_d04_vlm_response(
            {
                "visible_objects": ["baby doll", "toy cup"],
                "held_object": "toy cup",
                "interaction_type": "pretend_feeding",
                "target": "doll_mouth",
                "confidence": 0.90,
                "evidence_frame_indices": [1, 1],
                "reason_tr": "Tekrarlı kare indeksi.",
            },
            frame_times_s=[10.0, 11.0, 12.0, 13.0],
            window_start_s=10.0,
            window_end_s=14.0,
            trigger="focused_play_motion",
            vlm_model="qwen2.5vl:3b",
        )
        self.assertIsNotNone(dup)
        self.assertEqual(dup["status"], "uncertain")
        self.assertEqual(len(dup["metrics"]["evidence_frames_s"]), 1)

    def test_k1_d01_5_1s_remaining_window_never_returns_red(self):
        # K1: 10 sn gözlem penceresi gerekirken 5.1 sn kalan kayıtta kesin not_observed (Kırmızı) verilemez.
        n = 34  # 8.5 sn @ 4 FPS; çağrı 3.0-3.4 -> kalan 5.1 sn < 10.0 sn
        obs = [
            FaceObservation(i * 6, i * 0.25, (0.35, 0.40, 0.45, 0.52), 55.0, yaw_deg=0.0, pitch_deg=0.0)
            for i in range(n)
        ]
        adult_obs = [
            FaceObservation(i * 6, i * 0.25, (0.70, 0.35, 0.80, 0.48), 55.0, yaw_deg=0.0, pitch_deg=0.0)
            for i in range(n)
        ]
        child = PersonTrack("child", "child", (0.35, 0.40, 0.45, 0.52), obs, n)
        adult = PersonTrack("adult_1", "adult", (0.70, 0.35, 0.80, 0.48), adult_obs, n)
        tr = SceneTrackingResult("ok", "test", 854, 480, 24.0, 8.5, 4.0, n, child, [adult], [child, adult])
        finding = evaluate_d01(tr, [SpeechStimulus("D01", 3.0, 3.4, "Deniz", 0.94)])
        self.assertIsNotNone(finding)
        self.assertEqual(finding.status, STATUS_NOT_ASSESSABLE)

    def test_k2_two_adults_unknown_speaker_and_d02_without_pointing_return_uncertain(self):
        # K2 (D01): İki yetişkin zıt taraflarda, konuşmacı belirsiz -> hem -35° hem +35° dönüş uncertain olmalı.
        for turn_yaw in (-35.0, 35.0):
            obs = [
                FaceObservation(
                    i * 6,
                    i * 0.25,
                    (0.45, 0.40, 0.55, 0.52),
                    55.0,
                    yaw_deg=(turn_yaw if 3.5 <= i * 0.25 <= 6.5 else 0.0),
                    rotation_matrix=_rot_y(turn_yaw if 3.5 <= i * 0.25 <= 6.5 else 0.0),
                )
                for i in range(60)
            ]
            ad_l = PersonTrack("adult_l", "adult", (0.12, 0.30, 0.22, 0.45), [FaceObservation(0, 0.0, (0.12, 0.30, 0.22, 0.45), 55.0)], 60)
            ad_r = PersonTrack("adult_r", "adult", (0.78, 0.30, 0.88, 0.45), [FaceObservation(0, 0.0, (0.78, 0.30, 0.88, 0.45), 55.0)], 60)
            child = PersonTrack("child", "child", (0.45, 0.40, 0.55, 0.52), obs, 60)
            tr = SceneTrackingResult("ok", "test", 854, 480, 24.0, 15.0, 4.0, 60, child, [ad_l, ad_r], [child, ad_l, ad_r])
            f_d01 = evaluate_d01(tr, [SpeechStimulus("D01", 2.0, 2.4, "Deniz", 0.95)])
            self.assertEqual(f_d01.status, STATUS_UNCERTAIN)
            # K2 (D02): İşaret kolu ve PaGE hedef bakışı yokken yalnız "Bak" sözü + dönüş uncertain olmalı.
            f_d02 = evaluate_d02(tr, [SpeechStimulus("D02", 2.0, 2.4, "Bak", 0.95)])
            self.assertEqual(f_d02.status, STATUS_UNCERTAIN)

    def test_d04_rejects_out_of_window_evidence_frame_times(self):
        from research.analysis.d04_vlm import interpret_d04_vlm_response

        res = interpret_d04_vlm_response(
            {
                "visible_objects": ["baby doll", "toy cup"],
                "held_object": "toy cup",
                "interaction_type": "pretend_feeding",
                "target": "doll_mouth",
                "confidence": 0.92,
                "evidence_frames_s": [1.0, 99.0],
                "reason_tr": "Pencere dışı kare zamanları.",
            },
            frame_times_s=[10.0, 11.0, 12.0, 13.0],
            window_start_s=10.0,
            window_end_s=14.0,
            trigger="focused_play_motion",
            vlm_model="qwen2.5vl:3b",
        )
        self.assertIsNotNone(res)
        self.assertEqual(res["status"], "uncertain")
        self.assertEqual(res["metrics"]["evidence_frames_s"], [])

    def test_asr_model_load_failure_reports_error_not_no_audio(self):
        import sys
        import tempfile
        import types
        from pathlib import Path
        from unittest.mock import patch
        from research.analysis.audio_events import extract_speech_events

        fake_fw = types.ModuleType("faster_whisper")
        fake_fw_audio = types.ModuleType("faster_whisper.audio")

        def _broken_whisper(*args, **kwargs):
            raise RuntimeError("corrupt model weights")

        fake_fw.WhisperModel = _broken_whisper
        fake_fw_audio.decode_audio = lambda *a, **k: None

        with tempfile.TemporaryDirectory() as td:
            model_dir = Path(td) / "whisper"
            model_dir.mkdir()
            (model_dir / "model.bin").write_bytes(b"fake")
            vid = Path(td) / "dummy.mp4"
            vid.write_bytes(b"fake")
            with patch.dict(
                sys.modules,
                {"faster_whisper": fake_fw, "faster_whisper.audio": fake_fw_audio},
            ):
                res = extract_speech_events(vid, model_dir, duration_s=10.0, device="cpu", refine_onsets=False)
            self.assertEqual(res["status"], "error")


if __name__ == "__main__":
    unittest.main()
