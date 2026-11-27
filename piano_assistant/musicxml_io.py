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


# Group the state and operations for music xmlexport error.
class MusicXMLExportError(ValueError):
    """The piece cannot be notated without inventing or losing information."""


# Group the state and operations for notation grid error.
class NotationGridError(MusicXMLExportError):
    """The exact performance timing cannot be written on this notation grid."""


def _quantized(value, label):
    # Round the computed ticks.
    ticks = round(value * DIVISIONS)
    # Reject this input when abs(value - ticks / DIVISIONS) > BEAT_TOLERANCE.
    if abs(value - ticks / DIVISIONS) > BEAT_TOLERANCE:
        raise NotationGridError(label + " is not on the supported notation grid")
    return ticks


def _notation_value(duration, label):
    """Return an exact MusicXML visual duration; never invent tuplets."""
    # Process quarters, note type from _NOTE_TYPES.
    for quarters, note_type in _NOTE_TYPES:
        # Round the computed base.
        base = round(quarters * DIVISIONS)
        # Process dots from range(4).
        for dots in range(4):
            # Choose visual based on dots.
            visual = base * (2 - 1 / (2 ** dots)) if dots else base
            # Exit early when visual == duration.
            if visual == duration:
                return note_type, dots
    raise NotationGridError(
        label + " duration cannot be expressed by a supported note type and up to three dots")


# Write visual duration.
def _write_visual_duration(note, duration, label):
    # Use notation value to compute note type, dots.
    note_type, dots = _notation_value(duration, label)
    ET.SubElement(note, "type").text = note_type
    for _ in range(dots):
        # Sub element on et.
        ET.SubElement(note, "dot")


def _confirmed_hands(piece):
    # Index the selected entries as entries.
    entries = {row["note_id"]: row for row in piece.get("annotations", {}).get("notes", [])}
    hands = {}
    # Process note from piece['notes'].
    for note in piece["notes"]:
        # Look up 'hand' on entries.get(note['id'], {}) for label.
        label = entries.get(note["id"], {}).get("hand", {})
        if label.get("status") != "user_confirmed" or label.get("value") not in ("left", "right"):
            raise MusicXMLExportError("Every exported note requires a user-confirmed hand: " + note["id"])
        hands[note["id"]] = label["value"]
    return hands, entries


def _meter_for_bar(clock, bar):
    return clock.meters[max(0, bisect_right(clock.bars, bar) - 1)]


def _measure_layout(piece, clock):
    # Reject this input when not clock.meters.
    if not clock.meters:
        raise MusicXMLExportError("MusicXML requires a user-confirmed time signature")
    pickup = clock.grid["pickup_quarters"]
    # Take the largest value for last note.
    last_note = max((clock.seconds_to_beat(n["end"]) for n in piece["notes"]), default=pickup)
    # Take the largest value for last.
    last = max([last_note] + [p["beat"] for p in clock.tempi] + clock.meter_beats)
    measures = []
    # Handle the case where pickup.
    if pickup:
        # Collect this entry in measures.
        measures.append(dict(start=0, end=pickup, number="0", implicit=True,
                             bar=0, meter=clock.meters[0]))
    # Assemble the tuple for start, bar.
    start, bar = pickup, 1
    # Keep processing while start < last - BEAT_TOLERANCE or not measures.
    while start < last - BEAT_TOLERANCE or not measures:
        # Prepare meter for this step.
        meter = _meter_for_bar(clock, bar)
        # Divide to calculate length.
        length = meter["numerator"] * 4 / meter["denominator"]
        # Collect this entry in measures.
        measures.append(dict(start=start, end=start + length, number=str(bar),
                             implicit=False, bar=bar, meter=meter))
        # Accumulate start for this step.
        start += length
        bar += 1
    # Process measure from measures.
    for measure in measures:
        # Use quantized to compute measure['start_tick'].
        measure["start_tick"] = _quantized(measure["start"], "measure start")
        # Use quantized to compute measure['duration'].
        measure["duration"] = _quantized(measure["end"] - measure["start"], "measure duration")
    return measures


