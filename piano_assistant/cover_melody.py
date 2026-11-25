"""One-staff projection of reviewed Cover notes onto an explicitly provisional pulse."""
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import xml.etree.ElementTree as ET

import numpy as np

from .local_score import lengths
from .musicxml_io import DIVISIONS, _attributes, _note_element, _rest, _tempo_direction
from .score_view import render_musicxml
from .workspace_score import DraftScore


def write_melody(piece, path):
    meta = piece['cover_melody']
    beats = np.asarray(meta['pulse_seconds'])
    if beats[0] != 0 or beats[-1] < piece['duration_seconds'] or not np.all(np.diff(beats) > 0):
        raise ValueError('请核对片段拍点的范围及顺序')

    anchors = sorted(set(range(0,len(beats),4)) | {len(beats)-1})
    def tick(t):
        # One tempo per layout group survives MuseScore 3's MusicXML import.
        # It merges multiple offset-only tempo directions at the measure start.
        return round(float(np.interp(t, beats[anchors], anchors)) * 8) * (DIVISIONS // 8)

    total = tick(piece['duration_seconds'])
    width = DIVISIONS * 4
    groups = [[] for _ in range((total + width - 1) // width)]
    previous_end = 0
    for n in sorted(piece['notes'], key=lambda note: note['start']):
        start, end = tick(n['start']), tick(n['end'])
        if end <= start or start < previous_end:
            raise ValueError('旋律谱存在重叠或过短音，请核对 ' + n['id'])
        previous_end = end
        row = dict(note=n, hand=None, voice_id='line', annotation=None, segments=[])
        while start < end:
            group = start // width
            limit = min(end, (group+1)*width)
            for length in lengths(limit-start):
                seg = dict(start=start, end=start+length)
                row['segments'].append(seg)
                groups[group].append((row,seg))
                start += length

    root = ET.Element('score-partwise', version='3.1')
    ET.SubElement(ET.SubElement(root,'work'),'work-title').text = meta['title']
    misc = ET.SubElement(ET.SubElement(root,'identification'),'miscellaneous')
    for key,value in piece['cover_excerpt'].items():
        ET.SubElement(misc,'miscellaneous-field',name=key).text = str(value)
    ET.SubElement(misc,'miscellaneous-field',name='pulse-seconds').text = json.dumps(beats.tolist())
    spec = ET.SubElement(ET.SubElement(root,'part-list'),'score-part',id='P1')
    ET.SubElement(spec,'part-name').text = '旋律线索'
    part = ET.SubElement(root,'part',id='P1')
    for i,group in enumerate(groups):
        bar = ET.SubElement(part,'measure',number=str(i+1),implicit='yes')
        if i and i % 4 == 0:
            ET.SubElement(bar,'print',{'new-system':'yes'})
        if not i:
            _attributes(bar,dict(numerator=4,denominator=4),True,staves=1)
            # Hidden four-pulse layout groups allow MuseScore 3 to retain offsets.
            # No interpretation of the performance's meter is asserted.
            bar.find('attributes/time').set('print-object','no')
            words = ET.SubElement(ET.SubElement(ET.SubElement(bar,'direction'),'direction-type'),'words')
            words.text = '高声部节选 · 空白为未收录音 · 音高、节奏与乐器待校对。虚线仅供排版。'
        left,right = anchors[i:i+2]
        _tempo_direction(bar,round(60*(right-left)/(beats[right]-beats[left]),4),0)
        dtype = bar[-1].find('direction-type')
        dtype.remove(dtype.find('metronome'))
        ET.SubElement(dtype,'words',{'print-object':'no'}).text = '\u2060'
        cursor = i*width
        for row,seg in group:
            for length in lengths(seg['start']-cursor):
                _rest(bar,length,None,1,staff='1')
            _note_element(bar,row,seg,seg['end']-seg['start'],1,staff='1',contract='cover-melody-review')
            cursor = seg['end']
        for length in lengths(min((i+1)*width,total)-cursor):
            _rest(bar,length,None,1,staff='1')
        ET.SubElement(ET.SubElement(bar,'barline',location='right'),'bar-style').text = 'light-heavy' if i==len(groups)-1 else 'dashed'
    ET.indent(root)
    ET.ElementTree(root).write(path, encoding='utf-8', xml_declaration=True)


def render(piece, temp_root):
    folder = TemporaryDirectory(prefix='cover-score-',dir=temp_root)
    try:
        path = Path(folder.name)/'score.musicxml'
        write_melody(piece,path)
        xml = path.read_bytes()
        return DraftScore(piece['version_id'],xml,render_musicxml(path), '片段旋律草稿 · 乐器与节奏待校对',folder,xml,draft=True)
    except Exception:
        folder.cleanup()
        raise
