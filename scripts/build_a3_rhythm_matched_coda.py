"""Rewrite 158-172 s with the sample's measured melodic-rhythm distribution."""

from __future__ import annotations

import copy
import json
import statistics
from pathlib import Path

import mido

import build_a3_literal_sample_coda as literal
import build_a3_thematic_coda as base


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "work/symbolic-model-benchmark/aria-a3-style-bridge-v2/A3-S2-style-bridge-full.mid"
SOURCE_WAV = ROOT / "work/symbolic-model-benchmark/aria-a3-style-bridge-v2/A3-S2-style-bridge-full.wav"
OUT = ROOT / "work/symbolic-model-benchmark/aria-a3-rhythm-matched-coda-v7"

MELODY_TIMES = [
    158.18, 158.61, 158.85, 159.32, 160.14, 160.35, 160.78, 161.10,
    161.73, 161.98, 162.43, 162.86, 163.76, 163.99, 164.47, 164.89,
    165.15, 165.81, 166.02, 166.46, 167.32, 167.56, 167.99,
]
MELODY_PITCHES = [
    71, 73, 75, 73, 71, 70, 71, 75, 73, 71, 70, 66,
    68, 70, 73, 71, 75, 73, 71, 70, 66, 70, 68,
]
MELODY_DURATIONS = [
    .35, .18, .36, .62, .16, .32, .55, .45, .19, .36, .34, .72,
    .18, .37, .31, .20, .52, .16, .35, .67, .18, .32, 2.65,
]
MELODY_VELOCITIES = [
    67, 72, 76, 70, 68, 64, 70, 78, 72, 69, 65, 68,
    71, 74, 78, 71, 77, 72, 68, 65, 64, 67, 70,
]


def rhythm_metrics(times: list[float]) -> dict[str, float | int]:
    intervals = [round(b - a, 3) for a, b in zip(times, times[1:])]
    return {
        "events": len(times),
        "median_ioi_seconds": round(statistics.median(intervals), 3),
        "mean_ioi_seconds": round(statistics.mean(intervals), 3),
        "short_ioi_under_0_30": sum(value < .30 for value in intervals),
        "long_ioi_over_0_70": sum(value > .70 for value in intervals),
    }


def write_midi(path: Path) -> None:
    source = mido.MidiFile(SOURCE)
    events = literal.copy_prefix_at(source)
    order = 50_000

    # Bass attacks retain the sample's variable 1.0-1.5 s harmonic breathing,
    # while the pitches form a new progression and do not copy its bass line.
    accompaniment = [
        (158_060, 44, 1230, 45), (158_260, 51, 930, 40),
        (158_560, 56, 610, 43), (158_940, 59, 390, 45),
        (159_180, 42, 1180, 46), (159_390, 49, 880, 40),
        (159_710, 54, 560, 43), (160_080, 61, 390, 46),
        (160_520, 40, 1310, 43), (160_750, 47, 1020, 39),
        (161_070, 52, 660, 42), (161_480, 56, 430, 45),
        (161_770, 37, 1260, 45), (161_990, 44, 960, 40),
        (162_310, 52, 620, 43), (162_700, 59, 410, 45),
        (163_150, 42, 1320, 47), (163_370, 49, 1010, 41),
        (163_700, 58, 650, 44), (164_110, 64, 430, 47),
        (164_470, 47, 1280, 43), (164_690, 54, 980, 40),
        (165_020, 59, 630, 43), (165_420, 63, 420, 45),
        (165_840, 39, 1260, 47), (166_060, 46, 960, 41),
        (166_390, 55, 620, 44), (166_790, 61, 410, 47),
        (167_120, 40, 1320, 42), (167_350, 47, 1010, 39),
        (167_680, 56, 650, 42), (168_090, 63, 430, 45),
        (168_480, 42, 1310, 45), (168_710, 49, 1000, 40),
        (169_040, 58, 640, 43), (169_450, 64, 420, 46),
        (169_350, 32, 2300, 39), (169_580, 39, 2000, 38),
        (169_900, 44, 1650, 41), (170_250, 51, 1200, 43),
        (170_650, 56, 800, 44), (171_000, 59, 450, 40),
    ]
    for event in accompaniment:
        order = base.add_note(events, *event, order)

    for time, pitch, duration, velocity in zip(
        MELODY_TIMES, MELODY_PITCHES, MELODY_DURATIONS, MELODY_VELOCITIES
    ):
        order = base.add_note(
            events, round(time * 1000), pitch, round(duration * 1000), velocity, order
        )

    for start, end, value in [
        (158_020, 160_430, 76), (160_490, 162_980, 79),
        (163_080, 165_730, 80), (165_790, 168_360, 82),
        (168_430, 171_300, 76),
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
    midi = OUT / "A3-S7-rhythm-matched-ending-full.mid"
    full = OUT / "A3-S7-rhythm-matched-ending-full.wav"
    old = OUT / "A3-S6-rejected-slow-coda-154-172s.wav"
    new = OUT / "A3-S7-rhythm-matched-coda-154-172s.wav"
    focus = OUT / "A3-S7-rewritten-158-172s.wav"
    write_midi(midi)
    base.render(midi, full)
    base.crop(
        ROOT / "work/symbolic-model-benchmark/aria-a3-developed-ending-coda-v6/A3-S6-developed-ending-full.wav",
        old, 154.0, 172.0,
    )
    base.crop(full, new, 154.0, 172.0)
    base.crop(full, focus, 158.0, 172.0)
    files = [midi, full, old, new, focus]
    manifest = {
        "status": "awaiting_user_listening_not_adopted",
        "source": str(SOURCE.relative_to(ROOT)),
        "rewrite_from_seconds": 158.0,
        "prefix_audio_exact_before_158s": base.read_prefix(SOURCE_WAV, 158.0) == base.read_prefix(full, 158.0),
        "measured_sample_ending_rhythm": {
            "events": 24, "median_ioi_seconds": 0.430,
            "short_ioi_under_0_30": 7, "long_ioi_over_0_70": 3,
        },
        "rejected_s6_rhythm": {
            "events": 16, "median_ioi_seconds": 0.680,
            "short_ioi_under_0_30": 0, "long_ioi_over_0_70": 6,
        },
        "s7_rhythm": rhythm_metrics(MELODY_TIMES),
        "anti_copy": "rhythm-cell durations are reordered; melody, bass, harmony, and inner voices are newly composed",
        "midi_validation": base.validate_midi(midi),
        "files": {p.name: {"sha256": base.sha256(p), **(base.wav_stats(p) if p.suffix == ".wav" else {})} for p in files},
    }
    (OUT / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(manifest, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
