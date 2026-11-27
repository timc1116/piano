"""Canonical Piece JSON representation.

Seconds are authoritative for note timing, and unknown musical facts remain
null or explicit status values instead of being guessed from MIDI defaults.
"""

import hashlib
import json
import math
from pathlib import Path


# Read json.
def read_json(path):
    """Read UTF-8 JSON while accepting a BOM at the file boundary."""
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


# Write json.
def write_json(path, data):
    """Write stable, readable JSON that refuses non-finite numeric values."""
    # Write text on Path(path).
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def sha256(path):
    # Use sha256 on hashlib to compute digest.
    digest = hashlib.sha256()
    # Keep open on Path(path) scoped to this block.
    with Path(path).open("rb") as stream:
        # Process chunk from iter(lambda : stream.read(1024 * 1024), b'').
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            # Merge these entries into digest.
            digest.update(chunk)
    return digest.hexdigest()


def new_piece(path, engine, duration):
    """Create the original Piece record for one transcription.

    The full source hash is the durable identity; the shorter piece_id is only
    a convenient project key. Timing stays in performance seconds, while tempo
    and meter remain explicitly unknown until someone confirms them.
    """
    # Use sha256 to compute fingerprint.
    fingerprint = sha256(path)
    return {
        "schema_version": "1.0", "piece_id": fingerprint[:16],
        "version_id": "original", "parent_version": None,
        "source": {"path": str(Path(path).resolve()), "sha256": fingerprint},
        "engine": engine, "duration_seconds": float(duration), "notes": [],
        "pedals": [], "tempo": {"status": "unknown", "bpm": None},
        "meter": {"status": "unknown", "value": None}, "warnings": [],
        "preferences": {"style": "neutral", "preserve_original_idea": True},
    }


# Validate piece.
def validate_piece(piece):
    """Validate a Piece mapping in place and return it.

    Validation is layered: first schema, note identity/ranges, then optional
    annotation, permission, review, and notation structures. ``None`` means
    evidence is unknown; it is not silently converted to a guessed value.
    """
    # Reject this input when piece.get('schema_version') != '1.0'.
    if piece.get("schema_version") != "1.0":
        raise ValueError("Unsupported piece schema_version")
    # Handle the case where 'time_grid' in piece.
    if "time_grid" in piece:
        from .time_grid import TimeGrid
        # Time grid.
        TimeGrid(piece["time_grid"])
    # Look up 'duration_seconds' on piece for duration.
    duration = piece.get("duration_seconds")
    if not isinstance(duration, (int, float)) or not math.isfinite(duration) or duration < 0:
        raise ValueError("Invalid duration_seconds")
    # Snapshot ids as a set.
    ids = set()
    # Process note from piece['notes'].
    for note in piece["notes"]:
        # Reject this input when not isinstance(note.get('id'), str) or note['id'] in ids.
        if not isinstance(note.get("id"), str) or note["id"] in ids:
            raise ValueError("Note ids must be unique strings")
        # Collect note['id'] in ids.
        ids.add(note["id"])
        # Process field, low, high from (('pitch', 0, 127), ('velocity', 1, 127)).
        for field, low, high in (("pitch", 0, 127), ("velocity", 1, 127)):
            # Reject this input when type(note[field]) is not int or not low <= note[field] <= high.
            if type(note[field]) is not int or not low <= note[field] <= high:
                raise ValueError("Invalid note " + field)
        start, end = note["start"], note["end"]
        if not all(isinstance(v, (int, float)) and math.isfinite(v) for v in (start, end)):
            raise ValueError("Invalid note time")
        # The 1 ms allowance absorbs serialization/MIDI roundoff at the file end.
        if not 0 <= start < end <= duration + 0.001:
            raise ValueError("Note interval outside piece duration")
        # Process field from ('confidence', 'activation_score').
        for field in ("confidence", "activation_score"):
            # Look up field on note for value.
            value = note.get(field)
            # Scores are only meaningful when the backend actually supplies them.
            if value is not None and (not isinstance(value, (int, float)) or not math.isfinite(value) or not 0 <= value <= 1):
                raise ValueError("Invalid " + field)
    # Handle the case where 'annotations' in piece.
    if "annotations" in piece:
        from .annotations import validate_annotations
        # Validate annotations.
        validate_annotations(piece["annotations"], ids)
    # Handle the case where 'notation_voices' in piece.
    if "notation_voices" in piece:
        from .notation_voices import validate_notation_voices
        # Validate notation voices.
        validate_notation_voices(piece["notation_voices"], piece)
    # Handle the case where 'fingerings' in piece.
    if "fingerings" in piece:
        from .fingering import validate_fingerings
        # Validate fingerings.
        validate_fingerings(piece["fingerings"], piece)
    # Handle the case where 'constraints' in piece.
    if "constraints" in piece:
        from .constraints import validate_constraints
        # Validate constraints.
        validate_constraints(piece["constraints"], piece)
    # Handle the case where 'protection' in piece.
    if "protection" in piece:
        from .protection import validate_protection
        # Validate protection.
        validate_protection(piece["protection"], piece)
    # Handle the case where 'review_marks' in piece.
    if "review_marks" in piece:
        from .review_marks import validate_marks
        # Validate marks.
        validate_marks(piece["review_marks"])
    # Handle the case where 'listening_review' in piece.
    if "listening_review" in piece:
        from .listening_review import validate_review
        # Validate review.
        validate_review(piece["listening_review"])
    # Process event from piece.get('pedals', []).
    for event in piece.get("pedals", []):
        if not math.isfinite(event["time"]) or not 0 <= event["time"] <= duration + 0.001:
            raise ValueError("Invalid pedal time")
        if type(event["value"]) is not int or not 0 <= event["value"] <= 127:
            raise ValueError("Invalid pedal value")
    return piece
