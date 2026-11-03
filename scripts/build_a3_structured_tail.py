"""Build a form-controlled replacement for the repetitive late tail of Aria A3.

The accepted A3 prefix is copied without changing any MIDI events before 90 s.
Only note-offs belonging to that prefix are retained after the cut.  The new tail
is deliberately planned as four contrasting sections instead of sampled as one
unconstrained continuation.
"""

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
SOURCE = ROOT / "work/symbolic-model-benchmark/aria-melody-v2/res_2.mid"
OUT = ROOT / "work/symbolic-model-benchmark/aria-a3-structured-v1"
FLUIDSYNTH = (
    ROOT
    / "work/emotion-feasibility/render-tools/fluidsynth/"
    / "fluidsynth-v2.6.1-win10-x64-cpp11/bin/fluidsynth.exe"
)
SOUNDFONT = ROOT / "work/emotion-feasibility/render-tools/GeneralUser-GS.sf2"
CUT_MS = 90_000


EVENTS: list[tuple[int, int, mido.Message]] = []
_ORDER = 0


def emit(ms: int, message: mido.Message) -> None:
    global _ORDER
    EVENTS.append((ms, _ORDER, message))
    _ORDER += 1


def note(start: float, pitch: int, duration: float, velocity: int, channel: int = 0) -> None:
    """Add a note in absolute seconds, with a small safety floor on duration."""
    begin = round(start * 1000)
    end = round((start + max(duration, 0.06)) * 1000)
    emit(begin, mido.Message("note_on", note=pitch, velocity=velocity, channel=channel))
    emit(end, mido.Message("note_on", note=pitch, velocity=0, channel=channel))


def chord(start: float, pitches: list[int], duration: float, velocity: int, spread: float = 0.0) -> None:
    """Add a softly rolled chord.  Upper notes are slightly brighter."""
    for index, pitch in enumerate(pitches):
        note(start + spread * index, pitch, duration - spread * index, velocity + min(index * 2, 6))


def pedal(start: float, end: float, value: int = 92) -> None:
    emit(round(start * 1000), mido.Message("control_change", control=64, value=value, channel=0))
    emit(round(end * 1000), mido.Message("control_change", control=64, value=0, channel=0))


