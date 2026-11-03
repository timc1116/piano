"""Source-bound transcription correction; never infers errors from harmony."""

import copy
import hashlib
import json
import math

from .annotations import invalidate_labels, locked_note_ids
from .constraints import check_edit, source_reference
from .model import validate_piece
from .protection import check_note_change, validate_transition


FIELDS = {"pitch", "start", "end", "velocity"}


def _values(changes):
    for key, value in changes.items():
        if key in {"pitch", "velocity"}:
            if type(value) is not int or not (0 if key == "pitch" else 1) <= value <= 127:
                raise ValueError("Invalid correction " + key)
        elif type(value) not in (int, float) or not math.isfinite(value):
            raise ValueError("Invalid correction time")


def apply_correction(piece, plan):
    return _apply_note_plan(piece, plan, "transcription_correction")


def _apply_note_plan(piece, plan, purpose):
    """Validate the entire operation on a copy before returning a new version.

    This core is not a project store or a human-reference approval mechanism.
    One operation per ID avoids order-dependent edit/delete combinations.
    """
    validate_piece(piece)
    if (not isinstance(plan, dict)
            or set(plan) != {"version", "kind", "source", "operations"}
            or plan["version"] != "1" or plan["kind"] != purpose):
        raise ValueError("Correction requires complete version 1 transcription_correction plan")
    if plan["source"] != source_reference(piece):
        raise ValueError("Correction source mismatch")
    operations = plan["operations"]
    if not isinstance(operations, list) or not operations:
        raise ValueError("Correction operations must be a nonempty list")
    result = copy.deepcopy(piece)
    notes = {n["id"]: n for n in result["notes"]}
    locks = locked_note_ids(piece)
    seen, deleted, relabel = set(), set(), set()
    counts = {"add": 0, "delete": 0, "pitch": 0, "start": 0, "end": 0, "velocity": 0}
    for operation in operations:
        if not isinstance(operation, dict):
            raise ValueError("Invalid correction operation")
        kind = operation.get("op")
        expected = {"op", "note_id", "reason"}
        if kind in {"add", "update"}:
            expected.add("set")
        if kind not in {"add", "update", "delete"} or set(operation) != expected:
            raise ValueError("Invalid correction operation fields")
        ident = operation["note_id"]
        if not isinstance(ident, str) or not ident or ident in seen:
            raise ValueError("Invalid or duplicate correction note_id")
        if not isinstance(operation["reason"], str) or not operation["reason"].strip():
            raise ValueError("Correction requires a reason")
        seen.add(ident)
        if kind == "add":
            if ident in notes:
                raise ValueError("Added note_id already exists")
            changes = operation["set"]
            if not isinstance(changes, dict) or set(changes) != FIELDS:
                raise ValueError("Added note requires pitch/start/end/velocity")
            _values(changes)
            note = {"id": ident, **copy.deepcopy(changes), "track": 0, "program": 0,
                    "origin": purpose, "confidence": None,
                    "activation_score": None, "velocity_source": "user_correction" if purpose == "transcription_correction" else "ai_proposal"}
            # Saved seconds ranges also apply to insertions.
            check_note_change(piece, None, note)
            notes[ident] = note
            counts["add"] += 1
        else:
            if ident not in notes:
                raise ValueError("Unknown correction note_id")
            if ident in locks:
                raise ValueError("Cannot correct locked note: " + ident)
            note = notes[ident]
            changes = operation.get("set", {})
            if kind == "update":
                if not isinstance(changes, dict) or not changes or not set(changes) <= FIELDS:
                    raise ValueError("Only pitch/start/end/velocity may be corrected")
                _values(changes)
                if all(note[key] == value for key, value in changes.items()):
                    raise ValueError("Correction update has no change")
            check_note_change(piece, note, None if kind == "delete" else {**note, **changes})
            if kind == "delete":
                del notes[ident]
                deleted.add(ident)
                counts["delete"] += 1
            else:
                for key, value in changes.items():
                    if note[key] != value:
                        counts[key] += 1
                        if key in {"pitch", "start", "end"}:
                            relabel.add(ident)
                note.update(copy.deepcopy(changes))
                note.update(origin=purpose, confidence=None, activation_score=None)
                if "velocity" in changes:
                    note["velocity_source"] = "user_correction" if purpose == "transcription_correction" else "ai_proposal"
    result["notes"] = sorted(notes.values(), key=lambda n: (n["start"], n["pitch"], n["id"]))
    if "annotations" in result:
        result["annotations"]["notes"] = [e for e in result["annotations"]["notes"]
                                          if e["note_id"] not in deleted]
    invalidate_labels(result, relabel)
    if counts["add"] or deleted or relabel:
        result.pop("notation_voices", None)
        result.pop("fingerings", None)
    fingerprint = hashlib.sha256(json.dumps({"piece": piece, "correction": plan},
                                             sort_keys=True, allow_nan=False).encode()).hexdigest()[:16]
    result["parent_version"] = piece["version_id"]
    result["version_id"] = ("correction-" if purpose == "transcription_correction" else "creative-") + fingerprint
    result["correction" if purpose == "transcription_correction" else "creative_edit"] = {"plan": copy.deepcopy(plan), "operation_counts": counts,
                            "elapsed_seconds": None, "human_reference_status": "not_verified"}
    return validate_transition(piece, result)


def correct_file(source, plan_file, output):
    from pathlib import Path
    from .model import read_json, write_json
    from .pipeline import save_artifacts
    from .revision import compare
    from .midi_io import validate_midi_export
    original = read_json(source)
    corrected = apply_correction(original, read_json(plan_file))
    validate_midi_export(corrected)
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    write_json(output / "status.json", {"state": "running"})
    try:
        result = save_artifacts(corrected, output)
        write_json(output / "comparison.json", compare(original, corrected))
        return result
    except Exception as exc:
        write_json(output / "status.json", {"state": "failed", "error": str(exc)})
        raise
