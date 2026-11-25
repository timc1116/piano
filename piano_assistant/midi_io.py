from importlib.metadata import version

"""MIDI parsing and exporting with explicit piece and controller semantics.

Absolute seconds are authoritative in Piece JSON.  This module documents
the encoding limits that cannot be inferred from a MIDI file, such as an
unknown beat grid or a calibrated confidence score.
"""

import pretty_midi
import mido

from .model import new_piece, validate_piece


def import_midi(path):
    midi = pretty_midi.PrettyMIDI(str(path))
    piece = new_piece(path, {"name": "midi-import", "library_version": version("pretty_midi")}, midi.get_end_time())
    for track, instrument in enumerate(midi.instruments):
        if instrument.is_drum:
            piece["warnings"].append("Drum track omitted from piano representation")
            continue
        for note in instrument.notes:
            piece["notes"].append({
                "id": "", "pitch": int(note.pitch), "start": float(note.start), "end": float(note.end),
                "velocity": int(note.velocity), "velocity_source": "source_midi",
                "activation_score": None, "confidence": None, "track": track,
                "origin": "source_midi", "program": int(instrument.program),
            })
        piece["pedals"].extend({"time": float(cc.time), "value": int(cc.value), "track": track} for cc in instrument.control_changes if cc.number == 64)
        if instrument.pitch_bends or any(cc.number != 64 for cc in instrument.control_changes):
            piece["warnings"].append("Piano export preserves notes and CC64 only; other controllers/pitch bends are not represented")
    piece["notes"].sort(key=lambda n: (n["start"], n["pitch"], n["track"]))
    for i, note in enumerate(piece["notes"]):
        note["id"] = "n%06d" % i
    times, tempi = midi.get_tempo_changes()
    piece["tempo"] = {"status": "midi_encoding_only", "bpm": None,
                      "source_map": [{"time": float(t), "bpm": float(b)} for t, b in zip(times, tempi)]}
    signatures = [{"time": float(x.time), "numerator": int(x.numerator), "denominator": int(x.denominator)} for x in midi.time_signature_changes]
    piece["meter"] = {"status": "source_midi" if signatures else "unknown", "value": signatures or None}
    piece["warnings"].append("MIDI tempo metadata is not an audio tempo estimate; source MIDI accuracy is not independently verified")
    return validate_piece(piece)


class MidiExportError(ValueError):
    """Valid symbolic data that cannot be exported without losing events."""


def validate_midi_export(piece):
    """Mandatory preflight for all exports; raises before writing."""
    validate_piece(piece)
    # A fixed encoding tempo preserves absolute performance timing. It is not an estimate.
    midi = pretty_midi.PrettyMIDI(initial_tempo=120, resolution=960)
    # MIDI note-off cannot identify individual overlapping instances of a pitch.
    # Reject before touching the destination; never silently shorten the JSON.
    ends = {}
    for note in sorted(piece["notes"], key=lambda n: n["start"]):
        start, end = (midi.time_to_tick(note[field]) for field in ("start", "end"))
        key = (note.get("track", 0), note["pitch"])
        if end <= start:
            raise MidiExportError("Note shorter than MIDI tick resolution: " + note["id"])
        if start < ends.get(key, -1):
            raise MidiExportError("Overlapping same-pitch MIDI notes are not safely representable: " + note["id"])
        ends[key] = end


def export_midi(piece, path):
    validate_midi_export(piece)
    midi = pretty_midi.PrettyMIDI(initial_tempo=120, resolution=960)
    tracks = {}
    for note in piece["notes"]:
        track = note.get("track", 0)
        instrument = tracks.setdefault(track, pretty_midi.Instrument(program=note.get("program", 0), name="Piano %s" % track))
        instrument.notes.append(pretty_midi.Note(note["velocity"], note["pitch"], note["start"], note["end"]))
    for event in piece.get("pedals", []):
        instrument = tracks.setdefault(event.get("track", 0), pretty_midi.Instrument(0))
        instrument.control_changes.append(pretty_midi.ControlChange(64, event["value"], event["time"]))
    midi.instruments = list(tracks.values())
    for signature in piece.get("meter", {}).get("value") or []:
        midi.time_signature_changes.append(pretty_midi.TimeSignature(signature["numerator"], signature["denominator"], signature["time"]))
    midi.write(str(path))
    # pretty_midi writes an implicit 4/4 even when no meter is known. Remove it.
    if not piece.get("meter", {}).get("value"):
        encoded = mido.MidiFile(str(path))
        for track in encoded.tracks:
            carry = 0
            kept = []
            for message in track:
                if message.type == "time_signature":
                    carry += message.time
                else:
                    message.time += carry
                    carry = 0
                    kept.append(message)
            track[:] = kept
        encoded.save(str(path))
