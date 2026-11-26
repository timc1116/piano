"""Explicit per-note labels and persistent performance locks; no voice inference.

Annotations partition into two independent kinds of state: semantic labels
(role/hand) and edit protection (locked).  Labels are evidence-bearing values
with provenance status, while locks are structural note identities that survive
revisions.  Neither type is allowed to infer a voice or replace project rules.
"""

import copy
import hashlib
import json


LABEL_VALUES = {"role": {"melody", "bass", "inner"}, "hand": {"left", "right"}}
LABEL_STATUSES = {"unknown", "candidate", "user_confirmed"}


def empty_annotation(note_id):
    return {"note_id": note_id, "role": {"value": None, "status": "unknown"},
            "hand": {"value": None, "status": "unknown"}, "locked": False}


def _label(label, field):
    if not isinstance(label, dict) or set(label) != {"value", "status"}:
        raise ValueError("Invalid annotation " + field)
    value, status = label["value"], label["status"]
    if not isinstance(status, str) or status not in LABEL_STATUSES:
        raise ValueError("Invalid annotation status")
    if status == "unknown":
        if value is not None:
            raise ValueError("Unknown annotation must have null value")
    elif not isinstance(value, str) or value not in LABEL_VALUES[field]:
        raise ValueError("Invalid annotation value for " + field)


def validate_annotations(data, note_ids):
    """Require complete one-entry-per-note identity and status/value consistency."""
    if not isinstance(data, dict) or set(data) != {"version", "notes"} or data["version"] != "1":
        raise ValueError("Invalid annotations version or fields")
    if not isinstance(data["notes"], list):
        raise ValueError("Annotation notes must be a list")
    seen = set()
    for entry in data["notes"]:
        if not isinstance(entry, dict) or set(entry) != {"note_id", "role", "hand", "locked"}:
            raise ValueError("Invalid annotation entry fields")
        ident = entry["note_id"]
        if not isinstance(ident, str) or ident not in note_ids or ident in seen:
            raise ValueError("Unknown or duplicate annotation note_id")
        seen.add(ident)
        for field in LABEL_VALUES:
            _label(entry[field], field)
        if type(entry["locked"]) is not bool:
            raise ValueError("Annotation locked must be boolean")
    return data


def locked_note_ids(piece):
    return {entry["note_id"] for entry in piece.get("annotations", {}).get("notes", []) if entry["locked"]}


def retain_plan_locks(piece, locks):
    """Carry explicit plan identities into the revision's annotation map.

    This is a migration compatibility bridge for plans predating the canonical
    annotations data.  It creates only missing lock entries and never infers
    labels for notes that were not named by the plan.
    """
    if not locks:
        return
    data = piece.setdefault("annotations", {"version": "1", "notes": []})
    entries = {entry["note_id"]: entry for entry in data["notes"]}
    for ident in sorted(locks):
        entries.setdefault(ident, empty_annotation(ident))["locked"] = True
    data["notes"] = sorted(entries.values(), key=lambda entry: entry["note_id"])


def invalidate_labels(piece, changed_ids):
    """Pitch/time changes require rechecking labels, without inferring replacements."""
    for entry in piece.get("annotations", {}).get("notes", []):
        if entry["note_id"] in changed_ids:
            for field in LABEL_VALUES:
                if entry[field]["value"] is not None:
                    entry[field]["status"] = "candidate"


def annotate(piece, plan):
    """Apply one confirmed annotation update while preserving semantic provenance.

    Protected notes may not change labels without explicit unlock; successful
    updates invalidate derived hand/voice caches but do not run voice inference.
    """
    from .model import validate_piece
    validate_piece(piece)
    from .protection import protected_ids
    protected = protected_ids(piece)
    if (not isinstance(plan, dict) or set(plan) != {"version", "status", "updates"}
            or plan["version"] != "1" or plan["status"] != "user_confirmed"):
        raise ValueError("Annotation plan requires version 1 and user_confirmed operation")
    if not isinstance(plan["updates"], list) or not plan["updates"]:
        raise ValueError("Annotation updates must be a nonempty list")
    updated = copy.deepcopy(piece)
    entries = {entry["note_id"]: entry for entry in updated.get("annotations", {}).get("notes", [])}
    note_ids = {note["id"] for note in piece["notes"]}
    seen = set()
    for change in plan["updates"]:
        if (not isinstance(change, dict) or "note_id" not in change or len(change) < 2
                or not set(change).issubset({"note_id", "role", "hand", "locked"})):
            raise ValueError("Invalid annotation update fields")
        ident = change["note_id"]
        if not isinstance(ident, str) or ident not in note_ids or ident in seen:
            raise ValueError("Unknown or duplicate annotation note_id")
        seen.add(ident)
        entry = entries.setdefault(ident, empty_annotation(ident))
        if ident in protected and any(k in change and change[k] != entry[k] for k in LABEL_VALUES):
            raise ValueError("Cannot change locked or preserved voice labels; explicitly unlock first")
        entry.update(copy.deepcopy(change))
    old_hands = {row["note_id"]: row["hand"] for row in piece.get("annotations", {}).get("notes", [])}
    new_hands = {ident: row["hand"] for ident, row in entries.items()}
    if any(old_hands.get(ident, {"value": None, "status": "unknown"}) != hand
           for ident, hand in new_hands.items()):
        updated.pop("notation_voices", None)
        updated.pop("fingerings", None)
    updated["annotations"] = {"version": "1", "notes": sorted(entries.values(), key=lambda e: e["note_id"])}
    validate_annotations(updated["annotations"], note_ids)
    updated["annotation"] = {"plan": copy.deepcopy(plan)}
    fingerprint = hashlib.sha256(json.dumps({"piece": piece, "annotation_plan": plan}, sort_keys=True,
                                           allow_nan=False).encode()).hexdigest()[:12]
    updated["parent_version"] = piece["version_id"]
    updated["version_id"] = "annotation-" + fingerprint
    return validate_piece(updated)


def annotate_file(source, plan_file, output):
    from pathlib import Path
    from .model import read_json, write_json
    from .pipeline import save_artifacts
    from .revision import compare
    original = read_json(source)
    updated = annotate(original, read_json(plan_file))
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    write_json(output / "status.json", {"state": "running"})
    try:
        result = save_artifacts(updated, output)
        write_json(output / "comparison.json", compare(original, updated))
        return result
    except Exception as exc:
        write_json(output / "status.json", {"state": "failed", "error": str(exc)})
        raise
