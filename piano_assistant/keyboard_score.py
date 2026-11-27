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
    # Snapshot original as a tuple.
    original = tuple(lengths(end - start))
    # Existing one-glyph spellings, offbeat crossings, bar ties and pedal
    # boundaries are not simplified here. Never create an expressive slur.
    if len(original) <= 2 or (start-bar_start)//group_ticks != (end-1-bar_start)//group_ticks:
        return original
    # Subtract to find duration.
    duration = end-start
    # Process length from range(duration - 15, 14, -15).
    for length in range(duration-15, 14, -15):
        a, b = _display_duration(length), _display_duration(duration-length)
        # Exit early when a and b and (a[1] <= 1) and (b[1] <= 1).
        if a and b and a[1]<=1 and b[1]<=1:
            return (length, duration-length)
    return original


def notation(piece, path):
    meta = piece['keyboard_draft']
    # Use time grid to compute clock.
    clock = TimeGrid(meta['grid'], allow_candidate=True)
    # Index the selected entries as hands.
    hands = {e['note_id']: e['hand']['value'] for e in piece['annotations']['notes']}
    # Order the entries for notes.
    notes = sorted(piece['notes'], key=lambda n: (n['start'], n['pitch']))
    # Look up 'excerpt_quarters' on meta for limit.
    limit = meta.get('excerpt_quarters')
    # Choose last tick based on limit is not None.
    last_tick = round(limit*DIVISIONS) if limit is not None else None
    # Use the coarsest grid that distinguishes repeated attacks of the same key.
    for factor in (4, 8, 16, 32, 64):
        def tick(seconds):
            # Use seconds to beat on clock to compute beat.
            beat = clock.seconds_to_beat(seconds)
            # Exit early when limit is not None and abs(beat - limit) < 1e-09.
            if limit is not None and abs(beat-limit) < 1e-9:
                return last_tick
            # Scale the value for value.
            value = round(beat*factor) * (DIVISIONS//factor)
            return value if last_tick is None else min(value,last_tick)
        def onset(seconds):
            # Use tick to compute start.
            start = tick(seconds)
            return start if last_tick is None else min(start, last_tick-DIVISIONS//factor)

        if (last_tick is None or last_tick >= DIVISIONS//factor) and len({
                (onset(n['start']), n['pitch']) for n in notes}) == len(notes):
            break
    else:
        raise ValueError('同音重奏过密，请核对起音。')
    next_key = {}
    rows = []
    # Process n from reversed(notes).
    for n in reversed(notes):
        # Use onset to compute start.
        start = onset(n['start'])
        # Take the largest value for end.
        end = max(start+DIVISIONS//factor, tick(n['end']))
        # Use the available last tick.
        if last_tick is not None:
            # Take the smallest value for end.
            end = min(end, last_tick)
        # Take the smallest value for end.
        end = min(end, next_key.get(n['pitch'], end))
        next_key[n['pitch']] = start
        # Collect this entry in rows.
        rows.append(dict(note=n, start=start, end=end, hand=hands[n['id']],
                         annotation=None, segments=[]))
    # Order the entries for pedal ticks.
    pedal_ticks = sorted({tick(e['time']) for e in piece['pedals']})
    # Take the largest value for last.
    last = max([r['end'] for r in rows] + pedal_ticks)
    # Use the available last tick.
    if last_tick is not None:
        last = last_tick
    # Use measure layout to compute layouts.
    layouts = _measure_layout(dict(notes=[dict(end=clock.beat_to_seconds(last/DIVISIONS))]), clock)
    # Handle the case where meta.get('opening_lead_in_bar').
    if meta.get('opening_lead_in_bar'):
        # Process number, layout from enumerate(layouts).
        for number, layout in enumerate(layouts):
            # Normalize layout['number'] to text.
            layout['number'] = str(number)
        layouts[0]['implicit'] = True
    # Use the available limit.
    if limit is not None:
        tail = layouts[-1]
        # Subtract to find remaining.
        remaining = last-tail['start_tick']
        # Handle the case where remaining < tail['duration'].
        if remaining < tail['duration']:
            # Merge these entries into tail.
            tail.update(duration=remaining, end=limit, implicit=True)
    lanes = {}
    unequal_groups = len(set(meta.get('meter_groups') or []))>1
    # Single-staff parts use the same timed voice writer without a dummy bass lane.
    voice_hands = {1:'right'} if meta.get('treble_only') else {1:'right', 5:'left'}
    # Handle the case where pedal_ticks.
    if pedal_ticks:
        voice_hands[8] = 'left'
    # Process each row.
    for row in sorted(rows, key=lambda r: (r['start'], -r['end'], r['note']['pitch'])):
        start, end = row['start'], row['end']
        # Choose first based on row['hand'] == 'right'.
        first = 1 if row['hand'] == 'right' else 5
        # Use next to compute voice.
        voice = next((v for v in range(first, first+4) if v not in lanes or
                      lanes[v][1] <= start or lanes[v] == (start,end)), None)
        # Handle a missing voice.
        if voice is None:
            raise ValueError(f"{row['note']['start']:.2f} 秒处单手超出四个独立声部，请调整音符时值。")
        lanes[voice] = (start,end)
        voice_hands[voice] = row['hand']
        row['voice_id'] = voice
        # Process i, bar from enumerate(layouts).
        for i, bar in enumerate(layouts):
            # Take the largest value for pos.
            pos = max(start, bar['start_tick'])
            # Take the smallest value for stop.
            stop = min(end, bar['start_tick'] + bar['duration'])
            # Skip this entry when stop <= pos.
            if stop <= pos:
                continue
            # Choose cuts based on voice == 8.
            cuts = [p for p in pedal_ticks if pos < p < stop] if voice == 8 else []
            # Process boundary from cuts + [stop].
            for boundary in cuts + [stop]:
                # Choose group ticks based on meta.get('compound_pulse').
                group_ticks = 1440 if meta.get('compound_pulse') else DIVISIONS
                spelling = (readable_note_spelling(pos,boundary,bar['start_tick'],group_ticks)
                            if meta.get('simplify_note_spelling') and not unequal_groups else lengths(boundary-pos))
                # Process length from spelling.
                for length in spelling:
                    # Collect this entry in row['segments'].
                    row['segments'].append(dict(measure=i,start=pos,end=pos+length))
                    pos += length
    # Order the entries for voices.
    voices = sorted(voice_hands)
    # Combine the values for title.
    title = meta['label'] + ' · 钢琴双谱表草稿'
    # Use score tree to compute tree.
    tree = _score_tree(dict(piece,title=title),clock,layouts,rows,voices,voice_hands,
                       {v:v for v in voices},False,rest_lengths=lengths)
    tree.find(".//miscellaneous-field[@name='seconds-authoritative']").text = 'false'
    # Look up 'meter_groups' on meta for groups.
    groups=meta.get('meter_groups')
    denominator=clock.meters[0]['denominator']
    asymmetric=groups and denominator==8 and len(set(groups))>1
    # Handle the case where asymmetric.
    if asymmetric:
        # Use join on '+' to compute group text.
        group_text='+'.join(map(str,groups))
        ET.SubElement(tree.find('identification/miscellaneous'),'miscellaneous-field',name='meter-grouping').text=group_text
    # Process note from tree.findall('.//note[pitch]').
    for note in tree.findall('.//note[pitch]'):
        velocity = json.loads(note.findtext('notations/other-notation'))['velocity']
        # Set on note.
        note.set('dynamics', str(round(velocity*100/90,1)))
    # Process rest from tree.findall('.//note[rest]').
    for rest in tree.findall('.//note[rest]'):
        # Handle the case where rest.findtext('voice') not in ('1', '5').
        if rest.findtext('voice') not in ('1','5'):
            # Set on rest.
            rest.set('print-object','no')
    # Process i, bar, layout from enumerate(zip(tree.findall('part/measure'), layouts)).
    for i, (bar, layout) in enumerate(zip(tree.findall('part/measure'), layouts)):
        # Assemble the tuple for left, size.
        left, size = layout['start_tick'], layout['duration']
        changes = []
        # Process direction from bar.findall('direction').
        for direction in bar.findall('direction'):
            # Remove on bar.
            bar.remove(direction)
            # Look up 'offset' on direction for offset.
            offset = direction.find('offset')
            # Choose at based on offset is not None.
            at = int(offset.text) if offset is not None else 0
            # Use the available offset.
            if offset is not None:
                # Remove on direction.
                direction.remove(offset)
            # Handle the case where limit is not None and i == 0 and (at == 0).
            if limit is not None and i == 0 and at == 0:
                # Look up 'direction-type/metronome' on direction for metronome.
                metronome = direction.find('direction-type/metronome')
                # Look up 'per-minute' on metronome for visible tempo.
                visible_tempo = metronome.find('per-minute')
                # Handle the case where meta.get('compound_pulse').
                if meta.get('compound_pulse'):
                    # Insert on metronome.
                    metronome.insert(1,ET.Element('beat-unit-dot'))
                    # Use format to compute text.
                    visible_tempo.text = format(float(visible_tempo.text)/1.5,'.6g')
                elif groups and denominator in (2,8) and (denominator==2 or not all(k==2 for k in groups)):
                    # Look up 'beat-unit' on metronome for unit.
                    unit=metronome.find("beat-unit")
                    # Choose text based on denominator == 2.
                    unit.text='half' if denominator==2 else 'eighth'
                    # Use format to compute text.
                    visible_tempo.text=format(float(visible_tempo.text)*(0.5 if denominator==2 else 2),'.6g')
                else:
                    # Normalize text to text.
                    visible_tempo.text = str(round(float(visible_tempo.text)))
            # Handle the case where i or at.
            if i or at:
                # Look up 'direction-type' on direction for kind.
                kind = direction.find('direction-type')
                # Remove on kind.
                kind.remove(kind.find('metronome'))
                ET.SubElement(kind,'words').text = '\u2060'
            # Collect at, direction in changes.
            changes.append((at,direction))
        # Handle the case where asymmetric and i == 0.
        if asymmetric and i==0:
            # Use element on et to compute direction.
            direction=ET.Element('direction',placement='above')
            ET.SubElement(ET.SubElement(direction,'direction-type'),'words').text=group_text
            # Collect 0, direction in changes.
            changes.append((0,direction))
        # Snapshot pedal points as a set.
        pedal_points = set()
        # Process event from piece['pedals'].
        for event in piece['pedals']:
            # Subtract to find at.
            at = tick(event['time'])-left
            # Handle the case where 0 <= at < size or (i == len(layouts) - 1 and at == size).
            if 0 <= at < size or (i == len(layouts)-1 and at == size):
                # Use element on et to compute direction.
                direction = ET.Element('direction',placement='below')
                # Sub element on et.
                ET.SubElement(ET.SubElement(direction,'direction-type'),'pedal',
                              type='start' if event['value'] >= 64 else 'stop',line='yes')
                ET.SubElement(direction,'staff').text='2'
                # Collect at, direction in changes.
                changes.append((at,direction))
                # Collect at in pedal points.
                pedal_points.add(at)
        # MuseScore reads changes most reliably at the current measure cursor.
        events = []
        cursor = 0
        # Process at, direction from sorted(changes, key=lambda item: item[0]).
        for at, direction in sorted(changes,key=lambda item:item[0]):
            # Handle the case where at > cursor.
            if at > cursor:
                # Use element on et to compute advance.
                advance = ET.Element('forward')
                # Normalize text to text.
                ET.SubElement(advance,'duration').text=str(at-cursor)
                # Collect advance in events.
                events.append(advance)
            # Collect direction in events.
            events.append(direction)
            cursor = at
        # Handle the case where cursor.
        if cursor:
            # Use element on et to compute backup.
            backup = ET.Element('backup')
            # Normalize text to text.
            ET.SubElement(backup,'duration').text=str(cursor)
            # Collect backup in events.
            events.append(backup)
        # Use next to compute index.
        index = next(j for j,e in enumerate(bar) if e.tag=='note')
        bar[index:index] = events
        # Handle the case where i == 0 and meta.get('opening_lead_in_bar').
        if i == 0 and meta.get('opening_lead_in_bar'):
            # Use element on et to compute lead in.
            lead_in = ET.Element('direction', placement='above')
            ET.SubElement(ET.SubElement(lead_in, 'direction-type'), 'words').text = '弱起'
            # Insert on bar.
            bar.insert(index, lead_in)
        # Anchor every pedal change to a real lower-staff segment for MuseScore 3.
        cursor = 0
        # Process note from bar.findall("note[voice='8']").
        for note in bar.findall("note[voice='8']"):
            # Use the available note.find('chord').
            if note.find('chord') is not None:
                continue
            # Combine the values for end.
            end = cursor + int(note.findtext('duration'))
            # Order the entries for cuts.
            cuts = sorted(t for t in pedal_points if cursor < t < end)
            # Handle the case where cuts and note.find('rest') is not None.
            if cuts and note.find('rest') is not None:
                # Use element on et to compute rests.
                rests = ET.Element('sequence')
                # Process boundary from cuts + [end].
                for boundary in cuts + [end]:
                    # Process length from lengths(boundary - cursor).
                    for length in lengths(boundary-cursor):
                        # Rest.
                        _rest(rests,length,'left',8)
                        # Set on rests[-1].
                        rests[-1].set('print-object','no')
                    cursor = boundary
                # Prepare index for this step.
                index = list(bar).index(note)
                # Snapshot bar[index:index + 1] as a list.
                bar[index:index+1] = list(rests)
            cursor = end
        # Handle the case where groups.
        if groups:
            from .score_remeter import _regroup
            # Regroup.
            _regroup(bar,DIVISIONS,grouping=groups,denominator=denominator,
                     pickup_ticks=layout['duration'] if layout['number']=="0" else 0)
    # Indent on et.
    ET.indent(tree)
    # Write on tree.
    tree.write(path,encoding='utf-8',xml_declaration=True)
    return f"{meta['grid_source']} · 音符按 {factor*4} 分音符排版，手别与时值待试奏"


# Render.
def render(piece, temp_root, *, prefer_duet=False):
    # Use temporary directory to compute folder.
    folder = TemporaryDirectory(prefix='keyboard-score-',dir=temp_root)
    try:
        # Divide to calculate path.
        path = Path(folder.name)/'score.musicxml'
        from . import duet_notation
        from .workspace_score import _render_preview, write_duet_draft
        alignment = None
        prefix = ''
        # Handle the case where prefer_duet.
        if prefer_duet:
            try:
                # Use write duet draft to compute alignment.
                alignment = write_duet_draft(piece,path)
            except duet_notation.GENERATION_ERRORS as exc:
                from .windows_data import portable
                if portable():
                    raise RuntimeError(f'DuET score generation failed: {exc}') from exc
                prefix = duet_notation.FALLBACK
        # Handle a missing alignment.
        if alignment is None:
            # Combine the values for alignment.
            alignment = prefix + notation(piece,path)
            # Use render musicxml to compute pages.
            pages = render_musicxml(path,dpi=150)
        else:
            # Use render preview to compute pages.
            pages = _render_preview(path,alignment,True)
        # Use read bytes on path to compute xml.
        xml = path.read_bytes()
        return DraftScore(piece['version_id'],xml,pages,alignment,folder,xml,draft=True)
    except Exception:
        # Cleanup on folder.
        folder.cleanup()
        raise
