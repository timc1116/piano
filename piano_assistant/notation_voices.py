"""Explicit notation voices; continuity is never inferred from pitch or role."""

import copy
import hashlib
import json


def validate_notation_voices(data, piece):
    if (not isinstance(data, dict)
            or set(data) != {"version", "status", "voices"}
            or data["version"] != "1"
            or data["status"] != "user_confirmed"
            or not isinstance(data["voices"], list)
            or not data["voices"]):
        raise ValueError("Invalid or unconfirmed notation_voices")
    note_ids = {note["id"] for note in piece["notes"]}
    annotations = {row["note_id"]: row for row in piece.get("annotations", {}).get("notes", [])}
    seen_ids, assigned = set(), set()
    for voice in data["voices"]:
        if (not isinstance(voice, dict) or set(voice) != {"id", "hand", "note_ids"}
                or not isinstance(voice["id"], str) or not voice["id"].strip()
                or voice["id"] in seen_ids or voice["hand"] not in ("left", "right")
                or not isinstance(voice["note_ids"], list) or not voice["note_ids"]):
            raise ValueError("Invalid notation voice")
        seen_ids.add(voice["id"])
        local = set()
        for ident in voice["note_ids"]:
            if (not isinstance(ident, str) or ident not in note_ids
                    or ident in local or ident in assigned):
                raise ValueError("Unknown or duplicate notation voice note_id")
            hand = annotations.get(ident, {}).get("hand", {})
            if hand.get("status") != "user_confirmed" or hand.get("value") != voice["hand"]:
                raise ValueError("Notation voice hand conflicts with confirmed note hand: " + ident)
            local.add(ident)
            assigned.add(ident)
    if assigned != note_ids:
        raise ValueError("Every note requires one user-confirmed notation voice")
    return data


def confirm_notation_voices(piece, config):
    """Persist a complete explicit note-to-musical-voice assignment."""
    from .model import validate_piece
    validate_piece(piece)
    validate_notation_voices(config, piece)
    updated = copy.deepcopy(piece)
    updated["notation_voices"] = copy.deepcopy(config)
    fingerprint = hashlib.sha256(json.dumps(
        {"piece": piece, "notation_voices": config}, sort_keys=True,
        allow_nan=False).encode()).hexdigest()[:12]
    updated["parent_version"] = piece["version_id"]
    updated["version_id"] = "notation-" + fingerprint
    return validate_piece(updated)


def confirm_notation_voices_file(source, config_file, output):
    from pathlib import Path
    from .model import read_json, write_json
    from .pipeline import save_artifacts
    from .revision import compare
    original = read_json(source)
    updated = confirm_notation_voices(original, read_json(config_file))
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
