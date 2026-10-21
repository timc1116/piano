from piano_assistant.constraints import source_reference
import copy
import json
import subprocess
import sys
from pathlib import Path

import mido
import pytest

from piano_assistant.analysis import analyze
from piano_assistant.midi_io import export_midi, import_midi
from piano_assistant.model import read_json, validate_piece, write_json
from piano_assistant.revision import apply_edits
from piano_assistant.time_grid import TimeGrid, confirm_grid


@pytest.fixture
def grid():
    return read_json(Path(__file__).resolve().parents[1] / "examples/time-grid.json")


@pytest.fixture
def piece(tmp_path):
    midi = mido.MidiFile(ticks_per_beat=960)
    midi.tracks.append(mido.MidiTrack([
        mido.MetaMessage("set_tempo", tempo=750000),
        mido.Message("note_on", note=60, velocity=80, time=240),
        mido.Message("control_change", control=64, value=127, time=240),
        mido.MetaMessage("set_tempo", tempo=500000, time=480),
        mido.Message("note_off", note=60, time=960),
        mido.Message("control_change", control=64, value=0, time=240),
    ]))
    path = tmp_path / "input.mid"
    midi.save(path)
    return import_midi(path)


def test_analytic_tempo_and_meter_values(grid):
    clock = TimeGrid(grid)
    # Pickup: beat 0..1; bars 1 and 2: beats 1..9; bar 3 starts 6/8.
    assert clock.beat_to_seconds(0) == 0.5
    assert clock.beat_to_seconds(5) == 3
    assert clock.beat_to_seconds(9) == 7
    assert clock.seconds_to_beat(4) == 6
    assert clock.seconds_to_position(0.5) == {"bar": 0, "beat_in_bar": 1}
    assert clock.seconds_to_position(1) == {"bar": 1, "beat_in_bar": 1}
    assert clock.seconds_to_position(7) == {"bar": 3, "beat_in_bar": 1}
    assert clock.position_to_seconds(3, 2) == 7.5
    assert clock.position_to_beat(4, 1) == 12
    assert clock.position_to_beat(0, 1.5) == 0.5


@pytest.mark.parametrize("tempi", [
    [{"beat": 0, "bpm": 73}],
    [{"beat": 0, "bpm": 97.3}, {"beat": 1.25, "bpm": 51.7},
     {"beat": 9, "bpm": 181.2}, {"beat": 33.3, "bpm": 83}],
])
def test_roundtrip_dense_samples_and_boundaries(grid, tempi):
    grid["tempo_map"] = tempi
    clock = TimeGrid(grid)
    beats = [i * 0.013 for i in range(4000)] + [p["beat"] for p in tempi] + [1, 5, 9, 12, 15]
    for beat in beats:
        seconds = clock.beat_to_seconds(beat)
        assert abs(clock.seconds_to_beat(seconds) - beat) < 1e-9
        pos = clock.beat_to_position(beat)
        assert abs(clock.position_to_beat(**pos) - beat) < 1e-9
        assert abs(clock.position_to_seconds(**pos) - seconds) < 1e-9
    for bar in range(1, 16):
        assert clock.seconds_to_position(clock.position_to_seconds(bar, 1))["bar"] == bar


def test_unknown_meter_no_pickup_and_pre_origin(grid):
    grid["meter_map"] = []
    grid["pickup_quarters"] = 0
    clock = TimeGrid(grid)
    assert clock.seconds_to_beat(3) == 5
    with pytest.raises(ValueError, match="unknown"):
        clock.seconds_to_position(3)
    with pytest.raises(ValueError, match="unknown"):
        clock.position_to_seconds(1, 1)
    with pytest.raises(ValueError):
        clock.seconds_to_beat(0.49)
    grid["meter_map"] = [{"bar": 1, "numerator": 3, "denominator": 4}]
    clock = TimeGrid(grid)
    assert clock.beat_to_position(0) == {"bar": 1, "beat_in_bar": 1}
    with pytest.raises(ValueError, match="pickup"):
        clock.position_to_beat(0, 1)


def test_fractional_tempo_bar_boundary_stability(grid):
    grid["origin_seconds"] = 0.37
    for bpm in (51.7, 73, 97.3, 181.2):
        for pickup in (0, 0.1, 0.3, 1.7):
            grid["tempo_map"] = [{"beat": 0, "bpm": bpm}]
            grid["pickup_quarters"] = pickup
            grid["meter_map"] = [{"bar": 1, "numerator": 7, "denominator": 8},
                                 {"bar": 31, "numerator": 3, "denominator": 4}]
            clock = TimeGrid(grid)
            for bar in range(1, 100):
                seconds = clock.position_to_seconds(bar, 1)
                assert clock.seconds_to_position(seconds) == {"bar": bar, "beat_in_bar": 1}
                beat = clock.position_to_beat(bar, 1)
                if beat > 0:
                    assert clock.beat_to_position(beat - 1e-7)["bar"] == bar - 1
                assert clock.beat_to_position(beat + 1e-7)["bar"] == bar


