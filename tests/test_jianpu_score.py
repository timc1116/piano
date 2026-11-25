from pathlib import Path
import xml.etree.ElementTree as ET

import pytest

from piano_assistant import jianpu_score as j

SCORE = b"""<score-partwise version="4.0">
<part-list><score-part id="P1"><part-name>Violin</part-name></score-part></part-list>
<part id="P1"><measure number="0" implicit="yes">
<attributes><divisions>2</divisions><key><fifths>0</fifths></key>
<time><beats>6</beats><beat-type>8</beat-type></time>
<clef><sign>G</sign><line>2</line></clef></attributes>
<direction><direction-type><metronome><beat-unit>quarter</beat-unit><beat-unit-dot/><per-minute>60</per-minute></metronome></direction-type><sound tempo="90"/></direction>
<harmony><root><root-step>C</root-step></root><kind>major</kind><bass><bass-step>E</bass-step></bass></harmony>
<note><pitch><step>G</step><octave>4</octave></pitch><duration>1</duration><type>eighth</type></note>
</measure><measure number="1">
<harmony><root><root-step>F</root-step></root><kind>diminished</kind><degree><degree-value>6</degree-value><degree-alter>0</degree-alter><degree-type>add</degree-type></degree></harmony>
<note id="first"><pitch><step>G</step><octave>4</octave></pitch><duration>3</duration><type>quarter</type><dot/></note>
<note id="second"><pitch><step>A</step><alter>-1</alter><octave>4</octave></pitch><duration>3</duration><tie type="start"/><type>quarter</type><dot/><accidental>flat</accidental><notations><tied type="start"/></notations></note>
</measure><measure number="2">
<note id="continuation"><pitch><step>A</step><alter>-1</alter><octave>4</octave></pitch><duration>4</duration><tie type="stop"/><type>half</type><notations><tied type="stop"/></notations></note>
<note><rest/><duration>2</duration><type>quarter</type></note>
<barline location="right"><repeat direction="backward"/></barline>
</measure></part></score-partwise>"""

def notes(tree):
    return [j._midi(j._pitch(x)) for x in tree.findall('.//pitch')]

def kinetic(tree):
    return [(node.tag,node.text,tuple(node.attrib.items())) for node in tree.iter()
            if node.tag in ('duration','tie','tied','time','beats','beat-type','sound','repeat')]

@pytest.mark.parametrize('key,shift', [('C',0),('D',2),('E',4),('Bb',-2),('F#',-6)])
def test_6_8_pickup_tie_and_score_only_transposition(key,shift):
    old=ET.fromstring(SCORE)
    r=j.build(SCORE,key)
    new=ET.fromstring(r.musicxml)
    assert r.offset==shift
    assert notes(new)==[p+shift for p in notes(old)]
    assert kinetic(new)==kinetic(old)
    assert new.find("part/measure[@number='0']").get('implicit')=='yes'
    assert new.findtext('.//degree-value')=='6'
    assert 'dim(add6)'.encode() in r.svg and 'dim(add6)'.encode() in r.staff_svg
    if key=='D':
        hs=new.find('.//harmony')
        assert hs.findtext('root/root-step')=='D' and hs.findtext('bass/bass-step')=='F'
        assert hs.findtext('bass/bass-alter')=='1'
        assert new.findtext('.//accidental')=='flat'
        assert b'D/F' in r.svg
    assert ET.fromstring(r.svg).tag.endswith('svg')
    assert ET.fromstring(r.staff_svg).tag.endswith('svg')

def test_reject_chord_polyphony_not_flattened():
    chord=SCORE.replace(b'<note id="second">',b'<note id="second"><chord/>')
    with pytest.raises(ValueError,match='monophonic'):
        j.build(chord)
    with pytest.raises(ValueError,match='Unsupported melody notation'):
        j.build(SCORE.replace(b'<note id="first">',b'<note id="first"><time-modification/>'))


def test_native_note_identity_is_preserved_without_admitting_arbitrary_markings():
    meta=b'<notations><other-notation type="single">{"contract":"musicxml-n1-b-1","note_id":"a","role":"unknown","velocity":80,"voice_id":1}</other-notation></notations>'
    source=SCORE.replace(b'<type>eighth</type></note>',b'<type>eighth</type>'+meta+b'</note>',1)
    changed=ET.fromstring(j.build(source,'D').musicxml)
    assert changed.findtext('.//other-notation')==ET.fromstring(meta).findtext('other-notation')
    with pytest.raises(ValueError,match='Unsupported melody notation'):
        j.build(source.replace(b'musicxml-n1-b-1',b'unrecognized-contract'))
