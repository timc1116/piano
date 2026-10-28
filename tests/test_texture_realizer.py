from copy import deepcopy

import pytest

from piano_assistant.arrangement_rules import validate_texture_plan
from piano_assistant.candidates import apply_candidate, build_request, digest
from piano_assistant.constraints import source_reference
from piano_assistant.midi_io import export_midi
from piano_assistant.model import new_piece
from piano_assistant.project_store import _verify_midi
from piano_assistant.protection import protect
from piano_assistant.texture_realizer import (available_texture_rules, compile_texture,
                                               load_texture_rule, realize_texture)
from piano_assistant.time_grid import confirm_grid


RULE_IDS = (
    'pop_bass_chord', 'pop_bass_chord_ending',
    'pop_block', 'pop_block_ending',
    'pop_slow_broken', 'pop_slow_broken_ending')


@pytest.fixture
def texture_case(tmp_path):
    audio = tmp_path / 'synthetic.wav'
    audio.write_bytes(b'hand-authored fixture; not recorded audio')
    piece = new_piece(audio, {'name': 'P0-B fixture'}, 8)
    source_pitches = ((48, 55, 60), (50, 57, 62))
    piece['notes'] = [
        dict(id=f'a{slot}-{index}', pitch=pitch, start=float(slot * 4), end=float(slot * 4 + 3.5),
             velocity=60, track=0, program=0, origin='audio_transcription')
        for slot, pitches in enumerate(source_pitches) for index, pitch in enumerate(pitches)]
    piece['notes'] += [
        dict(id='m0', pitch=72, start=0., end=.8, velocity=78,
             track=0, program=0, origin='audio_transcription'),
        dict(id='m1', pitch=74, start=7., end=7.8, velocity=78,
             track=0, program=0, origin='audio_transcription')]
    piece['notes'].sort(key=lambda note: (note['start'], note['pitch'], note['id']))
    piece = confirm_grid(piece, dict(version='1', status='user_confirmed', origin_seconds=0,
        tempo_map=[dict(beat=0, bpm=60)],
        meter_map=[dict(bar=1, numerator=4, denominator=4)], pickup_quarters=0))
    piece = protect(piece, dict(version='1', status='user_confirmed', source=source_reference(piece),
        mode='Strict', selection=dict(start=0, end=8), allowed_range=dict(start=0, end=8),
        included_notes=[], locked_note_ids=['m0', 'm1'], locked_ranges=[]))
    request = build_request(piece, 0, 'Synthetic slow-pop texture realization')

    def bound_plan(rule):
        return dict(version='texture_plan_1', request_sha256=request['sha256'],
            source=request['source'], rule_id=rule['id'], rule_sha256=digest(rule),
            grid_sha256=digest(piece['time_grid']), span=dict(start_quarters='0', end_quarters='8'),
            source_note_ids=[f'a{slot}-{index}' for slot in range(2) for index in range(3)],
            anchor_note_ids=['m0', 'm1'],
            role_basis=dict(status='explicit_selection',
                            evidence='Fixture author explicitly selected accompaniment notes'),
            harmony_basis=dict(status='explicit_pitches',
                               evidence='Fixture author supplied two explicit pitch slots'),
            slots=[
                dict(id='slot-1', start_quarters='0', bass_pitch=48, voicing=[55, 60, 64]),
                dict(id='slot-2', start_quarters='4', bass_pitch=50, voicing=[57, 62, 65])])
    return piece, request, bound_plan


def test_exact_bundled_inventory_and_safe_loading():
    assert available_texture_rules() == RULE_IDS
    for rule_id in RULE_IDS:
        assert load_texture_rule(rule_id)['id'] == rule_id
    for bad in ('../pop_block', 'POP_BLOCK', '', None):
        with pytest.raises(ValueError, match='Unknown bundled'):
            load_texture_rule(bad)


@pytest.mark.parametrize('rule_id, count, onsets', [
    ('pop_block', 8, {0., 4.}),
    ('pop_bass_chord', 16, {0., 1., 2., 3., 4., 5., 6., 7.}),
    ('pop_slow_broken', 8, {0., 1., 2., 3., 4., 5., 6., 7.})])