@pytest.mark.parametrize("key,value", [
    ("version", "2"), ("status", "candidate"), ("origin_seconds", -1),
    ("origin_seconds", True), ("origin_seconds", float("nan")),
    ("pickup_quarters", 4), ("pickup_quarters", -1),
    ("tempo_map", []), ("tempo_map", [{"beat": 1, "bpm": 120}]),
    ("tempo_map", [{"beat": 0, "bpm": 0}]),
    ("tempo_map", [{"beat": 0, "bpm": float("inf")}]),
    ("tempo_map", [{"beat": 0, "bpm": True}]),
    ("tempo_map", [{"beat": 0, "bpm": 120}, {"beat": 0, "bpm": 60}]),
    ("tempo_map", [{"beat": 0, "bpm": 120}, {"beat": 2, "bpm": 60}, {"beat": 1, "bpm": 80}]),
    ("meter_map", []), ("meter_map", [{"bar": 2, "numerator": 4, "denominator": 4}]),
    ("meter_map", [{"bar": 1, "numerator": 0, "denominator": 4}]),
    ("meter_map", [{"bar": 1, "numerator": 4, "denominator": 3}]),
    ("meter_map", [{"bar": True, "numerator": 4, "denominator": 4}]),
    ("meter_map", [{"bar": 1, "numerator": 4, "denominator": 4}, {"bar": 1, "numerator": 3, "denominator": 4}]),
])
def test_invalid_contract_rejected(grid, key, value):
    grid[key] = value
    with pytest.raises(ValueError):
        TimeGrid(grid)


@pytest.mark.parametrize("bar,beat", [(0, 2), (1, 5), (3, 7), (1, 0.9), (-1, 1), (True, 1), (1, float("nan"))])
def test_position_outside_half_open_bar_rejected(grid, bar, beat):
    with pytest.raises(ValueError):
        TimeGrid(grid).position_to_beat(bar, beat)


def test_confirmation_immutable_old_data_and_reconfirmation(piece, grid, tmp_path):
    original = copy.deepcopy(piece)
    assert "time_grid" not in validate_piece(piece)
    confirmed = confirm_grid(piece, grid)
    assert piece == original
    for key in ("notes", "pedals", "tempo", "meter", "source", "duration_seconds"):
        assert confirmed[key] == original[key]
    assert confirmed["parent_version"] == "original"
    assert confirm_grid(piece, grid)["version_id"] == confirmed["version_id"]
    grid["origin_seconds"] = 0
    assert confirmed["time_grid"]["origin_seconds"] == 0.5
    next_version = confirm_grid(confirmed, grid)
    assert next_version["parent_version"] == confirmed["version_id"]
    assert next_version["version_id"] != confirmed["version_id"]
    path = tmp_path / "piece.json"
    write_json(path, confirmed)
    assert validate_piece(read_json(path)) == confirmed
    analysis = analyze(confirmed)
    assert analysis["time_grid"] == confirmed["time_grid"]
    analysis["time_grid"]["origin_seconds"] = 77
    assert confirmed["time_grid"]["origin_seconds"] == 0.5
    revised = apply_edits(confirmed, {**({"edits": [{"note_id": confirmed["notes"][0]["id"], "set": {"pitch": 62}}]}), "source": source_reference(confirmed)})
    assert revised["time_grid"] == confirmed["time_grid"]
    confirmed["time_grid"]["status"] = "candidate"
    with pytest.raises(ValueError):
        validate_piece(confirmed)


def test_cli_preserves_seconds_metadata_and_midi(piece, grid, tmp_path):
    source, config = tmp_path / "old.json", tmp_path / "grid.json"
    write_json(source, piece)
    write_json(config, grid)
    before = source.read_bytes()
    output = tmp_path / "confirmed"
    args = [sys.executable, "-m", "piano_assistant", "confirm-grid", str(source), str(config), "--out", str(output)]
    result = subprocess.run(args, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert source.read_bytes() == before
    saved = read_json(output / "piece.json")
    assert saved["notes"] == piece["notes"]
    assert saved["pedals"] == piece["pedals"]
    assert read_json(output / "analysis.json")["time_grid"] == grid
    assert read_json(output / "status.json")["state"] == "complete"
    comparison = read_json(output / "comparison.json")
    assert comparison["changes"] == []
    assert comparison["time_grid_change"] == {"before": None, "after": grid}
    assert "用户确认的时间网格" in (output / "report.md").read_text(encoding="utf-8")
    assert '"time_grid"' in (output / "critique_context.md").read_text(encoding="utf-8")
    baseline = tmp_path / "baseline.mid"
    export_midi(piece, baseline)
    assert baseline.read_bytes() == (output / "revised.mid").read_bytes()
    restored = import_midi(output / "revised.mid")
    for a, b in zip(piece["notes"], restored["notes"]):
        assert abs(a["start"] - b["start"]) < 0.001
        assert abs(a["end"] - b["end"]) < 0.001
    for a, b in zip(piece["pedals"], restored["pedals"]):
        assert abs(a["time"] - b["time"]) < 0.001
        assert a["value"] == b["value"]
    assert restored["meter"]["status"] == "unknown"
    assert "time_grid" not in restored
    assert subprocess.run(args, capture_output=True).returncode == 1
