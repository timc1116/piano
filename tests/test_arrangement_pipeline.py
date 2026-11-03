import copy
from threading import Event

import pytest

from piano_assistant.climax import Cancelled
from piano_assistant.climax_midi import canonical,digest,export_bytes,import_arranged_midi
from piano_assistant.arrangement_analysis import analyze,validate_evidence,profile
from piano_assistant.arrangement_planner import plan,affect_distance,harmonic_relations
from piano_assistant.arrangement_generation import MotifPlanGenerator,validate_plan
from piano_assistant.arrangement_evaluation import validate_manifest,blind_order,controlled,verify_midi
from tests.test_climax import source


def test_no_density_to_emotion_no_invented_confidence(source):
    a=analyze(source,6,14)
    assert a['target_profile']==dict(valence=[],activation=[],tension=[])
    assert a['energy']['status']=='observed_activity_not_emotion'
    assert a['tension']['confidence'] is None
    assert a['audio']['status']=='original_audio_not_analyzed_by_this_adapter'
    assert a['inherited_emotion_result'] is None
    assert len(a['energy']['whole_piece'])==8


def test_separate_valence_activation_tension_and_provenance(source):
    evidence=dict(schema='arrangement-affect-1',source_midi_sha256=source['midi_sha256'],regions=[
        dict(start=0.,end=20.,valence=['sad','hopeful'],activation=['high'],tension=['delayed_release'],
             authority='user_reported',basis='fixture mixed affect; not low energy',confidence=None)])
    a=analyze(source,6,14,evidence)
    assert a['target_profile']['valence']==['hopeful','sad']
    assert a['target_profile']['activation']==['high']
    assert a['target_profile']['tension']==['delayed_release']
    evidence['regions'][0]['authority']='model_candidate'
    assert not analyze(source,6,14,evidence)['target_profile']['valence']
    evidence['source_midi_sha256']='wrong'
    with pytest.raises(ValueError):validate_evidence(evidence,source)


def test_affect_has_actual_retrieval_effect_not_register_recipe(source):
    a=analyze(source,6,14)
    # Synthetic annotation ablation on identical source candidates. Deliberate
    # categorical evidence tests plumbing; it is NOT a music listening result.
    for m in a['motifs']:m['profile']=dict(valence=['joy'],activation=['high'],tension=['peak'])
    a['target_profile']=dict(valence=['sad'],activation=['high'],tension=['peak'])
    rejected=plan(source,a)
    assert rejected['status']=='abstain' and rejected['rejections']['affect_conflict']==len(a['motifs'])
    assert affect_distance(dict(valence=['joy'],activation=['low']),dict(valence=['joy'],activation=['low']))==(0,0)
    assert affect_distance(dict(valence=['sad'],activation=['high']),dict(valence=['sad'],activation=['high']))==(0,0)
    assert affect_distance(dict(valence=['sad']),dict(valence=[]))==(0,1)
    a['target_profile']=dict(valence=['joy'],activation=['high'],tension=['peak'])
    admitted=plan(source,a)
    assert admitted['rejections']['affect_conflict']==0


def test_prepared_nonchord_tones_and_entire_duration():
    h=[dict(start=0,end=5,pitch_classes=[0,4,7])]
    ns=[dict(start=0,end=.9,pitch=72),dict(start=1,end=1.9,pitch=74),dict(start=2,end=3,pitch=76)]
    assert harmonic_relations(ns,h)==['candidate_chord_support','prepared_passing','candidate_chord_support']
    h=[dict(start=0,end=.5,pitch_classes=[0,4,7]),dict(start=.5,end=5,pitch_classes=[1,5,8])]
    assert harmonic_relations(ns,h) is None # attack alone passes, sustain fails
    assert harmonic_relations(ns,[dict(start=0,end=5,pitch_classes=[])]) is None


def test_planning_determinism_preserves_input_and_replaces_no_versions(source,tmp_path):
    frozen=copy.deepcopy(source);a=analyze(source,6,14)
    first=plan(source,a);second=plan(source,a)
    assert first==second and source==frozen
    doc=MotifPlanGenerator().generate(source,first)
    verify_midi(doc,tmp_path/'new.mid')
    back=import_arranged_midi(tmp_path/'new.mid')
    assert back['phrase_plan']==first and back['source']==source
    assert doc['tracks'][0]['program']==40
    stop=Event();stop.set()
    with pytest.raises(Cancelled):analyze(source,6,14,cancel=stop)
    with pytest.raises(Cancelled):plan(source,a,cancel=stop)
    with pytest.raises(Cancelled):MotifPlanGenerator().generate(source,first,cancel=stop)
    altered=copy.deepcopy(first);altered['analysis']['melody_status']='false confirmation'
    with pytest.raises(ValueError):MotifPlanGenerator().generate(source,altered)
    with pytest.raises(ValueError):validate_plan(first,source,7,14)
    assert source==frozen


