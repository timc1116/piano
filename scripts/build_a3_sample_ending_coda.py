"""Replace S2's cadence with a variation of the source sample's ending motive."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import mido
import soundfile as sf

import build_a3_thematic_coda as base


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "work/symbolic-model-benchmark/aria-a3-style-bridge-v2/A3-S2-style-bridge-full.mid"
SOURCE_WAV = ROOT / "work/symbolic-model-benchmark/aria-a3-style-bridge-v2/A3-S2-style-bridge-full.wav"
SAMPLE_WAV = ROOT / "work/cross-work-value-F3-B/transcription/unnamed/decoded.wav"
OUT = ROOT / "work/symbolic-model-benchmark/aria-a3-sample-ending-coda-v4"
CUT = 162_590


def write_midi(path: Path) -> None:
    source = mido.MidiFile(SOURCE)
    events = base.copy_prefix(source)
    order = 20_000

    # Continue R2's six-attack arpeggio grammar.  The final bass resolves to
    # G# rather than the B-major root assumed by the rejected S2/S3 endings.
    accompaniment = [
        (162_600, 44, 1450, 48), (162_810, 51, 1230, 42),
        (163_040, 56, 1010, 44), (163_230, 59, 780, 46),
        (163_470, 63, 590, 48), (163_660, 59, 380, 42),
        (164_050, 42, 1320, 44), (164_270, 49, 1110, 40),
        (164_500, 54, 900, 43), (164_700, 58, 690, 45),
        (164_950, 61, 500, 47), (165_140, 58, 310, 41),
        (165_400, 32, 3300, 39), (165_640, 39, 3050, 38),
        (165_880, 44, 2800, 41), (166_100, 51, 2500, 43),
        (166_360, 56, 2200, 46), (166_590, 59, 1950, 40),
    ]
    for event in accompaniment:
        order = base.add_note(events, *event, order)

    # Source-sample ending contour (from its final full phrase):
    # F#-A#-B-A#-B-A#-G#-A#-G#.  The timing is broadened, not copied literally.
    melody = [
        (162_590, 78, 330, 68), (163_000, 82, 340, 73),
        (163_420, 83, 300, 77), (163_800, 82, 280, 70),
        (164_160, 83, 300, 75), (164_530, 82, 360, 69),
        (165_010, 80, 480, 72), (165_580, 82, 380, 67),
        (166_100, 80, 2450, 70),
    ]
    for event in melody:
        order = base.add_note(events, *event, order)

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
    midi = OUT / "A3-S4-sample-ending-coda-full.mid"
    full = OUT / "A3-S4-sample-ending-coda-full.wav"
    sample = OUT / "source-sample-ending-reference-40s-end.wav"
    old = OUT / "A3-S3-wrong-opening-motive-coda-158-172s.wav"
    new = OUT / "A3-S4-sample-ending-coda-158-172s.wav"
    focus = OUT / "A3-S4-new-ending-from-162s.wav"
    write_midi(midi)
    base.render(midi, full)
    sample_audio, sample_rate = sf.read(SAMPLE_WAV, always_2d=True)
    sf.write(sample, sample_audio[round(40.0 * sample_rate):], sample_rate, subtype="PCM_16")
    base.crop(
        ROOT / "work/symbolic-model-benchmark/aria-a3-thematic-coda-v3/A3-S3-thematic-coda-full.wav",
        old, 158.0, 172.0,
    )
    base.crop(full, new, 158.0, 172.0)
    base.crop(full, focus, 162.0, None)
    files = [midi, full, sample, old, new, focus]
    manifest = {
        "status": "awaiting_user_listening_not_adopted",
        "source": str(SOURCE.relative_to(ROOT)),
        "unchanged_through_seconds": CUT / 1000,
        "prefix_audio_exact": base.read_prefix(SOURCE_WAV, CUT / 1000) == base.read_prefix(full, CUT / 1000),
        "source_sample_reference": str(SAMPLE_WAV.relative_to(ROOT)),
        "source_sample_ending_contour": ["F#", "A#", "B", "A#", "B", "A#", "G#", "A#", "G#"],
        "replacement": "broadened variation of the source sample's ending contour over R2-style arpeggio cells, resolving to G# minor colour",
        "midi_validation": base.validate_midi(midi),
        "files": {p.name: {"sha256": base.sha256(p), **(base.wav_stats(p) if p.suffix == ".wav" else {})} for p in files},
    }
    (OUT / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(manifest, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