def _voice_assignments(piece, rows, hands):
    # Look up 'notation_voices' on piece for configured.
    configured = piece.get("notation_voices")
    # Use the available configured.
    if configured is not None:
        try:
            # Validate notation voices.
            validate_notation_voices(configured, piece)
        except ValueError as exc:
            raise MusicXMLExportError(str(exc)) from exc
        # Index the selected entries as assignments.
        assignments = {ident: voice["id"] for voice in configured["voices"]
                       for ident in voice["note_ids"]}
    else:
        # Index the selected entries as assignments.
        assignments = {ident: hand for ident, hand in hands.items()}
    voice_hands = {}
    # Process row from rows.
    for row in rows:
        voice = assignments[row["note"]["id"]]
        hand = row["hand"]
        # Reject this input when voice in voice_hands and voice_hands[voice] != hand.
        if voice in voice_hands and voice_hands[voice] != hand:
            raise MusicXMLExportError("A notation voice cannot cross confirmed hands: " + voice)
        voice_hands[voice] = hand
        row["voice_id"] = voice
    # Process voice from sorted(voice_hands).
    for voice in sorted(voice_hands):
        active = []
        # Process each row.
        for row in sorted((r for r in rows if r["voice_id"] == voice),
                          key=lambda r: (r["start"], r["end"], r["note"]["id"])):
            # Collect the selected entries as active.
            active = [item for item in active if item["end"] > row["start"]]
            if active and not all(item["start"] == row["start"] and item["end"] == row["end"]
                                  for item in active):
                # Choose prefix based on configured is not None.
                prefix = "explicit notation voice " if configured is not None else "one hand "
                raise MusicXMLExportError("Overlapping notes in " + prefix +
                                          "require separate confirmed voices: " + row["note"]["id"])
            # Collect row in active.
            active.append(row)
    # Order the entries for ordered.
    ordered = sorted(voice_hands, key=lambda v: (0 if voice_hands[v] == "right" else 1, v))
    return ordered, voice_hands, {v: i + 1 for i, v in enumerate(ordered)}, configured is not None


def _prepared(piece):
    # Validate piece.
    validate_piece(piece)
    # Reject this input when 'time_grid' not in piece.
    if "time_grid" not in piece:
        raise MusicXMLExportError("MusicXML requires a user-confirmed time grid")
    # Use time grid to compute clock.
    clock = TimeGrid(piece["time_grid"])
    # Reject this input when piece.get('pedals').
    if piece.get("pedals"):
        raise MusicXMLExportError("N1-B does not export CC64 as pedal notation")
    # Use confirmed hands to compute hands, annotations.
    hands, annotations = _confirmed_hands(piece)
    # Use measure layout to compute measures.
    measures = _measure_layout(piece, clock)
    rows = []
    # Process note from piece['notes'].
    for note in piece["notes"]:
        try:
            # Assemble the tuple for start, end.
            start, end = clock.seconds_to_beat(note["start"]), clock.seconds_to_beat(note["end"])
        except ValueError as exc:
            raise MusicXMLExportError("Note is outside the confirmed grid: " + note["id"]) from exc
        # Use quantized to compute start tick.
        start_tick = _quantized(start, note["id"] + " start")
        # Use quantized to compute end tick.
        end_tick = _quantized(end, note["id"] + " end")
        # Reject this input when end_tick <= start_tick.
        if end_tick <= start_tick:
            raise MusicXMLExportError("Invalid notated duration: " + note["id"])
        segments = []
        # Process index, measure from enumerate(measures).
        for index, measure in enumerate(measures):
            left, right = measure["start_tick"], measure["start_tick"] + measure["duration"]
            # Assemble the tuple for seg start, seg end.
            seg_start, seg_end = max(start_tick, left), min(end_tick, right)
            # Handle the case where seg_end > seg_start.
            if seg_end > seg_start:
                # Collect this entry in segments.
                segments.append(dict(measure=index, start=seg_start, end=seg_end))
        if not segments or segments[0]["start"] != start_tick or segments[-1]["end"] != end_tick:
            raise MusicXMLExportError("Note is outside generated measures: " + note["id"])
        # Collect this entry in rows.
        rows.append(dict(note=note, hand=hands[note["id"]], annotation=annotations.get(note["id"]),
                         start=start_tick, end=end_tick, segments=segments))
    # Use voice assignments to compute voices, voice hands, voice numbers, explicit.
    voices, voice_hands, voice_numbers, explicit = _voice_assignments(piece, rows, hands)
    # Process point from clock.tempi.
    for point in clock.tempi:
        # Quantized.
        _quantized(point["beat"], "tempo change")
    return clock, measures, rows, voices, voice_hands, voice_numbers, explicit


