"""Conservative, same-score piano evidence for suggested melody chord labels."""

from dataclasses import dataclass
from fractions import Fraction
from xml.etree import ElementTree as ET


# Snapshot pc as a dict.
_PC = dict(zip("CDEFGAB", (0, 2, 4, 5, 7, 9, 11)))
_KINDS = {"": "major", "m": "minor", "7": "dominant", "m7": "minor-seventh",
          "maj7": "major-seventh", "dim": "diminished"}
_FORMS = {"": {0,4,7}, "m": {0,3,7}, "7": {0,4,7,10}, "m7": {0,3,7,10},
          "maj7": {0,4,7,11}, "dim": {0,3,6}}


# Keep suggestion fields together as one record.
@dataclass(frozen=True)
class Suggestion:
    measure_index: int
    offset: Fraction  # Quarter-note units from this printed measure's start.
    root: str
    quality: str
    bass: str = None

    def as_musicxml(self, divisions):
        """Build an onset-relative <harmony> at a measure's opening cursor."""
        def spelling(node, tag, name):
            # Use sub element on et to compute elem.
            elem = ET.SubElement(node, tag)
            ET.SubElement(elem, tag + "-step").text = name[0]
            # Handle the case where len(name) > 1.
            if len(name) > 1:
                # Choose text based on name[1] == '#'.
                ET.SubElement(elem, tag + "-alter").text = "1" if name[1] == "#" else "-1"
        # Use element on et to compute harmony.
        harmony = ET.Element("harmony", {"type": "explicit", "placement": "above"})
        # Spelling.
        spelling(harmony, "root", self.root)
        ET.SubElement(harmony, "kind").text = _KINDS[self.quality]
        # Handle the case where self.bass.
        if self.bass:
            # Spelling.
            spelling(harmony, "bass", self.bass)
        # Scale the value for ticks.
        ticks = self.offset * divisions
        # Reject this input when ticks.denominator != 1.
        if ticks.denominator != 1:
            raise ValueError("Chord onset is not representable at score divisions")
        # Handle the case where ticks.
        if ticks:
            # Normalize text to text.
            ET.SubElement(harmony, "offset").text = str(ticks.numerator)
        return harmony


# Keep tone fields together as one record.
@dataclass(frozen=True)
class _Tone:
    start: Fraction
    end: Fraction
    midi: int
    spelling: str
    continued: bool=False


