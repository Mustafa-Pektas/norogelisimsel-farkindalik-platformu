import unittest

import numpy as np

from hedefe_yonelme.isaret import HandObservation, Sample, observe_hand, pointing_events


REST = HandObservation((0, 0), (1, 0), (2, 0))
POINT = HandObservation((0, 0), (1, 0), (2, 0), (1, 0))
POINT_UP = HandObservation((0, 0), (0, 1), (0, 2), (0, 1))


def events(*observations):
    samples = [Sample(i, i / 10, True, {'right': hand}) for i, hand in enumerate(observations)]
    return pointing_events(samples, .1)


class PointingRulesTest(unittest.TestCase):
    def test_one_held_signal_through_brief_occlusion(self):
        result = events(REST, POINT, POINT, POINT, POINT, None, POINT, REST, REST, REST)
        self.assertEqual(len(result), 1)
        event = result[0]
        self.assertEqual(event['start_s'], .1)
        self.assertEqual(event['start_confirmed_s'], .3)
        self.assertEqual(event['end_s'], .7)
        self.assertEqual(event['end_confirmed_s'], .9)

    def test_clip_begins_with_pointing(self):
        event, = events(POINT, POINT, POINT, POINT)
        self.assertIsNone(event['start_s'])
        self.assertEqual(event['first_evidence_s'], 0)
        self.assertIsNone(event['end_s'])
        self.assertEqual(event['end_status'], 'clip_ended')

    def test_occlusion_does_not_invent_an_end_time(self):
        event, = events(REST, POINT, POINT, POINT, None, None, None, None, REST)
        self.assertIsNone(event['end_s'])
        self.assertEqual(event['end_status'], 'observation_gap')

    def test_short_or_inconsistent_gestures_do_not_trigger(self):
        self.assertEqual(events(REST, POINT, POINT, REST), [])
        self.assertEqual(events(REST, POINT, POINT_UP, POINT, POINT_UP, REST), [])

    def test_second_gesture_can_start_after_a_confirmed_release(self):
        result = events(REST, POINT, POINT, POINT, REST, REST, REST, POINT_UP, POINT_UP, POINT_UP)
        self.assertEqual([event['start_s'] for event in result], [.1, .7])

    def test_pointing_shape_and_open_reach(self):
        landmarks = np.zeros((21, 3))
        landmarks[5:9] = [(9, -3, 0), (14, -3, 0), (19, -3, 0), (24, -3, 0)]
        for start, y in ((9, 0), (13, 3), (17, 6)):
            landmarks[start:start + 4] = [(10, y, 0), (15, y, 0), (15, y + 3, 0), (11, y + 3, 0)]
        forearm = np.array([20, 0])
        self.assertEqual(observe_hand(landmarks, forearm).direction, (1, 0))
        self.assertIsNone(observe_hand(landmarks, -forearm).direction)
        for start, y in ((9, 0), (13, 3), (17, 6)):
            landmarks[start:start + 4] = [(10, y, 0), (15, y, 0), (20, y, 0), (25, y, 0)]
        self.assertIsNone(observe_hand(landmarks, forearm).direction)
