from importlib.metadata import version

"""MIDI parsing and exporting with explicit piece and controller semantics.

Absolute seconds are authoritative in Piece JSON.  This module documents
the encoding limits that cannot be inferred from a MIDI file, such as an
unknown beat grid or a calibrated confidence score.
"""

import pretty_midi
import mido

from .model import new_piece, validate_piece


# Import midi.
def import_midi(path):
    # Use pretty midi on pretty midi to compute midi.
    midi = pretty_midi.PrettyMIDI(str(path))
    # Use new piece to compute piece.
    piece = new_piece(path, {"name": "midi-import", "library_version": version("pretty_midi")}, midi.get_end_time())
    # Process track, instrument from enumerate(midi.instruments).
    for track, instrument in enumerate(midi.instruments):
        # Handle the case where instrument.is_drum.
        if instrument.is_drum:
            # Collect this entry in piece['warnings'].
            piece["warnings"].append("Drum track omitted from piano representation")
            continue
        # Process note from instrument.notes.
        for note in instrument.notes:
            # Collect this entry in piece['notes'].
            piece["notes"].append({
                "id": "", "pitch": int(note.pitch), "start": float(note.start), "end": float(note.end),
                "velocity": int(note.velocity), "velocity_source": "source_midi",
                "activation_score": None, "confidence": None, "track": track,
                "origin": "source_midi", "program": int(instrument.program),
            })
        # Merge these entries into piece['pedals'].
        piece["pedals"].extend({"time": float(cc.time), "value": int(cc.value), "track": track} for cc in instrument.control_changes if cc.number == 64)
        if instrument.pitch_bends or any(cc.number != 64 for cc in instrument.control_changes):
            # Collect this entry in piece['warnings'].
            piece["warnings"].append("Piano export preserves notes and CC64 only; other controllers/pitch bends are not represented")
    # Sort on piece['notes'].
    piece["notes"].sort(key=lambda n: (n["start"], n["pitch"], n["track"]))
    # Process i, note from enumerate(piece['notes']).
    for i, note in enumerate(piece["notes"]):
        # Use the remainder for note['id'].
        note["id"] = "n%06d" % i
    # Use get tempo changes on midi to compute times, tempi.
    times, tempi = midi.get_tempo_changes()
    piece["tempo"] = {"status": "midi_encoding_only", "bpm": None,
                      "source_map": [{"time": float(t), "bpm": float(b)} for t, b in zip(times, tempi)]}
    # Collect the selected entries as signatures.
    signatures = [{"time": float(x.time), "numerator": int(x.numerator), "denominator": int(x.denominator)} for x in midi.time_signature_changes]
    piece["meter"] = {"status": "source_midi" if signatures else "unknown", "value": signatures or None}
    # Collect this entry in piece['warnings'].
    piece["warnings"].append("MIDI tempo metadata is not an audio tempo estimate; source MIDI accuracy is not independently verified")
    return validate_piece(piece)


# Group the state and operations for midi export error.
class MidiExportError(ValueError):
    """Valid symbolic data that cannot be exported without losing events."""


# Validate midi export.
def validate_midi_export(piece):
    """Mandatory preflight for all exports; raises before writing."""
    # Validate piece.
    validate_piece(piece)
    # A fixed encoding tempo preserves absolute performance timing. It is not an estimate.
    midi = pretty_midi.PrettyMIDI(initial_tempo=120, resolution=960)
    # MIDI note-off cannot identify individual overlapping instances of a pitch.
    # Reject before touching the destination; never silently shorten the JSON.
    ends = {}
    # Process note from sorted(piece['notes'], key=lambda n: n['start']).
    for note in sorted(piece["notes"], key=lambda n: n["start"]):
        start, end = (midi.time_to_tick(note[field]) for field in ("start", "end"))
        # Assemble the tuple for key.
        key = (note.get("track", 0), note["pitch"])
        # Reject this input when end <= start.
        if end <= start:
            raise MidiExportError("Note shorter than MIDI tick resolution: " + note["id"])
        # Reject this input when start < ends.get(key, -1).
        if start < ends.get(key, -1):
            raise MidiExportError("Overlapping same-pitch MIDI notes are not safely representable: " + note["id"])
        ends[key] = end


# Export midi.
def export_midi(piece, path):
    # Validate midi export.
    validate_midi_export(piece)
    # Use pretty midi on pretty midi to compute midi.
    midi = pretty_midi.PrettyMIDI(initial_tempo=120, resolution=960)
    tracks = {}
    # Process note from piece['notes'].
    for note in piece["notes"]:
        # Look up 'track' on note for track.
        track = note.get("track", 0)
        # Use setdefault on tracks to compute instrument.
        instrument = tracks.setdefault(track, pretty_midi.Instrument(program=note.get("program", 0), name="Piano %s" % track))
        # Collect this entry in notes.
        instrument.notes.append(pretty_midi.Note(note["velocity"], note["pitch"], note["start"], note["end"]))
    # Process event from piece.get('pedals', []).
    for event in piece.get("pedals", []):
        # Use setdefault on tracks to compute instrument.
        instrument = tracks.setdefault(event.get("track", 0), pretty_midi.Instrument(0))
        # Collect this entry in control changes.
        instrument.control_changes.append(pretty_midi.ControlChange(64, event["value"], event["time"]))
    # Snapshot instruments as a list.
    midi.instruments = list(tracks.values())
    # Process signature from piece.get('meter', {}).get('value') or [].
    for signature in piece.get("meter", {}).get("value") or []:
        # Collect this entry in time signature changes.
        midi.time_signature_changes.append(pretty_midi.TimeSignature(signature["numerator"], signature["denominator"], signature["time"]))
    # Write on midi.
    midi.write(str(path))
    # pretty_midi writes an implicit 4/4 even when no meter is known. Remove it.
    if not piece.get("meter", {}).get("value"):
        # Use midi file on mido to compute encoded.
        encoded = mido.MidiFile(str(path))
        # Process track from encoded.tracks.
        for track in encoded.tracks:
            carry = 0
            kept = []
            # Process message from track.
            for message in track:
                # Handle the case where message.type == 'time_signature'.
                if message.type == "time_signature":
                    carry += message.time
                else:
                    message.time += carry
                    carry = 0
                    # Collect message in kept.
                    kept.append(message)
            track[:] = kept
        # Save on encoded.
        encoded.save(str(path))
