from piano_assistant.constraints import source_reference
import copy
import json

import pretty_midi
import pytest

from piano_assistant.analysis import analyze
from piano_assistant.midi_io import export_midi, import_midi
from piano_assistant.model import validate_piece
from piano_assistant.pipeline import run_analysis


@pytest.fixture
def piece(tmp_path):
    midi = pretty_midi.PrettyMIDI(initial_tempo=73, resolution=960)
    piano = pretty_midi.Instrument(0)
    piano.notes = [pretty_midi.Note(70, p, 0.2 + i * 2, 1.9 + i * 2)
                   for i, chord in enumerate([[48, 60, 64, 67], [45, 60, 64, 69]]) for p in chord]
    piano.control_changes = [pretty_midi.ControlChange(64, 127, 0.3), pretty_midi.ControlChange(64, 0, 3.95)]
    midi.instruments.append(piano)
    path = tmp_path / "input.mid"
    midi.write(str(path))
    return import_midi(path)


def test_seconds_and_pedal_roundtrip(piece, tmp_path):
    piece["meter"] = {"status": "unknown", "value": None}
    path = tmp_path / "roundtrip.mid"
    export_midi(piece, path)
    restored = import_midi(path)
    for a, b in zip(piece["notes"], restored["notes"]):
        assert a["pitch"] == b["pitch"]
        assert a["velocity"] == b["velocity"]
        assert abs(a["start"] - b["start"]) < 0.001
        assert abs(a["end"] - b["end"]) < 0.001
    assert [p["value"] for p in restored["pedals"]] == [127, 0]
    assert restored["tempo"]["bpm"] is None
    assert restored["meter"]["status"] == "unknown"


def test_chord_and_uncertainty(piece):
    piece["notes"][0]["activation_score"] = 0.35
    result = analyze(piece)
    assert result["segments"][0]["chord_candidates"][0]["symbol"] == "C"
    assert result["segments"][1]["chord_candidates"][0]["symbol"] == "Am"
    assert result["review_flags"][0]["kind"] == "transcription_review"
    assert result["review_flags"][0]["note_ids"] == [piece["notes"][0]["id"]]
    assert all(s["measure"] is None for s in result["segments"])


def test_single_note_and_silence_do_not_invent_harmony(piece):
    piece["notes"] = piece["notes"][:1]
    result = analyze(piece)
    assert result["key"]["status"] == "unknown"
    assert result["segments"][0]["chord_candidates"] == []
    piece["notes"] = []
    result = analyze(piece)
    assert result["segments"] == []
    assert result["review_flags"][0]["kind"] == "no_notes"


@pytest.mark.parametrize("field,value", [("pitch", 128), ("start", -1), ("end", float("nan")), ("velocity", 0), ("confidence", 1.2)])
def test_invalid_notes_rejected(piece, field, value):
    piece["notes"][0][field] = value
    with pytest.raises(ValueError):
        validate_piece(piece)


def test_duplicate_ids_rejected(piece):
    piece["notes"][1]["id"] = piece["notes"][0]["id"]
    with pytest.raises(ValueError):
        validate_piece(piece)


def test_pipeline_preserves_source_and_does_not_overwrite(piece, tmp_path):
    source = tmp_path / "piece.json"
    source.write_text(json.dumps(piece), encoding="utf-8")
    before = source.read_bytes()
    output = tmp_path / "analysis"
    summary = run_analysis(source, output)
    assert summary["notes"] == 8
    assert json.loads((output / "status.json").read_text())["creative_critique"] == "pending_agent"
    assert source.read_bytes() == before
    assert (output / "transcription.mid").is_file()
    with pytest.raises(FileExistsError):
        run_analysis(source, output)


def test_analysis_does_not_mutate_piece(piece):
    original = copy.deepcopy(piece)
    analyze(piece)
    assert piece == original


def test_revision_is_immutable_and_preserves_locked_notes(piece):
    from piano_assistant.revision import apply_edits, compare
    before = copy.deepcopy(piece)
    plan = {"locked_note_ids": [piece["notes"][3]["id"]], "edits": [{"note_id": piece["notes"][0]["id"], "set": {"pitch": 36}}]}
    revised = apply_edits(piece, {**(plan), "source": source_reference(piece)})
    assert piece == before
    assert revised["notes"][3] == before["notes"][3]
    assert revised["parent_version"] == "original"
    assert len(compare(piece, revised)["changes"]) == 1
    assert revised["notes"][0]["activation_score"] is None
    plan["edits"][0]["note_id"] = piece["notes"][3]["id"]
    with pytest.raises(ValueError, match="locked"):
        apply_edits(piece, {**(plan), "source": source_reference(piece)})
