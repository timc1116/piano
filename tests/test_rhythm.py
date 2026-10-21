import copy

import pytest

from piano_assistant.analysis import analyze
from piano_assistant.model import new_piece, read_json, write_json
from piano_assistant.pipeline import run_analysis
from piano_assistant.report import critique_context, report_markdown
from piano_assistant.time_grid import confirm_grid


@pytest.fixture
def piece(tmp_path):
    source = tmp_path / "source"
    source.write_bytes(b"rhythm fixture")
    result = new_piece(source, "fixture", 8)
    for i, (start, end) in enumerate([(0.25, 0.5), (1, 2), (1, 1.5), (1.5, 2.5), (3, 4), (7, 7.5)]):
        result["notes"].append({"id": "n%d" % i, "pitch": 60, "velocity": 80,
                                "start": start, "end": end, "confidence": None,
                                "activation_score": None, "velocity_source": "fixture"})
    result["pedals"] = [{"time": 0, "value": 127}, {"time": 8, "value": 0}]
    return result


@pytest.fixture
def grid():
    return {"version": "1", "status": "user_confirmed", "origin_seconds": 0.5,
            "tempo_map": [{"beat": 0, "bpm": 120}, {"beat": 5, "bpm": 60}],
            "meter_map": [{"bar": 1, "numerator": 4, "denominator": 4},
                          {"bar": 3, "numerator": 6, "denominator": 8}], "pickup_quarters": 1}


def test_union_gaps_not_pedal_silence_and_no_mutation(piece):
    before = copy.deepcopy(piece)
    result = analyze(piece)
    assert piece == before
    gaps = result["rhythm"]["rest_candidates"]
    assert [(g["start"], g["end"], g["kind"]) for g in gaps] == [
        (0, 0.25, "leading"), (0.5, 1, "internal"), (2.5, 3, "internal"),
        (4, 7, "internal"), (7.5, 8, "trailing")]
    assert all(g["location"]["start"]["position"] is None for g in gaps)
    assert "踏板" in report_markdown(piece, result)
    assert "rhythm.rest_candidates" in critique_context(piece, result)


def test_density_polyphony_boundaries_and_partial_window(piece):
    piece["duration_seconds"] = 8.5
    piece["notes"][-1].update(start=8, end=8.5)
    windows = analyze(piece)["rhythm"]["density_windows"]
    assert windows[0]["note_onset_count"] == 4
    assert windows[0]["distinct_onset_count"] == 3
    assert windows[0]["notes_per_second"] == 2
    assert windows[-1]["note_ids"] == ["n5"]
    assert windows[-1]["notes_per_second"] == 2
    assert sum(w["note_onset_count"] for w in windows) == len(piece["notes"])


def test_positions_pickup_tempo_meter_and_pre_origin(piece, grid):
    result = analyze(confirm_grid(piece, grid))
    positions = {n["note_id"]: n["location"] for n in result["rhythm"]["note_locations"]}
    assert positions["n0"]["start"]["status"] == "before_grid_origin"
    assert positions["n0"]["end"]["position"] == {"bar": 0, "beat_in_bar": 1}
    assert positions["n1"]["start"]["position"] == {"bar": 1, "beat_in_bar": 1}
    assert positions["n4"]["start"]["position"] == {"bar": 2, "beat_in_bar": 1}
    assert positions["n5"]["end"]["position"] == {"bar": 3, "beat_in_bar": 2}
    assert [s["measure"] for s in result["segments"]] == [None, 1, 1, 2, 3]
    assert all("location" in f for f in result["review_flags"])
    assert all("location" in o for m in result["motif_candidates"] for o in m["occurrences"])


def test_unknown_meter_only_seconds_in_report(piece, grid):
    grid.update(meter_map=[], pickup_quarters=0)
    confirmed = confirm_grid(piece, grid)
    result = analyze(confirmed)
    location = result["rhythm"]["note_locations"][1]["location"]["start"]
    assert location["beat"] == 1
    assert location["position"] is None
    assert location["status"] == "meter_unknown"
    assert all(s["measure"] is None for s in result["segments"])
    assert "仅秒级位置" in report_markdown(confirmed, result)


@pytest.mark.parametrize("duration", [0, 3])
def test_empty_and_zero_duration(piece, duration):
    piece.update(notes=[], pedals=[], duration_seconds=duration)
    rhythm = analyze(piece)["rhythm"]
    assert len(rhythm["rest_candidates"]) == (1 if duration else 0)
    if duration:
        assert rhythm["rest_candidates"][0]["kind"] == "whole_piece"
    assert all(w["notes_per_second"] == 0 for w in rhythm["density_windows"])


def test_touching_notes_no_gap_and_exact_window_edge(piece):
    piece.update(notes=piece["notes"][:2], pedals=[], duration_seconds=4)
    piece["notes"][0].update(start=0, end=2)
    piece["notes"][1].update(start=2, end=4)
    rhythm = analyze(piece)["rhythm"]
    assert rhythm["rest_candidates"] == []
    assert [w["note_ids"] for w in rhythm["density_windows"]] == [["n0"], ["n1"]]


def test_reconfirmation_recomputes_and_saved_roundtrip(piece, grid, tmp_path):
    original = copy.deepcopy(piece)
    first = confirm_grid(piece, grid)
    grid["origin_seconds"] = 0
    second = confirm_grid(first, grid)
    old = analyze(first)["rhythm"]["note_locations"]
    new = analyze(second)["rhythm"]["note_locations"]
    assert old != new
    assert new[0]["location"]["start"]["position"] == {"bar": 0, "beat_in_bar": 1.5}
    outputs = []
    for i, value in enumerate((piece, first, second)):
        source = tmp_path / ("v%d.json" % i)
        write_json(source, value)
        output = tmp_path / ("out%d" % i)
        run_analysis(source, output)
        assert read_json(output / "piece.json") == value
        assert read_json(output / "analysis.json") == analyze(value)
        assert not list(output.glob("*.mid"))
        status = read_json(output / "status.json")
        assert status['state'] == 'analysis_only'
        outputs.append(status['midi'])
    assert outputs[0] == outputs[1] == outputs[2]
    assert 'Overlapping' in outputs[0]['error']
    assert piece == original
    assert second["notes"] == piece["notes"]
    assert second["pedals"] == piece["pedals"]


def test_candidate_rejected(piece, grid):
    grid["status"] = "candidate"
    piece["time_grid"] = grid
    with pytest.raises(ValueError, match="unconfirmed"):
        analyze(piece)
