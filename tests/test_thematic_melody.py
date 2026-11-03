import copy
import json
from threading import Event

import pytest

from tests.test_climax import source
from tests.test_relationship_phrase import plan
from piano_assistant.climax import Cancelled
from piano_assistant.climax_midi import canonical
from piano_assistant.climax_countermelody import plan_backend
from piano_assistant.arrangement_evaluation import verify_midi
from piano_assistant.relationship_phrase import RelationshipPhraseGenerator
from piano_assistant.thematic_melody import rhythm, head_options, generate, VERSION
from piano_assistant.thematic_experiment import review_analysis, run


def test_complete_head_and_bounded_terminal_variation():
    motive=[dict(pitch=p,start=t) for p,t in zip([73,75,73,71],[0,1,.0+1.25,1.5])]
    heads=list(head_options(motive,list(range(67,80))))
    assert heads
    assert all(len(h)==4 and h[1]-h[0]==2 and h[2]-h[1]==-2 and h[3]-h[2] in (-3,-2,-1) for h in heads)
    phrase=dict(relation='extend',extend_entry=6,answer_entry=8,apex=12,release=14,end=16)
    sequence=rhythm(motive,phrase,'sequence');unfold=rhythm(motive,phrase,'unfold')
    assert len(sequence)==9 and len(unfold)==8
    assert [s['role'] for s in sequence[:4]]==['head']*4
    assert sequence[-2]['start']==unfold[-2]['start']==12
    assert sequence[-1]['start']==14
    # Only articulation gap, not an unrelated one-second caesura.
    assert all(abs(a['end']-(a['start']+.93*(b['start']-a['start'])))<1e-10 for a,b in zip(sequence,sequence[1:]))


def test_deterministic_source_roundtrip_and_no_wrong_dispatch(source,plan,tmp_path):
    frozen=copy.deepcopy((source,plan))
    first=generate(source,plan,'sequence');again=generate(source,plan,'sequence')
    assert first==again and (source,plan)==frozen
    assert first['generator']==VERSION
    assert verify_midi(first,tmp_path/'test.mid')['original_tracks_equal']
    # An experiment must not accidentally regenerate through RP1 in the UI.
    with pytest.raises(ValueError,match='Unsupported'):plan_backend(first['phrase_plan'])
    stop=Event();stop.set()
    with pytest.raises(Cancelled):generate(source,plan,'sequence',cancel=stop)
    with pytest.raises(ValueError,match='Unknown'):generate(source,plan,'random_retry')


def test_annotated_analysis_no_input_mutation(source,plan):
    notes=source['piece']['notes'];a=notes[0];b=next(n for n in notes if n['start']>a['start'])
    review=dict(source_midi_sha256=source['midi_sha256'],status='synthetic',basis='fixture',regions=[
        dict(from_note=a['id'],until_note=b['id'],pitch_classes=[a['pitch']%12],symbol='test',evidence_note_ids=[a['id']])])
    frozen=copy.deepcopy(plan)
    revised=review_analysis(source,plan,review)
    assert plan==frozen and revised['analysis']['harmony'][0]['end']==b['start']
    assert revised['analysis_sha256']!=plan['analysis_sha256']
    review['source_midi_sha256']='wrong'
    with pytest.raises(ValueError,match='another source'):review_analysis(source,plan,review)


def test_failed_render_cannot_publish_or_overwrite(source,plan,tmp_path,monkeypatch):
    import piano_assistant.thematic_experiment as module
    source['recording']=dict(path='missing.wav',sha256='missing')
    baseline=RelationshipPhraseGenerator().generate(source,plan)
    bp=tmp_path/'baseline.json';pp=tmp_path/'plan.json';rp=tmp_path/'review.json'
    bp.write_bytes(canonical(baseline));pp.write_bytes(canonical(plan))
    rp.write_bytes(canonical(dict(source_midi_sha256=source['midi_sha256'],status='fixture',basis='fixture',regions=[])))
    out=tmp_path/'result'
    with pytest.raises(FileNotFoundError):run(bp,pp,rp,out)
    assert not out.exists() and not list(tmp_path.glob('.tm1-*'))
    assert json.loads(bp.read_bytes())==baseline
    stop=Event();stop.set()
    with pytest.raises(Cancelled):run(bp,pp,rp,out,render=False,cancel=stop)
    assert not out.exists()
    out.mkdir()
    with pytest.raises(FileExistsError):run(bp,pp,rp,out,render=False)


def test_whole_concept_rejection_is_not_a_quality_claim(source,plan,monkeypatch):
    import piano_assistant.thematic_melody as module
    monkeypatch.setattr(module,'note_relation',lambda *a:None)
    doc=generate(source,plan,'unfold')
    assert not doc['tracks'][0]['notes']
    assert doc['composition_trace']['status']=='abstain'
    assert doc['source']==source
