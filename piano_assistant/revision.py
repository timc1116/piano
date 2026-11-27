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


# Apply edits.
def apply_edits(piece, plan):
    """Return a new Piece after applying one explicit, source-bound edit plan.

    The plan is checked for schema, source/version identity, unique note IDs,
    editable fields, and all locks before the derived copy can be returned.
    Stable version IDs make the same parent/plan pair reproducible.
    """
    # Validate piece.
    validate_piece(piece)
    if not isinstance(plan, dict) or any(key in plan for key in ("constraints", "preserve_roles", "editable_range")):
        raise ValueError("Use constrain to explicitly save or replace intent constraints before revise")
    if not {"source", "edits"} <= set(plan) or not set(plan) <= {"source", "edits", "locked_note_ids", "description"}:
        raise ValueError("Revision requires source and edits; unknown fields are rejected")
    # Reject this input when plan['source'] != source_reference(piece).
    if plan["source"] != source_reference(piece):
        raise ValueError("Revision source mismatch")
    # Reject this input when not isinstance(plan['edits'], list).
    if not isinstance(plan["edits"], list):
        raise ValueError("Revision edits must be a list")
    # Work on a deep copy so any rejected edit leaves the caller's Piece untouched.
    updated = copy.deepcopy(piece)
    # Index the selected entries as by id.
    by_id = {n["id"]: n for n in updated["notes"]}
    # Look up 'locked_note_ids' on plan for requested locks.
    requested_locks = plan.get("locked_note_ids", [])
    if (not isinstance(requested_locks, list) or any(not isinstance(ident, str) for ident in requested_locks)
            or len(set(requested_locks)) != len(requested_locks)):
        raise ValueError("locked_note_ids must be a list of unique strings")
    # Combine the flags or values for locks.
    locks = locked_note_ids(piece) | set(requested_locks)
    # Reject this input when not locks.issubset(by_id).
    if not locks.issubset(by_id):
        raise ValueError("Unknown locked note id")
    # Snapshot seen as a set.
    seen = set()
    # Snapshot relabel as a set.
    relabel = set()
    # Process edit from plan['edits'].
    for edit in plan["edits"]:
        # Reject this input when not isinstance(edit, dict) or set(edit) != {'note_id', 'set'}.
        if not isinstance(edit, dict) or set(edit) != {"note_id", "set"}:
            raise ValueError("Invalid revision edit fields")
        # Read ident from edit['note_id'].
        ident = edit["note_id"]
        # Reject this input when not isinstance(ident, str).
        if not isinstance(ident, str):
            raise ValueError("Invalid edit note_id")
        # Reject this input when ident not in by_id or ident in seen.
        if ident not in by_id or ident in seen:
            raise ValueError("Unknown or duplicate edit note_id")
        # Reject this input when ident in locks.
        if ident in locks:
            raise ValueError("Cannot edit locked note: " + ident)
        # Collect ident in seen.
        seen.add(ident)
        # Read changes from edit['set'].
        changes = edit["set"]
        if not isinstance(changes, dict) or not changes or not set(changes).issubset({"pitch", "start", "end", "velocity"}):
            raise ValueError("Only pitch/start/end/velocity may be changed")
        from .correction import _values
        # Values.
        _values(changes)
        # Check note change.
        check_note_change(piece, by_id[ident], {**by_id[ident], **changes})
        if any(field in changes and changes[field] != by_id[ident][field] for field in ("pitch", "start", "end")):
            # Collect ident in relabel.
            relabel.add(ident)
        # Merge these entries into by_id[ident].
        by_id[ident].update(changes)
        by_id[ident]["origin"] = "explicit_revision"
        by_id[ident]["confidence"] = None
        by_id[ident]["activation_score"] = None
        # Handle the case where 'velocity' in changes.
        if "velocity" in changes:
            by_id[ident]["velocity_source"] = "explicit_revision"
    # Reject this input when no seen.
    if not seen:
        raise ValueError("Revision must contain edits")
    # Retain plan locks.
    retain_plan_locks(updated, requested_locks)
    # Pitch/time changes can invalidate labels that were tied to the old notes.
    invalidate_labels(updated, relabel)
    # Handle the case where relabel.
    if relabel:
        # Pop on updated.
        updated.pop("notation_voices", None)
        # Pop on updated.
        updated.pop("fingerings", None)
    fingerprint = hashlib.sha256(json.dumps({"piece": piece, "plan": plan}, sort_keys=True, allow_nan=False).encode()).hexdigest()[:12]
    # Read updated['parent_version'] from piece['version_id'].
    updated["parent_version"] = piece["version_id"]
    # Combine the values for updated['version_id'].
    updated["version_id"] = "revision-" + fingerprint
    updated["revision"] = {"plan": copy.deepcopy(plan), "playability": "not_verified", "style": "neutral"}
    # Collect this entry in updated['warnings'].
    updated["warnings"].append("Explicit note edits applied; playability and preservation of unconfirmed voices require review")
    return validate_transition(piece, updated)


