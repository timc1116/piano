from copy import deepcopy
from fractions import Fraction
import json

import pytest

from piano_assistant.arrangement_rules import (parse_rule, parse_texture_plan, quarters,
                                               validate_rule, validate_texture_plan)
from piano_assistant.candidates import build_request, digest
from piano_assistant.constraints import source_reference
from piano_assistant.model import new_piece
from piano_assistant.protection import protect
from piano_assistant.time_grid import confirm_grid


@pytest.fixture
def rule():
    return dict(version='texture_rule_1', id='test_slow_pattern',
        provenance=dict(kind='project_authored', reference='Synthetic test fixture',
                        license='project_policy_pending'),
        requires=dict(time_basis='confirmed_beats', editable_role='accompaniment'),
        harmony_policy='preserve_explicit_pitches', cycle_quarters='4',
        layers=[dict(role='bass', events=[dict(onset_quarters='0', duration_quarters='2',
                                              pitch_indices=[0], velocity=60)]),
                dict(role='inner', events=[dict(onset_quarters=str(i), duration_quarters='1/2',
                                               pitch_indices=[i-1], velocity=64) for i in (1, 2, 3)])],
        ending='omit_last_inner_attack', on_unmet_requirements='unavailable')


@pytest.fixture
def bound(tmp_path, rule):
    audio = tmp_path/'fixture.wav'
    audio.write_bytes(b'synthetic, not real audio')
    piece = new_piece(audio, {'name': 'fixture'}, 8)
    piece['notes'] = [dict(id=ident, pitch=pitch, start=0., end=8., velocity=70,
                           track=0, program=0, origin='audio_transcription')
                      for ident, pitch in [('a', 48), ('m', 72)]]
    piece = confirm_grid(piece, dict(version='1', status='user_confirmed', origin_seconds=0,
        tempo_map=[dict(beat=0, bpm=60)], meter_map=[dict(bar=1, numerator=4, denominator=4)],
        pickup_quarters=0))
    piece = protect(piece, dict(version='1', status='user_confirmed', source=source_reference(piece),
        mode='Strict', selection=dict(start=0, end=8), allowed_range=dict(start=0, end=8),
        included_notes=[], locked_note_ids=['m'], locked_ranges=[]))
    request = build_request(piece, 0, 'Synthetic slow pop texture fixture')
    plan = dict(version='texture_plan_1', request_sha256=request['sha256'], source=request['source'],
        rule_id=rule['id'], rule_sha256=digest(rule), grid_sha256=digest(piece['time_grid']),
        span=dict(start_quarters='0', end_quarters='8'), source_note_ids=['a'], anchor_note_ids=['m'],
        role_basis=dict(status='explicit_selection', evidence='Test author selected a; no inferred permission'),
        harmony_basis=dict(status='explicit_pitches', evidence='Test author supplied pitches'),
        slots=[dict(id=f's{i}', start_quarters=str(i*4), bass_pitch=48, voicing=[55, 60, 64])
               for i in range(2)])
    return piece, request, plan


@pytest.mark.parametrize('value', ['0', '1', '1/2', '4/4', '1/960', '256'])
def test_rational(value):
    assert quarters(value) == Fraction(value)


@pytest.mark.parametrize('value', [True, 1, .5, None, [], {}, '-1', '1.5', '1e2', '1/0',
                                 '1/961', '01', ' 1', '1 ', '1//2', '257', '9'*1000,
                                 '__import__("os")', 'NaN', '١'])
def test_invalid_rational(value):
    with pytest.raises(ValueError): quarters(value)


def test_zero_duration():
    with pytest.raises(ValueError): quarters('0', positive=True)


def test_roundtrip_independent_copies(rule, bound):
    piece, request, plan = bound
    before = deepcopy((piece, request, rule, plan))
    assert parse_rule(json.dumps(rule)) == rule
    assert parse_texture_plan(json.dumps(plan), piece, request, rule) == plan
    checked = validate_texture_plan(piece, request, rule, plan)
    checked['slots'][0]['voicing'][0] = 99
    checked_rule = validate_rule(rule)
    checked_rule['layers'][0]['events'][0]['velocity'] = 99
    assert (piece, request, rule, plan) == before


@pytest.mark.parametrize('bad', ['unknown', 'version', 'id', 'provenance', 'license', 'requires',
    'harmony', 'fallback', 'ending', 'cycle', 'empty', 'duplicate_role', 'role', 'order',
    'overrun', 'duration', 'indices', 'duplicate_index', 'bass_index', 'velocity', 'event_extra'])
