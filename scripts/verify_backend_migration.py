"""Run actual old/new CLI paths and compare with retained v0.1 artifacts."""

import argparse
from pathlib import Path
import subprocess
import sys

import mido
import pretty_midi

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from piano_assistant.model import read_json, write_json


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    root = Path(args.out).resolve()
    root.mkdir(parents=True, exist_ok=False)
    commands = {
        "legacy_audio": ["analyze", str(ROOT / "examples/fixtures/block_chords.wav")],
        "explicit_audio": ["analyze", str(ROOT / "examples/fixtures/block_chords.wav"), "--backend", "basic-pitch"],
        "legacy_midi": ["analyze", str(ROOT / "examples/fixtures/block_chords.mid")],
    }
    for name, arguments in commands.items():
        command = [sys.executable, "-m", "piano_assistant", *arguments, "--out", str(root / name)]
        completed = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, timeout=180)
        (root / (name + ".stdout.log")).write_text(completed.stdout, encoding="utf-8")
        (root / (name + ".stderr.log")).write_text(completed.stderr, encoding="utf-8")
        if completed.returncode:
            raise RuntimeError("Command failed; inspect logs: " + name)
    expected = read_json(ROOT / "examples/first_audio_run/piece.json")
    audio = read_json(root / "legacy_audio/piece.json")
    explicit = read_json(root / "explicit_audio/piece.json")
    assert audio == explicit
    for field in ("notes", "tempo", "meter", "pedals", "duration_seconds", "source", "warnings"):
        assert audio[field] == expected[field], "Regression in " + field
    assert audio["engine"]["model_sha256"] == expected["engine"]["model_sha256"]
    assert not any(msg.type == "time_signature" for track in mido.MidiFile(root / "legacy_audio/transcription.mid").tracks for msg in track)
    midi = pretty_midi.PrettyMIDI(str(root / "legacy_audio/transcription.mid"))
    actual = sorted([n for i in midi.instruments for n in i.notes], key=lambda n: (n.start, n.pitch, n.end))
    notes = sorted(audio["notes"], key=lambda n: (n["start"], n["pitch"], n["end"]))
    assert len(actual) == len(notes)
    for a, b in zip(actual, notes):
        assert a.pitch == b["pitch"] and a.velocity == b["velocity"]
        assert abs(a.start - b["start"]) < 0.001 and abs(a.end - b["end"]) < 0.001
    imported = read_json(root / "legacy_midi/piece.json")
    assert imported == read_json(ROOT / "examples/midi_reference/piece.json")
    result = {"status": "passed", "audio_notes": len(notes), "midi_notes": len(imported["notes"]),
              "audio_fields_exactly_match_v01": True, "explicit_matches_default": True,
              "midi_timing_tolerance_seconds": 0.001, "unknown_meter_preserved": True,
              "python": sys.version, "commands": commands}
    write_json(root / "result.json", result)
    print(result)


if __name__ == "__main__":
    main()