_STEPS = ("C", "C", "D", "D", "E", "F", "F", "G", "G", "A", "A", "B")
_ALTERS = (0, 1, 0, 1, 0, 0, 1, 0, 1, 0, 1, 0)


def _pitch(parent, midi):
    # Use sub element on et to compute pitch.
    pitch = ET.SubElement(parent, "pitch")
    # Use the remainder for pc.
    pc = midi % 12
    # Read text from _STEPS[pc].
    ET.SubElement(pitch, "step").text = _STEPS[pc]
    # Handle the case where _ALTERS[pc].
    if _ALTERS[pc]:
        ET.SubElement(pitch, "alter").text = "1"
    # Normalize text to text.
    ET.SubElement(pitch, "octave").text = str(midi // 12 - 1)


def _note_element(parent, row, segment, duration, voice_number, chord=False, *, staff=None, contract=CONTRACT):
    # Use index on row['segments'] to compute segment index.
    segment_index = row["segments"].index(segment)
    ident = hashlib.sha256(row["note"]["id"].encode("utf-8")).hexdigest()[:24]
    # Use sub element on et to compute note.
    note = ET.SubElement(parent, "note", {"id": f"pa-{ident}-{segment_index}"})
    # Handle the case where chord.
    if chord:
        # Sub element on et.
        ET.SubElement(note, "chord")
    # Pitch.
    _pitch(note, row["note"]["pitch"])
    # Normalize text to text.
    ET.SubElement(note, "duration").text = str(duration)
    # Handle the case where segment_index.
    if segment_index:
        # Sub element on et.
        ET.SubElement(note, "tie", {"type": "stop"})
    # Handle the case where segment_index < len(row['segments']) - 1.
    if segment_index < len(row["segments"]) - 1:
        # Sub element on et.
        ET.SubElement(note, "tie", {"type": "start"})
    # Normalize text to text.
    ET.SubElement(note, "voice").text = str(voice_number)
    # Write visual duration.
    _write_visual_duration(note, duration, row["note"]["id"] + " segment")
    # Evaluate the condition for text.
    ET.SubElement(note, "staff").text = staff or ("1" if row["hand"] == "right" else "2")
    # Use sub element on et to compute notations.
    notations = ET.SubElement(note, "notations")
    # Handle the case where segment_index.
    if segment_index:
        # Sub element on et.
        ET.SubElement(notations, "tied", {"type": "stop"})
    # Handle the case where segment_index < len(row['segments']) - 1.
    if segment_index < len(row["segments"]) - 1:
        # Sub element on et.
        ET.SubElement(notations, "tied", {"type": "start"})
    # Choose role based on row['annotation'].
    role = row["annotation"].get("role", {}) if row["annotation"] else {}
    # Choose role text based on role.get('status') == 'user_confirmed'.
    role_text = role.get("value") if role.get("status") == "user_confirmed" else "unknown"
    # Use dumps on json to compute text.
    ET.SubElement(notations, "other-notation", {"type": "single"}).text = json.dumps(
        {"contract": contract, "note_id": row["note"]["id"], "velocity": row["note"]["velocity"],
         "role": role_text, "voice_id": row["voice_id"]}, ensure_ascii=False,
        sort_keys=True, separators=(",", ":"))


def _rest(parent, duration, hand, voice_number, *, staff=None):
    # Exit early when duration <= 0.
    if duration <= 0:
        return
    # Use sub element on et to compute note.
    note = ET.SubElement(parent, "note")
    # Sub element on et.
    ET.SubElement(note, "rest")
    # Normalize text to text.
    ET.SubElement(note, "duration").text = str(duration)
    # Normalize text to text.
    ET.SubElement(note, "voice").text = str(voice_number)
    # Write visual duration.
    _write_visual_duration(note, duration, "rest")
    ET.SubElement(note, "staff").text = staff or ("1" if hand == "right" else "2")


def _attributes(measure, meter, initial, staves=2):
    # Use sub element on et to compute attributes.
    attributes = ET.SubElement(measure, "attributes")
    # Handle the case where initial.
    if initial:
        # Normalize text to text.
        ET.SubElement(attributes, "divisions").text = str(DIVISIONS)
    # Use sub element on et to compute time.
    time = ET.SubElement(attributes, "time")
    # Normalize text to text.
    ET.SubElement(time, "beats").text = str(meter["numerator"])
    # Normalize text to text.
    ET.SubElement(time, "beat-type").text = str(meter["denominator"])
    # Handle the case where initial.
    if initial:
        # Normalize text to text.
        ET.SubElement(attributes, "staves").text = str(staves)
        # Process staff, sign, line from (('1', 'G', '2'), ('2', 'F', '4'))[:staves].
        for staff, sign, line in (("1", "G", "2"), ("2", "F", "4"))[:staves]:
            # Use sub element on et to compute clef.
            clef = ET.SubElement(attributes, "clef", {"number": staff})
            ET.SubElement(clef, "sign").text = sign
            ET.SubElement(clef, "line").text = line


def _tempo_direction(measure, bpm, offset):
    # Use sub element on et to compute direction.
    direction = ET.SubElement(measure, "direction", {"placement": "above"})
    # Use sub element on et to compute dtype.
    dtype = ET.SubElement(direction, "direction-type")
    # Use sub element on et to compute metronome.
    metronome = ET.SubElement(dtype, "metronome")
    ET.SubElement(metronome, "beat-unit").text = "quarter"
    # Choose text based on float(bpm).is_integer().
    ET.SubElement(metronome, "per-minute").text = (str(int(bpm)) if float(bpm).is_integer() else str(bpm))
    # Handle the case where offset.
    if offset:
        # Normalize text to text.
        ET.SubElement(direction, "offset").text = str(offset)
    # Sub element on et.
    ET.SubElement(direction, "sound", {"tempo": str(bpm)})


def musicxml_tree(piece):
    return _score_tree(piece, *_prepared(piece))


# Score tree.
def _score_tree(piece, clock, measures, rows, voices, voice_hands, voice_numbers, explicit,
                rest_lengths=None, rest_spelling=None):
    # Use element on et to compute root.
    root = ET.Element("score-partwise", {"version": MUSICXML_VERSION})
    # Use sub element on et to compute work.
    work = ET.SubElement(root, "work")
    # Look up 'title' on piece for text.
    ET.SubElement(work, "work-title").text = piece.get(
        "title", "Piano Assistant export " + piece["version_id"])
    # Use sub element on et to compute identification.
    identification = ET.SubElement(root, "identification")
    ET.SubElement(ET.SubElement(identification, "encoding"), "software").text = "AI Piano Composition Assistant"
    # Use sub element on et to compute misc.
    misc = ET.SubElement(identification, "miscellaneous")
    # Process each name, value.
    for name, value in (("piece-id", piece["piece_id"]), ("version-id", piece["version_id"]),
                        ("seconds-authoritative", "true"), ("notation-contract", CONTRACT),
                        ("explicit-musical-voices", str(explicit).lower())):
        ET.SubElement(misc, "miscellaneous-field", {"name": name}).text = value
    # Use sub element on et to compute part list.
    part_list = ET.SubElement(root, "part-list")
    # Use sub element on et to compute score part.
    score_part = ET.SubElement(part_list, "score-part", {"id": "P1"})
    ET.SubElement(score_part, "part-name").text = "Piano"
    # Use sub element on et to compute part.
    part = ET.SubElement(root, "part", {"id": "P1"})
    # Create by segment buckets on first use.
    by_segment = defaultdict(list)
    # Process row from rows.
    for row in rows:
        # Process segment from row['segments'].
        for segment in row["segments"]:
            # Collect row, segment in by_segment[segment['measure'], row['voice_id']].
            by_segment[(segment["measure"], row["voice_id"])].append((row, segment))
    previous_meter = None
    # Process index, layout from enumerate(measures).
    for index, layout in enumerate(measures):
        # Use sub element on et to compute measure.
        measure = ET.SubElement(part, "measure", {"number": layout["number"],
            **({"implicit": "yes"} if layout["implicit"] else {})})
        # Handle the case where index and index % 3 == 0.
        if index and index % 3 == 0:
            # Sub element on et.
            ET.SubElement(measure, "print", {"new-system": "yes"})
        meter_key = (layout["meter"]["numerator"], layout["meter"]["denominator"])
        # Handle the case where index == 0 or meter_key != previous_meter.
        if index == 0 or meter_key != previous_meter:
            # Attributes.
            _attributes(measure, layout["meter"], index == 0)
        previous_meter = meter_key
        # Process point from clock.tempi.
        for point in clock.tempi:
            tick, left = _quantized(point["beat"], "tempo change"), layout["start_tick"]
            # Handle the case where left <= tick < left + layout['duration'].
            if left <= tick < left + layout["duration"]:
                # Tempo direction.
                _tempo_direction(measure, point["bpm"], tick - left)
        # Process voice index, voice from enumerate(voices).
        for voice_index, voice in enumerate(voices):
            # Handle the case where voice_index.
            if voice_index:
                # Use sub element on et to compute backup.
                backup = ET.SubElement(measure, "backup")
                # Normalize text to text.
                ET.SubElement(backup, "duration").text = str(layout["duration"])
            cursor, groups = layout["start_tick"], defaultdict(list)
            # Process row, segment from by_segment[index, voice].
            for row, segment in by_segment[(index, voice)]:
                # Collect row, segment in groups[segment['start'], segment['end']].
                groups[(segment["start"], segment["end"])].append((row, segment))
            # Process start, end, group from sorted(groups.items()).
            for (start, end), group in sorted(groups.items()):
                # Process each length.
                for length in (rest_spelling(cursor,start,layout) if rest_spelling else rest_lengths(start-cursor) if rest_lengths else [start-cursor]):
                    # Rest.
                    _rest(measure, length, voice_hands[voice], voice_numbers[voice])
                # Process each chord index, row, segment.
                for chord_index, (row, segment) in enumerate(sorted(
                        group, key=lambda item: item[0]["note"]["pitch"])):
                    # Note element.
                    _note_element(measure, row, segment, end - start,
                                  voice_numbers[voice], chord=bool(chord_index))
                cursor = end
            # Subtract to find remaining.
            remaining = layout["start_tick"] + layout["duration"] - cursor
            # Process each length.
            for length in (rest_spelling(cursor,cursor+remaining,layout) if rest_spelling else rest_lengths(remaining) if rest_lengths else [remaining]):
                # Rest.
                _rest(measure, length, voice_hands[voice], voice_numbers[voice])
    return ET.ElementTree(root)


# Export musicxml.
def export_musicxml(piece, path):
    # Use musicxml tree to compute tree.
    tree = musicxml_tree(piece)
    # Indent on et.
    ET.indent(tree, space="  ")
    # Use resolve on Path(path) to compute path.
    path = Path(path).resolve()
    # Mkdir on parent.
    path.parent.mkdir(parents=True, exist_ok=True)
    # Reject this input when path.exists().
    if path.exists():
        raise FileExistsError(path)
    # Use mkstemp on tempfile to compute descriptor, temporary.
    descriptor, temporary = tempfile.mkstemp(prefix=".musicxml-", suffix=".tmp", dir=path.parent)
    # Close on os.
    os.close(descriptor)
    try:
        # Open temporary only for this block.
        with open(temporary, "wb") as stream:
            # Write on stream.
            stream.write(b'<?xml version="1.0" encoding="UTF-8" standalone="no"?>\n')
            # Write on tree.
            tree.write(stream, encoding="utf-8", xml_declaration=False, short_empty_elements=True)
            # Write on stream.
            stream.write(b"\n")
        # Verify musicxml roundtrip.
        verify_musicxml_roundtrip(piece, temporary)
        # Link on os.
        os.link(temporary, path)
    finally:
        # Unlink on Path(temporary).
        Path(temporary).unlink(missing_ok=True)
    return {"output": str(path), "version_id": piece["version_id"], "contract": CONTRACT}


# Read musicxml structure.
def read_musicxml_structure(path):
    # Use getroot to compute root.
    root = ET.parse(path).getroot()
    # Look up 'part' on root for part.
    part = root.find("part")
    # Handle a missing part.
    if part is None:
        raise ValueError("MusicXML has no part")
    divisions, absolute = None, 0
    segments, tempo_map, meter_map = [], [], []
    # Process measure from part.findall('measure').
    for measure in part.findall("measure"):
        # Look up 'attributes/divisions' on measure for value.
        value = measure.findtext("attributes/divisions")
        # Use the available value.
        if value is not None:
            # Normalize divisions to an integer.
            divisions = int(value)
        # Reject this input when no divisions.
        if not divisions:
            raise ValueError("MusicXML divisions are missing")
        # Look up 'attributes/time' on measure for time.
        time = measure.find("attributes/time")
        # Use the available time.
        if time is not None:
            # Look up 'number' on measure for number.
            number = measure.get("number", "1")
            # Collect this entry in meter map.
            meter_map.append(dict(bar=1 if number == "0" else int(number),
                numerator=int(time.findtext("beats")), denominator=int(time.findtext("beat-type"))))
        # Process direction from measure.findall('direction').
        for direction in measure.findall("direction"):
            # Look up 'sound' on direction for sound.
            sound = direction.find("sound")
            # Handle the case where sound is not None and sound.get('tempo') is not None.
            if sound is not None and sound.get("tempo") is not None:
                offset, bpm = int(direction.findtext("offset") or 0), float(sound.get("tempo"))
                # Collect this entry in tempo map.
                tempo_map.append(dict(beat=(absolute + offset) / divisions,
                                      bpm=int(bpm) if bpm.is_integer() else bpm))
        cursor, maximum, last_start = 0, 0, {}
        # Process child from measure.
        for child in measure:
            # Handle the case where child.tag == 'backup'.
            if child.tag == "backup":
                # Adjust cursor for this step.
                cursor -= int(child.findtext("duration"))
            elif child.tag == "forward":
                # Accumulate cursor for this step.
                cursor += int(child.findtext("duration")); maximum = max(maximum, cursor)
            elif child.tag == "note":
                duration, voice = int(child.findtext("duration") or 0), child.findtext("voice") or "1"
                # Look up 'type' on child for note type.
                note_type = child.findtext("type")
                # Count items for dots.
                dots = len(child.findall("dot"))
                # Handle a missing note type.
                if note_type is None:
                    raise ValueError("MusicXML visual note type is missing")
                visual = None
                # Process quarters, candidate from _NOTE_TYPES.
                for quarters, candidate in _NOTE_TYPES:
                    # Handle the case where candidate == note_type.
                    if candidate == note_type:
                        # Round the computed base.
                        base = round(quarters * divisions)
                        # Choose visual based on dots.
                        visual = base * (2 - 1 / (2 ** dots)) if dots else base
                        break
                # Reject this input when visual != duration.
                if visual != duration:
                    raise ValueError("MusicXML visual duration does not match duration")
                # Evaluate the condition for chord.
                chord = child.find("chord") is not None
                # Choose start based on chord.
                start = last_start.get(voice, cursor - duration) if chord else cursor
                # Handle a missing child.find('rest').
                if child.find("rest") is None:
                    step, alter = child.findtext("pitch/step"), int(child.findtext("pitch/alter") or 0)
                    # Normalize octave to an integer.
                    octave = int(child.findtext("pitch/octave"))
                    # Combine the values for pc.
                    pc = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}[step] + alter
                    try:
                        # Use loads on json to compute meta.
                        meta = json.loads(child.findtext("notations/other-notation") or "{}")
                    except (TypeError, ValueError):
                        meta = {}
                    staff = child.findtext("staff") or "1"
                    # Collect this entry in segments.
                    segments.append(dict(id=meta.get("note_id", child.get("id")),
                        pitch=(octave + 1) * 12 + pc, start=(absolute + start) / divisions,
                        duration=duration / divisions, hand=None if meta.get("contract") == "qt-local-staff-1"
                        else ("right" if staff == "1" else "left"),
                        velocity=meta.get("velocity"), voice_id=meta.get("voice_id"),
                        tie_start=child.find("tie[@type='start']") is not None,
                        tie_stop=child.find("tie[@type='stop']") is not None))
                # Handle the case where no chord.
                if not chord:
                    last_start[voice] = cursor; cursor += duration; maximum = max(maximum, cursor)
        absolute += maximum
    # Create grouped buckets on first use.
    grouped = defaultdict(list)
    # Process segment from segments.
    for segment in segments:
        # Collect segment in grouped[segment['id']].
        grouped[segment["id"]].append(segment)
    # Start an empty list for notes.
    notes = []
    # Process ident, group from grouped.items().
    for ident, group in grouped.items():
        # Sort on group.
        group.sort(key=lambda row: row["start"]); first = group[0]
        if any((r["pitch"], r["hand"], r["velocity"], r["voice_id"]) !=
               (first["pitch"], first["hand"], first["velocity"], first["voice_id"]) for r in group):
            raise ValueError("MusicXML tied note metadata mismatch")
        # Process before, after from zip(group, group[1:]).
        for before, after in zip(group, group[1:]):
            if (not before["tie_start"] or not after["tie_stop"] or
                    abs(before["start"] + before["duration"] - after["start"]) > BEAT_TOLERANCE):
                raise ValueError("MusicXML tied note continuity mismatch")
        # Collect this entry in notes.
        notes.append(dict(id=ident, pitch=first["pitch"], start=first["start"],
            duration=sum(r["duration"] for r in group), hand=first["hand"], velocity=first["velocity"],
            voice_id=first["voice_id"], segments=len(group)))
    unique_meters = []
    # Process row from meter_map.
    for row in meter_map:
        # Handle the case where not unique_meters or row != unique_meters[-1].
        if not unique_meters or row != unique_meters[-1]:
            # Collect row in unique meters.
            unique_meters.append(row)
    return {"notes": notes, "tempo_map": tempo_map, "meter_map": unique_meters}


