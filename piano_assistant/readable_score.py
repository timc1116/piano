from pathlib import Path
from shutil import copyfile
from xml.etree import ElementTree as ET

# Notation only. Do not move a cursor across a beat, merge a note or edit a
# direction. MIDI remains the already generated performance MIDI.
_VALUES = {(8, 0): "quarter", (4, 0): "eighth", (2, 0): "16th", (1, 0): "32nd",
           (6, 1): "eighth", (3, 1): "16th"}
_ALLOWED = {"rest", "duration", "voice", "type", "dot", "staff"}


def _rest(note):
    rest = note.find("rest")
    keys = tuple(child.tag for child in note)
    if (note.tag != "note" or note.attrib or rest is None or rest.attrib or len(rest)
            or not set(keys) <= _ALLOWED or any(k != "dot" and keys.count(k) > 1 for k in keys)
            or note.find("type") is None):
        return None
    return note.findtext("staff", "1"), note.findtext("voice", "1")


def _positions(measure):
    cursor = end = 0
    positions = []
    for node in measure:
        if node.tag in ("note", "forward", "backup"):
            if node.find("chord") is not None or node.find("grace") is not None:
                continue
            duration = int(node.findtext("duration", "0"))
            if duration <= 0:
                raise ValueError("Invalid duration")
            if node.tag == "backup":
                cursor -= duration
                if cursor < 0:
                    raise ValueError("Invalid position")
            else:
                positions.append((node, cursor, duration))
                cursor += duration
                end = max(end, cursor)
    return positions, end


def simplify(tree):
    merged = hidden = beamed = 0
    root = tree.getroot()
    if root.tag != "score-partwise":
        return merged, hidden, beamed
    for part in root.findall("part"):
        divisions = beats = unit = 0
        for measure in part.findall("measure"):
            try:
                attrs = measure.findall("attributes")
                if len(attrs) > 1:
                    continue
                divisions = int(measure.findtext("attributes/divisions", str(divisions)))
                beats = int(measure.findtext("attributes/time/beats", str(beats)))
                unit = int(measure.findtext("attributes/time/beat-type", str(unit)))
                if (divisions <= 0 or beats not in (3, 4) or unit != 4
                        or measure.get("implicit") == "yes"
                        or measure.find("attributes/time[@number]") is not None):
                    continue
                positions, end = _positions(measure)
                if end != divisions * beats:
                    continue
            except ValueError:
                continue
            located = {node: (start, duration) for node, start, duration in positions}
            nodes = list(measure)
            i = 0
            while i < len(nodes):
                first = nodes[i]
                voice = _rest(first)
                if voice is None or first not in located:
                    i += 1
                    continue
                start, length = located[first]
                current = start + length
                best = None
                j = i + 1
                while j < len(nodes):
                    following = nodes[j]
                    if _rest(following) != voice or following not in located:
                        break
                    onset, duration = located[following]
                    if onset != current or onset + duration > (start // divisions + 1) * divisions:
                        break
                    current += duration
                    grid, remainder = divmod((current - start) * 8, divisions)
                    # Use quarter/half-beat subdivision, never round or cross a beat.
                    if not remainder:
                        for (size, dots), kind in _VALUES.items():
                            if size == grid and ((start % divisions) * 8) % (divisions * (size if not dots else size // 3)) == 0:
                                best = j, current - start, kind, dots
                    j += 1
                if best is None:
                    i += 1
                    continue
                j, duration, kind, dots = best
                first.find("duration").text = str(duration)
                first.find("type").text = kind
                for dot in first.findall("dot"):
                    first.remove(dot)
                pos = list(first).index(first.find("type")) + 1
                for offset in range(dots):
                    first.insert(pos + offset, ET.Element("dot"))
                for node in nodes[i + 1:j + 1]:
                    measure.remove(node)
                    merged += 1
                i = j + 1
            positions, _ = _positions(measure)
            seen = {}
            for node, start, duration in positions:
                info = _rest(node)
                if info is None:
                    continue
                staff, voice = info
                key = (staff, start, duration, node.findtext("type"), len(node.findall("dot")))
                previous = seen.setdefault(key, voice)
                if previous != voice:
                    # Keep one visible rest marking the entry, and preserve spacing.
                    node.set("print-object", "no")
                    node.set("print-spacing", "yes")
                    hidden += 1
            located = {node: (start, duration) for node, start, duration in positions}
            group = []
            def flush():
                if len(group) > 1:
                    for i, (note, at, length, voice, depth) in enumerate(group):
                        index = next((j for j, n in enumerate(note)
                                     if n.tag in ("notations", "lyric", "play", "listen")), len(note))
                        for level in range(1, depth + 1):
                            beam = ET.Element("beam", number=str(level))
                            beam.text = "begin" if i == 0 else "end" if i == len(group) - 1 else "continue"
                            note.insert(index + level - 1, beam)
                    return len(group)
                return 0

            nodes = list(measure)
            for i, node in enumerate(nodes):
                at, length = located.get(node, (-1, 0))
                depth = {"eighth": 1, "16th": 2}.get(node.findtext("type"), 0)
                voice = (node.findtext("voice", "1"), node.findtext("staff", "1"))
                valid = (node.find("pitch") is not None and depth and at >= 0
                         and length * (2 ** depth) == divisions
                         and at % length == 0
                         and at // divisions == (at + length - 1) // divisions
                         and all(node.find(tag) is None for tag in
                                 ("dot", "beam", "tie", "time-modification", "chord", "grace"))
                         and (i + 1 == len(nodes) or nodes[i + 1].find("chord") is None))
                if group and (not valid or (at, voice, depth, at // divisions) !=
                              (group[-1][1] + group[-1][2], group[-1][3], group[-1][4], group[0][1] // divisions)):
                    beamed += flush()
                    group = []
                if valid:
                    group.append((node, at, length, voice, depth))
            beamed += flush()
    return merged, hidden, beamed


def prepare(source, dest, parts, render):
    dest.mkdir()
    pages = {}
    changes = 0
    for part in parts:
        directory = dest / part
        directory.mkdir()
        source_xml = source / part / (part + ".musicxml")
        target = directory / source_xml.name
        doc = ET.parse(source_xml)
        count = sum(simplify(doc))
        if count:
            doc.write(target, encoding="utf-8", xml_declaration=True)
        else:
            copyfile(source_xml, target)
        copyfile(source_xml.with_suffix(".mid"), target.with_suffix(".mid"))
        changes += count
        pages[part] = render(target)
        if not pages[part]:
            raise ValueError("无法预览易读谱")
    return pages, changes
