import copy
from threading import Event

import pytest

from piano_assistant.climax import Cancelled,edit_document,save_revision
from piano_assistant.climax_countermelody import CountermelodyGenerator,validate_plan,plan_backend
from piano_assistant.climax_midi import export_bytes,import_arranged_midi,source_bytes,read_midi,canonical,digest
from tests.test_climax import source


@pytest.fixture
def counter_plan(source):
    refs=[{k:n[k] for k in ('id','pitch','start')} for n in source['piece']['notes'][:3]]
    events=[]
    for i,(a,b,p) in enumerate([(4.,4.9,71),(5.,5.9,72),(6.,7.5,71),(8.,9.8,76),(10.,10.9,75),(11.,12.5,73),(13.,14.5,71)]):
        events.append(dict(id=str(i),pitch=p,start=a,end=b,velocity=55,reason='fixture music',timing_basis='fixture timing'))
    events[1]['resolution']=dict(type='neighbor',target='2')
    events[3]['function']='apex'
    events[4]['resolution']=dict(type='passing',target='5')
    return dict(schema='climax-countermelody-plan-1',source_midi_sha256=source['midi_sha256'],source_piece_sha256=source['piece_sha256'],
        selection=dict(start=6.,end=14.,context_start=2.,context_end=20.,timing_basis='fixture'),
        review=dict(status='provisional_audition',generation_authorized=True,evidence='fixture authorized counter melody'),
        apex=8.,intent='fixture',timing=dict(status='unknown'),
        motives=[dict(id='turn',source_notes=refs,interpretation='fixture',uncertainty='fixture candidate')],
        harmony=[dict(start=2.,end=20.,pcs=[11,4,1],label='fixture')],
        rests=[dict(start=2.,end=4.,reason='piano call'),dict(start=14.5,end=20.,reason='handoff')],
        phrases=[dict(id='line',start=4.,end=15.,role='answer',piano_role='call',entry_reason='answer',exit_reason='handoff',
            contour='turn and arch',transformation='fixture',motive_id='turn',events=events,
            expression=[dict(time=4.,value=40),dict(time=8.,value=70),dict(time=15.,value=0)])])


def test_countermelody_keeps_nonchord_tones_and_source(source,counter_plan,tmp_path):
    before=copy.deepcopy(source);plan_copy=copy.deepcopy(counter_plan)
    doc=CountermelodyGenerator().generate(source,counter_plan)
    assert source==before and counter_plan==plan_copy
    track=doc['tracks'][0]
    assert track['program']==40 and track['polyphony']==1 and track['role']=='countermelody'
    assert [n['pitch'] for n in track['notes']]==[71,72,71,76,75,73,71]
    assert doc['plan_sha256']==digest(canonical(counter_plan))
    assert doc['phrase_plan']==counter_plan
    path=tmp_path/'counter.mid';path.write_bytes(export_bytes(doc))
    back=import_arranged_midi(path)
    assert source_bytes(back)==source_bytes(doc) and back['phrase_plan']==counter_plan
    original,_=read_midi(source_bytes(doc));out,_=read_midi(path.read_bytes())
    assert [[m.dict() for m in t] for t in original.tracks]==[[m.dict() for m in t] for t in out.tracks[:len(original.tracks)]]
    assert len(back['tracks'][0]['notes'])==len(track['notes'])
    for a,b in zip(track['notes'],back['tracks'][0]['notes']):
        assert a['id']==b['id'] and a['pitch']==b['pitch']
        assert abs(a['start']-b['start'])<.002 and abs(a['end']-b['end'])<.002


@pytest.mark.parametrize('bad',['source','motive','authorization','resolution','preparation','fake_apex','overlap','rest','unknown','mid_note_change'])
def test_plan_errors_do_not_touch_source(source,counter_plan,bad):
    before=copy.deepcopy(source);events=counter_plan['phrases'][0]['events']
    if bad=='source':counter_plan['source_midi_sha256']='wrong'
    elif bad=='motive':counter_plan['motives'][0]['source_notes'][0]['pitch']+=1
    elif bad=='authorization':counter_plan['review']['generation_authorized']=False
    elif bad=='resolution':events[1]['resolution']['target']='3'
    elif bad=='preparation':events[0]['pitch']=76
    elif bad=='fake_apex':counter_plan['apex']=8.1
    elif bad=='overlap':events[0]['end']=5.1
    elif bad=='rest':counter_plan['rests'][0]['end']=4.5
    elif bad=='unknown':counter_plan['harmony'][0]['pcs']=[]
    else:
        counter_plan['harmony'][0]['end']=4.5
        counter_plan['harmony'].append(dict(start=4.5,end=20.,pcs=[4,1],label='fixture change'))
    with pytest.raises(ValueError):CountermelodyGenerator().generate(source,counter_plan)
    assert source==before


def test_anticipation_must_reach_target_harmony(source,counter_plan):
    counter_plan['harmony']=[dict(start=2.,end=4.5,pcs=[4,1],label='first'),dict(start=4.5,end=20.,pcs=[11,4,1],label='second')]
    first=counter_plan['phrases'][0]['events'][0]
    first['resolution']=dict(type='anticipation',time=4.5)
    validate_plan(counter_plan,source)
    first['end']=4.4
    with pytest.raises(ValueError,match='Anticipation'):validate_plan(counter_plan,source)


def test_cancel_failure_regenerate_and_dispatch(source,counter_plan,tmp_path):
    doc=CountermelodyGenerator().generate(source,counter_plan)
    track=doc['tracks'][0]
    edited=edit_document(doc,track['id'],note_id=track['notes'][0]['id'],changes={'velocity':30})
    path=save_revision(edited,tmp_path/'versions');snapshot=path.read_bytes()
    stop=Event()
    def cancel_on_phrase(message):
        if '按已写乐句' in message:stop.set()
    with pytest.raises(Cancelled):CountermelodyGenerator().generate(source,counter_plan,cancel=stop,progress=cancel_on_phrase,baseline=edited)
    generated=CountermelodyGenerator().generate(source,counter_plan,baseline=edited)
    assert generated['id']!=edited['id'] and generated['baseline']['sha256']==digest(canonical(edited))
    assert path.read_bytes()==snapshot and edited['tracks'][0]['notes'][0]['velocity']==30
    generator,validator=plan_backend(counter_plan)
    assert generator is CountermelodyGenerator and validator is validate_plan
    assert plan_backend(dict(schema='climax-string-plan-1'))[0].__name__=='PhraseStringGenerator'
    with pytest.raises(ValueError):plan_backend(dict(schema='unknown'))
    with pytest.raises(ValueError):validate_plan(counter_plan,source,6,13)
    block=tmp_path/'blocked';block.write_text('keep')
    with pytest.raises(OSError):save_revision(generated,block)
    assert block.read_text()=='keep' and path.read_bytes()==snapshot


def test_score_edit_really_changes_generation(source,counter_plan):
    old=CountermelodyGenerator().generate(source,counter_plan)
    counter_plan['phrases'][0]['events'][-1]['pitch']=76
    new=CountermelodyGenerator().generate(source,counter_plan)
    assert old['tracks'][0]['notes'][-1]['pitch']!=new['tracks'][0]['notes'][-1]['pitch']
