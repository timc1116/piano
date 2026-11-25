def test_same_role_local_piano_chord_shares_stem_without_moving_notes(tmp_path):
    from piano_assistant import local_notation
    from piano_assistant.local_score import local_xml
    from piano_assistant.musicxml_io import read_musicxml_structure
    import json
    phrases=((60,0,1),(64,0,1),(67,0,0.5),(65,1,1.5),(69,1,2),(70,2,4),(74,2,4))
    notes=[dict(id=str(i),pitch=p,start=start,end=end,velocity=70+i)
           for i,(p,start,end) in enumerate(phrases)]
    piece=dict(piece_id='stem-qa',version_id='stem-qa',notes=notes)
    ids=[n['id'] for n in notes]
    doc=local_notation.blank(piece,list(range(7)),ids)
    doc=local_notation.update(piece,doc,'first',0)
    doc=local_notation.update(piece,doc,'voice',[ids,'\u65cb\u5f8b'])
    doc=local_notation.update(piece,doc,'confirm',None)
    xml=tmp_path/'shared-stems.musicxml'
    local_xml(piece,doc,xml)
    import xml.etree.ElementTree as ET
    score=ET.parse(xml)
    tagged=[]
    for note in score.findall('.//note[pitch]'):
        source=json.loads(note.findtext('notations/other-notation'))['note_id']
        tagged.append((source,note.find('chord') is not None,tuple(t.get('type') for t in note.findall('tie'))))
    assert ('1',True,()) in tagged and ('2',False,()) in tagged
    assert ('6',True,('start',)) in tagged and ('6',True,('stop',)) in tagged
    actual={n['id']:(n['pitch'],n['start'],n['start']+n['duration'],n['velocity'])
            for n in read_musicxml_structure(xml)['notes']}
    assert actual=={n['id']:(n['pitch'],n['start'],n['end'],n['velocity']) for n in notes}

def test_compound_meter_cross_bar_chord_and_later_independent_reattack(tmp_path):
    from piano_assistant import local_notation
    from piano_assistant.local_score import local_xml
    from piano_assistant.musicxml_io import read_musicxml_structure
    import json
    import xml.etree.ElementTree as ET
    # Six half-second eighths per bar: first line sustains across t=3.
    events=((50,2.5,3.5),(53,2.5,3.5),(57,2.5,2.75),(50,4,4.5))
    notes=[dict(id=str(i),pitch=p,start=a,end=b,velocity=75+i) for i,(p,a,b) in enumerate(events)]
    piece=dict(piece_id='compound-stem',version_id='original',notes=notes)
    ids=[n['id'] for n in notes]
    doc=local_notation.blank(piece,[i/2 for i in range(13)],ids)
    doc=local_notation.update(piece,doc,'meter',6)
    doc=local_notation.update(piece,doc,'unit',8)
    doc=local_notation.update(piece,doc,'first',0)
    doc=local_notation.update(piece,doc,'voice',[ids,'\u65cb\u5f8b'])
    doc=local_notation.update(piece,doc,'confirm',None)
    path=tmp_path/'shared-stems-6-8.musicxml'
    local_xml(piece,doc,path)
    xml=ET.parse(path)
    assert (xml.findtext('.//time/beats'),xml.findtext('.//time/beat-type'))==('6','8')
    score={}
    for m in xml.findall('part/measure'):
        for n in m.findall('note[pitch]'):
            key=(m.get('number'),json.loads(n.findtext('notations/other-notation'))['note_id'])
            score[key]=n.find('chord') is not None,[t.get('type') for t in n.findall('tie')]
    assert score['1','0']==(False,['start']) and score['1','1']==(True,['start'])
    assert score['2','0']==(False,['stop']) and score['2','1']==(True,['stop'])
    assert score['1','2']==(False,[]) and score['2','3']==(False,[])
    actual={n['id']:(n['pitch'],n['start'],n['duration'],n['velocity']) for n in read_musicxml_structure(path)['notes']}
    expected={str(i):(p,a,b-a,75+i) for i,(p,a,b) in enumerate(events)}
    assert actual==expected
