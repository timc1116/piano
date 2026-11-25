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
    notes = []
    for node in measure:
        if node.tag not in ('note', 'forward', 'backup'):
            continue
        chord = node.find('chord') is not None
        grace = node.find('grace') is not None
        duration = int(node.findtext('duration', '0'))
        if not grace and duration <= 0:
            raise ValueError('Invalid score duration')
        if node.tag == 'backup':
            cursor -= duration
            if cursor < 0:
                raise ValueError('Invalid score cursor')
        elif node.tag == 'forward':
            cursor += duration
        else:
            notes.append((node, previous if chord else cursor, duration, chord, grace))
            if not chord:
                previous, cursor = cursor, cursor + duration
    return notes


def _beam(node, level, text):
    b = ET.Element('beam', {'number': str(level)})
    b.text = text
    slot = next((i for i, child in enumerate(node) if child.tag in _INSERT_BEFORE), len(node))
    node.insert(slot, b)


def _regroup(measure, divisions, meter=None, *, grouping=None, denominator=None, pickup_ticks=0):
    group_ticks = Fraction(divisions) * (Fraction(3, 2) if meter == 6 else 1)
    bounds=[Fraction(0)]
    if grouping:
        for beat in grouping:
            bounds.append(bounds[-1]+Fraction(4*divisions*beat,denominator))
    offset=bounds[-1]-pickup_ticks if grouping and pickup_ticks else 0
    def group_number(start):
        return bisect_right(bounds,start+offset)-1 if grouping else start//group_ticks
    def end_of(group):
        return bounds[group+1]-offset if grouping and group+1<len(bounds) else (group+1)*group_ticks
    lanes = {}
    for note, onset, duration, chord, grace in _placed(measure):
        lane = (note.findtext('staff', '1'), note.findtext('voice', '1'))
        lanes.setdefault(lane, []).append((note, onset, duration, chord, grace))
    for stream in lanes.values():
        # Preserve existing beams if they cover notational forms this helper
        # does not understand. Never edit those indirectly through siblings.
        def level(item):
            note, onset, duration, chord, grace = item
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
            if len(run) >= 2:
                for i, (node, _, _, n) in enumerate(run):
                    _beam(node, 1, 'begin' if i == 0 else 'end' if i == len(run)-1 else 'continue')
                    if n == 2:
                        before = i > 0 and run[i-1][3] == 2
                        after = i+1 < len(run) and run[i+1][3] == 2
                        _beam(node, 2, 'continue' if before and after else 'end' if before
                              else 'begin' if after else 'backward hook' if i else 'forward hook')
            run.clear()
        for item in stream:
            node, start, duration, chord, grace = item
            n = level(item)
            if n:
                for old in node.findall('beam'):
                    node.remove(old)
            group = group_number(start)
            if not n or start + duration > end_of(group):
                flush()
                continue
            if run and (run[-1][1] + run[-1][2] != start or group_number(run[-1][1]) != group):
                flush()
            run.append((node, start, duration, n))
        flush()


def _metronomes(root, old_meter, meter):
    for direction in root.findall('.//direction'):
        for mark in direction.findall('direction-type/metronome'):
            unit, rate = mark.find('beat-unit'), mark.find('per-minute')
            dots = mark.findall('beat-unit-dot')
            if unit is None or unit.text != 'quarter' or rate is None or len(dots) != (old_meter == 6):
                continue
            try:
                sound = direction.find('sound')
                value = Decimal(sound.get('tempo') if sound is not None and sound.get('tempo') else rate.text)
                with localcontext() as ctx:
                    ctx.prec = 16
                    if sound is None or not sound.get('tempo'):
                        value *= Decimal('1.5') if old_meter == 6 else 1
                    value /= Decimal('1.5') if meter == 6 else 1
                    if not value.is_finite() or value <= 0:
                        continue
                    rate.text = format(value.quantize(Decimal('.01')).normalize(), 'f')
            except (InvalidOperation, TypeError, ValueError):
                continue
            for dot in dots:
                mark.remove(dot)
            if meter == 6:
                mark.insert(list(mark).index(unit) + 1, ET.Element('beat-unit-dot'))


def remeter(source, meter):
    """Build independent MusicXML with 3/4 or 6/8 grouping, retaining timing."""
    if type(meter) is not int or meter not in METERS:
        raise ValueError('Unsupported target meter')
    data = source if isinstance(source, bytes) else Path(source).read_bytes()
    if len(data) > 32_000_000:
        raise ValueError('Score is too large')
    try:
        root = ET.fromstring(data)
    except ET.ParseError as error:
        raise ValueError('Invalid MusicXML') from error
    parts = root.findall('part')
    if root.tag != 'score-partwise' or not parts:
        raise ValueError('A partwise MusicXML score is required')
    signs, plans = [], []
    for part in parts:
        divisions = 0
        measures = part.findall('measure')
        if not measures or not measures[0].findall('attributes/time'):
            raise ValueError('Missing initial meter')
        for measure in measures:
            attrs = measure.findall('attributes')
            if len(attrs) > 1:
                raise ValueError('Mixed in-measure attributes')
            divisions = int(measure.findtext('attributes/divisions', str(divisions)))
            if divisions <= 0:
                raise ValueError('Missing score divisions')
            for time in measure.findall('attributes/time'):
                pair = (int(time.findtext('beats', '0')), int(time.findtext('beat-type', '0')))
                if (time.get('number') is not None or tuple(x.tag for x in time) != ('beats', 'beat-type')
                        or pair not in METERS.values()):
                    raise ValueError('Unsupported source meter')
                signs.append((time, pair))
            plans.append((measure, divisions))
    previous = {pair for _, pair in signs}
    if len(previous) != 1:
        raise ValueError('Mixed score meters')
    old_pair, = previous
    if old_pair == METERS[meter]:
        return data
    for time, _ in signs:
        time.find('beats').text, time.find('beat-type').text = map(str, METERS[meter])
        if time.get('symbol') not in (None, 'normal'):
            del time.attrib['symbol']
    for measure, divisions in plans:
        _regroup(measure, divisions, meter)
    _metronomes(root, old_pair[0], meter)
    return ET.tostring(root, encoding='utf-8', xml_declaration=True)
