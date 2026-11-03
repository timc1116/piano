import copy
import wave

import pytest

from piano_assistant import project_store
from piano_assistant.constraints import source_reference
from piano_assistant.correction import apply_correction
from piano_assistant.fingering import confirm_fingerings, fingering_candidates
from piano_assistant.annotations import annotate
from piano_assistant.midi_io import export_midi
from piano_assistant.model import sha256, write_json
from piano_assistant.notation_voices import confirm_notation_voices
from tests.test_musicxml_io import notation_piece


def prepared_piece():
    return confirm_notation_voices(notation_piece(), dict(
        version="1", status="user_confirmed", voices=[
            dict(id="rh", hand="right", note_ids=["rh-c", "rh-e", "rh-g"]),
            dict(id="lh", hand="left", note_ids=["lh-c"])]))


def confirmation(piece, rows):
    return dict(version="1", status="user_confirmed", source=source_reference(piece), notes=rows)


def test_candidates_are_bounded_read_only_and_never_confirmed():
    piece = prepared_piece()
    before = copy.deepcopy(piece)
    result = fingering_candidates(piece, 4)
    assert piece == before
    assert result["status"] == "candidate" and 1 <= len(result["candidates"]) <= 4
    assert "not recommendations" in result["limitations"][0]
    assert result["descriptive_attack_span_semitones"] == {"left": 0, "right": 4}
    with pytest.raises(ValueError, match="unconfirmed"):
        confirm_fingerings(piece, result)


def test_explicit_complete_confirmation_is_separate_and_source_bound():
    piece = prepared_piece()
    rows = fingering_candidates(piece, 1)["candidates"][0]["notes"]
    saved = confirm_fingerings(piece, confirmation(piece, rows))
    assert saved["fingerings"]["status"] == "user_confirmed"
    assert saved["parent_version"] == piece["version_id"]
    assert saved["notes"] == piece["notes"] and saved["pedals"] == piece["pedals"]
    stale = confirmation(piece, rows)
    stale["source"]["version_id"] = "stale"
    with pytest.raises(ValueError, match="source mismatch"):
        confirm_fingerings(piece, stale)
    incomplete = confirmation(piece, rows[:-1])
    with pytest.raises(ValueError, match="exactly one"):
        confirm_fingerings(piece, incomplete)


def test_overlap_conflict_and_note_change_invalidation():
    piece = prepared_piece()
    rows = fingering_candidates(piece, 1)["candidates"][0]["notes"]
    by_id = {row["note_id"]: row for row in rows}
    by_id["rh-e"]["finger"] = by_id["rh-c"]["finger"]
    with pytest.raises(ValueError, match="overlapping"):
        confirm_fingerings(piece, confirmation(piece, rows))
    rows = fingering_candidates(piece, 1)["candidates"][0]["notes"]
    saved = confirm_fingerings(piece, confirmation(piece, rows))
    plan = dict(version="1", kind="transcription_correction", source=source_reference(saved),
                operations=[dict(op="update", note_id="rh-g", set=dict(pitch=69), reason="fixture")])
    changed = apply_correction(saved, plan)
    assert "fingerings" not in changed


def test_hand_change_invalidates_but_role_change_preserves_confirmation():
    piece = prepared_piece()
    rows = fingering_candidates(piece, 1)["candidates"][0]["notes"]
    saved = confirm_fingerings(piece, confirmation(piece, rows))
    role_only = annotate(saved, dict(version="1", status="user_confirmed", updates=[dict(
        note_id="rh-g", role=dict(value="inner", status="user_confirmed"))]))
    assert role_only["fingerings"] == saved["fingerings"]
    hand_change = annotate(role_only, dict(version="1", status="user_confirmed", updates=[dict(
        note_id="rh-g", hand=dict(value="left", status="user_confirmed"))]))
    assert "fingerings" not in hand_change


def test_project_fingering_transaction_replays_and_preserves_midi(tmp_path):
    audio = tmp_path / "synthetic.wav"
    with wave.open(str(audio), "wb") as stream:
        stream.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
        stream.writeframes(b"\0\0" * 8000 * 2)
    piece = prepared_piece()
    piece["version_id"], piece["parent_version"] = "original", None
    piece["source"] = {"path": str(audio.resolve()), "sha256": sha256(audio)}
    piece_path, midi = tmp_path / "piece.json", tmp_path / "piece.mid"
    write_json(piece_path, piece)
    export_midi(piece, midi)
    project = tmp_path / "synthetic.piano"
    binding = dict(recording_sha256=sha256(audio), input_sha256=sha256(audio),
                   start_seconds=0, end_seconds=2)
    project_store.create_project(project, audio, audio, piece_path, midi, binding)
    before = project_store.inspect_project(project)
    rows = fingering_candidates(piece, 1)["candidates"][0]["notes"]
    result = project_store.confirm_fingerings_project(project, confirmation(piece, rows), 0)
    saved = project_store.read_version(project)
    after = project_store.inspect_project(project)
    assert result["comparison"]["changes"] == [] and result["revision"] == 1
    assert after["history"][-1]["action"] == "fingering"
    assert after["versions"][-1]["kind"] == "fingering"
    assert before["versions"][0]["midi_hash"] == after["versions"][-1]["midi_hash"]
    project_store.restore_project(project, piece["version_id"], 1)
    project_store.restore_project(project, saved["version_id"], 2)
    assert project_store.read_version(project) == saved
