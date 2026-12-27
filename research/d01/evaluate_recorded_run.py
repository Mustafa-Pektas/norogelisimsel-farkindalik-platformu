"""Offline manual-label agreement for completed D01 fast jobs; no inference/network.

Uses label_agreement.py adapted from video_analizi 606a42f. Saved candidates are
evaluated as-is; this command never reruns the detector or infers a gaze target.
"""
import argparse
import hashlib
import html
import json
import math
from pathlib import Path

from label_agreement import evaluate, export_csv


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def reject_constant(value):
    raise ValueError('Non-finite JSON number: ' + value)


def read(path, limit=1024 * 1024):
    if not path.is_file() or path.stat().st_size > limit:
        raise ValueError('Missing or oversized analysis file: ' + path.name)
    return json.loads(path.read_text(encoding='utf-8-sig'), parse_constant=reject_constant)


def load_run(directory):
    directory = Path(directory).resolve()
    state_path, result_path = directory / 'state.json', directory / 'result.json'
    state, result = read(state_path), read(result_path)
    if not isinstance(state, dict) or not isinstance(result, dict):
        raise ValueError('Saved state and result must be JSON objects.')
    if (state.get('status') != 'completed' or result.get('schema_version') != 'd01-fast-result-1.0'
            or result.get('method') != 'mediapipe_pnp_flow'):
        raise ValueError('A completed d01-fast-result-1.0 run is required.')
    video_hash = result.get('video_hash')
    if not isinstance(video_hash, str) or len(video_hash) != 64 or any(c not in '0123456789abcdef' for c in video_hash):
        raise ValueError('Invalid video SHA256.')
    meta = result.get('video_metadata', {})
    if not isinstance(meta, dict):
        raise ValueError('Saved video metadata must be a JSON object.')
    fps, duration, count = meta.get('fps'), meta.get('duration_s'), meta.get('decoded_frame_count')
    counts = result.get('counts', {})
    if not isinstance(counts, dict) or any(type(counts.get(key)) is not int for key in ('processed', 'valid', 'invalid')):
        raise ValueError('Saved frame counts must be integers.')
    if (not finite(fps) or fps != 24 or not finite(duration) or duration <= 0
            or type(count) is not int or not 0 < count <= 100000
            or abs(duration - count / fps) > .001
            or counts.get('processed') != count or state.get('processed_frames') != count
            or state.get('valid_frames') != counts['valid']):
        raise ValueError('Saved video timeline/counts are inconsistent or not CFR24.')
    sources = {state_path: digest(state_path), result_path: digest(result_path)}
    references = result.get('detail_files', {})
    if not isinstance(references, dict):
        raise ValueError('Saved artifact references must be a JSON object.')
    files = {}
    for name in ('frames.jsonl', 'raw.json', 'ema_050.json'):
        ref = references.get(name, {})
        path = directory / 'details' / name
        if (not isinstance(ref, dict) or ref.get('path') != 'details/' + name or path.resolve().parent != (directory / 'details').resolve()
                or not path.is_file() or path.is_symlink() or path.stat().st_size > 32 * 1024 * 1024
                or digest(path) != ref.get('sha256')):
            raise ValueError('Saved artifact identity/path mismatch: ' + name)
        sources[path] = digest(path)
        files[name] = path
    rows = []
    previous_time = -1
    for line in files['frames.jsonl'].read_text(encoding='utf-8-sig').splitlines():
        if not line.strip():
            continue
        original = json.loads(line, parse_constant=reject_constant)
        if not isinstance(original, dict):
            raise ValueError('Saved frames must be JSON objects.')
        index = original.get('frame_index')
        time = original.get('decoder_time_s', original.get('time_s'))
        valid = original.get('valid')
        if type(index) is not int or index != len(rows) or type(valid) is not bool:
            raise ValueError('Saved frame identity/validity is inconsistent.')
        if time is not None:
            if not finite(time) or not previous_time < time < duration:
                raise ValueError('Saved frame times must be finite, increasing and inside the video.')
            previous_time = time
        rows.append(dict(frame_index=index, time_s=time, valid=valid))
    if (len(rows) != count or counts.get('valid') != sum(row['valid'] for row in rows)
            or counts.get('invalid') != count - sum(row['valid'] for row in rows)):
        raise ValueError('Saved frame counts do not match the run result.')
    detections = {}
    for method in ('raw', 'ema_050'):
        detected = read(files[method + '.json'], limit=32 * 1024 * 1024)
        if not isinstance(detected, dict):
            raise ValueError('Saved candidate details must be JSON objects.')
        candidates = detected.get('candidates')
        if not isinstance(candidates, list) or len(candidates) > count:
            raise ValueError('Invalid saved candidate list.')
        ids = set()
        for candidate in candidates:
            if not isinstance(candidate, dict):
                raise ValueError('Saved candidates must be JSON objects.')
            identity = candidate.get('candidate_id')
            if not isinstance(identity, str) or not identity or identity in ids:
                raise ValueError('Saved candidate IDs must be unique.')
            ids.add(identity)
            for key in ('start_s', 'end_s', 'first_high_evidence_s', 'last_supported_time_s'):
                value = candidate.get(key)
                if value is not None and (not finite(value) or not 0 <= value <= duration):
                    raise ValueError('Saved candidate time is outside the video.')
            if candidate.get('start_s') is not None and candidate.get('end_s') is not None:
                if candidate['end_s'] < candidate['start_s']:
                    raise ValueError('Saved candidate end precedes its start.')
        detections[method] = detected
    timing = result.get('callTiming')
    calls = []
    if timing is not None:
        if not isinstance(timing, dict) or timing.get('source') not in (
                'unknown', 'manual_user_input', 'automatic_word_timing'):
            raise ValueError('Unsupported saved call timing source.')
        start, end = timing.get('startS'), timing.get('endS')
        if timing['source'] == 'unknown':
            if start is not None or end is not None:
                raise ValueError('Unknown call timing must remain null.')
        else:
            if not finite(start) or not finite(end) or not 0 <= start <= end <= duration:
                raise ValueError('Saved call timing is invalid.')
            calls.append(dict(call={'id': 'call_1', 'start_s': start, 'end_s': end,
                'timing_source': timing['source']}, methods={method: [
                    dict(candidate_id=c['candidate_id'], direction={'correct': None})
                    for c in detected['candidates']] for method, detected in detections.items()}))
    comparison_input = dict(video={'sha256': video_hash, 'fps': fps},
                            selected_method='ema_050', calls=calls)
    return comparison_input, detections, rows, duration, sources, result


