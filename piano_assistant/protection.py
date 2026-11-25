"""User-owned editing permissions and independent before/after validation."""

import copy
import hashlib
import json

from .constraints import _range, source_reference


FIELDS = {"version", "status", "source", "mode", "selection", "allowed_range",
          "included_notes", "locked_note_ids", "locked_ranges"}
SOUND_FIELDS = ("pitch", "start", "end", "velocity", "track", "program")


def contains(interval, note):
    return interval["start"] <= note["start"] < note["end"] <= interval["end"]


def overlaps(interval, note):
    return note["start"] < interval["end"] and interval["start"] < note["end"]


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
    for key in ("selection", "allowed_range"):
        if data[key] is None:
            raise ValueError("Explicit selection and allowed_range required")
        _range(data[key], piece["duration_seconds"])
    selected, allowed = data["selection"], data["allowed_range"]
    if not contains(allowed, selected):
        raise ValueError("Allowed range must contain selection")
    if data["mode"] == "Strict" and allowed != selected:
        raise ValueError("Strict allowed range must equal selection")
    if data["mode"] == "Free" and allowed != {"start": 0, "end": piece["duration_seconds"]}:
        raise ValueError("Free allowed range must equal current piece")
    ids = {n["id"] for n in piece["notes"]}
    locks = data["locked_note_ids"]
    if (not isinstance(locks, list) or any(not isinstance(i, str) or i not in ids for i in locks)
            or len(set(locks)) != len(locks)):
        raise ValueError("Invalid locked_note_ids")
    if not isinstance(data["locked_ranges"], list):
        raise ValueError("Invalid locked_ranges")
    for interval in data["locked_ranges"]:
        if interval is None:
            raise ValueError("Invalid locked range")
        _range(interval, piece["duration_seconds"])
    if not isinstance(data["included_notes"], list):
        raise ValueError("Invalid included_notes")
    seen = set()
    for note in data["included_notes"]:
        if (not isinstance(note, dict) or set(note) != {"id", "start", "end"}
                or not isinstance(note["id"], str) or not note["id"] or note["id"] in seen):
            raise ValueError("Invalid included note")
        seen.add(note["id"])
        _range({k: note[k] for k in ("start", "end")}, piece["duration_seconds"])
        if not overlaps(allowed, note) or contains(allowed, note):
            raise ValueError("Only boundary-crossing notes may be explicitly included")
    return data


def protect(piece, plan):
    """Attach an explicitly confirmed permission layer to a derived Piece version."""
    from .model import validate_piece
    validate_piece(piece)
    validate_protection(plan, piece)
    if plan["source"] != source_reference(piece):
        raise ValueError("Protection source mismatch")
    notes = {n["id"]: n for n in piece["notes"]}
    for entry in plan["included_notes"]:
        if entry["id"] not in notes or any(notes[entry["id"]][k] != entry[k] for k in ("start", "end")):
            raise ValueError("Included note must match current boundary interval")
    result = copy.deepcopy(piece)
    result["protection"] = copy.deepcopy(plan)
    digest = hashlib.sha256(json.dumps({"piece": piece, "protection": plan}, sort_keys=True,
                                       allow_nan=False).encode()).hexdigest()[:16]
    result.update(parent_version=piece["version_id"], version_id="protection-" + digest)
    return validate_piece(result)


def protected_ids(piece):
    from .annotations import locked_note_ids
    result = locked_note_ids(piece) | {e["note_id"] for e in piece.get("constraints", {}).get("protected_notes", [])}
    data = piece.get("protection", {})
    result.update(data.get("locked_note_ids", []))
    result.update(n["id"] for n in piece["notes"]
                  if any(overlaps(r, n) for r in data.get("locked_ranges", [])))
    return result


def check_note_change(piece, before, after):
    """Check source constraints and both before/after footprints for one edit.

    A saved boundary-note exception is tied to its original interval; it cannot
    be used to gradually move the note farther outside the allowed range.
    """
    from .constraints import check_edit
    ident = (before or after)["id"]
    if before is None and piece.get("constraints", {}).get("preserve_roles"):
        raise ValueError("Cannot add notes with unknown voice while preserved voice constraints are active")
    if before is not None and ident in protected_ids(piece):
        raise ValueError("Cannot change locked or preserved voice note: " + ident)
    check_edit(piece, before or after, after or {})
    data = piece.get("protection")
    if data is None:
        return
    interval = data["allowed_range"]
    included = next((n for n in data["included_notes"] if n["id"] == ident), None)
    if before is not None and included:
        # The saved footprint is the maximum exception; no creeping expansion.
        interval = {"start": min(interval["start"], included["start"]),
                    "end": max(interval["end"], included["end"])}
    for note in (before, after):
        if note is None:
            continue
        if any(overlaps(r, note) for r in data["locked_ranges"]):
            raise ValueError("Cannot change a locked fragment: " + ident)
        if not contains(interval, note):
            raise ValueError("Note outside allowed_range: " + ident)


def validate_transition(before, after):
    """Validate actual differences independently of the producer's claimed plan.

    Used only for note edits, not explicit user metadata/unlock operations.
    Global performance, permissions, and routing cannot be changed here. This
    second check validates the actual diff, independently of the edit producer.
    """
    from .annotations import empty_annotation
    from .model import validate_piece
    validate_piece(before)
    validate_piece(after)
    for key in ("piece_id", "source", "duration_seconds", "tempo", "meter", "time_grid", "pedals",
                "constraints", "protection", "listening_review", "review_marks"):
        if before.get(key) != after.get(key):
            raise ValueError("Note edit cannot change " + key)
    old = {n["id"]: n for n in before["notes"]}
    new = {n["id"]: n for n in after["notes"]}
    labels = [{e["note_id"]: e for e in p.get("annotations", {}).get("notes", [])} for p in (before, after)]
    for ident in old.keys() | new.keys():
        a, b = old.get(ident), new.get(ident)
        la, lb = (d.get(ident, empty_annotation(ident)) for d in labels)
        if la["locked"] and not lb["locked"]:
            raise ValueError("Note edit cannot unlock notes")
        label_change = any(la[k] != lb[k] for k in ("role", "hand"))
        sound_change = a is None or b is None or any(a.get(k, 0) != b.get(k, 0) for k in SOUND_FIELDS)
        if sound_change or label_change:
            check_note_change(before, a, b)
        if a is not None and b is not None and any(a.get(k, 0) != b.get(k, 0) for k in ("track", "program")):
            raise ValueError("Note edit cannot change routing")
    return after


def protect_file(source, plan_file, output):
    from pathlib import Path
    from .model import read_json, write_json
    from .pipeline import save_artifacts
    from .revision import compare
    original = read_json(source)
    result = protect(original, read_json(plan_file))
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    try:
        summary = save_artifacts(result, output)
        write_json(output / "comparison.json", compare(original, result))
        return summary
    except Exception as exc:
        write_json(output / "status.json", {"state": "failed", "error": str(exc)})
        raise
