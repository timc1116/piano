from pathlib import Path
from shutil import copyfile
from xml.etree import ElementTree as ET

# Notation only. Do not move a cursor across a beat, merge a note or edit a
# direction. MIDI remains the already generated performance MIDI.
_VALUES = {(8, 0): "quarter", (4, 0): "eighth", (2, 0): "16th", (1, 0): "32nd",
           (6, 1): "eighth", (3, 1): "16th"}
_ALLOWED = {"rest", "duration", "voice", "type", "dot", "staff"}


def _rest(note):
    # Look up 'rest' on note for rest.
    rest = note.find("rest")
    # Snapshot keys as a tuple.
    keys = tuple(child.tag for child in note)
    if (note.tag != "note" or note.attrib or rest is None or rest.attrib or len(rest)
            or not set(keys) <= _ALLOWED or any(k != "dot" and keys.count(k) > 1 for k in keys)
            or note.find("type") is None):
        return None
    return note.findtext("staff", "1"), note.findtext("voice", "1")


def _positions(measure):
    cursor = end = 0
    positions = []
    # Process node from measure.
    for node in measure:
        # Handle the case where node.tag in ('note', 'forward', 'backup').
        if node.tag in ("note", "forward", "backup"):
            # Skip this entry when node.find('chord') is not None or node.find('grace') is not None.
            if node.find("chord") is not None or node.find("grace") is not None:
                continue
            # Normalize duration to an integer.
            duration = int(node.findtext("duration", "0"))
            # Reject this input when duration <= 0.
            if duration <= 0:
                raise ValueError("Invalid duration")
            # Handle the case where node.tag == 'backup'.
            if node.tag == "backup":
                cursor -= duration
                # Reject this input when cursor < 0.
                if cursor < 0:
                    raise ValueError("Invalid position")
            else:
                # Collect node, cursor, duration in positions.
                positions.append((node, cursor, duration))
                cursor += duration
                # Take the largest value for end.
                end = max(end, cursor)
    return positions, end


