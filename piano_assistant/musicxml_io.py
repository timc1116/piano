"""Strict MusicXML export from explicitly confirmed notation data."""

from bisect import bisect_right
from collections import defaultdict
import hashlib
import json
import os
from pathlib import Path
import tempfile
import xml.etree.ElementTree as ET

from .model import validate_piece
from .notation_voices import validate_notation_voices
from .time_grid import TimeGrid

DIVISIONS = 960
BEAT_TOLERANCE = 1e-6
MUSICXML_VERSION = "4.0"
CONTRACT = "musicxml-n1-b-1"

_NOTE_TYPES = (
    (32, "maxima"), (16, "long"), (8, "breve"), (4, "whole"),
    (2, "half"), (1, "quarter"), (.5, "eighth"), (.25, "16th"),
    (.125, "32nd"), (.0625, "64th"), (.03125, "128th"),
    (.015625, "256th"),
)


class MusicXMLExportError(ValueError):
    """The piece cannot be notated without inventing or losing information."""


class NotationGridError(MusicXMLExportError):
    """The exact performance timing cannot be written on this notation grid."""


def _quantized(value, label):
    ticks = round(value * DIVISIONS)
    if abs(value - ticks / DIVISIONS) > BEAT_TOLERANCE:
        raise NotationGridError(label + " is not on the supported notation grid")
    return ticks


def _notation_value(duration, label):
    """Return an exact MusicXML visual duration; never invent tuplets."""
    for quarters, note_type in _NOTE_TYPES:
        base = round(quarters * DIVISIONS)
        for dots in range(4):
            visual = base * (2 - 1 / (2 ** dots)) if dots else base
            if visual == duration:
                return note_type, dots
    raise NotationGridError(
        label + " duration cannot be expressed by a supported note type and up to three dots")


def _write_visual_duration(note, duration, label):
    note_type, dots = _notation_value(duration, label)
    ET.SubElement(note, "type").text = note_type
    for _ in range(dots):
        ET.SubElement(note, "dot")


def _confirmed_hands(piece):
    entries = {row["note_id"]: row for row in piece.get("annotations", {}).get("notes", [])}
    hands = {}
    for note in piece["notes"]:
        label = entries.get(note["id"], {}).get("hand", {})
        if label.get("status") != "user_confirmed" or label.get("value") not in ("left", "right"):
            raise MusicXMLExportError("Every exported note requires a user-confirmed hand: " + note["id"])
        hands[note["id"]] = label["value"]
    return hands, entries


def _meter_for_bar(clock, bar):
    return clock.meters[max(0, bisect_right(clock.bars, bar) - 1)]


def _measure_layout(piece, clock):
    if not clock.meters:
        raise MusicXMLExportError("MusicXML requires a user-confirmed time signature")
    pickup = clock.grid["pickup_quarters"]
    last_note = max((clock.seconds_to_beat(n["end"]) for n in piece["notes"]), default=pickup)
    last = max([last_note] + [p["beat"] for p in clock.tempi] + clock.meter_beats)
    measures = []
    if pickup:
        measures.append(dict(start=0, end=pickup, number="0", implicit=True,
                             bar=0, meter=clock.meters[0]))
    start, bar = pickup, 1
    while start < last - BEAT_TOLERANCE or not measures:
        meter = _meter_for_bar(clock, bar)
        length = meter["numerator"] * 4 / meter["denominator"]
        measures.append(dict(start=start, end=start + length, number=str(bar),
                             implicit=False, bar=bar, meter=meter))
        start += length
        bar += 1
    for measure in measures:
        measure["start_tick"] = _quantized(measure["start"], "measure start")
        measure["duration"] = _quantized(measure["end"] - measure["start"], "measure duration")
    return measures


