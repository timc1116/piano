"""Build a deterministic, melody-forward symbolic continuation for `未名`.

This is a listening benchmark, not an adopted project revision.  It deliberately
keeps the melody and accompaniment in separate registers, uses one acoustic
piano program, and renders through the project's existing offline SoundFont.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import subprocess

import mido
import numpy as np
import soundfile as sf


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "work" / "symbolic-continuation-benchmark"
SOURCE = ROOT / "work" / "cross-work-value-F3-B" / "transcription" / "unnamed" / "decoded.wav"
FLUIDSYNTH = (ROOT / "work" / "emotion-feasibility" / "render-tools" / "fluidsynth" /
              "fluidsynth-v2.6.1-win10-x64-cpp11" / "bin" / "fluidsynth.exe")
SOUNDFONT = ROOT / "work" / "emotion-feasibility" / "render-tools" / "GeneralUser-GS.sf2"

BOUNDARY_SECONDS = 43.9
BPM = 66
TPB = 480
BEATS_PER_BAR = 4


# The first phrase retains the transcribed opening contour D#–G#–A#–B.
MELODY = [
    [(0, 63, 1), (1, 68, 1), (2, 70, 1), (3, 71, 1)],
    [(0, 73, 1), (1, 71, 1), (2, 70, 1), (3, 71, 1)],
    [(0, 70, 1), (1, 68, 1), (2, 66, 1), (3, 68, 1)],
    [(0, 66, 2), (2, 63, 1), (3, 63, 1)],
    [(0, 68, 1), (1, 71, 1), (2, 75, 1), (3, 73, 1)],
    [(0, 71, 1), (1, 68, 1), (2, 66, 1), (3, 64, 1)],
    [(0, 66, 1), (1, 68, 1), (2, 70, 1), (3, 71, 1)],
    [(0, 73, 1), (1, 71, 1), (2, 70, 2)],
    [(0, 63, 1), (1, 68, 1), (2, 70, 1), (3, 73, 1)],
    [(0, 71, 1), (1, 75, 1), (2, 73, 1), (3, 71, 1)],
    [(0, 70, 1), (1, 73, 1), (2, 76, 1), (3, 75, 1)],
    [(0, 73, 1), (1, 75, 1), (2, 76, 1), (3, 78, 1)],
    [(0, 80, 1), (1, 78, 1), (2, 75, 1), (3, 71, 1)],
    [(0, 76, 1), (1, 75, 1), (2, 73, 1), (3, 71, 1)],
    [(0, 70, 1), (1, 71, 1), (2, 73, 1), (3, 70, 1)],
    [(0, 71, 4)],
]


# Eight-note arpeggios stay below middle C so the melody remains audible.
HARMONIES = [
    (40, [40, 47, 52, 56]),       # Emaj7
    (39, [39, 47, 51, 56]),       # G#m/D#
    (37, [37, 44, 49, 52]),       # C#m7
    (42, [42, 49, 54, 59]),       # F#sus
    (44, [44, 51, 56, 59]),       # G#m
    (40, [40, 47, 52, 56]),       # Emaj7
    (35, [35, 42, 47, 51]),       # B
    (42, [42, 49, 54, 58]),       # F#
    (40, [40, 47, 52, 56]),
    (39, [39, 47, 51, 56]),
    (37, [37, 44, 49, 52]),
    (42, [42, 49, 54, 58]),
    (44, [44, 51, 56, 59]),
    (40, [40, 47, 52, 56]),
    (42, [42, 49, 54, 59]),
    (35, [35, 42, 47, 51]),
]


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def seconds_to_tick(seconds: float) -> int:
    return round(mido.second2tick(seconds, TPB, mido.bpm2tempo(BPM)))


def beat_to_tick(beat: float) -> int:
    return round(beat * TPB)


def add_note(events: list, beat: float, pitch: int, duration: float,
             velocity: int, channel: int = 0) -> None:
    events.append((beat_to_tick(beat), 2, mido.Message(
        "note_on", note=pitch, velocity=velocity, channel=channel, time=0)))
    events.append((beat_to_tick(beat + duration), 1, mido.Message(
        "note_off", note=pitch, velocity=0, channel=channel, time=0)))


def write_midi(path: Path) -> dict:
    midi = mido.MidiFile(type=1, ticks_per_beat=TPB)
    meta = mido.MidiTrack()
    meta.append(mido.MetaMessage("track_name", name="Symbolic continuation", time=0))
    meta.append(mido.MetaMessage("set_tempo", tempo=mido.bpm2tempo(BPM), time=0))
    meta.append(mido.MetaMessage("time_signature", numerator=4, denominator=4, time=0))
    meta.append(mido.MetaMessage("key_signature", key="B", time=0))
    midi.tracks.append(meta)

    track = mido.MidiTrack()
    track.append(mido.MetaMessage("track_name", name="Acoustic Grand Piano", time=0))
    track.append(mido.Message("program_change", program=0, channel=0, time=0))
    events = []

    melody_count = 0
    accompaniment_count = 0
    for bar, phrase in enumerate(MELODY):
        base = bar * BEATS_PER_BAR
        phrase_level = 76 + min(bar, 12) // 3 * 2
        if bar >= 13:
            phrase_level -= (bar - 12) * 5
        for offset, pitch, length in phrase:
            add_note(events, base + offset, pitch, length * 0.92,
                     min(92, phrase_level + (2 if offset == 0 else 0)))
            melody_count += 1

        _, chord = HARMONIES[bar]
        pattern = [0, 1, 2, 1, 3, 2, 1, 2]
        for step, chord_index in enumerate(pattern):
            pitch = chord[chord_index]
            velocity = 37 + (step == 0) * 5 + min(bar, 12) // 4
            if bar == 15:
                # Final bar thins into a stable B-major chord.
                if step > 3:
                    continue
                pitch = [35, 47, 51, 54][step]
            add_note(events, base + step * 0.5, pitch, 0.43, velocity)
            accompaniment_count += 1

        # Half-pedal by bar, released just before the next harmony.
        events.append((beat_to_tick(base), 0, mido.Message(
            "control_change", control=64, value=72, channel=0, time=0)))
        events.append((beat_to_tick(base + 3.92), 0, mido.Message(
            "control_change", control=64, value=0, channel=0, time=0)))

    events.sort(key=lambda item: (item[0], item[1]))
    last_tick = 0
    for tick, _, message in events:
        message.time = tick - last_tick
        track.append(message)
        last_tick = tick
    track.append(mido.MetaMessage("end_of_track", time=TPB))
    midi.tracks.append(track)
    midi.save(path)
    return {
        "tempo_bpm": BPM,
        "bars": len(MELODY),
        "melody_note_count": melody_count,
        "accompaniment_note_count": accompaniment_count,
        "melody_pitch_range": [min(p for bar in MELODY for _, p, _ in bar),
                                max(p for bar in MELODY for _, p, _ in bar)],
        "accompaniment_pitch_range": [min(p for _, chord in HARMONIES for p in chord),
                                       max(p for _, chord in HARMONIES for p in chord)],
    }


def render(midi: Path, wav: Path) -> None:
    result = subprocess.run([
        str(FLUIDSYNTH), "-ni", "-F", str(wav), "-T", "wav", "-O", "s16",
        "-r", "44100", "-g", "0.2", "-R", "0", "-C", "0",
        str(SOUNDFONT), str(midi)], capture_output=True, text=True, timeout=120)
    if result.returncode:
        raise RuntimeError("FluidSynth failed: " + result.stderr[-1000:])


def stereo(audio: np.ndarray) -> np.ndarray:
    if audio.ndim == 1:
        return np.column_stack([audio, audio])
    if audio.shape[1] == 1:
        return np.repeat(audio, 2, axis=1)
    return audio[:, :2]


def audio_outputs(rendered: Path) -> dict:
    source, source_sr = sf.read(SOURCE, dtype="float32", always_2d=True)
    continuation, cont_sr = sf.read(rendered, dtype="float32", always_2d=True)
    if source_sr != cont_sr:
        raise RuntimeError(f"Sample-rate mismatch: {source_sr} vs {cont_sr}")
    source = stereo(source)
    continuation = stereo(continuation)

    # Match the rendered piano to the recent source level, within conservative bounds.
    boundary = round(BOUNDARY_SECONDS * source_sr)
    source_prefix = source[:boundary]
    source_rms = float(np.sqrt(np.mean(np.square(source_prefix[-round(3 * source_sr):]))))
    continuation_rms = float(np.sqrt(np.mean(np.square(continuation[:round(3 * source_sr)]))))
    gain = float(np.clip(source_rms / max(continuation_rms, 1e-9), 0.5, 2.0))
    continuation *= gain
    peak = float(np.max(np.abs(continuation)))
    if peak > 0.98:
        continuation *= 0.98 / peak

    # Short fade-in avoids a digital edge; the full file uses a 0.6 s equal-power crossfade.
    fade_in = round(0.08 * source_sr)
    continuation[:fade_in] *= np.linspace(0, 1, fade_in, dtype=np.float32)[:, None]
    continuation_path = OUT / "Symbolic-MIDI-continuation-only.wav"
    sf.write(continuation_path, continuation, source_sr, subtype="PCM_16")

    crossfade = round(0.6 * source_sr)
    full = np.concatenate([source_prefix[:-crossfade], np.zeros_like(continuation)], axis=0)
    fade_out_curve = np.cos(np.linspace(0, np.pi / 2, crossfade, dtype=np.float32))[:, None]
    fade_in_curve = np.sin(np.linspace(0, np.pi / 2, crossfade, dtype=np.float32))[:, None]
    full[len(source_prefix) - crossfade:len(source_prefix)] = (
        source_prefix[-crossfade:] * fade_out_curve + continuation[:crossfade] * fade_in_curve)
    full[len(source_prefix):] = continuation[crossfade:]
    full_path = OUT / "Symbolic-MIDI-full-original-plus-continuation.wav"
    sf.write(full_path, full, source_sr, subtype="PCM_16")

    transition_start = round((BOUNDARY_SECONDS - 5) * source_sr)
    transition_end = round((BOUNDARY_SECONDS + 10) * source_sr)
    transition = full[transition_start:transition_end]
    transition_path = OUT / "Symbolic-MIDI-transition-window-38.9-53.9s.wav"
    sf.write(transition_path, transition, source_sr, subtype="PCM_16")

    return {
        "sample_rate": source_sr,
        "source_boundary_seconds": BOUNDARY_SECONDS,
        "level_match_gain": gain,
        "crossfade_seconds": crossfade / source_sr,
        "continuation_seconds": len(continuation) / source_sr,
        "full_seconds": len(full) / source_sr,
        "transition_seconds": len(transition) / source_sr,
        "files": {
            "continuation": str(continuation_path.resolve()),
            "full": str(full_path.resolve()),
            "transition": str(transition_path.resolve()),
        },
    }


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    midi_path = OUT / "Symbolic-MIDI-continuation.mid"
    raw_wav = OUT / "Symbolic-MIDI-render-raw.wav"
    symbolic = write_midi(midi_path)
    render(midi_path, raw_wav)
    audio = audio_outputs(raw_wav)
    manifest = {
        "status": "listening_candidate_not_adopted",
        "method": "deterministic_symbolic_midi_continuation",
        "source_motif": "transcribed opening contour D#4-G#4-A#4-B4",
        "instrument": "General MIDI program 0 / Acoustic Grand Piano",
        "symbolic": symbolic,
        "audio": audio,
        "hashes": {path.name: sha256(path) for path in OUT.iterdir()
                   if path.is_file() and path.name != "manifest.json"},
        "limitations": [
            "The SoundFont timbre cannot match the phone recording exactly.",
            "This is a deterministic composition baseline, not a generative-model sample.",
            "The source transcription and B-major key estimate are candidates, not human-verified score truth.",
        ],
    }
    (OUT / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(manifest, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
