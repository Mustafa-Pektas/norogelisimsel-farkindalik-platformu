"""Local speech evidence for guided video. Requires existing faster-whisper weights."""

import json
import os
import sys

os.environ['HF_HUB_OFFLINE'] = '1'
from faster_whisper import WhisperModel  # noqa: E402


def main():
    video, model_path = sys.argv[1:]
    model = WhisperModel(model_path, device='cpu', compute_type='int8',
                         cpu_threads=4, local_files_only=True)
    segments, _ = model.transcribe(video, language='tr', word_timestamps=True,
                                  condition_on_previous_text=False, vad_filter=False)
    words = []
    for segment in segments:
        for word in segment.words or []:
            words.append({'text': word.word.strip(), 'start': word.start,
                          'end': word.end, 'confidence': word.probability})
    print(json.dumps(words, ensure_ascii=True, allow_nan=False))


if __name__ == '__main__':
    main()
