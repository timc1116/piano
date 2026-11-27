"""Explicit fingerings and conservative, read-only engineering candidates."""

import copy
import hashlib
import itertools
import json
from pathlib import Path

from .constraints import source_reference


# Assemble the tuple for hands.
HANDS = ("left", "right")
FINGERS = (1, 2, 3, 4, 5)


def confirmed_hands(piece):
    # Index the selected entries as saved.
    saved = {row["note_id"]: row for row in piece.get("annotations", {}).get("notes", [])}
    result = {}
    # Process note from piece['notes'].
    for note in piece["notes"]:
        # Look up 'hand' on saved.get(note['id'], {}) for hand.
        hand = saved.get(note["id"], {}).get("hand", {})
        if hand.get("status") != "user_confirmed" or hand.get("value") not in HANDS:
            raise ValueError("Every note requires an explicitly user-confirmed hand: " + note["id"])
        result[note["id"]] = hand["value"]
    return result


def _overlap(first, second):
    return max(first["start"], second["start"]) < min(first["end"], second["end"]) - 1e-9


def _assignments(piece, rows):
    # Index the selected entries as notes.
    notes = {note["id"]: note for note in piece["notes"]}
    # Use confirmed hands to compute hands.
    hands = confirmed_hands(piece)
    # Reject this input when not isinstance(rows, list) or len(rows) != len(notes).
    if not isinstance(rows, list) or len(rows) != len(notes):
        raise ValueError("Fingerings require exactly one assignment for every note")
    # Snapshot seen as a set.
    seen = set()
    # Process row from rows.
    for row in rows:
        if (not isinstance(row, dict) or set(row) != {"note_id", "hand", "finger"}
                or row.get("note_id") not in notes or row["note_id"] in seen
                or row.get("hand") not in HANDS or type(row.get("finger")) is not int
                or row["finger"] not in FINGERS):
            raise ValueError("Invalid fingering assignment")
        # Reject this input when row['hand'] != hands[row['note_id']].
        if row["hand"] != hands[row["note_id"]]:
            raise ValueError("Fingering hand conflicts with confirmed note hand: " + row["note_id"])
        # Collect row['note_id'] in seen.
        seen.add(row["note_id"])
    # Index the selected entries as fingers.
    fingers = {row["note_id"]: row["finger"] for row in rows}
    # Order the entries for ordered.
    ordered = sorted(piece["notes"], key=lambda n: (n["start"], n["end"], n["id"]))
    # Process index, first from enumerate(ordered).
    for index, first in enumerate(ordered):
        # Process second from ordered[index + 1:].
        for second in ordered[index + 1:]:
            # Handle the case where second['start'] >= first['end'] - 1e-09.
            if second["start"] >= first["end"] - 1e-9:
                break
            if (hands[first["id"]] == hands[second["id"]]
                    and fingers[first["id"]] == fingers[second["id"]]
                    and _overlap(first, second)):
                raise ValueError("One finger cannot cover overlapping notes in the F1-A model")
    return rows


# Validate fingerings.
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
    # Assignments.
    _assignments(piece, data["notes"])
    return data


def confirm_fingerings(piece, config):
    from .model import validate_piece
    # Validate piece.
    validate_piece(piece)
    if not isinstance(config, dict) or config.get("source") != source_reference(piece):
        raise ValueError("Fingering confirmation source mismatch; review the current version")
    # Validate fingerings.
    validate_fingerings(config, piece)
    # Use deepcopy on copy to compute updated.
    updated = copy.deepcopy(piece)
    # Use deepcopy on copy to compute updated['fingerings'].
    updated["fingerings"] = copy.deepcopy(config)
    digest = hashlib.sha256(json.dumps({"piece": piece, "fingerings": config},
                                      sort_keys=True, allow_nan=False).encode()).hexdigest()[:12]
    updated["parent_version"] = piece["version_id"]
    # Combine the values for updated['version_id'].
    updated["version_id"] = "fingering-" + digest
    return validate_piece(updated)


