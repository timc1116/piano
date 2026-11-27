"""Independent multi-track arrangement contract.

Seconds remain authoritative.  This module deliberately does not reuse the
legacy piano MIDI importer/exporter: that path omits drums and is allowed to
normalise playback to a piano program.
"""

import copy
import hashlib
import math
from pathlib import Path

from .model import validate_piece


SCHEMA_VERSION = "ensemble-arrangement-1"
DRUM_CHANNEL = 9  # MIDI channel 10 in one-based user interfaces.
_TRACK_KINDS = {"base_audio", "instrument"}


def _finite_number(value):
    return type(value) in (int, float) and math.isfinite(value)


def _sha256(path):
    # Use sha256 on hashlib to compute digest.
    digest = hashlib.sha256()
    # Keep open on Path(path) scoped to this block.
    with Path(path).open("rb") as stream:
        # Process chunk from iter(lambda : stream.read(1024 * 1024), b'').
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            # Merge these entries into digest.
            digest.update(chunk)
    return digest.hexdigest()


def new_ensemble(piece, source_audio, duration_seconds, arrangement_id):
    """Create an empty, source-bound arrangement without changing *piece*.

    ``source_audio`` is the immutable recording/base stem.  The legacy piece
    remains a separate piano analysis representation and is only referenced by
    identity here.
    """
    # Validate piece.
    validate_piece(piece)
    # Use path to compute path.
    path = Path(source_audio)
    # Reject this input when not path.is_file().
    if not path.is_file():
        raise ValueError("Base audio does not exist")
    # Reject this input when not isinstance(arrangement_id, str) or not arrangement_id.
    if not isinstance(arrangement_id, str) or not arrangement_id:
        raise ValueError("arrangement_id must be a non-empty string")
    # Reject this input when not _finite_number(duration_seconds) or duration_seconds < 0.
    if not _finite_number(duration_seconds) or duration_seconds < 0:
        raise ValueError("Invalid duration_seconds")
    # Use sha256 to compute audio hash.
    audio_hash = _sha256(path)
    arrangement = {
        "schema_version": SCHEMA_VERSION,
        "arrangement_id": arrangement_id,
        "duration_seconds": float(duration_seconds),
        "timebase": {"unit": "seconds", "beat_map": None},
        "source": {
            "piece_id": piece["piece_id"],
            "version_id": piece["version_id"],
            "piece_source_sha256": piece["source"]["sha256"],
            "base_audio_sha256": audio_hash,
            "base_audio_bytes": path.stat().st_size,
        },
        "tracks": [{
            "id": "base-audio",
            "kind": "base_audio",
            "name": path.name,
            "source_sha256": audio_hash,
            "offset_seconds": 0.0,
            "gain_db": 0.0,
            "pan": 0.0,
        }],
    }
    return validate_ensemble(arrangement, source_audio=path, legacy_piece=piece)


