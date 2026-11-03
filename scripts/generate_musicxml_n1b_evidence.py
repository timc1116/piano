"""Generate the deterministic synthetic N1-B score used for render evidence."""

import json
from pathlib import Path

from piano_assistant.model import write_json
from piano_assistant.musicxml_io import export_musicxml, verify_musicxml_roundtrip
from piano_assistant.notation_voices import confirm_notation_voices
from piano_assistant.time_grid import TimeGrid


def main():
    output = Path("work/musicxml-N1-B/final-visual-fixed")
    output.mkdir(parents=True, exist_ok=True)
    grid = dict(
        version="1", status="user_confirmed", origin_seconds=0,
        tempo_map=[dict(beat=0, bpm=84), dict(beat=16, bpm=72),
                   dict(beat=28, bpm=96), dict(beat=46, bpm=76)],
        meter_map=[dict(bar=1, numerator=4, denominator=4),
                   dict(bar=5, numerator=3, denominator=4),
                   dict(bar=9, numerator=6, denominator=8)],
        pickup_quarters=0)
    clock = TimeGrid(grid)
    total_beats = clock.position_to_beat(25, 1)
    notes, annotations = [], []

    def add(ident, pitch, start, end, velocity, hand, role):
        notes.append(dict(id=ident, pitch=pitch, start=clock.beat_to_seconds(start),
                          end=clock.beat_to_seconds(end), velocity=velocity))
        annotations.append(dict(note_id=ident, locked=False,
            hand=dict(value=hand, status="user_confirmed"),
            role=dict(value=role, status="user_confirmed")))

    upper_ids, inner_ids, bass_ids = [], [], []
    scale = (72, 74, 76, 79, 77, 76, 74, 71)
    beat = 0
    while beat < total_beats:
        ident = "upper-%03d" % len(upper_ids)
        add(ident, scale[len(upper_ids) % len(scale)], beat, min(beat + 1, total_beats),
            76 + len(upper_ids) % 10, "right", "melody")
        upper_ids.append(ident)
        beat += 1
    for bar in range(1, 25):
        start, end = clock.position_to_beat(bar, 1), clock.position_to_beat(bar + 1, 1)
        length = end - start
        pattern = (bar - 1) % 4
        if pattern == 1:
            end = start + length / 2
        elif pattern == 2:
            start += 1
        elif pattern == 3:
            end = start + 1
        ident = "inner-%02d" % bar
        add(ident, (60, 64, 67, 65)[(bar - 1) % 4], start, end, 58, "right", "inner")
        inner_ids.append(ident)
    bar = 1
    while bar < 25:
        start = clock.position_to_beat(bar, 1)
        end = clock.position_to_beat(min(bar + 2, 25), 1)
        ident = "bass-%02d" % bar
        add(ident, (36, 41, 43, 38)[(bar // 2) % 4], start, end, 64, "left", "bass")
        bass_ids.append(ident)
        bar += 2
    piece = dict(
        schema_version="1.0", piece_id="synthetic-n1-b", version_id="grid-hands",
        title="Synthetic N1-B Visual Duration Validation",
        parent_version="original", source=dict(path="synthetic.mid", sha256="1" * 64),
        engine=dict(name="synthetic"), duration_seconds=clock.beat_to_seconds(total_beats),
        notes=notes, pedals=[], warnings=[], tempo=dict(status="unknown", bpm=None),
        meter=dict(status="unknown", value=None),
        preferences=dict(style="neutral", preserve_original_idea=True), time_grid=grid,
        annotations=dict(version="1", notes=annotations))
    piece = confirm_notation_voices(piece, dict(version="1", status="user_confirmed", voices=[
        dict(id="right-upper", hand="right", note_ids=upper_ids),
        dict(id="right-inner", hand="right", note_ids=inner_ids),
        dict(id="left-bass", hand="left", note_ids=bass_ids),
    ]))
    musicxml = output / "synthetic-complete-score.musicxml"
    write_json(output / "synthetic-piece.json", piece)
    export_musicxml(piece, musicxml)
    verification = verify_musicxml_roundtrip(piece, musicxml)
    (output / "verification.json").write_text(json.dumps(
        verification, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