def _voice_assignments(piece, rows, hands):
    configured = piece.get("notation_voices")
    if configured is not None:
        try:
            validate_notation_voices(configured, piece)
        except ValueError as exc:
            raise MusicXMLExportError(str(exc)) from exc
        assignments = {ident: voice["id"] for voice in configured["voices"]
                       for ident in voice["note_ids"]}
    else:
        assignments = {ident: hand for ident, hand in hands.items()}
    voice_hands = {}
    for row in rows:
        voice = assignments[row["note"]["id"]]
        hand = row["hand"]
        if voice in voice_hands and voice_hands[voice] != hand:
            raise MusicXMLExportError("A notation voice cannot cross confirmed hands: " + voice)
        voice_hands[voice] = hand
        row["voice_id"] = voice
    for voice in sorted(voice_hands):
        active = []
        for row in sorted((r for r in rows if r["voice_id"] == voice),
                          key=lambda r: (r["start"], r["end"], r["note"]["id"])):
            active = [item for item in active if item["end"] > row["start"]]
            if active and not all(item["start"] == row["start"] and item["end"] == row["end"]
                                  for item in active):
                prefix = "explicit notation voice " if configured is not None else "one hand "
                raise MusicXMLExportError("Overlapping notes in " + prefix +
                                          "require separate confirmed voices: " + row["note"]["id"])
            active.append(row)
    ordered = sorted(voice_hands, key=lambda v: (0 if voice_hands[v] == "right" else 1, v))
    return ordered, voice_hands, {v: i + 1 for i, v in enumerate(ordered)}, configured is not None


def _prepared(piece):
    validate_piece(piece)
    if "time_grid" not in piece:
        raise MusicXMLExportError("MusicXML requires a user-confirmed time grid")
    clock = TimeGrid(piece["time_grid"])
    if piece.get("pedals"):
        raise MusicXMLExportError("N1-B does not export CC64 as pedal notation")
    hands, annotations = _confirmed_hands(piece)
    measures = _measure_layout(piece, clock)
    rows = []
    for note in piece["notes"]:
        try:
            start, end = clock.seconds_to_beat(note["start"]), clock.seconds_to_beat(note["end"])
        except ValueError as exc:
            raise MusicXMLExportError("Note is outside the confirmed grid: " + note["id"]) from exc
        start_tick = _quantized(start, note["id"] + " start")
        end_tick = _quantized(end, note["id"] + " end")
        if end_tick <= start_tick:
            raise MusicXMLExportError("Invalid notated duration: " + note["id"])
        segments = []
        for index, measure in enumerate(measures):
            left, right = measure["start_tick"], measure["start_tick"] + measure["duration"]
            seg_start, seg_end = max(start_tick, left), min(end_tick, right)
            if seg_end > seg_start:
                segments.append(dict(measure=index, start=seg_start, end=seg_end))
        if not segments or segments[0]["start"] != start_tick or segments[-1]["end"] != end_tick:
            raise MusicXMLExportError("Note is outside generated measures: " + note["id"])
        rows.append(dict(note=note, hand=hands[note["id"]], annotation=annotations.get(note["id"]),
                         start=start_tick, end=end_tick, segments=segments))
    voices, voice_hands, voice_numbers, explicit = _voice_assignments(piece, rows, hands)
    for point in clock.tempi:
        _quantized(point["beat"], "tempo change")
    return clock, measures, rows, voices, voice_hands, voice_numbers, explicit


_STEPS = ("C", "C", "D", "D", "E", "F", "F", "G", "G", "A", "A", "B")
_ALTERS = (0, 1, 0, 1, 0, 0, 1, 0, 1, 0, 1, 0)


