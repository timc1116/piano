"""Project a confirmed phrase onto one staff, preserving overlapping key releases."""
from collections import defaultdict
from bisect import bisect_right
import json
import xml.etree.ElementTree as ET

from .local_notation import bounds, issue, notes_in, section
from .musicxml_io import (DIVISIONS, _measure_layout, _note_element, _rest, _attributes,
                          _tempo_direction, _notation_value, NotationGridError, read_musicxml_structure)
from .time_grid import TimeGrid


def lengths(duration):
    # Prefer an exact dotted value; split other durations on binary boundaries.
    while duration:
        try:
            # Notation value.
            _notation_value(duration, 'phrase')
            yield duration
            return
        except NotationGridError:
            # Use next to compute part.
            part = next(DIVISIONS * 4 // 2**i for i in range(9) if DIVISIONS * 4 // 2**i <= duration)
            yield part
            duration -= part


def phrase_grid(doc):
    """Keep the recording range fixed when a metric anchor moves across its edge."""
    # Use section to compute times.
    times = section(doc)
    # Use bounds to compute start, end.
    start, end = bounds(doc)
    # Divide to calculate unit.
    unit = 4 / doc['unit']
    def edge_beat(t):
        # Take the largest value for index.
        index = max(0,min(len(times)-2,bisect_right(times,t)-1))
        # Scale the value for beat.
        beat = unit * (index+(t-times[index])/(times[index+1]-times[index]))
        return round(beat*16)/16
    left, right = edge_beat(start), edge_beat(end)
    # Reject this input when right <= left.
    if right <= left:
        raise ValueError('本段短于可记谱时值，请核对拍点或段界。')
    # Combine the values for anchors.
    anchors = [(left,start)] + [(i*unit,t) for i,t in enumerate(times)
                                if start<t<end and left<i*unit<right] + [(right,end)]
    # Subtract to find first.
    first = min(b for b in doc['bars'] if doc['start'] <= b < doc['end'])-doc['start']
    # Snapshot grid as a dict.
    grid = dict(version='1', status='user_confirmed', origin_seconds=start,
                pickup_quarters=(first*unit-left) % (doc['meter']*unit),
                meter_map=[dict(bar=1, numerator=doc['meter'], denominator=doc['unit'])],
                tempo_map=[dict(beat=q-left,bpm=60*(r-q)/(b-a))
                           for (q,a),(r,b) in zip(anchors,anchors[1:])])
    return grid, right-left


def local_xml(piece, doc, path):
    # Use issue to compute problem.
    problem = issue(piece, doc)
    # Reject this input when problem.
    if problem:
        raise ValueError(problem)
    # Use bounds to compute times.
    times = bounds(doc)
    # Collect the selected entries as notes.
    notes = [n for n in notes_in(piece, doc) if n['id'] in doc['targets']]
    # Use phrase grid to compute grid, quarters.
    grid, quarters = phrase_grid(doc)
    # Use time grid to compute clock.
    clock = TimeGrid(grid)
    # Round the computed last tick.
    last_tick = round(quarters*DIVISIONS)
    # Process division from (4, 8, 16).
    for division in (4,8,16):
        def snap(t):
            return min(last_tick, round(clock.seconds_to_beat(t)*division) * (DIVISIONS//division))
        # Collect the selected entries as rows.
        rows = [dict(note=n, start=snap(n['start']), end=snap(n['end']), voice_id=doc['voices'][n['id']],
                     hand=None, annotation=None, segments=[]) for n in notes]
        # Handle the case where all((r['start'] < r['end'] for r in rows)).
        if all(r['start'] < r['end'] for r in rows):
            break
    else:
        raise ValueError('局部网格会使短音消失，请再核对拍点或范围。')
    # Take the largest value for largest.
    largest = max(abs(clock.beat_to_seconds(r[k]/DIVISIONS)-r['note'][k]) for r in rows for k in ('start','end'))
    # Use measure layout to compute layouts.
    layouts = _measure_layout(dict(notes=[dict(end=times[-1])]), clock)
    # Create lanes buckets on first use.
    lanes = defaultdict(list)
    # Process each row.
    for row in sorted(rows, key=lambda r:(r['start'],r['end'],r['note']['id'])):
        group = lanes[row['voice_id']]
        # Use next to compute lane.
        lane = next((line for line in group if (line[-1]['end'] <= row['start'] or
                     (line[-1]['start'],line[-1]['end']) == (row['start'],row['end']))), None)
        # Handle a missing lane.
        if lane is None:
            lane = []
            # Collect lane in group.
            group.append(lane)
        # Collect row in lane.
        lane.append(row)
        # Process m, bar from enumerate(layouts).
        for m, bar in enumerate(layouts):
            # Take the largest value for start.
            start = max(bar['start_tick'], row['start'])
            # Take the smallest value for stop.
            stop = min(bar['start_tick'] + bar['duration'], row['end'])
            # Process length from lengths(max(0, stop - start)).
            for length in lengths(max(0,stop-start)):
                # Collect this entry in row['segments'].
                row['segments'].append(dict(measure=m, start=start, end=start+length))
                start += length
    # Use element on et to compute root.
    root = ET.Element('score-partwise', version='4.0')
    caption = f"局部旋律谱  {times[0]:.3f}–{times[-1]:.3f} 秒 · {len(rows)} 音"
    # Handle the case where doc.get('example').
    if doc.get('example'):
        caption += '（操作示例）'
    ET.SubElement(ET.SubElement(root,'work'),'work-title').text = caption
    # Use sub element on et to compute misc.
    misc = ET.SubElement(ET.SubElement(root,'identification'),'miscellaneous')
    # Process each name, data.
    for name,data in [('source-piece',piece['piece_id']),('source-version',piece['version_id']),
                      ('phrase-seconds',[times[0],times[-1]]),('hand-assignment','unknown'),
                      ('local-grid',grid),('bar-lines-seconds',[doc['beats'][i] for i in doc['bars'] if doc['start']<=i<doc['end']])]:
        # Use dumps on json to compute text.
        ET.SubElement(misc,'miscellaneous-field',name=name).text = json.dumps(data,ensure_ascii=False)
    # Use sub element on et to compute spec.
    spec = ET.SubElement(ET.SubElement(root,'part-list'),'score-part',id='P1')
    ET.SubElement(spec,'part-name').text = '局部单谱表'
    # Use sub element on et to compute part.
    part = ET.SubElement(root,'part',id='P1')
    # Collect the selected entries as lines.
    lines = [line for group in lanes.values() for line in group]
    # Reject this input when len(lines) > 4.
    if len(lines) > 4:
        raise ValueError('重叠时值需要超过四条排版声部，请核对单谱表的出谱音与范围。')
    # Process m, bar from enumerate(layouts).
    for m,bar in enumerate(layouts):
        left = bar['start_tick']
        # Take the smallest value for right.
        right = min(last_tick,left+bar['duration'])
        # Skip this entry when right <= left.
        if right <= left:
            continue
        # Use sub element on et to compute measure.
        measure = ET.SubElement(part,'measure',number=bar['number'])
        # Handle the case where m and m % 4 == 0.
        if m and m % 4 == 0:
            # Sub element on et.
            ET.SubElement(measure, 'print', {'new-system':'yes'})
        # Handle the case where bar['implicit'] or right - left < bar['duration'].
        if bar['implicit'] or right-left < bar['duration']:
            # Set on measure.
            measure.set('implicit','yes')
        # Handle the case where m == 0.
        if m == 0:
            # Attributes.
            _attributes(measure,bar['meter'],True,staves=1)
        # Process point from clock.tempi.
        for point in clock.tempi:
            # Round the computed tick.
            tick = round(point['beat']*DIVISIONS)
            # Handle the case where left <= tick < right.
            if left <= tick < right:
                # Tempo direction.
                _tempo_direction(measure,point['bpm'],tick-left)
                # Look up 'direction-type' on measure[-1] for direction type.
                direction_type = measure[-1].find('direction-type')
                # Handle the case where tick == 0.
                if tick == 0:
                    # Normalize text to text.
                    direction_type.find('metronome/per-minute').text = str(round(point['bpm']))
                else:
                    # MuseScore 3 prints a new metronome for an empty direction.
                    direction_type.remove(direction_type.find('metronome'))
                    ET.SubElement(direction_type,'words',{'print-object':'no'}).text = '\u2060'
        # Process voice, line from enumerate(lines, 1).
        for voice,line in enumerate(lines,1):
            # Handle the case where voice > 1.
            if voice > 1:
                # Normalize text to text.
                ET.SubElement(ET.SubElement(measure,'backup'),'duration').text = str(right-left)
            cursor = left
            # Create groups buckets on first use.
            groups = defaultdict(list)
            # Process row from line.
            for row in line:
                # Process seg from row['segments'].
                for seg in row['segments']:
                    # Handle the case where seg['measure'] == m.
                    if seg['measure'] == m:
                        # Collect row, seg in groups[seg['start'], seg['end']].
                        groups[(seg['start'],seg['end'])].append((row,seg))
            # Process start, end, group from sorted(groups.items()).
            for (start,end),group in sorted(groups.items()):
                # Process length from lengths(start - cursor).
                for length in lengths(start-cursor):
                    # Rest.
                    _rest(measure,length,None,voice,staff='1')
                    # Handle the case where voice > 1.
                    if voice > 1:
                        # Set on measure[-1].
                        measure[-1].set('print-object','no')
                # Process each i, row, seg.
                for i,(row,seg) in enumerate(sorted(group,key=lambda item:item[0]['note']['pitch'])):
                    # Note element.
                    _note_element(measure,row,seg,end-start,voice,chord=bool(i),
                                  staff='1',contract='qt-local-staff-1')
                cursor = end
            # Process length from lengths(right - cursor).
            for length in lengths(right-cursor):
                # Rest.
                _rest(measure,length,None,voice,staff='1')
                # Handle the case where voice > 1.
                if voice > 1:
                    # Set on measure[-1].
                    measure[-1].set('print-object','no')
    # Indent on et.
    ET.indent(root,space='  ')
    # Write.
    ET.ElementTree(root).write(path,encoding='utf-8',xml_declaration=True)
    # Use read musicxml structure to compute parsed.
    parsed = read_musicxml_structure(path)
    # Order the entries for expected.
    expected = sorted((r['note']['id'], r['note']['pitch'], r['note']['velocity'], r['voice_id'],
                       r['start'], r['end']-r['start']) for r in rows)
    # Order the entries for actual.
    actual = sorted((n['id'], n['pitch'], n['velocity'], n['voice_id'], round(n['start']*DIVISIONS),
                     round(n['duration']*DIVISIONS)) for n in parsed['notes'])
    if expected != actual or parsed['meter_map'] != grid['meter_map'] or parsed['tempo_map'] != grid['tempo_map']:
        raise ValueError('局部谱面往返核对失败。')
    return f'{caption} · 仅谱面按 {division*4} 分音符对齐，最大移动 {largest*1000:.1f} 毫秒'
