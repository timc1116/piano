"""Regroup a written score without changing the quarter-note timeline."""
from decimal import Decimal, InvalidOperation, localcontext
from bisect import bisect_right
from fractions import Fraction
from pathlib import Path
from xml.etree import ElementTree as ET

METERS = {3: (3, 4), 6: (6, 8)}
_INSERT_BEFORE = {'notations', 'lyric', 'play', 'listen'}


def _placed(measure):
    cursor = previous = 0
    # Start an empty list for notes.
    notes = []
    # Process node from measure.
    for node in measure:
        # Skip this entry when node.tag not in ('note', 'forward', 'backup').
        if node.tag not in ('note', 'forward', 'backup'):
            continue
        chord = node.find('chord') is not None
        grace = node.find('grace') is not None
        # Normalize duration to an integer.
        duration = int(node.findtext('duration', '0'))
        # Reject this input when not grace and duration <= 0.
        if not grace and duration <= 0:
            raise ValueError('Invalid score duration')
        # Handle the case where node.tag == 'backup'.
        if node.tag == 'backup':
            cursor -= duration
            # Reject this input when cursor < 0.
            if cursor < 0:
                raise ValueError('Invalid score cursor')
        elif node.tag == 'forward':
            cursor += duration
        else:
            # Collect this entry in notes.
            notes.append((node, previous if chord else cursor, duration, chord, grace))
            # Handle the case where no chord.
            if not chord:
                previous, cursor = cursor, cursor + duration
    return notes


def _beam(node, level, text):
    # Use element on et to compute b.
    b = ET.Element('beam', {'number': str(level)})
    b.text = text
    # Use next to compute slot.
    slot = next((i for i, child in enumerate(node) if child.tag in _INSERT_BEFORE), len(node))
    # Insert on node.
    node.insert(slot, b)


def _regroup(measure, divisions, meter=None, *, grouping=None, denominator=None, pickup_ticks=0):
    # Scale the value for group ticks.
    group_ticks = Fraction(divisions) * (Fraction(3, 2) if meter == 6 else 1)
    bounds=[Fraction(0)]
    # Handle the case where grouping.
    if grouping:
        # Process beat from grouping.
        for beat in grouping:
            # Collect this entry in bounds.
            bounds.append(bounds[-1]+Fraction(4*divisions*beat,denominator))
    # Choose offset based on grouping and pickup_ticks.
    offset=bounds[-1]-pickup_ticks if grouping and pickup_ticks else 0
    # Group number.
    def group_number(start):
        return bisect_right(bounds,start+offset)-1 if grouping else start//group_ticks
    def end_of(group):
        return bounds[group+1]-offset if grouping and group+1<len(bounds) else (group+1)*group_ticks
    lanes = {}
    # Process note, onset, duration, chord, grace from _placed(measure).
    for note, onset, duration, chord, grace in _placed(measure):
        lane = (note.findtext('staff', '1'), note.findtext('voice', '1'))
        # Collect note, onset, duration, chord, grace in lanes.setdefault(lane, []).
        lanes.setdefault(lane, []).append((note, onset, duration, chord, grace))
    # Process stream from lanes.values().
    for stream in lanes.values():
        # Preserve existing beams if they cover notational forms this helper
        # does not understand. Never edit those indirectly through siblings.
        def level(item):
            note, onset, duration, chord, grace = item
            # Look up note.findtext('type') on {'eighth': 1, '16th': 2} for n.
            n = {'eighth': 1, '16th': 2}.get(note.findtext('type'), 0)
            if (not n or chord or grace or note.find('pitch') is None
                    or note.find('dot') is not None or note.find('time-modification') is not None
                    or duration * (2 ** n) != divisions):
                return 0
            return n
        if any(x[0].find('beam') is not None and not level(x) for x in stream):
            continue
        run = []
        def flush():
            # Handle the case where len(run) >= 2.
            if len(run) >= 2:
                # Process i, node, , , n from enumerate(run).
                for i, (node, _, _, n) in enumerate(run):
                    # Beam.
                    _beam(node, 1, 'begin' if i == 0 else 'end' if i == len(run)-1 else 'continue')
                    # Handle the case where n == 2.
                    if n == 2:
                        before = i > 0 and run[i-1][3] == 2
                        after = i+1 < len(run) and run[i+1][3] == 2
                        # Beam.
                        _beam(node, 2, 'continue' if before and after else 'end' if before
                              else 'begin' if after else 'backward hook' if i else 'forward hook')
            # Clear on run.
            run.clear()
        # Process item from stream.
        for item in stream:
            node, start, duration, chord, grace = item
            # Use level to compute n.
            n = level(item)
            # Handle the case where n.
            if n:
                # Process old from node.findall('beam').
                for old in node.findall('beam'):
                    # Remove on node.
                    node.remove(old)
            # Prepare group for this step.
            group = group_number(start)
            # Handle the case where not n or start + duration > end_of(group).
            if not n or start + duration > end_of(group):
                # Flush.
                flush()
                continue
            if run and (run[-1][1] + run[-1][2] != start or group_number(run[-1][1]) != group):
                # Flush.
                flush()
            # Collect node, start, duration, n in run.
            run.append((node, start, duration, n))
        # Flush.
        flush()


