from copy import deepcopy

import pytest

from piano_assistant.hesitation import (
    hesitation_plan, hesitation_proposals, uniform_ensemble_timing_proposals,
    uniform_timing_proposals)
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


def test_uniform_mode_moves_ordinary_sustained_note_to_eighth_node(tmp_path):
    piece = piece_with_starts(tmp_path, [0, .5, 1.23, 2, 2.5, 3])
    piece['notes'][2]['end'] = 1.63
    result = uniform_timing_proposals(piece)
    row = next(row for row in result['proposals'] if row['melody_note_id'] == 'n2')
    assert row['resolution'] == 'eighth'
    assert row['start_after'] == pytest.approx(1.0)


def test_uniform_mode_keeps_short_fast_note_on_sixteenth_node(tmp_path):
    piece = piece_with_starts(tmp_path, [0, .5, 1.25, 1.5, 2, 2.5])
    result = uniform_timing_proposals(piece)
    assert not any(row['melody_note_id'] == 'n2' for row in result['proposals'])


def test_uniform_mode_requires_one_constant_tempo(tmp_path):
    piece = piece_with_starts(tmp_path, [0, .5, 1.12, 1.5, 2, 2.5])
    piece['time_grid']['tempo_map'].append(dict(beat=2, bpm=58))
    assert uniform_timing_proposals(piece)['status'] == 'needs_one_uniform_tempo'


def test_uniform_mode_does_not_collapse_successive_notes_to_one_node(tmp_path):
    piece = piece_with_starts(tmp_path, [0, .5, 1.26, 1.74, 2.5, 3])
    piece['notes'][2]['end'] = 1.66
    piece['notes'][3]['end'] = 2.14
    rows = {row['melody_note_id']: row for row in
            uniform_timing_proposals(piece)['proposals']}
    assert rows['n2']['beat_after'] < rows['n3']['beat_after']


def test_ensemble_mode_places_spread_chord_on_one_exact_node(tmp_path):
    piece = piece_with_starts(tmp_path, [0, .5, 1.12, 1.18, 2, 2.5])
    piece['annotations']['notes'][3]['role'] = {
        'value': None, 'status': 'unknown'}
    result = uniform_ensemble_timing_proposals(piece)
    row = next(row for row in result['proposals'] if {'n2', 'n3'} <= set(row['note_ids']))
    assert row['updates']['n2']['start'] == pytest.approx(1.0)
    assert row['updates']['n3']['start'] == pytest.approx(1.0)


def test_ensemble_mode_moves_unlabelled_accompaniment_clusters(tmp_path):
    piece = piece_with_starts(tmp_path, [0, .5, 1.12, 1.18, 1.83, 1.87])
    piece['notes'][4]['end'] = 2.23
    piece['notes'][5]['end'] = 2.27
    for index in (3, 4, 5):
        piece['annotations']['notes'][index]['role'] = {
            'value': None, 'status': 'unknown'}
    rows = uniform_ensemble_timing_proposals(piece)['proposals']
    accompaniment = next(row for row in rows if {'n4', 'n5'} <= set(row['note_ids']))
    assert accompaniment['updates']['n4']['start'] == pytest.approx(2.0)
    assert accompaniment['updates']['n5']['start'] == pytest.approx(2.0)


def test_short_accompaniment_does_not_move_to_sixteenth_offbeat(tmp_path):
    piece = piece_with_starts(tmp_path, [0, .5, 1.08, 1.63, 2, 2.5])
    piece['annotations']['notes'][3]['role'] = {
        'value': None, 'status': 'unknown'}
    rows = uniform_ensemble_timing_proposals(piece)['proposals']
    row = next(row for row in rows if 'n3' in row['note_ids'])
    assert row['resolution'] == 'eighth'
    assert row['updates']['n3']['start'] == pytest.approx(1.5)


def test_accompaniment_offbeat_is_returned_to_confirmed_eighth_pulse(tmp_path):
    piece = piece_with_starts(tmp_path, [0, .5, 1.08, 1.68, 2.2, 2.7])
    piece['annotations']['notes'][3]['role'] = {
        'value': None, 'status': 'unknown'}
    rows = uniform_ensemble_timing_proposals(piece)['proposals']
    row = next(row for row in rows if 'n3' in row['note_ids'])
    assert row['resolution'] == 'eighth'
    assert row['updates']['n3']['start'] == pytest.approx(1.5)


def test_repeated_melody_hesitation_is_kept_and_release_is_rebalanced(tmp_path):
    piece = piece_with_starts(tmp_path, [0, .5, .92, 1.69, 2.2, 2.7])
    piece['notes'][2]['pitch'] = piece['notes'][3]['pitch'] = 67
    piece['notes'][2]['end'] = 1.5
    piece['notes'][3]['end'] = 2.09
    rows = uniform_ensemble_timing_proposals(piece)['proposals']
    updates = {ident: values for row in rows
               for ident, values in row['updates'].items()}
    assert updates['n3']['start'] == pytest.approx(1.5)
    assert updates['n2']['end'] == pytest.approx(1.495)


def test_local_pulse_relock_freezes_melody_and_moves_only_accompaniment(tmp_path):
    piece = piece_with_starts(tmp_path, [0, .42, 1.01, 1.39, 2.02, 2.43])
    for index in (1, 2, 3, 4):
        piece['annotations']['notes'][index]['role'] = {
            'value': None, 'status': 'unknown'}
    rows = uniform_ensemble_timing_proposals(
        piece, pulse_relock_ranges=[(.4, 2.5)],
        melody_freeze_ranges=[(.4, 2.5)])['proposals']
    assert not any(row['melody_note_id'] is not None and
                   .4 <= row['start_before'] < 2.5 for row in rows)
    accompaniment = [row for row in rows if row['melody_note_id'] is None]
    assert accompaniment
    starts = [row['start_after'] for row in accompaniment]
    intervals = [right-left for left, right in zip(starts, starts[1:])]
    assert intervals and max(intervals)-min(intervals) < .01
