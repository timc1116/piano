"""Offline tests of candidate binding, part identity, and selective export."""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import os
import wave
import xml.etree.ElementTree as ET

import pretty_midi
import pytest

from piano_assistant import candidate_score as cs, duet_review as duet


def wav(path, level):
    with wave.open(str(path),'wb') as f:
        f.setparams((1,2,8000,0,'NONE','PCM'))
        f.writeframes(bytes((level,0))*32000)
    return path


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def profile(tmp_path):
    cover=wav(tmp_path/'Cover.wav',1)
    row={'id':digest(cover),'songId':'receipt-A','path':str(cover),'duration':4.}
    source={'schema':cs.SCHEMA,'candidate':row['id'],'song':row['songId'],
            'title':'Synthetic trio','meter':4,'beats':[0,1,2,3,4], 'tracks':[]}
    for index,(name,label,program,pitch) in enumerate((('keys','Grand',0,72),
                   ('lead','Strings',40,67),('flute','Flute',73,76),('echo','Strings',40,80),
                   ('empty','Empty',73,None))):
        audio=wav(tmp_path/(name+'.wav'),index+2)
        mid=tmp_path/(name+'.mid')
        data=pretty_midi.PrettyMIDI()
        part=pretty_midi.Instrument(program)
        if pitch is not None:
            part.notes.append(pretty_midi.Note(start=.5,end=1.5,pitch=pitch,velocity=81))
        if program==0:
            part.notes.append(pretty_midi.Note(start=.5,end=1.5,pitch=40,velocity=70))
            part.control_changes.extend([pretty_midi.ControlChange(64,127,.25),
                                         pretty_midi.ControlChange(64,0,1.75)])
        data.instruments.append(part)
        data.write(str(mid))
        source['tracks'].append(dict(id=name,label=label,program=program,kind='isolated',
                                     path=audio.name,sha256=digest(audio),midi=mid.name,
                                     midi_sha256=digest(mid)))
    source['tracks'].extend([dict(id='missing',label='Missing',kind='missing'),
                             dict(id='combined',label='Combined',kind='combined')])
    return source,row


def result_parts(path):
    tree=ET.parse(path)
    return {p.get('id'):[(x.findtext('step'),x.findtext('alter','0'),x.findtext('octave'))
                         for x in p.findall('./measure/note/pitch')]
            for p in tree.findall('part')}


def test_candidate_identity_and_reordered_same_instrument_ids(profile,tmp_path):
    source,row=profile
    first=cs.bind_tracks(source,row,tmp_path)
    assert first['tracks']['lead']['key']!=first['tracks']['echo']['key']
    second=dict(source,tracks=list(reversed(source['tracks'])))
    again=cs.bind_tracks(second,row,tmp_path)
    for ident in first['tracks']:
        assert first['tracks'][ident]['key']==again['tracks'][ident]['key']
        assert first['tracks'][ident]['channel']==again['tracks'][ident]['channel']
    assert list(again['tracks'])==list(reversed(first['tracks']))
    with pytest.raises(ValueError,match='候选不一致'):
        cs.bind_tracks(dict(source,song='another'),row,tmp_path)
    with pytest.raises(ValueError,match='编号必须唯一'):
        cs.bind_tracks(dict(source,tracks=source['tracks']+[source['tracks'][0]]),row,tmp_path)


@pytest.mark.parametrize('include_echo', [False,True])
def test_dynamic_export_without_fabricating_bad_tracks(profile,tmp_path,monkeypatch,include_echo):
    source,row=profile
    if not include_echo:
        source=dict(source,tracks=[t for t in source['tracks'] if t['id']!='echo'])
    else:
        source=dict(source,tracks=list(reversed(source['tracks'])))
    native=os.environ.get('PIANO_NATIVE_MUSESCORE_TEST')=='1'
    if not native:
        def mock_midi(args):
            Path(args[2]).write_bytes(b'substitute for MuseScore transcode')
        monkeypatch.setattr(duet,'render_musicxml',lambda p:[p])
        monkeypatch.setattr(duet,'run_process',mock_midi)
        monkeypatch.setattr(duet,'label_midi',lambda *a,**kw:None)
    doc=cs.bind_tracks(source,row,tmp_path)
    root=tmp_path/'score'
    pages,issues=duet.generate(doc,root)
    key=lambda ident:doc['tracks'][ident]['key']
    assert issues=={key('missing'):'missing',key('combined'):'combined',key('empty'):'no_notes'}
    playable=[t['key'] for t in doc['tracks'].values() if t['key'] not in issues]
    assert list(pages)==playable+['Ensemble']
    ensemble=root/'Ensemble/Ensemble.musicxml'
    assert list(result_parts(ensemble))==playable
    for ident in playable:
        assert result_parts(root/ident/(ident+'.musicxml'))[ident]==result_parts(ensemble)[ident]
    assert len(set(ET.parse(ensemble).findall('part/measure/note[@id]')))>0
    all_ids=[x.get('id') for x in ET.parse(ensemble).findall('part/measure/note[@id]')]
    assert len(all_ids)==len(set(all_ids))
    piano=ET.parse(root/key('keys')/(key('keys')+'.musicxml'))
    assert piano.findtext('part/measure/attributes/staves')=='2'
    assert piano.findall('.//pedal')
    flute=ET.parse(root/key('flute')/(key('flute')+'.musicxml'))
    assert flute.findtext('part/measure/attributes/staves')=='1'
    assert flute.findtext('part-list/score-part/midi-instrument/midi-program')=='74'
    if include_echo:
        assert result_parts(ensemble)[key('lead')]!=result_parts(ensemble)[key('echo')]
    saved=duet.export(root,tmp_path,True,(key('flute'),),('.musicxml',),label='Selection')
    assert [p.name for p in saved.iterdir()]==[key('flute')+'.musicxml']
    if native:
        import mido
        midi=mido.MidiFile(root/'Ensemble/Ensemble.mid')
        assert len(midi.tracks)==len(playable)+2
        assert any(not msg.is_meta and msg.type=='control_change' and msg.control==64
                   for track in midi.tracks for msg in track)


def test_unreadable_track_is_individually_marked(profile,tmp_path):
    source,row=profile
    first=deepcopy(source['tracks'][0])
    first['sha256']='wrong'
    source=dict(source,tracks=[first,*source['tracks'][1:]])
    doc=cs.bind_tracks(source,row,tmp_path)
    rows=cs.score_rows(doc,{}, {})
    assert len([r for r in rows if r['status']=='分轨不可用，待校对'])==1
    assert any(r['ready'] and r['label']=='Flute' for r in rows)

def test_xml_available_when_external_renderer_cannot_launch(profile,tmp_path,monkeypatch):
    source,row=profile
    doc=cs.bind_tracks(source,row,tmp_path)
    def unavailable(_):
        raise OSError('simulated external renderer not available')
    monkeypatch.setattr(duet,'render_musicxml',unavailable)
    monkeypatch.setattr(duet,'run_process',lambda args: pytest.fail('must not request unavailable MIDI converter'))
    root=tmp_path/'score'
    available,issues=duet.generate(doc,root)
    assert len(available)==5 and all(previews==[] for previews in available.values())
    assert not list(root.glob('*/*.mid'))
    export=duet.export(root,tmp_path,True,tuple(available),('.musicxml',))
    assert len(list(export.glob('*.musicxml')))==5
    assert len(result_parts(export/'Ensemble.musicxml'))==4