# Validate ensemble.
def validate_ensemble(arrangement, source_audio=None, legacy_piece=None):
    """Validate routing, timing and immutable source bindings.

    Pass ``source_audio`` at trust boundaries to compare the contract with the
    actual base bytes.  Pass ``legacy_piece`` when the referenced piano
    representation is available.  The function validates but never mutates it.
    """
    # Reject this input when not isinstance(arrangement, dict).
    if not isinstance(arrangement, dict):
        raise ValueError("Ensemble arrangement must be an object")
    # Reject this input when arrangement.get('schema_version') != SCHEMA_VERSION.
    if arrangement.get("schema_version") != SCHEMA_VERSION:
        raise ValueError("Unsupported ensemble schema_version")
    if not isinstance(arrangement.get("arrangement_id"), str) or not arrangement["arrangement_id"]:
        raise ValueError("arrangement_id must be a non-empty string")
    # Look up 'duration_seconds' on arrangement for duration.
    duration = arrangement.get("duration_seconds")
    # Reject this input when not _finite_number(duration) or duration < 0.
    if not _finite_number(duration) or duration < 0:
        raise ValueError("Invalid duration_seconds")
    if arrangement.get("timebase") != {"unit": "seconds", "beat_map": None}:
        raise ValueError("MI-A1 supports authoritative seconds with no beat map")

    # Look up 'source' on arrangement for source.
    source = arrangement.get("source")
    required_source = {
        "piece_id", "version_id", "piece_source_sha256",
        "base_audio_sha256", "base_audio_bytes",
    }
    # Reject this input when not isinstance(source, dict) or set(source) != required_source.
    if not isinstance(source, dict) or set(source) != required_source:
        raise ValueError("Invalid ensemble source binding")
    # Process field from ('piece_id', 'version_id').
    for field in ("piece_id", "version_id"):
        # Reject this input when not isinstance(source[field], str) or not source[field].
        if not isinstance(source[field], str) or not source[field]:
            raise ValueError("Invalid source " + field)
    # Process field from ('piece_source_sha256', 'base_audio_sha256').
    for field in ("piece_source_sha256", "base_audio_sha256"):
        value = source[field]
        if (not isinstance(value, str) or len(value) != 64
                or any(character not in "0123456789abcdef" for character in value)):
            raise ValueError("Invalid source " + field)
    if type(source["base_audio_bytes"]) is not int or source["base_audio_bytes"] < 0:
        raise ValueError("Invalid source base_audio_bytes")

    # Look up 'tracks' on arrangement for tracks.
    tracks = arrangement.get("tracks")
    # Reject this input when not isinstance(tracks, list) or not tracks.
    if not isinstance(tracks, list) or not tracks:
        raise ValueError("Ensemble requires tracks")
    # Snapshot track ids as a set.
    track_ids = set()
    # Snapshot note ids as a set.
    note_ids = set()
    # Snapshot channels as a set.
    channels = set()
    # Start an empty list for base tracks.
    base_tracks = []
    # Process track from tracks.
    for track in tracks:
        if not isinstance(track, dict) or track.get("kind") not in _TRACK_KINDS:
            raise ValueError("Invalid ensemble track")
        # Look up 'id' on track for track id.
        track_id = track.get("id")
        if not isinstance(track_id, str) or not track_id or track_id in track_ids:
            raise ValueError("Track ids must be unique non-empty strings")
        # Collect track id in track ids.
        track_ids.add(track_id)
        # Handle the case where track['kind'] == 'base_audio'.
        if track["kind"] == "base_audio":
            # Collect track in base tracks.
            base_tracks.append(track)
            # Validate base track.
            _validate_base_track(track, source)
        else:
            # Validate instrument track.
            _validate_instrument_track(track, duration, note_ids, channels)
    # Reject this input when len(base_tracks) != 1.
    if len(base_tracks) != 1:
        raise ValueError("Ensemble requires exactly one base audio track")

    # Use the available source audio.
    if source_audio is not None:
        # Use path to compute path.
        path = Path(source_audio)
        # Reject this input when not path.is_file().
        if not path.is_file():
            raise ValueError("Base audio does not exist")
        if path.stat().st_size != source["base_audio_bytes"] or _sha256(path) != source["base_audio_sha256"]:
            raise ValueError("Base audio source mismatch")
    # Use the available legacy piece.
    if legacy_piece is not None:
        # Use deepcopy on copy to compute before.
        before = copy.deepcopy(legacy_piece)
        # Validate piece.
        validate_piece(legacy_piece)
        expected = (legacy_piece["piece_id"], legacy_piece["version_id"], legacy_piece["source"]["sha256"])
        actual = (source["piece_id"], source["version_id"], source["piece_source_sha256"])
        # Reject this input when actual != expected.
        if actual != expected:
            raise ValueError("Legacy piano source mismatch")
        # Reject this input when legacy_piece != before.
        if legacy_piece != before:
            raise AssertionError("Legacy piano validation changed the piece")
    return arrangement


# Validate base track.
def _validate_base_track(track, source):
    # Assemble the set for required.
    required = {"id", "kind", "name", "source_sha256", "offset_seconds", "gain_db", "pan"}
    # Reject this input when set(track) != required.
    if set(track) != required:
        raise ValueError("Invalid base audio track fields")
    # Reject this input when not isinstance(track['name'], str) or not track['name'].
    if not isinstance(track["name"], str) or not track["name"]:
        raise ValueError("Invalid base audio name")
    # Reject this input when track['source_sha256'] != source['base_audio_sha256'].
    if track["source_sha256"] != source["base_audio_sha256"]:
        raise ValueError("Base audio track source mismatch")
    # Reject this input when track['offset_seconds'] != 0.
    if track["offset_seconds"] != 0:
        raise ValueError("Base audio must remain at the shared zero point")
    # Reject this input when not _finite_number(track['gain_db']).
    if not _finite_number(track["gain_db"]):
        raise ValueError("Invalid base audio gain_db")
    # Reject this input when not _finite_number(track['pan']) or not -1 <= track['pan'] <= 1.
    if not _finite_number(track["pan"]) or not -1 <= track["pan"] <= 1:
        raise ValueError("Invalid base audio pan")


