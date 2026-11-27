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


# Write melody.
def write_melody(piece, path):
    meta = piece['cover_melody']
    # Use asarray on np to compute beats.
    beats = np.asarray(meta['pulse_seconds'])
    if beats[0] != 0 or beats[-1] < piece['duration_seconds'] or not np.all(np.diff(beats) > 0):
        raise ValueError('请核对片段拍点的范围及顺序')

    # Order the entries for anchors.
    anchors = sorted(set(range(0,len(beats),4)) | {len(beats)-1})
    def tick(t):
        # One tempo per layout group survives MuseScore 3's MusicXML import.
        # It merges multiple offset-only tempo directions at the measure start.
        return round(float(np.interp(t, beats[anchors], anchors)) * 8) * (DIVISIONS // 8)

    # Use tick to compute total.
    total = tick(piece['duration_seconds'])
    # Scale the value for width.
    width = DIVISIONS * 4
    # Collect the selected entries as groups.
    groups = [[] for _ in range((total + width - 1) // width)]
    previous_end = 0
    # Process each n.
    for n in sorted(piece['notes'], key=lambda note: note['start']):
        # Assemble the tuple for start, end.
        start, end = tick(n['start']), tick(n['end'])
        # Reject this input when end <= start or start < previous_end.
        if end <= start or start < previous_end:
            raise ValueError('旋律谱存在重叠或过短音，请核对 ' + n['id'])
        previous_end = end
        # Snapshot row as a dict.
        row = dict(note=n, hand=None, voice_id='line', annotation=None, segments=[])
        # Keep processing while start < end.
        while start < end:
            # Divide into whole units for group.
            group = start // width
            # Take the smallest value for limit.
            limit = min(end, (group+1)*width)
            # Process length from lengths(limit - start).
            for length in lengths(limit-start):
                # Snapshot seg as a dict.
                seg = dict(start=start, end=start+length)
                # Collect seg in row['segments'].
                row['segments'].append(seg)
                # Collect row, seg in groups[group].
                groups[group].append((row,seg))
                start += length

    # Use element on et to compute root.
    root = ET.Element('score-partwise', version='3.1')
    ET.SubElement(ET.SubElement(root,'work'),'work-title').text = meta['title']
    # Use sub element on et to compute misc.
    misc = ET.SubElement(ET.SubElement(root,'identification'),'miscellaneous')
    # Process key, value from piece['cover_excerpt'].items().
    for key,value in piece['cover_excerpt'].items():
        # Normalize text to text.
        ET.SubElement(misc,'miscellaneous-field',name=key).text = str(value)
    # Use dumps on json to compute text.
    ET.SubElement(misc,'miscellaneous-field',name='pulse-seconds').text = json.dumps(beats.tolist())
    # Use sub element on et to compute spec.
    spec = ET.SubElement(ET.SubElement(root,'part-list'),'score-part',id='P1')
    ET.SubElement(spec,'part-name').text = '旋律线索'
    # Use sub element on et to compute part.
    part = ET.SubElement(root,'part',id='P1')
    # Process i, group from enumerate(groups).
    for i,group in enumerate(groups):
        # Use sub element on et to compute bar.
        bar = ET.SubElement(part,'measure',number=str(i+1),implicit='yes')
        # Handle the case where i and i % 4 == 0.
        if i and i % 4 == 0:
            # Sub element on et.
            ET.SubElement(bar,'print',{'new-system':'yes'})
        # Handle the case where no i.
        if not i:
            # Attributes.
            _attributes(bar,dict(numerator=4,denominator=4),True,staves=1)
            # Hidden four-pulse layout groups allow MuseScore 3 to retain offsets.
            # No interpretation of the performance's meter is asserted.
            bar.find('attributes/time').set('print-object','no')
            # Use sub element on et to compute words.
            words = ET.SubElement(ET.SubElement(ET.SubElement(bar,'direction'),'direction-type'),'words')
            words.text = '高声部节选 · 空白为未收录音 · 音高、节奏与乐器待校对。虚线仅供排版。'
        left,right = anchors[i:i+2]
        # Tempo direction.
        _tempo_direction(bar,round(60*(right-left)/(beats[right]-beats[left]),4),0)
        # Look up 'direction-type' on bar[-1] for dtype.
        dtype = bar[-1].find('direction-type')
        # Remove on dtype.
        dtype.remove(dtype.find('metronome'))
        ET.SubElement(dtype,'words',{'print-object':'no'}).text = '\u2060'
        # Scale the value for cursor.
        cursor = i*width
        # Process row, seg from group.
        for row,seg in group:
            # Process length from lengths(seg['start'] - cursor).
            for length in lengths(seg['start']-cursor):
                # Rest.
                _rest(bar,length,None,1,staff='1')
            # Note element.
            _note_element(bar,row,seg,seg['end']-seg['start'],1,staff='1',contract='cover-melody-review')
            cursor = seg['end']
        # Process length from lengths(min((i + 1) * width, total) - cursor).
        for length in lengths(min((i+1)*width,total)-cursor):
            # Rest.
            _rest(bar,length,None,1,staff='1')
        # Choose text based on i == len(groups) - 1.
        ET.SubElement(ET.SubElement(bar,'barline',location='right'),'bar-style').text = 'light-heavy' if i==len(groups)-1 else 'dashed'
    # Indent on et.
    ET.indent(root)
    # Write.
    ET.ElementTree(root).write(path, encoding='utf-8', xml_declaration=True)


# Render.
def render(piece, temp_root):
    # Use temporary directory to compute folder.
    folder = TemporaryDirectory(prefix='cover-score-',dir=temp_root)
    try:
        # Divide to calculate path.
        path = Path(folder.name)/'score.musicxml'
        # Write melody.
        write_melody(piece,path)
        # Use read bytes on path to compute xml.
        xml = path.read_bytes()
        return DraftScore(piece['version_id'],xml,render_musicxml(path), '片段旋律草稿 · 乐器与节奏待校对',folder,xml,draft=True)
    except Exception:
        # Cleanup on folder.
        folder.cleanup()
        raise
