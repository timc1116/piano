from piano_assistant.constraints import source_reference
import copy

import pretty_midi
import pytest

from piano_assistant.annotations import annotate, empty_annotation, locked_note_ids
from piano_assistant.analysis import analyze
from piano_assistant.midi_io import import_midi, export_midi
from piano_assistant.model import read_json, write_json, validate_piece
from piano_assistant.pipeline import run_analysis
from piano_assistant.report import report_markdown, critique_context
from piano_assistant.revision import apply_edits, compare
from piano_assistant.time_grid import confirm_grid


@pytest.fixture
def piece(tmp_path):
    midi = pretty_midi.PrettyMIDI()
    piano = pretty_midi.Instrument(0)
    piano.notes = [pretty_midi.Note(80, pitch, i * 0.5, i * 0.5 + 0.4)
                   for i, pitch in enumerate((72, 48, 60))]
    piano.control_changes = [pretty_midi.ControlChange(64, 127, 0), pretty_midi.ControlChange(64, 0, 1.5)]
    midi.instruments.append(piano)
    path = tmp_path / "input.mid"
    midi.write(str(path))
    return import_midi(path)


def plan(*updates):
    return {"version": "1", "status": "user_confirmed", "updates": list(updates)}


def label(value, status="user_confirmed"):
    return {"value": value, "status": status}


def edit(ident, **changes):
    return {"edits": [{"note_id": ident, "set": changes}]}


def test_labels_independent_sparse_immutable_and_deterministic(piece):
    before = copy.deepcopy(piece)
    proposal = plan({"note_id": "n000000", "role": label("melody"), "hand": label("left", "candidate"), "locked": True},
                    {"note_id": "n000001", "role": label("bass"), "hand": label("right")},
                    {"note_id": "n000002", "role": label("inner", "candidate")})
    result = annotate(piece, proposal)
    assert piece == before and "annotations" not in piece
    assert result == annotate(piece, proposal)
    for key in ("notes", "pedals", "source", "engine", "tempo", "meter", "duration_seconds"):
        assert result[key] == before[key]
    assert result["parent_version"] == piece["version_id"]
    assert locked_note_ids(result) == {"n000000"}
    assert result["annotations"]["notes"][0]["hand"]["status"] == "candidate"
    proposal["updates"][0]["role"]["value"] = "bass"
    assert result["annotations"]["notes"][0]["role"]["value"] == "melody"
    delta = compare(piece, result)
    assert delta["changes"] == [] and delta["annotations_change"]["before"] is None
    # Confirmation and locking are separate; a confirmed, unlocked label is editable.
    changed = apply_edits(result, {**(edit("n000001", pitch=49)), "source": source_reference(result)})
    assert changed["annotations"]["notes"][1]["role"] == label("bass", "candidate")


@pytest.mark.parametrize("changes", [{"pitch": 73}, {"start": 0.1}, {"end": 0.3}, {"velocity": 81}])
def test_locks_survive_json_reanalysis_grid_and_revision(piece, tmp_path, changes):
    saved = annotate(piece, plan({"note_id": "n000000", "locked": True}))
    path = tmp_path / "saved.json"
    write_json(path, saved)
    run_analysis(path, tmp_path / "reload")
    loaded = read_json(tmp_path / "reload/piece.json")
    assert loaded == saved
    loaded = confirm_grid(loaded, {"version": "1", "status": "user_confirmed", "origin_seconds": 0,
                                  "tempo_map": [{"beat": 0, "bpm": 120}], "meter_map": [], "pickup_quarters": 0})
    revised = apply_edits(loaded, {**(edit("n000001", velocity=90)), "source": source_reference(loaded)})
    assert revised["annotations"] == saved["annotations"]
    for locks in (None, []):
        attempted = edit("n000000", **changes)
        if locks is not None:
            attempted["locked_note_ids"] = locks
        with pytest.raises(ValueError, match="locked"):
            apply_edits(revised, {**(attempted), "source": source_reference(revised)})
    assert revised["notes"][0] == piece["notes"][0]


def test_explicit_unlock_and_label_correction_do_not_edit_events(piece):
    locked = annotate(piece, plan({"note_id": "n000000", "role": label("melody"), "locked": True}))
    with pytest.raises(ValueError, match="locked"):
        annotate(locked, plan({"note_id": "n000000", "role": label("inner")}))
    with pytest.raises(ValueError, match="locked"):
        annotate(locked, plan({"note_id": "n000000", "role": label("inner"), "locked": False}))
    unlocked = annotate(locked, plan({"note_id": "n000000", "locked": False}))
    corrected = annotate(unlocked, plan({"note_id": "n000000", "role": label("inner")}))
    assert locked_note_ids(corrected) == set()
    assert corrected["notes"] == piece["notes"]
    unlocked = annotate(corrected, plan({"note_id": "n000000", "locked": False}))
    assert unlocked["annotations"]["notes"][0]["role"] == label("inner")
    assert unlocked["parent_version"] == corrected["version_id"]
    apply_edits(unlocked, {**(edit("n000000", pitch=73)), "source": source_reference(unlocked)})
    cleared = annotate(unlocked, plan({"note_id": "n000000", "role": label(None, "unknown")}))
    assert cleared["annotations"]["notes"][0]["role"]["value"] is None
    assert locked_note_ids(locked) == {"n000000"}


