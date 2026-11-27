"""User-owned editing permissions and independent before/after validation."""

import copy
import hashlib
import json

from .constraints import _range, source_reference


FIELDS = {"version", "status", "source", "mode", "selection", "allowed_range",
          "included_notes", "locked_note_ids", "locked_ranges"}
# Assemble the tuple for sound fields.
SOUND_FIELDS = ("pitch", "start", "end", "velocity", "track", "program")


def contains(interval, note):
    return interval["start"] <= note["start"] < note["end"] <= interval["end"]


def overlaps(interval, note):
    return note["start"] < interval["end"] and interval["start"] < note["end"]


# Validate protection.
def validate_protection(data, piece):
    """Validate the saved permissions layer against one exact Piece version.

    ``selection`` expresses focus, while ``allowed_range`` is the actual edit
    boundary. Only explicitly captured boundary-crossing notes may extend the
    latter; note locks and locked ranges remain independent restrictions.
    """
    if (not isinstance(data, dict) or set(data) != FIELDS or data["version"] != "1"
            or data["status"] != "user_confirmed" or data["mode"] not in ("Strict", "Adjacent", "Free")):
        raise ValueError("Invalid protection fields or mode")
    source = data["source"]
    if (not isinstance(source, dict) or set(source) != {"piece_id", "version_id", "sha256"}
            or source["piece_id"] != piece["piece_id"]
            or any(not isinstance(v, str) or not v for v in source.values())
            or len(source["sha256"]) != 64 or any(c not in "0123456789abcdef" for c in source["sha256"])):
        raise ValueError("Invalid protection source")
    # Process key from ('selection', 'allowed_range').
    for key in ("selection", "allowed_range"):
        # Handle a missing data[key].
        if data[key] is None:
            raise ValueError("Explicit selection and allowed_range required")
        # Range.
        _range(data[key], piece["duration_seconds"])
    selected, allowed = data["selection"], data["allowed_range"]
    # Reject this input when not contains(allowed, selected).
    if not contains(allowed, selected):
        raise ValueError("Allowed range must contain selection")
    # Reject this input when data['mode'] == 'Strict' and allowed != selected.
    if data["mode"] == "Strict" and allowed != selected:
        raise ValueError("Strict allowed range must equal selection")
    if data["mode"] == "Free" and allowed != {"start": 0, "end": piece["duration_seconds"]}:
        raise ValueError("Free allowed range must equal current piece")
    # Deduplicate entries for ids.
    ids = {n["id"] for n in piece["notes"]}
    locks = data["locked_note_ids"]
    if (not isinstance(locks, list) or any(not isinstance(i, str) or i not in ids for i in locks)
            or len(set(locks)) != len(locks)):
        raise ValueError("Invalid locked_note_ids")
    # Reject this input when not isinstance(data['locked_ranges'], list).
    if not isinstance(data["locked_ranges"], list):
        raise ValueError("Invalid locked_ranges")
    # Process interval from data['locked_ranges'].
    for interval in data["locked_ranges"]:
        # Handle a missing interval.
        if interval is None:
            raise ValueError("Invalid locked range")
        # Range.
        _range(interval, piece["duration_seconds"])
    # Reject this input when not isinstance(data['included_notes'], list).
    if not isinstance(data["included_notes"], list):
        raise ValueError("Invalid included_notes")
    # Snapshot seen as a set.
    seen = set()
    # Process note from data['included_notes'].
    for note in data["included_notes"]:
        if (not isinstance(note, dict) or set(note) != {"id", "start", "end"}
                or not isinstance(note["id"], str) or not note["id"] or note["id"] in seen):
            raise ValueError("Invalid included note")
        # Collect note['id'] in seen.
        seen.add(note["id"])
        # Range.
        _range({k: note[k] for k in ("start", "end")}, piece["duration_seconds"])
        # Reject this input when not overlaps(allowed, note) or contains(allowed, note).
        if not overlaps(allowed, note) or contains(allowed, note):
            raise ValueError("Only boundary-crossing notes may be explicitly included")
    return data


def protect(piece, plan):
    """Attach an explicitly confirmed permission layer to a derived Piece version."""
    from .model import validate_piece
    # Validate piece.
    validate_piece(piece)
    # Validate protection.
    validate_protection(plan, piece)
    # Reject this input when plan['source'] != source_reference(piece).
    if plan["source"] != source_reference(piece):
        raise ValueError("Protection source mismatch")
    # Index the selected entries as notes.
    notes = {n["id"]: n for n in piece["notes"]}
    # Process entry from plan['included_notes'].
    for entry in plan["included_notes"]:
        if entry["id"] not in notes or any(notes[entry["id"]][k] != entry[k] for k in ("start", "end")):
            raise ValueError("Included note must match current boundary interval")
    # Use deepcopy on copy to compute result.
    result = copy.deepcopy(piece)
    # Use deepcopy on copy to compute result['protection'].
    result["protection"] = copy.deepcopy(plan)
    digest = hashlib.sha256(json.dumps({"piece": piece, "protection": plan}, sort_keys=True,
                                       allow_nan=False).encode()).hexdigest()[:16]
    # Merge these entries into result.
    result.update(parent_version=piece["version_id"], version_id="protection-" + digest)
    return validate_piece(result)


