from hashlib import sha256

import numpy as np
import pytest
import soundfile as sf

from piano_assistant import cover_excerpt
from piano_assistant.backends.basic_pitch import BasicPitchBackend
from piano_assistant.model import new_piece
from piano_assistant.workspace_model import WorkspaceModel


def test_excerpt_is_bound_to_selected_audio_and_not_source_notes(tmp_path, monkeypatch):
    rate = 8000
    audio = np.zeros(27 * rate, dtype='float32')
    audio[5 * rate:] = .3 * np.sin(2 * np.pi * 440 * np.arange(22 * rate) / rate)
    wav = tmp_path / 'selected.wav'
    sf.write(str(wav), audio, rate, subtype='PCM_16')
    original = wav.read_bytes()
    ident = sha256(original).hexdigest()
    row = dict(id=ident, songId='song-B', label='B', path=str(wav))

    def transcribe(self, request):
        segment, sample_rate = sf.read(str(request.source))
        assert sample_rate == rate and len(segment) == 20 * rate
        piece = new_piece(request.source, {'name': 'test'}, 20.)
        piece['notes'].append(dict(id='test-note', pitch=69, start=1., end=2.,
                                   velocity=72, track=0, program=0))
        return piece

    monkeypatch.setattr(BasicPitchBackend, 'transcribe', transcribe)
    output = tmp_path / 'excerpt.piano'
    with pytest.raises(ValueError, match='校验'):
        cover_excerpt.generate(dict(row, id='wrong'), output)
    assert not output.exists()
    cover_excerpt.generate(row, output)
    with pytest.raises(ValueError, match='不存在'):
        cover_excerpt.generate(row, output)
    model = WorkspaceModel(output)
    try:
        assert model.binding['recording_sha256'] == model.piece['cover_excerpt']['candidate_id'] == ident
        assert model.piece['cover_excerpt']['song_id'] == 'song-B'
        assert model.piece['meter']['status'] == 'unknown'
        assert model.binding['end_seconds'] - model.binding['start_seconds'] == 20
        assert model.piece['notes'][0]['id'] == 'test-note'
        assert wav.read_bytes() == original
    finally:
        model.close()
