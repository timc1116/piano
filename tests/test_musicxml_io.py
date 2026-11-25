import subprocess
import sys
import wave
import xml.etree.ElementTree as ET

import pytest
from music21 import converter

from piano_assistant.musicxml_io import (
    MusicXMLExportError, export_musicxml, read_musicxml_notes, read_musicxml_structure,
    verify_musicxml_roundtrip, _notation_value,
)
from piano_assistant.notation_voices import confirm_notation_voices
from piano_assistant.time_grid import TimeGrid
from piano_assistant import project_store
from piano_assistant.midi_io import export_midi
from piano_assistant.model import new_piece, sha256, write_json


def notation_piece():
    notes = [
        dict(id="rh-c", pitch=60, start=0.0, end=0.5, velocity=80),
        dict(id="rh-e", pitch=64, start=0.0, end=0.5, velocity=72),
        dict(id="rh-g", pitch=67, start=0.5, end=1.0, velocity=76),
        dict(id="lh-c", pitch=48, start=0.0, end=1.0, velocity=68),
    ]
    annotations = []
    for note in notes:
        hand = "left" if note["id"].startswith("lh") else "right"
        role = "bass" if hand == "left" else ("melody" if note["id"] == "rh-g" else "inner")
        annotations.append(dict(
            note_id=note["id"], locked=False,
            hand=dict(value=hand, status="user_confirmed"),
            role=dict(value=role, status="user_confirmed"),
        ))
    return dict(
        schema_version="1.0", piece_id="synthetic-n1-a", version_id="grid-hands",
        parent_version="original", source=dict(path="synthetic.mid", sha256="0" * 64),
        engine=dict(name="synthetic"), duration_seconds=2.0,
        notes=notes, pedals=[], warnings=[],
        tempo=dict(status="unknown", bpm=None), meter=dict(status="unknown", value=None),
        preferences=dict(style="neutral", preserve_original_idea=True),
        time_grid=dict(version="1", status="user_confirmed", origin_seconds=0,
                       tempo_map=[dict(beat=0, bpm=120)],
                       meter_map=[dict(bar=1, numerator=4, denominator=4)],
                       pickup_quarters=0),
        annotations=dict(version="1", notes=annotations),
    )


@pytest.mark.parametrize("ticks, expected", [
    (3840, ("whole", 0)), (1920, ("half", 0)), (960, ("quarter", 0)),
    (2880, ("half", 1)), (1440, ("quarter", 1)), (720, ("eighth", 1)),
    (1680, ("quarter", 2)),
])
def test_exact_visual_note_types_and_dots(ticks, expected):
    assert _notation_value(ticks, "test") == expected


def test_confirmed_piano_musicxml_roundtrip(tmp_path):
    piece = notation_piece()
    target = tmp_path / "score.musicxml"
    result = export_musicxml(piece, target)
    assert result["contract"] == "musicxml-n1-b-1"
    text = target.read_text("utf-8")
    assert '<score-partwise version="4.0">' in text
    assert '<software>Muse</software>' in text
    assert '<staves>2</staves>' in text
    assert '<time>' in text and '<beats>4</beats>' in text
    assert 'seconds-authoritative' in text
    root = ET.parse(target).getroot()
    pitched = [n for n in root.findall('.//note') if n.find('rest') is None]
    assert [n.findtext('type') for n in pitched] == ['quarter', 'quarter', 'quarter', 'half']
    assert all(n.findtext('type') == 'half' for n in root.findall('.//note[rest]'))
    rows = read_musicxml_notes(target)
    assert {row["id"] for row in rows} == {note["id"] for note in piece["notes"]}
    assert {row["hand"] for row in rows} == {"left", "right"}
    assert verify_musicxml_roundtrip(piece, target)["notes"] == 4
    parsed = converter.parse(target)
    # music21 exposes the two staves as two related PartStaff objects.
    assert len(parsed.parts) == 2
    assert sum(len(element.pitches) for part in parsed.parts for element in part.recurse().notes) == 4
    with pytest.raises(FileExistsError):
        export_musicxml(piece, target)


