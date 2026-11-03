import copy
import io
import json
from threading import Event
import time

import mido
import pytest

from piano_assistant.climax import (Cancelled, RuleClimaxGenerator, bind_source, edit_document,
                                    save_revision, validate_document)
from piano_assistant.climax_midi import export_bytes, import_arranged_midi, read_midi, source_bytes
from piano_assistant.climax_job import ClimaxJob
from piano_assistant.midi_io import import_midi


@pytest.fixture
def source(tmp_path):
    midi=mido.MidiFile(type=1,ticks_per_beat=960)
    meta=mido.MidiTrack([mido.MetaMessage('set_tempo',tempo=500000),
        mido.MetaMessage('time_signature',numerator=3,denominator=4),
        mido.MetaMessage('set_tempo',tempo=700000,time=960*12),
        mido.MetaMessage('set_tempo',tempo=900000,time=960*12)])
    piano=mido.MidiTrack([mido.Message('program_change',program=0,channel=3)])
    events=[]
    for i in range(12):
        chord=([48,60,64,67],[45,60,64,69],[53,60,65,69],[43,59,62,67])[i%4]
        for p in chord:
            events.extend([(i*2880,mido.Message('note_on',channel=3,note=p,velocity=70)),
                           (i*2880+2300,mido.Message('note_off',channel=3,note=p))])
    events.extend([(0,mido.Message('control_change',channel=3,control=64,value=100)),
                   (34000,mido.Message('control_change',channel=3,control=64,value=0)),
                   (300,mido.Message('pitchwheel',channel=3,pitch=100)),
                   (900,mido.Message('pitchwheel',channel=3,pitch=0))])
    tick=0
    for t,msg in sorted(events,key=lambda p:p[0]):
        piano.append(msg.copy(time=t-tick));tick=t
    midi.tracks=[meta,piano]
    path=tmp_path/'source.mid';midi.save(path)
    return bind_source(import_midi(path),path.read_bytes())


def generated(source,mood='warm'):
    return RuleClimaxGenerator().generate(source,6,14,mood)


def test_preserve_original_tracks_tempo_pedal_and_pitch_bend(source,tmp_path):
    doc=generated(source)
    assert len(doc['analysis']['tonal_context']['evaluated_keys'])==24
    assert doc['analysis']['tonal_context']['confirmed'] is False
    assert any(w['pedal_note_ids'] for w in doc['analysis']['windows'])
    before,_=read_midi(source_bytes(doc))
    encoded=export_bytes(doc)
    after,_=read_midi(encoded)
    assert before.ticks_per_beat==after.ticks_per_beat
    assert [[m.dict() for m in t] for t in before.tracks]==[[m.dict() for m in t] for t in after.tracks[:len(before.tracks)]]
    path=tmp_path/'result.mid';path.write_bytes(encoded)
    restored=import_arranged_midi(path)
    assert source_bytes(restored)==source_bytes(doc)
    for a,b in zip(doc['tracks'],restored['tracks']):
        assert (a['id'],a['channel'],a['program'])==(b['id'],b['channel'],b['program'])
        aa=sorted(a['notes'],key=lambda n:(n['start'],n['pitch']))
        bb=sorted(b['notes'],key=lambda n:(n['start'],n['pitch']))
        assert len(aa)==len(bb)
        for x,y in zip(aa,bb):
            assert (x['id'],x['pitch'],x['velocity'])==(y['id'],y['pitch'],y['velocity'])
            assert abs(x['start']-y['start'])<.001
            assert abs(x['end']-y['end'])<.001


def test_dense_bass_not_doubled_and_unknown_meter_omits_drums(source):
    dense=copy.deepcopy(source)
    # Existing density is > .65 low notes/second for this test's selected context.
    doc=generated(dense,'driving')
    for w in doc['analysis']['windows']:
        for t in doc['tracks']:
            if t['role']=='bass_support' and w['low_density']>.4:
                assert not any(w['start']<=n['start']<w['end'] for n in t['notes'])
    dense['piece']['meter']={'status':'unknown','value':None}
    from piano_assistant.climax_midi import canonical,digest
    dense['piece_sha256']=digest(canonical(dense['piece']))
    doc=generated(dense,'driving')
    assert not any(t['is_drum'] for t in doc['tracks'])
    assert 'unknown_meter' in doc['selection']['timing_basis']


def test_independent_note_edit_save_and_regenerate_keep_old_version(source,tmp_path):
    doc=generated(source)
    before=copy.deepcopy(doc)
    track=doc['tracks'][0]
    note=track['notes'][0]
    edited=edit_document(doc,track['id'],note_id=note['id'],changes={'velocity':30})
    assert doc==before
    assert edited['source']==doc['source']
    assert edited['tracks'][0]['notes'][0]['velocity']==30
    path=save_revision(edited,tmp_path/'versions')
    assert json.loads(path.read_text())==edited
    new=generated(source)
    assert new['id']!=edited['id']
    assert json.loads(path.read_text())==edited


