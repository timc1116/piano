"""Rewrite the full 158-172 s coda from the source sample's final full phrase."""

from __future__ import annotations

import copy
import json
from collections import Counter
from pathlib import Path

import mido
import pretty_midi

import build_a3_thematic_coda as base


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "work/symbolic-model-benchmark/aria-a3-style-bridge-v2/A3-S2-style-bridge-full.mid"
SOURCE_WAV = ROOT / "work/symbolic-model-benchmark/aria-a3-style-bridge-v2/A3-S2-style-bridge-full.wav"
SAMPLE_MIDI = ROOT / "work/cross-work-value-F3-B/transcription/unnamed/transcription.mid"
SAMPLE_WAV = ROOT / "work/cross-work-value-F3-B/transcription/unnamed/decoded.wav"
OUT = ROOT / "work/symbolic-model-benchmark/aria-a3-literal-sample-coda-v5"
CUT = 158_000
SAMPLE_BEGIN = 35.169
SAMPLE_END = 45.732
TARGET_BEGIN = 158.050
TIME_SCALE = 1.20


def copy_prefix_at(source: mido.MidiFile) -> list[tuple[int, int, mido.Message]]:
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


def write_midi(path: Path) -> dict[str, object]:
    source = mido.MidiFile(SOURCE)
    events = copy_prefix_at(source)
    sample = pretty_midi.PrettyMIDI(str(SAMPLE_MIDI))
    sample_notes = sorted(
        [
            note for instrument in sample.instruments for note in instrument.notes
            if SAMPLE_BEGIN <= note.start < SAMPLE_END
        ],
        key=lambda note: (note.start, note.pitch),
    )
    order = 30_000
    copied_pitches = []
    for note in sample_notes:
        start = TARGET_BEGIN + (note.start - SAMPLE_BEGIN) * TIME_SCALE
        duration = max((note.end - note.start) * TIME_SCALE, 0.055)
        # Keep the actual sample dynamics, with only a short entrance blend.
        progress = min(max((start - TARGET_BEGIN) / 1.8, 0.0), 1.0)
        velocity = round(note.velocity * (0.82 + 0.18 * progress))
        # Preserve the source's final G# gravity instead of ending on a short
        # transcription attack followed by silence.
        if note.start >= 45.56 and note.pitch in (44, 68):
            duration = 2.05 if note.pitch == 44 else 1.90
        order = base.add_note(
            events, round(start * 1000), note.pitch, round(duration * 1000),
            max(1, min(127, velocity)), order,
        )
        copied_pitches.append(note.pitch)

    # Phrase-level pedal follows the transferred source phrase's breathing.
    for start, end, value in [
        (158_040, 161_050, 78), (161_090, 164_090, 82),
        (164_130, 167_200, 84), (167_250, 170_920, 80),
    ]:
        events.append((start, order, mido.Message("control_change", control=64, value=value, channel=0)))
        events.append((end, order + 1, mido.Message("control_change", control=64, value=0, channel=0)))
        order += 2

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
        "copied_sample_notes": len(sample_notes),
        "source_pitch_range": [min(copied_pitches), max(copied_pitches)],
        "source_phrase_seconds": [SAMPLE_BEGIN, SAMPLE_END],
        "target_phrase_seconds": [TARGET_BEGIN, TARGET_BEGIN + (SAMPLE_END - SAMPLE_BEGIN) * TIME_SCALE],
        "time_scale": TIME_SCALE,
        "transposition_semitones": 0,
    }


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    midi = OUT / "A3-S5-literal-sample-coda-full.mid"
    full = OUT / "A3-S5-literal-sample-coda-full.wav"
    source_ref = OUT / "source-sample-final-full-phrase.wav"
    old = OUT / "A3-S4-rejected-coda-154-172s.wav"
    new = OUT / "A3-S5-rewritten-coda-154-172s.wav"
    focus = OUT / "A3-S5-rewritten-158-172s.wav"
    transfer = write_midi(midi)
    base.render(midi, full)

    # Use soundfile here because the decoded source is WAVE_FORMAT_EXTENSIBLE.
    import soundfile as sf
    audio, rate = sf.read(SAMPLE_WAV, always_2d=True)
    first = round(SAMPLE_BEGIN * rate)
    last = min(round((SAMPLE_END + 2.0) * rate), len(audio))
    sf.write(source_ref, audio[first:last], rate, subtype="PCM_16")

    base.crop(
        ROOT / "work/symbolic-model-benchmark/aria-a3-sample-ending-coda-v4/A3-S4-sample-ending-coda-full.wav",
        old, 154.0, 172.0,
    )
    base.crop(full, new, 154.0, 172.0)
    base.crop(full, focus, 158.0, 172.0)
    files = [midi, full, source_ref, old, new, focus]
    manifest = {
        "status": "awaiting_user_listening_not_adopted",
        "source_continuation": str(SOURCE.relative_to(ROOT)),
        "source_sample_midi": str(SAMPLE_MIDI.relative_to(ROOT)),
        "rewrite_window_seconds": [158.0, 172.0],
        "unchanged_before_seconds": CUT / 1000,
        "prefix_audio_exact": base.read_prefix(SOURCE_WAV, CUT / 1000) == base.read_prefix(full, CUT / 1000),
        "method": "transfer every transcribed voice from the source sample's final full phrase; no contour-only approximation",
        "transfer": transfer,
        "midi_validation": base.validate_midi(midi),
        "files": {p.name: {"sha256": base.sha256(p), **(base.wav_stats(p) if p.suffix == ".wav" else {})} for p in files},
    }
    (OUT / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(manifest, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
