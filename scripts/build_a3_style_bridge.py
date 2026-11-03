"""Build A3-S2 by gradually transforming R2 without a hard stylistic cut.

R2 is preserved exactly through 139.17 s.  From there its own onset timing,
durations, dynamics, register, and arpeggio grammar remain the bridge.  Melody
changes first, harmony changes later, and only the final cadence adds events.
"""

from __future__ import annotations

import copy
import hashlib
import json
import subprocess
import wave
from collections import Counter, defaultdict, deque
from pathlib import Path

import mido
import numpy as np


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "work/symbolic-model-benchmark/aria-a3-tail-v1/A3-R2-full.mid"
SOURCE_WAV = ROOT / "work/symbolic-model-benchmark/aria-a3-tail-v1/A3-R2-full.wav"
OUT = ROOT / "work/symbolic-model-benchmark/aria-a3-style-bridge-v2"
FLUIDSYNTH = (
    ROOT / "work/emotion-feasibility/render-tools/fluidsynth/"
    "fluidsynth-v2.6.1-win10-x64-cpp11/bin/fluidsynth.exe"
)
SOUNDFONT = ROOT / "work/emotion-feasibility/render-tools/GeneralUser-GS.sf2"
UNCHANGED_UNTIL = 139_170
HARMONY_CHANGE_FROM = 152_130


# Existing R2 melody onsets are retained; only their pitch direction changes.
MELODY_TARGETS = [
    76, 78, 80, 82, 80, 78, 76, 75, 73, 75, 80, 82, 83, 82, 80, 78, 76,
    75, 73, 71, 70, 68, 71, 73, 76, 75, 73, 71, 75, 80, 82, 78,
]


# Each range revoices R2's existing lower/middle arpeggio events.  The number,
# timing, duration, and velocity of attacks stay unchanged.
HARMONY_WINDOWS = [
    (152_130, 153_440, [40, 47, 52, 56, 63, 59]),       # Emaj7/9
    (153_440, 154_760, [39, 47, 54, 59, 63, 59]),       # B/D#
    (154_760, 156_090, [40, 47, 52, 56, 63, 59]),       # Emaj7
    (156_090, 157_410, [42, 49, 54, 58, 64, 61]),       # F#7
    (157_410, 158_690, [37, 44, 52, 59, 63, 59]),       # C#m9
    (158_690, 159_980, [39, 46, 55, 61, 64, 61]),       # D#7(b9)
    (159_980, 161_310, [44, 51, 56, 59, 63, 59, 66]),   # G#m
    (161_310, 162_600, [42, 49, 54, 59, 64, 61]),       # F#sus/F#7
    (162_600, 162_700, [35, 42]),                        # begin final B cadence
]


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest().upper()


def parse_note_starts(mid: mido.MidiFile) -> list[tuple[int, int, int, int]]:
    tick = 0
    starts = []
    for index, message in enumerate(mid.tracks[0]):
        tick += message.time
        if message.type == "note_on" and message.velocity > 0:
            starts.append((index, tick, message.note, message.velocity))
    return starts


def make_pitch_map(mid: mido.MidiFile) -> dict[int, int]:
    starts = parse_note_starts(mid)
    mapping: dict[int, int] = {}

    melody = [item for item in starts if item[1] >= UNCHANGED_UNTIL and item[2] >= 68]
    if len(melody) != len(MELODY_TARGETS):
        raise RuntimeError(f"R2 melody contract changed: {len(melody)} != {len(MELODY_TARGETS)}")
    for (event_index, _, _, _), target in zip(melody, MELODY_TARGETS):
        mapping[event_index] = target

    for begin, end, targets in HARMONY_WINDOWS:
        accompaniment = [
            item for item in starts if begin <= item[1] < end and item[2] < 68
        ]
        if len(accompaniment) > len(targets):
            raise RuntimeError(
                f"Harmony window {begin}-{end} has {len(accompaniment)} events, "
                f"only {len(targets)} targets"
            )
        for (event_index, _, _, _), target in zip(accompaniment, targets):
            mapping[event_index] = target
    return mapping


def add_note(events: list[tuple[int, int, mido.Message]], start: int, pitch: int,
             duration: int, velocity: int, order: int) -> int:
    events.append((start, order, mido.Message("note_on", note=pitch, velocity=velocity, channel=0)))
    events.append((start + duration, order + 1,
                   mido.Message("note_on", note=pitch, velocity=0, channel=0)))
    return order + 2