def test_three_textures_have_distinct_realized_attack_organization(texture_case, rule_id, count, onsets):
    piece, request, make_plan = texture_case
    rule = load_texture_rule(rule_id)
    proposal, audit = realize_texture(piece, request, rule, make_plan(rule))
    assert len(proposal['events']) == count
    assert {event['start'] for event in proposal['events']} == onsets
    assert audit['target_event_count'] == count
    assert len(audit['event_provenance']) == count
    assert len({row['event_id'] for row in audit['event_provenance']}) == count
    assert all(set(row) == {'event_id', 'rule_id', 'rule_sha256', 'slot_id', 'slot_index',
                            'layer', 'layer_index', 'rule_event_index', 'pitch_position',
                            'pitch_source', 'pitch_index'}
               for row in audit['event_provenance'])


@pytest.mark.parametrize('base, ending, omitted', [
    ('pop_block', 'pop_block_ending', 3),
    ('pop_bass_chord', 'pop_bass_chord_ending', 3),
    ('pop_slow_broken', 'pop_slow_broken_ending', 1)])
def test_ending_variant_omits_only_last_inner_attack_group(texture_case, base, ending, omitted):
    piece, request, make_plan = texture_case
    rules = [load_texture_rule(name) for name in (base, ending)]
    proposals = [realize_texture(piece, request, rule, make_plan(rule))[0] for rule in rules]
    before, after = proposals
    assert len(before['events']) - len(after['events']) == omitted
    removed = {event['id'] for event in before['events']} - {event['id'] for event in after['events']}
    rows = [event for event in before['events'] if event['id'] in removed]
    assert rows and all(event['start'] >= 4 for event in rows)
    assert all('-inner-' in event['id'] for event in rows)
    assert {(event['pitch'], event['start'], event['end']) for event in after['events']} <= {
        (event['pitch'], event['start'], event['end']) for event in before['events']}


@pytest.mark.parametrize('rule_id', RULE_IDS)
def test_compile_permission_budget_and_midi_roundtrip_without_mutation(texture_case, rule_id, tmp_path):
    piece, request, make_plan = texture_case
    rule = load_texture_rule(rule_id)
    texture_plan = make_plan(rule)
    before = deepcopy((piece, request, rule, texture_plan))
    candidate, audit = compile_texture(piece, request, rule, texture_plan)
    realized = apply_candidate(piece, candidate)
    destination = tmp_path / (rule_id + '.mid')
    export_midi(realized, destination)
    _verify_midi(realized, destination)
    assert audit['phrase']['operation_count'] == len(texture_plan['source_note_ids']) + audit['realization']['target_event_count']
    assert audit['phrase']['anchors_unchanged'] and audit['phrase']['unselected_notes_unchanged']
    assert (piece, request, rule, texture_plan) == before


def test_confirmed_segmented_tempo_controls_seconds(texture_case):
    piece, _, make_plan = texture_case
    piece['time_grid']['tempo_map'].append(dict(beat=4, bpm=120))
    piece['notes'] = [dict(note, end=min(note['end'], 6.)) for note in piece['notes']]
    next(note for note in piece['notes'] if note['id'] == 'm1').update(start=5., end=5.8)
    piece['duration_seconds'] = 8
    piece['protection']['selection']['end'] = 8
    piece['protection']['allowed_range']['end'] = 8
    request = build_request(piece, 0, 'Segmented confirmed tempo fixture')
    rule = load_texture_rule('pop_slow_broken')
    plan = make_plan(rule)
    plan.update(request_sha256=request['sha256'], source=request['source'],
                rule_sha256=digest(rule), grid_sha256=digest(piece['time_grid']))
    validate_texture_plan(piece, request, rule, plan)
    proposal, _ = realize_texture(piece, request, rule, plan)
    assert proposal['span'] == {'start': 0., 'end': 6.}
    assert max(event['end'] for event in proposal['events']) < 6.
    candidate, audit = compile_texture(piece, request, rule, plan)
    assert audit['phrase']['target_events_exact']
    assert apply_candidate(piece, candidate)['notes']


def test_final_compiler_rejects_collision_with_unselected_anchor(texture_case):
    piece, request, make_plan = texture_case
    anchor = next(note for note in piece['notes'] if note['id'] == 'm0')
    anchor.update(pitch=55, start=0., end=.8)
    request = build_request(piece, 0, 'Collision fixture')
    rule = load_texture_rule('pop_block')
    plan = make_plan(rule)
    plan.update(request_sha256=request['sha256'], source=request['source'], rule_sha256=digest(rule))
    with pytest.raises(ValueError, match='Overlapping same-pitch'):
        compile_texture(piece, request, rule, plan)
