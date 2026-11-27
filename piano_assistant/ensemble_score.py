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
# Assemble the mapping for programs.
PROGRAMS = {0: 'Piano', 40: 'Violin', 73: 'Flute', **{p: 'Guitar' for p in range(24, 32)}}


def sub(parent, tag, text=None, **attrs):
    # Use sub element on et to compute node.
    node = ET.SubElement(parent, tag, attrs)
    # Use the available text.
    if text is not None:
        # Normalize text to text.
        node.text = str(text)
    return node


PEDAL_NOTICE = '踏板仅保留于原始 MIDI / 多轨 MIDI；本谱未绘制踏板，MusicXML 不含踏板演奏信息。播放原录音保留录音声音，MIDI 合成效果取决于音源。'


def available_parts(document):
    # Choose parts based on document['source']['piece']['notes'].
    parts = [('source-piano', 'Piano')] if document['source']['piece']['notes'] else []
    return parts + [(t['id'], t['name']) for t in document['tracks'] if t['notes']]


# Score tree.
def score_tree(document, part_id=None):
    # Validate document.
    validate_document(document)
    piece = document['source']['piece']
    # Reject this input when 'time_grid' not in piece.
    if 'time_grid' not in piece:
        raise MusicXMLExportError('总谱需要已确认的 time_grid；当前不自动量化')
    # Use time grid to compute clock.
    clock = TimeGrid(piece['time_grid'])
    # Use confirmed hands to compute hands, .
    hands, _ = _confirmed_hands(piece)
    # Use read midi to compute midi, .
    midi, _ = read_midi(source_bytes(document))
    # Deduplicate entries for source channels.
    source_channels = {msg.channel for t in midi.tracks for msg in t
                       if msg.type == 'note_on' and msg.velocity > 0}
    # Reject this input when len(source_channels) > 1.
    if len(source_channels) > 1:
        raise MusicXMLExportError('源钢琴含多个 MIDI 通道；尚不能无损映射到一个谱部')
    # Process track from midi.tracks.
    for track in midi.tracks:
        # Process msg from track.
        for msg in track:
            if ((msg.type == 'program_change' and msg.program != 0)
                    or (hasattr(msg, 'channel') and msg.channel == 9)):
                raise MusicXMLExportError('源 MIDI 必须是钢琴；其他乐器请使用独立音轨')
            if msg.type in ('pitchwheel', 'aftertouch', 'polytouch') or (
                    msg.type == 'control_change' and msg.control not in (7, 10, 64, 91, 93, 121, 123)):
                raise MusicXMLExportError('源 MIDI 含尚不支持的踏板/控制器/弯音记谱；MIDI 保留原数据')
    tracks = [dict(id='source-piano', name='Piano', program=0, channel=next(iter(source_channels), 0),
                   is_drum=False, notes=piece['notes'], controllers=[], bank_msb=0, bank_lsb=0)]
    # Accumulate tracks for this step.
    tracks += copy.deepcopy(document['tracks'])
    # Collect the selected entries as tracks.
    tracks = [t for t in tracks if t['notes']]
    # Snapshot combined as a dict.
    combined = dict(piece, notes=[n for t in tracks for n in t['notes']] +
                    [dict(end=piece['duration_seconds'])])
    # Use measure layout to compute measures.
    measures = _measure_layout(combined, clock)
    # Use element on et to compute root.
    root = ET.Element('score-partwise', version='4.0')
    # Sub.
    sub(sub(root, 'work'), 'work-title', 'Piano Assistant — Ensemble')
    # Use sub to compute misc.
    misc = sub(sub(root, 'identification'), 'miscellaneous')
    policy = 'Exact 1/960 quarter grid; no quantization. Piano hands confirmed; other voices are layout lanes, not inferred musical voices. Concert pitch (including guitar). Muted tracks remain visible.'
    # Sub.
    sub(misc, 'miscellaneous-field', policy, name='conversion-policy')
    # Sub.
    sub(misc, 'miscellaneous-field', json.dumps({'id': document['id'], 'revision': document['revision']}), name='source-version')
    # Sub.
    sub(misc, 'miscellaneous-field', PEDAL_NOTICE, name='pedal-policy')
    # Use sub to compute listing.
    listing = sub(root, 'part-list')
    # Process ti, track from enumerate(tracks).
    for ti, track in enumerate(tracks):
        # Reject this input when track['controllers'] or track['bank_msb'] or track['bank_lsb'].
        if track['controllers'] or track['bank_msb'] or track['bank_lsb']:
            raise MusicXMLExportError('音轨含未支持的控制器或音色库：' + track['name'])
        drum = track['is_drum']
        # Reject this input when not drum and track['program'] not in PROGRAMS.
        if not drum and track['program'] not in PROGRAMS:
            raise MusicXMLExportError('未支持的 GM 乐器：' + str(track['program']))
        # Evaluate the condition for piano.
        piano = track['program'] == 0 and not drum
        # Reject this input when piano and track['id'] != 'source-piano'.
        if piano and track['id'] != 'source-piano':
            raise MusicXMLExportError('新增钢琴轨尚无手别确认入口')
        # Combine the values for pid.
        pid = 'P' + str(ti + 1)
        # Use sub to compute spec.
        spec = sub(listing, 'score-part', id=pid)
        # Sub.
        sub(spec, 'part-name', track['name'])
        # Choose pitches based on drum.
        pitches = sorted({n['pitch'] for n in track['notes']}) if drum else [None]
        # Process pitch from pitches.
        for pitch in pitches:
            # Reject this input when drum and pitch not in DRUMS.
            if drum and pitch not in DRUMS:
                raise MusicXMLExportError('未支持的 GM 鼓件：' + str(pitch))
            # Combine the values for iid.
            iid = pid + '-I' + str(pitch if drum else 1)
            # Use sub to compute inst.
            inst = sub(spec, 'score-instrument', id=iid)
            # Sub.
            sub(inst, 'instrument-name', DRUMS[pitch][0] if drum else PROGRAMS[track['program']])
            # Use sub to compute route.
            route = sub(spec, 'midi-instrument', id=iid)
            # Sub.
            sub(route, 'midi-channel', 10 if drum else track['channel'] + 1)
            # Sub.
            sub(route, 'midi-program', track['program'] + 1)
            # Handle the case where drum.
            if drum:
                # Sub.
                sub(route, 'midi-unpitched', pitch + 1)
        # Use sub to compute part.
        part = sub(root, 'part', id=pid)
        # Greedy non-overlapping layout lanes preserve simultaneous unequal durations.
        lanes = []
        # Process each n.
        for n in sorted(track['notes'], key=lambda n: (n['start'], n['end'], n['pitch'])):
            # Use quantized to compute start.
            start = _quantized(clock.seconds_to_beat(n['start']), n['id'] + ' start')
            # Use quantized to compute end.
            end = _quantized(clock.seconds_to_beat(n['end']), n['id'] + ' end')
            # Reject this input when start < 0 or end <= start.
            if start < 0 or end <= start:
                raise MusicXMLExportError('无效谱面时值：' + n['id'])
            # Choose staff based on piano and hands[n['id']] == 'left'.
            staff = 2 if piano and hands[n['id']] == 'left' else 1
            # Use next to compute lane.
            lane = next((l for l in lanes if l['staff'] == staff and (
                l['end'] <= start or l['last'] == (start, end))), None)
            # Handle a missing lane.
            if lane is None:
                # Snapshot lane as a dict.
                lane = dict(staff=staff, end=0, last=None, rows=[])
                # Collect lane in lanes.
                lanes.append(lane)
            # Collect start, end, n in lane['rows'].
            lane['rows'].append((start, end, n))
            # Merge these entries into lane.
            lane.update(end=end, last=(start, end))
        # Handle the case where piano.
        if piano:
            # Process staff from (1, 2).
            for staff in (1, 2):
                # Handle the case where not any((l['staff'] == staff for l in lanes)).
                if not any(l['staff'] == staff for l in lanes):
                    # Collect dict(staff=staff, rows=[]) in lanes.
                    lanes.append(dict(staff=staff, rows=[]))
        previous = None
        # Process mi, layout from enumerate(measures).
        for mi, layout in enumerate(measures):
            # Use sub to compute measure.
            measure = sub(part, 'measure', number=layout['number'])
            # Handle the case where layout['implicit'].
            if layout['implicit']:
                # Set on measure.
                measure.set('implicit', 'yes')
            meter = layout['meter']
            # Assemble the tuple for key.
            key = (meter['numerator'], meter['denominator'])
            # Handle the case where mi == 0 or key != previous.
            if mi == 0 or key != previous:
                # Use sub to compute attr.
                attr = sub(measure, 'attributes')
                # Handle the case where mi == 0.
                if mi == 0:
                    # Sub.
                    sub(attr, 'divisions', DIVISIONS)
                # Use sub to compute time.
                time = sub(attr, 'time'); sub(time, 'beats', key[0]); sub(time, 'beat-type', key[1])
                # Handle the case where mi == 0.
                if mi == 0:
                    # Sub.
                    sub(attr, 'staves', 2 if piano else 1)
                    # Process staff from range(1, 3 if piano else 2).
                    for staff in range(1, 3 if piano else 2):
                        # Use sub to compute clef.
                        clef = sub(attr, 'clef', number=str(staff))
                        # Sub.
                        sub(clef, 'sign', 'percussion' if drum else ('F' if staff == 2 else 'G'))
                        # Handle the case where no drum.
                        if not drum:
                            # Sub.
                            sub(clef, 'line', 4 if staff == 2 else 2)
            previous = key
            # Assemble the tuple for left, duration.
            left, duration = layout['start_tick'], layout['duration']
            # Combine the values for right.
            right = left + duration
            # Handle the case where mi == 0 and (ti == 0 or part_id == track['id']).
            if mi == 0 and (ti == 0 or part_id == track['id']):
                # Sub.
                sub(sub(sub(measure, 'direction'), 'direction-type'), 'words', 'Pedal omitted in score/XML; retained in source MIDI.')
            # Process each point.
            for point in (clock.tempi if ti == 0 or part_id == track['id'] else []):
                # Use quantized to compute tick.
                tick = _quantized(point['beat'], 'tempo')
                # Handle the case where left <= tick < right.
                if left <= tick < right:
                    # Tempo direction.
                    _tempo_direction(measure, point['bpm'], tick-left)
            # Process vi, lane from enumerate(lanes).
            for vi, lane in enumerate(lanes):
                # Handle the case where vi.
                if vi:
                    # Sub.
                    sub(sub(measure, 'backup'), 'duration', duration)
                # Create groups buckets on first use.
                groups = defaultdict(list)
                # Process a, b, n from lane['rows'].
                for a, b, n in lane['rows']:
                    # Handle the case where min(b, right) > max(a, left).
                    if min(b, right) > max(a, left):
                        # Collect a, b, n in groups[max(a, left), min(b, right)].
                        groups[(max(a, left), min(b, right))].append((a, b, n))
                cursor = left
                # Process a, b, group from sorted(groups.items()).
                for (a, b), group in sorted(groups.items()):
                    # Handle the case where a > cursor.
                    if a > cursor:
                        # Rest.
                        rest(measure, a-cursor, vi+1, lane['staff'])
                    # Process ci, original a, original b, n from enumerate(group).
                    for ci, (original_a, original_b, n) in enumerate(group):
                        # Use sub to compute node.
                        node = sub(measure, 'note')
                        # Handle the case where ci.
                        if ci: sub(node, 'chord')
                        # Handle the case where drum.
                        if drum:
                            # Read , step, octave, head from DRUMS[n['pitch']].
                            _, step, octave, head = DRUMS[n['pitch']]
                            # Use sub to compute unpitched.
                            unpitched = sub(node, 'unpitched')
                            # Sub.
                            sub(unpitched, 'display-step', step); sub(unpitched, 'display-octave', octave)
                        else:
                            # Pitch.
                            _pitch(node, n['pitch'])
                        # Sub.
                        sub(node, 'duration', b-a)
                        # Combine the values for ties.
                        ties = (['stop'] if a > original_a else []) + (['start'] if b < original_b else [])
                        # Process tie from ties.
                        for tie in ties: sub(node, 'tie', type=tie)
                        # Sub.
                        sub(node, 'instrument', id=pid+'-I'+str(n['pitch'] if drum else 1))
                        # Sub.
                        sub(node, 'voice', vi+1)
                        # Write visual duration.
                        _write_visual_duration(node, b-a, n['id'])
                        # Handle the case where drum.
                        if drum: sub(node, 'notehead', head)
                        # Sub.
                        sub(node, 'staff', lane['staff'])
                        # Use sub to compute notation.
                        notation = sub(node, 'notations')
                        # Process tie from ties.
                        for tie in ties: sub(notation, 'tied', type=tie)
                        # Sub.
                        sub(notation, 'other-notation', json.dumps(dict(note_id=n['id'], track_id=track['id'], velocity=n['velocity'])), type='single')
                    cursor = b
                # Handle the case where cursor < right.
                if cursor < right:
                    # Rest.
                    rest(measure, right-cursor, vi+1, lane['staff'])
    # Use the available part id.
    if part_id is not None:
        # Collect the selected entries as ids.
        ids = [t['id'] for t in tracks]
        # Reject this input when part_id not in ids.
        if part_id not in ids:
            raise MusicXMLExportError('所选分谱不存在或没有音符')
        # Combine the values for keep.
        keep = 'P' + str(ids.index(part_id) + 1)
        # Process node from list(listing).
        for node in list(listing):
            # Handle the case where node.get('id') != keep.
            if node.get('id') != keep: listing.remove(node)
        # Process node from root.findall('part').
        for node in root.findall('part'):
            # Handle the case where node.get('id') != keep.
            if node.get('id') != keep: root.remove(node)
    return ET.ElementTree(root)


def rest(measure, duration, voice, staff):
    # Use sub to compute node.
    node = sub(measure, 'note'); sub(node, 'rest'); sub(node, 'duration', duration)
    # Sub.
    sub(node, 'voice', voice); _write_visual_duration(node, duration, 'rest'); sub(node, 'staff', staff)


# Export score.
def export_score(document, path, part_id=None):
    # Use score tree to compute tree.
    tree = score_tree(document, part_id)
    # Reject this input when not tree.getroot().findall('part').
    if not tree.getroot().findall('part'):
        raise MusicXMLExportError('当前作品全曲无音符；没有可导出的乐器谱表')
    # Indent on et.
    ET.indent(tree, space='  ')
    # Atomic create.
    atomic_create(path, ET.tostring(tree.getroot(), encoding='utf-8', xml_declaration=True))
    return str(path)
