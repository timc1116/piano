"""Strict ensemble projection; source seconds remain authoritative, no quantization."""
import copy
import json
import xml.etree.ElementTree as ET
from collections import defaultdict

from .climax import validate_document
from .climax_midi import atomic_create, read_midi, source_bytes
from .musicxml_io import (DIVISIONS, MusicXMLExportError, _confirmed_hands,
    _measure_layout, _quantized, _pitch, _write_visual_duration, _tempo_direction)
from .time_grid import TimeGrid

# GM note, standard five-line percussion placement, notehead.
DRUMS = {35: ('Bass Drum 2', 'F', 4, 'normal'), 36: ('Bass Drum', 'F', 4, 'normal'),
         38: ('Snare', 'C', 5, 'normal'), 42: ('Closed Hi-Hat', 'G', 5, 'x'),
         46: ('Open Hi-Hat', 'G', 5, 'circle-x'), 49: ('Crash', 'A', 5, 'x'),
         51: ('Ride', 'F', 5, 'x')}
PROGRAMS = {0: 'Piano', 40: 'Violin', 73: 'Flute', **{p: 'Guitar' for p in range(24, 32)}}


def sub(parent, tag, text=None, **attrs):
    node = ET.SubElement(parent, tag, attrs)
    if text is not None:
        node.text = str(text)
    return node


PEDAL_NOTICE = '踏板仅保留于原始 MIDI / 多轨 MIDI；本谱未绘制踏板，MusicXML 不含踏板演奏信息。播放原录音保留录音声音，MIDI 合成效果取决于音源。'


def available_parts(document):
    parts = [('source-piano', 'Piano')] if document['source']['piece']['notes'] else []
    return parts + [(t['id'], t['name']) for t in document['tracks'] if t['notes']]