def test_expression_only_keeps_note_score(source):
    p=plan(source,analyze(source,6,14))
    before=MotifPlanGenerator().generate(source,p)
    p['expression_mode']='source_velocity_phrase'
    after=MotifPlanGenerator().generate(source,p)
    score=lambda d:[(n['pitch'],n['start'],n['end']) for t in d['tracks'] for n in t['notes']]
    assert score(before)==score(after)


def test_split_freeze_rejects_leakage_and_asset_changes(tmp_path):
    asset=tmp_path/'asset';asset.write_bytes(b'fixture')
    case=dict(id='a',work_id='song',split='development',used_for_tuning=True,permission='fixture',permission_evidence='fixture',
              **{k:dict(path='asset',sha256=digest(b'fixture')) for k in ('midi','piece','recording')})
    manifest=dict(schema='arrangement-evaluation-1',cases=[case],implementation={})
    validate_manifest(manifest,tmp_path)
    other=copy.deepcopy(case);other.update(id='b',work_id='transpose',parent_work_id='song',split='holdout',used_for_tuning=False)
    manifest['cases'].append(other)
    with pytest.raises(ValueError,match='family'):validate_manifest(manifest,tmp_path)
    manifest['cases']=[other];other['used_for_tuning']=True
    with pytest.raises(ValueError,match='Exposed'):validate_manifest(manifest,tmp_path)
    manifest['cases']=[case];asset.write_bytes(b'changed')
    with pytest.raises(ValueError,match='changed'):validate_manifest(manifest,tmp_path)


def test_blind_order_reproducible_contains_original_not_forced_new():
    a=blind_order(['a','b','c'],42)
    assert a==blind_order(['c','a','b'],42)
    assert all(set(v)=={'original','old','new'} for v in a.values())


def test_abstention_is_editable_no_fake_notes(source):
    a=analyze(source,6,14);a['motifs']=[]
    p=plan(source,a)
    assert p['status']=='abstain'
    doc=MotifPlanGenerator().generate(source,p)
    assert doc['tracks'][0]['notes']==[] and doc['source']==source
    from piano_assistant.climax_countermelody import plan_backend
    assert plan_backend(p)[0] is MotifPlanGenerator


def test_large_analysis_midi_manifest_is_chunked_and_checked(source,tmp_path):
    import io
    import mido
    from piano_assistant.climax_midi import PART_PREFIX
    p=plan(source,analyze(source,6,14));doc=MotifPlanGenerator().generate(source,p)
    doc['analysis']['large_fixture']='evidence '*160000
    path=tmp_path/'large.mid'
    verify_midi(doc,path)
    restored=import_arranged_midi(path)
    assert restored['analysis']==doc['analysis']
    midi=mido.MidiFile(file=io.BytesIO(path.read_bytes()))
    parts=[(t,m) for t in midi.tracks for m in t if m.type=='text' and m.text.startswith(PART_PREFIX)]
    assert len(parts)>1 and all(len(m.text)<500000 for _,m in parts)
    track,message=parts[0];track.remove(message)
    midi.save(path)
    with pytest.raises(ValueError,match='chunk'):import_arranged_midi(path)


def test_publish_retry_is_bounded_cancellable_and_never_overwrites(tmp_path,monkeypatch):
    from piano_assistant import climax_render as render
    src=tmp_path/'source';src.mkdir();target=tmp_path/'dest'
    original=render.os.rename;calls=[]
    def locked(a,b):
        calls.append(1)
        if len(calls)==1:raise PermissionError('transient fixture')
        original(a,b)
    monkeypatch.setattr(render.os,'rename',locked)
    render.publish_directory(src,target)
    assert target.exists() and len(calls)==2
    with pytest.raises(FileExistsError):render.publish_directory(src,target)


def test_experimental_cli_saves_plan_and_preserves_source(source,tmp_path,monkeypatch):
    import base64
    import json
    import sys
    from piano_assistant.climax_cli import main
    path=tmp_path/'source.mid';path.write_bytes(base64.b64decode(source['midi_base64']))
    piece=tmp_path/'piece.json';piece.write_bytes(canonical(source['piece']))
    output=tmp_path/'out'
    monkeypatch.setattr(sys,'argv',['climax',str(path),'--piece',str(piece),'--start','6','--end','14',
                                  '--generator','self-retrieval','--out',str(output)])
    main()
    assert (output/'plan.json').exists()
    d=json.loads((output/'arrangement.climax.json').read_text('utf8'))
    assert d['source']==source and d['generator']=='self_retrieval_countermelody_experiment_1'
