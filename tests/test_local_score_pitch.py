"""Anchor local concert pitch and engraved line/space to an independent treble-clef fixture."""
import json
import re
import xml.etree.ElementTree as ET

import pytest

from piano_assistant import local_notation
from piano_assistant.local_score import local_xml
from piano_assistant.score_view import MUSESCORE, run_process
from piano_assistant.workspace_score import generate_score, transpose_score_xml
from piano_assistant.musicxml_io import read_musicxml_structure


@pytest.fixture
def confirmed_phrase():
    # A#4 starts on beat three and sustains into the second 3/4 bar.
    notes = [dict(id=str(i), pitch=pitch, start=start, end=end, velocity=75)
             for i, (pitch, start, end) in enumerate([
                 (63, 0, 1), (68, 1, 2), (70, 2, 4), (71, 4, 5), (73, 5, 6)])]
    piece = dict(piece_id='phrase', version_id='original', notes=notes)
    ids = [n['id'] for n in notes]
    doc = local_notation.blank(piece, list(range(7)), ids)
    doc = local_notation.update(piece, doc, 'first', 0)
    doc = local_notation.update(piece, doc, 'voice', [ids, '旋律'])
    doc = local_notation.update(piece, doc, 'confirm', None)
    return piece, doc


@pytest.fixture
def local_phrase(tmp_path, confirmed_phrase):
    piece, doc = confirmed_phrase
    path = tmp_path / 'phrase.musicxml'
    local_xml(piece, doc, path)
    return path


def test_local_written_pitch_and_ties(local_phrase):
    score = ET.parse(local_phrase)
    clef = score.find('.//clef')
    assert (clef.findtext('sign'), clef.findtext('line')) == ('G', '2')
    assert clef.find('clef-octave-change') is None and score.find('.//transpose') is None
    written = []
    for note in score.findall('.//note[pitch]'):
        source = json.loads(note.findtext('notations/other-notation'))['note_id']
        written.append((source, note.findtext('pitch/step'), int(note.findtext('pitch/alter', '0')),
                        int(note.findtext('pitch/octave')), [t.get('type') for t in note.findall('tie')]))
    assert written == [('0', 'D', 1, 4, []), ('1', 'G', 1, 4, []),
                       ('2', 'A', 1, 4, ['start']), ('2', 'A', 1, 4, ['stop']),
                       ('3', 'B', 0, 4, []), ('4', 'C', 1, 5, [])]


@pytest.mark.parametrize('offset', [-12, -1, 0, 1, 12])
def test_transpose_preserves_score_structure(local_phrase, tmp_path, offset):
    original = local_phrase.read_bytes()
    shifted = tmp_path / 'shifted.musicxml'
    shifted.write_bytes(transpose_score_xml(original, offset))
    expected = read_musicxml_structure(local_phrase)
    for note in expected['notes']:
        note['pitch'] += offset
    assert read_musicxml_structure(shifted) == expected
    assert ET.parse(shifted).find('.//key') is None
    if offset == 0:
        assert shifted.read_bytes() == original


@pytest.mark.parametrize('offset', [-43, 36])
def test_transpose_blocks_out_of_piano_range(local_phrase, offset):
    with pytest.raises(ValueError, match='钢琴音域'):
        transpose_score_xml(local_phrase.read_bytes(), offset)


def test_transpose_confirmed_signature_and_octave(local_phrase):
    tree = ET.parse(local_phrase)
    key = ET.SubElement(tree.find('.//attributes'), 'key')
    ET.SubElement(key, 'fifths').text = '2'
    ET.SubElement(key, 'mode').text = 'minor'
    shifted = ET.fromstring(transpose_score_xml(ET.tostring(tree.getroot()), -1))
    assert shifted.findtext('.//key/fifths') == '-5'
    assert shifted.findtext('.//key/mode') == 'minor'
    # B4 becomes Bb4, C#5 becomes C5.
    pitches = shifted.findall('.//note/pitch')
    assert (pitches[-2].findtext('step'), pitches[-2].findtext('alter'), pitches[-2].findtext('octave')) == ('B', '-1', '4')
    assert pitches[-1].findtext('step') == 'C' and pitches[-1].findtext('octave') == '5'


@pytest.mark.parametrize('confirmed', [False, True])
def test_generate_uses_only_confirmed_signature(confirmed_phrase, tmp_path, monkeypatch, confirmed):
    piece, doc = confirmed_phrase
    doc['key_signature'] = dict(status='candidate', fifths=-4)
    if confirmed:
        piece['key_signature'] = dict(status='user_confirmed', fifths=2, mode='minor')
    monkeypatch.setattr('piano_assistant.workspace_score.render_musicxml', lambda path, dpi: [])
    base = generate_score(piece, tmp_path, doc)
    try:
        shifted = base.shifted(-1)
        try:
            xml = ET.fromstring(shifted.xml)
            assert xml.findtext('.//key/fifths') == ('-5' if confirmed else None)
            assert xml.findtext('.//key/mode') == ('minor' if confirmed else None)
            assert shifted.original_xml == base.xml
        finally:
            shifted.folder.cleanup()
    finally:
        base.folder.cleanup()


@pytest.mark.skipif(not MUSESCORE.is_file(), reason='requires installed MuseScore 3 engraver')
def test_local_engraved_staff_positions(local_phrase, tmp_path):
    run_process([MUSESCORE, '-o', tmp_path / 'geometry.svg', local_phrase], timeout=60)
    page, = tmp_path.glob('geometry*.svg')
    svg = ET.parse(page)
    lines = sorted({float(el.get('points').split()[0].split(',')[1])
                    for el in svg.findall(".//*[@class='StaffLines']")})
    assert len(lines) == 5
    half_space = (lines[-1] - lines[0]) / 8
    heads = []
    for el in svg.findall(".//*[@class='Note']"):
        # MuseScore 3 writes notehead outlines as absolute Bezier coordinates.
        points = re.findall(r'([-\d.]+),([-\d.]+)', el.get('d'))
        xs, ys = zip(*[(float(x), float(y)) for x, y in points])
        center_y = (min(ys) + max(ys)) / 2
        heads.append((min(xs), (lines[-1] - center_y) / half_space))
    positions = [step for _, step in sorted(heads)]
    # Measured from bottom line E4. Both halves of the tie must occupy space 2.
    assert positions == pytest.approx([-1, 2, 3, 3, 4, 5], abs=0.2)
