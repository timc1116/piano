import copy
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from piano_assistant.beat_candidates import (SAMPLE_RATE, HOP_LENGTH, _exploratory_metric_candidates,
                                              _meter_hypotheses,
                                              estimate_beats, estimate_grid_file,
                                              render_click_preview)
from piano_assistant.model import read_json, write_json
from piano_assistant.time_grid import TimeGrid


def pulses(times, duration=None):
    duration = duration or float(times[-1] + 1)
    y = np.zeros(int(duration * SAMPLE_RATE), dtype=np.float32)
    t = np.arange(int(0.09 * SAMPLE_RATE)) / SAMPLE_RATE
    tone = 0.7 * np.sin(2 * np.pi * 880 * t) * np.exp(-60 * t)
    for onset in times:
        start = int(onset * SAMPLE_RATE)
        size = min(len(tone), len(y) - start)
        y[start:start + size] += tone[:size]
    return y


@pytest.mark.parametrize("bpm", [72, 120, 173])
def test_stable_audio_has_unconfirmed_octave_alternatives(bpm):
    times = 0.5 + np.arange(24) * 60 / bpm
    y = pulses(times)
    before = y.copy()
    result = estimate_beats(y)
    assert np.array_equal(y, before)
    assert result["status"] == "candidate", result
    drafts = [item["grid_draft"] for item in result["candidates"]]
    rates = [g["tempo_map"][0]["bpm"] for g in drafts]
    assert min(abs(value - bpm) for value in rates) < 1.5
    assert rates[1] == rates[0] * 2 and rates[2] == rates[1] * 2
    assert result["confidence"] is None
    beats = np.array(result["evidence"]["tracked_beat_seconds"])
    assert np.max(np.min(abs(beats[:, None] - times), axis=1)) < 0.07
    for draft in drafts:
        assert draft["meter_map"] == []
        with pytest.raises(ValueError, match="unconfirmed"):
            TimeGrid(draft)


@pytest.mark.parametrize("intervals", [
    [0.5] * 10 + [0.8] * 10,
    np.linspace(0.3, 0.9, 24),
    [0.21, 1.3, 0.38, 0.89, 1.61, 0.27, 0.52, 1.2, 0.33, 1.73, 0.41],
])
def test_variable_and_free_rhythm_decline_constant_grid(intervals):
    result = estimate_beats(pulses(np.r_[0.5, 0.5 + np.cumsum(intervals)]))
    assert result["status"] == "unknown"
    assert result["candidates"] == []
    assert "irregular_onsets_possible_rubato_or_mixed_rhythm" in result["reasons"]


@pytest.mark.parametrize("y,reason", [
    (np.zeros(SAMPLE_RATE * 6), "silent_or_near_silent"),
    (np.ones(SAMPLE_RATE * 6) * 1e-7, "silent_or_near_silent"),
    (pulses([0.2], 2), "too_short"),
    (pulses([0.5, 2.5], 6), "insufficient_onsets"),
])
def test_unknown_inputs(y, reason):
    result = estimate_beats(y)
    assert result["status"] == "unknown"
    assert reason in result["reasons"]
    assert result["candidates"] == []


@pytest.mark.parametrize("y,sr", [([], SAMPLE_RATE), ([float("nan")], SAMPLE_RATE),
                                    ([[0, 0]], SAMPLE_RATE), ([1], 44100)])
def test_invalid_input(y, sr):
    with pytest.raises(ValueError):
        estimate_beats(y, sr)


def test_cli_and_user_correction_preserve_original_piece_and_midi(tmp_path):
    source = tmp_path / "pulse.wav"
    sf.write(source, pulses(0.5 + np.arange(24) * 0.5), SAMPLE_RATE)
    original_audio = source.read_bytes()
    output = tmp_path / "candidates"
    cmd = [sys.executable, "-m", "piano_assistant", "estimate-grid", str(source), "--out", str(output)]
    run = subprocess.run(cmd, capture_output=True, text=True, timeout=90)
    assert run.returncode == 0, run.stderr
    assert source.read_bytes() == original_audio
    result = read_json(output / "beat_candidates.json")
    assert result["status"] == "candidate"
    assert read_json(output / "status.json")["state"] == "complete"
    assert not (output / "piece.json").exists()
    draft = copy.deepcopy(result["candidates"][1]["grid_draft"])
    config = tmp_path / "config.json"
    write_json(config, draft)
    reference = Path(__file__).resolve().parents[1] / "examples/midi_reference/piece.json"
    original = reference.read_bytes()
    confirm = [sys.executable, "-m", "piano_assistant", "confirm-grid", str(reference),
               str(config), "--out", str(tmp_path / "confirmed")]
    assert subprocess.run(confirm, capture_output=True, timeout=90).returncode == 1
    # Synthetic workflow test only: explicitly supply known reference coordinates.
    draft.update(status="user_confirmed", origin_seconds=0, pickup_quarters=0,
                 tempo_map=[{"beat": 0, "bpm": 100}, {"beat": 4, "bpm": 90}],
                 meter_map=[{"bar": 1, "numerator": 4, "denominator": 4}])
    write_json(config, draft)
    run = subprocess.run(confirm, capture_output=True, timeout=90)
    assert run.returncode == 0, run.stderr
    assert reference.read_bytes() == original
    piece = read_json(reference)
    updated = read_json(tmp_path / "confirmed/piece.json")
    for field in ("notes", "pedals", "source", "tempo", "meter", "duration_seconds"):
        assert updated[field] == piece[field]
    assert updated["time_grid"] == draft
    from piano_assistant.midi_io import export_midi
    baseline = tmp_path / "baseline.mid"
    export_midi(piece, baseline)
    assert baseline.read_bytes() == (tmp_path / "confirmed/revised.mid").read_bytes()
    assert subprocess.run(cmd, capture_output=True, timeout=90).returncode == 1


