import copy
from pathlib import Path

import mido
import pytest

from piano_assistant import project_store as store
from piano_assistant.playback import excerpt, write_audition_midi
from tests.test_project_store import inputs, project


def test_excerpt_carries_pedal_retriggers_boundary_and_forces_piano(project, tmp_path):
    piece = store.read_version(project)
    piece['notes'][0]['program'] = 42
    original = copy.deepcopy(piece)
    clip = excerpt(piece, .75, 1.75)
    assert piece == original
    assert [(n['start'], n['end'], n['program']) for n in clip['notes']] == [(0, .25, 0), (.5, 1, 0)]
    assert clip['pedals'] == [dict(time=0., track=0, value=127)]
    path = tmp_path/'listen.mid'
    write_audition_midi(piece, .75, 1.75, path)
    store._verify_midi(clip, path)
    assert {message.program for t in mido.MidiFile(path).tracks for message in t if message.type == 'program_change'} == {0}


def test_trailing_silence_and_empty_excerpt_keep_duration(project, tmp_path):
    piece = store.read_version(project)
    for start, end in [(0, 4), (3, 4)]:
        path = tmp_path/('%s.mid' % start)
        write_audition_midi(piece, start, end, path)
        assert mido.MidiFile(path).length == pytest.approx(end-start, abs=.001)


@pytest.mark.parametrize('start,end', [(-1, 1), (2, 1), (0, 9), (float('nan'), 2), (0, float('inf')), (True, 2)])
def test_invalid_range_refused_before_output(project, tmp_path, start, end):
    path = tmp_path/'never.mid'
    with pytest.raises(ValueError):
        write_audition_midi(store.read_version(project), start, end, path)
    assert not path.exists()


def test_subtick_boundary_is_not_silently_dropped(project):
    with pytest.raises(ValueError, match='tick'):
        excerpt(store.read_version(project), .999999, 2.)


def test_excerpt_preserves_separate_tracks_after_cropping(project, tmp_path):
    piece = store.read_version(project)
    piece['notes'][1]['track'] = 7
    value = write_audition_midi(piece, 1.1, 2.1, tmp_path/'track.mid')
    assert value['notes'][0]['track'] == 0
    assert value['notes'][0]['pitch'] == 64