# Read.
def _read(path, *, with_pedal=False):
    # Use getroot to compute root.
    root = ET.parse(path).getroot()
    # Process e from root.iter().
    for e in root.iter():
        e.tag = e.tag.rsplit("}", 1)[-1]
    # Reject this input when root.tag != 'score-partwise'.
    if root.tag != "score-partwise":
        raise ValueError("Expected score-partwise")
    # Look up 'part' on root for part.
    part, = root.findall("part")
    # Look up 'part-list/score-part' on root for declared.
    declared, = root.findall("part-list/score-part")
    # Reject this input when part.get('id') != declared.get('id').
    if part.get("id") != declared.get("id"):
        raise ValueError("Part identity mismatch")
    # Look up 'midi-instrument/midi-program' on declared for instruments.
    instruments = declared.findall("midi-instrument/midi-program")
    # Use findall on declared to compute sounds.
    sounds = declared.findall("score-instrument/instrument-sound")
    # Piano codes are one-based MusicXML/GM, not the zero-based MIDI programs.
    piano_tools = (all((s.text or "").startswith("keyboard.piano") for s in sounds)
                   if sounds else bool(instruments) and all(int(p.text) in (1, 2) for p in instruments))
    measures = []
    tempo = {}
    div = None
    meter = None
    # Use fraction to compute elapsed.
    elapsed = Fraction(0)
    pedal=False
    pedal_active=[]
    # Process measure from part.findall('measure').
    for measure in part.findall("measure"):
        # Use fraction to compute cursor.
        cursor = maximum = Fraction(0)
        chord_start = None
        tones = []
        repeats = []
        has_pedal=pedal
        # Process event from measure.
        for event in measure:
            # Handle the case where event.tag == 'attributes'.
            if event.tag == "attributes":
                # Use the available event.find('transpose').
                if event.find("transpose") is not None:
                    raise ValueError("Not a concert-pitch source")
                # Look up 'divisions' on event for raw div.
                raw_div = event.findtext("divisions")
                # Use the available raw div.
                if raw_div is not None:
                    # Normalize div to an integer.
                    div = int(raw_div)
                    # Reject this input when div <= 0.
                    if div <= 0:
                        raise ValueError("Invalid score divisions")
                # Look up 'time' on event for time.
                time = event.find("time")
                # Use the available time.
                if time is not None:
                    meter = (int(time.findtext("beats")), int(time.findtext("beat-type")))
            elif event.tag in ("forward", "backup"):
                # Use fraction to compute duration.
                duration = Fraction(int(event.findtext("duration")), div)
                # Reject this input when duration <= 0.
                if duration <= 0:
                    raise ValueError("Invalid clock movement")
                # Accumulate cursor for this step.
                cursor += duration if event.tag == "forward" else -duration
                # Reject this input when cursor < 0.
                if cursor < 0:
                    raise ValueError("Invalid score cursor")
                # Take the largest value for maximum.
                maximum = max(maximum, cursor)
                chord_start = None
            elif event.tag == "direction" and event.find("sound[@tempo]") is not None:
                # Use fraction to compute offset.
                offset = Fraction(int(event.findtext("offset", "0")), div)
                # Use fraction to compute bpm.
                bpm = Fraction(event.find("sound[@tempo]").get("tempo"))
                # Combine the values for where.
                where = elapsed + cursor + offset
                if bpm <= 0 or (where in tempo and abs(tempo[where] - bpm) > Fraction(1, 10**6)):
                    raise ValueError("Conflicting score tempo")
                tempo[where] = bpm
            elif event.tag == "direction":
                # Process mark from event.findall('direction-type/pedal').
                for mark in event.findall('direction-type/pedal'):
                    # Look up 'type' on mark for style.
                    style=mark.get('type')
                    # Handle the case where style in ('start', 'sostenuto', 'change', 'continue', 'resume').
                    if style in ('start','sostenuto','change','continue','resume'):
                        pedal=has_pedal=True
                    elif style in ('stop','discontinue'):
                        pedal=False
            elif event.tag == "barline":
                # Merge these entries into repeats.
                repeats.extend((event.get("location"), x.tag, tuple(sorted(x.attrib.items())))
                               for x in event if x.tag in ("repeat", "ending"))
            elif event.tag == "note":
                # Use the available event.find('grace').
                if event.find("grace") is not None:
                    continue
                # Use fraction to compute duration.
                duration = Fraction(int(event.findtext("duration")), div)
                # Reject this input when duration <= 0.
                if duration <= 0:
                    raise ValueError("Empty note")
                # Handle a missing event.find('chord').
                if event.find("chord") is None:
                    chord_start = cursor
                    # Accumulate cursor for this step.
                    cursor += duration
                elif chord_start is None:
                    raise ValueError("Invalid chord")
                start = chord_start
                # Combine the values for end.
                end = start + duration
                # Take the largest value for maximum.
                maximum = max(maximum, end)
                # Look up 'pitch' on event for pitch.
                pitch = event.find("pitch")
                # Handle a missing pitch.
                if pitch is None:
                    # Handle a missing event.find('rest').
                    if event.find("rest") is None:
                        raise ValueError("Unsupported nonpitched event")
                    continue
                # Look up 'step' on pitch for step.
                step = pitch.findtext("step")
                # Normalize alter to an integer.
                alter = int(pitch.findtext("alter", "0"))
                # Reject this input when alter not in (-1, 0, 1).
                if alter not in (-1, 0, 1):
                    raise ValueError("Unsupported piano pitch spelling")
                # Combine the values for midi.
                midi = (int(pitch.findtext("octave")) + 1) * 12 + _PC[step] + alter
                # Test for at least one match for held.
                held=any(z.get('type')=='stop' for z in event.findall('tie')+event.findall('notations/tied'))
                # Collect this entry in tones.
                tones.append(_Tone(start, end, midi, step + {0: "", 1: "#", -1: "b"}[alter],held))
        # Reject this input when maximum <= 0 or meter is None.
        if maximum <= 0 or meter is None:
            raise ValueError("Unavailable measure clock")
        measure_id = measure.get("number"), maximum, meter, tuple(repeats)
        # Collect measure id, tones in measures.
        measures.append((measure_id, tones))
        # Collect has pedal in pedal active.
        pedal_active.append(has_pedal)
        elapsed += maximum
    # Reject this input when no measures.
    if not measures:
        raise ValueError("Empty score")
    return (measures, tempo, piano_tools,pedal_active) if with_pedal else (measures, tempo, piano_tools)


