import base64
import copy
import io
import mido
import pytest
from piano_assistant.harmony_preservation import prepare,apply_pitch_proposal
from piano_assistant.climax_midi import read_midi
from tests.test_ensemble_score import sample
from piano_assistant.climax_midi import source_bytes


def fixture(tmp_path):
    d=sample(tmp_path,'piano');p=d['source']['piece'];raw=source_bytes(d)
    midi,_=read_midi(raw)
    midi.tracks[0].insert(0,mido.Message('control_change',control=64,value=127,time=0))
    buf=io.BytesIO();midi.save(file=buf)
    return p,buf.getvalue()


def test_full_context_protection_and_pitch_only_midi(tmp_path):
    p,raw=fixture(tmp_path);before=copy.deepcopy(p)
    r=prepare(p,raw,0,1,['lh-c'],['rh-c','rh-e','rh-g'],True)
    assert r['context']==p and any(n['start']>1 for n in r['context']['notes'])
    v=apply_pitch_proposal(p,raw,r,{'lh-c':47},{'method':'synthetic_test'})
    assert p==before and not r['generated'] and v['mode']!='verified_additive'
    a,_=read_midi(raw);b,_=read_midi(base64.b64decode(v['midi_base64']))
    diffs=[]
    for ta,tb in zip(a.tracks,b.tracks):
        assert len(ta)==len(tb)
        for x,y in zip(ta,tb):
            if x!=y:
                xd=x.dict();yd=y.dict();assert xd.pop('note')==48 and yd.pop('note')==47
                assert xd==yd;diffs.append(x)
    assert len(diffs)==2
    assert v['audio'] is None and v['notation'] is None


@pytest.mark.parametrize('case',['unconfirmed','outside','protected','stale','fake_model','texture'])
def test_refusals(tmp_path,case):
    p,raw=fixture(tmp_path)
    if case=='unconfirmed':
        with pytest.raises(ValueError):prepare(p,raw,0,1,['lh-c'],['rh-c'],False)
        return
    if case=='outside':
        with pytest.raises(ValueError):prepare(p,raw,0,.5,['lh-c'],['rh-c'],True)
        return
    r=prepare(p,raw,0,1,['lh-c'],['rh-c'],True)
    pitches={'lh-c':47};origin={'method':'synthetic_test'}
    if case=='protected':pitches={'rh-c':61}
    if case=='stale':p=copy.deepcopy(p);p['notes'][0]['velocity']+=1
    if case=='fake_model':origin={'method':'suno'}
    if case=='texture':r['edit_policy']='arpeggio'
    with pytest.raises(ValueError):apply_pitch_proposal(p,raw,r,pitches,origin)


def test_changed_piano_cannot_be_additive(tmp_path):
    from tests.test_finished_score import envelope
    from piano_assistant import finished_score as fs
    v=envelope(tmp_path);d=copy.deepcopy(v['document'])
    d['source']['piece']['notes'][0]['pitch']+=1
    with pytest.raises(ValueError,match='verified_additive'):fs.revise(v,d)
