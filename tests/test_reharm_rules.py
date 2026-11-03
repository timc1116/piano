from copy import deepcopy

import pytest

from piano_assistant.candidates import apply_candidate, build_request, digest
from piano_assistant.constraints import source_reference
from piano_assistant.midi_io import export_midi
from piano_assistant.model import new_piece
from piano_assistant.project_store import _verify_midi
from piano_assistant.protection import protect
from piano_assistant.reharm_rules import (reharmonize_plan, validate_context,
                                           validate_instruction)
from piano_assistant.texture_realizer import compile_texture, load_texture_rule
from piano_assistant.time_grid import confirm_grid


def quality(root, name):
    intervals = {
        'major': (0, 4, 7), 'minor': (0, 3, 7),
        'dominant7': (0, 4, 7, 10), 'major7': (0, 4, 7, 11),
        'minor7': (0, 3, 7, 10), 'diminished': (0, 3, 6),
        'diminished7': (0, 3, 6, 9), 'half_diminished7': (0, 3, 6, 10)}[name]
    return sorted({(root + value) % 12 for value in intervals})


def guides(root, name):
    values = {
        'major': (4, 7), 'minor': (3, 7), 'dominant7': (4, 10),
        'major7': (4, 11), 'minor7': (3, 10), 'diminished': (3, 6),
        'diminished7': (3, 9), 'half_diminished7': (3, 10)}[name]
    return sorted({(root + value) % 12 for value in values})


def harmonic_slot(ident, start, root, name, bass, voicing, melody):
    return dict(id=ident, start_quarters=str(start), root_pitch_class=root, quality=name,
                chord_pitch_classes=quality(root, name), guide_pitch_classes=guides(root, name),
                bass_pitch=bass, melody_pitches=list(melody)), dict(
                    id=ident, start_quarters=str(start), bass_pitch=bass, voicing=voicing)


@pytest.fixture
def reharm_case(tmp_path):
    audio = tmp_path / 'synthetic.wav'
    audio.write_bytes(b'P1-B hand-authored synthetic fixture')
    piece = new_piece(audio, {'name': 'P1-B fixture'}, 16)
    piece['notes'] = [
        dict(id=f'a{slot}-{index}', pitch=pitch, start=float(slot * 4),
             end=float(slot * 4 + 3.5), velocity=58, track=0, program=0,
             origin='audio_transcription')
        for slot, pitches in enumerate(((48, 52, 55), (50, 53, 57),
                                        (43, 53, 59), (48, 52, 55)))
        for index, pitch in enumerate(pitches)]
    melody = ((76,), (74,), (77,), (76,))
    piece['notes'] += [
        dict(id=f'm{index}', pitch=pitches[0], start=float(index * 4 + .5),
             end=float(index * 4 + 1.5), velocity=78, track=0, program=0,
             origin='audio_transcription') for index, pitches in enumerate(melody)]
    piece['notes'].sort(key=lambda note: (note['start'], note['pitch'], note['id']))
    piece = confirm_grid(piece, dict(version='1', status='user_confirmed', origin_seconds=0,
        tempo_map=[dict(beat=0, bpm=60)],
        meter_map=[dict(bar=1, numerator=4, denominator=4)], pickup_quarters=0))
    piece = protect(piece, dict(version='1', status='user_confirmed',
        source=source_reference(piece), mode='Strict', selection=dict(start=0, end=16),
        allowed_range=dict(start=0, end=16), included_notes=[],
        locked_note_ids=[f'm{i}' for i in range(4)], locked_ranges=[]))
    request = build_request(piece, 0, 'Synthetic explicit conditional reharmonization')
    rule = load_texture_rule('pop_block')
    definitions = (
        ('c1', 0, 0, 'major', 48, [52, 55, 60]),
        ('d', 4, 2, 'minor', 50, [53, 57, 62]),
        ('g7', 8, 7, 'dominant7', 43, [53, 59, 62]),
        ('c2', 12, 0, 'major', 48, [52, 55, 60]))
    paired = [harmonic_slot(*definition, melody[index])
              for index, definition in enumerate(definitions)]
    context = dict(version='reharm_context_1',
        key=dict(tonic_pitch_class=0, mode='major', status='user_confirmed',
                 evidence='Synthetic C-major fixture'),
        slots=[value[0] for value in paired])
    plan = dict(version='texture_plan_1', request_sha256=request['sha256'],
        source=request['source'], rule_id=rule['id'], rule_sha256=digest(rule),
        grid_sha256=digest(piece['time_grid']), span=dict(start_quarters='0', end_quarters='16'),
        source_note_ids=[f'a{slot}-{index}' for slot in range(4) for index in range(3)],
        anchor_note_ids=[f'm{i}' for i in range(4)],
        role_basis=dict(status='explicit_selection', evidence='Synthetic accompaniment selection'),
        harmony_basis=dict(status='explicit_pitches', evidence='Synthetic explicit chord slots'),
        slots=[value[1] for value in paired])
    return piece, request, rule, plan, context


