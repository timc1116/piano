"""Synthetic optional T1 context, with no model calls or real music edits."""
import copy
import json
from pathlib import Path

import mido
import pytest

from piano_assistant import beat_review as br, rhythm_reference as rr
from piano_assistant import symbolic_m1 as m1, symbolic_source as src, project_store as store
from piano_assistant.climax_midi import canonical, export_bytes
from tests.test_symbolic_m1 import mock_midi, config, proposal, probe
from tests.test_project_store import inputs, project, plan


def reference_for(d):
    feedback=dict(status=rr.STATUS,precise_point_confirmation=False,
                  selection_source_seconds=d['selection_seconds'],
                  segments=[dict(id='whole_excerpt_approximate',point_ids=[r['id'] for r in d['beats']])])
    return rr.make_reference(d,feedback,dict(test='synthetic'))


@pytest.fixture
def fixture(mock_midi,tmp_path):
    audio=tmp_path/'source.wav'; audio.write_bytes(b'synthetic hash binding, no playback')
    with src.capture('midi',mock_midi) as snap:
        request=m1.make_request(snap,config())
    end=request['time_bounds']['end_seconds']
    d=br.new_candidate(dict(kind='midi',path=str(mock_midi),audio=str(audio),audio_offset_seconds=0),0,end)
    d['beats']=[dict(id='p%d'%i,seconds=t,downbeat=None,meter=None,pulse_unit='unknown',
                     break_before=(i in (0,3)),origin='synthetic') for i,t in enumerate((.12,.48,.9,1.4))]
    return request,reference_for(d)


def test_save_read_mapping_optional_layers_and_frozen_notes(fixture,tmp_path):
    request,ref=fixture; original=copy.deepcopy((request,ref))
    path=tmp_path/'reference.json';path.write_bytes(canonical(ref))
    reread=json.loads(path.read_bytes());rr.validate_reference(reread)
    b=rr.export_bundle(request,tmp_path/'bundle.json',reread)
    context=b['optional_context']['rhythm_reference']
    assert rr.validate_bundle(json.loads((tmp_path/'bundle.json').read_bytes()),reread)==request
    assert context['subdivisions'] is None
    assert context['meter']==context['downbeat']==context['notation_durations']=='unknown'
    assert all(x['source_seconds']==x['player_seconds'] for x in context['main_points'])
    assert all(not x['precise_point_confirmation'] for x in context['main_points'])
    assert context['audit']['uncertain_intervals']
    assert (request,ref)==original
    with pytest.raises(FileExistsError):rr.export_bundle(request,tmp_path/'bundle.json',ref)


def test_no_reference_is_compatible_with_original_t1(fixture):
    request,_=fixture
    bundle=rr.make_bundle(request)
    assert bundle['optional_context']=={}
    assert canonical(rr.validate_bundle(bundle))==canonical(request)
    with src.capture('midi',request['source']['path']) as snap:
        assert canonical(m1.make_request(snap,request['config']))==canonical(request)


def test_nonzero_player_origin_and_audio_mapping_changes(fixture):
    request,ref=fixture; cfg=copy.deepcopy(request['config']);cfg['selection']['start_tick']=100
    with src.capture('midi',request['source']['path']) as snap:
        request=m1.make_request(snap,cfg)
    d=copy.deepcopy(ref['candidate']);d['selection_seconds'][0]=request['time_bounds']['start_seconds']
    ref=reference_for(d);bundle=rr.make_bundle(request,ref)
    context=bundle['optional_context']['rhythm_reference']
    assert context['time_mapping']['full_player_zero_source_seconds']==pytest.approx(.1)
    assert all(p['source_seconds']-p['player_seconds']==pytest.approx(.1) for p in context['main_points'])
    d['source_spec']['audio_offset_seconds']=.2
    with pytest.raises(ValueError,match='stale_source'):rr.make_bundle(request,reference_for(d))


