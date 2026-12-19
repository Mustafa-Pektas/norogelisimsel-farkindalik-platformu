"""Çocuğun bakışını ölçer ve işaret olaylarıyla zaman içinde eşleştirir."""

from contextlib import ExitStack
import json
from pathlib import Path

import cv2
import mediapipe as mp

from ses_yonelme.sesyon.gaze import GazeEstimator
from ses_yonelme.sesyon.vision import FaceTrack, clamp_box, head_pose, pixels

from .goruntu import face_boxes
from .nesne import OBJECT_IDS, center


ADULT_FACE = 'yuz_yetiskin'
OTHER = 'diger'
GAZE_TARGETS = (*OBJECT_IDS, ADULT_FACE, OTHER)
BASELINE_S = .8
RESPONSE_S = 10.0
GAZE_HOLD_S = .33


def observation_window(event, duration_s, next_start_s=None):
    start = event['first_evidence_s']
    cue_end = event['end_s']
    required_end = None if cue_end is None else cue_end + RESPONSE_S
    end = min(duration_s, required_end if required_end is not None else event['last_evidence_s'] + RESPONSE_S)
    if next_start_s is not None:
        end = min(end, next_start_s)
    return dict(baseline_start_s=max(0.0, start - BASELINE_S), start_s=start, end_s=end,
                complete=required_end is not None and end >= required_end)


def gaze_runs(rows, period_s):
    """Find contiguous observed gaze intervals, with uncertainty breaking a run."""
    runs = []
    active = None
    for row in rows:
        target = row['target']
        time = row['time_s']
        continues = (active is not None and target == active['target_id']
                     and time - active['last_s'] <= 1.6 * period_s)
        if not continues:
            if active is not None and active['last_s'] - active['start_s'] + 1e-6 >= GAZE_HOLD_S:
                runs.append(active)
            active = dict(target_id=target, start_s=time, last_s=time) if target in GAZE_TARGETS else None
        else:
            active['last_s'] = time
    if active is not None and active['last_s'] - active['start_s'] + 1e-6 >= GAZE_HOLD_S:
        runs.append(active)
    return runs


def evaluate_orientation(event, rows, period_s, window, gaze_status):
    target = event['target_id']
    anchor = event['start_s']
    result = dict(status='not_evaluable', reason=None, baseline_target_id=None,
                  first_target_id=None, first_target_s=None, target_gaze_s=None, latency_s=None,
                  observation_window=window, usable_samples=0, total_samples=0)
    if target is None:
        result['reason'] = 'pointing_target_unresolved'
        return result
    if gaze_status != 'measured':
        result['reason'] = gaze_status
        return result

    # A measured look can rule in or rule out this target only while its
    # object region is visible. Keep the raw observation in the report.
    comparable = [row if target in row.get('visible_target_ids', OBJECT_IDS)
                  else dict(row, target='unavailable') for row in rows]
    before = [row for row in comparable if window['baseline_start_s'] <= row['time_s'] < window['start_s']]
    after = [row for row in comparable if window['start_s'] <= row['time_s'] < window['end_s']]
    baseline = gaze_runs(before, period_s)
    if baseline and window['start_s'] - baseline[-1]['last_s'] <= 1.6 * period_s:
        result['baseline_target_id'] = baseline[-1]['target_id']
    runs = gaze_runs(after, period_s)
    matching = next((run for run in runs if run['target_id'] == target), None)
    if runs:
        result.update(first_target_id=runs[0]['target_id'], first_target_s=runs[0]['start_s'])
    if matching:
        result['target_gaze_s'] = matching['start_s']
    usable_times = [row['time_s'] for row in after if row['target'] in GAZE_TARGETS]
    result.update(usable_samples=len(usable_times), total_samples=len(after))

    if anchor is None:
        result['reason'] = 'pointing_start_unavailable'
    elif result['baseline_target_id'] == target:
        result['reason'] = 'already_on_target'
    elif result['baseline_target_id'] is None:
        result.update(status='uncertain', reason='baseline_gaze_unresolved')
    elif matching is not None:
        if matching['start_s'] + period_s < event['target_measurement']['start_s']:
            result.update(status='uncertain', reason='gaze_precedes_target_evidence')
        else:
            result.update(status='orientation_candidate', latency_s=round(matching['start_s'] - anchor, 6))
    elif not window['complete']:
        result['reason'] = 'observation_window_incomplete'
    else:
        times = [window['start_s'], *usable_times, window['end_s']]
        max_gap = max(end - start for start, end in zip(times, times[1:]))
        if len(usable_times) < .8 * max(1, len(after)) or max_gap > .40:
            result.update(status='uncertain', reason='insufficient_usable_gaze')
        else:
            result.update(status='not_observed', reason='target_gaze_not_detected')
    return result