def add_planned_tail() -> None:
    # I. Sparse dialogue (95.10-111.55): the four-note identity is stated once,
    # then answered by a different descending phrase.  Harmony: G#m -> Emaj7
    # -> C#m9 -> D#7, with irregular, non-looping accompaniment gestures.
    pedal(95.05, 99.05)
    chord(95.10, [44, 51, 56, 59], 3.45, 38, 0.055)  # G#m
    note(95.34, 63, 0.72, 66)  # D#5
    note(96.02, 68, 0.58, 75)  # G#5
    note(96.63, 70, 0.43, 72)  # A#5
    note(97.12, 71, 1.48, 82)  # B5
    note(98.78, 66, 0.52, 59)  # inner response

    pedal(99.18, 103.22)
    note(99.22, 40, 2.50, 37)
    note(99.46, 47, 1.92, 42)
    note(99.84, 56, 1.36, 45)
    note(100.28, 63, 1.05, 51)
    note(99.64, 78, 0.90, 80)  # F#6, phrase opens upward
    note(100.62, 76, 0.54, 75)
    note(101.23, 73, 0.67, 72)
    note(102.02, 71, 1.13, 70)

    pedal(103.38, 107.36)
    chord(103.42, [37, 44, 52, 59, 63], 3.30, 37, 0.065)  # C#m9
    note(103.82, 68, 0.50, 68)
    note(104.39, 71, 0.37, 73)
    note(104.84, 73, 0.84, 79)
    note(105.81, 76, 0.45, 75)
    note(106.35, 75, 0.86, 72)

    pedal(107.55, 111.48)
    note(107.58, 39, 2.84, 42)  # D# bass
    note(107.82, 46, 1.32, 40)
    note(108.13, 55, 1.00, 43)
    note(108.57, 61, 0.68, 48)
    note(109.08, 64, 0.55, 52)
    note(107.92, 73, 0.52, 70)
    note(108.54, 71, 0.47, 67)
    note(109.12, 70, 0.92, 76)
    note(110.18, 66, 0.44, 64)
    note(110.73, 63, 0.72, 68)

    # II. Development (111.62-129.12): accompaniment changes direction and
    # rhythm at every harmony.  The motif is interval-expanded and sequenced;
    # it is not restated as the original full phrase.
    pedal(111.58, 115.34)
    note(111.62, 40, 2.25, 45)
    note(111.84, 47, 0.72, 43)
    note(112.21, 52, 0.66, 46)
    note(112.68, 59, 0.58, 48)
    note(113.22, 63, 0.50, 52)
    note(113.84, 68, 0.72, 56)
    note(111.91, 71, 0.49, 68)
    note(112.50, 76, 0.45, 75)
    note(113.08, 78, 0.36, 78)
    note(113.54, 80, 0.83, 84)

    pedal(115.47, 118.42)
    chord(115.50, [42, 49, 57, 64], 2.55, 43, 0.035)  # F#/E colour
    note(115.78, 78, 0.46, 80)
    note(116.31, 75, 0.39, 74)
    note(116.78, 71, 0.58, 71)
    note(117.44, 73, 0.73, 77)

    pedal(118.55, 121.53)
    note(118.58, 39, 2.15, 48)
    note(118.80, 49, 0.54, 44)
    note(119.14, 55, 0.48, 48)
    note(119.55, 58, 0.43, 50)
    note(120.04, 61, 0.37, 54)
    note(120.48, 64, 0.66, 57)
    note(118.92, 75, 0.43, 75)
    note(119.43, 80, 0.38, 82)
    note(119.92, 82, 0.34, 86)
    note(120.36, 83, 0.91, 90)

    pedal(121.66, 124.92)
    chord(121.70, [44, 51, 59, 66], 2.86, 46, 0.045)
    note(122.02, 80, 0.44, 84)
    note(122.57, 78, 0.42, 81)
    note(123.10, 75, 0.50, 78)
    note(123.72, 71, 0.89, 73)

    pedal(125.05, 129.10)
    note(125.08, 37, 2.40, 45)  # C#7 -> F#sus
    note(125.29, 44, 0.61, 44)
    note(125.72, 53, 0.55, 48)
    note(126.20, 59, 0.47, 51)
    note(126.73, 63, 0.43, 55)
    note(127.24, 68, 0.70, 58)
    note(125.42, 73, 0.39, 73)
    note(125.90, 77, 0.42, 81)
    note(126.43, 80, 0.51, 88)
    note(127.05, 78, 0.58, 84)
    note(127.77, 73, 1.12, 76)

    # III. Varied thematic answer (129.30-145.26): a recognisable return in a
    # higher register, immediately diverted to a new cadence.  Texture changes
    # from arpeggiation to broad chordal breaths plus an answering inner voice.
    pedal(129.27, 133.20)
    chord(129.32, [39, 47, 54, 59, 66], 3.35, 43, 0.050)  # B/D#
    note(129.58, 75, 0.77, 70)
    note(130.31, 80, 0.63, 82)
    note(131.03, 82, 0.47, 79)
    note(131.58, 83, 1.35, 88)

    pedal(133.35, 137.18)
    chord(133.39, [40, 47, 56, 63, 71], 3.30, 42, 0.045)  # Emaj7
    note(133.72, 80, 0.42, 77)
    note(134.23, 78, 0.48, 75)
    note(134.82, 75, 0.60, 72)
    note(135.53, 76, 0.72, 76)
    note(136.39, 73, 0.58, 69)
    note(134.51, 63, 0.38, 48)
    note(135.96, 68, 0.40, 52)

    pedal(137.30, 141.28)
    chord(137.34, [37, 44, 52, 59, 63], 3.40, 40, 0.055)  # C#m9
    note(137.72, 71, 0.48, 68)
    note(138.31, 73, 0.44, 74)
    note(138.86, 76, 0.75, 80)
    note(139.76, 75, 0.42, 74)
    note(140.30, 71, 0.76, 70)

    pedal(141.42, 145.24)
    note(141.45, 42, 2.65, 43)
    chord(141.71, [49, 58, 64, 68], 2.72, 42, 0.045)  # F#7sus/add9
    note(141.90, 70, 0.45, 67)
    note(142.46, 71, 0.51, 73)
    note(143.09, 73, 0.54, 77)
    note(143.76, 70, 0.47, 71)
    note(144.34, 66, 0.74, 66)

    # IV. Coda (145.45-163.60): harmonic rhythm slows and the texture thins.
    # Only fragments of the opening identity remain; final B is approached via
    # a suspended dominant rather than another full loop.
    pedal(145.42, 149.52)
    chord(145.47, [44, 51, 59, 63], 3.52, 39, 0.060)
    note(145.83, 75, 0.62, 70)
    note(146.57, 80, 1.04, 78)
    note(147.78, 78, 0.58, 70)
    note(148.49, 75, 0.81, 67)

    pedal(149.70, 153.72)
    chord(149.74, [40, 47, 54, 56, 63], 3.46, 36, 0.060)
    note(150.14, 76, 0.53, 68)
    note(150.80, 75, 0.43, 66)
    note(151.36, 71, 0.84, 70)
    note(152.42, 68, 0.68, 62)

    pedal(153.89, 158.12)
    chord(153.93, [42, 49, 56, 59, 61, 66], 3.72, 38, 0.065)
    note(154.35, 70, 0.56, 66)
    note(155.04, 73, 0.66, 72)
    note(155.84, 71, 0.59, 68)
    note(156.57, 70, 1.18, 64)

    pedal(158.34, 163.62, 86)
    chord(158.39, [35, 47, 54, 61, 63, 66], 4.76, 34, 0.075)  # B(add9)
    note(158.82, 63, 0.60, 57)
    note(159.56, 68, 0.73, 64)
    note(160.47, 70, 0.64, 66)
    note(161.29, 71, 2.10, 72)


