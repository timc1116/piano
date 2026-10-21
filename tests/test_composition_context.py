from copy import deepcopy

from piano_assistant.composition_context import composition_evidence, arrangement_evidence
from piano_assistant.candidates import build_request, digest, evaluate_response
from piano_assistant.candidate_store import save_batch, list_batches
from piano_assistant import project_store as store
from test_candidates import baseline, project, inputs, request_for, response, CALL
from piano_assistant.composition_context import compact_evidence, expand_evidence, _composition_evidence_v1


def test_lossless_references_preserve_competing_colors_and_fragment_content(baseline):
    from piano_assistant.analysis import analyze
    old = _composition_evidence_v1(baseline, analyze(baseline))
    chord = dict(symbol='C7', chord_pitch_classes=[0, 4, 7, 10], extra_pitch_classes=[2], fit=.8)
    alternate = dict(chord, symbol='C9', extra_pitch_classes=[], fit=.7)
    views = [dict(basis=b, status='candidate', candidates=[chord, alternate, chord])
             for b in ('attacks', 'held', 'pedal')]
    old['harmony'][0]['windows']['items'][0]['views'] = views
    fragment = dict(id='same', start=1.23456789, end=9., note_ids=['a'], confirmed=False)
    old['arrangement']['motif_relationships']['items'] = [
        dict(id='r1', status='candidate', **{'from': fragment, 'to': fragment}),
        dict(id='r2', status='unknown', **{'from': fragment, 'to': dict(fragment, note_ids=['b'])})]
    before = deepcopy(old)
    new = compact_evidence(old)
    assert old == before
    assert expand_evidence(new) == old
    assert len(new['reference_tables']['chord_candidates']) == 2
    assert len(new['reference_tables']['motif_fragments']) == 2
    # Aliasing after expansion cannot corrupt another occurrence or the input.
    restored = expand_evidence(new)
    restored['harmony'][0]['windows']['items'][0]['views'][0]['candidates'][0]['fit'] = 0
    assert expand_evidence(new) == old


def test_v2_request_keeps_context_and_v1_archives_replay(project, baseline):
    from piano_assistant.analysis import analyze
    from piano_assistant.candidates import request_context
    old_evidence = _composition_evidence_v1(baseline, analyze(baseline))
    new = request_for(baseline)
    assert new['evidence']['composition']['version'] == 'arrangement_summary_2'
    assert expand_evidence(new['evidence']['composition']) == old_evidence
    assert new['context'] == request_context(baseline)
    old = deepcopy(new)
    old['evidence']['composition'] = old_evidence
    old['sha256'] = digest({k: v for k, v in old.items() if k != 'sha256'})
    save_batch(project, old, response(old), CALL, 1)
    assert list_batches(project)[0]['request'] == old


def test_late_selection_retains_both_ends_and_reports_sampling():
    rows = [dict(id=str(i), start=i, end=i+1, note_ids=[str(i)], status='candidate',
                 held_note_ids=[], pedal_note_ids=[], interpretations=[]) for i in range(200)]
    evidence = dict(segments=rows, harmony={'hypotheses':[{'id':'test','windows':rows}]},
                    melodic_structure={'structure':{'phrase_candidates':rows},'strands':rows}, key={})
    piece = dict(duration_seconds=200, protection={'allowed_range':{'start':100,'end':180}})
    before = deepcopy(evidence)
    result = composition_evidence(piece, evidence)
    sampled = result['harmony'][0]['windows']
    assert sampled['total']==84 and sampled['omitted']==36
    assert sampled['items'][0]['start']==98 and sampled['items'][-1]['start']==181
    assert all(98 <= row['start'] < 182 for row in sampled['items'])
    assert result['onset_groups']['omitted']==0
    assert evidence==before


def test_compact_request_preserves_exact_notes_permissions_and_legacy_replay(project, baseline):
    request = request_for(baseline)
    assert request['evidence']['composition']['onset_groups']['total']==2
    assert request['context']['protection']==baseline['protection']
    assert len(request['context']['notes'])==len(baseline['notes'])
    # Old archives are independently replayable without rebuilding today's prompt/evidence.
    request['evidence'] = {'source':request['source'], 'preview':{}, 'preview_limits':'legacy'}
    request['sha256'] = digest({k:v for k,v in request.items() if k!='sha256'})
    assert save_batch(project,request,response(request),CALL,1)['status']=='complete'
    assert len(list_batches(project))==1


