"""Validate an actual worker run without claiming transcription accuracy."""
import argparse
from pathlib import Path
import sys

import mido
import pretty_midi

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from piano_assistant.backends import TRANSKUN
from piano_assistant.backends.base import TranscriptionRequest, validate_result
from piano_assistant.model import read_json, write_json


def verify_note_roundtrip(actual, expected):
    # Quantization may merge distinct onset times; never pair different pitches by global onset rank.
    actual = sorted(actual, key=lambda n: (n.pitch, n.start, n.end))
    expected = sorted(expected, key=lambda n: (n["pitch"], n["start"], n["end"]))
    assert len(actual) == len(expected)
    for a, b in zip(actual, expected):
        assert a.pitch == b["pitch"] and a.velocity == b["velocity"]
        assert abs(a.start - b["start"]) < .001 and abs(a.end - b["end"]) < .001


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("output")
    args = parser.parse_args()
    output = Path(args.output).resolve()
    piece = read_json(output / "piece.json")
    validate_result(piece, TranscriptionRequest(Path(piece["source"]["path"]), output), TRANSKUN)
    assert piece["notes"], "Short music trial must contain notes"
    midi_path = output / "transcription.mid"
    assert not any(msg.type == "time_signature" for t in mido.MidiFile(midi_path).tracks for msg in t)
    midi = pretty_midi.PrettyMIDI(str(midi_path))
    actual = [n for i in midi.instruments for n in i.notes]
    expected = piece["notes"]
    verify_note_roundtrip(actual, expected)
    actual_cc = sorted([cc for i in midi.instruments for cc in i.control_changes if cc.number == 64],
                       key=lambda cc: (cc.time, cc.value))
    expected_cc = sorted(piece["pedals"], key=lambda cc: (cc["time"], cc["value"]))
    assert len(actual_cc) == len(expected_cc)
    for a, b in zip(actual_cc, expected_cc):
        assert a.value == b["value"] and abs(a.time - b["time"]) < .001
    result = {"status": "passed", "schema": piece["schema_version"], "engine": piece["engine"],
              "duration_seconds": piece["duration_seconds"], "notes": len(expected),
              "pedal_events": len(piece["pedals"]), "telemetry": read_json(output / "telemetry.json"),
              "midi_time_tolerance_seconds": .001, "accuracy": "not evaluated in 0.2-B"}
    write_json(output / "verification.json", result)
    print(result)


if __name__ == "__main__":
    main()