def copy_prefix(source: mido.MidiFile) -> list[tuple[int, int, mido.Message]]:
    """Copy every event before CUT_MS and only its outstanding note-offs later."""
    if source.ticks_per_beat != 500:
        raise ValueError("The source timing contract changed")
    copied: list[tuple[int, int, mido.Message]] = []
    active: Counter[tuple[int, int]] = Counter()
    absolute = 0
    order = -1_000_000
    for message in source.tracks[0]:
        absolute += message.time
        if message.type == "end_of_track":
            continue
        is_on = message.type == "note_on" and message.velocity > 0
        is_off = message.type == "note_off" or (message.type == "note_on" and message.velocity == 0)
        key = (getattr(message, "channel", 0), getattr(message, "note", -1))
        keep = absolute < CUT_MS
        if absolute < CUT_MS and is_on:
            active[key] += 1
        elif is_off and active[key] > 0:
            active[key] -= 1
            keep = True
        if keep:
            cloned = copy.copy(message)
            cloned.time = 0
            copied.append((absolute, order, cloned))
            order += 1
    if any(active.values()):
        raise RuntimeError(f"Prefix left active notes: {active}")
    return copied


def write_midi(path: Path) -> None:
    source = mido.MidiFile(SOURCE)
    add_planned_tail()
    combined = copy_prefix(source) + EVENTS
    combined.sort(key=lambda item: (item[0], item[1]))
    result = mido.MidiFile(type=0, ticks_per_beat=source.ticks_per_beat)
    track = mido.MidiTrack()
    result.tracks.append(track)
    previous = 0
    for absolute, _, message in combined:
        message = copy.copy(message)
        message.time = absolute - previous
        if message.time < 0:
            raise RuntimeError("Events are not monotonic")
        track.append(message)
        previous = absolute
    track.append(mido.MetaMessage("end_of_track", time=500))
    result.save(path)


def render(midi: Path, wav: Path) -> None:
    command = [
        str(FLUIDSYNTH), "-ni", "-F", str(wav), "-r", "44100", "-g", "0.2",
        "-R", "0", "-C", "0", str(SOUNDFONT), str(midi),
    ]
    completed = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
    if completed.returncode:
        raise RuntimeError(completed.stderr[-2000:])


def crop(source: Path, target: Path, start: float, end: float | None) -> None:
    with wave.open(str(source), "rb") as reader:
        params = reader.getparams()
        frame_rate = reader.getframerate()
        start_frame = round(start * frame_rate)
        end_frame = reader.getnframes() if end is None else min(round(end * frame_rate), reader.getnframes())
        reader.setpos(start_frame)
        frames = reader.readframes(max(0, end_frame - start_frame))
    with wave.open(str(target), "wb") as writer:
        writer.setparams(params)
        writer.writeframes(frames)