# Compare.
def compare(original, revised):
    """Describe note-level and relevant metadata differences between versions."""
    # Validate piece.
    validate_piece(original)
    # Validate piece.
    validate_piece(revised)
    # Reject this input when original['piece_id'] != revised['piece_id'].
    if original["piece_id"] != revised["piece_id"]:
        raise ValueError("Versions belong to different pieces")
    # Index the selected entries as old.
    old = {n["id"]: n for n in original["notes"]}
    # Index the selected entries as new.
    new = {n["id"]: n for n in revised["notes"]}
    fields = ("pitch", "start", "end", "velocity")
    # Start an empty list for changes.
    changes = []
    # Process ident from sorted(old.keys() | new.keys()).
    for ident in sorted(old.keys() | new.keys()):
        # Handle the case where ident not in old or ident not in new.
        if ident not in old or ident not in new:
            # Collect this entry in changes.
            changes.append({"note_id": ident, "before": old.get(ident), "after": new.get(ident)})
        elif any(old[ident][f] != new[ident][f] for f in fields):
            # Collect this entry in changes.
            changes.append({"note_id": ident, "before": {f: old[ident][f] for f in fields},
                            "after": {f: new[ident][f] for f in fields}})
    result = {"piece_id": original["piece_id"], "original": original["version_id"],
              "revised": revised["version_id"], "changes": changes}
    # Handle the case where 'protection' in original.
    if "protection" in original:
        # Use deepcopy on copy to compute result['editing_scope'].
        result["editing_scope"] = copy.deepcopy(original["protection"])
        # Process change from changes.
        for change in changes:
            # Read ident from change['note_id'].
            ident = change["note_id"]
            # Test for at least one match for change['outside_selection'].
            change["outside_selection"] = any(
                not contains(original["protection"]["selection"], n)
                for n in (old.get(ident), new.get(ident)) if n is not None)
    # Handle the case where original.get('protection') != revised.get('protection').
    if original.get("protection") != revised.get("protection"):
        result["protection_change"] = {"before": copy.deepcopy(original.get("protection")),
                                       "after": copy.deepcopy(revised.get("protection"))}
    # Handle the case where original.get('time_grid') != revised.get('time_grid').
    if original.get("time_grid") != revised.get("time_grid"):
        result["time_grid_change"] = {"before": copy.deepcopy(original.get("time_grid")),
                                      "after": copy.deepcopy(revised.get("time_grid"))}
    # Handle the case where original.get('annotations') != revised.get('annotations').
    if original.get("annotations") != revised.get("annotations"):
        result["annotations_change"] = {"before": copy.deepcopy(original.get("annotations")),
                                        "after": copy.deepcopy(revised.get("annotations"))}
    if original.get("notation_voices") != revised.get("notation_voices"):
        result["notation_voices_change"] = {
            "before": copy.deepcopy(original.get("notation_voices")),
            "after": copy.deepcopy(revised.get("notation_voices"))}
    # Handle the case where original.get('fingerings') != revised.get('fingerings').
    if original.get("fingerings") != revised.get("fingerings"):
        result["fingerings_change"] = {"before": copy.deepcopy(original.get("fingerings")),
                                       "after": copy.deepcopy(revised.get("fingerings"))}
    # Handle the case where original.get('constraints') != revised.get('constraints').
    if original.get("constraints") != revised.get("constraints"):
        result["constraints_change"] = {"before": copy.deepcopy(original.get("constraints")),
                                        "after": copy.deepcopy(revised.get("constraints"))}
    from .listening_review import review_state
    if original.get('listening_review') != revised.get('listening_review') or review_state(original) != review_state(revised):
        result['listening_review_change'] = {'before': review_state(original), 'after': review_state(revised)}
    return result


def revise_file(source, plan_file, output):
    # Use read json to compute original.
    original = read_json(source)
    # Use apply edits to compute revised.
    revised = apply_edits(original, read_json(plan_file))
    from .midi_io import validate_midi_export
    # Validate midi export.
    validate_midi_export(revised)
    # Use path to compute output.
    output = Path(output)
    # Mkdir on output.
    output.mkdir(parents=True, exist_ok=False)
    # Write json.
    write_json(output / "status.json", {"state": "running"})
    try:
        # Use save artifacts to compute result.
        result = save_artifacts(revised, output)
        # Write json.
        write_json(output / "comparison.json", compare(original, revised))
        return result
    except Exception as exc:
        # Write json.
        write_json(output / "status.json", {"state": "failed", "error": str(exc)})
        raise