def test_file_failure_and_unknown_are_distinct(tmp_path):
    invalid = tmp_path / "broken.wav"
    invalid.write_bytes(b"not audio")
    with pytest.raises(Exception):
        estimate_grid_file(invalid, tmp_path / "failed")
    assert read_json(tmp_path / "failed/status.json")["state"] == "failed"
    silent = tmp_path / "silence.wav"
    sf.write(silent, np.zeros(SAMPLE_RATE * 5), SAMPLE_RATE)
    estimate_grid_file(silent, tmp_path / "silent")
    assert read_json(tmp_path / "silent/status.json")["state"] == "complete"
    assert read_json(tmp_path / "silent/beat_candidates.json")["status"] == "unknown"
    for path in (tmp_path / "missing.wav", tmp_path / "x.json"):
        with pytest.raises(ValueError):
            estimate_grid_file(path, tmp_path / "unused")


def test_accented_triple_pulses_rank_downbeat_but_keep_denominator_alternative():
    duration, origin, period = 15.0, 0.5, 0.5
    envelope = np.zeros(int(duration*SAMPLE_RATE/HOP_LENGTH)+2)
    pulse_times = np.arange(origin, duration, period)
    for index, seconds in enumerate(pulse_times):
        frame = int(round(seconds*SAMPLE_RATE/HOP_LENGTH))
        envelope[frame] = 1.0 if index % 3 == 0 else 0.3
    result = _meter_hypotheses(envelope, duration, period, origin, 120.0, SAMPLE_RATE)
    assert result['status'] == 'ranked_alternatives'
    top = result['hypotheses'][:2]
    assert {(r['meter']['numerator'], r['meter']['denominator']) for r in top} == {(3, 4), (3, 8)}
    assert all(r['downbeat_phase_pulses'] == 0 for r in top)
    assert set(result['preferred_hypothesis_ids']) >= {r['id'] for r in top}
    assert top[0]['grid_draft']['status'] == 'candidate'


def test_click_preview_accents_bar_one_and_does_not_mutate_audio():
    y = np.zeros(SAMPLE_RATE*4, dtype=np.float32)
    before = y.copy()
    draft = dict(version='1', status='candidate', origin_seconds=.5,
                 tempo_map=[dict(beat=0, bpm=120.)],
                 meter_map=[dict(bar=1, numerator=3, denominator=4)],
                 pickup_quarters=0.)
    preview = render_click_preview(y, draft)
    assert np.array_equal(y, before)
    assert preview.dtype == np.float32 and preview.shape == y.shape
    downbeat = np.max(np.abs(preview[int(.5*SAMPLE_RATE):int(.55*SAMPLE_RATE)]))
    weak = np.max(np.abs(preview[int(1.0*SAMPLE_RATE):int(1.05*SAMPLE_RATE)]))
    assert downbeat > weak > 0


def test_exploratory_candidates_follow_rubato_pulses_instead_of_forcing_constant_tempo():
    pulses_at = .4 + np.cumsum(np.r_[0, np.linspace(.42, .56, 20)])
    duration = float(pulses_at[-1] + 1)
    envelope = np.zeros(int(duration*SAMPLE_RATE/HOP_LENGTH)+2)
    for index, seconds in enumerate(pulses_at):
        envelope[int(round(seconds*SAMPLE_RATE/HOP_LENGTH))] = 1 if index % 3 == 0 else .25
    result = _exploratory_metric_candidates(envelope, pulses_at, SAMPLE_RATE)
    tracked = next(row for row in result if row['id'] == 'tracked')
    triple = next(row for row in tracked['metric_analysis']['hypotheses']
                  if row['meter'] == {'numerator': 3, 'denominator': 4})
    assert triple['downbeat_phase_pulses'] == 0
    assert len(triple['grid_draft']['tempo_map']) == len(pulses_at)-1
    preview = render_click_preview(np.zeros(int(duration*SAMPLE_RATE), dtype=np.float32),
                                   triple['grid_draft'])
    assert all(np.max(np.abs(preview[int(t*SAMPLE_RATE):int((t+.05)*SAMPLE_RATE)])) > 0
               for t in pulses_at[:-1])
def test_6_4_supported_but_equal_pulses_stay_ambiguous():
    from piano_assistant.beat_candidates import _metric_rows
    samples=np.zeros(22050*16//256)
    beats=np.arange(1,13,.5)
    for i,t in enumerate(beats):samples[round(t*SAMPLE_RATE/HOP_LENGTH)]=1
    r=_metric_rows(samples,beats,120,SAMPLE_RATE)
    assert r['status']=='ambiguous'
    assert {(x['meter']['numerator'],x['meter']['denominator']) for x in r['hypotheses']} >= {(6,4),(6,8),(3,4)}
    for i,t in enumerate(beats):samples[round(t*SAMPLE_RATE/HOP_LENGTH)]=3 if i%6==0 else 1
    r=_metric_rows(samples,beats,120,SAMPLE_RATE)
    assert r['hypotheses'][0]['meter']==dict(numerator=6,denominator=4)
    assert r['hypotheses'][0]['grid_draft']['status']=='candidate'
