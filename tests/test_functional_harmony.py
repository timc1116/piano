from copy import deepcopy

import pytest

from piano_assistant.analysis import analyze
from piano_assistant.functional_harmony import analyze_functional_harmony
from piano_assistant.harmonic_windows import analyze_harmony
from piano_assistant.model import new_piece
from piano_assistant.report import report_markdown, critique_context


C = [60, 64, 67]
F = [53, 57, 60]
G7 = [55, 59, 62, 65]
D7 = [50, 54, 57, 60]
FM = [53, 56, 60]
AM = [57, 60, 64]
E7 = [52, 56, 59, 62]


def make_piece(tmp_path, chords, step=0, spacing=2):
    seed = tmp_path / 'fixture.txt'
    seed.write_text('Symbolic harmony fixture', encoding='utf-8')
    piece = new_piece(seed, 'fixture', max(1, len(chords) * spacing))
    piece['notes'] = [{'id': 'n%d_%d' % (i, j), 'pitch': pitch,
        'start': i * spacing + j * step, 'end': i * spacing + j * step + .15,
        'velocity': 80, 'track': 0, 'velocity_source': 'fixture'}
        for i, pitches in enumerate(chords) for j, pitch in enumerate(pitches)]
    return piece


def result(piece):
    return analyze_functional_harmony(piece, analyze_harmony(piece))


def window(piece, index=4, scale=1):
    return result(piece)['hypotheses'][scale]['windows'][index]


def readings(w, key='0_major', basis=0):
    return [r for r in w['interpretations'][basis]['readings'] if r['key_id'] == key]


@pytest.mark.parametrize('transpose', range(12))
def test_secondary_dominant_transposes_with_traceable_evidence(tmp_path, transpose):
    chords = [F, G7, C, F, D7, G7, C, F, C]
    piece = make_piece(tmp_path, [[p + transpose for p in c] for c in chords])
    before = deepcopy(piece)
    w = window(piece)
    key = '%d_major' % transpose
    assert key in w['tonality']['accepted_key_ids']
    found = readings(w, key)
    secondary = next(r for r in found if r['kind'] == 'secondary_dominant' and r['source_chord']['quality'] == 'dominant7')
    assert secondary['target_degree'] == 5
    assert secondary['target_chord']['root_pc'] == (7 + transpose) % 12
    resolution = next(r for r in found if r['kind'] == 'tension_resolution')
    assert [e['pitch_class_step'] for e in resolution['pitch_class_evidence']] == [1, -1]
    assert all(e['from_note_ids'] and e['to_note_ids'] for e in resolution['pitch_class_evidence'])
    assert piece == before and w['tonality']['selected_key'] is None
    assert all(r['confidence'] is None and r['status'] == 'candidate' for r in found)


def test_borrowed_minor_four_and_chromatic_connection(tmp_path):
    piece = make_piece(tmp_path, [F, G7, C, F, FM, C, G7, C, F])
    found = readings(window(piece))
    borrowed = next(r for r in found if r['kind'] == 'borrowed_chord')
    assert borrowed['source_chord']['symbol'] == 'Fm'
    assert borrowed['parallel_mode'] == 'minor' and borrowed['chromatic_pitch_classes'] == [8]
    edge = next(r for r in found if r['kind'] == 'chromatic_connection')
    assert any(e['from_pc'] == 8 and e['to_pc'] == 7 and e['pitch_class_step'] == -1 for e in edge['pitch_class_evidence'])


def test_minor_dominant_not_borrowed_and_seventh_whole_step(tmp_path):
    piece = make_piece(tmp_path, [AM, E7, AM, F, E7, AM, F, E7, AM])
    w = window(piece)
    assert '9_minor' in w['tonality']['accepted_key_ids']
    found = readings(w, '9_minor')
    assert not any(r['kind'] == 'borrowed_chord' for r in found)
    resolution = next(r for r in found if r['kind'] == 'tension_resolution')
    assert resolution['scope'] == 'primary'
    assert [e['pitch_class_step'] for e in resolution['pitch_class_evidence']] == [1, -2]


@pytest.mark.parametrize('chords', [[], [C], [C, G7, C], [C] * 9,
    [C, AM, F, C, AM, F, C, AM, F], [[60, 64]] * 9,
    [[60, 64, 68]] * 9, [list(range(60, 72))] * 9])
def test_ambiguous_short_incomplete_or_symmetric_unknown(tmp_path, chords):
    actual = result(make_piece(tmp_path, chords))
    assert actual['status'] == 'unknown'
    assert not any(v['readings'] for h in actual['hypotheses'] for w in h['windows'] for v in w['interpretations'])


