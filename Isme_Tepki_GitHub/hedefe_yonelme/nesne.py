"""Renkleri belirgin pilot nesneleri ve işaret doğrultusunu ölçer."""

from dataclasses import replace
from math import atan2, hypot, radians

import cv2
import numpy as np

from ses_yonelme.sesyon.events import sustained


BLUE = 'mavi_nesne'
RED = 'kirmizi_nesne'
OBJECT_IDS = (BLUE, RED)


def adult_mask(shape, points):
    mask = np.zeros(shape, dtype=np.uint8)
    torso = points[[11, 12, 24, 23], :2]
    cv2.fillConvexPoly(mask, cv2.convexHull(np.rint(torso).astype(np.int32)), 1)
    thickness = max(6, round(.29 * np.linalg.norm(points[11, :2] - points[12, :2])))
    for chain in ((11, 13, 15), (12, 14, 16)):
        if min(points[list(chain), 2]) >= .45:
            line = np.rint(points[list(chain), :2]).astype(np.int32)
            cv2.polylines(mask, [line], False, 1, thickness)
    return mask


def object_boxes(frame, points, blue_min_x, min_y, blue_reference=None):
    """Return a box only when the controlled scene provides a unique color region."""
    height, width = frame.shape[:2]
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    blue = cv2.inRange(hsv, (96, 105, 60), (132, 255, 255))
    red = cv2.bitwise_or(cv2.inRange(hsv, (0, 165, 65), (6, 255, 255)),
                         cv2.inRange(hsv, (168, 165, 65), (179, 255, 255)))
    person = adult_mask((height, width), points) if points is not None else None
    found = {}
    for object_id, mask in ((BLUE, blue), (RED, red)):
        candidates = []
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        for contour in contours:
            area = cv2.contourArea(contour)
            if not .000055 * height * width <= area <= .045 * height * width:
                continue
            x, y, w, h = cv2.boundingRect(contour)
            if min(w, h) < 6:
                continue
            if object_id == RED:
                # The pilot's red object is a low, elongated toy car. The narrower
                # color profile excludes warm wood and skin from this candidate.
                if w < .027 * width or h < .017 * height or not 1.35 <= w / h <= 4.8 or area < .29 * w * h:
                    continue
            elif not .40 <= w / h <= 4.0 or area < .39 * w * h:
                continue
            if (y + h / 2) / height < min_y or (object_id == BLUE and (x + w / 2) / width < blue_min_x):
                continue
            if person is not None and np.count_nonzero(
                mask[y:y + h, x:x + w] & person[y:y + h, x:x + w]
            ) > .23 * area:
                continue
            box = (x / width, y / height, (x + w) / width, (y + h) / height)
            if object_id != BLUE or blue_reference is None or same_blue_position(blue_reference, box):
                candidates.append(box)
        if len(candidates) == 1:
            found[object_id] = candidates[0]
    return found


def center(box):
    return ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2)


def same_blue_position(reference, box):
    x, y = center(reference)
    next_x, next_y = center(box)
    reference_area = (reference[2] - reference[0]) * (reference[3] - reference[1])
    area = (box[2] - box[0]) * (box[3] - box[1])
    return hypot(next_x - x, next_y - y) <= .025 and .5 * reference_area <= area <= 2 * reference_area


def stable_objects(samples):
    stable = []
    for index, sample in enumerate(samples):
        boxes = {}
        neighbors = samples[max(0, index - 1):index] + samples[index + 1:index + 2]
        for object_id, box in sample.objects.items():
            x, y = center(box)
            tolerance = .025 if object_id == BLUE else .09
            for neighbor in neighbors:
                if object_id in neighbor.objects:
                    nx, ny = center(neighbor.objects[object_id])
                    if hypot(nx - x, ny - y) <= tolerance:
                        boxes[object_id] = box
                        break
        stable.append(replace(sample, objects=boxes))
    return stable


def direction_matches_box(hand, box, size):
    """A 2-D directional cone must meet the visible object in front of the finger."""
    width, height = size
    tip_x, tip_y = hand.fingertip
    dx, dy = hand.direction
    cx, cy = center(box)
    if dx * (cx * width - tip_x) + dy * (cy * height - tip_y) <= 0:
        return False

    angles = []
    for x in (box[0], box[2]):
        for y in (box[1], box[3]):
            vx, vy = x * width - tip_x, y * height - tip_y
            angles.append(atan2(dx * vy - dy * vx, dx * vx + dy * vy))
    tolerance = radians(7)
    return min(angles) <= tolerance and max(angles) >= -tolerance


def pointing_target(event, samples, size, period_s, *, target_ids=OBJECT_IDS):
    evidence = []
    for sample in samples:
        if not event['first_evidence_s'] <= sample.time_s <= event['last_evidence_s']:
            continue
        hand = sample.hands.get(event['hand'])
        matches = None
        if hand is not None and hand.direction is not None and all(key in sample.objects for key in target_ids):
            matches = tuple(key for key in target_ids if direction_matches_box(hand, sample.objects[key], size))
        evidence.append(dict(time_s=sample.time_s, matches=matches))

    def run(predicate):
        return sustained(evidence, predicate, .16, period_s * 1.5)

    candidates = {key: run(lambda row: row['matches'] == (key,)) for key in target_ids}
    candidates = {key: value for key, value in candidates.items() if value is not None}
    both = run(lambda row: row['matches'] is not None and len(row['matches']) > 1)
    usable = sum(row['matches'] is not None for row in evidence)
    if len(candidates) > 1 or both is not None:
        return dict(status='ambiguous', target_id=None, usable_samples=usable)
    if candidates:
        target_id, times = next(iter(candidates.items()))
        return dict(status='identified', target_id=target_id, usable_samples=usable, **times)
    status = 'no_match' if run(lambda row: row['matches'] == ()) else 'insufficient_evidence'
    return dict(status=status, target_id=None, usable_samples=usable)