def _pitch(parent, midi):
    pitch = ET.SubElement(parent, "pitch")
    pc = midi % 12
    ET.SubElement(pitch, "step").text = _STEPS[pc]
    if _ALTERS[pc]:
        ET.SubElement(pitch, "alter").text = "1"
    ET.SubElement(pitch, "octave").text = str(midi // 12 - 1)


def _note_element(parent, row, segment, duration, voice_number, chord=False, *, staff=None, contract=CONTRACT):
    segment_index = row["segments"].index(segment)
    ident = hashlib.sha256(row["note"]["id"].encode("utf-8")).hexdigest()[:24]
    note = ET.SubElement(parent, "note", {"id": f"pa-{ident}-{segment_index}"})
    if chord:
        ET.SubElement(note, "chord")
    _pitch(note, row["note"]["pitch"])
    ET.SubElement(note, "duration").text = str(duration)
    if segment_index:
        ET.SubElement(note, "tie", {"type": "stop"})
    if segment_index < len(row["segments"]) - 1:
        ET.SubElement(note, "tie", {"type": "start"})
    ET.SubElement(note, "voice").text = str(voice_number)
    _write_visual_duration(note, duration, row["note"]["id"] + " segment")
    ET.SubElement(note, "staff").text = staff or ("1" if row["hand"] == "right" else "2")
    notations = ET.SubElement(note, "notations")
    if segment_index:
        ET.SubElement(notations, "tied", {"type": "stop"})
    if segment_index < len(row["segments"]) - 1:
        ET.SubElement(notations, "tied", {"type": "start"})
    role = row["annotation"].get("role", {}) if row["annotation"] else {}
    role_text = role.get("value") if role.get("status") == "user_confirmed" else "unknown"
    ET.SubElement(notations, "other-notation", {"type": "single"}).text = json.dumps(
        {"contract": contract, "note_id": row["note"]["id"], "velocity": row["note"]["velocity"],
         "role": role_text, "voice_id": row["voice_id"]}, ensure_ascii=False,
        sort_keys=True, separators=(",", ":"))


def _rest(parent, duration, hand, voice_number, *, staff=None):
    if duration <= 0:
        return
    note = ET.SubElement(parent, "note")
    ET.SubElement(note, "rest")
    ET.SubElement(note, "duration").text = str(duration)
    ET.SubElement(note, "voice").text = str(voice_number)
    _write_visual_duration(note, duration, "rest")
    ET.SubElement(note, "staff").text = staff or ("1" if hand == "right" else "2")


def _attributes(measure, meter, initial, staves=2):
    attributes = ET.SubElement(measure, "attributes")
    if initial:
        ET.SubElement(attributes, "divisions").text = str(DIVISIONS)
    time = ET.SubElement(attributes, "time")
    ET.SubElement(time, "beats").text = str(meter["numerator"])
    ET.SubElement(time, "beat-type").text = str(meter["denominator"])
    if initial:
        ET.SubElement(attributes, "staves").text = str(staves)
        for staff, sign, line in (("1", "G", "2"), ("2", "F", "4"))[:staves]:
            clef = ET.SubElement(attributes, "clef", {"number": staff})
            ET.SubElement(clef, "sign").text = sign
            ET.SubElement(clef, "line").text = line


def _tempo_direction(measure, bpm, offset):
    direction = ET.SubElement(measure, "direction", {"placement": "above"})
    dtype = ET.SubElement(direction, "direction-type")
    metronome = ET.SubElement(dtype, "metronome")
    ET.SubElement(metronome, "beat-unit").text = "quarter"
    ET.SubElement(metronome, "per-minute").text = (str(int(bpm)) if float(bpm).is_integer() else str(bpm))
    if offset:
        ET.SubElement(direction, "offset").text = str(offset)
    ET.SubElement(direction, "sound", {"tempo": str(bpm)})


def musicxml_tree(piece):
    return _score_tree(piece, *_prepared(piece))


def _score_tree(piece, clock, measures, rows, voices, voice_hands, voice_numbers, explicit,
                rest_lengths=None, rest_spelling=None):
    root = ET.Element("score-partwise", {"version": MUSICXML_VERSION})
    work = ET.SubElement(root, "work")
    ET.SubElement(work, "work-title").text = piece.get(
        "title", "Piano Assistant export " + piece["version_id"])
    identification = ET.SubElement(root, "identification")
    ET.SubElement(ET.SubElement(identification, "encoding"), "software").text = "AI Piano Composition Assistant"
    misc = ET.SubElement(identification, "miscellaneous")
    for name, value in (("piece-id", piece["piece_id"]), ("version-id", piece["version_id"]),
                        ("seconds-authoritative", "true"), ("notation-contract", CONTRACT),
                        ("explicit-musical-voices", str(explicit).lower())):
        ET.SubElement(misc, "miscellaneous-field", {"name": name}).text = value
    part_list = ET.SubElement(root, "part-list")
    score_part = ET.SubElement(part_list, "score-part", {"id": "P1"})
    ET.SubElement(score_part, "part-name").text = "Piano"
    part = ET.SubElement(root, "part", {"id": "P1"})
    by_segment = defaultdict(list)
    for row in rows:
        for segment in row["segments"]:
            by_segment[(segment["measure"], row["voice_id"])].append((row, segment))
    previous_meter = None
    for index, layout in enumerate(measures):
        measure = ET.SubElement(part, "measure", {"number": layout["number"],
            **({"implicit": "yes"} if layout["implicit"] else {})})
        if index and index % 3 == 0:
            ET.SubElement(measure, "print", {"new-system": "yes"})
        meter_key = (layout["meter"]["numerator"], layout["meter"]["denominator"])
        if index == 0 or meter_key != previous_meter:
            _attributes(measure, layout["meter"], index == 0)
        previous_meter = meter_key
        for point in clock.tempi:
            tick, left = _quantized(point["beat"], "tempo change"), layout["start_tick"]
            if left <= tick < left + layout["duration"]:
                _tempo_direction(measure, point["bpm"], tick - left)
        for voice_index, voice in enumerate(voices):
            if voice_index:
                backup = ET.SubElement(measure, "backup")
                ET.SubElement(backup, "duration").text = str(layout["duration"])
            cursor, groups = layout["start_tick"], defaultdict(list)
            for row, segment in by_segment[(index, voice)]:
                groups[(segment["start"], segment["end"])].append((row, segment))
            for (start, end), group in sorted(groups.items()):
                for length in (rest_spelling(cursor,start,layout) if rest_spelling else rest_lengths(start-cursor) if rest_lengths else [start-cursor]):
                    _rest(measure, length, voice_hands[voice], voice_numbers[voice])
                for chord_index, (row, segment) in enumerate(sorted(
                        group, key=lambda item: item[0]["note"]["pitch"])):
                    _note_element(measure, row, segment, end - start,
                                  voice_numbers[voice], chord=bool(chord_index))
                cursor = end
            remaining = layout["start_tick"] + layout["duration"] - cursor
            for length in (rest_spelling(cursor,cursor+remaining,layout) if rest_spelling else rest_lengths(remaining) if rest_lengths else [remaining]):
                _rest(measure, length, voice_hands[voice], voice_numbers[voice])
    return ET.ElementTree(root)


def export_musicxml(piece, path):
    tree = musicxml_tree(piece)
    ET.indent(tree, space="  ")
    path = Path(path).resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        raise FileExistsError(path)
    descriptor, temporary = tempfile.mkstemp(prefix=".musicxml-", suffix=".tmp", dir=path.parent)
    os.close(descriptor)
    try:
        with open(temporary, "wb") as stream:
            stream.write(b'<?xml version="1.0" encoding="UTF-8" standalone="no"?>\n')
            tree.write(stream, encoding="utf-8", xml_declaration=False, short_empty_elements=True)
            stream.write(b"\n")
        verify_musicxml_roundtrip(piece, temporary)
        os.link(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)
    return {"output": str(path), "version_id": piece["version_id"], "contract": CONTRACT}


def read_musicxml_structure(path):
    root = ET.parse(path).getroot()
    part = root.find("part")
    if part is None:
        raise ValueError("MusicXML has no part")
    divisions, absolute = None, 0
    segments, tempo_map, meter_map = [], [], []
    for measure in part.findall("measure"):
        value = measure.findtext("attributes/divisions")
        if value is not None:
            divisions = int(value)
        if not divisions:
            raise ValueError("MusicXML divisions are missing")
        time = measure.find("attributes/time")
        if time is not None:
            number = measure.get("number", "1")
            meter_map.append(dict(bar=1 if number == "0" else int(number),
                numerator=int(time.findtext("beats")), denominator=int(time.findtext("beat-type"))))
        for direction in measure.findall("direction"):
            sound = direction.find("sound")
            if sound is not None and sound.get("tempo") is not None:
                offset, bpm = int(direction.findtext("offset") or 0), float(sound.get("tempo"))
                tempo_map.append(dict(beat=(absolute + offset) / divisions,
                                      bpm=int(bpm) if bpm.is_integer() else bpm))
        cursor, maximum, last_start = 0, 0, {}
        for child in measure:
            if child.tag == "backup":
                cursor -= int(child.findtext("duration"))
            elif child.tag == "forward":
                cursor += int(child.findtext("duration")); maximum = max(maximum, cursor)
            elif child.tag == "note":
                duration, voice = int(child.findtext("duration") or 0), child.findtext("voice") or "1"
                note_type = child.findtext("type")
                dots = len(child.findall("dot"))
                if note_type is None:
                    raise ValueError("MusicXML visual note type is missing")
                visual = None
                for quarters, candidate in _NOTE_TYPES:
                    if candidate == note_type:
                        base = round(quarters * divisions)
                        visual = base * (2 - 1 / (2 ** dots)) if dots else base
                        break
                if visual != duration:
                    raise ValueError("MusicXML visual duration does not match duration")
                chord = child.find("chord") is not None
                start = last_start.get(voice, cursor - duration) if chord else cursor
                if child.find("rest") is None:
                    step, alter = child.findtext("pitch/step"), int(child.findtext("pitch/alter") or 0)
                    octave = int(child.findtext("pitch/octave"))
                    pc = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}[step] + alter
                    try:
                        meta = json.loads(child.findtext("notations/other-notation") or "{}")
                    except (TypeError, ValueError):
                        meta = {}
                    staff = child.findtext("staff") or "1"
                    segments.append(dict(id=meta.get("note_id", child.get("id")),
                        pitch=(octave + 1) * 12 + pc, start=(absolute + start) / divisions,
                        duration=duration / divisions, hand=None if meta.get("contract") == "qt-local-staff-1"
                        else ("right" if staff == "1" else "left"),
                        velocity=meta.get("velocity"), voice_id=meta.get("voice_id"),
                        tie_start=child.find("tie[@type='start']") is not None,
                        tie_stop=child.find("tie[@type='stop']") is not None))
                if not chord:
                    last_start[voice] = cursor; cursor += duration; maximum = max(maximum, cursor)
        absolute += maximum
    grouped = defaultdict(list)
    for segment in segments:
        grouped[segment["id"]].append(segment)
    notes = []
    for ident, group in grouped.items():
        group.sort(key=lambda row: row["start"]); first = group[0]
        if any((r["pitch"], r["hand"], r["velocity"], r["voice_id"]) !=
               (first["pitch"], first["hand"], first["velocity"], first["voice_id"]) for r in group):
            raise ValueError("MusicXML tied note metadata mismatch")
        for before, after in zip(group, group[1:]):
            if (not before["tie_start"] or not after["tie_stop"] or
                    abs(before["start"] + before["duration"] - after["start"]) > BEAT_TOLERANCE):
                raise ValueError("MusicXML tied note continuity mismatch")
        notes.append(dict(id=ident, pitch=first["pitch"], start=first["start"],
            duration=sum(r["duration"] for r in group), hand=first["hand"], velocity=first["velocity"],
            voice_id=first["voice_id"], segments=len(group)))
    unique_meters = []
    for row in meter_map:
        if not unique_meters or row != unique_meters[-1]:
            unique_meters.append(row)
    return {"notes": notes, "tempo_map": tempo_map, "meter_map": unique_meters}


