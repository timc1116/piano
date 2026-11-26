"""Apply explicit note edits to immutable Piece versions.

The source piece is never mutated.  Every change is checked against source
identity, range, protection, and annotation locks before a derived piece is
created.
"""

import copy
import hashlib
import json
from pathlib import Path

from .model import read_json, validate_piece, write_json
from .pipeline import save_artifacts
from .annotations import locked_note_ids, retain_plan_locks, invalidate_labels
from .constraints import check_edit, source_reference
from .protection import check_note_change, validate_transition, contains


def apply_edits(piece, plan):
    """Return a new Piece after applying one explicit, source-bound edit plan.

    The plan is checked for schema, source/version identity, unique note IDs,
    editable fields, and all locks before the derived copy can be returned.
    Stable version IDs make the same parent/plan pair reproducible.
    """
    validate_piece(piece)
    if not isinstance(plan, dict) or any(key in plan for key in ("constraints", "preserve_roles", "editable_range")):
        raise ValueError("Use constrain to explicitly save or replace intent constraints before revise")
    if not {"source", "edits"} <= set(plan) or not set(plan) <= {"source", "edits", "locked_note_ids", "description"}:
        raise ValueError("Revision requires source and edits; unknown fields are rejected")
    if plan["source"] != source_reference(piece):
        raise ValueError("Revision source mismatch")
    if not isinstance(plan["edits"], list):
        raise ValueError("Revision edits must be a list")
    # Work on a deep copy so any rejected edit leaves the caller's Piece untouched.
    updated = copy.deepcopy(piece)
    by_id = {n["id"]: n for n in updated["notes"]}
    requested_locks = plan.get("locked_note_ids", [])
    if (not isinstance(requested_locks, list) or any(not isinstance(ident, str) for ident in requested_locks)
            or len(set(requested_locks)) != len(requested_locks)):
        raise ValueError("locked_note_ids must be a list of unique strings")
    locks = locked_note_ids(piece) | set(requested_locks)
    if not locks.issubset(by_id):
        raise ValueError("Unknown locked note id")
    seen = set()
    relabel = set()
    for edit in plan["edits"]:
        if not isinstance(edit, dict) or set(edit) != {"note_id", "set"}:
            raise ValueError("Invalid revision edit fields")
        ident = edit["note_id"]
        if not isinstance(ident, str):
            raise ValueError("Invalid edit note_id")
        if ident not in by_id or ident in seen:
            raise ValueError("Unknown or duplicate edit note_id")
        if ident in locks:
            raise ValueError("Cannot edit locked note: " + ident)
        seen.add(ident)
        changes = edit["set"]
        if not isinstance(changes, dict) or not changes or not set(changes).issubset({"pitch", "start", "end", "velocity"}):
            raise ValueError("Only pitch/start/end/velocity may be changed")
        from .correction import _values
        _values(changes)
        check_note_change(piece, by_id[ident], {**by_id[ident], **changes})
        if any(field in changes and changes[field] != by_id[ident][field] for field in ("pitch", "start", "end")):
            relabel.add(ident)
        by_id[ident].update(changes)
        by_id[ident]["origin"] = "explicit_revision"
        by_id[ident]["confidence"] = None
        by_id[ident]["activation_score"] = None
        if "velocity" in changes:
            by_id[ident]["velocity_source"] = "explicit_revision"
    if not seen:
        raise ValueError("Revision must contain edits")
    retain_plan_locks(updated, requested_locks)
    # Pitch/time changes can invalidate labels that were tied to the old notes.
    invalidate_labels(updated, relabel)
    if relabel:
        updated.pop("notation_voices", None)
        updated.pop("fingerings", None)
    fingerprint = hashlib.sha256(json.dumps({"piece": piece, "plan": plan}, sort_keys=True, allow_nan=False).encode()).hexdigest()[:12]
    updated["parent_version"] = piece["version_id"]
    updated["version_id"] = "revision-" + fingerprint
    updated["revision"] = {"plan": copy.deepcopy(plan), "playability": "not_verified", "style": "neutral"}
    updated["warnings"].append("Explicit note edits applied; playability and preservation of unconfirmed voices require review")
    return validate_transition(piece, updated)


def compare(original, revised):
    """Describe note-level and relevant metadata differences between versions."""
    validate_piece(original)
    validate_piece(revised)
    if original["piece_id"] != revised["piece_id"]:
        raise ValueError("Versions belong to different pieces")
    old = {n["id"]: n for n in original["notes"]}
    new = {n["id"]: n for n in revised["notes"]}
    fields = ("pitch", "start", "end", "velocity")
    changes = []
    for ident in sorted(old.keys() | new.keys()):
        if ident not in old or ident not in new:
            changes.append({"note_id": ident, "before": old.get(ident), "after": new.get(ident)})
        elif any(old[ident][f] != new[ident][f] for f in fields):
            changes.append({"note_id": ident, "before": {f: old[ident][f] for f in fields},
                            "after": {f: new[ident][f] for f in fields}})
    result = {"piece_id": original["piece_id"], "original": original["version_id"],
              "revised": revised["version_id"], "changes": changes}
    if "protection" in original:
        result["editing_scope"] = copy.deepcopy(original["protection"])
        for change in changes:
            ident = change["note_id"]
            change["outside_selection"] = any(
                not contains(original["protection"]["selection"], n)
                for n in (old.get(ident), new.get(ident)) if n is not None)
    if original.get("protection") != revised.get("protection"):
        result["protection_change"] = {"before": copy.deepcopy(original.get("protection")),
                                       "after": copy.deepcopy(revised.get("protection"))}
    if original.get("time_grid") != revised.get("time_grid"):
        result["time_grid_change"] = {"before": copy.deepcopy(original.get("time_grid")),
                                      "after": copy.deepcopy(revised.get("time_grid"))}
    if original.get("annotations") != revised.get("annotations"):
        result["annotations_change"] = {"before": copy.deepcopy(original.get("annotations")),
                                        "after": copy.deepcopy(revised.get("annotations"))}
    if original.get("notation_voices") != revised.get("notation_voices"):
        result["notation_voices_change"] = {
            "before": copy.deepcopy(original.get("notation_voices")),
            "after": copy.deepcopy(revised.get("notation_voices"))}
    if original.get("fingerings") != revised.get("fingerings"):
        result["fingerings_change"] = {"before": copy.deepcopy(original.get("fingerings")),
                                       "after": copy.deepcopy(revised.get("fingerings"))}
    if original.get("constraints") != revised.get("constraints"):
        result["constraints_change"] = {"before": copy.deepcopy(original.get("constraints")),
                                        "after": copy.deepcopy(revised.get("constraints"))}
    from .listening_review import review_state
    if original.get('listening_review') != revised.get('listening_review') or review_state(original) != review_state(revised):
        result['listening_review_change'] = {'before': review_state(original), 'after': review_state(revised)}
    return result


def revise_file(source, plan_file, output):
    original = read_json(source)
    revised = apply_edits(original, read_json(plan_file))
    from .midi_io import validate_midi_export
    validate_midi_export(revised)
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    write_json(output / "status.json", {"state": "running"})
    try:
        result = save_artifacts(revised, output)
        write_json(output / "comparison.json", compare(original, revised))
        return result
    except Exception as exc:
        write_json(output / "status.json", {"state": "failed", "error": str(exc)})
        raise