def gaze_settings():
    path = Path(__file__).resolve().parents[1] / 'ses_yonelme' / 'config' / 'deniz.json'
    return json.loads(path.read_text(encoding='utf-8'))['settings']


def load_estimator(settings):
    import torch

    previous = torch.hub.get_dir()
    local_cache = Path(__file__).resolve().parents[1] / 'third_party' / 'torch' / 'hub'
    if local_cache.is_dir() or not Path(previous).is_dir():
        torch.hub.set_dir(str(local_cache))
    try:
        return GazeEstimator(settings)
    finally:
        torch.hub.set_dir(previous)


def tracked_faces(layout, stack):
    child = FaceTrack(clamp_box(layout.child_face), face_search(layout.child_face, 0, layout.split_x + .035), .25)
    stack.callback(child.close)
    adult = FaceTrack(clamp_box(layout.adult_face), face_search(layout.adult_face, layout.split_x - .015, 1), .25)
    stack.callback(adult.close)
    return child, adult


def face_search(anchor, left, right):
    x1, y1, x2, y2 = anchor
    width, height = x2 - x1, y2 - y1
    return clamp_box((max(left, x1 - 1.2 * width), y1 - 1.05 * height,
                      min(right, x2 + 2 * width), y2 + 1.25 * height))


def observe_face(tracker, detector, frame, time_s):
    result = tracker.update(frame, time_s)
    if result['source'] != 'lost' or detector is None:
        return result

    height, width = frame.shape[:2]
    x1, y1, x2, y2 = pixels(tracker.search, width, height)
    if min(x2 - x1, y2 - y1) < 8:
        return result
    crop = cv2.cvtColor(frame[y1:y2, x1:x2], cv2.COLOR_BGR2RGB)
    reference_x, reference_y = center(result['bbox'])
    candidates = []
    for left, top, right, bottom in face_boxes(detector, crop):
        box = ((x1 + left * (x2 - x1)) / width, (y1 + top * (y2 - y1)) / height,
               (x1 + right * (x2 - x1)) / width, (y1 + bottom * (y2 - y1)) / height)
        x, y = center(box)
        if abs(x - reference_x) <= .09 and abs(y - reference_y) <= .13:
            candidates.append(box)
    if len(candidates) != 1:
        return result
    left, top, right, bottom = candidates[0]
    w, h = right - left, bottom - top
    return dict(bbox=clamp_box((left - .12 * w, top - .26 * h, right + .12 * w, bottom + .06 * h)),
                source='face_detection', landmarks=None)


