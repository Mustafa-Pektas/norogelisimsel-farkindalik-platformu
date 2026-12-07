"""Saved-run contract tests. No model, video decoding, network or GPU calls."""
import copy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from evaluate_recorded_run import load_run, run


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False), encoding='utf-8')


class RecordedEvaluationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.source = self.base / 'saved'
        self.source.mkdir()
        self.details = self.source / 'details'
        self.details.mkdir()
        self.rows = [dict(frame_index=i, time_s=i / 24, decoder_time_s=i / 24, valid=True) for i in range(96)]
        self.frames()
        candidate = dict(candidate_id='candidate_001', start_s=1., end_s=2., first_high_evidence_s=1.)
        for method in ('raw', 'ema_050'):
            write(self.details / (method + '.json'), {'candidates': [copy.deepcopy(candidate)]})
        self.result = dict(schema_version='d01-fast-result-1.0', method='mediapipe_pnp_flow',
            video_hash='a' * 64, video_metadata=dict(fps=24, duration_s=4., decoded_frame_count=96),
            counts=dict(processed=96, valid=96, invalid=0),
            callTiming=dict(source='unknown', startS=None, endS=None))
        write(self.source / 'state.json', dict(status='completed', processed_frames=96, valid_frames=96))
        self.publish()

    def frames(self):
        (self.details / 'frames.jsonl').write_text('\n'.join(json.dumps(row) for row in self.rows), encoding='utf-8')

    def publish(self):
        self.result['detail_files'] = {p.name: dict(path='details/' + p.name,
            sha256=hashlib.sha256(p.read_bytes()).hexdigest()) for p in self.details.iterdir()}
        write(self.source / 'result.json', self.result)

    def labels(self, *, reviewed=True, start=1., end=2., direction=None):
        label = dict(id='human_1', start_s=start, end_s=end)
        if direction is not None:
            label.update(call_id='call_1', direction_correct=direction)
        path = self.base / 'labels.json'
        write(path, dict(video_sha256='a' * 64, reviewed=reviewed, reviewer='Synthetic test reviewer',
            intervals=[dict(start_s=0, end_s=4, complete=True, movements=[label])]))
        return path

    def test_unreviewed_replay_is_yellow_and_template_is_not_ground_truth(self):
        before = {str(p): p.read_bytes() for p in self.source.rglob('*') if p.is_file()}
        output = self.base / 'evaluation'
        checked = run(self.source, output)
        self.assertEqual(checked['indicator'], 'yellow')
        self.assertEqual(checked['scope'], 'manual_label_agreement_not_child_development')
        template = json.loads((output / 'label_template.json').read_text(encoding='utf-8'))
        self.assertIs(template['reviewed'], False)
        self.assertIs(template['intervals'][0]['complete'], False)
        self.assertEqual(template['intervals'][0]['movements'], [])
        self.assertEqual(before, {str(p): p.read_bytes() for p in self.source.rglob('*') if p.is_file()})
        self.assertTrue((output / 'report.html').is_file())
        self.assertTrue((output / 'errors.csv').is_file())
        with self.assertRaises(FileExistsError):
            run(self.source, output)

    def test_reviewed_timing_agreement_and_mismatch_stay_engineering_results(self):
        exact = run(self.source, self.base / 'exact', self.labels())
        self.assertEqual(exact['indicator'], 'green')
        self.assertEqual(exact['methods']['ema_050']['counts']['matched'], 1)
        late = run(self.source, self.base / 'late', self.labels(start=1.3))
        self.assertEqual(late['indicator'], 'red')
        self.assertEqual(late['methods']['ema_050']['timing_errors'], 1)
        self.assertEqual(late['methods']['ema_050']['direction_compared'], 0)

    def test_known_call_never_invents_direction_from_pose(self):
        self.result['callTiming'] = dict(source='manual_user_input', startS=.4, endS=.8)
        self.publish()
        checked = run(self.source, self.base / 'direction', self.labels(direction=True))
        self.assertEqual(checked['indicator'], 'yellow')
        record = checked['methods']['ema_050']['records'][0]
        self.assertIsNone(record['predicted_direction'])
        self.assertFalse(record['direction_error'])

    def test_unreviewed_annotations_do_not_turn_into_reference_movements(self):
        checked = run(self.source, self.base / 'draft', self.labels(reviewed=False))
        self.assertEqual(checked['indicator'], 'yellow')
        self.assertEqual(checked['methods']['ema_050']['paired_count'], 0)

    def test_missing_measurements_prevent_green(self):
        for row in self.rows[24:48]:
            row['valid'] = False
        self.frames()
        self.result['counts'].update(valid=72, invalid=24)
        write(self.source / 'state.json', dict(status='completed', processed_frames=96, valid_frames=72))
        self.publish()
        checked = run(self.source, self.base / 'gaps', self.labels())
        self.assertEqual(checked['indicator'], 'yellow')

    def test_corrupted_artifact_wrong_video_hash_and_source_output_are_rejected(self):
        frames = self.details / 'frames.jsonl'
        original = frames.read_bytes()
        frames.write_bytes(original + b'\n')
        with self.assertRaisesRegex(ValueError, 'identity/path'):
            load_run(self.source)
        frames.write_bytes(original)
        labels = self.labels()
        data = json.loads(labels.read_text()); data['video_sha256'] = 'b' * 64; write(labels, data)
        with self.assertRaisesRegex(ValueError, 'SHA256'):
            run(self.source, self.base / 'wrong', labels)
        with self.assertRaisesRegex(ValueError, 'outside'):
            run(self.source, self.source / 'output')
        self.assertFalse((self.base / 'wrong').exists())

    def test_duplicate_decoder_times_and_inconsistent_counts_are_rejected(self):
        self.rows[1]['decoder_time_s'] = self.rows[0]['decoder_time_s']
        self.frames(); self.publish()
        with self.assertRaisesRegex(ValueError, 'times'):
            load_run(self.source)
        self.rows[1]['decoder_time_s'] = 1 / 24
        self.frames(); self.result['counts']['processed'] = 95; self.publish()
        with self.assertRaisesRegex(ValueError, 'timeline/counts'):
            load_run(self.source)

    def test_path_escape_and_failed_source_run_are_rejected(self):
        self.result['detail_files']['raw.json']['path'] = '../raw.json'
        write(self.source / 'result.json', self.result)
        with self.assertRaisesRegex(ValueError, 'identity/path'):
            load_run(self.source)
        write(self.source / 'state.json', dict(status='running'))
        with self.assertRaisesRegex(ValueError, 'completed'):
            load_run(self.source)

    def test_invalid_json_shapes_fail_without_partial_output(self):
        labels = self.base / 'invalid_labels.json'
        write(labels, [])
        with self.assertRaisesRegex(ValueError, 'labels must be'):
            run(self.source, self.base / 'invalid_output', labels)
        self.assertFalse((self.base / 'invalid_output').exists())
        original = copy.deepcopy(self.result)
        for key in ('video_metadata', 'counts', 'detail_files'):
            self.result = copy.deepcopy(original)
            self.result[key] = []
            write(self.source / 'result.json', self.result)
            with self.assertRaises(ValueError):
                load_run(self.source)
        write(self.source / 'state.json', [])
        with self.assertRaisesRegex(ValueError, 'JSON objects'):
            load_run(self.source)


if __name__ == '__main__':
    unittest.main()
