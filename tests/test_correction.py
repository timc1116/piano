import copy

import pytest

from piano_assistant.annotations import annotate
from piano_assistant.constraints import constrain, source_reference
from piano_assistant.correction import apply_correction
from piano_assistant.model import read_json, write_json


@pytest.fixture
def piece():
    return {"schema_version": "1.0", "piece_id": "fixture", "version_id": "original",
            "parent_version": None, "duration_seconds": 4, "warnings": [],
            "source": {"path": "fixture.wav", "sha256": "a" * 64},
            "notes": [{"id": "a", "pitch": 60, "start": 0, "end": 1, "velocity": 80},
                      {"id": "b", "pitch": 64, "start": 1, "end": 2, "velocity": 80}],
            "pedals": [{"time": .1, "value": 127}], "tempo": {"status": "unknown", "bpm": None},
            "meter": {"status": "unknown", "value": None}, "engine": {"name": "fixture"}}


def plan(piece, *operations):
    return {"version": "1", "kind": "transcription_correction", "source": source_reference(piece),
            "operations": list(operations)}


def update(ident="a", **changes):
    return {"op": "update", "note_id": ident, "set": changes or {"pitch": 61}, "reason": "heard pitch"}


def add(start=2, end=3):
    return {"op": "add", "note_id": "new", "reason": "missed note",
            "set": {"pitch": 67, "velocity": 70, "start": start, "end": end}}


def test_roundtrip_atomic_counts_and_identity(piece, tmp_path):
    before = copy.deepcopy(piece)
    proposal = plan(piece, update(pitch=62, start=.1), {"op": "delete", "note_id": "b", "reason": "extra"}, add())
    result = apply_correction(piece, proposal)
    assert piece == before
    assert result["version_id"].startswith("correction-")
    assert result["parent_version"] == "original"
    assert result["pedals"] == piece["pedals"] and result["tempo"] == piece["tempo"]
    assert result["source"] == piece["source"]
    assert result["correction"]["operation_counts"] == dict(add=1, delete=1, pitch=1, start=1, end=0, velocity=0)
    assert result["correction"]["elapsed_seconds"] is None
    write_json(tmp_path / "piece.json", result)
    assert read_json(tmp_path / "piece.json") == result == apply_correction(piece, proposal)
    proposal["operations"][0]["set"]["pitch"] = 99
    assert result["notes"][0]["pitch"] == 62


@pytest.mark.parametrize("field,value", [("piece_id", "other"), ("version_id", "stale"), ("duration_seconds", 5)])
def test_wrong_source_rejected(piece, field, value):
    proposal = plan(piece, update())
    piece[field] = value
    with pytest.raises(ValueError, match="source mismatch"):
        apply_correction(piece, proposal)


@pytest.mark.parametrize("level", ["plan", "operation", "set"])
def test_unknown_fields_rejected(piece, level):
    proposal = plan(piece, update())
    target = proposal if level == "plan" else proposal["operations"][0]
    if level == "set":
        target = target["set"]
    target["unexpected"] = True
    with pytest.raises(ValueError):
        apply_correction(piece, proposal)


@pytest.mark.parametrize("operation", [update(), {"op": "delete", "note_id": "a", "reason": "extra"}])
def test_lock_applies_to_update_and_delete(piece, operation):
    piece = annotate(piece, {"version": "1", "status": "user_confirmed", "updates": [{"note_id": "a", "locked": True}]})
    with pytest.raises(ValueError, match="locked"):
        apply_correction(piece, plan(piece, operation))


@pytest.mark.parametrize("operation", [add(.5, 1.5), add(2, 3), update("b", end=2.5), update("a", start=.2)])
def test_range_checks_old_new_and_added_intervals(piece, operation):
    piece = constrain(piece, {"version": "1", "status": "user_confirmed", "source": source_reference(piece),
                              "preserve_roles": [], "editable_range": {"start": 1, "end": 2}})
    with pytest.raises(ValueError, match="editable_range"):
        apply_correction(piece, plan(piece, operation))


def test_late_failure_leaves_input_untouched(piece):
    before = copy.deepcopy(piece)
    with pytest.raises(ValueError):
        apply_correction(piece, plan(piece, update(), add(3, 9)))
    assert piece == before


@pytest.mark.parametrize("operations", [[update(), update()], [update("absent")], [update(pitch=60)], [add(), add()]])
def test_conflicts_missing_and_noop_rejected(piece, operations):
    with pytest.raises(ValueError):
        apply_correction(piece, plan(piece, *operations))


def test_deleted_annotations_removed_and_changed_labels_unconfirmed(piece):
    piece = annotate(piece, {"version": "1", "status": "user_confirmed", "updates": [
        {"note_id": ident, "role": {"value": "inner", "status": "user_confirmed"}} for ident in ("a", "b")]})
    result = apply_correction(piece, plan(piece, update(), {"op": "delete", "note_id": "b", "reason": "extra"}))
    assert len(result["annotations"]["notes"]) == 1
    assert result["annotations"]["notes"][0]["role"]["status"] == "candidate"


@pytest.mark.parametrize("changes", [{"start": True}, {"start": "1"}, {"end": float("nan")}, {"pitch": True}, {"velocity": 0}])
def test_invalid_numeric_types(piece, changes):
    with pytest.raises(ValueError):
        apply_correction(piece, plan(piece, update(**changes)))


def test_overlap_export_rejects_before_overwriting(piece, tmp_path):
    from piano_assistant.midi_io import validate_midi_export
    piece["notes"][1].update(pitch=60, start=.5, end=.8)
    before = copy.deepcopy(piece)
    destination = tmp_path / "protected.mid"
    destination.write_bytes(b"existing")
    with pytest.raises(ValueError, match="Overlapping"):
        validate_midi_export(piece)
    assert destination.read_bytes() == b"existing" and piece == before


def test_retrigger_export_preserves_timing(piece, tmp_path):
    from piano_assistant.midi_io import export_midi, import_midi
    piece["notes"][1]["pitch"] = 60
    path = tmp_path / "retrigger.mid"
    export_midi(piece, path)
    result = import_midi(path)
    assert [(n["start"], n["end"]) for n in result["notes"]] == [(0, 1), (1, 2)]


def test_correction_file_saved_and_source_immutable(piece, tmp_path):
    from piano_assistant.correction import correct_file
    source, proposal = tmp_path / "source.json", tmp_path / "plan.json"
    write_json(source, piece)
    write_json(proposal, plan(piece, update()))
    before = source.read_bytes()
    output = tmp_path / "result"
    correct_file(source, proposal, output)
    assert read_json(output / "piece.json")["version_id"].startswith("correction-")
    assert read_json(output / "comparison.json")["changes"]
    assert source.read_bytes() == before
    with pytest.raises(FileExistsError):
        correct_file(source, proposal, output)
