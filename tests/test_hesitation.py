from copy import deepcopy

import pytest

from piano_assistant.hesitation import hesitation_plan, hesitation_proposals
from piano_assistant.model import new_piece


def piece_with_starts(tmp_path, starts):
    audio = tmp_path/'source.wav'
    audio.write_bytes(b'test')
    piece = new_piece(audio, {'name': 'hesitation fixture'}, 8)
    piece['notes'] = [dict(id='n%d' % index, pitch=60+index, start=start,
        end=start+.2, velocity=80, track=0, program=0, origin='audio_transcription')
        for index, start in enumerate(starts)]
    piece['time_grid'] = dict(version='1', status='user_confirmed', origin_seconds=0,
        tempo_map=[dict(beat=0, bpm=60)],
        meter_map=[dict(bar=1, numerator=6, denominator=8)], pickup_quarters=0)
    piece['annotations'] = dict(version='1', notes=[dict(note_id='n%d' % index,
        role=dict(value='melody', status='user_confirmed'),
        hand=dict(value=None, status='unknown'), locked=False)
        for index in range(len(starts))])
    return piece


def test_isolated_late_then_catch_up_is_moved_to_6_8_subdivision(tmp_path):
    piece = piece_with_starts(tmp_path, [0, .5, 1.12, 1.5, 2, 2.5])
    before = deepcopy(piece)
    result = hesitation_proposals(piece)
    assert piece == before
    proposal, = result['proposals']
    assert proposal['melody_note_id'] == 'n2' and proposal['direction'] == 'late'
    assert proposal['start_after'] == pytest.approx(1.0)
    plan = hesitation_plan(piece, result['proposals'])
    operation, = plan['operations']
    assert operation['note_id'] == 'n2'
    assert operation['set']['start'] == pytest.approx(1.0)
    assert operation['set']['end']-operation['set']['start'] == pytest.approx(.2)


def test_grid_aligned_unequal_rhythm_and_broad_tempo_change_are_not_repaired(tmp_path):
    unequal = piece_with_starts(tmp_path, [0, .5, 1.25, 1.5, 2, 2.5])
    assert hesitation_proposals(unequal)['proposals'] == []
    changed = piece_with_starts(tmp_path, [0, .5, 1, 2, 3, 4])
    changed['time_grid']['tempo_map'] = [dict(beat=0, bpm=60), dict(beat=1, bpm=30)]
    assert hesitation_proposals(changed)['proposals'] == []


def test_missing_confirmation_or_lock_abstains(tmp_path):
    piece = piece_with_starts(tmp_path, [0, .5, 1.12, 1.5, 2, 2.5])
    piece['annotations']['notes'][2]['locked'] = True
    assert hesitation_proposals(piece)['proposals'] == []
    piece['annotations']['notes'] = []
    assert hesitation_proposals(piece)['status'] == 'insufficient_confirmed_melody'