# Read musicxml notes.
def read_musicxml_notes(path):
    return read_musicxml_structure(path)["notes"]


# Verify musicxml roundtrip.
def verify_musicxml_roundtrip(piece, path):
    clock, _measures, rows, _voices, _hands, _numbers, explicit = _prepared(piece)
    # Order the entries for expected.
    expected = sorted((r["note"]["id"], r["note"]["pitch"], clock.seconds_to_beat(r["note"]["start"]),
        clock.seconds_to_beat(r["note"]["end"]) - clock.seconds_to_beat(r["note"]["start"]),
        r["hand"], r["note"]["velocity"], r["voice_id"], len(r["segments"])) for r in rows)
    # Use read musicxml structure to compute structure.
    structure = read_musicxml_structure(path)
    # Order the entries for actual.
    actual = sorted((n["id"], n["pitch"], n["start"], n["duration"], n["hand"], n["velocity"],
                     n["voice_id"], n["segments"]) for n in structure["notes"])
    # Reject this input when len(expected) != len(actual).
    if len(expected) != len(actual):
        raise ValueError("MusicXML roundtrip note count mismatch")
    # Process before, after from zip(expected, actual).
    for before, after in zip(expected, actual):
        if before[:2] != after[:2] or before[4:] != after[4:] or any(
                abs(before[i] - after[i]) > BEAT_TOLERANCE for i in (2, 3)):
            raise ValueError("MusicXML roundtrip note mismatch")
    # Reject this input when structure['tempo_map'] != piece['time_grid']['tempo_map'].
    if structure["tempo_map"] != piece["time_grid"]["tempo_map"]:
        raise ValueError("MusicXML roundtrip tempo map mismatch")
    # Reject this input when structure['meter_map'] != piece['time_grid']['meter_map'].
    if structure["meter_map"] != piece["time_grid"]["meter_map"]:
        raise ValueError("MusicXML roundtrip meter map mismatch")
    return {"notes": len(actual), "tied_segments": sum(n[-1] for n in actual) - len(actual),
            "explicit_voices": explicit, "max_beat_error": 0 if not actual else max(
                max(abs(a[2] - b[2]), abs(a[3] - b[3])) for a, b in zip(expected, actual))}
