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
    # Take the largest value for step.
    step = max(1, round(rate * .05))
    # Divide into whole units for count.
    count = len(audio) // step
    # Round the computed width.
    width = round(20 * rate / step)
    # Reject this input when len(audio) < 15 * rate.
    if len(audio) < 15 * rate:
        raise ValueError('候选不足 15 秒')
    # Exit early when count <= width.
    if count <= width:
        return 0, len(audio)
    # Use reshape on audio[:count * step] to compute blocks.
    blocks = audio[:count * step].reshape(count, step, -1)
    # Use sqrt on np to compute rms.
    rms = np.sqrt(np.mean(blocks ** 2, axis=(1, 2)))
    # Use maximum on np to compute attacks.
    attacks = np.maximum(0, np.diff(rms, prepend=rms[0]))
    def evidence(start):
        # Use slice to compute region.
        region = slice(start, start + width)
        return np.percentile(rms[region], 25) * np.mean(attacks[region])

    # Scale the value for start.
    start = max(range(0, count - width + 1, 10), key=evidence) * step
    return start, start + width * step


# Generate.
def generate(row, target):
    # Use path to compute target.
    target = Path(target)
    # Reject this input when target.suffix.lower() != '.piano' or target.exists().
    if target.suffix.lower() != '.piano' or target.exists():
        raise ValueError('请选择尚不存在的 .piano 文件')
    # Use path to compute source.
    source = Path(row['path'])
    # Reject this input when sha256(source) != row['id'].
    if sha256(source) != row['id']:
        raise ValueError('候选音频校验失败，请重新打开工程')
    # Keep temporary directory scoped to this block.
    with TemporaryDirectory() as temp:
        # Use path to compute folder.
        folder = Path(temp)
        # Use read on sf to compute audio, rate.
        audio, rate = sf.read(str(source), dtype='float32', always_2d=True)
        # Use review window to compute start, end.
        start, end = review_window(audio, rate)
        # Divide to calculate clip.
        clip = folder / 'Cover-excerpt.wav'
        # Write on sf.
        sf.write(str(clip), audio[start:end], rate, subtype='PCM_16')
        # Use transcribe on BasicPitchBackend() to compute piece.
        piece = BasicPitchBackend().transcribe(TranscriptionRequest(clip, folder))
        # Reject this input when not piece['notes'].
        if not piece['notes']:
            raise ValueError('所选片段没有可用音符，请人工听审')
        # Snapshot piece['cover_excerpt'] as a dict.
        piece['cover_excerpt'] = dict(candidate_id=row['id'], song_id=row.get('songId', ''),
                                      label=row['label'], start=start/rate, end=end/rate,
                                      review='混音转写 · 乐器归属、音高、节奏及拍点待校对')
        score, midi = folder/'piece.json', folder/'transcription.mid'
        # Write json.
        write_json(score, piece)
        # Export midi.
        export_midi(piece, midi)
        # Create project on project store.
        project_store.create_project(target, source, clip, score, midi, dict(
            recording_sha256=row['id'], input_sha256=sha256(clip),
            start_seconds=start/rate, end_seconds=end/rate))
    return target
