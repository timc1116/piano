"""Explicit fingerings and conservative, read-only engineering candidates."""

import copy
import hashlib
import itertools
import json
from pathlib import Path

from .constraints import source_reference


HANDS = ("left", "right")
FINGERS = (1, 2, 3, 4, 5)


def confirmed_hands(piece):
    saved = {row["note_id"]: row for row in piece.get("annotations", {}).get("notes", [])}
    result = {}
    for note in piece["notes"]:
        hand = saved.get(note["id"], {}).get("hand", {})
        if hand.get("status") != "user_confirmed" or hand.get("value") not in HANDS:
            raise ValueError("Every note requires an explicitly user-confirmed hand: " + note["id"])
        result[note["id"]] = hand["value"]
    return result


def _overlap(first, second):
    return max(first["start"], second["start"]) < min(first["end"], second["end"]) - 1e-9


def _assignments(piece, rows):
    notes = {note["id"]: note for note in piece["notes"]}
    hands = confirmed_hands(piece)
    if not isinstance(rows, list) or len(rows) != len(notes):
        raise ValueError("Fingerings require exactly one assignment for every note")
    seen = set()
    for row in rows:
        if (not isinstance(row, dict) or set(row) != {"note_id", "hand", "finger"}
                or row.get("note_id") not in notes or row["note_id"] in seen
                or row.get("hand") not in HANDS or type(row.get("finger")) is not int
                or row["finger"] not in FINGERS):
            raise ValueError("Invalid fingering assignment")
        if row["hand"] != hands[row["note_id"]]:
            raise ValueError("Fingering hand conflicts with confirmed note hand: " + row["note_id"])
        seen.add(row["note_id"])
    fingers = {row["note_id"]: row["finger"] for row in rows}
    ordered = sorted(piece["notes"], key=lambda n: (n["start"], n["end"], n["id"]))
    for index, first in enumerate(ordered):
        for second in ordered[index + 1:]:
            if second["start"] >= first["end"] - 1e-9:
                break
            if (hands[first["id"]] == hands[second["id"]]
                    and fingers[first["id"]] == fingers[second["id"]]
                    and _overlap(first, second)):
                raise ValueError("One finger cannot cover overlapping notes in the F1-A model")
    return rows


def validate_fingerings(data, piece):
    if (not isinstance(data, dict) or set(data) != {"version", "status", "source", "notes"}
            or data.get("version") != "1" or data.get("status") != "user_confirmed"):
        raise ValueError("Invalid or unconfirmed fingerings")
    source = data["source"]
    if (not isinstance(source, dict) or set(source) != {"piece_id", "version_id", "sha256"}
            or source.get("piece_id") != piece.get("piece_id")
            or not isinstance(source.get("version_id"), str)
            or not isinstance(source.get("sha256"), str) or len(source["sha256"]) != 64
            or any(char not in "0123456789abcdef" for char in source["sha256"])):
        raise ValueError("Invalid fingering source reference")
    _assignments(piece, data["notes"])
    return data


def confirm_fingerings(piece, config):
    from .model import validate_piece
    validate_piece(piece)
    if not isinstance(config, dict) or config.get("source") != source_reference(piece):
        raise ValueError("Fingering confirmation source mismatch; review the current version")
    validate_fingerings(config, piece)
    updated = copy.deepcopy(piece)
    updated["fingerings"] = copy.deepcopy(config)
    digest = hashlib.sha256(json.dumps({"piece": piece, "fingerings": config},
                                      sort_keys=True, allow_nan=False).encode()).hexdigest()[:12]
    updated["parent_version"] = piece["version_id"]
    updated["version_id"] = "fingering-" + digest
    return validate_piece(updated)


def fingering_candidates(piece, limit=8):
    """Enumerate bounded non-crossing attack assignments; never confirm them."""
    from .model import validate_piece
    from .notation_voices import validate_notation_voices
    validate_piece(piece)
    if type(limit) is not int or not 1 <= limit <= 32:
        raise ValueError("Candidate limit must be an integer from 1 to 32")
    hands = confirmed_hands(piece)
    voices = piece.get("notation_voices")
    if voices is None:
        raise ValueError("Fingering candidates require complete user-confirmed notation_voices")
    validate_notation_voices(voices, piece)
    notes = {note["id"]: note for note in piece["notes"]}
    groups = []
    for hand in HANDS:
        members = [note for note in piece["notes"] if hands[note["id"]] == hand]
        for start in sorted({note["start"] for note in members}):
            group = sorted((note for note in members if abs(note["start"] - start) <= 1e-9),
                           key=lambda note: (note["pitch"], note["end"], note["id"]))
            groups.append((start, hand, group))
    groups.sort(key=lambda row: (row[0], row[1]))
    states = [({}, {})]
    for start, hand, group in groups:
        next_states = []
        for assigned, active in states:
            active = {ident: finger for ident, finger in active.items()
                      if notes[ident]["end"] > start + 1e-9}
            occupied = {finger for ident, finger in active.items() if hands[ident] == hand}
            available = [finger for finger in FINGERS if finger not in occupied]
            for choice in itertools.combinations(available, len(group)):
                choice = choice if hand == "right" else tuple(reversed(choice))
                new_assigned, new_active = dict(assigned), dict(active)
                for note, finger in zip(group, choice):
                    new_assigned[note["id"]] = finger
                    new_active[note["id"]] = finger
                next_states.append((new_assigned, new_active))
                if len(next_states) >= limit:
                    break
            if len(next_states) >= limit:
                break
        if not next_states:
            raise ValueError("No assignment fits the limited five-finger overlap model")
        states = next_states
    candidates = []
    ordered = sorted(piece["notes"], key=lambda n: (n["start"], n["pitch"], n["id"]))
    for assigned, _active in states:
        rows = [dict(note_id=n["id"], hand=hands[n["id"]], finger=assigned[n["id"]]) for n in ordered]
        _assignments(piece, rows)
        digest = hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()[:12]
        candidates.append({"id": "fingering-candidate-" + digest, "notes": rows})
    spans = {}
    for hand in HANDS:
        values = []
        members = [n for n in piece["notes"] if hands[n["id"]] == hand]
        for start in {n["start"] for n in members}:
            pitches = [n["pitch"] for n in members if abs(n["start"] - start) <= 1e-9]
            values.append(max(pitches) - min(pitches))
        spans[hand] = max(values, default=0)
    return {"version": "1", "status": "candidate", "source": source_reference(piece),
            "method": "bounded_non_crossing_attack_enumeration",
            "descriptive_attack_span_semitones": spans,
            "limitations": [
                "Unranked engineering combinations, not recommendations for a real performer",
                "No anatomy, technique, substitution, redistribution, tempo burden or injury-risk model",
                "Span and overlap checks are not playability verification"],
            "candidates": candidates}


def candidates_file(source, output, limit=8):
    from .model import read_json, write_json
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    write_json(output / "status.json", {"state": "running"})
    try:
        result = fingering_candidates(read_json(source), limit)
        write_json(output / "candidates.json", result)
        write_json(output / "status.json", {"state": "completed", "candidate_count": len(result["candidates"])})
        return {"output": str(output.resolve()), "candidate_count": len(result["candidates"]),
                "status": "candidate_only"}
    except Exception as exc:
        write_json(output / "status.json", {"state": "failed", "error": str(exc)})
        raise


def confirm_file(source, config_file, output):
    from .model import read_json, write_json
    from .pipeline import save_artifacts
    from .revision import compare
    original = read_json(source)
    updated = confirm_fingerings(original, read_json(config_file))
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