def test_rule_rejects(rule, bad):
    event = rule['layers'][1]['events'][0]
    if bad == 'unknown': rule['allow_unlock'] = True
    elif bad == 'version': rule['version'] = 'arrangement_rule_proposal_1'
    elif bad == 'id': rule['id'] = '../escape'
    elif bad == 'provenance': rule['provenance']['kind'] = 'copied_gpl'
    elif bad == 'license': rule['provenance']['license'] = ''
    elif bad == 'requires': rule['requires']['time_basis'] = 'guessed'
    elif bad == 'harmony': rule['harmony_policy'] = 'tritone_substitute'
    elif bad == 'fallback': rule['on_unmet_requirements'] = 'guess_c_major'
    elif bad == 'ending': rule['ending'] = []
    elif bad == 'cycle': rule['cycle_quarters'] = '17'
    elif bad == 'empty': rule['layers'] = []
    elif bad == 'duplicate_role': rule['layers'][1]['role'] = 'bass'
    elif bad == 'role': rule['layers'][1]['role'] = {}
    elif bad == 'order': rule['layers'][1]['events'][1]['onset_quarters'] = '1'
    elif bad == 'overrun': event['duration_quarters'] = '4'
    elif bad == 'duration': event['duration_quarters'] = '0'
    elif bad == 'indices': event['pitch_indices'] = [True]
    elif bad == 'duplicate_index': event['pitch_indices'] = [0, 0]
    elif bad == 'bass_index': rule['layers'][0]['events'][0]['pitch_indices'] = [1]
    elif bad == 'velocity': event['velocity'] = True
    elif bad == 'event_extra': event['program'] = 1
    before = deepcopy(rule)
    with pytest.raises(ValueError): validate_rule(rule)
    assert rule == before


@pytest.mark.parametrize('bad', ['extra', 'version', 'request', 'source', 'rule_id', 'rule_hash',
    'grid_hash', 'span', 'range', 'ids', 'duplicate', 'locked', 'anchor', 'empty_anchor',
    'role', 'harmony', 'evidence', 'gap', 'slot_id', 'slot_missing', 'pitch', 'voicing_order',
    'voicing_index', 'voicing_bool'])
def test_plan_rejects(rule, bound, bad):
    piece, request, plan = bound
    if bad == 'extra': plan['unlock'] = ['m']
    elif bad == 'version': plan['version'] = 'future'
    elif bad == 'request': plan['request_sha256'] = '0'*64
    elif bad == 'source': plan['source'] = {}
    elif bad == 'rule_id': plan['rule_id'] = 'unknown'
    elif bad == 'rule_hash': plan['rule_sha256'] = '0'*64
    elif bad == 'grid_hash': plan['grid_sha256'] = '0'*64
    elif bad == 'span': plan['span']['end_quarters'] = '0'
    elif bad == 'range': plan['span']['end_quarters'] = '9'
    elif bad == 'ids': plan['source_note_ids'] = ['unknown']
    elif bad == 'duplicate': plan['source_note_ids'] = ['a', 'a']
    elif bad == 'locked': plan.update(source_note_ids=['m'], anchor_note_ids=['a'])
    elif bad == 'anchor': plan['anchor_note_ids'] = ['a']
    elif bad == 'empty_anchor': plan['anchor_note_ids'] = []
    elif bad == 'role': plan['role_basis']['status'] = 'user_confirmed'
    elif bad == 'harmony': plan['harmony_basis']['status'] = 'unknown'
    elif bad == 'evidence': plan['role_basis']['evidence'] = ''
    elif bad == 'gap': plan['slots'][1]['start_quarters'] = '5'
    elif bad == 'slot_id': plan['slots'][1]['id'] = 's0'
    elif bad == 'slot_missing': plan['slots'].pop()
    elif bad == 'pitch': plan['slots'][0]['bass_pitch'] = 128
    elif bad == 'voicing_order': plan['slots'][0]['voicing'] = [60, 55, 64]
    elif bad == 'voicing_index': plan['slots'][0]['voicing'] = [60]
    elif bad == 'voicing_bool': plan['slots'][0]['voicing'] = [False, 60, 64]
    before = deepcopy((piece, request, rule, plan))
    with pytest.raises(ValueError): validate_texture_plan(piece, request, rule, plan)
    assert (piece, request, rule, plan) == before


