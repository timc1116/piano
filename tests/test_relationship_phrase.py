import copy
import json
from threading import Event

import pytest

from tests.test_climax import source
from tests.test_project_store import inputs, project
from piano_assistant.climax import Cancelled, edit_document
from piano_assistant.climax_midi import canonical, digest
from piano_assistant.relationship_phrase import (RelationshipPhraseGenerator, validate_plan,
    rhythm_draft, stable, note_relation, VERSION)
from piano_assistant.arrangement_evaluation import verify_midi


@pytest.fixture
def plan(source):
    groups={}
    for n in source['piece']['notes']:groups.setdefault(n['start'],[]).append(n)
    refs=[max(v,key=lambda n:n['pitch'])['id'] for _,v in sorted(groups.items())[:4]]
    analysis=dict(motive_note_ids=refs,foreground_note_ids=[],
        harmony=[dict(start=0.,end=20.,pitch_classes=[0,4,7])],
        review=dict(status='synthetic_constraint_fixture',basis='stipulated C harmony, not a listening judgement'))
    return dict(schema='relationship-phrase-plan-1',source_midi_sha256=source['midi_sha256'],
        source_piece_sha256=source['piece_sha256'],analysis=analysis,analysis_sha256=digest(canonical(analysis)),
        selection=dict(start=6.,end=18.,context_start=3.,context_end=20.,timing_basis='fixture'),register=[67,79],
        phrases=[dict(id='one',relation='extend',extend_entry=6.2,answer_entry=8.,apex=12.,release=14.,end=17.,
            direction='arch',tension='delayed_resolution',basis='fixture call, delayed convergence and release')])


def test_real_plan_effect_deterministic_and_no_complete_answer(source,plan):
    generator=RelationshipPhraseGenerator();frozen=copy.deepcopy((source,plan))
    first=generator.generate(source,plan);again=generator.generate(source,plan)
    assert first==again and (source,plan)==frozen
    assert len(first['tracks'][0]['notes'])>=5
    alt=copy.deepcopy(plan);alt['phrases'][0]['relation']='answer'
    second=generator.generate(source,alt)
    ns=lambda d:d['tracks'][0]['notes']
    assert ns(second) and ns(first)[0]['start']!=ns(second)[0]['start']
    assert any(m['operation']=='apex' and m['harmonic_relation'] in ('appoggiatura_resolved','neighbor_resolved','suspension_resolved') for m in first['composition_trace']['source_mapping'])
    assert first['generator']==VERSION
    plan['phrases'][0]['notes']=[]
    with pytest.raises(ValueError,match='answer'):validate_plan(plan,source)


def test_protection_roundtrip_edit_and_dispatch(source,plan,tmp_path):
    from piano_assistant.climax_countermelody import plan_backend
    generator,validator=plan_backend(plan)
    assert generator is RelationshipPhraseGenerator
    doc=generator().generate(source,plan)
    verify_midi(doc,tmp_path/'multi.mid')
    track=doc['tracks'][0]
    edited=edit_document(doc,track['id'],note_id=track['notes'][0]['id'],changes={'velocity':49})
    assert doc['tracks'][0]['notes'][0]['velocity']==60
    assert edited['source']==source and edited['revision']==1
    regenerated=generator().generate(source,plan,baseline=edited)
    assert regenerated['baseline']['revision']==1 and edited['tracks'][0]['notes'][0]['velocity']==49


def test_cancel_invalid_and_whole_phrase_rewrite(source,plan,monkeypatch):
    import piano_assistant.relationship_phrase as module
    stop=Event();stop.set()
    with pytest.raises(Cancelled):RelationshipPhraseGenerator().generate(source,plan,cancel=stop)
    bad=copy.deepcopy(plan);bad['analysis']['motive_note_ids']=[]
    with pytest.raises(ValueError):validate_plan(bad,source)
    original=module.ensemble_check
    def reject_development(draft,*args):
        result=original(draft,*args)
        if any(s['role']=='cadence' for s in draft['slots']):result['accepted']=False
        return result
    monkeypatch.setattr(module,'ensemble_check',reject_development)
    doc=RelationshipPhraseGenerator().generate(source,plan)
    assert doc['tracks'][0]['notes']
    assert [a['revision'] for a in doc['composition_trace']['attempts']]==['develop','liquidate']
    assert all(m['revision']=='liquidate' for m in doc['composition_trace']['source_mapping'])
    monkeypatch.setattr(module,'ensemble_check',lambda *a:dict(accepted=False))
    empty=RelationshipPhraseGenerator().generate(source,plan)
    assert not empty['tracks'][0]['notes'] and empty['source']==source


def test_sustained_harmony_not_only_attack_and_controlled_convergence():
    slots=[dict(start=0,end=2,role='head'),dict(start=2,end=3,role='release')]
    harmony=[dict(start=0,end=1,pitch_classes=[0,4,7]),dict(start=1,end=3,pitch_classes=[1,5,8])]
    assert not stable(72,slots[0],harmony)
    assert note_relation([72,73],slots,0,harmony,'settled') is None


def test_isolated_entry_atomic_failure_no_overwrite(source,plan,tmp_path,monkeypatch):
    from piano_assistant.relationship_experiment import run
    doc=RelationshipPhraseGenerator().generate(source,plan)
    baseline=tmp_path/'baseline.json';baseline.write_bytes(canonical(doc))
    p=tmp_path/'plan.json';p.write_bytes(canonical(plan))
    report=run(baseline,p,tmp_path/'out',render=False)
    assert report['relation_ablation']['actual_score_changed'] and report['source_unchanged']
    with pytest.raises(FileExistsError):run(baseline,p,tmp_path/'out',render=False)
    original=baseline.read_bytes()
    import piano_assistant.relationship_experiment as module
    monkeypatch.setattr(module,'verify_midi',lambda *a:(_ for _ in ()).throw(RuntimeError('injected export failure')))
    with pytest.raises(RuntimeError):run(baseline,p,tmp_path/'failed',render=False)
    assert not (tmp_path/'failed').exists() and baseline.read_bytes()==original


def test_actual_editor_plan_background_edit_regenerate_undo(project,source,plan,tmp_path,monkeypatch):
    from piano_assistant.review_ui import ReviewWindow,create_root
    from tests.test_climax_ui import Player,wait
    original=project.read_bytes()
    root=create_root();root.withdraw()
    window=ReviewWindow(root,project,player_factory=Player,language='zh')
    panel=window.climax_panel
    try:
        p=tmp_path/'plan.json';p.write_bytes(canonical(plan))
        monkeypatch.setattr('piano_assistant.climax_ui.filedialog.askopenfilename',lambda **kw:str(p))
        panel.imported_source=source
        panel.open_phrase_plan()
        assert VERSION in panel.status.get()
        panel.generate();wait(panel,root)
        assert panel.document['generator']==VERSION and VERSION in panel.status.get()
        note=panel.document['tracks'][0]['notes'][0]
        panel.edit(note['id'],{'velocity':37},'RP1 edit')
        edited=copy.deepcopy(panel.document)
        panel.generate();wait(panel,root)
        assert panel.document['tracks'][0]['notes'][0]['velocity']==60
        panel.undo()
        assert panel.document['tracks'][0]['notes'][0]['velocity']==37
        assert panel.document['source']==source and project.read_bytes()==original
        assert any(json.loads(p.read_text('utf8'))['tracks'][0]['notes'][0]['velocity']==37 for p in (panel.folder/'versions').glob('*.json'))
    finally:
        window.close()
