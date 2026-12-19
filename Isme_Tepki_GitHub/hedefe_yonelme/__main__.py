"""MP4'ten D02 yönelme ve D03 işaret adaylarını çıkar."""

import argparse
from contextlib import nullcontext
from datetime import datetime
from pathlib import Path
import subprocess
import tempfile

import cv2
import numpy as np

from ses_yonelme.sesyon.pipeline import ffmpeg_executable, json_write

from .bakis import analyze_gaze
from .goruntu import Observer, find_layout
from .isaret import HANDS, Sample, pointing_events
from .nesne import BLUE, RED, direction_matches_box, pointing_target, stable_objects


def measure(source, *, actor_id='adult'):
    capture = cv2.VideoCapture(str(source))
    try:
        fps = float(capture.get(cv2.CAP_PROP_FPS))
        if not capture.isOpened() or not np.isfinite(fps) or fps <= 0:
            raise ValueError('Video açılamadı veya kare hızı okunamadı.')
        width = int(capture.get(cv2.CAP_PROP_FRAME_WIDTH))
        height = int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT))
        if min(width, height) < 32:
            raise ValueError('Video boyutu görüntü ölçümü için yetersiz.')
        layout = find_layout(capture, fps)
        if not capture.set(cv2.CAP_PROP_POS_FRAMES, 0):
            raise ValueError('Video başlangıcına dönülemedi.')
        stride = max(1, round(fps / 12))
        samples = []
        frame_index = 0
        first_pts = None
        with Observer(layout, actor_id=actor_id) if layout is not None else nullcontext() as observer:
            while True:
                ok, frame = capture.read()
                if not ok:
                    break
                time_s = frame_index / fps
                pts = capture.get(cv2.CAP_PROP_POS_MSEC) / 1000
                if first_pts is None:
                    first_pts = pts
                if pts > first_pts and abs(pts - first_pts - time_s) > max(.025, .65 / fps):
                    raise ValueError('Bu pilot sabit kare hızlı MP4 bekliyor. Video zamanları düzenli değil.')
                if frame_index % stride == 0:
                    sample = (observer.observe(frame, frame_index, time_s) if observer else
                              Sample(frame_index, time_s, False, {}))
                    samples.append(sample)
                frame_index += 1
        if not samples:
            raise ValueError('Video karesi okunamadı.')
        video = dict(path=str(source), width=width, height=height, fps=fps, frame_count=frame_index,
                     duration_s=frame_index / fps, time_base='fixed_frame_rate')
        return video, stable_objects(samples), stride / fps, layout
    finally:
        capture.release()


def summarize(video, samples, sample_period_s, layout, *, actor_id='adult'):
    events = pointing_events(samples, sample_period_s, actor_id=actor_id)
    size = video['width'], video['height']
    object_ids = (BLUE,) if actor_id == 'child' else (BLUE, RED)
    for event in events:
        measure_target = pointing_target(event, samples, size, sample_period_s, target_ids=object_ids)
        event.update(target_id=measure_target['target_id'], target_measurement=measure_target)
    observed = {hand: sum(sample.hands.get(hand) is not None for sample in samples) for hand in HANDS}
    observed_either = sum(any(observation is not None for observation in sample.hands.values())
                         for sample in samples)
    if events:
        status = 'pointing_detected'
    elif observed_either >= max(3, .5 * len(samples)):
        status = 'no_pointing_detected'
    else:
        status = 'insufficient_observation'
    observation = dict(layout_found=layout is not None, sampled_frames=len(samples),
                       sample_period_s=sample_period_s, hand_observed_frames=observed,
                       object_observed_frames={key: sum(key in sample.objects for sample in samples)
                                               for key in object_ids})
    observation[f'{actor_id}_tracked_frames'] = sum(sample.actor_tracked for sample in samples)
    result = dict(schema_version=1, video=video, status=status, events=events, observation=observation)
    if actor_id == 'child':
        result.update(behavior_id='D03', request_context='not_assessed')
    return result