def test_chord_addition_and_duration_change_roundtrip_with_locks(project, baseline, tmp_path):
    request=request_for(baseline); reply=response(request)
    reply['candidates'][0]['groups'][0]['operations']=[
        dict(op='update',note_id='a',set={'end':1.15},reason='sustain voicing'),
        dict(op='add',note_id='third',set=dict(pitch=64,start=.25,end=1.15,velocity=65),reason='third'),
        dict(op='add',note_id='fifth',set=dict(pitch=67,start=.25,end=1.15,velocity=65),reason='fifth')]
    result=save_batch(project,request,reply,CALL,1)
    assert result['status']=='complete'
    ident=result['slots'][0]['version_id']; candidate=store.read_version(project,ident)
    assert next(n for n in candidate['notes'] if n['id']=='b')==baseline['notes'][1]
    store.export_version(project,tmp_path/'chord',ident)
    store._verify_midi(candidate,tmp_path/'chord'/'version.mid')
    assert store.read_version(project)==baseline
    # Same addition crossing a lock still fails under the new evidence/prompt.
    blocked=deepcopy(baseline); blocked['protection']['locked_ranges']=[{'start':.8,'end':.9}]
    req=build_request(blocked,1,'add a chord'); reply['source']=req['source']; reply['request_sha256']=req['sha256']
    assert evaluate_response(blocked,req,reply)[0]['slots'][0]['status']=='rejected'


def test_arrangement_summary_reports_global_context_without_confirming_roles():
    notes = [dict(id=str(i), pitch=48+i%24, start=float(i), end=i+.5,
                  velocity=40+i%20, velocity_source='estimated', confidence=None) for i in range(80)]
    windows = [dict(start=float(i), end=i+2., note_onset_count=2, distinct_onset_count=2,
                    notes_per_second=1., distinct_onsets_per_second=1.) for i in range(0,80,2)]
    fragments = [dict(id=str(i), start=float(i), end=i+.5, note_ids=[str(i)],
                      strand_id='hypothesis', rhythm_basis='seconds', status='candidate') for i in range(80)]
    relations = [dict(id=str(i), from_fragment_id=str(i), to_fragment_id='60', kind='transposed',
                      status='candidate', confirmed=False) for i in range(60)]
    piece = dict(notes=notes, preferences={'style':'hybrid', 'private_path':'not transmitted'})
    analysis = dict(rhythm={'density_windows':windows,'rest_candidates':[{'start':60.5,'end':61.,'kind':'internal'}]},
                    melodic_structure={'fragments':fragments,'relationships':relations,
                                       'coverage':{'complete':False},'structure':{}})
    original = deepcopy((piece,analysis))
    result = arrangement_evidence(piece,analysis,60.,64.)
    assert result['global_density_register']['omitted']==16
    assert result['global_density_register']['items'][0]['start']==0
    assert result['global_density_register']['items'][-1]['start']==78
    assert len(result['local_density_register']['items'])==2
    assert result['local_density_register']['items'][0]['attack_pitch_range']==[60,61]
    assert result['motif_relationships']['total']==60
    assert result['motif_relationships']['omitted']==36
    assert result['motif_relationships']['items'][0]['from']['start']==0
    assert result['motif_relationships']['items'][-1]['from']['start']==59
    assert all(r['confirmed'] is False for r in result['motif_relationships']['items'])
    assert result['pattern_search_coverage']=={'complete':False}
    assert result['performance_evidence']['velocity_sources']=={'estimated':80}
    assert result['performance_evidence']['note_confidence_unknown']==80
    assert result['performance_evidence']['has_confirmed_time_grid'] is False
    assert result['performance_evidence']['saved_preferences']=={'style':'hybrid'}
    assert result['syncopation_status']=='unknown'
    assert (piece,analysis)==original


def test_previous_composition_evidence_replays_with_new_context(project, baseline):
    from piano_assistant.candidates import request_context
    request=request_for(baseline)
    context=deepcopy(request['context'])
    # Archived phrase_harmony_1 requests are validated, not regenerated or migrated.
    request['evidence']={'source':request['source'],'prompt_revision':'phrase_harmony_1',
                         'composition':{'version':'range_summary_1'}}
    request['sha256']=digest({k:v for k,v in request.items() if k!='sha256'})
    save_batch(project,request,response(request),CALL,1)
    assert list_batches(project)[0]['request']['context']==context==request_context(baseline)
    new=request_for(baseline)
    assert new['context']==context
    assert new['evidence']['composition']['arrangement']['performance_evidence']['velocity_sources']=={'unknown':2}