@pytest.mark.parametrize("mutation, message", [
    (lambda p: p.pop("time_grid"), "confirmed time grid"),
    (lambda p: p["time_grid"].update(meter_map=[]), "time signature"),
    (lambda p: p["annotations"]["notes"][0]["hand"].update(status="candidate"), "confirmed hand"),
    (lambda p: p["pedals"].append(dict(time=.25, value=127, track=0)), "CC64"),
    (lambda p: p["notes"][2].update(start=.5002), "notation grid"),
    (lambda p: p["notes"][2].update(start=.25), "confirmed voices"),
])
def test_ambiguity_or_unsupported_notation_is_rejected_without_output(tmp_path, mutation, message):
    piece = notation_piece()
    mutation(piece)
    target = tmp_path / "rejected.musicxml"
    with pytest.raises(MusicXMLExportError, match=message):
        export_musicxml(piece, target)
    assert not target.exists()


def test_roundtrip_verifier_detects_changed_pitch(tmp_path):
    piece = notation_piece()
    target = tmp_path / "score.musicxml"
    export_musicxml(piece, target)
    changed = target.read_text("utf-8").replace("<step>C</step>", "<step>D</step>", 1)
    target.write_text(changed, encoding="utf-8")
    with pytest.raises(ValueError, match="roundtrip note mismatch"):
        verify_musicxml_roundtrip(piece, target)


def test_reader_rejects_visual_type_that_disagrees_with_duration(tmp_path):
    piece = notation_piece()
    target = tmp_path / "score.musicxml"
    export_musicxml(piece, target)
    changed = target.read_text("utf-8").replace("<type>quarter</type>", "<type>half</type>", 1)
    target.write_text(changed, encoding="utf-8")
    with pytest.raises(ValueError, match="visual duration"):
        read_musicxml_structure(target)


def test_unrepresentable_visual_duration_is_rejected_before_output(tmp_path):
    piece = notation_piece()
    tick_seconds = (1 / 960) * 60 / 120
    piece["notes"][2].update(start=.5, end=.5 + tick_seconds)
    target = tmp_path / "unsupported.musicxml"
    with pytest.raises(MusicXMLExportError, match="supported note type"):
        export_musicxml(piece, target)
    assert not target.exists()


def test_ties_explicit_polyphony_and_confirmed_grid_changes_roundtrip(tmp_path):
    piece = notation_piece()
    piece["duration_seconds"] = 8
    piece["time_grid"] = dict(
        version="1", status="user_confirmed", origin_seconds=0,
        tempo_map=[dict(beat=0, bpm=120), dict(beat=4, bpm=60), dict(beat=7, bpm=90)],
        meter_map=[dict(bar=1, numerator=4, denominator=4),
                   dict(bar=3, numerator=3, denominator=4)], pickup_quarters=0)
    clock = TimeGrid(piece["time_grid"])
    specifications = [
        ("rh-held", 72, 2, 6, "right", "upper"),
        ("rh-moving-1", 67, 2, 3, "right", "lower"),
        ("rh-moving-2", 69, 3, 5, "right", "lower"),
        ("lh-bass", 43, 0, 9, "left", "bass"),
    ]
    piece["notes"], piece["annotations"]["notes"] = [], []
    for ident, pitch, start, end, hand, _voice in specifications:
        piece["notes"].append(dict(id=ident, pitch=pitch, start=clock.beat_to_seconds(start),
                                   end=clock.beat_to_seconds(end), velocity=70))
        piece["annotations"]["notes"].append(dict(note_id=ident, locked=False,
            hand=dict(value=hand, status="user_confirmed"),
            role=dict(value="bass" if hand == "left" else "inner", status="user_confirmed")))
    piece = confirm_notation_voices(piece, dict(version="1", status="user_confirmed", voices=[
        dict(id="rh-upper", hand="right", note_ids=["rh-held"]),
        dict(id="rh-lower", hand="right", note_ids=["rh-moving-1", "rh-moving-2"]),
        dict(id="lh-bass", hand="left", note_ids=["lh-bass"]),
    ]))
    target = tmp_path / "n1-b.musicxml"
    result = export_musicxml(piece, target)
    assert result["contract"] == "musicxml-n1-b-1"
    structure = read_musicxml_structure(target)
    assert structure["tempo_map"] == piece["time_grid"]["tempo_map"]
    assert structure["meter_map"] == piece["time_grid"]["meter_map"]
    assert {row["voice_id"] for row in structure["notes"]} == {"rh-upper", "rh-lower", "lh-bass"}
    assert {row["id"]: row["segments"] for row in structure["notes"]} == {
        "rh-held": 2, "rh-moving-1": 1, "rh-moving-2": 2, "lh-bass": 3}
    verification = verify_musicxml_roundtrip(piece, target)
    assert verification == {"notes": 4, "tied_segments": 4,
                            "explicit_voices": True, "max_beat_error": 0.0}
    assert len(converter.parse(target).parts) == 2