def gaze_target(frame, tracks, sample, estimator, settings, detector=None):
    child, adult = (observe_face(tracker, detector, frame, sample.time_s) for tracker in tracks)
    targets = [dict(id=key, bbox=box) for key, box in sample.objects.items()]
    if adult['source'] != 'lost':
        targets.append(dict(id=ADULT_FACE, bbox=adult['bbox']))
    height, width = frame.shape[:2]
    pose = head_pose(child.get('landmarks'), width, height, settings.get('max_pose_reprojection_px', 12.0))
    angles = {key: pose[key] for key in ('yaw_deg', 'pitch_deg', 'roll_deg') if key in pose}
    row = dict(frame_index=sample.frame_index, time_s=sample.time_s, target='unavailable',
               child_box=child['bbox'] if child['source'] != 'lost' else None, gaze_point=None,
               head_pose_deg=angles or None, child_head_source=child['source'],
               visible_target_ids=[target['id'] for target in targets])
    if estimator is None or row['child_box'] is None or not targets:
        return row

    prediction, _ = estimator.predict(frame, row['child_box'], targets)
    row.update(target=prediction['target'], gaze_point=prediction['gaze_point'])
    x, y = row['gaze_point']
    if (row['target'] == 'ambiguous' and prediction['in_frame_score'] >= settings['min_in_frame']
            and prediction['heatmap_peak'] >= settings['min_heatmap_peak']
            and prediction['heatmap_spread'] <= settings['max_heatmap_spread']
            and all(not x1 <= x <= x2 or not y1 <= y <= y2 for x1, y1, x2, y2 in
                    (target['bbox'] for target in targets))):
        row['target'] = OTHER
    return row


def measure_gaze(source, samples, layout, windows, period_s, settings, estimator):
    capture = cv2.VideoCapture(str(source))
    rows = []
    gaze_step = max(1, round(1 / (period_s * settings['gaze_fps'])))
    sample_iter = iter(samples[::gaze_step])
    sample = next(sample_iter, None)
    finish = max(window['end_s'] for window in windows)
    try:
        with ExitStack() as stack:
            tracks = tracked_faces(layout, stack)
            detector = stack.enter_context(mp.solutions.face_detection.FaceDetection(
                model_selection=1, min_detection_confidence=.38,
            ))
            frame_index = 0
            while sample is not None and sample.time_s < finish:
                ok, frame = capture.read()
                if not ok:
                    raise RuntimeError('Bakış ölçümünde kaynak kare okunamadı.')
                if frame_index == sample.frame_index:
                    if any(window['baseline_start_s'] <= sample.time_s < window['end_s'] for window in windows):
                        rows.append(gaze_target(frame, tracks, sample, estimator, settings, detector))
                    else:
                        for tracker in tracks:
                            tracker.update(frame, sample.time_s)
                    sample = next(sample_iter, None)
                frame_index += 1
    finally:
        capture.release()
    return rows, period_s * gaze_step


def analyze_gaze(source, result, samples, layout, period_s, enabled=True):
    events = result['events']
    duration = result['video']['duration_s']
    windows = []
    for index, event in enumerate(events):
        next_start = next((later['first_evidence_s'] for later in events[index + 1:]
                           if later['first_evidence_s'] > event['first_evidence_s']), None)
        windows.append(observation_window(event, duration, next_start))

    resolved = [window for event, window in zip(events, windows) if event['target_id'] is not None]
    status = 'disabled' if not enabled else 'no_resolved_pointing_target'
    rows = []
    gaze_period = period_s
    details = {}
    if enabled and resolved:
        settings = gaze_settings()
        details['model'] = settings['gaze_model']
        try:
            estimator = load_estimator(settings)
        except (ImportError, OSError, RuntimeError, ValueError) as exc:
            status = 'model_unavailable'
            details['error'] = str(exc)
            estimator = None
        else:
            status = 'measured'
            details['device'] = estimator.device
        rows, gaze_period = measure_gaze(source, samples, layout, resolved, period_s, settings, estimator)
        if status == 'measured' and not any(row['gaze_point'] is not None for row in rows):
            status = 'insufficient_gaze_inputs'

    result['gaze'] = dict(status=status, sample_period_s=gaze_period, samples=rows, **details)
    for event, window in zip(events, windows):
        event['orientation'] = evaluate_orientation(event, rows, gaze_period, window, status)
