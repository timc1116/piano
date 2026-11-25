"""Engrave the current editable keyboard notes, including pedal and tied releases."""
from collections import defaultdict
from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import xml.etree.ElementTree as ET

from .local_score import lengths
from .musicxml_io import (DIVISIONS, NotationGridError, _measure_layout,
                          _notation_value, _rest, _score_tree)
from .score_view import render_musicxml
from .time_grid import TimeGrid
from .workspace_score import DraftScore


@lru_cache(maxsize=512)
def _display_duration(ticks):
    try:
        return _notation_value(ticks, "candidate note")
    except NotationGridError:
        return None


def readable_note_spelling(start, end, bar_start, group_ticks):
    """Use fewer glyphs within a metric group, without hiding a stronger beat."""
    original = tuple(lengths(end - start))
    # Existing one-glyph spellings, offbeat crossings, bar ties and pedal
    # boundaries are not simplified here. Never create an expressive slur.
    if len(original) <= 2 or (start-bar_start)//group_ticks != (end-1-bar_start)//group_ticks:
        return original
    duration = end-start
    for length in range(duration-15, 14, -15):
        a, b = _display_duration(length), _display_duration(duration-length)
        if a and b and a[1]<=1 and b[1]<=1:
            return (length, duration-length)
    return original


def notation(piece, path):
    meta = piece['keyboard_draft']
    clock = TimeGrid(meta['grid'], allow_candidate=True)
    hands = {e['note_id']: e['hand']['value'] for e in piece['annotations']['notes']}
    notes = sorted(piece['notes'], key=lambda n: (n['start'], n['pitch']))
    limit = meta.get('excerpt_quarters')
    last_tick = round(limit*DIVISIONS) if limit is not None else None
    # Use the coarsest grid that distinguishes repeated attacks of the same key.
    for factor in (4, 8, 16, 32, 64):
        def tick(seconds):
            beat = clock.seconds_to_beat(seconds)
            if limit is not None and abs(beat-limit) < 1e-9:
                return last_tick
            value = round(beat*factor) * (DIVISIONS//factor)
            return value if last_tick is None else min(value,last_tick)
        def onset(seconds):
            start = tick(seconds)
            return start if last_tick is None else min(start, last_tick-DIVISIONS//factor)

        if (last_tick is None or last_tick >= DIVISIONS//factor) and len({
                (onset(n['start']), n['pitch']) for n in notes}) == len(notes):
            break
    else:
        raise ValueError('同音重奏过密，请核对起音。')
    next_key = {}
    rows = []
    for n in reversed(notes):
        start = onset(n['start'])
        end = max(start+DIVISIONS//factor, tick(n['end']))
        if last_tick is not None:
            end = min(end, last_tick)
        end = min(end, next_key.get(n['pitch'], end))
        next_key[n['pitch']] = start
        rows.append(dict(note=n, start=start, end=end, hand=hands[n['id']],
                         annotation=None, segments=[]))
    pedal_ticks = sorted({tick(e['time']) for e in piece['pedals']})
    last = max([r['end'] for r in rows] + pedal_ticks)
    if last_tick is not None:
        last = last_tick
    layouts = _measure_layout(dict(notes=[dict(end=clock.beat_to_seconds(last/DIVISIONS))]), clock)
    if meta.get('opening_lead_in_bar'):
        for number, layout in enumerate(layouts):
            layout['number'] = str(number)
        layouts[0]['implicit'] = True
    if limit is not None:
        tail = layouts[-1]
        remaining = last-tail['start_tick']
        if remaining < tail['duration']:
            tail.update(duration=remaining, end=limit, implicit=True)
    lanes = {}
    unequal_groups = len(set(meta.get('meter_groups') or []))>1
    # Single-staff parts use the same timed voice writer without a dummy bass lane.
    voice_hands = {1:'right'} if meta.get('treble_only') else {1:'right', 5:'left'}
    if pedal_ticks:
        voice_hands[8] = 'left'
    for row in sorted(rows, key=lambda r: (r['start'], -r['end'], r['note']['pitch'])):
        start, end = row['start'], row['end']
        first = 1 if row['hand'] == 'right' else 5
        voice = next((v for v in range(first, first+4) if v not in lanes or
                      lanes[v][1] <= start or lanes[v] == (start,end)), None)
        if voice is None:
            raise ValueError(f"{row['note']['start']:.2f} 秒处单手超出四个独立声部，请调整音符时值。")
        lanes[voice] = (start,end)
        voice_hands[voice] = row['hand']
        row['voice_id'] = voice
        for i, bar in enumerate(layouts):
            pos = max(start, bar['start_tick'])
            stop = min(end, bar['start_tick'] + bar['duration'])
            if stop <= pos:
                continue
            cuts = [p for p in pedal_ticks if pos < p < stop] if voice == 8 else []
            for boundary in cuts + [stop]:
                group_ticks = 1440 if meta.get('compound_pulse') else DIVISIONS
                spelling = (readable_note_spelling(pos,boundary,bar['start_tick'],group_ticks)
                            if meta.get('simplify_note_spelling') and not unequal_groups else lengths(boundary-pos))
                for length in spelling:
                    row['segments'].append(dict(measure=i,start=pos,end=pos+length))
                    pos += length
    voices = sorted(voice_hands)
    title = meta['label'] + ' · 钢琴双谱表草稿'
    tree = _score_tree(dict(piece,title=title),clock,layouts,rows,voices,voice_hands,
                       {v:v for v in voices},False,rest_lengths=lengths)
    tree.find(".//miscellaneous-field[@name='seconds-authoritative']").text = 'false'
    groups=meta.get('meter_groups')
    denominator=clock.meters[0]['denominator']
    asymmetric=groups and denominator==8 and len(set(groups))>1
    if asymmetric:
        group_text='+'.join(map(str,groups))
        ET.SubElement(tree.find('identification/miscellaneous'),'miscellaneous-field',name='meter-grouping').text=group_text
    for note in tree.findall('.//note[pitch]'):
        velocity = json.loads(note.findtext('notations/other-notation'))['velocity']
        note.set('dynamics', str(round(velocity*100/90,1)))
    for rest in tree.findall('.//note[rest]'):
        if rest.findtext('voice') not in ('1','5'):
            rest.set('print-object','no')
    for i, (bar, layout) in enumerate(zip(tree.findall('part/measure'), layouts)):
        left, size = layout['start_tick'], layout['duration']
        changes = []
        for direction in bar.findall('direction'):
            bar.remove(direction)
            offset = direction.find('offset')
            at = int(offset.text) if offset is not None else 0
            if offset is not None:
                direction.remove(offset)
            if limit is not None and i == 0 and at == 0:
                metronome = direction.find('direction-type/metronome')
                visible_tempo = metronome.find('per-minute')
                if meta.get('compound_pulse'):
                    metronome.insert(1,ET.Element('beat-unit-dot'))
                    visible_tempo.text = format(float(visible_tempo.text)/1.5,'.6g')
                elif groups and denominator in (2,8) and (denominator==2 or not all(k==2 for k in groups)):
                    unit=metronome.find("beat-unit")
                    unit.text='half' if denominator==2 else 'eighth'
                    visible_tempo.text=format(float(visible_tempo.text)*(0.5 if denominator==2 else 2),'.6g')
                else:
                    visible_tempo.text = str(round(float(visible_tempo.text)))
            if i or at:
                kind = direction.find('direction-type')
                kind.remove(kind.find('metronome'))
                ET.SubElement(kind,'words').text = '\u2060'
            changes.append((at,direction))
        if asymmetric and i==0:
            direction=ET.Element('direction',placement='above')
            ET.SubElement(ET.SubElement(direction,'direction-type'),'words').text=group_text
            changes.append((0,direction))
        pedal_points = set()
        for event in piece['pedals']:
            at = tick(event['time'])-left
            if 0 <= at < size or (i == len(layouts)-1 and at == size):
                direction = ET.Element('direction',placement='below')
                ET.SubElement(ET.SubElement(direction,'direction-type'),'pedal',
                              type='start' if event['value'] >= 64 else 'stop',line='yes')
                ET.SubElement(direction,'staff').text='2'
                changes.append((at,direction))
                pedal_points.add(at)
        # MuseScore reads changes most reliably at the current measure cursor.
        events = []
        cursor = 0
        for at, direction in sorted(changes,key=lambda item:item[0]):
            if at > cursor:
                advance = ET.Element('forward')
                ET.SubElement(advance,'duration').text=str(at-cursor)
                events.append(advance)
            events.append(direction)
            cursor = at
        if cursor:
            backup = ET.Element('backup')
            ET.SubElement(backup,'duration').text=str(cursor)
            events.append(backup)
        index = next(j for j,e in enumerate(bar) if e.tag=='note')
        bar[index:index] = events
        if i == 0 and meta.get('opening_lead_in_bar'):
            lead_in = ET.Element('direction', placement='above')
            ET.SubElement(ET.SubElement(lead_in, 'direction-type'), 'words').text = '弱起'
            bar.insert(index, lead_in)
        # Anchor every pedal change to a real lower-staff segment for MuseScore 3.
        cursor = 0
        for note in bar.findall("note[voice='8']"):
            if note.find('chord') is not None:
                continue
            end = cursor + int(note.findtext('duration'))
            cuts = sorted(t for t in pedal_points if cursor < t < end)
            if cuts and note.find('rest') is not None:
                rests = ET.Element('sequence')
                for boundary in cuts + [end]:
                    for length in lengths(boundary-cursor):
                        _rest(rests,length,'left',8)
                        rests[-1].set('print-object','no')
                    cursor = boundary
                index = list(bar).index(note)
                bar[index:index+1] = list(rests)
            cursor = end
        if groups:
            from .score_remeter import _regroup
            _regroup(bar,DIVISIONS,grouping=groups,denominator=denominator,
                     pickup_ticks=layout['duration'] if layout['number']=="0" else 0)
    ET.indent(tree)
    tree.write(path,encoding='utf-8',xml_declaration=True)
    return f"{meta['grid_source']} · 音符按 {factor*4} 分音符排版，手别与时值待试奏"


def render(piece, temp_root, *, prefer_duet=False):
    folder = TemporaryDirectory(prefix='keyboard-score-',dir=temp_root)
    try:
        path = Path(folder.name)/'score.musicxml'
        from . import duet_notation
        from .workspace_score import _render_preview, write_duet_draft
        alignment = None
        prefix = ''
        if prefer_duet:
            try:
                alignment = write_duet_draft(piece,path)
            except duet_notation.GENERATION_ERRORS:
                prefix = duet_notation.FALLBACK
        if alignment is None:
            alignment = prefix + notation(piece,path)
            pages = render_musicxml(path,dpi=150)
        else:
            pages = _render_preview(path,alignment,True)
        xml = path.read_bytes()
        return DraftScore(piece['version_id'],xml,pages,alignment,folder,xml,draft=True)
    except Exception:
        folder.cleanup()
        raise
