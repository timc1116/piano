from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

from piano_assistant.score_remeter import remeter


def _eighths():
    root = ET.fromstring('''<score-partwise version="4.0"><part id="P1"><measure number="1">
      <attributes><divisions>8</divisions><time><beats>3</beats><beat-type>4</beat-type></time></attributes>
      <direction><direction-type><metronome><beat-unit>quarter</beat-unit><per-minute>90</per-minute></metronome></direction-type><sound tempo="90"/></direction>
      <direction><direction-type><pedal type="start"/></direction-type></direction>
      </measure></part></score-partwise>''')
    m = root.find('part/measure')
    for index in range(6):
        n = ET.fromstring(f'''<note id="n{index}"><pitch><step>C</step><octave>4</octave></pitch>
                            <duration>4</duration><voice>1</voice><type>eighth</type></note>''')
        m.append(n)
    return ET.tostring(root)


def _shape(xml):
    root = ET.fromstring(xml)
    for parent in root.iter():
        for child in list(parent):
            if child.tag in ('beam', 'time', 'metronome'):
                parent.remove(child)
    return ET.tostring(root)


def _show(xml):
    t = ET.fromstring(xml)
    return (
        tuple((x.findtext('beats'), x.findtext('beat-type')) for x in t.findall('.//time')),
        tuple(x.text for x in t.findall('.//beam[@number="1"]')),
        t.findtext('.//beat-unit'), len(t.findall('.//beat-unit-dot')), t.findtext('.//per-minute'),
    )


def test_regroup_compound_and_back_without_touching_timing_and_pedal():
    a = _eighths()
    b = remeter(a, 6)
    c = remeter(b, 3)
    assert _shape(a) == _shape(b) == _shape(c)
    assert _show(b) == ((('6', '8'),), ('begin', 'continue', 'end')*2, 'quarter', 1, '60')
    assert _show(c) == ((('3', '4'),), ('begin', 'end')*3, 'quarter', 0, '90')
    assert remeter(a, 3) == a and remeter(b, 6) == b


def test_no_new_beams_across_rest_or_for_unsupported_tuplet():
    a = _eighths().replace(
        b'<pitch><step>C</step><octave>4</octave></pitch>',
        b'<rest/>', 1).replace(b'<type>eighth</type>', b'<type>eighth</type><time-modification/>', 1)
    b = remeter(a, 6)
    root = ET.fromstring(b)
    assert root.find('.//note[@id="n0"]/beam') is None
    assert root.findtext('.//note[@id="n1"]/beam') == 'begin'
    assert root.findtext('.//note[@id="n2"]/beam') == 'end'
    assert _shape(a) == _shape(b)


def test_reject_mixed_unsupported_and_nonpartwise_scores():
    with pytest.raises(ValueError, match='Unsupported source meter'):
        remeter(_eighths().replace(b'<beats>3</beats>', b'<beats>4</beats>'), 6)
    with pytest.raises(ValueError, match='Unsupported target meter'):
        remeter(_eighths(), 4)
    with pytest.raises(ValueError, match='partwise'):
        remeter(b'<score-timewise/>', 6)
