"""Explicit, source-bound intent constraints, persisted independently of labels/locks."""

import copy
import hashlib
import json
import math


def source_reference(piece):
    return {"piece_id": piece["piece_id"], "version_id": piece["version_id"],
            "sha256": hashlib.sha256(json.dumps(piece, sort_keys=True, allow_nan=False).encode()).hexdigest()}


def _roles(roles):
    if (not isinstance(roles, list) or any(not isinstance(r, str) or r not in {"melody", "bass"} for r in roles)
            or len(set(roles)) != len(roles)):
        raise ValueError("preserve_roles must be unique melody/bass values")


def _range(interval, duration):
    if interval is None:
        return
    if not isinstance(interval, dict) or set(interval) != {"start", "end"}:
        raise ValueError("editable_range requires start/end in seconds, or null")
    if any(type(v) not in (int, float) or not math.isfinite(v) for v in interval.values()):
        raise ValueError("Invalid editable_range seconds")
    if not 0 <= interval["start"] < interval["end"] <= duration:
        raise ValueError("editable_range outside piece duration")


def validate_constraints(data, piece):
    fields = {"version", "status", "source", "preserve_roles", "protected_notes", "editable_range"}
    if (not isinstance(data, dict) or set(data) != fields or data["version"] != "1"
            or data["status"] != "user_confirmed"):
        raise ValueError("Invalid saved constraints")
    source = data["source"]
    if (not isinstance(source, dict) or set(source) != {"piece_id", "version_id", "sha256"}
            or any(not isinstance(v, str) or not v for v in source.values())
            or source["piece_id"] != piece["piece_id"] or len(source["sha256"]) != 64
            or any(c not in "0123456789abcdef" for c in source["sha256"])):
        raise ValueError("Invalid constraint source reference")
    _roles(data["preserve_roles"])
    _range(data["editable_range"], piece["duration_seconds"])
    if not isinstance(data["protected_notes"], list):
        raise ValueError("Invalid protected_notes")
    ids = {n["id"] for n in piece["notes"]}
    seen, roles = set(), set()
    for entry in data["protected_notes"]:
        if not isinstance(entry, dict) or set(entry) != {"note_id", "role"}:
            raise ValueError("Invalid protected note fields")
        ident, role = entry["note_id"], entry["role"]
        if (not isinstance(ident, str) or ident not in ids or ident in seen
                or not isinstance(role, str) or role not in data["preserve_roles"]):
            raise ValueError("Invalid protected note identity or role")
        seen.add(ident)
        roles.add(role)
    if roles != set(data["preserve_roles"]):
        raise ValueError("Each preserved role requires confirmed notes")
    return data


def constrain(piece, plan):
    from .model import validate_piece
    validate_piece(piece)
    if (not isinstance(plan, dict)
            or set(plan) != {"version", "status", "source", "preserve_roles", "editable_range"}
            or plan["version"] != "1" or plan["status"] != "user_confirmed"):
        raise ValueError("Constraint plan requires complete version 1 user_confirmed operation")
    if plan["source"] != source_reference(piece):
        raise ValueError("Constraint source mismatch; review the current piece version")
    _roles(plan["preserve_roles"])
    _range(plan["editable_range"], piece["duration_seconds"])
    protected = []
    if plan["preserve_roles"]:
        labels = {e["note_id"]: e["role"] for e in piece.get("annotations", {}).get("notes", [])}
        unresolved = [n["id"] for n in piece["notes"]
                      if labels.get(n["id"], {}).get("status") != "user_confirmed"]
        if unresolved:
            raise ValueError("Review unconfirmed role labels before preserving voices: " + ", ".join(unresolved))
        protected = [{"note_id": n["id"], "role": labels[n["id"]]["value"]} for n in piece["notes"]
                     if labels[n["id"]]["value"] in plan["preserve_roles"]]
    updated = copy.deepcopy(piece)
    updated["constraints"] = {**copy.deepcopy(plan), "protected_notes": sorted(protected, key=lambda n: n["note_id"])}
    validate_constraints(updated["constraints"], updated)
    fingerprint = hashlib.sha256(json.dumps({"piece": piece, "constraint_plan": plan}, sort_keys=True,
                                           allow_nan=False).encode()).hexdigest()[:12]
    updated["parent_version"] = piece["version_id"]
    updated["version_id"] = "constraints-" + fingerprint
    return validate_piece(updated)


def check_edit(piece, note, changes):
    data = piece.get("constraints")
    if data is None:
        return
    if note["id"] in {e["note_id"] for e in data["protected_notes"]}:
        raise ValueError("Cannot edit preserved voice note: " + note["id"])
    interval = data["editable_range"]
    if interval is not None:
        after = {**note, **changes}
        for candidate in (note, after):
            start, end = candidate["start"], candidate["end"]
            if (type(start) not in (int, float) or type(end) not in (int, float)
                    or not interval["start"] <= start < end <= interval["end"]):
                raise ValueError("Note interval outside editable_range: " + note["id"])


def constrain_file(source, plan_file, output):
    from pathlib import Path
    from .model import read_json, write_json
    from .pipeline import save_artifacts
    from .revision import compare
    original = read_json(source)
    updated = constrain(original, read_json(plan_file))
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
