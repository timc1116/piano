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
    # Process key, value from changes.items().
    for key, value in changes.items():
        # Handle the case where key in {'pitch', 'velocity'}.
        if key in {"pitch", "velocity"}:
            if type(value) is not int or not (0 if key == "pitch" else 1) <= value <= 127:
                raise ValueError("Invalid correction " + key)
        elif type(value) not in (int, float) or not math.isfinite(value):
            raise ValueError("Invalid correction time")


# Apply correction.
def apply_correction(piece, plan):
    return _apply_note_plan(piece, plan, "transcription_correction")


# Apply note plan.
def _apply_note_plan(piece, plan, purpose):
    """Validate the entire operation on a copy before returning a new version.

    This core is not a project store or a human-reference approval mechanism.
    One operation per ID avoids order-dependent edit/delete combinations.
    """
    # Validate piece.
    validate_piece(piece)
    if (not isinstance(plan, dict)
            or set(plan) != {"version", "kind", "source", "operations"}
            or plan["version"] != "1" or plan["kind"] != purpose):
        raise ValueError("Correction requires complete version 1 transcription_correction plan")
    # Reject this input when plan['source'] != source_reference(piece).
    if plan["source"] != source_reference(piece):
        raise ValueError("Correction source mismatch")
    # Read operations from plan['operations'].
    operations = plan["operations"]
    # Reject this input when not isinstance(operations, list) or not operations.
    if not isinstance(operations, list) or not operations:
        raise ValueError("Correction operations must be a nonempty list")
    # Use deepcopy on copy to compute result.
    result = copy.deepcopy(piece)
    # Index the selected entries as notes.
    notes = {n["id"]: n for n in result["notes"]}
    # Use locked note ids to compute locks.
    locks = locked_note_ids(piece)
    seen, deleted, relabel = set(), set(), set()
    counts = {"add": 0, "delete": 0, "pitch": 0, "start": 0, "end": 0, "velocity": 0}
    # Process operation from operations.
    for operation in operations:
        # Reject this input when not isinstance(operation, dict).
        if not isinstance(operation, dict):
            raise ValueError("Invalid correction operation")
        # Look up 'op' on operation for kind.
        kind = operation.get("op")
        expected = {"op", "note_id", "reason"}
        # Handle the case where kind in {'add', 'update'}.
        if kind in {"add", "update"}:
            # Collect 'set' in expected.
            expected.add("set")
        if kind not in {"add", "update", "delete"} or set(operation) != expected:
            raise ValueError("Invalid correction operation fields")
        ident = operation["note_id"]
        # Reject this input when not isinstance(ident, str) or not ident or ident in seen.
        if not isinstance(ident, str) or not ident or ident in seen:
            raise ValueError("Invalid or duplicate correction note_id")
        if not isinstance(operation["reason"], str) or not operation["reason"].strip():
            raise ValueError("Correction requires a reason")
        # Collect ident in seen.
        seen.add(ident)
        # Handle the case where kind == 'add'.
        if kind == "add":
            # Reject this input when ident in notes.
            if ident in notes:
                raise ValueError("Added note_id already exists")
            changes = operation["set"]
            # Reject this input when not isinstance(changes, dict) or set(changes) != FIELDS.
            if not isinstance(changes, dict) or set(changes) != FIELDS:
                raise ValueError("Added note requires pitch/start/end/velocity")
            # Values.
            _values(changes)
            note = {"id": ident, **copy.deepcopy(changes), "track": 0, "program": 0,
                    "origin": purpose, "confidence": None,
                    "activation_score": None, "velocity_source": "user_correction" if purpose == "transcription_correction" else "ai_proposal"}
            # Saved seconds ranges also apply to insertions.
            check_note_change(piece, None, note)
            notes[ident] = note
            counts["add"] += 1
        else:
            # Reject this input when ident not in notes.
            if ident not in notes:
                raise ValueError("Unknown correction note_id")
            # Reject this input when ident in locks.
            if ident in locks:
                raise ValueError("Cannot correct locked note: " + ident)
            note = notes[ident]
            # Look up 'set' on operation for changes.
            changes = operation.get("set", {})
            # Handle the case where kind == 'update'.
            if kind == "update":
                if not isinstance(changes, dict) or not changes or not set(changes) <= FIELDS:
                    raise ValueError("Only pitch/start/end/velocity may be corrected")
                # Values.
                _values(changes)
                # Reject this input when all((note[key] == value for (key, value) in changes.items())).
                if all(note[key] == value for key, value in changes.items()):
                    raise ValueError("Correction update has no change")
            # Check note change.
            check_note_change(piece, note, None if kind == "delete" else {**note, **changes})
            # Handle the case where kind == 'delete'.
            if kind == "delete":
                del notes[ident]
                # Collect ident in deleted.
                deleted.add(ident)
                counts["delete"] += 1
            else:
                # Process key, value from changes.items().
                for key, value in changes.items():
                    # Handle the case where note[key] != value.
                    if note[key] != value:
                        counts[key] += 1
                        # Handle the case where key in {'pitch', 'start', 'end'}.
                        if key in {"pitch", "start", "end"}:
                            # Collect ident in relabel.
                            relabel.add(ident)
                # Merge these entries into note.
                note.update(copy.deepcopy(changes))
                # Merge these entries into note.
                note.update(origin=purpose, confidence=None, activation_score=None)
                # Handle the case where 'velocity' in changes.
                if "velocity" in changes:
                    # Choose note['velocity_source'] based on purpose == 'transcription_correction'.
                    note["velocity_source"] = "user_correction" if purpose == "transcription_correction" else "ai_proposal"
    # Order the entries for result['notes'].
    result["notes"] = sorted(notes.values(), key=lambda n: (n["start"], n["pitch"], n["id"]))
    # Handle the case where 'annotations' in result.
    if "annotations" in result:
        # Collect the selected entries as result['annotations']['notes'].
        result["annotations"]["notes"] = [e for e in result["annotations"]["notes"]
                                          if e["note_id"] not in deleted]
    # Invalidate labels.
    invalidate_labels(result, relabel)
    # Handle the case where counts['add'] or deleted or relabel.
    if counts["add"] or deleted or relabel:
        # Pop on result.
        result.pop("notation_voices", None)
        # Pop on result.
        result.pop("fingerings", None)
    fingerprint = hashlib.sha256(json.dumps({"piece": piece, "correction": plan},
                                             sort_keys=True, allow_nan=False).encode()).hexdigest()[:16]
    result["parent_version"] = piece["version_id"]
    # Combine the values for result['version_id'].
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
    # Use read json to compute original.
    original = read_json(source)
    # Use apply correction to compute corrected.
    corrected = apply_correction(original, read_json(plan_file))
    # Validate midi export.
    validate_midi_export(corrected)
    # Use path to compute output.
    output = Path(output)
    # Mkdir on output.
    output.mkdir(parents=True, exist_ok=False)
    # Write json.
    write_json(output / "status.json", {"state": "running"})
    try:
        # Use save artifacts to compute result.
        result = save_artifacts(corrected, output)
        # Write json.
        write_json(output / "comparison.json", compare(original, corrected))
        return result
    except Exception as exc:
        # Write json.
        write_json(output / "status.json", {"state": "failed", "error": str(exc)})
        raise