def _metronomes(root, old_meter, meter):
    # Process direction from root.findall('.//direction').
    for direction in root.findall('.//direction'):
        # Process mark from direction.findall('direction-type/metronome').
        for mark in direction.findall('direction-type/metronome'):
            unit, rate = mark.find('beat-unit'), mark.find('per-minute')
            # Look up 'beat-unit-dot' on mark for dots.
            dots = mark.findall('beat-unit-dot')
            if unit is None or unit.text != 'quarter' or rate is None or len(dots) != (old_meter == 6):
                continue
            try:
                # Look up 'sound' on direction for sound.
                sound = direction.find('sound')
                # Use decimal to compute value.
                value = Decimal(sound.get('tempo') if sound is not None and sound.get('tempo') else rate.text)
                # Keep localcontext scoped to this block.
                with localcontext() as ctx:
                    ctx.prec = 16
                    # Handle the case where sound is None or not sound.get('tempo').
                    if sound is None or not sound.get('tempo'):
                        # Adjust value for this step.
                        value *= Decimal('1.5') if old_meter == 6 else 1
                    # Adjust value for this step.
                    value /= Decimal('1.5') if meter == 6 else 1
                    # Skip this entry when not value.is_finite() or value <= 0.
                    if not value.is_finite() or value <= 0:
                        continue
                    # Use format to compute text.
                    rate.text = format(value.quantize(Decimal('.01')).normalize(), 'f')
            except (InvalidOperation, TypeError, ValueError):
                continue
            # Process dot from dots.
            for dot in dots:
                # Remove on mark.
                mark.remove(dot)
            # Handle the case where meter == 6.
            if meter == 6:
                # Insert on mark.
                mark.insert(list(mark).index(unit) + 1, ET.Element('beat-unit-dot'))


def remeter(source, meter):
    """Build independent MusicXML with 3/4 or 6/8 grouping, retaining timing."""
    # Reject this input when type(meter) is not int or meter not in METERS.
    if type(meter) is not int or meter not in METERS:
        raise ValueError('Unsupported target meter')
    # Choose data based on isinstance(source, bytes).
    data = source if isinstance(source, bytes) else Path(source).read_bytes()
    # Reject this input when len(data) > 32000000.
    if len(data) > 32_000_000:
        raise ValueError('Score is too large')
    try:
        # Use fromstring on et to compute root.
        root = ET.fromstring(data)
    except ET.ParseError as error:
        raise ValueError('Invalid MusicXML') from error
    # Look up 'part' on root for parts.
    parts = root.findall('part')
    # Reject this input when root.tag != 'score-partwise' or not parts.
    if root.tag != 'score-partwise' or not parts:
        raise ValueError('A partwise MusicXML score is required')
    # Assemble the tuple for signs, plans.
    signs, plans = [], []
    # Process part from parts.
    for part in parts:
        divisions = 0
        # Look up 'measure' on part for measures.
        measures = part.findall('measure')
        # Reject this input when not measures or not measures[0].findall('attributes/time').
        if not measures or not measures[0].findall('attributes/time'):
            raise ValueError('Missing initial meter')
        # Process measure from measures.
        for measure in measures:
            # Look up 'attributes' on measure for attrs.
            attrs = measure.findall('attributes')
            # Reject this input when len(attrs) > 1.
            if len(attrs) > 1:
                raise ValueError('Mixed in-measure attributes')
            # Normalize divisions to an integer.
            divisions = int(measure.findtext('attributes/divisions', str(divisions)))
            # Reject this input when divisions <= 0.
            if divisions <= 0:
                raise ValueError('Missing score divisions')
            # Process time from measure.findall('attributes/time').
            for time in measure.findall('attributes/time'):
                pair = (int(time.findtext('beats', '0')), int(time.findtext('beat-type', '0')))
                if (time.get('number') is not None or tuple(x.tag for x in time) != ('beats', 'beat-type')
                        or pair not in METERS.values()):
                    raise ValueError('Unsupported source meter')
                # Collect time, pair in signs.
                signs.append((time, pair))
            # Collect measure, divisions in plans.
            plans.append((measure, divisions))
    # Deduplicate entries for previous.
    previous = {pair for _, pair in signs}
    # Reject this input when len(previous) != 1.
    if len(previous) != 1:
        raise ValueError('Mixed score meters')
    old_pair, = previous
    # Exit early when old_pair == METERS[meter].
    if old_pair == METERS[meter]:
        return data
    # Process time,  from signs.
    for time, _ in signs:
        # Use map to compute text, text.
        time.find('beats').text, time.find('beat-type').text = map(str, METERS[meter])
        # Handle the case where time.get('symbol') not in (None, 'normal').
        if time.get('symbol') not in (None, 'normal'):
            del time.attrib['symbol']
    # Process measure, divisions from plans.
    for measure, divisions in plans:
        # Regroup.
        _regroup(measure, divisions, meter)
    # Metronomes.
    _metronomes(root, old_pair[0], meter)
    return ET.tostring(root, encoding='utf-8', xml_declaration=True)
