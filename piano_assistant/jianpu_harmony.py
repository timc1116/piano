"""Conservative, same-score piano evidence for suggested melody chord labels."""

from dataclasses import dataclass
from fractions import Fraction
from xml.etree import ElementTree as ET


_PC = dict(zip("CDEFGAB", (0, 2, 4, 5, 7, 9, 11)))
_KINDS = {"": "major", "m": "minor", "7": "dominant", "m7": "minor-seventh",
          "maj7": "major-seventh", "dim": "diminished"}
_FORMS = {"": {0,4,7}, "m": {0,3,7}, "7": {0,4,7,10}, "m7": {0,3,7,10},
          "maj7": {0,4,7,11}, "dim": {0,3,6}}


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
            elem = ET.SubElement(node, tag)
            ET.SubElement(elem, tag + "-step").text = name[0]
            if len(name) > 1:
                ET.SubElement(elem, tag + "-alter").text = "1" if name[1] == "#" else "-1"
        harmony = ET.Element("harmony", {"type": "explicit", "placement": "above"})
        spelling(harmony, "root", self.root)
        ET.SubElement(harmony, "kind").text = _KINDS[self.quality]
        if self.bass:
            spelling(harmony, "bass", self.bass)
        ticks = self.offset * divisions
        if ticks.denominator != 1:
            raise ValueError("Chord onset is not representable at score divisions")
        if ticks:
            ET.SubElement(harmony, "offset").text = str(ticks.numerator)
        return harmony


@dataclass(frozen=True)
class _Tone:
    start: Fraction
    end: Fraction
    midi: int
    spelling: str
    continued: bool=False


def _read(path, *, with_pedal=False):
    root = ET.parse(path).getroot()
    for e in root.iter():
        e.tag = e.tag.rsplit("}", 1)[-1]
    if root.tag != "score-partwise":
        raise ValueError("Expected score-partwise")
    part, = root.findall("part")
    declared, = root.findall("part-list/score-part")
    if part.get("id") != declared.get("id"):
        raise ValueError("Part identity mismatch")
    instruments = declared.findall("midi-instrument/midi-program")
    sounds = declared.findall("score-instrument/instrument-sound")
    # Piano codes are one-based MusicXML/GM, not the zero-based MIDI programs.
    piano_tools = (all((s.text or "").startswith("keyboard.piano") for s in sounds)
                   if sounds else bool(instruments) and all(int(p.text) in (1, 2) for p in instruments))
    measures = []
    tempo = {}
    div = None
    meter = None
    elapsed = Fraction(0)
    pedal=False
    pedal_active=[]
    for measure in part.findall("measure"):
        cursor = maximum = Fraction(0)
        chord_start = None
        tones = []
        repeats = []
        has_pedal=pedal
        for event in measure:
            if event.tag == "attributes":
                if event.find("transpose") is not None:
                    raise ValueError("Not a concert-pitch source")
                raw_div = event.findtext("divisions")
                if raw_div is not None:
                    div = int(raw_div)
                    if div <= 0:
                        raise ValueError("Invalid score divisions")
                time = event.find("time")
                if time is not None:
                    meter = (int(time.findtext("beats")), int(time.findtext("beat-type")))
            elif event.tag in ("forward", "backup"):
                duration = Fraction(int(event.findtext("duration")), div)
                if duration <= 0:
                    raise ValueError("Invalid clock movement")
                cursor += duration if event.tag == "forward" else -duration
                if cursor < 0:
                    raise ValueError("Invalid score cursor")
                maximum = max(maximum, cursor)
                chord_start = None
            elif event.tag == "direction" and event.find("sound[@tempo]") is not None:
                offset = Fraction(int(event.findtext("offset", "0")), div)
                bpm = Fraction(event.find("sound[@tempo]").get("tempo"))
                where = elapsed + cursor + offset
                if bpm <= 0 or (where in tempo and abs(tempo[where] - bpm) > Fraction(1, 10**6)):
                    raise ValueError("Conflicting score tempo")
                tempo[where] = bpm
            elif event.tag == "direction":
                for mark in event.findall('direction-type/pedal'):
                    style=mark.get('type')
                    if style in ('start','sostenuto','change','continue','resume'):
                        pedal=has_pedal=True
                    elif style in ('stop','discontinue'):
                        pedal=False
            elif event.tag == "barline":
                repeats.extend((event.get("location"), x.tag, tuple(sorted(x.attrib.items())))
                               for x in event if x.tag in ("repeat", "ending"))
            elif event.tag == "note":
                if event.find("grace") is not None:
                    continue
                duration = Fraction(int(event.findtext("duration")), div)
                if duration <= 0:
                    raise ValueError("Empty note")
                if event.find("chord") is None:
                    chord_start = cursor
                    cursor += duration
                elif chord_start is None:
                    raise ValueError("Invalid chord")
                start = chord_start
                end = start + duration
                maximum = max(maximum, end)
                pitch = event.find("pitch")
                if pitch is None:
                    if event.find("rest") is None:
                        raise ValueError("Unsupported nonpitched event")
                    continue
                step = pitch.findtext("step")
                alter = int(pitch.findtext("alter", "0"))
                if alter not in (-1, 0, 1):
                    raise ValueError("Unsupported piano pitch spelling")
                midi = (int(pitch.findtext("octave")) + 1) * 12 + _PC[step] + alter
                held=any(z.get('type')=='stop' for z in event.findall('tie')+event.findall('notations/tied'))
                tones.append(_Tone(start, end, midi, step + {0: "", 1: "#", -1: "b"}[alter],held))
        if maximum <= 0 or meter is None:
            raise ValueError("Unavailable measure clock")
        measure_id = measure.get("number"), maximum, meter, tuple(repeats)
        measures.append((measure_id, tones))
        pedal_active.append(has_pedal)
        elapsed += maximum
    if not measures:
        raise ValueError("Empty score")
    return (measures, tempo, piano_tools,pedal_active) if with_pedal else (measures, tempo, piano_tools)


