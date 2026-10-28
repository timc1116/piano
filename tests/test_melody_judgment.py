from copy import deepcopy

from piano_assistant.melody_judgment import melody_role_hypotheses, joint_melody_diagnosis
from piano_assistant.melody_flow import melody_flow_evidence
from piano_assistant.candidates import build_request, validate_request, digest
from piano_assistant.constraints import source_reference
from test_melodic_structure import fixture, grid


def role_analysis(equal=False, highest_confirmed_bass=False):
    strands = [
        dict(id='lower-motif', status='candidate', note_ids=['n0', 'n2', 'n4', 'n6', 'n8', 'n10'],
             pitches=[60, 62, 64, 60, 62, 64], ioi=[.5, .5, .8, .5, .5]),
        dict(id='highest-regular', status='candidate', note_ids=['n1', 'n3', 'n5', 'n7', 'n9', 'n11'],
             pitches=[84, 84, 84, 84, 84, 84], ioi=[.5, .5, .5, .5, .5]),
    ]
    fragments = [
        dict(id='m1', strand_id='lower-motif', note_ids=['n0', 'n2', 'n4'], start=0, end=1.3,
             pitches=[60, 62, 64], intervals_semitones=[2, 2], ioi=[.5, .5], durations=[.3]*3,
             rhythm_basis='seconds'),
        dict(id='m2', strand_id='lower-motif', note_ids=['n6', 'n8', 'n10'], start=1.8, end=3.1,
             pitches=[60, 62, 64], intervals_semitones=[2, 2], ioi=[.5, .5], durations=[.3]*3,
             rhythm_basis='seconds'),
        dict(id='a1', strand_id='highest-regular', note_ids=['n1', 'n3', 'n5'], start=0, end=1.3,
             pitches=[84]*3, intervals_semitones=[0, 0], ioi=[.5, .5], durations=[.3]*3,
             rhythm_basis='seconds'),
        dict(id='a2', strand_id='highest-regular', note_ids=['n7', 'n9', 'n11'], start=1.5, end=2.8,
             pitches=[84]*3, intervals_semitones=[0, 0], ioi=[.5, .5], durations=[.3]*3,
             rhythm_basis='seconds'),
    ]
    relationships = [dict(id='rm', from_fragment_id='m1', to_fragment_id='m2',
                          kind='exact_repeat', rhythm_relation='same', same_candidate_strand=True)]
    phrases = [dict(strand_id='lower-motif', end=2.8)]
    if equal:
        relationships.append(dict(id='ra', from_fragment_id='a1', to_fragment_id='a2',
                                  kind='exact_repeat', rhythm_relation='same', same_candidate_strand=True))
        phrases.append(dict(strand_id='highest-regular', end=2.8))
    checks = []
    return dict(melodic_structure=dict(strands=strands, fragments=fragments,
        relationships=relationships, structure=dict(phrase_candidates=phrases),
        syncopation=dict(checks=checks)))


def poly_piece():
    p = fixture([60, 84, 62, 84, 64, 84, 60, 84, 62, 84, 64, 84],
                [0, 0, .5, .5, 1, 1, 1.8, 1.5, 2.3, 2, 2.8, 2.5])
    return p


def test_unlabelled_polyphony_can_lead_from_multiple_explainable_families_not_register():
    p, a = poly_piece(), role_analysis()
    before = deepcopy((p, a))
    result = melody_role_hypotheses(p, a)
    assert (p, a) == before
    assert result['selected_strand_ids'] == ['lower-motif']
    lower, highest = result['alternatives']
    assert lower['mean_pitch'] < highest['mean_pitch']
    assert {f['kind'] for f in lower['evidence_families']} >= {
        'same_strand_motif_recurrence', 'phrase_articulation'}
    assert 'highest note' in result['scoring']['excluded_features']


def test_close_role_alternatives_abstain_instead_of_picking_highest_or_first():
    result = melody_role_hypotheses(poly_piece(), role_analysis(equal=True))
    assert result['status'] == 'ambiguous'
    assert result['selected_strand_ids'] == []


def test_leading_unlabelled_role_feeds_flow_without_writing_a_saved_label():
    p, analysis = poly_piece(), role_analysis()
    roles = melody_role_hypotheses(p, analysis)
    flow = melody_flow_evidence(p, analysis, roles)
    assert flow['lines']['items'][0]['strand_id'] == 'lower-motif'
    assert flow['lines']['items'][0]['role_hypothesis_source'] == 'mf_b_explainable_ranking'
    assert not p.get('annotations')


def test_confirmed_notes_form_authoritative_line_when_voice_extraction_splits_them():
    p = poly_piece()
    melody_ids = ['n1', 'n3', 'n5', 'n7', 'n9', 'n11']
    p['annotations'] = dict(notes=[dict(note_id=ident,
        role=dict(value='melody', status='user_confirmed')) for ident in melody_ids])
    analysis = role_analysis()
    # Simulate the real transcription case: confirmed melody notes are only in
    # short strands that the continuity layer cannot promote to candidates.
    analysis['melodic_structure']['strands'] = [analysis['melodic_structure']['strands'][0]] + [
        dict(id='short-' + ident, status='unknown', note_ids=[ident]) for ident in melody_ids]
    roles = melody_role_hypotheses(p, analysis)
    assert roles['status'] == 'confirmed_melody'
    assert roles['confirmed_melody_note_ids'] == melody_ids
    assert roles['selected_strand_ids'] == []
    flow = melody_flow_evidence(p, analysis, roles)
    line, = flow['lines']['items']
    assert flow['status'] == 'confirmed_melody_available'
    assert line['note_ids'] == melody_ids
    assert line['status'] == 'user_confirmed'
    assert line['role_hypothesis_source'] == 'saved_note_annotations'
    diagnosis = joint_melody_diagnosis(p, analysis, roles)
    assert diagnosis['role_status'] == 'confirmed_melody'
    assert diagnosis['status'] != 'abstained_role_ambiguity'