@pytest.mark.parametrize('change',['audio','midi'])
def test_changed_sources_rejected_before_export(fixture,tmp_path,change):
    request,ref=fixture;spec=ref['candidate']['source_spec']
    if change=='audio':Path(spec['audio']).write_bytes(b'new version')
    else:
        midi=mido.MidiFile(spec['path']);midi.tracks[0][0].tempo+=1;midi.save(spec['path'])
    with pytest.raises(ValueError,match='stale_source'):
        rr.export_bundle(request,tmp_path/'rejected.json',ref)
    assert not (tmp_path/'rejected.json').exists()


@pytest.mark.parametrize('change',['point','feedback','hash','unknown'])
def test_reference_edits_require_new_reference(fixture,change):
    request,ref=fixture; ref=copy.deepcopy(ref)
    if change=='point':ref['candidate']['beats'][1]['seconds']+=.01
    elif change=='feedback':ref['feedback']['segments'][0]['id']='changed'
    elif change=='hash':ref['candidate_sha256']='0'*64
    else:ref['meter']='4/4'
    with pytest.raises(ValueError,match='reference_mismatch'):rr.make_bundle(request,ref)


def test_bundle_tamper_and_missing_reference_rejected(fixture):
    request,ref=fixture;b=rr.make_bundle(request,ref)
    with pytest.raises(ValueError,match='reference_required'):rr.validate_bundle(b)
    b['optional_context']['rhythm_reference']['main_points'][0]['source_seconds']+=.01
    with pytest.raises(ValueError,match='bundle_mismatch'):rr.validate_bundle(b,ref)


def test_selection_mismatch_rejected(fixture):
    request,ref=fixture
    with src.capture('midi',request['source']['path']) as snap:
        other=m1.make_request(snap,config(1800))
    with pytest.raises(ValueError,match='selection_mismatch'):rr.make_bundle(other,ref)


def test_different_source_binding_rejected(fixture,tmp_path):
    request,ref=fixture; copy_path=tmp_path/'other.mid'
    copy_path.write_bytes(Path(request['source']['path']).read_bytes())
    with src.capture('midi',copy_path) as snap:other=m1.make_request(snap,config())
    with pytest.raises(ValueError,match='source_mismatch'):rr.make_bundle(other,ref)


def test_optional_context_preserves_t1_source_events(fixture,tmp_path):
    request,ref=fixture;b=rr.make_bundle(request,ref)
    base=rr.validate_bundle(b,ref)
    with src.capture('midi',request['source']['path']) as snap:
        doc=m1.compile_proposal(snap,base,proposal(base),provenance='mock')
        out=tmp_path/'synthetic.mid';out.write_bytes(export_bytes(doc))
        report=m1.verify_roundtrip(snap,doc,out)
    assert report['source_event_comparison']=='all_messages_order_delta_and_absolute_ticks'


def test_project_revision_and_editor_probe_remain_required(project,tmp_path):
    observer=probe(project)
    with src.capture('project',project,editor_state=observer) as snap:
        request=m1.make_request(snap,config(3500,4000))
    a=request['time_bounds']['start_seconds'];b=request['time_bounds']['end_seconds']
    d=br.new_candidate(dict(kind='project',path=str(project)),a,b,editor_state=observer)
    ref=reference_for(d)
    rr.make_bundle(request,ref,editor_state=observer)
    with pytest.raises(ValueError,match='draft_state_unknown'):rr.make_bundle(request,ref)
    store.correct_project(project,plan(store.read_version(project)),0)
    with pytest.raises(ValueError,match='stale_source'):rr.make_bundle(request,ref,editor_state=observer)


def test_dense_opt_in_preserves_candidate_status(fixture):
    from piano_assistant.main_pulse import phase_candidate
    request,ref=fixture;d=phase_candidate(ref['candidate'],1)
    ref=reference_for(d)
    plain=rr.make_bundle(request,ref)
    dense=rr.make_bundle(request,ref,include_subdivisions=True)
    assert plain['optional_context']['rhythm_reference']['subdivisions'] is None
    layer=dense['optional_context']['rhythm_reference']['subdivisions']
    assert layer['status']=='candidate' and len(layer['points'])==4
    assert rr.validate_bundle(dense,ref)==request
