"""Kutu seçimi gerektirmeyen, iki kişili pilot sahne için görüntü ölçümü."""

from contextlib import ExitStack
from dataclasses import dataclass

import cv2
import mediapipe as mp
import numpy as np

from .isaret import HANDS, Sample, observe_hand
from .nesne import BLUE, center, object_boxes, same_blue_position


@dataclass(frozen=True)
class Layout:
    adult_face: tuple
    child_face: tuple

    @property
    def adult_x(self):
        return center(self.adult_face)[0]

    @property
    def adult_y(self):
        return center(self.adult_face)[1]

    @property
    def child_x(self):
        return center(self.child_face)[0]

    @property
    def split_x(self):
        return (self.adult_x + self.child_x) / 2


def face_boxes(detector, rgb):
    height, width = rgb.shape[:2]
    # Overlapping crops make small faces in a wide shot easier to detect.
    regions = ((0, width, height), (0, round(.56 * width), round(.84 * height)),
               (round(.44 * width), width, round(.84 * height)))
    faces = []
    for x1, x2, y2 in regions:
        for detection in detector.process(rgb[:y2, x1:x2]).detections or []:
            box = detection.location_data.relative_bounding_box
            left = (x1 + (x2 - x1) * box.xmin) / width
            top = y2 * box.ymin / height
            candidate = (left, top, left + (x2 - x1) * box.width / width,
                         top + y2 * box.height / height)
            x, y = center(candidate)
            if 0 < x < 1 and 0 < y < 1 and all(
                abs(x - px) > .04 or abs(y - py) > .065 for px, py in map(center, faces)
            ):
                faces.append(candidate)
    return sorted(faces, key=center)


def find_layout(capture, fps):
    with mp.solutions.face_detection.FaceDetection(model_selection=1, min_detection_confidence=.38) as faces:
        for frame_index in range(0, max(1, round(2 * fps)), max(1, round(fps / 6))):
            capture.set(cv2.CAP_PROP_POS_FRAMES, frame_index)
            ok, frame = capture.read()
            if not ok:
                break
            boxes = face_boxes(faces, cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
            if len(boxes) == 2:
                child, adult = boxes
                (child_x, child_y), (adult_x, adult_y) = map(center, boxes)
                if adult_x - child_x >= .065 and adult_y <= child_y + .02:
                    return Layout(adult, child)
    return None


class Observer:
    def __init__(self, layout, *, actor_id='adult'):
        self.layout = layout
        self.actor_id = actor_id
        self.pose = self.hands = None
        self.models = ExitStack()
        self.blue_reference = None
        self.previous_blue = None

    def __enter__(self):
        with ExitStack() as stack:
            self.pose = stack.enter_context(mp.solutions.pose.Pose(static_image_mode=True, model_complexity=1))
            self.hands = stack.enter_context(mp.solutions.hands.Hands(
                static_image_mode=True, max_num_hands=2, min_detection_confidence=.35,
            ))
            self.models = stack.pop_all()
        return self

    def __exit__(self, *error):
        return self.models.__exit__(*error)

    def actor_pose(self, rgb, *, actor_id=None):
        height, width = rgb.shape[:2]
        split = self.layout.split_x
        if (actor_id or self.actor_id) == 'child':
            face_x, face_y = center(self.layout.child_face)
            left_bound = max(0, face_x - .17)
            right_bound = min(face_x + .15, split + .025)
            crops = ((0, round(min(1, split + .13) * width)), (0, width))
        else:
            face_x, face_y = center(self.layout.adult_face)
            left_bound = max(face_x - .15, split - .025)
            right_bound = face_x + .17
            crops = ((0, width), (round(max(0, split - .04) * width), width))

        for left, right in crops:
            landmarks = self.pose.process(rgb[:, left:right]).pose_landmarks
            if landmarks is None:
                continue
            points = np.array([(left + (right - left) * p.x, height * p.y, p.visibility)
                               for p in landmarks.landmark])
            x, y, visible = points[0]
            if (visible >= .45 and min(points[11, 2], points[12, 2]) >= .45
                    and left_bound <= x / width <= right_bound
                    and abs(y / height - face_y) <= .18):
                return points
        return None

    def associated_hand(self, rgb, elbow, wrist, shoulder_span):
        height, width = rgb.shape[:2]
        if min(elbow[2], wrist[2]) < .45:
            return None
        forearm = wrist[:2] - elbow[:2]
        length = np.linalg.norm(forearm)
        if length < max(8, .12 * shoulder_span):
            return None
        center = wrist[:2] + .15 * forearm
        radius = max(32, .70 * max(shoulder_span, length))
        x1, y1 = np.maximum(np.rint(center - radius).astype(int), 0)
        x2, y2 = np.minimum(np.rint(center + radius).astype(int), (width, height))
        if x2 - x1 < 24 or y2 - y1 < 24:
            return None

        candidates = []
        for landmarks in self.hands.process(rgb[y1:y2, x1:x2]).multi_hand_landmarks or []:
            points = np.array([((x2 - x1) * p.x + x1, (y2 - y1) * p.y + y1, (x2 - x1) * p.z)
                               for p in landmarks.landmark])
            distance = np.linalg.norm(points[0, :2] - wrist[:2])
            if (distance <= max(10, .32 * length)
                    and np.isfinite(points).all()
                    and ((points[:, :2] >= 0) & (points[:, :2] < (width, height))).all()):
                candidates.append((distance, points))
        if not candidates:
            return None
        _, points = min(candidates, key=lambda candidate: candidate[0])
        return observe_hand(points, forearm)

    def observe(self, frame, frame_index, time_s):
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        points = self.actor_pose(rgb)
        adult_points = self.actor_pose(rgb, actor_id='adult') if self.actor_id == 'child' else points
        if points is None:
            objects = (self.observe_objects(frame, adult_points)
                       if adult_points is not None or self.blue_reference is not None else {})
            return Sample(frame_index, time_s, False, {}, objects)
        shoulder_span = np.linalg.norm(points[11, :2] - points[12, :2])
        hands = {hand: self.associated_hand(rgb, points[elbow], points[wrist], shoulder_span)
                 for hand, elbow, wrist in zip(HANDS, (13, 14), (15, 16))}
        left, right = (hands[hand] for hand in HANDS)
        if left is not None and right is not None and np.linalg.norm(
            np.asarray(left.wrist) - right.wrist
        ) < max(6, .08 * shoulder_span):
            # The same visible hand can fall in both wrist crops.
            hands = {}
        objects = self.observe_objects(frame, adult_points)
        return Sample(frame_index, time_s, True, hands, objects)

    def observe_objects(self, frame, adult_points):
        objects = object_boxes(frame, adult_points, self.layout.split_x, self.layout.adult_y + .10,
                               self.blue_reference)
        blue = objects.get(BLUE)
        # Two nearby observations initialize the fixed object's identity. Every
        # subsequent box still requires a matching visible blue component.
        if blue is not None and (self.blue_reference is not None or (
                self.previous_blue is not None and same_blue_position(self.previous_blue, blue))):
            self.blue_reference = blue
        self.previous_blue = blue
        if self.actor_id == 'child':
            return {BLUE: blue} if blue is not None else {}
        return objects
