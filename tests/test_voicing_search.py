from copy import deepcopy

import pytest

from piano_assistant.candidates import apply_candidate, build_request, digest
from piano_assistant.constraints import source_reference
from piano_assistant.midi_io import export_midi
from piano_assistant.model import new_piece
from piano_assistant.project_store import _verify_midi
from piano_assistant.protection import protect
from piano_assistant.texture_realizer import compile_texture, load_texture_rule
from piano_assistant.time_grid import confirm_grid
from piano_assistant.voicing_search import (apply_voicing_search, enumerate_voicings,
                                             search_voicing_path, validate_config,
                                             validate_slots)


def slot(ident='c', root=0, chord=(0, 4, 7, 11), guides=(4, 11), bass=36, melody=(76,)):
    return dict(id=ident, root_pitch_class=root, chord_pitch_classes=list(chord),
                guide_pitch_classes=list(guides), bass_pitch=bass,
                melody_pitches=list(melody))


def test_enumerates_all_families_and_rootless_uses_explicit_bass_support():
    candidates = enumerate_voicings(slot())
    assert {row['family'] for row in candidates} == {'shell', 'open', 'rootless'}
    assert all(0 not in row['pitch_classes'] for row in candidates if row['family'] == 'rootless')
    assert all([source['pitch'] for source in row['pitch_sources']] == row['pitches']
               and all(source['pitch'] % 12 == source['pitch_class']
                       for source in row['pitch_sources']) for row in candidates)
    unsupported = slot(bass=38)
    assert 'rootless' not in {row['family'] for row in enumerate_voicings(unsupported)}


def test_melody_clearance_is_hard_and_near_clearance_is_a_visible_soft_cost():
    candidates = enumerate_voicings(slot(melody=(64,)), dict(pitch_range=[48, 72]))
    assert candidates
    assert all(max(row['pitches']) <= 62 for row in candidates)
    assert any(row['local_costs']['melody_clearance'] > 0 for row in candidates)
    assert all('melody_clearance' in row['local_costs'] for row in candidates)


def test_path_is_deterministic_and_reports_component_totals():
    slots = [slot('c'), slot('f', 5, (0, 5, 9), (0, 9), 41, (74,)),
             slot('g', 7, (2, 7, 11), (2, 11), 43, (76,))]
    before = deepcopy(slots)
    first = search_voicing_path(slots)
    second = search_voicing_path(slots)
    assert first == second and slots == before
    assert first['status'] == 'selected'
    assert [row['slot_id'] for row in first['slots']] == ['c', 'f', 'g']
    assert set(first['costs']['components']['local']) == {
        'range', 'span', 'spacing', 'melody_clearance', 'family'}
    assert set(first['costs']['components']['transition']) == {
        'motion', 'leap', 'entry', 'exit'}
    subtotal = sum(first['costs']['components']['local'].values())
    subtotal += sum(first['costs']['components']['transition'].values())
    assert first['costs']['total'] == subtotal
    selected_motion = sum(row['costs']['motion'] for row in first['transitions'])
    distant = [max(enumerate_voicings(value), key=lambda row: tuple(row['pitches']))
               for value in slots]
    distant_motion = sum(
        sum(abs(left - right) for left, right in zip(a['pitches'], b['pitches']))
        for a, b in zip(distant, distant[1:]))
    assert selected_motion < distant_motion


def test_voice_entry_and_exit_are_explicit_one_to_one_and_keep_identity():
    slots = [slot('thin', chord=(0, 4, 7), guides=(4,), melody=(72,)),
             slot('thick', chord=(0, 4, 7, 11), guides=(4, 11), melody=(76,)),
             slot('thin2', chord=(0, 4, 7), guides=(4,), melody=(72,))]
    result = search_voicing_path(slots, dict(family_costs={'shell': 0, 'open': 20, 'rootless': 20}))
    assert result['status'] == 'selected'
    for transition in result['transitions']:
        assert len({row['from_index'] for row in transition['matches']}) == len(transition['matches'])
        assert len({row['to_index'] for row in transition['matches']}) == len(transition['matches'])
        assert set(transition['entries']).isdisjoint({row['to_index'] for row in transition['matches']})
        assert set(transition['exits']).isdisjoint({row['from_index'] for row in transition['matches']})
    assert all(len(row['voice_ids']) == len(row['pitches']) for row in result['slots'])


def test_range_span_leap_and_spacing_hints_are_not_hidden():
    slots = [slot('a', melody=()), slot('b', root=1, chord=(1, 5, 8, 11), guides=(5, 11), bass=37, melody=())]
    result = search_voicing_path(slots, dict(
        preferred_range=[60, 64], preferred_span=5, max_span=24,
        max_adjacent_gap=4, preferred_leap=1))
    assert result['status'] == 'selected'
    assert result['costs']['components']['local']['range'] > 0
    assert (result['costs']['components']['local']['span'] > 0
            or result['costs']['components']['local']['spacing'] > 0)
    assert result['costs']['components']['transition']['leap'] >= 0
    assert any(row['warnings'] for row in result['slots'])