def report_html(comparison):
    esc = lambda value: html.escape(str(value))
    sections = []
    for method, summary in comparison['methods'].items():
        sections.append('<h2>' + esc(method) + '</h2><p>' + esc(summary['label']) + '</p>')
        sections.append('<p>' + esc(summary['counts']) + '</p>')
        sections.extend('<p>' + esc(message) + '</p>' for message in summary['messages'])
        sections.append('<table><tr><th>Manuel / aday</th><th>Durum</th><th>Bulgular</th><th>Olası açıklama</th></tr>')
        for record in summary['records']:
            sections.append('<tr>' + ''.join('<td>' + esc(value) + '</td>' for value in (
                str(record['manual_id']) + ' / ' + str(record['candidate_id']), record['status'],
                ' '.join(record['facts']), ' '.join(record['possible_causes']))) + '</tr>')
        sections.append('</table>')
    return ('<!doctype html><html lang="tr"><meta charset="utf-8"><title>D01 etiket karşılaştırması</title>'
        '<style>body{font:16px/1.5 system-ui;max-width:1100px;margin:24px auto;padding:16px}'
        'table{border-collapse:collapse;width:100%}td,th{border:1px solid #ccc;padding:8px;text-align:left}</style>'
        '<h1>D01 kayıtlı analiz / manuel etiket karşılaştırması</h1><p>' + esc(comparison['note'])
        + '</p><p>Bu gösterge çocuğun gelişimi veya klinik riski değildir. Baş ölçümünden yön doğruluğu çıkarılmaz.</p>'
        + ''.join(sections) + '</html>')


def run(directory, output, labels_path=None, rules=None):
    source = Path(directory).resolve()
    output = Path(output).resolve()
    if output == source or source in output.parents:
        raise ValueError('Evaluation output must be outside the source run directory.')
    comparison_input, detections, rows, duration, sources, saved = load_run(source)
    labels = read(Path(labels_path)) if labels_path is not None else None
    if labels is not None and not isinstance(labels, dict):
        raise ValueError('Manual labels must be a JSON object.')
    labels_hash = digest(Path(labels_path)) if labels_path is not None else None
    comparison = evaluate(labels, comparison_input, detections, rows, duration, rules)
    comparison['provenance'] = dict(source_run=str(source), source_schema=saved['schema_version'],
        video_sha256=saved['video_hash'], labels_sha256=labels_hash,
        source_files={str(path.relative_to(source)): value for path, value in sources.items()},
        source_branch='video_analizi', source_commit='606a42f404d276ce248588660bc9d8c29d4c7166',
        scope='saved_candidates_only_no_inference_no_target_estimation')
    output.mkdir(parents=True, exist_ok=False)
    def write(name, value):
        (output / name).write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + '\n', encoding='utf-8')
    try:
        export_csv(output / 'errors.csv', comparison)
        (output / 'report.html').write_text(report_html(comparison), encoding='utf-8')
        if labels is None:
            write('label_template.json', dict(video_sha256=saved['video_hash'], reviewed=False, reviewer='',
                intervals=[dict(start_s=0, end_s=duration, complete=False, movements=[])]))
        if any(digest(path) != value for path, value in sources.items()):
            raise ValueError('Source run changed during evaluation; result is not accepted.')
        write('comparison.json', comparison)
        write('state.json', {'status': 'completed', 'source_unchanged': True})
    except BaseException:
        write('state.json', {'status': 'failed'})
        raise
    return comparison


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run', type=Path, required=True, help='Completed fast CLI directory containing result.json/state.json/details')
    parser.add_argument('--output', type=Path, required=True, help='New directory outside the source run')
    parser.add_argument('--labels', type=Path, help='Reviewed interval/movement labels; omit to create an unreviewed template')
    args = parser.parse_args()
    try:
        comparison = run(args.run, args.output, args.labels)
    except (ValueError, OSError, KeyError, TypeError) as error:
        parser.exit(1, 'Evaluation failed: ' + str(error) + '\n')
    print(json.dumps({'indicator': comparison['indicator'], 'scope': comparison['scope'],
                      'output': str(args.output)}, ensure_ascii=True))


if __name__ == '__main__':
    main()
