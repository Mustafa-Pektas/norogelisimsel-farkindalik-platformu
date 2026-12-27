"""Local speech evidence for guided video. Requires existing faster-whisper weights."""

import json
import os
import sys

os.environ['HF_HUB_OFFLINE'] = '1'
from faster_whisper import WhisperModel  # noqa: E402


MAX_NO_SPEECH_PROB = 0.50
MIN_AVG_LOGPROB = -1.50


def main():
    video, model_path = sys.argv[1:]
    model = WhisperModel(model_path, device='cpu', compute_type='int8',
                         cpu_threads=4, local_files_only=True)
    segments, _ = model.transcribe(video, language='tr', word_timestamps=True,
                                  condition_on_previous_text=False, vad_filter=False)
    words = []
    for segment in segments:
        # Filter classic silence-tail Whisper hallucinations ("Abone olmayı unutmayın", "kek, kek")
        # while preserving soft real single-word Turkish calls (empirically no_speech <= 0.03, logprob >= -1.2).
        if getattr(segment, 'no_speech_prob', 0.0) > MAX_NO_SPEECH_PROB:
            continue
        if getattr(segment, 'avg_logprob', 0.0) < MIN_AVG_LOGPROB:
            continue
        for word in segment.words or []:
            words.append({'text': word.word.strip(), 'start': word.start,
                          'end': word.end, 'confidence': word.probability})
    print(json.dumps(words, ensure_ascii=True, allow_nan=False))


if __name__ == '__main__':
    main()
