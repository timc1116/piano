"""Deterministic synthetic fixtures. These are NOT real piano recordings."""

import json
from pathlib import Path

import numpy as np
import pretty_midi
import soundfile as sf


def write_case(root, name, notes, pedal=False, noise=False):
    midi = pretty_midi.PrettyMIDI(initial_tempo=120, resolution=960)
    piano = pretty_midi.Instrument(0)
    piano.notes = [pretty_midi.Note(85, pitch, start, start + duration) for pitch, start, duration in notes]
    if pedal:
        piano.control_changes = [pretty_midi.ControlChange(64, 127, 0), pretty_midi.ControlChange(64, 0, 11.8)]
    midi.instruments.append(piano)
    midi.write(str(root / (name + ".mid")))
    sr = 22050
    audio = np.zeros(int(sr * 13), dtype=np.float64)
    for pitch, start, duration in notes:
        length = min(duration + (1.3 if pedal else 0.08), 13 - start)
        t = np.arange(int(length * sr)) / sr
        freq = pretty_midi.note_number_to_hz(pitch)
        envelope = (1 - np.exp(-t * 200)) * np.exp(-t * 2)
        envelope *= np.minimum(1, np.maximum(0, (length - t) / 0.03))
        tone = sum((1 / harmonic ** 2) * np.sin(2 * np.pi * freq * harmonic * t) for harmonic in range(1, 7)) * envelope
        begin = int(start * sr)
        audio[begin:begin + len(tone)] += tone
    audio = audio / max(1, np.max(np.abs(audio))) * 0.7
    if noise:
        audio += np.random.default_rng(42).normal(0, 0.006, len(audio))
    sf.write(str(root / (name + ".wav")), audio, sr)


def main():
    root = Path("examples/fixtures")
    root.mkdir(parents=True, exist_ok=True)
    melody = [(p, 0.5 + i * 0.75, 0.55) for i, p in enumerate([60, 64, 67, 69, 67, 64, 62, 60, 60, 64, 67, 72])]
    chords = [[48, 60, 64, 67], [45, 60, 64, 69], [41, 60, 65, 69], [43, 59, 62, 67]]
    block = [(p, 0.5 + i * 2.5, 1.8) for i, pitches in enumerate(chords) for p in pitches]
    arpeggio = [(p, 0.5 + i * 2.5 + j * 0.35, 0.7) for i, pitches in enumerate(chords) for j, p in enumerate(pitches)]
    mixed = melody + [(48, 0.5, 2), (45, 3.5, 2), (41, 6.5, 2), (43, 9.5, 2)]
    jazz = [(p, 0.5 + i * 2.5, 1.8) for i, pitches in enumerate([[38, 57, 60, 64, 65], [43, 53, 59, 64, 69], [36, 55, 59, 62, 64], [45, 55, 61, 65, 70]]) for p in pitches]
    cases = {"single_melody": (melody, False, False), "block_chords": (block, False, False),
             "arpeggios": (arpeggio, False, False), "melody_accompaniment": (mixed, False, False),
             "pedal_like_decay": (block, True, False),
             "rubato": ([(p, s * (1 + 0.08 * np.sin(i)), d) for i, (p, s, d) in enumerate(melody)], False, False),
             "extended_chords": (jazz, False, False), "noise_added": (mixed, False, True),
             "intentional_altered_note": (melody[:4] + [(68, melody[4][1], melody[4][2])] + melody[5:], False, False),
             "incomplete_idea": (melody[:6], False, False)}
    for name, (notes, pedal, noise) in cases.items():
        write_case(root, name, notes, pedal, noise)
    (root / "manifest.json").write_text(json.dumps({"kind": "synthetic additive harmonic tones",
        "seed": 42, "license": "project-generated test data", "cases": list(cases),
        "limitations": "No acoustic piano, physical pedal or phone microphone was recorded. MIDI note ends differ from synthetic decay tails."}, indent=2) + "\n", encoding="utf-8")
    print("Generated %d synthetic cases in %s" % (len(cases), root))


if __name__ == "__main__":
    main()
