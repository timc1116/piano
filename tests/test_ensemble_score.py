import copy
import io
import json
import xml.etree.ElementTree as ET

import mido
import pytest

from piano_assistant.climax import bind_source, save_revision
from piano_assistant.climax_midi import export_bytes, import_arranged_midi
from piano_assistant.ensemble_score import score_tree, export_score, DRUMS
from piano_assistant.midi_io import export_midi
from tests.test_musicxml_io import notation_piece


def sample(tmp_path, kind='ensemble'):
    piece = notation_piece()
    piece['duration_seconds'] = 8.0
    piece['notes'].append(dict(id='rh-return', pitch=72, start=5.5, end=6.5, velocity=80))
    piece['annotations']['notes'].append(dict(note_id='rh-return', locked=False,
        hand=dict(value='right', status='user_confirmed'), role=dict(value='melody', status='user_confirmed')))
    if kind == 'empty':
        piece['notes'] = []; piece['annotations']['notes'] = []
    path = tmp_path/'source.mid'
    export_midi(piece, path)
    doc = dict(schema='piano-climax-1', id='score-'+kind, revision=0, parent_revision=None,
        source=bind_source(piece, path.read_bytes()),
        selection=dict(start=0, end=8, context_start=0, context_end=8),
        generator='synthetic-score-fixture', mood=dict(requested='auto', effective='warm'),
        analysis={}, plan=[], warnings=[], tracks=[])
    for i, (name, program, channel, notes) in enumerate([
        ('Violin', 40, 1, [(69, 0, 1), (71, 5.5, 6.5)]),
        ('Guitar', 24, 2, [(60, 0, 1), (64, 0, 1)]),
        ('Flute', 73, 3, [(76, 2, 3)]),
        ('Drums', 0, 9, [(36, 0, .5), (38, 0, .5), (42, 0, .5), (42, 2, 2.5)])]):
        if kind in ('piano', 'empty') or (kind == 'melody' and i > 0): notes=[]
        doc['tracks'].append(dict(id='track-'+str(i), name=name, role='fixture', program=program,
            bank_msb=0, bank_lsb=0, channel=channel, is_drum=channel==9, gain_db=0, pan=0,
            muted=False, range=[0, 127], polyphony=8, articulation='sustained-gm', controllers=[],
            notes=[dict(id='n%d-%d'%(i,j), pitch=p,start=a,end=b,velocity=70) for j,(p,a,b) in enumerate(notes)]))
    return doc


def read_segments(root):
    """Independent cursor/tie reader, including percussion identity and chord timing."""
    found = {}
    for part in root.findall('part'):
        routes = {i.get('id'): int(i.findtext('midi-unpitched'))-1
                  for i in root.findall("./part-list/score-part[@id='%s']/midi-instrument"%part.get('id'))
                  if i.find('midi-unpitched') is not None}
        absolute = 0
        for measure in part.findall('measure'):
            cursor = maximum = last = 0
            for node in measure:
                if node.tag == 'backup': cursor -= int(node.findtext('duration'))
                if node.tag != 'note': continue
                duration = int(node.findtext('duration'))
                start = last if node.find('chord') is not None else cursor
                if node.find('chord') is None:
                    last = start; cursor += duration
                maximum = max(maximum, start+duration)
                if node.find('rest') is not None: continue
                meta = json.loads(node.findtext('notations/other-notation'))
                key = (meta['track_id'], meta['note_id'])
                if node.find('unpitched') is not None:
                    pitch = routes[node.find('instrument').get('id')]
                else:
                    pitch = (int(node.findtext('pitch/octave'))+1)*12 + dict(C=0,D=2,E=4,F=5,G=7,A=9,B=11)[node.findtext('pitch/step')] + int(node.findtext('pitch/alter') or 0)
                a,b = absolute+start, absolute+start+duration
                if key in found:
                    assert found[key][2] == a
                    assert node.find("tie[@type='stop']") is not None
                    found[key] = (pitch, found[key][1], b)
                else:
                    found[key] = (pitch,a,b)
            absolute += maximum
    return found


@pytest.mark.parametrize('kind,parts', [('piano',1),('melody',2),('ensemble',5),('empty',0)])
def test_exact_events_rests_ties_and_roundtrip(tmp_path, kind, parts):
    doc = sample(tmp_path,kind)
    before=copy.deepcopy(doc)
    root = score_tree(doc).getroot()
    assert len(root.findall('part')) == parts
    expected = {('source-piano', n['id']):(n['pitch'], round(n['start']*1920), round(n['end']*1920)) for n in doc['source']['piece']['notes']}
    expected.update({(t['id'],n['id']):(n['pitch'],round(n['start']*1920),round(n['end']*1920)) for t in doc['tracks'] for n in t['notes']})
    assert read_segments(root) == expected
    assert doc == before
    if parts:
        assert root.find("part/measure/attributes/staves").text == '2'
        assert root.findall('.//rest')
        assert root.findall(".//tie[@type='start']")
    path=tmp_path/'score.musicxml'
    if parts:
        export_score(doc,path)
        assert read_segments(ET.parse(path).getroot()) == expected
    else:
        with pytest.raises(ValueError, match='全曲无音符'): export_score(doc,path)
        assert not path.exists()
    saved=save_revision(doc,tmp_path/'versions')
    assert json.loads(saved.read_text()) == doc
    mid=tmp_path/'arranged.mid'; mid.write_bytes(export_bytes(doc))
    restored=import_arranged_midi(mid)
    assert read_segments(score_tree(restored).getroot()) == expected


def test_reject_unsupported_and_no_partial_file(tmp_path):
    doc=sample(tmp_path)
    doc['tracks'][-1]['notes'][0]['pitch']=37
    target=tmp_path/'bad.musicxml'
    with pytest.raises(ValueError,match='鼓件'): export_score(doc,target)
    assert not target.exists()
    doc=sample(tmp_path)
    doc['tracks'][0]['notes'][0]['end']=.501
    with pytest.raises(ValueError,match='grid'): score_tree(doc)


def test_simultaneous_unequal_durations_and_empty_staff(tmp_path):
    doc=sample(tmp_path)
    doc['tracks'][-1]['notes'][0]['end']=1
    root=score_tree(doc).getroot()
    assert len(read_segments(root)) == sum(len(t['notes']) for t in doc['tracks'])+len(doc['source']['piece']['notes'])
    assert len(root.findall("./part[@id='P5']/measure[1]/backup")) == 1