# Validate instrument track.
def _validate_instrument_track(track, duration, note_ids, channels):
    required = {
        "id", "kind", "name", "instrument", "role", "program", "bank_msb",
        "bank_lsb", "channel", "is_drum", "gain_db", "pan", "notes", "controllers",
    }
    # Reject this input when set(track) != required.
    if set(track) != required:
        raise ValueError("Invalid instrument track fields")
    # Process field from ('name', 'instrument', 'role').
    for field in ("name", "instrument", "role"):
        # Reject this input when not isinstance(track[field], str) or not track[field].
        if not isinstance(track[field], str) or not track[field]:
            raise ValueError("Invalid track " + field)
    # Process field from ('program', 'bank_msb', 'bank_lsb', 'channel').
    for field in ("program", "bank_msb", "bank_lsb", "channel"):
        value = track[field]
        # Choose high based on field == 'channel'.
        high = 15 if field == "channel" else 127
        # Reject this input when type(value) is not int or not 0 <= value <= high.
        if type(value) is not int or not 0 <= value <= high:
            raise ValueError("Invalid track " + field)
    # Reject this input when type(track['is_drum']) is not bool.
    if type(track["is_drum"]) is not bool:
        raise ValueError("Invalid track is_drum")
    # Reject this input when track['is_drum'] != (track['channel'] == DRUM_CHANNEL).
    if track["is_drum"] != (track["channel"] == DRUM_CHANNEL):
        raise ValueError("Drums require MIDI channel 10 and melodic tracks must avoid it")
    # Reject this input when track['channel'] in channels.
    if track["channel"] in channels:
        raise ValueError("Instrument tracks require distinct MIDI channels")
    # Collect track['channel'] in channels.
    channels.add(track["channel"])
    # Reject this input when not _finite_number(track['gain_db']).
    if not _finite_number(track["gain_db"]):
        raise ValueError("Invalid track gain_db")
    # Reject this input when not _finite_number(track['pan']) or not -1 <= track['pan'] <= 1.
    if not _finite_number(track["pan"]) or not -1 <= track["pan"] <= 1:
        raise ValueError("Invalid track pan")
    if not isinstance(track["notes"], list) or not isinstance(track["controllers"], list):
        raise ValueError("Track notes/controllers must be lists")
    # Process note from track['notes'].
    for note in track["notes"]:
        # Validate note.
        _validate_note(note, track["id"], duration, note_ids)
    # Process event from track['controllers'].
    for event in track["controllers"]:
        # Validate controller.
        _validate_controller(event, duration)


# Validate note.
def _validate_note(note, track_id, duration, note_ids):
    if not isinstance(note, dict) or set(note) != {"id", "pitch", "start", "end", "velocity", "origin"}:
        raise ValueError("Invalid ensemble note fields")
    ident = note["id"]
    # Reject this input when not isinstance(ident, str) or not ident or ident in note_ids.
    if not isinstance(ident, str) or not ident or ident in note_ids:
        raise ValueError("Ensemble note ids must be globally unique strings")
    # Collect ident in note ids.
    note_ids.add(ident)
    # Process field, low, high from (('pitch', 0, 127), ('velocity', 1, 127)).
    for field, low, high in (("pitch", 0, 127), ("velocity", 1, 127)):
        # Reject this input when type(note[field]) is not int or not low <= note[field] <= high.
        if type(note[field]) is not int or not low <= note[field] <= high:
            raise ValueError("Invalid ensemble note " + field)
    if not _finite_number(note["start"]) or not _finite_number(note["end"]):
        raise ValueError("Invalid ensemble note time")
    # Reject this input when not 0 <= note['start'] < note['end'] <= duration + 0.001.
    if not 0 <= note["start"] < note["end"] <= duration + .001:
        raise ValueError("Ensemble note outside shared timeline: " + ident)
    origin = note["origin"]
    if not isinstance(origin, dict) or set(origin) != {"type", "track_id"}:
        raise ValueError("Invalid ensemble note origin")
    if origin != {"type": "generated_arrangement", "track_id": track_id}:
        raise ValueError("Ensemble note origin must match its generated track")


# Validate controller.
def _validate_controller(event, duration):
    if not isinstance(event, dict) or set(event) != {"number", "value", "time"}:
        raise ValueError("Invalid controller fields")
    # Process field from ('number', 'value').
    for field in ("number", "value"):
        # Reject this input when type(event[field]) is not int or not 0 <= event[field] <= 127.
        if type(event[field]) is not int or not 0 <= event[field] <= 127:
            raise ValueError("Invalid controller " + field)
    if not _finite_number(event["time"]) or not 0 <= event["time"] <= duration + .001:
        raise ValueError("Controller outside shared timeline")