def overlay(frame, time_s, sample, events, gaze, *, behavior_id='D02'):
    active = [event for event in events if event['first_evidence_s'] <= time_s <= (
        event['end_s'] if event['end_s'] is not None else event['last_evidence_s']
    )]
    confirmed = {event['hand'] for event in active}
    identified = {event['target_id'] for event in active
                  if event['target_id'] is not None and event['target_measurement']['start_s'] <= time_s}
    height, width = frame.shape[:2]
    states = {
        'pointing': ('Isaret algilandi', (100, 235, 100)),
        'candidate': ('Isaret adayi', (0, 200, 255)),
        'observed': ('El izleniyor', (230, 230, 230)),
        'unavailable': ('El olcumu yok', (170, 170, 255)),
    }
    state = 'unavailable'
    if confirmed:
        state = 'pointing'
    elif any(hand and hand.direction is not None for hand in sample.hands.values()):
        state = 'candidate'
    elif any(hand is not None for hand in sample.hands.values()):
        state = 'observed'
    for key, box in sample.objects.items():
        x1, y1, x2, y2 = (round(value * extent) for value, extent in zip(box, (width, height, width, height)))
        supports_target = key in identified and any(hand in confirmed and observation is not None
                                                   and observation.direction is not None
                                                   and direction_matches_box(observation, box, (width, height))
                                                   for hand, observation in sample.hands.items())
        color = (245, 155, 45) if key == BLUE else (60, 90, 255)
        if supports_target:
            color = states['pointing'][1]
        cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
        object_label = key.replace('_', ' ')
        (label_width, _), _ = cv2.getTextSize(object_label, cv2.FONT_HERSHEY_SIMPLEX, .42, 1)
        cv2.putText(frame, object_label, (max(0, min(x1, width - label_width - 4)), max(20, y1 - 5)),
                    cv2.FONT_HERSHEY_SIMPLEX, .42, color, 1, cv2.LINE_AA)
    for hand, observation in sample.hands.items():
        if observation is None:
            continue
        wrist = tuple(round(value) for value in observation.wrist)
        cv2.circle(frame, wrist, 4, states['observed'][1], -1, cv2.LINE_AA)
        if observation.direction is not None:
            base = tuple(round(value) for value in observation.knuckle)
            reach = max(30, round(frame.shape[1] * .08))
            tip = tuple(round(value + reach * direction)
                        for value, direction in zip(observation.fingertip, observation.direction))
            color = states['pointing' if hand in confirmed else 'candidate'][1]
            cv2.arrowedLine(frame, base, tip, color, 3, cv2.LINE_AA, tipLength=.16)
    label, color = states[state]
    scale = max(.4, min(.66, frame.shape[1] / 1000))
    text = f'{behavior_id}   {time_s:.2f}s   {label}'
    if active:
        target = next(iter(identified)) if len(identified) == 1 else 'belirsiz'
        text += ' | Hedef: ' + target.replace('_', ' ')
    if gaze is not None and gaze['gaze_point'] is not None:
        x, y = (round(value * extent) for value, extent in zip(gaze['gaze_point'], frame.shape[1::-1]))
        cv2.circle(frame, (x, y), 8, (245, 95, 250), 2, cv2.LINE_AA)
        labels = {'ambiguous': 'belirsiz', 'offscreen': 'kadraj disi', 'yuz_yetiskin': 'yetiskin yuzu'}
        text += ' | Bakis: ' + labels.get(gaze['target'], gaze['target'].replace('_', ' '))
    (text_width, height), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, scale, 1)
    cv2.rectangle(frame, (4, 4), (min(frame.shape[1] - 4, 20 + text_width), 20 + height), (32, 32, 32), -1)
    cv2.putText(frame, text, (12, 12 + height), cv2.FONT_HERSHEY_SIMPLEX, scale, color, 1, cv2.LINE_AA)