def test_missing_grid_no_inference(rule, bound):
    piece, _, plan = bound
    del piece['time_grid']
    request = build_request(piece, 0, 'No grid')
    plan.update(request_sha256=request['sha256'], source=request['source'])
    with pytest.raises(ValueError, match='time_grid'): validate_texture_plan(piece, request, rule, plan)


def test_locked_range(rule, bound):
    piece, _, plan = bound
    piece['protection']['locked_ranges'] = [dict(start=3, end=4)]
    request = build_request(piece, 0, 'Locked interval')
    plan.update(request_sha256=request['sha256'], source=request['source'])
    with pytest.raises(ValueError, match='locked fragment'): validate_texture_plan(piece, request, rule, plan)


def test_budget_counts_all_notes_not_just_attacks(rule, bound):
    piece, request, plan = bound
    rule['layers'][1]['events'] = [dict(onset_quarters=f'{i}/8', duration_quarters='1/8',
        pitch_indices=[0, 1, 2], velocity=60) for i in range(32)]
    plan['rule_sha256'] = digest(rule)
    with pytest.raises(ValueError, match='128 operations'): validate_texture_plan(piece, request, rule, plan)


def test_duplicate_json_and_size(rule, bound):
    piece, request, plan = bound
    for text in ['{"version":"a","version":"b"}', '{"x":NaN}', ' '*64001]:
        with pytest.raises(ValueError): parse_rule(text)
        with pytest.raises(ValueError): parse_texture_plan(text, piece, request, rule)


def test_changed_rule_invalidates_binding(rule, bound):
    piece, request, plan = bound
    rule['layers'][0]['events'][0]['velocity'] -= 1
    with pytest.raises(ValueError, match='binding'): validate_texture_plan(piece, request, rule, plan)


def test_tempo_change_uses_confirmed_grid(rule, bound):
    piece, _, plan = bound
    piece['time_grid']['tempo_map'].append(dict(beat=4, bpm=120))
    piece['notes'][0]['end'] = 6.
    request = build_request(piece, 0, 'Confirmed tempo change')
    plan.update(request_sha256=request['sha256'], source=request['source'], grid_sha256=digest(piece['time_grid']))
    assert validate_texture_plan(piece, request, rule, plan) == plan


@pytest.mark.parametrize('kind', ['range', 'preserve', 'annotation'])
def test_existing_constraints_are_not_permissions(rule, bound, kind):
    from piano_assistant.annotations import empty_annotation
    piece, _, plan = bound
    if kind == 'annotation':
        entry = empty_annotation('a')
        entry['locked'] = True
        piece['annotations'] = dict(version='1', notes=[entry])
    else:
        piece['constraints'] = dict(version='1', status='user_confirmed', source=source_reference(piece),
            preserve_roles=['melody'] if kind == 'preserve' else [],
            protected_notes=[dict(note_id='m', role='melody')] if kind == 'preserve' else [],
            editable_range=dict(start=0, end=4) if kind == 'range' else None)
    request = build_request(piece, 0, 'Saved constraints')
    plan.update(request_sha256=request['sha256'], source=request['source'])
    with pytest.raises(ValueError): validate_texture_plan(piece, request, rule, plan)


def test_exact_128_budget_then_129(rule, bound):
    piece, _, plan = bound
    rule['ending'] = 'unchanged'
    rule['layers'] = [dict(role='inner', events=[dict(onset_quarters=f'{i}/8',
        duration_quarters='1/8', pitch_indices=[0, 1], velocity=60) for i in range(31)])]
    for i in range(3):
        piece['notes'].append(dict(piece['notes'][0], id=f'extra{i}', pitch=49+i))
        plan['source_note_ids'].append(f'extra{i}')
    piece['notes'].sort(key=lambda n: (n['start'], n['pitch'], n['id']))
    request = build_request(piece, 0, '128 budget')
    plan.update(request_sha256=request['sha256'], source=request['source'], rule_sha256=digest(rule))
    assert validate_texture_plan(piece, request, rule, plan) == plan  # 4 + 2*31*2
    piece['notes'].append(dict(piece['notes'][0], id='extra3', pitch=52))
    piece['notes'].sort(key=lambda n: (n['start'], n['pitch'], n['id']))
    plan['source_note_ids'].append('extra3')
    request = build_request(piece, 0, '129 budget')
    plan.update(request_sha256=request['sha256'], source=request['source'])
    with pytest.raises(ValueError, match='128 operations'): validate_texture_plan(piece, request, rule, plan)