def _identify(tones):
    # At most one suggested label per bar. A label may move to another *real
    # piano onset* within the first beat if conflicting bass is fading.
    for at in sorted({n.start for n in tones if n.start < 1}):
        # Order the entries for active.
        active = sorted((n for n in tones if n.start <= at < n.end), key=lambda n: n.midi)
        # Skip this entry when not active or active[0].midi >= 55.
        if not active or active[0].midi >= 55:
            continue  # An upper-only chord or passing line is not enough.
        bass = active[0]
        # Use the remainder for root pc.
        root_pc = bass.midi % 12
        # Skip this entry when any((n.midi < 48 and n.midi % 12 != root_pc for n in active)).
        if any(n.midi < 48 and n.midi % 12 != root_pc for n in active):
            continue  # Two low roots sounding, e.g. tail into a change.
        end = at + Fraction(3, 2)
        # Collect the selected entries as group.
        group = [n for n in tones if n.start < end and min(end, n.end) - max(n.start, at) >= Fraction(1, 8)]
        # Deduplicate entries for classes.
        classes = {(n.midi - root_pc) % 12 for n in group}
        # Skip this entry when 7 not in classes or (3 in classes) == (4 in classes).
        if 7 not in classes or (3 in classes) == (4 in classes):
            continue
        # Assemble the set for triad.
        triad = {0, 3 if 3 in classes else 4, 7}
        # Skip this entry when not triad <= classes.
        if not triad <= classes:
            continue
        # Do not promote passing sevenths or competing upper material. The
        # optional seventh needs a clean group and persistent root support.
        quality = "m" if 3 in triad else ""
        # Handle the case where classes == triad | {10} and bass.end >= at + 1.
        if classes == triad | {10} and bass.end >= at + 1:
            quality += "7"
        elif len(classes - triad) > 2 or (1 in classes and 11 in classes):
            continue
        # If the bass is short and not harmonically supported when it sounds,
        # prefer blank rather than naming a broken upper triad over a pedal.
        concurrent = {(n.midi-root_pc) % 12 for n in group
                      if max(n.start, at) < min(n.end, bass.end)}
        # Skip this entry when not triad - {0} & concurrent.
        if not (triad - {0}) & concurrent:
            continue
        return at, bass.spelling, quality
    return None


def suggest(melody_xml, piano_xml):
    """Return sparse chord suggestions or none on missing/ambiguous evidence.

    The caller is responsible for passing sibling parts from the same source;
    matching printed bar/tempo clocks are checked independently here. Slash
    bass is never inferred: evidence for a root is itself the actual low bass.
    """
    # Exit early when melody_xml is None or piano_xml is None.
    if melody_xml is None or piano_xml is None:
        return ()
    try:
        # Use read to compute melody, mt, .
        melody, mt, _ = _read(melody_xml)
        # Use read to compute piano, pt, piano tools.
        piano, pt, piano_tools = _read(piano_xml)
        if (not piano_tools or [m for m, _ in melody] != [m for m, _ in piano]
                or mt.keys() != pt.keys() or any(abs(mt[k] - pt[k]) > Fraction(1, 10**6) for k in mt)):
            return ()
        result = []
        # Process i, , tones from enumerate(piano).
        for i, (_, tones) in enumerate(piano):
            # Use identify to compute found.
            found = _identify(tones)
            # Handle the case where found.
            if found:
                # Collect Suggestion(i, *found) in result.
                result.append(Suggestion(i, *found))
        return tuple(result)
    except (OSError, ET.ParseError, ValueError, AttributeError, TypeError, KeyError, ZeroDivisionError):
        return ()


# Keep bar evidence fields together as one record.
@dataclass(frozen=True)
class BarEvidence:
    measure_index: int
    offset: Fraction
    state: str  # chord, uncertain, no-accompaniment
    chord: Suggestion = None


def _literal_chord(tones, at):
    """Identify a supported vertical chord; don't name a passing low note."""
    # Order the entries for active.
    active=sorted((n for n in tones if n.start<=at and n.end-at>=Fraction(1,4)),key=lambda n:n.midi)
    # Deduplicate entries for pcs.
    pcs={n.midi%12 for n in active}
    # Exit early when len(pcs) not in (3, 4).
    if len(pcs) not in (3,4):
        return
    bass=active[0]
    # Exit early when bass.midi >= 60.
    if bass.midi>=60:
        return
    # Process root pc from pcs.
    for root_pc in pcs:
        # Deduplicate entries for rel.
        rel={(pc-root_pc)%12 for pc in pcs}
        # Process quality, shape from _FORMS.items().
        for quality,shape in _FORMS.items():
            # Skip this entry when rel != shape.
            if rel!=shape:
                continue
            # Use next to compute root.
            root=next(n for n in active if n.midi%12==root_pc)
            inversion=bass.midi%12!=root_pc
            if inversion and (bass.midi>=60 or bass.end-at<Fraction(1,2)
                              or any(n.midi<48 and n.midi%12!=bass.midi%12 for n in active)):
                continue
            if not inversion and any(n.midi<48 and n.midi%12!=root_pc for n in active):
                continue
            yield root.spelling,quality,(bass.spelling if inversion else None)


