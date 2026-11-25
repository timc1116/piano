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
            _notation_value(duration, 'phrase')
            yield duration
            return
        except NotationGridError:
            part = next(DIVISIONS * 4 // 2**i for i in range(9) if DIVISIONS * 4 // 2**i <= duration)
            yield part
            duration -= part


def phrase_grid(doc):
    """Keep the recording range fixed when a metric anchor moves across its edge."""
    times = section(doc)
    start, end = bounds(doc)
    unit = 4 / doc['unit']
    def edge_beat(t):
        index = max(0,min(len(times)-2,bisect_right(times,t)-1))
        beat = unit * (index+(t-times[index])/(times[index+1]-times[index]))
        return round(beat*16)/16
    left, right = edge_beat(start), edge_beat(end)
    if right <= left:
        raise ValueError('本段短于可记谱时值，请核对拍点或段界。')
    anchors = [(left,start)] + [(i*unit,t) for i,t in enumerate(times)
                                if start<t<end and left<i*unit<right] + [(right,end)]
    first = min(b for b in doc['bars'] if doc['start'] <= b < doc['end'])-doc['start']
    grid = dict(version='1', status='user_confirmed', origin_seconds=start,
                pickup_quarters=(first*unit-left) % (doc['meter']*unit),
                meter_map=[dict(bar=1, numerator=doc['meter'], denominator=doc['unit'])],
                tempo_map=[dict(beat=q-left,bpm=60*(r-q)/(b-a))
                           for (q,a),(r,b) in zip(anchors,anchors[1:])])
    return grid, right-left


def local_xml(piece, doc, path):
    problem = issue(piece, doc)
    if problem:
        raise ValueError(problem)
    times = bounds(doc)
    notes = [n for n in notes_in(piece, doc) if n['id'] in doc['targets']]
    grid, quarters = phrase_grid(doc)
    clock = TimeGrid(grid)
    last_tick = round(quarters*DIVISIONS)
    for division in (4,8,16):
        def snap(t):
            return min(last_tick, round(clock.seconds_to_beat(t)*division) * (DIVISIONS//division))
        rows = [dict(note=n, start=snap(n['start']), end=snap(n['end']), voice_id=doc['voices'][n['id']],
                     hand=None, annotation=None, segments=[]) for n in notes]
        if all(r['start'] < r['end'] for r in rows):
            break
    else:
        raise ValueError('局部网格会使短音消失，请再核对拍点或范围。')
    largest = max(abs(clock.beat_to_seconds(r[k]/DIVISIONS)-r['note'][k]) for r in rows for k in ('start','end'))
    layouts = _measure_layout(dict(notes=[dict(end=times[-1])]), clock)
    lanes = defaultdict(list)
    for row in sorted(rows, key=lambda r:(r['start'],r['end'],r['note']['id'])):
        group = lanes[row['voice_id']]
        lane = next((line for line in group if (line[-1]['end'] <= row['start'] or
                     (line[-1]['start'],line[-1]['end']) == (row['start'],row['end']))), None)
        if lane is None:
            lane = []
            group.append(lane)
        lane.append(row)
        for m, bar in enumerate(layouts):
            start = max(bar['start_tick'], row['start'])
            stop = min(bar['start_tick'] + bar['duration'], row['end'])
            for length in lengths(max(0,stop-start)):
                row['segments'].append(dict(measure=m, start=start, end=start+length))
                start += length
    root = ET.Element('score-partwise', version='4.0')
    caption = f"局部旋律谱  {times[0]:.3f}–{times[-1]:.3f} 秒 · {len(rows)} 音"
    if doc.get('example'):
        caption += '（操作示例）'
    ET.SubElement(ET.SubElement(root,'work'),'work-title').text = caption
    misc = ET.SubElement(ET.SubElement(root,'identification'),'miscellaneous')
    for name,data in [('source-piece',piece['piece_id']),('source-version',piece['version_id']),
                      ('phrase-seconds',[times[0],times[-1]]),('hand-assignment','unknown'),
                      ('local-grid',grid),('bar-lines-seconds',[doc['beats'][i] for i in doc['bars'] if doc['start']<=i<doc['end']])]:
        ET.SubElement(misc,'miscellaneous-field',name=name).text = json.dumps(data,ensure_ascii=False)
    spec = ET.SubElement(ET.SubElement(root,'part-list'),'score-part',id='P1')
    ET.SubElement(spec,'part-name').text = '局部单谱表'
    part = ET.SubElement(root,'part',id='P1')
    lines = [line for group in lanes.values() for line in group]
    if len(lines) > 4:
        raise ValueError('重叠时值需要超过四条排版声部，请核对单谱表的出谱音与范围。')
    for m,bar in enumerate(layouts):
        left = bar['start_tick']
        right = min(last_tick,left+bar['duration'])
        if right <= left:
            continue
        measure = ET.SubElement(part,'measure',number=bar['number'])
        if m and m % 4 == 0:
            ET.SubElement(measure, 'print', {'new-system':'yes'})
        if bar['implicit'] or right-left < bar['duration']:
            measure.set('implicit','yes')
        if m == 0:
            _attributes(measure,bar['meter'],True,staves=1)
        for point in clock.tempi:
            tick = round(point['beat']*DIVISIONS)
            if left <= tick < right:
                _tempo_direction(measure,point['bpm'],tick-left)
                direction_type = measure[-1].find('direction-type')
                if tick == 0:
                    direction_type.find('metronome/per-minute').text = str(round(point['bpm']))
                else:
                    # MuseScore 3 prints a new metronome for an empty direction.
                    direction_type.remove(direction_type.find('metronome'))
                    ET.SubElement(direction_type,'words',{'print-object':'no'}).text = '\u2060'
        for voice,line in enumerate(lines,1):
            if voice > 1:
                ET.SubElement(ET.SubElement(measure,'backup'),'duration').text = str(right-left)
            cursor = left
            groups = defaultdict(list)
            for row in line:
                for seg in row['segments']:
                    if seg['measure'] == m:
                        groups[(seg['start'],seg['end'])].append((row,seg))
            for (start,end),group in sorted(groups.items()):
                for length in lengths(start-cursor):
                    _rest(measure,length,None,voice,staff='1')
                    if voice > 1:
                        measure[-1].set('print-object','no')
                for i,(row,seg) in enumerate(sorted(group,key=lambda item:item[0]['note']['pitch'])):
                    _note_element(measure,row,seg,end-start,voice,chord=bool(i),
                                  staff='1',contract='qt-local-staff-1')
                cursor = end
            for length in lengths(right-cursor):
                _rest(measure,length,None,voice,staff='1')
                if voice > 1:
                    measure[-1].set('print-object','no')
    ET.indent(root,space='  ')
    ET.ElementTree(root).write(path,encoding='utf-8',xml_declaration=True)
    parsed = read_musicxml_structure(path)
    expected = sorted((r['note']['id'], r['note']['pitch'], r['note']['velocity'], r['voice_id'],
                       r['start'], r['end']-r['start']) for r in rows)
    actual = sorted((n['id'], n['pitch'], n['velocity'], n['voice_id'], round(n['start']*DIVISIONS),
                     round(n['duration']*DIVISIONS)) for n in parsed['notes'])
    if expected != actual or parsed['meter_map'] != grid['meter_map'] or parsed['tempo_map'] != grid['tempo_map']:
        raise ValueError('局部谱面往返核对失败。')
    return f'{caption} · 仅谱面按 {division*4} 分音符对齐，最大移动 {largest*1000:.1f} 毫秒'
