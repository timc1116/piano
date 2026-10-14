from copy import deepcopy

import pytest

from piano_assistant.analysis import analyze
from piano_assistant.harmonic_windows import analyze_harmony, candidates
from piano_assistant.model import new_piece, read_json, write_json
from piano_assistant.pipeline import run_analysis
from piano_assistant.report import critique_context, report_markdown
from piano_assistant.time_grid import confirm_grid


def notes(pitches, start=0, step=0, length=0.15, prefix='n', track=0):
    return [{'id': prefix + str(i), 'pitch': p, 'start': start + i * step,
             'end': start + i * step + length, 'velocity': 80, 'track': track,
             'confidence': None, 'activation_score': None, 'velocity_source': 'fixture'}
            for i, p in enumerate(pitches)]


@pytest.fixture
def piece(tmp_path):
    source = tmp_path / 'source'
    source.write_bytes(b'harmonic windows fixture')
    return new_piece(source, 'fixture', 6)


def symbols(found):
    return {c['symbol'] for c in found}


def windows(piece, scale=1):
    return analyze_harmony(piece)['hypotheses'][scale]['windows']


def onset_candidates(window):
    return window['interpretations'][0]['candidates']


@pytest.mark.parametrize('pitches,symbol,inversion', [
    ([60, 64, 67], 'C', 0), ([52, 60, 67], 'C/E', 1), ([55, 60, 64], 'C/G', 2),
    ([60, 63, 67], 'Cm', 0), ([60, 64, 67, 70], 'C7', 0),
    ([58, 60, 64, 67], 'C7/Bb', 3), ([60, 64, 67, 71], 'Cmaj7', 0),
    ([60, 63, 66, 70], 'Cm7b5', 0), ([60, 63, 66, 69], 'Cdim7', 0),
    ([60, 64, 67, 74], 'Cadd9', 0), ([60, 64, 67, 70, 74], 'C9', 0),
    ([60, 64, 67, 70, 74, 77], 'C11', 0),
    ([60, 64, 67, 70, 74, 77, 81], 'C13', 0),
])
def test_complete_voicings(pitches, symbol, inversion):
    found = next(c for c in candidates(notes(pitches)) if c['symbol'] == symbol)
    assert found['fit'] == 'exact_pitch_classes'
    assert found['inversion'] == inversion and found['confidence'] is None
    assert found['unexplained_note_ids'] == []


@pytest.mark.parametrize('pitches,expected', [([60, 64, 67], 'C'), ([52, 60, 67], 'C/E'),
    ([60, 63, 67, 70], 'Cm7'), ([60, 64, 67, 71, 74], 'Cmaj9')])
def test_block_and_arpeggio_equivalence(piece, pitches, expected):
    signatures = []
    for step in (0, 0.2):
        piece['notes'] = notes(pitches, step=step)
        found = onset_candidates(windows(piece)[0])
        assert expected in symbols(found)
        signatures.append({(c['root_pc'], c['quality'], c['inversion'], c['fit']) for c in found})
    assert signatures[0] == signatures[1]


def test_extra_note_competing_explanations_never_discarded(piece):
    piece['notes'] = notes([60, 64, 67, 74], step=.2)
    found = onset_candidates(windows(piece)[0])
    assert {'C', 'Cadd9', 'Gsus4/C'} <= symbols(found)
    triad = next(c for c in found if c['symbol'] == 'C')
    assert triad['unexplained_note_ids'] == ['n3']
    assert triad['supporting_note_ids'] == ['n0', 'n1', 'n2']
    assert triad['fit'] == 'one_extra_pitch_class'
    slash = next(c for c in candidates(notes([50, 60, 64, 67])) if c['symbol'] == 'C/D')
    assert slash['nonchord_bass'] and slash['inversion'] is None


def test_symmetric_and_relative_roots_remain_competitors():
    assert {'C6', 'Am7/C'} <= symbols(candidates(notes([60, 64, 67, 69])))
    assert {'Caug', 'Eaug/C', 'Abaug/C'} <= symbols(candidates(notes([60, 64, 68])))


@pytest.mark.parametrize('pitches', [[], [60], [60, 64], [60, 61, 62], list(range(60, 72))])
def test_insufficient_or_unsupported_unknown(pitches):
    assert candidates(notes(pitches)) == []


def test_sustained_old_harmony_has_separate_view(piece):
    piece['notes'] = notes([48], length=4, prefix='old') + notes([62, 66, 69], start=2)
    window = windows(piece)[1]
    assert window['held_note_ids'] == ['old0']
    assert 'D' in symbols(window['interpretations'][0]['candidates'])
    assert 'D7/C' in symbols(window['interpretations'][1]['candidates'])
    assert 'old0' not in window['note_ids']