def instruction(kind, slot, target=None, variant=None):
    return dict(version='reharm_instruction_1', kind=kind, slot_id=slot,
                target_slot_id=target, variant=variant)


@pytest.mark.parametrize('command, expected_root, expected_pcs', [
    (instruction('extension', 'c1', variant='major7'), 0, [0, 4, 7, 11]),
    (instruction('secondary_dominant', 'd', target='g7'), 2, [0, 2, 6, 9]),
    (instruction('tritone_substitution', 'g7', target='c2'), 1, [1, 5, 8, 11]),
])
def test_selected_rules_rewrite_shared_bass_and_voicing_plan(
        reharm_case, command, expected_root, expected_pcs):
    piece, request, rule, plan, context = reharm_case
    before = deepcopy((piece, request, rule, plan, context, command))
    result = reharmonize_plan(piece, request, rule, plan, context, command)
    assert result['status'] == 'selected' and result['reason_codes'] == []
    index = next(i for i, slot in enumerate(context['slots']) if slot['id'] == command['slot_id'])
    changed = result['audit']['after']
    assert changed['root_pitch_class'] == expected_root
    assert changed['chord_pitch_classes'] == expected_pcs
    assert result['plan']['slots'][index]['bass_pitch'] % 12 == expected_root
    assert {pitch % 12 for pitch in result['plan']['slots'][index]['voicing']} <= set(expected_pcs)
    assert result['voicing_path']['status'] == 'selected'
    assert (piece, request, rule, plan, context, command) == before


def test_modal_borrowing_is_single_slot_color_not_modulation(reharm_case):
    piece, request, rule, plan, context = reharm_case
    slot = context['slots'][1]
    slot.update(id='f', root_pitch_class=5, quality='major',
                chord_pitch_classes=quality(5, 'major'), guide_pitch_classes=guides(5, 'major'),
                bass_pitch=53, melody_pitches=[72])
    plan['slots'][1].update(id='f', bass_pitch=53, voicing=[53, 57, 60])
    command = instruction('modal_borrowing', 'f', variant='minor_iv')
    result = reharmonize_plan(piece, request, rule, plan, context, command)
    assert result['status'] == 'selected'
    assert result['audit']['after']['chord_pitch_classes'] == [0, 5, 8]
    assert result['audit']['scope'] == 'single_slot_color_not_key_change'


def test_passing_diminished_requires_and_uses_neighbor_voice_leading(reharm_case):
    piece, request, rule, plan, context = reharm_case
    # C | placeholder | Dm | G7: the middle slot becomes C#dim7.
    context['slots'][1].update(id='passing', root_pitch_class=0, quality='major',
        chord_pitch_classes=quality(0, 'major'), guide_pitch_classes=guides(0, 'major'),
        bass_pitch=48, melody_pitches=[76])
    context['slots'][2].update(id='dm', root_pitch_class=2, quality='minor',
        chord_pitch_classes=quality(2, 'minor'), guide_pitch_classes=guides(2, 'minor'),
        bass_pitch=50, melody_pitches=[74])
    plan['slots'][1].update(id='passing', bass_pitch=48, voicing=[52, 55, 60])
    plan['slots'][2].update(id='dm', bass_pitch=50, voicing=[53, 57, 62])
    result = reharmonize_plan(piece, request, rule, plan, context,
                              instruction('passing_diminished', 'passing', target='dm'))
    assert result['status'] == 'selected'
    assert result['audit']['after']['root_pitch_class'] == 1
    assert result['audit']['after']['chord_pitch_classes'] == [1, 4, 7, 10]
    assert result['audit']['resolution_checked'] is True


