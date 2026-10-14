import importlib.util
from pathlib import Path

import pretty_midi
import pytest

SPEC = importlib.util.spec_from_file_location('benchmark', Path(__file__).resolve().parents[1] / 'scripts/benchmark.py')
benchmark = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(benchmark)


def midi(path, notes):
    result = pretty_midi.PrettyMIDI(resolution=960)
    piano = pretty_midi.Instrument(0)
    piano.notes = [pretty_midi.Note(80, pitch, start, end) for pitch, start, end in notes]
    result.instruments.append(piano)
    result.write(str(path))
    return path


def test_onset_metric_penalizes_extra_and_missing_notes_but_ignores_offsets(tmp_path):
    ref = midi(tmp_path / 'ref.mid', [(60, .5, 1), (64, 2, 3)])
    est = midi(tmp_path / 'est.mid', [(60, .51, 4), (60, .52, 4.1), (67, 2, 3)])
    score = benchmark.metrics(ref, est)
    assert score['onset_precision'] == pytest.approx(1 / 3)
    assert score['onset_recall'] == pytest.approx(1 / 2)
    assert score['onset_f1'] == pytest.approx(.4)


def test_onset_metric_rejects_octave_and_large_timing_error(tmp_path):
    ref = midi(tmp_path / 'ref.mid', [(60, .5, 1), (64, 2, 3)])
    est = midi(tmp_path / 'est.mid', [(72, .5, 1), (64, 2.1, 3)])
    assert benchmark.metrics(ref, est)['onset_f1'] == 0


def test_midi_verification_handles_onsets_merged_into_one_tick():
    spec = importlib.util.spec_from_file_location('verify_trial', Path(__file__).resolve().parents[1] / 'scripts/verify_transkun_trial.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    expected = [{'pitch': 64, 'velocity': 50, 'start': 2.988969, 'end': 4.84},
                {'pitch': 59, 'velocity': 42, 'start': 2.988984, 'end': 4.83}]
    actual = [pretty_midi.Note(42, 59, 2.9890625, 4.83), pretty_midi.Note(50, 64, 2.9890625, 4.84)]
    module.verify_note_roundtrip(actual, expected)
    actual[0].velocity = 43
    with pytest.raises(AssertionError):
        module.verify_note_roundtrip(actual, expected)
