import unittest
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np

from hedefe_yonelme.__main__ import summarize
from hedefe_yonelme.goruntu import Layout, Observer
from hedefe_yonelme.isaret import HandObservation, Sample
from hedefe_yonelme.nesne import BLUE


VIDEO = {'width': 100, 'height': 100}
LAYOUT = Layout(adult_face=(.69, .20, .79, .33), child_face=(.18, .26, .28, .40))
POINT = HandObservation((2, 50), (5, 50), (10, 50), (1, 0))
REST = HandObservation(POINT.wrist, POINT.knuckle, POINT.fingertip)
BLUE_BOX = (.50, .44, .65, .56)


class ChildPointingTest(unittest.TestCase):
    def test_reports_child_pointing_to_one_toy_without_request_decision(self):
        samples = [Sample(index, index / 10, True, {'right': hand}, {BLUE: BLUE_BOX})
                   for index, hand in enumerate((REST, POINT, POINT, POINT, REST, REST, REST))]

        result = summarize(VIDEO, samples, .1, LAYOUT, actor_id='child')
        event, = result['events']
        self.assertEqual((event['actor_id'], event['target_id']), ('child', BLUE))
        self.assertEqual((event['start_s'], event['end_s']), (.1, .4))
        self.assertEqual(result['observation']['child_tracked_frames'], len(samples))
        self.assertEqual(result['request_context'], 'not_assessed')

        adult = summarize(VIDEO, samples, .1, LAYOUT)
        self.assertEqual(adult['events'][0]['actor_id'], 'adult')
        self.assertIsNone(adult['events'][0]['target_id'])

    def test_missing_child_hand_does_not_report_a_negative_observation(self):
        samples = [Sample(index, index / 10, True, {}, {BLUE: BLUE_BOX}) for index in range(7)]

        result = summarize(VIDEO, samples, .1, LAYOUT, actor_id='child')
        self.assertEqual(result['status'], 'insufficient_observation')
        self.assertEqual(result['events'], [])

    def test_child_pose_rejects_adult_returned_in_full_frame(self):
        observer = Observer(LAYOUT, actor_id='child')
        adult = SimpleNamespace(landmark=[SimpleNamespace(x=.74, y=.26, visibility=1)] * 33)
        observer.pose = Mock()
        observer.pose.process.side_effect = [SimpleNamespace(pose_landmarks=None),
                                             SimpleNamespace(pose_landmarks=adult)]

        self.assertIsNone(observer.actor_pose(np.zeros((100, 100, 3), dtype=np.uint8)))


if __name__ == '__main__':
    unittest.main()
