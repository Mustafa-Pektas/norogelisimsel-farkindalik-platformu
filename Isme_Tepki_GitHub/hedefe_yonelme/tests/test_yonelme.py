import unittest
from unittest.mock import Mock, patch

import cv2
import numpy as np

from hedefe_yonelme.bakis import (ADULT_FACE, analyze_gaze, evaluate_orientation, gaze_target,
                                 observation_window)
from hedefe_yonelme.isaret import HandObservation, Sample
from hedefe_yonelme.nesne import BLUE, RED, object_boxes, pointing_target, stable_objects


POINT = HandObservation((2, 50), (5, 50), (10, 50), (1, 0))
BLUE_BOX = (.50, .44, .65, .56)
RED_BOX = (.65, .10, .75, .22)
GAZE_PERIOD = 1 / 6


def sample_objects(boxes):
    return [Sample(i, i / 12, True, {'right': POINT}, boxes) for i in range(4)]


def gesture(target=BLUE):
    return dict(start_s=1.0, first_evidence_s=1.0, end_s=2.0, last_evidence_s=1.9,
                target_id=target, target_measurement=dict(start_s=1.0))


def gaze_rows(before=RED, initial=ADULT_FACE, later=BLUE, duration=12.0):
    return [dict(time_s=i / 6, target=before if i < 6 else initial if i < 10 else later)
            for i in range(round(duration * 6))]


class PointingTargetTest(unittest.TestCase):
    def test_color_detector_excludes_blue_clothing_and_duplicate_targets(self):
        frame = np.full((320, 640, 3), 128, dtype=np.uint8)
        cv2.rectangle(frame, (175, 125), (240, 190), (255, 0, 0), -1)
        cv2.rectangle(frame, (460, 203), (515, 249), (255, 0, 0), -1)
        cv2.rectangle(frame, (80, 244), (140, 278), (0, 0, 255), -1)
        points = np.zeros((33, 3))
        points[[11, 12, 24, 23], :2] = [(165, 105), (250, 105), (250, 195), (165, 195)]
        boxes = object_boxes(frame, points, blue_min_x=.21, min_y=.25)
        self.assertEqual(set(boxes), {BLUE, RED})
        self.assertGreater(boxes[BLUE][0], .7)
        cv2.rectangle(frame, (540, 200), (585, 244), (255, 0, 0), -1)
        self.assertNotIn(BLUE, object_boxes(frame, points, blue_min_x=.21, min_y=.25))

    def test_single_brief_object_detection_has_no_temporal_support(self):
        rows = sample_objects({})
        rows[1] = Sample(1, 1 / 12, True, {}, {BLUE: BLUE_BOX})
        self.assertTrue(all(not sample.objects for sample in stable_objects(rows)))

    def test_forward_direction_matches_only_the_supported_object(self):
        event = dict(hand='right', first_evidence_s=0, last_evidence_s=.25)
        result = pointing_target(event, sample_objects({BLUE: BLUE_BOX, RED: RED_BOX}), (100, 100), 1 / 12)
        self.assertEqual(result['target_id'], BLUE)

    def test_two_collinear_objects_are_ambiguous(self):
        event = dict(hand='right', first_evidence_s=0, last_evidence_s=.25)
        boxes = {BLUE: BLUE_BOX, RED: (.73, .46, .82, .55)}
        result = pointing_target(event, sample_objects(boxes), (100, 100), 1 / 12)
        self.assertEqual(result['status'], 'ambiguous')
        self.assertIsNone(result['target_id'])


class OrientationTest(unittest.TestCase):
    def assess(self, event, rows, duration=12.0):
        return evaluate_orientation(event, rows, GAZE_PERIOD, observation_window(event, duration), 'measured')

    def test_distinguishes_first_gaze_from_later_correct_target(self):
        result = self.assess(gesture(), gaze_rows())
        self.assertEqual(result['status'], 'orientation_candidate')
        self.assertEqual(result['first_target_id'], ADULT_FACE)
        self.assertAlmostEqual(result['target_gaze_s'], 10 / 6)
        self.assertAlmostEqual(result['latency_s'], 4 / 6, places=5)

    def test_other_target_is_not_a_match_and_short_clip_is_not_negative(self):
        rows = gaze_rows(initial=RED, later=RED)
        self.assertEqual(self.assess(gesture(), rows)['status'], 'not_observed')
        self.assertEqual(self.assess(gesture(), rows, duration=5)['reason'], 'observation_window_incomplete')

    def test_known_target_before_cue_is_not_a_new_response(self):
        result = self.assess(gesture(), gaze_rows(before=BLUE))
        self.assertEqual(result['reason'], 'already_on_target')
        self.assertIsNone(result['latency_s'])

    def test_earlier_look_is_not_attributed_to_late_pointing_target(self):
        event = gesture()
        event['target_measurement']['start_s'] = 2.5
        result = self.assess(event, gaze_rows())
        self.assertEqual(result['reason'], 'gaze_precedes_target_evidence')
        self.assertIsNone(result['latency_s'])

    def test_absent_start_keeps_latency_unavailable(self):
        event = gesture()
        event['start_s'] = None
        result = self.assess(event, gaze_rows())
        self.assertEqual(result['reason'], 'pointing_start_unavailable')
        self.assertIsNotNone(result['target_gaze_s'])
        self.assertIsNone(result['latency_s'])

    def test_occlusion_during_window_prevents_negative(self):
        rows = gaze_rows(initial=RED, later=RED)
        for row in rows[18:23]:
            row['target'] = 'unavailable'
        result = self.assess(gesture(), rows)
        self.assertEqual(result['reason'], 'insufficient_usable_gaze')

    def test_child_gaze_prediction_receives_every_candidate(self):
        face = Mock()
        face.update.return_value = dict(bbox=[.2, .2, .3, .3], source='landmarks')
        model = Mock()
        model.predict.return_value = (dict(target=RED, gaze_point=[.7, .16]), None)
        sample = sample_objects({BLUE: BLUE_BOX, RED: RED_BOX})[0]
        frame = np.zeros((100, 100, 3), dtype=np.uint8)
        result = gaze_target(frame, (face, face), sample, model, {})
        targets = model.predict.call_args.args[2]
        self.assertEqual({target['id'] for target in targets}, {BLUE, RED, ADULT_FACE})
        self.assertEqual(result['target'], RED)

    @patch('hedefe_yonelme.bakis.measure_gaze', return_value=([], GAZE_PERIOD))
    @patch('hedefe_yonelme.bakis.load_estimator', side_effect=OSError('offline'))
    def test_model_load_failure_retains_the_pointing_result(self, _estimator, measure):
        result = dict(video=dict(duration_s=5), events=[gesture()])
        analyze_gaze(None, result, [], None, 1 / 12)
        self.assertEqual(result['gaze']['status'], 'model_unavailable')
        self.assertEqual(result['events'][0]['target_id'], BLUE)
        self.assertEqual(result['events'][0]['orientation']['reason'], 'model_unavailable')
        self.assertIsNone(measure.call_args.args[-1])