def protected_ids(piece):
    from .annotations import locked_note_ids
    # Combine the flags or values for result.
    result = locked_note_ids(piece) | {e["note_id"] for e in piece.get("constraints", {}).get("protected_notes", [])}
    # Look up 'protection' on piece for data.
    data = piece.get("protection", {})
    # Merge these entries into result.
    result.update(data.get("locked_note_ids", []))
    # Merge these entries into result.
    result.update(n["id"] for n in piece["notes"]
                  if any(overlaps(r, n) for r in data.get("locked_ranges", [])))
    return result


# Check note change.
def check_note_change(piece, before, after):
    """Check source constraints and both before/after footprints for one edit.

    A saved boundary-note exception is tied to its original interval; it cannot
    be used to gradually move the note farther outside the allowed range.
    """
    from .constraints import check_edit
    ident = (before or after)["id"]
    if before is None and piece.get("constraints", {}).get("preserve_roles"):
        raise ValueError("Cannot add notes with unknown voice while preserved voice constraints are active")
    # Reject this input when before is not None and ident in protected_ids(piece).
    if before is not None and ident in protected_ids(piece):
        raise ValueError("Cannot change locked or preserved voice note: " + ident)
    # Check edit.
    check_edit(piece, before or after, after or {})
    # Look up 'protection' on piece for data.
    data = piece.get("protection")
    # Handle a missing data.
    if data is None:
        return
    interval = data["allowed_range"]
    # Use next to compute included.
    included = next((n for n in data["included_notes"] if n["id"] == ident), None)
    # Handle the case where before is not None and included.
    if before is not None and included:
        # The saved footprint is the maximum exception; no creeping expansion.
        interval = {"start": min(interval["start"], included["start"]),
                    "end": max(interval["end"], included["end"])}
    # Process note from (before, after).
    for note in (before, after):
        # Handle a missing note.
        if note is None:
            continue
        # Reject this input when any((overlaps(r, note) for r in data['locked_ranges'])).
        if any(overlaps(r, note) for r in data["locked_ranges"]):
            raise ValueError("Cannot change a locked fragment: " + ident)
        # Reject this input when not contains(interval, note).
        if not contains(interval, note):
            raise ValueError("Note outside allowed_range: " + ident)


# Validate transition.
def validate_transition(before, after):
    """Validate actual differences independently of the producer's claimed plan.

    Used only for note edits, not explicit user metadata/unlock operations.
    Global performance, permissions, and routing cannot be changed here. This
    second check validates the actual diff, independently of the edit producer.
    """
    from .annotations import empty_annotation
    from .model import validate_piece
    # Validate piece.
    validate_piece(before)
    # Validate piece.
    validate_piece(after)
    # Process each key.
    for key in ("piece_id", "source", "duration_seconds", "tempo", "meter", "time_grid", "pedals",
                "constraints", "protection", "listening_review", "review_marks"):
        # Reject this input when before.get(key) != after.get(key).
        if before.get(key) != after.get(key):
            raise ValueError("Note edit cannot change " + key)
    # Index the selected entries as old.
    old = {n["id"]: n for n in before["notes"]}
    # Index the selected entries as new.
    new = {n["id"]: n for n in after["notes"]}
    # Collect the selected entries as labels.
    labels = [{e["note_id"]: e for e in p.get("annotations", {}).get("notes", [])} for p in (before, after)]
    # Process ident from old.keys() | new.keys().
    for ident in old.keys() | new.keys():
        a, b = old.get(ident), new.get(ident)
        la, lb = (d.get(ident, empty_annotation(ident)) for d in labels)
        # Reject this input when la['locked'] and (not lb['locked']).
        if la["locked"] and not lb["locked"]:
            raise ValueError("Note edit cannot unlock notes")
        # Test for at least one match for label change.
        label_change = any(la[k] != lb[k] for k in ("role", "hand"))
        sound_change = a is None or b is None or any(a.get(k, 0) != b.get(k, 0) for k in SOUND_FIELDS)
        # Handle the case where sound_change or label_change.
        if sound_change or label_change:
            # Check note change.
            check_note_change(before, a, b)
        if a is not None and b is not None and any(a.get(k, 0) != b.get(k, 0) for k in ("track", "program")):
            raise ValueError("Note edit cannot change routing")
    return after


def protect_file(source, plan_file, output):
    from pathlib import Path
    from .model import read_json, write_json
    from .pipeline import save_artifacts
    from .revision import compare
    # Use read json to compute original.
    original = read_json(source)
    # Use protect to compute result.
    result = protect(original, read_json(plan_file))
    # Use path to compute output.
    output = Path(output)
    # Mkdir on output.
    output.mkdir(parents=True, exist_ok=False)
    try:
        # Use save artifacts to compute summary.
        summary = save_artifacts(result, output)
        # Write json.
        write_json(output / "comparison.json", compare(original, result))
        return summary
    except Exception as exc:
        # Write json.
        write_json(output / "status.json", {"state": "failed", "error": str(exc)})
        raise
