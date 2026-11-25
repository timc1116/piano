"""Prepare a local, editable excerpt for checking notes in a mixed recording."""
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import soundfile as sf

from . import project_store
from .backends.base import TranscriptionRequest
from .backends.basic_pitch import BasicPitchBackend
from .midi_io import export_midi
from .model import sha256, write_json


def review_window(audio, rate):
    """Propose 20 seconds with sustained energy and attacks. Timbre is unverified."""
    step = max(1, round(rate * .05))
    count = len(audio) // step
    width = round(20 * rate / step)
    if len(audio) < 15 * rate:
        raise ValueError('候选不足 15 秒')
    if count <= width:
        return 0, len(audio)
    blocks = audio[:count * step].reshape(count, step, -1)
    rms = np.sqrt(np.mean(blocks ** 2, axis=(1, 2)))
    attacks = np.maximum(0, np.diff(rms, prepend=rms[0]))
    def evidence(start):
        region = slice(start, start + width)
        return np.percentile(rms[region], 25) * np.mean(attacks[region])

    start = max(range(0, count - width + 1, 10), key=evidence) * step
    return start, start + width * step


def generate(row, target):
    target = Path(target)
    if target.suffix.lower() != '.piano' or target.exists():
        raise ValueError('请选择尚不存在的 .piano 文件')
    source = Path(row['path'])
    if sha256(source) != row['id']:
        raise ValueError('候选音频校验失败，请重新打开工程')
    with TemporaryDirectory() as temp:
        folder = Path(temp)
        audio, rate = sf.read(str(source), dtype='float32', always_2d=True)
        start, end = review_window(audio, rate)
        clip = folder / 'Cover-excerpt.wav'
        sf.write(str(clip), audio[start:end], rate, subtype='PCM_16')
        piece = BasicPitchBackend().transcribe(TranscriptionRequest(clip, folder))
        if not piece['notes']:
            raise ValueError('所选片段没有可用音符，请人工听审')
        piece['cover_excerpt'] = dict(candidate_id=row['id'], song_id=row.get('songId', ''),
                                      label=row['label'], start=start/rate, end=end/rate,
                                      review='混音转写 · 乐器归属、音高、节奏及拍点待校对')
        score, midi = folder/'piece.json', folder/'transcription.mid'
        write_json(score, piece)
        export_midi(piece, midi)
        project_store.create_project(target, source, clip, score, midi, dict(
            recording_sha256=row['id'], input_sha256=sha256(clip),
            start_seconds=start/rate, end_seconds=end/rate))
    return target