def test_pedal_track_release_and_no_source_extension(piece):
    piece['notes'] = notes([48], length=.2, prefix='old') + notes([62, 66, 69], start=2)
    piece['pedals'] = [{'time': 0, 'value': 127, 'track': 0}, {'time': 3, 'value': 0, 'track': 0}]
    original = deepcopy(piece)
    window = windows(piece)[1]
    assert window['held_note_ids'] == [] and window['pedal_note_ids'] == ['old0']
    assert 'D7/C' in symbols(window['interpretations'][2]['candidates'])
    assert 'D7/C' not in symbols(window['interpretations'][0]['candidates'])
    assert piece == original
    piece['pedals'][1]['time'] = 2
    assert windows(piece)[1]['pedal_note_ids'] == []
    piece['pedals'] = [{'time': 0, 'value': 127, 'track': 1}]
    assert windows(piece)[1]['pedal_note_ids'] == []
    piece['pedals'] = [{'time': .3, 'value': 127, 'track': 0}]
    assert windows(piece)[1]['pedal_note_ids'] == []  # no speculative re-pedaling


@pytest.mark.parametrize('value,expected', [(63, []), (64, ['old0']), (127, ['old0'])])
def test_pedal_threshold_and_open_ended(piece, value, expected):
    piece['notes'] = notes([48], length=.2, prefix='old') + notes([62, 66, 69], start=2)
    piece['pedals'] = [{'time': 0, 'value': value}]
    assert windows(piece)[1]['pedal_note_ids'] == expected


def test_window_scales_gap_and_strong_onsets(piece):
    piece['notes'] = notes([60, 64, 67], step=.4)
    result = analyze_harmony(piece)
    assert [len(h['windows']) for h in result['hypotheses']] == [2, 1]
    assert result['selected_hypothesis'] is None
    piece['notes'] = notes([60, 64, 67]) + notes([62, 65, 69], start=.3, prefix='b')
    assert len(windows(piece)) == 2  # block attacks not merged just to fit a name
    piece['notes'] = notes([60, 64, 67], step=.51)
    assert len(windows(piece)) == 3


def test_each_onset_once_and_input_order_independent(piece):
    piece['notes'] = notes([60, 64, 67, 60, 64, 67, 72], step=.2)
    result = analyze_harmony(piece)
    for hypothesis in result['hypotheses']:
        ids = [ident for w in hypothesis['windows'] for ident in w['note_ids']]
        assert sorted(ids) == sorted(n['id'] for n in piece['notes'])
    piece['notes'].reverse()
    assert analyze_harmony(piece) == result


def test_rhythm_change_vs_inversion_and_unknown(piece):
    piece['notes'] = (notes([60, 64, 67]) + notes([52, 60, 67], start=1, prefix='b')
                      + notes([55, 59, 62], start=2, prefix='c') + notes([61], start=3, prefix='d'))
    for hypothesis in analyze_harmony(piece)['hypotheses']:
        changes = hypothesis['harmonic_rhythm_candidates']
        assert [c['relation'] for c in changes] == ['same_candidate_set', 'change_candidate', 'unknown']
        assert [c['start'] for c in changes] == [1, 2, 3]
        assert all(c['location']['start']['position'] is None for c in changes)


def test_grid_locations_do_not_shift_windows(piece):
    piece['notes'] = notes([60, 64, 67], start=.25) + notes([62, 65, 69], start=1, prefix='b')
    grid = {'version': '1', 'status': 'user_confirmed', 'origin_seconds': .5,
            'tempo_map': [{'beat': 0, 'bpm': 120}],
            'meter_map': [{'bar': 1, 'numerator': 4, 'denominator': 4}], 'pickup_quarters': 1}
    confirmed = confirm_grid(piece, grid)
    first, second = windows(confirmed)
    assert first['location']['start']['status'] == 'before_grid_origin'
    assert second['location']['start']['position'] == {'bar': 1, 'beat_in_bar': 1}
    assert [w['note_ids'] for w in windows(confirmed)] == [w['note_ids'] for w in windows(piece)]


def test_integration_roundtrip_report_and_midi(piece, tmp_path):
    piece['notes'] = notes([60, 64, 67, 74], step=.2)
    original = deepcopy(piece)
    analysis = analyze(piece)
    assert piece == original
    assert '和声窗口与竞争解释' in report_markdown(piece, analysis)
    assert 'unexplained_note_ids' in critique_context(piece, analysis)
    path = tmp_path / 'piece.json'
    write_json(path, piece)
    run_analysis(path, tmp_path / 'first')
    run_analysis(tmp_path / 'first/piece.json', tmp_path / 'second')
    assert read_json(tmp_path / 'second/piece.json') == original
    assert read_json(tmp_path / 'second/analysis.json') == analysis
    assert (tmp_path / 'first/transcription.mid').read_bytes() == (tmp_path / 'second/transcription.mid').read_bytes()


def test_empty_piece(piece):
    result = analyze(piece)['harmony']
    assert result['status'] == 'unknown'
    assert all(h['windows'] == [] for h in result['hypotheses'])