def simplify(tree):
    merged = hidden = beamed = 0
    # Use getroot on tree to compute root.
    root = tree.getroot()
    # Exit early when root.tag != 'score-partwise'.
    if root.tag != "score-partwise":
        return merged, hidden, beamed
    # Process part from root.findall('part').
    for part in root.findall("part"):
        divisions = beats = unit = 0
        # Process measure from part.findall('measure').
        for measure in part.findall("measure"):
            try:
                # Look up 'attributes' on measure for attrs.
                attrs = measure.findall("attributes")
                # Skip this entry when len(attrs) > 1.
                if len(attrs) > 1:
                    continue
                # Normalize divisions to an integer.
                divisions = int(measure.findtext("attributes/divisions", str(divisions)))
                # Normalize beats to an integer.
                beats = int(measure.findtext("attributes/time/beats", str(beats)))
                # Normalize unit to an integer.
                unit = int(measure.findtext("attributes/time/beat-type", str(unit)))
                if (divisions <= 0 or beats not in (3, 4) or unit != 4
                        or measure.get("implicit") == "yes"
                        or measure.find("attributes/time[@number]") is not None):
                    continue
                # Use positions to compute positions, end.
                positions, end = _positions(measure)
                # Skip this entry when end != divisions * beats.
                if end != divisions * beats:
                    continue
            except ValueError:
                continue
            # Index the selected entries as located.
            located = {node: (start, duration) for node, start, duration in positions}
            # Snapshot nodes as a list.
            nodes = list(measure)
            i = 0
            # Keep processing while i < len(nodes).
            while i < len(nodes):
                first = nodes[i]
                # Use rest to compute voice.
                voice = _rest(first)
                # Handle the case where voice is None or first not in located.
                if voice is None or first not in located:
                    i += 1
                    continue
                start, length = located[first]
                # Combine the values for current.
                current = start + length
                best = None
                # Combine the values for j.
                j = i + 1
                # Keep processing while j < len(nodes).
                while j < len(nodes):
                    # Read following from nodes[j].
                    following = nodes[j]
                    # Handle the case where _rest(following) != voice or following not in located.
                    if _rest(following) != voice or following not in located:
                        break
                    onset, duration = located[following]
                    if onset != current or onset + duration > (start // divisions + 1) * divisions:
                        break
                    # Accumulate current for this step.
                    current += duration
                    # Use divmod to compute grid, remainder.
                    grid, remainder = divmod((current - start) * 8, divisions)
                    # Use quarter/half-beat subdivision, never round or cross a beat.
                    if not remainder:
                        # Process size, dots, kind from _VALUES.items().
                        for (size, dots), kind in _VALUES.items():
                            if size == grid and ((start % divisions) * 8) % (divisions * (size if not dots else size // 3)) == 0:
                                best = j, current - start, kind, dots
                    j += 1
                # Handle a missing best.
                if best is None:
                    i += 1
                    continue
                j, duration, kind, dots = best
                # Normalize text to text.
                first.find("duration").text = str(duration)
                first.find("type").text = kind
                # Process dot from first.findall('dot').
                for dot in first.findall("dot"):
                    # Remove on first.
                    first.remove(dot)
                # Combine the values for pos.
                pos = list(first).index(first.find("type")) + 1
                # Process offset from range(dots).
                for offset in range(dots):
                    # Insert on first.
                    first.insert(pos + offset, ET.Element("dot"))
                # Process node from nodes[i + 1:j + 1].
                for node in nodes[i + 1:j + 1]:
                    # Remove on measure.
                    measure.remove(node)
                    merged += 1
                # Combine the values for i.
                i = j + 1
            # Use positions to compute positions, .
            positions, _ = _positions(measure)
            seen = {}
            # Process node, start, duration from positions.
            for node, start, duration in positions:
                # Use rest to compute info.
                info = _rest(node)
                # Handle a missing info.
                if info is None:
                    continue
                staff, voice = info
                key = (staff, start, duration, node.findtext("type"), len(node.findall("dot")))
                # Use setdefault on seen to compute previous.
                previous = seen.setdefault(key, voice)
                # Handle the case where previous != voice.
                if previous != voice:
                    # Keep one visible rest marking the entry, and preserve spacing.
                    node.set("print-object", "no")
                    # Set on node.
                    node.set("print-spacing", "yes")
                    hidden += 1
            # Index the selected entries as located.
            located = {node: (start, duration) for node, start, duration in positions}
            group = []
            def flush():
                # Handle the case where len(group) > 1.
                if len(group) > 1:
                    # Process i, note, at, length, voice, depth from enumerate(group).
                    for i, (note, at, length, voice, depth) in enumerate(group):
                        # Use next to compute index.
                        index = next((j for j, n in enumerate(note)
                                     if n.tag in ("notations", "lyric", "play", "listen")), len(note))
                        # Process level from range(1, depth + 1).
                        for level in range(1, depth + 1):
                            # Use element on et to compute beam.
                            beam = ET.Element("beam", number=str(level))
                            # Choose text based on i == 0.
                            beam.text = "begin" if i == 0 else "end" if i == len(group) - 1 else "continue"
                            # Insert on note.
                            note.insert(index + level - 1, beam)
                    return len(group)
                return 0

            # Snapshot nodes as a list.
            nodes = list(measure)
            # Process i, node from enumerate(nodes).
            for i, node in enumerate(nodes):
                # Look up node on located for at, length.
                at, length = located.get(node, (-1, 0))
                # Look up node.findtext('type') on {'eighth': 1, '16th': 2} for depth.
                depth = {"eighth": 1, "16th": 2}.get(node.findtext("type"), 0)
                voice = (node.findtext("voice", "1"), node.findtext("staff", "1"))
                # Evaluate the condition for valid.
                valid = (node.find("pitch") is not None and depth and at >= 0
                         and length * (2 ** depth) == divisions
                         and at % length == 0
                         and at // divisions == (at + length - 1) // divisions
                         and all(node.find(tag) is None for tag in
                                 ("dot", "beam", "tie", "time-modification", "chord", "grace"))
                         and (i + 1 == len(nodes) or nodes[i + 1].find("chord") is None))
                if group and (not valid or (at, voice, depth, at // divisions) !=
                              (group[-1][1] + group[-1][2], group[-1][3], group[-1][4], group[0][1] // divisions)):
                    # Accumulate beamed for this step.
                    beamed += flush()
                    group = []
                # Handle the case where valid.
                if valid:
                    # Collect node, at, length, voice, depth in group.
                    group.append((node, at, length, voice, depth))
            # Accumulate beamed for this step.
            beamed += flush()
    return merged, hidden, beamed


# Prepare.
def prepare(source, dest, parts, render):
    # Mkdir on dest.
    dest.mkdir()
    pages = {}
    changes = 0
    # Process part from parts.
    for part in parts:
        # Divide to calculate directory.
        directory = dest / part
        # Mkdir on directory.
        directory.mkdir()
        # Divide to calculate source xml.
        source_xml = source / part / (part + ".musicxml")
        # Divide to calculate target.
        target = directory / source_xml.name
        # Use parse on et to compute doc.
        doc = ET.parse(source_xml)
        # Total the values for count.
        count = sum(simplify(doc))
        # Handle the case where count.
        if count:
            # Write on doc.
            doc.write(target, encoding="utf-8", xml_declaration=True)
        else:
            # Copyfile.
            copyfile(source_xml, target)
        # Copyfile.
        copyfile(source_xml.with_suffix(".mid"), target.with_suffix(".mid"))
        changes += count
        # Use render to compute pages[part].
        pages[part] = render(target)
        # Reject this input when not pages[part].
        if not pages[part]:
            raise ValueError("无法预览易读谱")
    return pages, changes