@pytest.mark.parametrize('change',[{'start':-1},{'end':200},{'pitch':120},{'velocity':0},{'velocity':True}])
def test_invalid_edits_leave_document_unchanged(source,change):
    doc=generated(source);before=copy.deepcopy(doc)
    with pytest.raises(ValueError):
        edit_document(doc,doc['tracks'][0]['id'],note_id=doc['tracks'][0]['notes'][0]['id'],changes=change)
    assert doc==before


def test_source_tamper_and_channel_collision_rejected(source):
    doc=generated(source)
    doc['tracks'][0]['channel']=3
    with pytest.raises(ValueError,match='collision'):
        validate_document(doc)
    doc=generated(source)
    doc['source']['piece']['notes'][0]['pitch']+=1
    with pytest.raises(ValueError,match='analysis changed'):
        validate_document(doc)


def test_cancel_and_worker_failure_leave_no_saved_result(source):
    cancelled=Event();cancelled.set()
    with pytest.raises(Cancelled):
        RuleClimaxGenerator().generate(source,6,14,cancel=cancelled)
    job=ClimaxJob(lambda cancel,progress:1/0).start()
    job.thread.join(3)
    assert job.drain()[0][0]=='error'


def test_external_edit_roundtrip_and_source_edit_refusal(source,tmp_path):
    doc=generated(source)
    midi,_=read_midi(export_bytes(doc))
    count=len(read_midi(source_bytes(doc))[0].tracks)
    for msg in midi.tracks[count]:
        if msg.type=='note_on':
            msg.velocity=33
            break
    path=tmp_path/'edited.mid';midi.save(path)
    restored=import_arranged_midi(path)
    assert any(n['velocity']==33 for n in restored['tracks'][0]['notes'])
    midi.tracks[0][0].tempo+=10
    midi.save(path)
    with pytest.raises(ValueError,match='Original piano'):
        import_arranged_midi(path)


def test_render_missing_soundfont_is_explicit_and_atomic(source,tmp_path):
    from piano_assistant.climax_render import render_comparison
    with pytest.raises(ValueError,match='FluidSynth'):
        render_comparison(generated(source),tmp_path/'out',executable=tmp_path/'missing.exe')
    assert not (tmp_path/'out').exists()


def test_added_tempo_cannot_change_preserved_piano_timing(source,tmp_path):
    doc=generated(source)
    midi,_=read_midi(export_bytes(doc))
    midi.tracks[-1].insert(0,mido.MetaMessage('set_tempo',tempo=123456))
    path=tmp_path/'tempo-tamper.mid';midi.save(path)
    with pytest.raises(ValueError,match='must not override'):
        import_arranged_midi(path)


def test_drums_use_channel_ten_and_survive_roundtrip(source,tmp_path):
    doc=generated(source,'driving')
    drums=[t for t in doc['tracks'] if t['is_drum']]
    assert drums and all(t['channel']==9 for t in drums)
    path=tmp_path/'drums.mid';path.write_bytes(export_bytes(doc))
    restored=import_arranged_midi(path)
    assert [(t['id'],len(t['notes'])) for t in restored['tracks'] if t['is_drum']]==[(t['id'],len(t['notes'])) for t in drums]


def test_slow_sparse_midi_and_no_model_dependency(tmp_path):
    midi=mido.MidiFile(ticks_per_beat=960)
    midi.tracks=[mido.MidiTrack([mido.MetaMessage('set_tempo',tempo=1500000),
        mido.MetaMessage('time_signature',numerator=3,denominator=4),
        mido.Message('program_change',program=0),
        mido.Message('note_on',note=60,velocity=60),
        mido.Message('note_off',note=60,time=1920),
        mido.Message('note_on',note=64,velocity=55,time=960),
        mido.Message('note_off',note=64,time=1920),
        mido.Message('note_on',note=67,velocity=60,time=960),
        mido.Message('note_off',note=67,time=1920)])]
    path=tmp_path/'slow.mid';midi.save(path)
    src=bind_source(import_midi(path),path.read_bytes())
    doc=RuleClimaxGenerator().generate(src,3,9,'tender')
    assert doc['tracks'] and not any(t['is_drum'] for t in doc['tracks'])
    assert doc['source']==src
    assert max(len(t['notes']) for t in doc['tracks'])<30


def test_cancel_during_analysis_and_failed_save_are_non_destructive(source,tmp_path):
    stop=Event()
    with pytest.raises(Cancelled):
        RuleClimaxGenerator().generate(source,6,14,cancel=stop,progress=lambda message:stop.set())
    doc=generated(source);before=copy.deepcopy(doc)
    path=tmp_path/'not-a-directory';path.write_text('keep')
    with pytest.raises(OSError):
        save_revision(doc,path)
    assert path.read_text()=='keep' and doc==before