def test_two_key_hypotheses_survive_without_ranking(tmp_path):
    piece = make_piece(tmp_path, [G7, C, E7, AM, F, G7, C, E7, AM])
    tonal = window(piece)['tonality']
    assert {'0_major', '9_minor'} <= set(tonal['accepted_key_ids'])
    assert tonal['status'] == 'multiple_candidates' and not tonal['confirmed']
    assert len(tonal['evaluated_keys']) == 24


def test_separated_key_regions_and_gap_do_not_force_global_key(tmp_path):
    first = [F, G7, C, F, G7, C, F, G7, C]
    second = [[p + 2 for p in c] for c in first]
    piece = make_piece(tmp_path, first + second)
    left = window(piece, 4)['tonality']['accepted_key_ids']
    right = window(piece, 13)['tonality']['accepted_key_ids']
    # C-F also supports an F hypothesis; do not suppress that competitor.
    assert '0_major' in left and '2_major' not in left
    assert '2_major' in right and '0_major' not in right
    spaced = make_piece(tmp_path, first, spacing=5)
    assert result(spaced)['status'] == 'unknown'
    assert all(w['next_window_id'] is None for h in result(spaced)['hypotheses'] for w in h['windows'])


def test_no_secondary_for_missing_target_or_wrong_quality(tmp_path):
    piece = make_piece(tmp_path, [G7, C, F, G7, C, F, D7, FM, C])
    assert not any(r['kind'] == 'secondary_dominant' for r in readings(window(piece, 6)))


def test_all_competing_extra_note_chords_retained(tmp_path):
    piece = make_piece(tmp_path, [F, G7, C, F, D7 + [64], G7, C, F, C])
    found = readings(window(piece))
    applied = [r for r in found if r['kind'] == 'secondary_dominant']
    assert {'dominant7', 'dominant9'} <= {r['source_chord']['quality'] for r in applied}
    extra = next(r for r in applied if r['source_chord']['quality'] == 'dominant7')
    assert extra['source_chord']['unexplained_note_ids'] == ['n4_4']


def test_pedal_competition_stays_separate_and_never_changes_source(tmp_path):
    piece = make_piece(tmp_path, [F, G7, C, F, D7, G7, C, F, C])
    piece['pedals'] = [{'time': 0, 'value': 127, 'track': 0}]
    original = deepcopy(piece)
    w = window(piece)
    assert readings(w) and readings(w) != readings(w, basis=2)
    pedal = readings(w, basis=2)
    # F is carried by the pedal but lies outside the D13 template.
    assert pedal and all(r['source_chord']['symbol'] == 'D13' for r in pedal)
    evidence_ids = {n['id'] for n in piece['notes'] if n['start'] <= 8}
    for r in pedal:
        chord = r['source_chord']
        support, extra = set(chord['supporting_note_ids']), set(chord['unexplained_note_ids'])
        assert 'n0_0' in extra and 'n0_0' not in support
        assert not support & extra and support | extra == evidence_ids
    assert all('n0_0' not in r['source_chord']['supporting_note_ids'] +
               r['source_chord']['unexplained_note_ids'] for r in readings(w))
    assert piece == original


def test_profile_not_used_and_reports_explain_unknown(tmp_path):
    piece = make_piece(tmp_path, [C, AM, F, C])
    analysis = analyze(piece)
    assert analysis['key']['candidates'] and analysis['functional_harmony']['status'] == 'unknown'
    report = report_markdown(piece, analysis)
    context = critique_context(piece, analysis)
    assert '功能和声候选' in report and 'tonality_gate_failed' in report
    assert '不证明声部配对' in context and 'functional_harmony' in context


def test_block_arpeggio_and_input_order_equivalent(tmp_path):
    chords = [F, G7, C, F, D7, G7, C, F, C]
    block = make_piece(tmp_path, chords)
    arp = make_piece(tmp_path, chords, step=.15)
    a, b = window(block), window(arp)
    assert a['tonality'] == b['tonality']
    assert a['interpretations'] == b['interpretations']
    before = result(arp)
    arp['notes'].reverse()
    assert result(arp) == before


def test_gate_diagnostics_and_membership_rejection(tmp_path):
    chords = [G7, C, list(range(60, 72)), list(range(60, 72)), list(range(60, 72)),
              list(range(60, 72)), F, G7, C]
    piece = make_piece(tmp_path, chords)
    tonal = window(piece)['tonality']
    key = next(k for k in tonal['evaluated_keys'] if k['id'] == '0_major')
    assert len(key['dominant_tonic_arrivals']) == 2
    assert 'insufficient_scale_membership' in key['gate_failures']
    assert '0_major' not in tonal['accepted_key_ids']