def fingering_candidates(piece, limit=8):
    """Enumerate bounded non-crossing attack assignments; never confirm them."""
    from .model import validate_piece
    from .notation_voices import validate_notation_voices
    # Validate piece.
    validate_piece(piece)
    # Reject this input when type(limit) is not int or not 1 <= limit <= 32.
    if type(limit) is not int or not 1 <= limit <= 32:
        raise ValueError("Candidate limit must be an integer from 1 to 32")
    # Use confirmed hands to compute hands.
    hands = confirmed_hands(piece)
    # Look up 'notation_voices' on piece for voices.
    voices = piece.get("notation_voices")
    # Handle a missing voices.
    if voices is None:
        raise ValueError("Fingering candidates require complete user-confirmed notation_voices")
    # Validate notation voices.
    validate_notation_voices(voices, piece)
    # Index the selected entries as notes.
    notes = {note["id"]: note for note in piece["notes"]}
    groups = []
    # Process hand from HANDS.
    for hand in HANDS:
        # Collect the selected entries as members.
        members = [note for note in piece["notes"] if hands[note["id"]] == hand]
        # Process start from sorted({note['start'] for note in members}).
        for start in sorted({note["start"] for note in members}):
            # Order the entries for group.
            group = sorted((note for note in members if abs(note["start"] - start) <= 1e-9),
                           key=lambda note: (note["pitch"], note["end"], note["id"]))
            # Collect start, hand, group in groups.
            groups.append((start, hand, group))
    # Sort on groups.
    groups.sort(key=lambda row: (row[0], row[1]))
    # Assemble the list for states.
    states = [({}, {})]
    # Process start, hand, group from groups.
    for start, hand, group in groups:
        next_states = []
        # Process assigned, active from states.
        for assigned, active in states:
            # Index the selected entries as active.
            active = {ident: finger for ident, finger in active.items()
                      if notes[ident]["end"] > start + 1e-9}
            # Deduplicate entries for occupied.
            occupied = {finger for ident, finger in active.items() if hands[ident] == hand}
            # Collect the selected entries as available.
            available = [finger for finger in FINGERS if finger not in occupied]
            # Process choice from itertools.combinations(available, len(group)).
            for choice in itertools.combinations(available, len(group)):
                # Choose choice based on hand == 'right'.
                choice = choice if hand == "right" else tuple(reversed(choice))
                new_assigned, new_active = dict(assigned), dict(active)
                # Process note, finger from zip(group, choice).
                for note, finger in zip(group, choice):
                    new_assigned[note["id"]] = finger
                    new_active[note["id"]] = finger
                # Collect new assigned, new active in next states.
                next_states.append((new_assigned, new_active))
                # Handle the case where len(next_states) >= limit.
                if len(next_states) >= limit:
                    break
            # Handle the case where len(next_states) >= limit.
            if len(next_states) >= limit:
                break
        # Reject this input when no next states.
        if not next_states:
            raise ValueError("No assignment fits the limited five-finger overlap model")
        states = next_states
    # Start an empty list for candidates.
    candidates = []
    # Order the entries for ordered.
    ordered = sorted(piece["notes"], key=lambda n: (n["start"], n["pitch"], n["id"]))
    # Process assigned, active from states.
    for assigned, _active in states:
        # Collect the selected entries as rows.
        rows = [dict(note_id=n["id"], hand=hands[n["id"]], finger=assigned[n["id"]]) for n in ordered]
        # Assignments.
        _assignments(piece, rows)
        digest = hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()[:12]
        # Collect this entry in candidates.
        candidates.append({"id": "fingering-candidate-" + digest, "notes": rows})
    # Start an empty mapping for spans.
    spans = {}
    # Process hand from HANDS.
    for hand in HANDS:
        # Start an empty list for values.
        values = []
        # Collect the selected entries as members.
        members = [n for n in piece["notes"] if hands[n["id"]] == hand]
        # Process start from {n['start'] for n in members}.
        for start in {n["start"] for n in members}:
            # Collect the selected entries as pitches.
            pitches = [n["pitch"] for n in members if abs(n["start"] - start) <= 1e-9]
            # Collect max(pitches) - min(pitches) in values.
            values.append(max(pitches) - min(pitches))
        # Take the largest value for spans[hand].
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
    # Use path to compute output.
    output = Path(output)
    # Mkdir on output.
    output.mkdir(parents=True, exist_ok=False)
    # Write json.
    write_json(output / "status.json", {"state": "running"})
    try:
        # Use fingering candidates to compute result.
        result = fingering_candidates(read_json(source), limit)
        # Write json.
        write_json(output / "candidates.json", result)
        # Write json.
        write_json(output / "status.json", {"state": "completed", "candidate_count": len(result["candidates"])})
        return {"output": str(output.resolve()), "candidate_count": len(result["candidates"]),
                "status": "candidate_only"}
    except Exception as exc:
        # Write json.
        write_json(output / "status.json", {"state": "failed", "error": str(exc)})
        raise


def confirm_file(source, config_file, output):
    from .model import read_json, write_json
    from .pipeline import save_artifacts
    from .revision import compare
    # Use read json to compute original.
    original = read_json(source)
    # Use confirm fingerings to compute updated.
    updated = confirm_fingerings(original, read_json(config_file))
    # Use path to compute output.
    output = Path(output)
    # Mkdir on output.
    output.mkdir(parents=True, exist_ok=False)
    # Write json.
    write_json(output / "status.json", {"state": "running"})
    try:
        # Use save artifacts to compute result.
        result = save_artifacts(updated, output)
        # Write json.
        write_json(output / "comparison.json", compare(original, updated))
        return result
    except Exception as exc:
        # Write json.
        write_json(output / "status.json", {"state": "failed", "error": str(exc)})
        raise