def render(source, output, result, samples):
    video = result['video']
    behavior_id = result.get('behavior_id', 'D02')
    gaze_result = result.get('gaze', {})
    gaze_rows = iter(gaze_result.get('samples', ()))
    with tempfile.TemporaryDirectory(prefix='render_', dir=output) as temporary:
        raw = Path(temporary) / 'frames.mp4'
        capture = cv2.VideoCapture(str(source))
        writer = cv2.VideoWriter(str(raw), cv2.VideoWriter_fourcc(*'mp4v'), video['fps'],
                                 (video['width'], video['height']))
        try:
            if not writer.isOpened():
                raise RuntimeError('MP4 yazıcısı açılamadı.')
            sample_index = 0
            last_gaze = None
            next_gaze = next(gaze_rows, None)
            for frame_index in range(video['frame_count']):
                ok, frame = capture.read()
                if not ok:
                    raise RuntimeError('İşaretli video hazırlanırken kare okunamadı.')
                if sample_index + 1 < len(samples) and samples[sample_index + 1].frame_index == frame_index:
                    sample_index += 1
                time_s = frame_index / video['fps']
                if next_gaze is not None and next_gaze['frame_index'] == frame_index:
                    last_gaze = next_gaze
                    next_gaze = next(gaze_rows, None)
                gaze = last_gaze if (last_gaze is not None
                                    and time_s - last_gaze['time_s'] < gaze_result['sample_period_s']) else None
                overlay(frame, time_s, samples[sample_index], result['events'], gaze, behavior_id=behavior_id)
                writer.write(frame)
        finally:
            writer.release()
            capture.release()
        annotated = Path(temporary) / 'annotated.mp4'
        subprocess.run([ffmpeg_executable(), '-v', 'error', '-i', str(raw), '-i', str(source),
                        '-map', '0:v:0', '-map', '1:a:0?', '-c:v', 'libx264', '-pix_fmt', 'yuv420p',
                        '-crf', '20', '-c:a', 'copy', '-movflags', '+faststart', str(annotated)], check=True)
        annotated.rename(output / 'isaretli_video.mp4')


def main():
    parser = argparse.ArgumentParser(description='MP4 videodan D02 yönelme veya D03 işaret adaylarını çıkarır.')
    parser.add_argument('--video', required=True, type=Path, help='Kaynak MP4')
    parser.add_argument('--out', type=Path, help='Yeni çıktı klasörü')
    parser.add_argument('--behavior', choices=('d02', 'd03'), default='d02', help='Analiz edilecek davranış')
    parser.add_argument('--no-gaze', action='store_true', help='D02 bakış ölçümünü atla')
    args = parser.parse_args()
    source = args.video.resolve()
    if not source.is_file() or source.suffix.lower() != '.mp4':
        parser.error('Var olan bir MP4 dosyası gerekli.')
    default_out = (Path(__file__).resolve().parents[1] / 'outputs' / args.behavior
                   / datetime.now().strftime('%Y%m%d_%H%M%S_%f'))
    output = (args.out or default_out).resolve()
    if output.exists():
        parser.error('Çıktı klasörü zaten var. Yeni bir klasör adı kullanın.')

    try:
        actor_id = 'child' if args.behavior == 'd03' else 'adult'
        video, samples, sample_period, layout = measure(source, actor_id=actor_id)
        result = summarize(video, samples, sample_period, layout, actor_id=actor_id)
        if args.behavior == 'd02':
            analyze_gaze(source, result, samples, layout, sample_period, enabled=not args.no_gaze)
        output.mkdir(parents=True)
        render(source, output, result, samples)
        json_write(output / 'isaretler.json', result)
    except (ValueError, OSError, RuntimeError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f'{args.behavior.upper()}: {exc}\n')
    print(f"{len(result['events'])} işaret olayı | {result['status']} | {output}")


if __name__ == '__main__':
    main()