def wav_stats(path: Path) -> dict[str, float]:
    with wave.open(str(path), "rb") as reader:
        rate = reader.getframerate()
        channels = reader.getnchannels()
        width = reader.getsampwidth()
        raw = reader.readframes(reader.getnframes())
        duration = reader.getnframes() / rate
    if width != 2:
        raise ValueError("Expected signed 16-bit PCM")
    samples = np.frombuffer(raw, dtype="<i2").astype(np.float64) / 32768.0
    return {
        "duration_seconds": round(duration, 6),
        "channels": channels,
        "peak": round(float(np.max(np.abs(samples))), 8),
        "rms": round(float(np.sqrt(np.mean(samples * samples))), 8),
    }


def prefix_audio_exact(left: Path, right: Path, seconds: float) -> bool:
    def read_prefix(path: Path) -> tuple[tuple[int, int, int], bytes]:
        with wave.open(str(path), "rb") as reader:
            audio_format = (reader.getnchannels(), reader.getsampwidth(), reader.getframerate())
            frames = reader.readframes(round(seconds * reader.getframerate()))
        return audio_format, frames
    return read_prefix(left) == read_prefix(right)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest().upper()


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    midi = OUT / "A3-S1-structured-full.mid"
    full = OUT / "A3-S1-structured-full.wav"
    transition = OUT / "A3-S1-transition-80-116s.wav"
    tail = OUT / "A3-S1-new-tail-from-90s.wav"
    development = OUT / "A3-S1-development-111.5-129.3s.wav"
    return_and_coda = OUT / "A3-S1-varied-return-129-164s.wav"
    baseline_transition = OUT / "A3-R2-baseline-transition-80-116s.wav"
    write_midi(midi)
    render(midi, full)
    crop(full, transition, 80.0, 116.0)
    crop(full, tail, 90.0, None)
    crop(full, development, 111.5, 129.3)
    crop(full, return_and_coda, 129.0, 164.0)
    crop(
        ROOT / "work/symbolic-model-benchmark/aria-a3-tail-v1/A3-R2-full.wav",
        baseline_transition,
        80.0,
        116.0,
    )

    source = mido.MidiFile(SOURCE)
    candidate = mido.MidiFile(midi)
    def prefix_events(mid: mido.MidiFile) -> list[tuple[int, str]]:
        result = []
        tick = 0
        for msg in mid.tracks[0]:
            tick += msg.time
            if tick >= CUT_MS:
                break
            result.append((tick, str(msg.copy(time=0))))
        return result

    files = [midi, full, transition, tail, development, return_and_coda, baseline_transition]
    manifest = {
        "status": "awaiting_user_listening_not_adopted",
        "source": str(SOURCE.relative_to(ROOT)),
        "cut_seconds": 90.0,
        "prefix_events_before_cut_identical": prefix_events(source) == prefix_events(candidate),
        "prefix_audio_before_cut_exact": prefix_audio_exact(
            ROOT / "work/symbolic-model-benchmark/aria-melody-v2/A3-full.wav", full, 90.0
        ),
        "method": "form-controlled local MIDI rewrite; no model call and no source upload",
        "form": [
            {"name": "sparse_dialogue", "seconds": [95.1, 111.55], "harmony": "G#m-Emaj7-C#m9-D#7"},
            {"name": "development", "seconds": [111.62, 129.12], "harmony": "Emaj7-F#/E-D#7-G#m-C#7-F#sus"},
            {"name": "varied_thematic_answer", "seconds": [129.3, 145.26], "harmony": "B/D#-Emaj7-C#m9-F#7sus"},
            {"name": "coda", "seconds": [145.45, 163.62], "harmony": "G#m-Emaj9-F#sus-Badd9"},
        ],
        "constraints": {
            "theme": "short motive/contour recall, never copy the complete phrase with its accompaniment",
            "melody": "different direction and cadence in each section",
            "harmony": "bass motion, inversions/colour tones, applied dominant and changing harmonic rhythm",
            "texture": "sparse rolled dialogue -> active directional figuration -> chordal breaths -> thinning coda",
            "timing": "non-uniform phrase-level timing; no fixed 66-BPM grid reconstruction",
        },
        "files": {
            path.name: {"sha256": sha256(path), **(wav_stats(path) if path.suffix == ".wav" else {})}
            for path in files
        },
    }
    (OUT / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(manifest, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
