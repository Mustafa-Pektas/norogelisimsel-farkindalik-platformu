"""El geometrisi ve zamana bağlı işaret kuralları."""

from dataclasses import dataclass, field
from math import cos, radians
from typing import Optional

import numpy as np


HANDS = ('left', 'right')
MIN_DIRECTION_AGREEMENT = cos(radians(35))


@dataclass(frozen=True)
class HandObservation:
    # A missing observation is represented by None. A visible non-pointing
    # hand is an observation without a direction.
    wrist: tuple
    knuckle: tuple
    fingertip: tuple
    direction: Optional[tuple] = None


@dataclass(frozen=True)
class Sample:
    frame_index: int
    time_s: float
    actor_tracked: bool
    hands: dict
    objects: dict = field(default_factory=dict)


def finger_extension(chain):
    length = np.linalg.norm(np.diff(chain, axis=0), axis=1).sum()
    return np.linalg.norm(chain[-1] - chain[0]) / max(float(length), 1e-6)


def observe_hand(landmarks, forearm):
    wrist, knuckle, fingertip = (tuple(landmarks[index, :2]) for index in (0, 5, 8))
    index_axis = landmarks[8, :2] - landmarks[5, :2]
    index_length = np.linalg.norm(index_axis)
    palm_length = np.linalg.norm(landmarks[9] - landmarks[0])
    if index_length < max(4, 0.42 * palm_length) or np.linalg.norm(forearm) < 1:
        return HandObservation(wrist, knuckle, fingertip)

    direction = index_axis / index_length
    extension = finger_extension(landmarks[5:9])
    folded = sum(finger_extension(landmarks[start:start + 4]) <= .82 for start in (9, 13, 17))
    alignment = np.dot(direction, forearm / np.linalg.norm(forearm))
    if extension >= .94 and folded >= 2 and alignment >= .55:
        return HandObservation(wrist, knuckle, fingertip, tuple(direction))
    return HandObservation(wrist, knuckle, fingertip)


def hand_events(samples, hand, sample_period_s, start_hold_s=.16, stop_hold_s=.16, max_gap_s=.30,
                *, actor_id='adult'):
    """Confirm sustained gestures, keeping evidence time separate from confirmation."""
    events = []
    active = None
    first_point = first_direction = first_rest = last_rest = None
    first_point_has_baseline = False
    adjacent_s = 1.5 * sample_period_s + 1e-6

    for sample in samples:
        time = sample.time_s
        observed = sample.hands.get(hand)
        direction = observed.direction if observed is not None else None

        if active is not None and time - active['last_evidence_s'] > max_gap_s and first_rest is None:
            active['end_status'] = 'observation_gap'
            events.append(active)
            active = None

        if direction is not None:
            first_rest = None
            if active is not None:
                active['last_evidence_s'] = time
                continue
            if first_point is None or np.dot(first_direction, direction) < MIN_DIRECTION_AGREEMENT:
                first_point = sample
                first_direction = direction
                first_point_has_baseline = last_rest is not None and time - last_rest <= adjacent_s
            if time - first_point.time_s + 1e-6 >= start_hold_s:
                active = {
                    'type': 'pointing', 'actor_id': actor_id, 'hand': hand, 'target_id': None,
                    'start_s': first_point.time_s if first_point_has_baseline else None,
                    'start_status': 'observed' if first_point_has_baseline else 'baseline_unavailable',
                    'first_evidence_s': first_point.time_s, 'start_confirmed_s': time,
                    'last_evidence_s': time, 'end_s': None, 'end_confirmed_s': None,
                }
                first_point = first_direction = None
            continue

        first_point = first_direction = None
        if observed is None:
            first_rest = None
            continue

        last_rest = time
        if active is None:
            continue
        if first_rest is None:
            first_rest = time
        if time - first_rest + 1e-6 >= stop_hold_s:
            if first_rest - active['last_evidence_s'] <= adjacent_s:
                active.update(end_s=first_rest, end_confirmed_s=time, end_status='observed')
            else:
                active.update(end_confirmed_s=time, end_status='observation_gap')
            events.append(active)
            active = None
            first_rest = None

    if active is not None:
        active['end_status'] = 'clip_ended'
        events.append(active)
    return events


def pointing_events(samples, sample_period_s, *, actor_id='adult'):
    events = [event for hand in HANDS
              for event in hand_events(samples, hand, sample_period_s, actor_id=actor_id)]
    events.sort(key=lambda event: event['first_evidence_s'])
    for index, event in enumerate(events, 1):
        event['id'] = f'pointing_{index:03d}'
    return events