def score_tree(document, part_id=None):
    validate_document(document)
    piece = document['source']['piece']
    if 'time_grid' not in piece:
        raise MusicXMLExportError('总谱需要已确认的 time_grid；当前不自动量化')
    clock = TimeGrid(piece['time_grid'])
    hands, _ = _confirmed_hands(piece)
    midi, _ = read_midi(source_bytes(document))
    source_channels = {msg.channel for t in midi.tracks for msg in t
                       if msg.type == 'note_on' and msg.velocity > 0}
    if len(source_channels) > 1:
        raise MusicXMLExportError('源钢琴含多个 MIDI 通道；尚不能无损映射到一个谱部')
    for track in midi.tracks:
        for msg in track:
            if ((msg.type == 'program_change' and msg.program != 0)
                    or (hasattr(msg, 'channel') and msg.channel == 9)):
                raise MusicXMLExportError('源 MIDI 必须是钢琴；其他乐器请使用独立音轨')
            if msg.type in ('pitchwheel', 'aftertouch', 'polytouch') or (
                    msg.type == 'control_change' and msg.control not in (7, 10, 64, 91, 93, 121, 123)):
                raise MusicXMLExportError('源 MIDI 含尚不支持的踏板/控制器/弯音记谱；MIDI 保留原数据')
    tracks = [dict(id='source-piano', name='Piano', program=0, channel=next(iter(source_channels), 0),
                   is_drum=False, notes=piece['notes'], controllers=[], bank_msb=0, bank_lsb=0)]
    tracks += copy.deepcopy(document['tracks'])
    tracks = [t for t in tracks if t['notes']]
    combined = dict(piece, notes=[n for t in tracks for n in t['notes']] +
                    [dict(end=piece['duration_seconds'])])
    measures = _measure_layout(combined, clock)
    root = ET.Element('score-partwise', version='4.0')
    sub(sub(root, 'work'), 'work-title', 'Piano Assistant — Ensemble')
    misc = sub(sub(root, 'identification'), 'miscellaneous')
    policy = 'Exact 1/960 quarter grid; no quantization. Piano hands confirmed; other voices are layout lanes, not inferred musical voices. Concert pitch (including guitar). Muted tracks remain visible.'
    sub(misc, 'miscellaneous-field', policy, name='conversion-policy')
    sub(misc, 'miscellaneous-field', json.dumps({'id': document['id'], 'revision': document['revision']}), name='source-version')
    sub(misc, 'miscellaneous-field', PEDAL_NOTICE, name='pedal-policy')
    listing = sub(root, 'part-list')
    for ti, track in enumerate(tracks):
        if track['controllers'] or track['bank_msb'] or track['bank_lsb']:
            raise MusicXMLExportError('音轨含未支持的控制器或音色库：' + track['name'])
        drum = track['is_drum']
        if not drum and track['program'] not in PROGRAMS:
            raise MusicXMLExportError('未支持的 GM 乐器：' + str(track['program']))
        piano = track['program'] == 0 and not drum
        if piano and track['id'] != 'source-piano':
            raise MusicXMLExportError('新增钢琴轨尚无手别确认入口')
        pid = 'P' + str(ti + 1)
        spec = sub(listing, 'score-part', id=pid)
        sub(spec, 'part-name', track['name'])
        pitches = sorted({n['pitch'] for n in track['notes']}) if drum else [None]
        for pitch in pitches:
            if drum and pitch not in DRUMS:
                raise MusicXMLExportError('未支持的 GM 鼓件：' + str(pitch))
            iid = pid + '-I' + str(pitch if drum else 1)
            inst = sub(spec, 'score-instrument', id=iid)
            sub(inst, 'instrument-name', DRUMS[pitch][0] if drum else PROGRAMS[track['program']])
            route = sub(spec, 'midi-instrument', id=iid)
            sub(route, 'midi-channel', 10 if drum else track['channel'] + 1)
            sub(route, 'midi-program', track['program'] + 1)
            if drum:
                sub(route, 'midi-unpitched', pitch + 1)
        part = sub(root, 'part', id=pid)
        # Greedy non-overlapping layout lanes preserve simultaneous unequal durations.
        lanes = []
        for n in sorted(track['notes'], key=lambda n: (n['start'], n['end'], n['pitch'])):
            start = _quantized(clock.seconds_to_beat(n['start']), n['id'] + ' start')
            end = _quantized(clock.seconds_to_beat(n['end']), n['id'] + ' end')
            if start < 0 or end <= start:
                raise MusicXMLExportError('无效谱面时值：' + n['id'])
            staff = 2 if piano and hands[n['id']] == 'left' else 1
            lane = next((l for l in lanes if l['staff'] == staff and (
                l['end'] <= start or l['last'] == (start, end))), None)
            if lane is None:
                lane = dict(staff=staff, end=0, last=None, rows=[])
                lanes.append(lane)
            lane['rows'].append((start, end, n))
            lane.update(end=end, last=(start, end))
        if piano:
            for staff in (1, 2):
                if not any(l['staff'] == staff for l in lanes):
                    lanes.append(dict(staff=staff, rows=[]))
        previous = None
        for mi, layout in enumerate(measures):
            measure = sub(part, 'measure', number=layout['number'])
            if layout['implicit']:
                measure.set('implicit', 'yes')
            meter = layout['meter']
            key = (meter['numerator'], meter['denominator'])
            if mi == 0 or key != previous:
                attr = sub(measure, 'attributes')
                if mi == 0:
                    sub(attr, 'divisions', DIVISIONS)
                time = sub(attr, 'time'); sub(time, 'beats', key[0]); sub(time, 'beat-type', key[1])
                if mi == 0:
                    sub(attr, 'staves', 2 if piano else 1)
                    for staff in range(1, 3 if piano else 2):
                        clef = sub(attr, 'clef', number=str(staff))
                        sub(clef, 'sign', 'percussion' if drum else ('F' if staff == 2 else 'G'))
                        if not drum:
                            sub(clef, 'line', 4 if staff == 2 else 2)
            previous = key
            left, duration = layout['start_tick'], layout['duration']
            right = left + duration
            if mi == 0 and (ti == 0 or part_id == track['id']):
                sub(sub(sub(measure, 'direction'), 'direction-type'), 'words', 'Pedal omitted in score/XML; retained in source MIDI.')
            for point in (clock.tempi if ti == 0 or part_id == track['id'] else []):
                tick = _quantized(point['beat'], 'tempo')
                if left <= tick < right:
                    _tempo_direction(measure, point['bpm'], tick-left)
            for vi, lane in enumerate(lanes):
                if vi:
                    sub(sub(measure, 'backup'), 'duration', duration)
                groups = defaultdict(list)
                for a, b, n in lane['rows']:
                    if min(b, right) > max(a, left):
                        groups[(max(a, left), min(b, right))].append((a, b, n))
                cursor = left
                for (a, b), group in sorted(groups.items()):
                    if a > cursor:
                        rest(measure, a-cursor, vi+1, lane['staff'])
                    for ci, (original_a, original_b, n) in enumerate(group):
                        node = sub(measure, 'note')
                        if ci: sub(node, 'chord')
                        if drum:
                            _, step, octave, head = DRUMS[n['pitch']]
                            unpitched = sub(node, 'unpitched')
                            sub(unpitched, 'display-step', step); sub(unpitched, 'display-octave', octave)
                        else:
                            _pitch(node, n['pitch'])
                        sub(node, 'duration', b-a)
                        ties = (['stop'] if a > original_a else []) + (['start'] if b < original_b else [])
                        for tie in ties: sub(node, 'tie', type=tie)
                        sub(node, 'instrument', id=pid+'-I'+str(n['pitch'] if drum else 1))
                        sub(node, 'voice', vi+1)
                        _write_visual_duration(node, b-a, n['id'])
                        if drum: sub(node, 'notehead', head)
                        sub(node, 'staff', lane['staff'])
                        notation = sub(node, 'notations')
                        for tie in ties: sub(notation, 'tied', type=tie)
                        sub(notation, 'other-notation', json.dumps(dict(note_id=n['id'], track_id=track['id'], velocity=n['velocity'])), type='single')
                    cursor = b
                if cursor < right:
                    rest(measure, right-cursor, vi+1, lane['staff'])
    if part_id is not None:
        ids = [t['id'] for t in tracks]
        if part_id not in ids:
            raise MusicXMLExportError('所选分谱不存在或没有音符')
        keep = 'P' + str(ids.index(part_id) + 1)
        for node in list(listing):
            if node.get('id') != keep: listing.remove(node)
        for node in root.findall('part'):
            if node.get('id') != keep: root.remove(node)
    return ET.ElementTree(root)


def rest(measure, duration, voice, staff):
    node = sub(measure, 'note'); sub(node, 'rest'); sub(node, 'duration', duration)
    sub(node, 'voice', voice); _write_visual_duration(node, duration, 'rest'); sub(node, 'staff', staff)


def export_score(document, path, part_id=None):
    tree = score_tree(document, part_id)
    if not tree.getroot().findall('part'):
        raise MusicXMLExportError('当前作品全曲无音符；没有可导出的乐器谱表')
    ET.indent(tree, space='  ')
    atomic_create(path, ET.tostring(tree.getroot(), encoding='utf-8', xml_declaration=True))
    return str(path)
