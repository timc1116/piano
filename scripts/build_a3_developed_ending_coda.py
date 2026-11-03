"""Rewrite 158-172 s as a new phrase using the sample ending's grammar, not its notes."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import mido

import build_a3_literal_sample_coda as literal
import build_a3_thematic_coda as base


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "work/symbolic-model-benchmark/aria-a3-style-bridge-v2/A3-S2-style-bridge-full.mid"
SOURCE_WAV = ROOT / "work/symbolic-model-benchmark/aria-a3-style-bridge-v2/A3-S2-style-bridge-full.wav"
OUT = ROOT / "work/symbolic-model-benchmark/aria-a3-developed-ending-coda-v6"
CUT = 158_000


def write_midi(path: Path) -> None:
    source = mido.MidiFile(SOURCE)
    events = literal.copy_prefix_at(source)
    order = 40_000

    # New harmonic route.  It keeps the sample's delayed G# resolution but
    # does not reuse its final bass line or any complete accompaniment cell.
    accompaniment = [
        # G#m(add9): rising, irregularly spaced
        (158_080, 44, 2700, 45), (158_330, 51, 2150, 40),
        (158_710, 58, 1540, 42), (159_160, 59, 1110, 45),
        (159_720, 63, 760, 47),
        # Emaj7/G#: inner voice answers downward
        (160_930, 44, 2500, 43), (161_180, 52, 1780, 40),
        (161_570, 63, 720, 46), (162_060, 59, 680, 43),
        (162_620, 56, 720, 42),
        # C#m9 -> D#7(b9): harmonic rhythm accelerates once
        (163_380, 37, 2100, 44), (163_640, 44, 1640, 40),
        (164_020, 52, 1030, 43), (164_520, 59, 650, 45),
        (165_110, 39, 2100, 46), (165_360, 46, 1620, 41),
        (165_740, 55, 1040, 44), (166_250, 61, 690, 47),
        # Final G#m(add9): wide spacing and a non-root top voice
        (167_020, 32, 4100, 38), (167_320, 39, 3600, 37),
        (167_760, 44, 3100, 40), (168_280, 51, 2520, 43),
        (168_920, 58, 1880, 44), (169_640, 59, 1200, 41),
    ]
    for event in accompaniment:
        order = base.add_note(events, *event, order)

    # Newly composed melody.  What is retained from the sample is only its
    # grammar: neighbour-note rocking, a delayed descent, and final G# gravity.
    # No four-note sequence matches the sample ending.
    melody = [
        (158_240, 73, 520, 66), (158_860, 75, 420, 72),
        (159_380, 73, 570, 68), (160_060, 71, 470, 70),
        (160_640, 73, 620, 75), (161_380, 71, 520, 69),
        (162_020, 70, 590, 67), (162_740, 71, 760, 72),
        (163_650, 75, 520, 77), (164_290, 73, 520, 72),
        (164_930, 71, 620, 69), (165_700, 70, 720, 67),
        (166_620, 68, 900, 70), (167_760, 71, 500, 66),
        (168_390, 70, 520, 64), (169_080, 68, 2500, 68),
    ]
    for event in melody:
        order = base.add_note(events, *event, order)

    for start, end, value in [
        (158_040, 160_820, 76), (160_880, 163_180, 80),
        (163_300, 165_000, 78), (165_070, 166_900, 82),
        (166_980, 171_050, 76),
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


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    midi = OUT / "A3-S6-developed-ending-full.mid"
    full = OUT / "A3-S6-developed-ending-full.wav"
    old = OUT / "A3-S5-rejected-literal-coda-154-172s.wav"
    new = OUT / "A3-S6-developed-coda-154-172s.wav"
    focus = OUT / "A3-S6-rewritten-158-172s.wav"
    write_midi(midi)
    base.render(midi, full)
    base.crop(
        ROOT / "work/symbolic-model-benchmark/aria-a3-literal-sample-coda-v5/A3-S5-literal-sample-coda-full.wav",
        old, 154.0, 172.0,
    )
    base.crop(full, new, 154.0, 172.0)
    base.crop(full, focus, 158.0, 172.0)
    files = [midi, full, old, new, focus]
    manifest = {
        "status": "awaiting_user_listening_not_adopted",
        "source": str(SOURCE.relative_to(ROOT)),
        "rewrite_window_seconds": [158.0, 172.0],
        "prefix_audio_exact_before_158s": base.read_prefix(SOURCE_WAV, 158.0) == base.read_prefix(full, 158.0),
        "sample_ending_grammar_retained": [
            "neighbour-note rocking", "delayed descending release", "final G# gravity",
        ],
        "not_copied": [
            "sample melody", "sample rhythm", "sample bass line", "sample inner voices", "complete sample phrase",
        ],
        "new_harmony": "G#m(add9)-Emaj7/G#-C#m9-D#7(b9)-G#m(add9)",
        "midi_validation": base.validate_midi(midi),
        "files": {p.name: {"sha256": base.sha256(p), **(base.wav_stats(p) if p.suffix == ".wav" else {})} for p in files},
    }
    (OUT / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(manifest, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