def _identify(tones):
    # At most one suggested label per bar. A label may move to another *real
    # piano onset* within the first beat if conflicting bass is fading.
    for at in sorted({n.start for n in tones if n.start < 1}):
        active = sorted((n for n in tones if n.start <= at < n.end), key=lambda n: n.midi)
        if not active or active[0].midi >= 55:
            continue  # An upper-only chord or passing line is not enough.
        bass = active[0]
        root_pc = bass.midi % 12
        if any(n.midi < 48 and n.midi % 12 != root_pc for n in active):
            continue  # Two low roots sounding, e.g. tail into a change.
        end = at + Fraction(3, 2)
        group = [n for n in tones if n.start < end and min(end, n.end) - max(n.start, at) >= Fraction(1, 8)]
        classes = {(n.midi - root_pc) % 12 for n in group}
        if 7 not in classes or (3 in classes) == (4 in classes):
            continue
        triad = {0, 3 if 3 in classes else 4, 7}
        if not triad <= classes:
            continue
        # Do not promote passing sevenths or competing upper material. The
        # optional seventh needs a clean group and persistent root support.
        quality = "m" if 3 in triad else ""
        if classes == triad | {10} and bass.end >= at + 1:
            quality += "7"
        elif len(classes - triad) > 2 or (1 in classes and 11 in classes):
            continue
        # If the bass is short and not harmonically supported when it sounds,
        # prefer blank rather than naming a broken upper triad over a pedal.
        concurrent = {(n.midi-root_pc) % 12 for n in group
                      if max(n.start, at) < min(n.end, bass.end)}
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
    if melody_xml is None or piano_xml is None:
        return ()
    try:
        melody, mt, _ = _read(melody_xml)
        piano, pt, piano_tools = _read(piano_xml)
        if (not piano_tools or [m for m, _ in melody] != [m for m, _ in piano]
                or mt.keys() != pt.keys() or any(abs(mt[k] - pt[k]) > Fraction(1, 10**6) for k in mt)):
            return ()
        result = []
        for i, (_, tones) in enumerate(piano):
            found = _identify(tones)
            if found:
                result.append(Suggestion(i, *found))
        return tuple(result)
    except (OSError, ET.ParseError, ValueError, AttributeError, TypeError, KeyError, ZeroDivisionError):
        return ()


