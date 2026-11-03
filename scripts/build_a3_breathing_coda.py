"""Rewrite 158-172 s as three breathing answers to the preceding melody."""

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
OUT = ROOT / "work/symbolic-model-benchmark/aria-a3-breathing-coda-v8"


def write_midi(path: Path) -> None:
    source = mido.MidiFile(SOURCE)
    # This keeps the B4 begun at 157.40 sounding naturally until 158.73.
    events = literal.copy_prefix_at(source)
    order = 60_000

    # Three separate accompaniment breaths.  Each uses the preceding R2/S2
    # rolled-piano grammar, but releases before the next melodic answer.
    accompaniment = [
        # G#m(add9), first answer
        (159_020, 44, 1540, 44), (159_270, 51, 1200, 39),
        (159_560, 56, 850, 41), (159_900, 59, 480, 43),
        (160_230, 63, 410, 45),
        # Emaj7 -> C#m9, second and slightly broader answer
        (161_940, 40, 1420, 43), (162_180, 47, 1120, 39),
        (162_490, 52, 820, 41), (162_850, 56, 470, 43),
        (163_160, 59, 420, 45),
        (163_880, 37, 1460, 44), (164_120, 44, 1170, 39),
        (164_430, 52, 850, 42), (164_790, 56, 490, 44),
        (165_100, 59, 420, 45),
        # D#7(b9) -> G#m(add9), final release
        (166_220, 39, 1310, 43), (166_470, 46, 1020, 39),
        (166_770, 55, 730, 42), (167_100, 61, 430, 44),
        (168_030, 44, 2750, 42), (168_310, 51, 2250, 38),
        (168_650, 56, 1750, 41), (169_040, 59, 1210, 43),
        (169_470, 63, 760, 42),
    ]
    for event in accompaniment:
        order = base.add_note(events, *event, order)

    # The preceding phrase at 154.28-158.73 is B-C#-E-D#-C#-B.
    # These are three varied answers to that arch: each has a clear landing
    # and silence before the next one.  Short attacks are ornaments inside a
    # phrase, not a density quota.
    melody = [
        # Answer 1: descending release; enters only after the old B has ended.
        (159_080, 75, 430, 68), (159_620, 73, 760, 72),
        (160_570, 71, 720, 66),
        # Answer 2: lower-register rise and return.
        (162_080, 68, 720, 64), (162_950, 70, 270, 67),
        (163_330, 71, 790, 72), (164_300, 73, 330, 71),
        (164_760, 71, 820, 66),
        # Answer 3: compressed neighbour turn, then a long G# landing.
        (166_430, 70, 340, 64), (166_900, 68, 760, 67),
        (168_070, 71, 350, 70), (168_560, 70, 330, 66),
        (169_060, 68, 2400, 64),
    ]
    for event in melody:
        order = base.add_note(events, *event, order)

    # Pedal changes coincide with the three phrase breaths.
    for start, end, value in [
        (158_980, 161_420, 75),
        (161_900, 165_720, 78),
        (166_180, 171_520, 76),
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
    midi = OUT / "A3-S8-breathing-ending-full.mid"
    full = OUT / "A3-S8-breathing-ending-full.wav"
    lead = OUT / "A3-S8-breathing-coda-154-172s.wav"
    focus = OUT / "A3-S8-rewritten-158-172s.wav"
    rejected = OUT / "A3-S7-rejected-busy-coda-154-172s.wav"
    write_midi(midi)
    base.render(midi, full)
    base.crop(full, lead, 154.0, 172.0)
    base.crop(full, focus, 158.0, 172.0)
    base.crop(
        ROOT / "work/symbolic-model-benchmark/aria-a3-rhythm-matched-coda-v7/A3-S7-rhythm-matched-ending-full.wav",
        rejected, 154.0, 172.0,
    )
    files = [midi, full, lead, focus, rejected]
    manifest = {
        "status": "awaiting_user_listening_not_adopted",
        "rewrite_window_seconds": [158.0, 172.0],
        "prefix_audio_exact_before_158s": base.read_prefix(SOURCE_WAV, 158.0) == base.read_prefix(full, 158.0),
        "preceding_melody": "B4-C#5-E5-D#5-C#5-B4, final B4 releases at 158.73 s",
        "correction": "13 structural melody notes in three phrases; new entry waits until the preceding note releases; explicit phrase breaths replace onset-density matching",
        "phrase_starts_seconds": [159.08, 162.08, 166.43],
        "phrase_endings_seconds": [161.29, 165.58, 171.46],
        "midi_validation": base.validate_midi(midi),
        "files": {p.name: {"sha256": base.sha256(p), **(base.wav_stats(p) if p.suffix == ".wav" else {})} for p in files},
    }
    (OUT / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(manifest, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