def read_musicxml_notes(path):
    return read_musicxml_structure(path)["notes"]


def verify_musicxml_roundtrip(piece, path):
    clock, _measures, rows, _voices, _hands, _numbers, explicit = _prepared(piece)
    expected = sorted((r["note"]["id"], r["note"]["pitch"], clock.seconds_to_beat(r["note"]["start"]),
        clock.seconds_to_beat(r["note"]["end"]) - clock.seconds_to_beat(r["note"]["start"]),
        r["hand"], r["note"]["velocity"], r["voice_id"], len(r["segments"])) for r in rows)
    structure = read_musicxml_structure(path)
    actual = sorted((n["id"], n["pitch"], n["start"], n["duration"], n["hand"], n["velocity"],
                     n["voice_id"], n["segments"]) for n in structure["notes"])
    if len(expected) != len(actual):
        raise ValueError("MusicXML roundtrip note count mismatch")
    for before, after in zip(expected, actual):
        if before[:2] != after[:2] or before[4:] != after[4:] or any(
                abs(before[i] - after[i]) > BEAT_TOLERANCE for i in (2, 3)):
            raise ValueError("MusicXML roundtrip note mismatch")
    if structure["tempo_map"] != piece["time_grid"]["tempo_map"]:
        raise ValueError("MusicXML roundtrip tempo map mismatch")
    if structure["meter_map"] != piece["time_grid"]["meter_map"]:
        raise ValueError("MusicXML roundtrip meter map mismatch")
    return {"notes": len(actual), "tied_segments": sum(n[-1] for n in actual) - len(actual),
            "explicit_voices": explicit, "max_beat_error": 0 if not actual else max(
                max(abs(a[2] - b[2]), abs(a[3] - b[3])) for a, b in zip(expected, actual))}