@dataclass(frozen=True)
class BarEvidence:
    measure_index: int
    offset: Fraction
    state: str  # chord, uncertain, no-accompaniment
    chord: Suggestion = None


def _literal_chord(tones, at):
    """Identify a supported vertical chord; don't name a passing low note."""
    active=sorted((n for n in tones if n.start<=at and n.end-at>=Fraction(1,4)),key=lambda n:n.midi)
    pcs={n.midi%12 for n in active}
    if len(pcs) not in (3,4):
        return
    bass=active[0]
    if bass.midi>=60:
        return
    for root_pc in pcs:
        rel={(pc-root_pc)%12 for pc in pcs}
        for quality,shape in _FORMS.items():
            if rel!=shape:
                continue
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
    if melody_xml is None or piano_xml is None:
        return ()
    try:
        melody,mt,_=_read(melody_xml)
        piano,pt,piano_tools,pedal=_read(piano_xml,with_pedal=True)
        if (not piano_tools or [m for m,_ in melody]!=[m for m,_ in piano]
                or mt.keys()!=pt.keys() or any(abs(mt[k]-pt[k])>Fraction(1,10**6) for k in mt)):
            return ()
    except (OSError,ET.ParseError,ValueError,AttributeError,TypeError,KeyError,ZeroDivisionError):
        return ()
    result=[]
    previous=None
    for i,(meta,tones) in enumerate(piano):
        length=meta[1]
        local={}
        if not tones:
            result.append(BarEvidence(i,Fraction(0),'uncertain' if pedal[i] else 'no-accompaniment'))
            previous=None
            continue
        if previous and any(n.continued and n.start==0 for n in tones):
            root_pc=(_PC[previous.root[0]]+(1 if previous.root.endswith('#') else -1 if previous.root.endswith('b') else 0))%12
            sounding=sorted((n for n in tones if n.start==0 and n.end>=Fraction(1,4)),key=lambda n:n.midi)
            active={n.midi%12 for n in sounding}
            held={n.midi%12 for n in sounding if n.continued}
            expected={(root_pc+k)%12 for k in _FORMS[previous.quality]}
            if held and len(active)>=2 and active<=expected and active&held:
                # A tie can continue a harmony, not establish an inversion if
                # its bass has changed or is no longer present.
                bass=sounding[0]
                slash=previous.bass if bass.continued and bass.spelling==previous.bass else None
                local[Fraction(0)]=(previous.root,previous.quality,slash)
        evidence=_identify(tones)
        if evidence:
            at,root,quality=evidence
            local.setdefault(at,(root,quality,None))
        for at in sorted({n.start for n in tones if n.start<length}):
            possible=list(_literal_chord(tones,at))
            if len(possible)==1:
                local.setdefault(at,possible[0])
        ordered=[]
        for at,(root,quality,bass) in sorted(local.items()):
            latest=ordered[-1] if ordered else None
            if latest and latest[1:]==(root,quality,bass):
                continue
            if latest and latest[1]==root and latest[3]==bass and _FORMS[quality]<_FORMS[latest[2]]:
                # A seventh releasing alone isn't a new harmonic event.
                continue
            # No sub-half-quarter series of provisional changes.
            if latest and at-latest[0]<Fraction(1,2):
                continue
            ordered.append((at,root,quality,bass))
        if not ordered:
            result.append(BarEvidence(i,Fraction(0),'uncertain'))
            previous=None
            continue
        if ordered[0][0]>Fraction(1,2):
            result.append(BarEvidence(i,Fraction(0),'uncertain'))
        for at,root,quality,bass in ordered:
            previous=Suggestion(i,at,root,quality,bass)
            result.append(BarEvidence(i,at,'chord',previous))
    return tuple(result)