@pytest.mark.parametrize('mutate, command, reason', [
    ('major7_as_dominant', instruction('tritone_substitution', 'g7', target='c2'),
     'tritone_substitution_requires_exact_dominant7'),
    ('primary_not_secondary', instruction('secondary_dominant', 'g7', target='c2'),
     'primary_dominant_is_not_secondary'),
    ('wrong_target', instruction('secondary_dominant', 'd', target='c2'),
     'secondary_target_must_be_immediate_next_slot'),
    ('wrong_borrowed_root', instruction('modal_borrowing', 'd', variant='minor_iv'),
     'borrowed_variant_root_does_not_match_slot'),
    ('outer_roots_not_step', instruction('passing_diminished', 'd', target='g7'),
     'passing_diminished_requires_whole_step_outer_roots'),
])
def test_strict_inapplicable_cases_are_auditable_unavailable(
        reharm_case, mutate, command, reason):
    piece, request, rule, plan, context = reharm_case
    if mutate == 'major7_as_dominant':
        context['slots'][2].update(quality='major7',
            chord_pitch_classes=quality(7, 'major7'), guide_pitch_classes=guides(7, 'major7'))
        plan['slots'][2]['voicing'] = [54, 59, 62]
    result = reharmonize_plan(piece, request, rule, plan, context, command)
    assert result['status'] == 'unavailable'
    assert reason in result['reason_codes']
    assert result['plan'] is None and result['audit'] is None


def test_minor_primary_v_is_not_mislabeled_secondary(reharm_case):
    piece, request, rule, plan, context = reharm_case
    context['key'].update(tonic_pitch_class=9, mode='minor')
    context['slots'][2].update(id='e_minor', root_pitch_class=4, quality='minor',
        chord_pitch_classes=quality(4, 'minor'), guide_pitch_classes=guides(4, 'minor'),
        bass_pitch=40, melody_pitches=[76])
    context['slots'][3].update(id='a_minor', root_pitch_class=9, quality='minor',
        chord_pitch_classes=quality(9, 'minor'), guide_pitch_classes=guides(9, 'minor'),
        bass_pitch=45, melody_pitches=[76])
    plan['slots'][2].update(id='e_minor', bass_pitch=40, voicing=[52, 55, 59])
    plan['slots'][3].update(id='a_minor', bass_pitch=45, voicing=[52, 57, 60])
    result = reharmonize_plan(piece, request, rule, plan, context,
        instruction('secondary_dominant', 'e_minor', target='a_minor'))
    assert result['status'] == 'unavailable'
    assert result['reason_codes'] == ['primary_dominant_is_not_secondary']


def test_unresolved_melody_conflict_rejects_rule(reharm_case):
    piece, request, rule, plan, context = reharm_case
    context['slots'][2]['melody_pitches'] = [76]  # E is outside Db7.
    context['slots'][3]['melody_pitches'] = [71]  # B is neither C-chord nor step target from E.
    result = reharmonize_plan(piece, request, rule, plan, context,
        instruction('tritone_substitution', 'g7', target='c2'))
    assert result['status'] == 'unavailable'
    assert result['reason_codes'] == ['melody_conflict_pc_4']


def test_selected_reharmonization_compiles_and_roundtrips_midi(reharm_case, tmp_path):
    piece, request, rule, plan, context = reharm_case
    result = reharmonize_plan(piece, request, rule, plan, context,
        instruction('secondary_dominant', 'd', target='g7'))
    candidate, audit = compile_texture(piece, request, rule, result['plan'])
    realized = apply_candidate(piece, candidate)
    destination = tmp_path / 'p1-b.mid'
    export_midi(realized, destination)
    _verify_midi(realized, destination)
    assert audit['phrase']['anchors_unchanged']
    assert audit['phrase']['unselected_notes_unchanged']


def test_stale_context_and_malformed_contracts_fail_closed(reharm_case):
    piece, request, rule, plan, context = reharm_case
    stale = deepcopy(context)
    stale['slots'][0]['bass_pitch'] = 36
    with pytest.raises(ValueError, match='Stale or inconsistent'):
        reharmonize_plan(piece, request, rule, plan, stale,
                         instruction('extension', 'c1', variant='major7'))
    bad = deepcopy(context)
    bad['slots'][0]['quality'] = 'dominant7'
    with pytest.raises(ValueError, match='do not match'):
        validate_context(bad)
    malformed = instruction('extension', 'c1', variant='major7')
    malformed['permission'] = True
    with pytest.raises(ValueError, match='fields'):
        validate_instruction(malformed)


@pytest.mark.parametrize('command', [
    instruction('extension', 'c1', target='d', variant='major7'),
    instruction('extension', 'c1'),
    instruction('secondary_dominant', 'd', target='g7', variant='extra'),
    instruction('secondary_dominant', 'd'),
])
def test_instruction_rejects_irrelevant_or_missing_semantics(command):
    with pytest.raises(ValueError, match='does not match'):
        validate_instruction(command)


def test_major_triad_cannot_gain_unresolved_dominant_seventh_as_extension(reharm_case):
    piece, request, rule, plan, context = reharm_case
    result = reharmonize_plan(piece, request, rule, plan, context,
        instruction('extension', 'c1', variant='dominant7'))
    assert result['status'] == 'unavailable'
    assert result['reason_codes'] == ['extension_not_supported_for_quality']
