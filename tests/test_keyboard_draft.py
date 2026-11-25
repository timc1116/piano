import xml.etree.ElementTree as ET
import numpy as np
import pytest
import soundfile as sf

from piano_assistant.keyboard_draft import check_audio, draft_grid, generate
from piano_assistant.keyboard_score import notation
from piano_assistant.model import sha256


def test_missing_or_mixed_audio_cannot_create_project(tmp_path):
    cover = tmp_path/'candidate.wav'
    sf.write(str(cover), np.ones(44100)*.3, 44100)
    target = tmp_path/'result.piano'
    row = dict(id=sha256(cover), path=cover, duration=1)
    with pytest.raises(ValueError, match='缺少独立键盘'):
        generate(row, {}, target)
    with pytest.raises(ValueError, match='Cover 本身'):
        generate(row, dict(audio=cover), target)
    assert not target.exists()


def test_invalid_stem_audio(tmp_path):
    mix, stem = tmp_path/'mix.wav', tmp_path/'stem.wav'
    sf.write(str(mix), np.ones(8000)*.1, 8000)
    sf.write(str(stem), np.zeros(8000), 8000)
    with pytest.raises(ValueError, match='静音'):
        check_audio(mix,stem,1)
    with pytest.raises(ValueError, match='全长'):
        check_audio(mix,stem,2)


def test_ties_and_empty_lower_voice_anchor_pedal_changes(tmp_path):
    grid, _ = draft_grid({})
    ns = [dict(id=str(i), pitch=48+i, start=i*.125, end=1+i*.125, velocity=70)
          for i in range(4)]
    piece = dict(piece_id='test', version_id='original', notes=ns,
                 keyboard_draft=dict(label='Test', grid=grid, grid_source='测试拍点'),
                 annotations=dict(notes=[dict(note_id=n['id'],hand=dict(value='left')) for n in ns]),
                 pedals=[dict(time=.625,value=127),dict(time=1.625,value=0)])
    xml = tmp_path/'review.musicxml'
    notation(piece,xml)
    root = ET.parse(xml)
    pos = 0
    starts = set()
    for note in root.findall("part/measure/note[voice='8']"):
        starts.add(pos)
        pos += int(note.findtext('duration'))
    assert {1200,3120} <= starts
    assert root.findall("part/measure/note[voice='8']/tie")