def test_overlapping_same_voice_is_rejected_but_separate_confirmed_voices_are_allowed(tmp_path):
    piece = notation_piece()
    piece["notes"][2].update(start=.25, end=1.0)
    with pytest.raises(MusicXMLExportError, match="separate confirmed voices"):
        export_musicxml(piece, tmp_path / "unconfirmed.musicxml")
    config = dict(version="1", status="user_confirmed", voices=[
        dict(id="rh-chord", hand="right", note_ids=["rh-c", "rh-e"]),
        dict(id="rh-line", hand="right", note_ids=["rh-g"]),
        dict(id="lh-line", hand="left", note_ids=["lh-c"]),
    ])
    piece = confirm_notation_voices(piece, config)
    target = tmp_path / "confirmed.musicxml"
    export_musicxml(piece, target)
    root = ET.parse(target).getroot()
    # Same confirmed voice + same onset/duration is a chord; the independent
    # overlapping line remains a separate voice and is not falsely merged.
    assert len(root.findall('.//note/chord')) == 1


def test_project_and_cli_export_the_selected_archived_version(tmp_path):
    audio = tmp_path / "synthetic.wav"
    with wave.open(str(audio), "wb") as stream:
        stream.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
        stream.writeframes(b"\0\0" * 8000 * 2)
    piece = notation_piece()
    identity = new_piece(audio, {"name": "synthetic"}, 2.0)
    for field in ("piece_id", "source", "engine"):
        piece[field] = identity[field]
    piece["version_id"], piece["parent_version"] = "original", None
    piece_path, midi_path = tmp_path / "piece.json", tmp_path / "piece.mid"
    write_json(piece_path, piece)
    export_midi(piece, midi_path)
    project = tmp_path / "synthetic.piano"
    binding = dict(recording_sha256=sha256(audio), input_sha256=sha256(audio),
                   start_seconds=0, end_seconds=2)
    project_store.create_project(project, audio, audio, piece_path, midi_path, binding)
    voice_config = dict(version="1", status="user_confirmed", voices=[
        dict(id="rh-main", hand="right", note_ids=["rh-c", "rh-e", "rh-g"]),
        dict(id="lh-main", hand="left", note_ids=["lh-c"]),
    ])
    voice_path = tmp_path / "voices.json"
    write_json(voice_path, voice_config)
    confirmed = subprocess.run([
        sys.executable, "-m", "piano_assistant", "project-confirm-notation-voices",
        str(project), str(voice_path), "--expected-revision", "0"],
        capture_output=True, text=True)
    assert confirmed.returncode == 0, confirmed.stderr
    assert project_store.inspect_project(project)["revision"] == 1
    assert project_store.read_version(project)["notation_voices"] == voice_config
    target = tmp_path / "project.musicxml"
    result = project_store.export_musicxml_version(project, target)
    assert result["version_id"].startswith("notation-")
    cli_target = tmp_path / "cli.musicxml"
    command = [sys.executable, "-m", "piano_assistant", "project-musicxml", str(project),
               "--version", "original", "--out", str(cli_target)]
    completed = subprocess.run(command, capture_output=True, text=True)
    assert completed.returncode == 0, completed.stderr
    assert verify_musicxml_roundtrip(piece, cli_target)["notes"] == 4