def test_legacy_plan_locks_persist_and_union(piece):
    initial = annotate(piece, plan({"note_id": "n000000", "locked": True}))
    proposal = edit("n000002", velocity=91)
    proposal["locked_note_ids"] = ["n000001"]
    revised = apply_edits(initial, {**(proposal), "source": source_reference(initial)})
    assert locked_note_ids(revised) == {"n000000", "n000001"}
    with pytest.raises(ValueError, match="locked"):
        apply_edits(revised, {**(edit("n000001", pitch=49)), "source": source_reference(revised)})
    assert locked_note_ids(initial) == {"n000000"}


@pytest.mark.parametrize("value", ["n000001", ["bad"], ["n000001", "n000001"], [True], None])
def test_invalid_legacy_locks_rejected(piece, value):
    proposal = edit("n000002", velocity=91)
    proposal["locked_note_ids"] = value
    with pytest.raises(ValueError):
        apply_edits(piece, {**(proposal), "source": source_reference(piece)})


@pytest.mark.parametrize("changes,status", [({"pitch": 73}, "candidate"), ({"start": 0.1}, "candidate"),
                                            ({"end": 0.3}, "candidate"), ({"velocity": 81}, "user_confirmed"),
                                            ({"pitch": 72}, "user_confirmed")])
def test_label_invalidation_only_for_changed_pitch_or_time(piece, changes, status):
    tagged = annotate(piece, plan({"note_id": "n000000", "role": label("melody"), "hand": label("right")},
                                  {"note_id": "n000001", "role": label("bass")}))
    revised = apply_edits(tagged, {**(edit("n000000", **changes)), "source": source_reference(tagged)})
    entry = revised["annotations"]["notes"][0]
    assert entry["role"] == label("melody", status)
    assert entry["hand"] == label("right", status)
    assert revised["annotations"]["notes"][1] == tagged["annotations"]["notes"][1]
    assert tagged["annotations"]["notes"][0]["role"]["status"] == "user_confirmed"


@pytest.mark.parametrize("proposal", [
    None, {}, {"version": "1", "status": "candidate", "updates": [{"note_id": "n000000", "locked": False}]},
    plan(), plan({"note_id": "missing", "locked": True}),
    plan({"note_id": "n000000", "locked": True}, {"note_id": "n000000", "locked": False}),
    plan({"note_id": "n000000"}), plan({"note_id": "n000000", "pitch": 75}),
    plan({"note_id": "n000000", "locked": 1}), plan({"note_id": "n000000", "role": None}),
    plan({"note_id": "n000000", "role": label("melody", "unknown")}),
    plan({"note_id": "n000000", "role": label(None)}),
    plan({"note_id": "n000000", "role": label("highest")}),
    plan({"note_id": "n000000", "hand": label("both")}),
    plan({"note_id": "n000000", "hand": label("left", "automatic")}),
])
def test_bad_annotation_plan_atomic(piece, proposal):
    original = copy.deepcopy(piece)
    with pytest.raises(ValueError):
        annotate(piece, proposal)
    assert piece == original


@pytest.mark.parametrize("data", [None, {}, {"version": "2", "notes": []}, {"version": "1", "notes": {}},
                                      {"version": "1", "notes": [empty_annotation("missing")]},
                                      {"version": "1", "notes": [empty_annotation("n000000")] * 2},
                                      {"version": "1", "notes": [{"note_id": "n000000"}]}])
def test_saved_annotations_are_validated(piece, data):
    piece["annotations"] = data
    with pytest.raises(ValueError):
        validate_piece(piece)


def test_analysis_report_midi_and_old_compatibility(piece, tmp_path):
    assert "annotations" not in analyze(piece)
    tagged = annotate(piece, plan({"note_id": "n000000", "role": label("melody"), "locked": True}))
    result = analyze(tagged)
    assert result["annotations"] == tagged["annotations"]
    assert all(not entry["confirmed"] for entry in result["outer_voice_candidates"])
    text = report_markdown(tagged, result)
    assert "melody / user_confirmed" in text and "n000000" in text
    assert "locked=true" in critique_context(tagged, result)
    result["annotations"]["notes"][0]["locked"] = False
    assert locked_note_ids(tagged) == {"n000000"}
    for name, obj in (("old", piece), ("tagged", tagged)):
        export_midi(obj, tmp_path / (name + ".mid"))
    assert (tmp_path / "old.mid").read_bytes() == (tmp_path / "tagged.mid").read_bytes()
    assert "annotations" not in import_midi(tmp_path / "tagged.mid")


def test_revision_accepts_legacy_note_without_velocity_source(piece):
    del piece["notes"][0]["velocity_source"]
    revised = apply_edits(piece, {**(edit("n000000", pitch=73)), "source": source_reference(piece)})
    assert "velocity_source" not in revised["notes"][0]
    velocity_edit = apply_edits(revised, {**(edit("n000000", velocity=85)), "source": source_reference(revised)})
    assert velocity_edit["notes"][0]["velocity_source"] == "explicit_revision"