def test_unavailable_is_honest_when_melody_leaves_no_register():
    result = search_voicing_path([slot(melody=(44,))], dict(pitch_range=[43, 76]))
    assert result['status'] == 'unavailable'
    assert result['unavailable_slot_ids'] == ['c']
    assert result['costs'] is None


def test_selected_path_binds_to_p0_plan_and_compiles_to_midi(tmp_path):
    audio = tmp_path / 'synthetic.wav'
    audio.write_bytes(b'P1-A synthetic fixture, not recorded audio')
    piece = new_piece(audio, {'name': 'P1-A fixture'}, 8)
    piece['notes'] = [
        dict(id=f'a{i}', pitch=48 + i, start=0., end=7.5, velocity=60,
             track=0, program=0, origin='audio_transcription') for i in range(4)]
    piece['notes'] += [
        dict(id='m0', pitch=76, start=0., end=1., velocity=78,
             track=0, program=0, origin='audio_transcription'),
        dict(id='m1', pitch=74, start=4., end=5., velocity=78,
             track=0, program=0, origin='audio_transcription')]
    piece = confirm_grid(piece, dict(version='1', status='user_confirmed', origin_seconds=0,
        tempo_map=[dict(beat=0, bpm=60)],
        meter_map=[dict(bar=1, numerator=4, denominator=4)], pickup_quarters=0))
    piece = protect(piece, dict(version='1', status='user_confirmed',
        source=source_reference(piece), mode='Strict', selection=dict(start=0, end=8),
        allowed_range=dict(start=0, end=8), included_notes=[],
        locked_note_ids=['m0', 'm1'], locked_ranges=[]))
    request = build_request(piece, 0, 'Synthetic fixed-harmony voicing path')
    rule = load_texture_rule('pop_block')
    texture_plan = dict(version='texture_plan_1', request_sha256=request['sha256'],
        source=request['source'], rule_id=rule['id'], rule_sha256=digest(rule),
        grid_sha256=digest(piece['time_grid']),
        span=dict(start_quarters='0', end_quarters='8'),
        source_note_ids=[f'a{i}' for i in range(4)], anchor_note_ids=['m0', 'm1'],
        role_basis=dict(status='explicit_selection', evidence='Fixture accompaniment selection'),
        harmony_basis=dict(status='explicit_pitches', evidence='Fixture fixed harmony'),
        slots=[dict(id='c', start_quarters='0', bass_pitch=36, voicing=[52, 55, 59]),
               dict(id='f', start_quarters='4', bass_pitch=41, voicing=[53, 57, 60])])
    voicing_slots = [slot('c'), slot('f', 5, (0, 5, 9), (0, 9), 41, (74,))]
    before = deepcopy((piece, request, rule, texture_plan, voicing_slots))
    bound, path = apply_voicing_search(piece, request, rule, texture_plan, voicing_slots)
    assert [value['voicing'] for value in bound['slots']] == [
        value['pitches'] for value in path['slots']]
    candidate, audit = compile_texture(piece, request, rule, bound)
    realized = apply_candidate(piece, candidate)
    destination = tmp_path / 'p1-a.mid'
    export_midi(realized, destination)
    _verify_midi(realized, destination)
    assert audit['phrase']['anchors_unchanged'] and audit['phrase']['target_events_exact']
    assert (piece, request, rule, texture_plan, voicing_slots) == before
    for field, value in [('id', 'different-slot'), ('bass_pitch', 40)]:
        mismatch = deepcopy(voicing_slots)
        mismatch[1][field] = value
        with pytest.raises(ValueError, match='identity or bass mismatch'):
            apply_voicing_search(piece, request, rule, texture_plan, mismatch)


@pytest.mark.parametrize('change', ['extra', 'root', 'chord', 'guide', 'bass', 'melody'])
def test_invalid_slot_contract(change):
    value = slot()
    if change == 'extra': value['permission'] = True
    elif change == 'root': value['root_pitch_class'] = 12
    elif change == 'chord': value['chord_pitch_classes'] = [0, 4, 4]
    elif change == 'guide': value['guide_pitch_classes'] = [0, 4]
    elif change == 'bass': value['bass_pitch'] = True
    elif change == 'melody': value['melody_pitches'] = [76, 75]
    before = deepcopy(value)
    with pytest.raises(ValueError): validate_slots([value])
    assert value == before


@pytest.mark.parametrize('config', [
    {'unknown': 1}, {'pitch_range': [70, 40]}, {'preferred_range': [40, 80]},
    {'preferred_span': 25}, {'preferred_melody_clearance': 1},
    {'family_costs': {'shell': 0}}, {'entry_cost': True},
    {'max_candidates_per_family': 0}])
def test_invalid_config(config):
    with pytest.raises(ValueError): validate_config(config)
