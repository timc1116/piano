"""Replace only S2's generic F#-D#-B cadence with an R2-style thematic coda."""

from __future__ import annotations

import copy
import hashlib
import json
import subprocess
import wave
from collections import Counter
from pathlib import Path

import mido
import numpy as np


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "work/symbolic-model-benchmark/aria-a3-style-bridge-v2/A3-S2-style-bridge-full.mid"
SOURCE_WAV = ROOT / "work/symbolic-model-benchmark/aria-a3-style-bridge-v2/A3-S2-style-bridge-full.wav"
OUT = ROOT / "work/symbolic-model-benchmark/aria-a3-thematic-coda-v3"
FLUIDSYNTH = (
    ROOT / "work/emotion-feasibility/render-tools/fluidsynth/"
    "fluidsynth-v2.6.1-win10-x64-cpp11/bin/fluidsynth.exe"
)
SOUNDFONT = ROOT / "work/emotion-feasibility/render-tools/GeneralUser-GS.sf2"
CUT = 162_590


def add_note(events: list[tuple[int, int, mido.Message]], start: int, pitch: int,
             duration: int, velocity: int, order: int) -> int:
    events.append((start, order, mido.Message("note_on", note=pitch, velocity=velocity, channel=0)))
    events.append((start + duration, order + 1,
                   mido.Message("note_on", note=pitch, velocity=0, channel=0)))
    return order + 2


def copy_prefix(source: mido.MidiFile) -> list[tuple[int, int, mido.Message]]:
    events = []
    active: Counter[tuple[int, int]] = Counter()
    absolute = 0
    order = -1_000_000
    for message in source.tracks[0]:
        absolute += message.time
        if message.type == "end_of_track":
            continue
        on = message.type == "note_on" and message.velocity > 0
        off = message.type == "note_off" or (message.type == "note_on" and message.velocity == 0)
        key = (getattr(message, "channel", 0), getattr(message, "note", -1))
        keep = absolute < CUT
        if absolute < CUT and on:
            active[key] += 1
        elif off and active[key] > 0:
            active[key] -= 1
            keep = True
        if keep:
            cloned = copy.copy(message)
            cloned.time = 0
            events.append((absolute, order, cloned))
            order += 1
    if any(active.values()):
        raise RuntimeError(f"Active prefix notes remain: {active}")
    return events


def write_midi(path: Path) -> None:
    source = mido.MidiFile(SOURCE)
    events = copy_prefix(source)
    order = 10_000

    # Continue R2's characteristic six-attack arpeggio, rather than switching
    # to a broad root-position chord.
    for start, pitch, duration, velocity in [
        (162_600, 44, 1320, 48), (162_810, 51, 1110, 42),
        (163_040, 56, 890, 44), (163_220, 59, 470, 46),
        (163_470, 63, 460, 48), (163_650, 59, 280, 43),
        (163_940, 40, 1330, 42), (164_170, 47, 1110, 40),
        (164_390, 52, 900, 43), (164_580, 56, 470, 45),
        (164_830, 63, 470, 47), (165_020, 59, 280, 42),
        (165_300, 39, 1580, 40), (165_530, 47, 1320, 39),
        (165_770, 54, 1100, 42), (165_980, 59, 870, 44),
        (166_240, 63, 720, 47), (166_450, 59, 520, 41),
    ]:
        order = add_note(events, start, pitch, duration, velocity, order)

    # The ending answers with the opening identity D#-G#-A#-B.  It is not a
    # descending tonic-triad slogan; the final harmony stays in B/D# inversion.
    for start, pitch, duration, velocity in [
        (162_590, 75, 500, 66), (163_160, 80, 510, 73),
        (163_790, 82, 430, 70), (164_320, 83, 2900, 78),
    ]:
        order = add_note(events, start, pitch, duration, velocity, order)

    events.sort(key=lambda item: (item[0], item[1]))
    result = mido.MidiFile(type=0, ticks_per_beat=source.ticks_per_beat)
    track = mido.MidiTrack()
    result.tracks.append(track)
    previous = 0
    for tick, _, message in events:
        message = copy.copy(message)
        message.time = tick - previous
        track.append(message)
        previous = tick
    track.append(mido.MetaMessage("end_of_track", time=500))
    result.save(path)