def test_two_confirmed_notes_are_enough_for_one_observed_connection():
    p, analysis = poly_piece(), role_analysis()
    p['annotations'] = dict(notes=[dict(note_id=ident,
        role=dict(value='melody', status='user_confirmed')) for ident in ('n1', 'n3')])
    roles = melody_role_hypotheses(p, analysis)
    flow = melody_flow_evidence(p, analysis, roles)
    assert roles['status'] == 'confirmed_melody'
    assert flow['status'] == 'confirmed_melody_available'
    assert flow['lines']['items'][0]['note_ids'] == ['n1', 'n3']
    assert flow['connections']['total'] == 1


def test_confirmed_non_melody_role_is_contrary_evidence_even_when_motivic():
    p = poly_piece()
    p['annotations'] = dict(notes=[dict(note_id='n0',
        role=dict(value='bass', status='user_confirmed'))])
    result = melody_role_hypotheses(p, role_analysis())
    lower = next(r for r in result['alternatives'] if r['strand_id'] == 'lower-motif')
    assert lower['status'] == 'excluded'
    assert lower['contrary_evidence'][0]['kind'] == 'confirmed_non_melody_anchor'
    assert result['selected_strand_ids'] == []


def diagnostic_material():
    p = fixture([60, 61, 60, 67, 79, 55], [0, .5, 1, 2.5, 3, 1.4],
                [.3, .3, .3, .3, .3, 1.2])
    analysis = dict(melodic_structure=dict(
        strands=[dict(id='m', status='candidate', note_ids=['n0', 'n1', 'n2', 'n3', 'n4'])],
        structure=dict(phrase_candidates=[dict(strand_id='m', end=1.3)]),
        syncopation=dict(checks=[dict(note_id='n1', strand_id='m', status='candidate',
            reason='weak_onset_crosses_pulse')])))
    roles = dict(status='leading_hypothesis', selected_strand_ids=['m'])
    return p, analysis, roles


def test_strict_counterexamples_remain_competing_interpretations_and_include_supporting_voice():
    p, analysis, roles = diagnostic_material()
    result = joint_melody_diagnosis(p, analysis, roles)
    kinds = {item['kind'] for cue in result['cues'] for item in cue['interpretations']}
    assert {'possible_hesitation', 'possible_rubato_or_tempo_flex',
            'intentional_phrase_breath', 'meter_supported_syncopation',
            'passing_or_neighbor_ornament',
            'chromatic_tension_appoggiatura_or_ornament',
            'expressive_leap_or_register_change'} <= kinds
    assert all(cue['verdict'] == 'context_required' for cue in result['cues'])
    assert any(cue['supporting_voice_context']['status'] == 'observed' and
               any(row['note_id'] == 'n5' for row in cue['supporting_voice_context']['overlaps'])
               for cue in result['cues'])
    assert all('error' not in item['kind'] for cue in result['cues'] for item in cue['interpretations'])


def test_role_ambiguity_prevents_hesitation_diagnosis():
    p, analysis, _ = diagnostic_material()
    result = joint_melody_diagnosis(p, analysis, dict(status='ambiguous', selected_strand_ids=[]))
    assert result['status'] == 'abstained_role_ambiguity'
    assert result['cues'] == []


def test_confirmed_tempo_change_is_normalized_before_hesitation_cue():
    p = fixture([60, 62, 64, 65, 67], [0, .5, 1, 2, 3], [.3] * 5)
    p['time_grid'] = grid(tempi=[dict(beat=0, bpm=120), dict(beat=2, bpm=60)])
    analysis = dict(melodic_structure=dict(
        strands=[dict(id='m', status='candidate', note_ids=['n0', 'n1', 'n2', 'n3', 'n4'])],
        structure=dict(phrase_candidates=[]), syncopation=dict(checks=[])))
    result = joint_melody_diagnosis(p, analysis,
        dict(status='leading_hypothesis', selected_strand_ids=['m']))
    assert all(cue['rhythm_basis'] == 'quarter_beats' for cue in result['cues'])
    assert all(item['kind'] != 'possible_hesitation' for cue in result['cues']
               for item in cue['interpretations'])


def test_request_binds_mf_b_evidence_and_mf_a_archive_shape_still_validates():
    p = fixture([60, 62, 64])
    p['protection'] = dict(version='1', status='user_confirmed', source=source_reference(p),
        mode='Free', selection=dict(start=0, end=p['duration_seconds']),
        allowed_range=dict(start=0, end=p['duration_seconds']), included_notes=[],
        locked_note_ids=[], locked_ranges=[])
    request = build_request(p, 7, 'repair melody and accompaniment')
    assert request['evidence']['prompt_revision'] == 'melody_flow_judgment_2'
    assert request['evidence']['melody_roles']['version'] == 'melody_role_hypotheses_1'
    assert request['evidence']['melody_diagnosis']['version'] == 'joint_melody_diagnosis_1'
    legacy = deepcopy(request)
    legacy['evidence'].pop('melody_roles')
    legacy['evidence'].pop('melody_diagnosis')
    legacy['evidence']['prompt_revision'] = 'melody_flow_judgment_1'
    legacy['sha256'] = digest({k: v for k, v in legacy.items() if k != 'sha256'})
    validate_request(p, legacy)