def transform(path: Path) -> dict[str, object]:
    source = mido.MidiFile(SOURCE)
    if source.ticks_per_beat != 500:
        raise RuntimeError("R2 timing contract changed")
    pitch_map = make_pitch_map(source)

    absolute = 0
    events: list[tuple[int, int, mido.Message]] = []
    queues: dict[tuple[int, int], deque[int]] = defaultdict(deque)
    changed_melody = 0
    changed_harmony = 0
    for index, message in enumerate(source.tracks[0]):
        absolute += message.time
        if message.type == "end_of_track":
            continue
        cloned = copy.copy(message)
        cloned.time = 0
        if message.type == "note_on" and message.velocity > 0:
            target = pitch_map.get(index, message.note)
            queues[(message.channel, message.note)].append(target)
            cloned.note = target
            if target != message.note:
                if absolute < HARMONY_CHANGE_FROM and message.note >= 68:
                    changed_melody += 1
                elif message.note >= 68:
                    changed_melody += 1
                else:
                    changed_harmony += 1
        elif message.type == "note_off" or (message.type == "note_on" and message.velocity == 0):
            key = (message.channel, message.note)
            if not queues[key]:
                raise RuntimeError(f"Unmatched source note-off at {absolute}: {message}")
            cloned.note = queues[key].popleft()
        events.append((absolute, index, cloned))

    if any(queues.values()):
        raise RuntimeError("Transformed source left active note mappings")

    # Continue the source's ~0.2 s arpeggio spacing into a calm B(add9) cadence.
    order = len(source.tracks[0]) + 100
    for start, pitch, duration, velocity in [
        (162_860, 47, 3400, 43), (163_100, 51, 3100, 45),
        (163_360, 54, 2860, 47), (163_620, 61, 2500, 49),
        (163_880, 63, 2300, 52), (163_420, 75, 760, 67),
        (164_180, 71, 3300, 72),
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
    return {
        "changed_existing_melody_notes": changed_melody,
        "changed_existing_accompaniment_notes": changed_harmony,
        "added_final_cadence_notes": 7,
    }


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


def wav_stats(path: Path) -> dict[str, float]:
    with wave.open(str(path), "rb") as reader:
        rate = reader.getframerate()
        channels = reader.getnchannels()
        frames = reader.getnframes()
        data = np.frombuffer(reader.readframes(frames), dtype="<i2").astype(np.float64) / 32768
    return {
        "duration_seconds": round(frames / rate, 6),
        "channels": channels,
        "peak": round(float(np.max(np.abs(data))), 8),
        "rms": round(float(np.sqrt(np.mean(data * data))), 8),
    }


def validate_midi(path: Path) -> dict[str, object]:
    mid = mido.MidiFile(path)
    tick = 0
    active: Counter[tuple[int, int]] = Counter()
    bad = 0
    starts = 0
    pitches = []
    for message in mid.tracks[0]:
        tick += message.time
        if message.type == "note_on" and message.velocity > 0:
            active[(message.channel, message.note)] += 1
            starts += 1
            pitches.append(message.note)
        elif message.type == "note_off" or (message.type == "note_on" and message.velocity == 0):
            key = (message.channel, message.note)
            if active[key] <= 0:
                bad += 1
            else:
                active[key] -= 1
    return {
        "duration_seconds": round(tick / 1000, 3),
        "notes": starts,
        "pitch_range": [min(pitches), max(pitches)],
        "unmatched_note_offs": bad,
        "active_notes_at_end": sum(active.values()),
    }


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    midi = OUT / "A3-S2-style-bridge-full.mid"
    full = OUT / "A3-S2-style-bridge-full.wav"
    baseline = OUT / "A3-R2-baseline-132-166s.wav"
    candidate = OUT / "A3-S2-bridge-132-169s.wav"
    changed = OUT / "A3-S2-changed-part-from-139s.wav"
    edit_counts = transform(midi)
    render(midi, full)
    crop(SOURCE_WAV, baseline, 132.0, 166.0)
    crop(full, candidate, 132.0, 169.0)
    crop(full, changed, 139.0, None)

    files = [midi, full, baseline, candidate, changed]
    manifest = {
        "status": "awaiting_user_listening_not_adopted",
        "source": str(SOURCE.relative_to(ROOT)),
        "user_feedback_addressed": [
            "S1 stopped abruptly after the retained material",
            "S1 changed the established style all at once",
        ],
        "strategy": {
            "unchanged_r2_through_seconds": UNCHANGED_UNTIL / 1000,
            "melody_only_transition_seconds": [UNCHANGED_UNTIL / 1000, HARMONY_CHANGE_FROM / 1000],
            "gradual_harmony_and_texture_change_from_seconds": HARMONY_CHANGE_FROM / 1000,
            "cadence": "extends R2's existing ~0.2 s arpeggio spacing into B(add9)",
        },
        "prefix_audio_exact_through_139_17s": read_prefix(SOURCE_WAV, 139.17) == read_prefix(full, 139.17),
        "edit_counts": edit_counts,
        "midi_validation": validate_midi(midi),
        "files": {
            path.name: {"sha256": sha256(path), **(wav_stats(path) if path.suffix == ".wav" else {})}
            for path in files
        },
    }
    (OUT / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(manifest, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