def render(midi: Path, wav: Path) -> None:
    completed = subprocess.run(
        [str(FLUIDSYNTH), "-ni", "-F", str(wav), "-r", "44100", "-g", "0.2",
         "-R", "0", "-C", "0", str(SOUNDFONT), str(midi)],
        cwd=ROOT, capture_output=True, text=True,
    )
    if completed.returncode:
        raise RuntimeError(completed.stderr[-2000:])


def crop(source: Path, target: Path, start: float, end: float | None) -> None:
    with wave.open(str(source), "rb") as reader:
        params = reader.getparams()
        rate = reader.getframerate()
        first = round(start * rate)
        last = reader.getnframes() if end is None else min(round(end * rate), reader.getnframes())
        reader.setpos(first)
        frames = reader.readframes(max(0, last - first))
    with wave.open(str(target), "wb") as writer:
        writer.setparams(params)
        writer.writeframes(frames)


def read_prefix(path: Path, seconds: float) -> tuple[tuple[int, int, int], bytes]:
    with wave.open(str(path), "rb") as reader:
        fmt = (reader.getnchannels(), reader.getsampwidth(), reader.getframerate())
        data = reader.readframes(round(seconds * reader.getframerate()))
    return fmt, data


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest().upper()


def wav_stats(path: Path) -> dict[str, float]:
    with wave.open(str(path), "rb") as reader:
        rate = reader.getframerate()
        channels = reader.getnchannels()
        frames = reader.getnframes()
        data = np.frombuffer(reader.readframes(frames), dtype="<i2").astype(np.float64) / 32768
    return {
        "duration_seconds": round(frames / rate, 6), "channels": channels,
        "peak": round(float(np.max(np.abs(data))), 8),
        "rms": round(float(np.sqrt(np.mean(data * data))), 8),
    }


def validate_midi(path: Path) -> dict[str, object]:
    mid = mido.MidiFile(path)
    tick = 0
    active: Counter[tuple[int, int]] = Counter()
    bad = 0
    notes = 0
    for message in mid.tracks[0]:
        tick += message.time
        if message.type == "note_on" and message.velocity > 0:
            active[(message.channel, message.note)] += 1
            notes += 1
        elif message.type == "note_off" or (message.type == "note_on" and message.velocity == 0):
            key = (message.channel, message.note)
            if active[key] <= 0:
                bad += 1
            else:
                active[key] -= 1
    return {"duration_seconds": tick / 1000, "notes": notes,
            "unmatched_note_offs": bad, "active_notes_at_end": sum(active.values())}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    midi = OUT / "A3-S3-thematic-coda-full.mid"
    full = OUT / "A3-S3-thematic-coda-full.wav"
    old = OUT / "A3-S2-old-coda-158-171s.wav"
    new = OUT / "A3-S3-thematic-coda-158-172s.wav"
    focus = OUT / "A3-S3-new-ending-from-162s.wav"
    write_midi(midi)
    render(midi, full)
    crop(SOURCE_WAV, old, 158.0, 171.0)
    crop(full, new, 158.0, 172.0)
    crop(full, focus, 162.0, None)
    files = [midi, full, old, new, focus]
    manifest = {
        "status": "awaiting_user_listening_not_adopted",
        "source": str(SOURCE.relative_to(ROOT)),
        "unchanged_through_seconds": CUT / 1000,
        "prefix_audio_exact": read_prefix(SOURCE_WAV, CUT / 1000) == read_prefix(full, CUT / 1000),
        "removed_cadence": "F#5-D#5-B4 (so-mi-do)",
        "replacement": "opening-motive echo D#5-G#5-A#5-B5 over three R2-style arpeggio cells, ending on B/D# rather than a root-position tonic slogan",
        "midi_validation": validate_midi(midi),
        "files": {p.name: {"sha256": sha256(p), **(wav_stats(p) if p.suffix == ".wav" else {})} for p in files},
    }
    (OUT / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(manifest, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
