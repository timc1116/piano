"""Build a full-length MIDI-rendered guide for an ACE-Step Cover test.

The guide keeps the source transcription's absolute performance timing through
43.9 seconds.  Its continuation recombines complete source phrases with their
original rubato rather than quantizing them to a fixed tempo.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import subprocess

import mido


ROOT = Path(__file__).resolve().parents[1]
PIECE_PATH = ROOT / "work" / "cross-work-value-F3-B" / "transcription" / "unnamed" / "piece.json"
OUT = ROOT / "work" / "midi-conditioned-cover-benchmark"
FLUIDSYNTH = (ROOT / "work" / "emotion-feasibility" / "render-tools" / "fluidsynth" /
              "fluidsynth-v2.6.1-win10-x64-cpp11" / "bin" / "fluidsynth.exe")
SOUNDFONT = ROOT / "work" / "emotion-feasibility" / "render-tools" / "GeneralUser-GS.sf2"

BOUNDARY = 43.9
TEMPO = 500_000  # 120 BPM encoding only; seconds are preserved exactly.
TPB = 960

# Source-time phrases selected as whole expressive units.  The third phrase
# raises only the upper line for a modest registral climax while retaining the
# exact source onset pattern.
PHRASES = [
    {"start": 1.2445, "end": 15.50, "upper_octave": False, "label": "opening_statement"},
    {"start": 18.349, "end": 31.245, "upper_octave": False, "label": "middle_development"},
    {"start": 3.543, "end": 15.50, "upper_octave": True, "label": "upper_register_return"},
    {"start": 32.685, "end": 45.731, "upper_octave": False, "label": "source_cadential_coda"},
]
SECTION_GAP = 0.35
CONTINUATION_LEAD_IN = 0.40


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def seconds_to_tick(seconds: float) -> int:
    return round(mido.second2tick(seconds, TPB, TEMPO))


def add_note(events: list, start: float, end: float, pitch: int, velocity: int) -> None:
    if end <= start:
        return
    events.append((seconds_to_tick(start), 2, mido.Message(
        "note_on", note=max(0, min(127, pitch)), velocity=max(1, min(127, velocity)),
        channel=0, time=0)))
    events.append((seconds_to_tick(end), 1, mido.Message(
        "note_off", note=max(0, min(127, pitch)), velocity=0, channel=0, time=0)))


def add_pedal(events: list, time_s: float, value: int) -> None:
    events.append((seconds_to_tick(time_s), 0, mido.Message(
        "control_change", control=64, value=int(value), channel=0, time=0)))


def copy_interval(piece: dict, events: list, source_start: float, source_end: float,
                  target_start: float, upper_octave: bool = False,
                  taper: bool = False) -> dict:
    note_count = 0
    pedal_count = 0
    source_duration = source_end - source_start
    for note in piece["notes"]:
        if note["start"] < source_start or note["start"] >= source_end:
            continue
        relative_start = note["start"] - source_start
        relative_end = min(note["end"], source_end) - source_start
        pitch = int(note["pitch"])
        if upper_octave and pitch >= 63 and pitch <= 80:
            pitch = min(88, pitch + 12)
        velocity = int(note["velocity"])
        if taper:
            progress = relative_start / max(source_duration, 1e-9)
            if progress > 0.68:
                velocity = round(velocity * (1.0 - 0.35 * (progress - 0.68) / 0.32))
        add_note(events, target_start + relative_start,
                 target_start + relative_end, pitch, velocity)
        note_count += 1
    for pedal in piece.get("pedals", []):
        if source_start <= pedal["time"] < source_end:
            add_pedal(events, target_start + pedal["time"] - source_start, pedal["value"])
            pedal_count += 1
    # Never let a copied pedal state leak across the phrase boundary.
    add_pedal(events, target_start + source_duration, 0)
    return {"notes": note_count, "pedals": pedal_count, "duration": source_duration}


def build_midi(piece: dict, path: Path) -> dict:
    events = []
    # Preserve the original performance timing through the requested boundary.
    prefix = copy_interval(piece, events, 0.0, BOUNDARY, 0.0)
    add_pedal(events, BOUNDARY, 0)

    cursor = BOUNDARY + CONTINUATION_LEAD_IN
    sections = []
    for index, phrase in enumerate(PHRASES):
        stats = copy_interval(
            piece, events, phrase["start"], phrase["end"], cursor,
            upper_octave=phrase["upper_octave"],
            taper=index == len(PHRASES) - 1,
        )
        sections.append({
            **phrase,
            **stats,
            "target_start": cursor,
            "target_end": cursor + stats["duration"],
        })
        cursor += stats["duration"]
        if index != len(PHRASES) - 1:
            cursor += SECTION_GAP

    midi = mido.MidiFile(type=1, ticks_per_beat=TPB)
    meta = mido.MidiTrack()
    meta.append(mido.MetaMessage("track_name", name="Expressive MIDI cover guide", time=0))
    meta.append(mido.MetaMessage("set_tempo", tempo=TEMPO, time=0))
    midi.tracks.append(meta)
    track = mido.MidiTrack()
    track.append(mido.MetaMessage("track_name", name="Acoustic Grand Piano", time=0))
    track.append(mido.Message("program_change", program=0, channel=0, time=0))
    events.sort(key=lambda item: (item[0], item[1]))
    last_tick = 0
    for tick, _, message in events:
        message.time = tick - last_tick
        track.append(message)
        last_tick = tick
    track.append(mido.MetaMessage("end_of_track", time=seconds_to_tick(1.5)))
    midi.tracks.append(track)
    midi.save(path)
    return {
        "prefix": prefix,
        "sections": sections,
        "boundary_seconds": BOUNDARY,
        "continuation_start_seconds": BOUNDARY + CONTINUATION_LEAD_IN,
        "planned_end_seconds": cursor,
    }


def render(midi: Path, wav: Path) -> None:
    result = subprocess.run([
        str(FLUIDSYNTH), "-ni", "-F", str(wav), "-T", "wav", "-O", "s16",
        "-r", "44100", "-g", "0.2", "-R", "0", "-C", "0",
        str(SOUNDFONT), str(midi)], capture_output=True, text=True, timeout=120)
    if result.returncode:
        raise RuntimeError("FluidSynth failed: " + result.stderr[-1000:])


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    piece = json.loads(PIECE_PATH.read_text(encoding="utf-8"))
    midi_path = OUT / "expressive-full-guide.mid"
    wav_path = OUT / "expressive-full-guide.wav"
    plan = build_midi(piece, midi_path)
    render(midi_path, wav_path)
    with mido.MidiFile(midi_path) as midi:
        programs = [msg.program for track in midi.tracks for msg in track
                    if msg.type == "program_change"]
    manifest = {
        "status": "cover_input_not_output",
        "method": "source_timing_preserved_phrase_recombination",
        "plan": plan,
        "programs": programs,
        "files": {
            "midi": str(midi_path.resolve()),
            "wav": str(wav_path.resolve()),
        },
        "hashes": {
            midi_path.name: sha256(midi_path),
            wav_path.name: sha256(wav_path),
        },
        "limitations": [
            "The guide recombines transcribed source phrases; it is not a new model composition.",
            "Automatic transcription errors, if present, remain in the guide.",
            "The 120 BPM MIDI tempo is only an encoding clock; note seconds preserve source rubato.",
        ],
    }
    (OUT / "guide-manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(manifest, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