def analyze(melody_xml, piano_xml):
    """Analyze every matching accompaniment bar, without implying ground truth."""
    # Exit early when melody_xml is None or piano_xml is None.
    if melody_xml is None or piano_xml is None:
        return ()
    try:
        # Use read to compute melody, mt, .
        melody,mt,_=_read(melody_xml)
        # Use read to compute piano, pt, piano tools, pedal.
        piano,pt,piano_tools,pedal=_read(piano_xml,with_pedal=True)
        if (not piano_tools or [m for m,_ in melody]!=[m for m,_ in piano]
                or mt.keys()!=pt.keys() or any(abs(mt[k]-pt[k])>Fraction(1,10**6) for k in mt)):
            return ()
    except (OSError,ET.ParseError,ValueError,AttributeError,TypeError,KeyError,ZeroDivisionError):
        return ()
    result=[]
    previous=None
    # Process i, meta, tones from enumerate(piano).
    for i,(meta,tones) in enumerate(piano):
        length=meta[1]
        local={}
        # Handle the case where no tones.
        if not tones:
            # Collect this entry in result.
            result.append(BarEvidence(i,Fraction(0),'uncertain' if pedal[i] else 'no-accompaniment'))
            previous=None
            continue
        # Handle the case where previous and any((n.continued and n.start == 0 for n in tones)).
        if previous and any(n.continued and n.start==0 for n in tones):
            # Use the remainder for root pc.
            root_pc=(_PC[previous.root[0]]+(1 if previous.root.endswith('#') else -1 if previous.root.endswith('b') else 0))%12
            # Order the entries for sounding.
            sounding=sorted((n for n in tones if n.start==0 and n.end>=Fraction(1,4)),key=lambda n:n.midi)
            # Deduplicate entries for active.
            active={n.midi%12 for n in sounding}
            # Deduplicate entries for held.
            held={n.midi%12 for n in sounding if n.continued}
            # Deduplicate entries for expected.
            expected={(root_pc+k)%12 for k in _FORMS[previous.quality]}
            if held and len(active)>=2 and active<=expected and active&held:
                # A tie can continue a harmony, not establish an inversion if
                # its bass has changed or is no longer present.
                bass=sounding[0]
                slash=previous.bass if bass.continued and bass.spelling==previous.bass else None
                local[Fraction(0)]=(previous.root,previous.quality,slash)
        # Use identify to compute evidence.
        evidence=_identify(tones)
        # Handle the case where evidence.
        if evidence:
            at,root,quality=evidence
            # Setdefault on local.
            local.setdefault(at,(root,quality,None))
        # Process at from sorted({n.start for n in tones if n.start < length}).
        for at in sorted({n.start for n in tones if n.start<length}):
            # Snapshot possible as a list.
            possible=list(_literal_chord(tones,at))
            # Handle the case where len(possible) == 1.
            if len(possible)==1:
                # Setdefault on local.
                local.setdefault(at,possible[0])
        ordered=[]
        # Process at, root, quality, bass from sorted(local.items()).
        for at,(root,quality,bass) in sorted(local.items()):
            # Choose latest based on ordered.
            latest=ordered[-1] if ordered else None
            # Skip this entry when latest and latest[1:] == (root, quality, bass).
            if latest and latest[1:]==(root,quality,bass):
                continue
            if latest and latest[1]==root and latest[3]==bass and _FORMS[quality]<_FORMS[latest[2]]:
                # A seventh releasing alone isn't a new harmonic event.
                continue
            # No sub-half-quarter series of provisional changes.
            if latest and at-latest[0]<Fraction(1,2):
                continue
            # Collect at, root, quality, bass in ordered.
            ordered.append((at,root,quality,bass))
        # Handle the case where no ordered.
        if not ordered:
            # Collect this entry in result.
            result.append(BarEvidence(i,Fraction(0),'uncertain'))
            previous=None
            continue
        # Handle the case where ordered[0][0] > Fraction(1, 2).
        if ordered[0][0]>Fraction(1,2):
            # Collect this entry in result.
            result.append(BarEvidence(i,Fraction(0),'uncertain'))
        # Process at, root, quality, bass from ordered.
        for at,root,quality,bass in ordered:
            # Use suggestion to compute previous.
            previous=Suggestion(i,at,root,quality,bass)
            # Collect this entry in result.
            result.append(BarEvidence(i,at,'chord',previous))
    return tuple(result)
