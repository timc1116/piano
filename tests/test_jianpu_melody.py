from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

from piano_assistant import jianpu_melody, jianpu_score


def measure_records(root):
    notes, tempo, spans = {}, [], []
    for m in root.findall('part/measure'):
        i=m.get('number')
        pos=prior=end=0
        for n in m:
            d=int(n.findtext('duration','0'))
            if n.tag in ('backup','forward'):
                pos+=d*(1 if n.tag=='forward' else -1)
            if n.tag=='direction' and n.find('sound[@tempo]') is not None:
                tempo.append((i,pos+int(n.findtext('offset','0')),n.find('sound').get('tempo')))
            if n.tag!='note':
                continue
            chord=n.find('chord') is not None
            at=prior if chord else pos
            if n.get('id') and n.find('pitch') is not None:
                notes[n.get('id')]=(i,at,d,ET.tostring(n.find('pitch')),
                                     tuple(x.get('type') for x in n.findall('tie')))
            if not chord:
                prior,pos=pos,pos+d
            end=max(end,at+d)
        spans.append((i,end))
    return notes,tempo,spans


def test_same_voice_continuity_beats_outlying_high_chord_note():
    src=b'''<score-partwise><part-list><score-part id="P1"><part-name>Keys</part-name></score-part></part-list><part id="P1">
<measure number="1"><attributes><divisions>1</divisions><key><fifths>0</fifths></key><time><beats>3</beats><beat-type>4</beat-type></time>
<staves>2</staves><clef number="1"><sign>G</sign><line>2</line></clef><clef number="2"><sign>F</sign><line>4</line></clef></attributes>
<note id="C"><pitch><step>C</step><octave>5</octave></pitch><duration>1</duration><voice>1</voice><type>quarter</type><staff>1</staff></note>
<note id="D"><pitch><step>D</step><octave>5</octave></pitch><duration>1</duration><voice>1</voice><type>quarter</type><staff>1</staff></note>
<note id="B"><chord/><pitch><step>B</step><octave>6</octave></pitch><duration>1</duration><voice>1</voice><type>quarter</type><staff>1</staff></note>
<note id="E"><pitch><step>E</step><octave>5</octave></pitch><duration>1</duration><voice>1</voice><type>quarter</type><staff>1</staff></note>
<backup><duration>3</duration></backup>
<note id="low"><pitch><step>C</step><octave>3</octave></pitch><duration>3</duration><voice>2</voice><type>half</type><dot/><staff>2</staff></note>
</measure></part></score-partwise>'''
    draft=jianpu_melody.extract(src)
    assert [n.get('id') for n in ET.fromstring(draft).findall('.//note')]==['C','D','E']
    assert jianpu_score.build(draft).svg
