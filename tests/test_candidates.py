from copy import deepcopy
import json
import sqlite3
import subprocess
import sys

import pytest

from test_project_store import inputs, project
from piano_assistant import project_store as store
from piano_assistant.constraints import source_reference
from piano_assistant.candidates import (build_request, evaluate_response, parse_response,
                                        STRATEGIES, digest, apply_candidate)
from piano_assistant.candidate_store import save_batch, list_batches
from piano_assistant.candidate_provider import generate_project


CALL = dict(provider='manual_offline', model='fixture', requested_model='fixture',
            usage={}, elapsed_seconds=0, state='completed')


@pytest.fixture
def baseline(project):
    p = store.read_version(project)
    store.protect_project(project, dict(version='1', status='user_confirmed', source=source_reference(p),
        mode='Strict', selection=dict(start=0,end=3), allowed_range=dict(start=0,end=3),
        included_notes=[], locked_note_ids=['b'], locked_ranges=[]), 0)
    return store.read_version(project)


def response(request):
    return dict(version='1', request_sha256=request['sha256'], source=request['source'], candidates=[
        dict(strategy=strategy, status='proposed', reason='Test musical change', groups=[
            dict(id='g1', reason='Independent pitch option', operations=[
                dict(op='update', note_id='a', set={'pitch': pitch}, reason='test')])])
        for strategy, pitch in zip(STRATEGIES, (61,62,63))])


def request_for(baseline):
    return build_request(baseline, 1, 'Keep rhythm and explore voicing', request_id='test-batch')


def op_of(value):
    return value['candidates'][0]['groups'][0]['operations'][0]


def test_roundtrip_independent_candidates_preserve_head_assets_and_restore(project, baseline, tmp_path):
    before = store.inspect_project(project)
    request = request_for(baseline)
    assert 'path' not in json.dumps(request)
    result = save_batch(project, request, response(request), CALL, 1)
    assert result['status'] == 'complete' and result['head'] == baseline['version_id']
    assert result['revision'] == 2
    assert store.read_version(project) == baseline
    assert store.inspect_project(project)['assets'] == before['assets']
    assert len(list_batches(project)) == 1
    for slot in result['slots']:
        p = store.read_version(project, slot['version_id'])
        assert p['parent_version'] == baseline['version_id']
        assert p['protection'] == baseline['protection']
        assert p['notes'][0]['origin'] == 'creative_modification'
        assert 'correction' not in p
        out = tmp_path/slot['strategy']
        store.export_version(project, out, slot['version_id'])
        store._verify_midi(p, out/'version.mid')
        with pytest.raises(ValueError, match='adoption'):
            store.restore_project(project, slot['version_id'], 2)
    store.restore_project(project, 'original', 2)
    store.restore_project(project, baseline['version_id'], 3)
    assert store.read_version(project) == baseline
    assert len(list_batches(project)) == 1


@pytest.mark.parametrize('mutation', ['source','fingerprint','revision','context','envelope','missing_slot'])
def test_bad_binding_never_mutates_archive(project, baseline, mutation):
    request = request_for(baseline)
    reply = response(request)
    if mutation == 'source': reply['source'] = dict(reply['source'], sha256='0'*64)
    elif mutation == 'fingerprint': reply['request_sha256'] = '0'*64
    elif mutation == 'revision': request['revision'] = 0
    elif mutation == 'context': request['context']['protection']['locked_note_ids'] = []
    elif mutation == 'envelope': reply['review_marks'] = {}
    else: reply['candidates'].pop()
    before = project.read_bytes()
    with pytest.raises(ValueError): save_batch(project, request, reply, CALL, 1)
    assert project.read_bytes() == before


@pytest.mark.parametrize('mutation', ['lock','outside','unknown','nan','bool','overlap','short',
                                     'noop','ticks','metadata','duplicate_id','duplicate_music'])
def test_invalid_slot_is_not_a_successful_candidate(project, baseline, mutation):
    request = request_for(baseline)
    reply = response(request)
    op = op_of(reply)
    if mutation == 'lock': op['note_id']='b'
    elif mutation == 'outside': op['set']={'end':3.5}
    elif mutation == 'unknown': op['note_id']='missing'
    elif mutation == 'nan': op['set']={'start':float('nan')}
    elif mutation == 'bool': op['set']={'pitch':True}
    elif mutation == 'overlap': op.update(op='add', note_id='new', set=dict(pitch=60,start=.5,end=.7,velocity=70))
    elif mutation == 'short': op['set']={'end':.25001}
    elif mutation == 'noop': op['set']={'pitch':60}
    elif mutation == 'ticks': op['set']={'start':.250001}
    elif mutation == 'metadata': op['set']={'review_marks':{}}
    elif mutation == 'duplicate_id': reply['candidates'][0]['groups'][0]['operations'].append(deepcopy(op))
    else: reply['candidates'][0]['groups']=deepcopy(reply['candidates'][1]['groups'])
    if mutation == 'nan':
        with pytest.raises(ValueError): evaluate_response(baseline, request, reply)
        return
    result, pieces = evaluate_response(baseline, request, reply)
    assert result['status'] == 'partial' and len(pieces)==2
    assert sum(s['status']=='rejected' for s in result['slots'])==1


def test_unavailable_retains_honest_reason(project, baseline):
    request=request_for(baseline); reply=response(request)
    for slot in reply['candidates']:
        slot.update(status='unavailable', reason='No reasonable change within these locks', groups=[])
    result=save_batch(project, request, reply, CALL, 1)
    assert result['status']=='failed' and all(s['status']=='unavailable' for s in result['slots'])
    assert len(store.inspect_project(project)['versions'])==2
    assert list_batches(project)[0]['result']['status']=='failed'


def test_dependency_groups_must_be_safe_individually(baseline):
    request=request_for(baseline); reply=response(request)
    groups=[dict(id='delete',reason='replace',operations=[dict(op='delete',note_id='a',reason='replace')]),
            dict(id='add',reason='replace',operations=[dict(op='add',note_id='new',reason='replace',
                set=dict(pitch=60,start=.3,end=1.1,velocity=80))])]
    reply['candidates'][0]['groups']=groups
    result,_=evaluate_response(baseline,request,reply)
    assert result['slots'][0]['status']=='rejected'
    reply['candidates'][0]['groups']=[dict(id='together',reason='inseparable replacement',
                                         operations=groups[0]['operations']+groups[1]['operations'])]
    result,_=evaluate_response(baseline,request,reply)
    assert result['status']=='complete'


def test_aba_and_concurrent_change_rejects_request(project, baseline):
    request=request_for(baseline)
    store.restore_project(project,'original',1)
    store.restore_project(project,baseline['version_id'],2)
    before=project.read_bytes()
    with pytest.raises(ValueError,match='Stale'): save_batch(project,request,response(request),CALL,1)
    assert project.read_bytes()==before


@pytest.mark.parametrize('failure', ['render','commit','cancel'])
def test_failures_roll_back_entire_batch(project,baseline,monkeypatch,failure):
    request=request_for(baseline); before=store.inspect_project(project)
    def fail(*args): raise OSError('simulated failure')
    if failure=='render': monkeypatch.setattr(store,'_render_midi',fail)
    elif failure=='commit': monkeypatch.setattr(store,'_move_head',fail)
    with pytest.raises((OSError,ValueError)):
        save_batch(project,request,response(request),CALL,1,cancelled=lambda: failure=='cancel')
    assert store.inspect_project(project)==before


@pytest.mark.parametrize('target',['notes','marks','midi','batch','history','orphan'])
def test_archive_replay_rejects_corruption_even_with_new_hash(project,baseline,target):
    request=request_for(baseline); result=save_batch(project,request,response(request),CALL,1)
    ident=result['slots'][0]['version_id']
    with sqlite3.connect(project) as db:
        if target in ('notes','marks'):
            data=json.loads(db.execute('SELECT piece FROM versions WHERE id=?',(ident,)).fetchone()[0])
            if target=='notes': data['notes'][0]['pitch']=99
            else: data['review_marks']={}
            raw=store._json(data).encode(); db.execute('UPDATE versions SET piece=?,piece_hash=? WHERE id=?',(raw,store._hash(raw),ident))
        elif target=='midi': db.execute('UPDATE versions SET midi=?,midi_hash=? WHERE id=?',(b'bad',store._hash(b'bad'),ident))
        elif target=='batch':
            data=json.loads(db.execute('SELECT record FROM candidate_batches').fetchone()[0]); data['result']['status']='failed'
            raw=store._json(data).encode(); db.execute('UPDATE candidate_batches SET record=?,sha256=?',(raw,store._hash(raw)))
        elif target=='orphan': db.execute('DELETE FROM candidate_batches')
        else: db.execute("UPDATE history SET current=? WHERE action='generate'",(ident,))
    with pytest.raises(ValueError): store.inspect_project(project)


def test_marks_and_review_unchanged_but_invalidated_by_music(project,baseline):
    from piano_assistant.listening_review import apply_review, review_state
    from piano_assistant.review_marks import apply_marks, marks_state
    p=apply_review(baseline, dict(version='1',kind='listening_review',source=source_reference(baseline),
        decision='user_confirmed',scope='whole_piece',reviewer='fixture',recorded_at='2026-10-17T00:00:00Z',comment='fixture only'))
    p=apply_marks(p,dict(version='1',kind='review_marks',source=source_reference(p),marks=[
        dict(id='m1',start=0,end=1,note_ids=['a'],comment='fixture')]))
    request=build_request(p,1,'test'); result,pieces=evaluate_response(p,request,response(request))
    assert result['status']=='complete'
    for q in pieces.values():
        assert q['listening_review']==p['listening_review'] and q['review_marks']==p['review_marks']
        assert review_state(q)['status']=='not_verified' and marks_state(q)['status']=='needs_relocation'


def test_no_implicit_permission(project):
    with pytest.raises(ValueError,match='explicit'): build_request(store.read_version(project),0,'test')


@pytest.mark.parametrize('text',['{"a":1,"a":2}','{"a":NaN}','```json\n{}\n```'])
def test_strict_json(text):
    with pytest.raises(ValueError): parse_response(text)


def test_generation_service_offline_and_network_failure(project,baseline,tmp_path):
    class Fake:
        def generate(self,request,cancelled=None): return json.dumps(response(request)),CALL
    result=generate_project(project,'test',1,tmp_path/'success',provider=Fake())
    assert result['status']=='complete' and result['provider']=='manual_offline'
    review=json.loads((tmp_path/'success'/'expression-review.json').read_text())
    assert review['status']=='observations_only'
    assert len(review['candidates'])==3
    assert all(row['observations']['musical_verdict'].startswith('requires listening')
               for row in review['candidates'])
    class Failed:
        def generate(self,*args,**kwargs): raise ValueError('network failed')
    before=project.read_bytes()
    with pytest.raises(ValueError,match='network'):
        generate_project(project,'test',2,tmp_path/'failed',provider=Failed())
    assert project.read_bytes()==before
    assert json.loads((tmp_path/'failed'/'status.json').read_text())['state']=='failed'


def test_optional_expression_review_failure_does_not_hide_saved_candidates(project,baseline,tmp_path,monkeypatch):
    from piano_assistant import expression_evidence
    def fail(*args): raise ValueError('observation failed')
    monkeypatch.setattr(expression_evidence,'compare_expression',fail)
    class Fake:
        def generate(self,request,cancelled=None): return json.dumps(response(request)),CALL
    messages=[]
    result=generate_project(project,'test',1,tmp_path/'success',provider=Fake(),progress=messages.append)
    assert result['status']=='complete'
    assert list_batches(project)[-1]['result']['status']=='complete'
    assert json.loads((tmp_path/'success'/'status.json').read_text())['state']=='complete'
    assert any('表达对照报告未生成' in m for m in messages)


def test_cli_offline_roundtrip(project,baseline,tmp_path):
    def cli(*args):
        r=subprocess.run([sys.executable,'-m','piano_assistant',*map(str,args)],capture_output=True,text=True,encoding='utf-8',timeout=60)
        assert r.returncode==0,r.stderr
        return json.loads(r.stdout)
    request_path=tmp_path/'request.json'; response_path=tmp_path/'response.json'
    cli('project-candidate-request',project,'--intent','test','--expected-revision',1,'--out',request_path)
    request=json.loads(request_path.read_text(encoding='utf-8'))
    response_path.write_text(json.dumps(response(request)),encoding='utf-8')
    result=cli('project-candidate-import',project,request_path,response_path,'--expected-revision',1)
    assert result['status']=='complete' and result['provider']=='manual_offline'
    assert len(cli('project-candidates',project))==1


@pytest.mark.parametrize('mode',['Strict','Adjacent','Free'])
def test_all_modes_preserve_hard_locks(baseline,mode):
    p=deepcopy(baseline); p['protection']['mode']=mode
    if mode=='Free': p['protection']['allowed_range']={'start':0,'end':4}
    request=build_request(p,1,'test'); reply=response(request); op_of(reply)['note_id']='b'
    result,_=evaluate_response(p,request,reply)
    assert result['slots'][0]['status']=='rejected'


def test_stream_completion_errors_and_cancel():
    from piano_assistant.chatgpt_auth import consume_stream
    def events(values):
        return [line for value in values for line in ('data: '+json.dumps(value),'')]
    delta={'type':'response.output_text.delta','delta':'{"ok":true}'}
    completed={'type':'response.completed','response':{'status':'completed','output':[],'model':'test','usage':{}}}
    assert consume_stream(events([delta,completed]),expected_text=None)['text']=='{"ok":true}'
    for values in ([delta],[delta,{'type':'response.failed'}],[delta,{'type':'response.incomplete'}]):
        with pytest.raises(ValueError): consume_stream(events(values),expected_text=None)
    with pytest.raises(ValueError,match='cancelled'):
        consume_stream(events([delta,completed]),expected_text=None,cancelled=lambda: True)


def test_provider_sends_only_bound_request_and_records_actual_usage(baseline,monkeypatch):
    from contextlib import contextmanager
    from piano_assistant import candidate_provider as provider
    request=request_for(baseline); captured={}
    class Stream:
        def __enter__(self): return self
        def __exit__(self,*args): pass
        def iter_lines(self):
            payload={'type':'response.completed','response':{'status':'completed','model':'actual-model',
                'usage':{'input_tokens':12,'output_tokens':20,'total_tokens':32,'other':'omit'},
                'output':[{'type':'message','content':[{'type':'output_text','text':json.dumps(response(request))}]}]}}
            return iter(['data: '+json.dumps(payload),''])
    class Transport:
        def __init__(self,proxy): self.session=self
        def request(self,method,url,**kwargs): captured.update(method=method,url=url,**kwargs); return Stream()
        def close(self): captured['closed']=True
    @contextmanager
    def vault(folder): yield {},lambda:None
    monkeypatch.setattr(provider.auth,'Transport',Transport)
    monkeypatch.setattr(provider.auth,'vault',vault)
    monkeypatch.setattr(provider.auth,'active_record',lambda *args:{'access_token':'test-only'})
    text,call=provider.ChatGPTProvider('requested-model').generate(request)
    assert json.loads(text)==response(request)
    assert captured['url']=='https://api.openai.com/v1/responses'
    assert captured['json']['store'] is False and captured['json']['stream'] is True
    assert json.loads(captured['json']['input'][0]['content'])==request
    assert 'max_output_tokens' not in captured['json'] and captured['closed']
    assert call['model']=='actual-model' and call['requested_model']=='requested-model'
    assert call['usage']=={'input_tokens':12,'output_tokens':20,'total_tokens':32}
    assert 'test-only' not in json.dumps(call)


def test_adjacent_reports_outside_selection(baseline):
    p=deepcopy(baseline); p['protection'].update(mode='Adjacent',selection={'start':1.,'end':2.})
    request=build_request(p,1,'test'); result,_=evaluate_response(p,request,response(request))
    assert result['status']=='complete'
    assert result['slots'][0]['comparison']['changes'][0]['outside_selection'] is True


@pytest.mark.parametrize('kind',['crossing','fragment_add','ordinary_lock','preserved_role','too_many_groups'])
def test_additional_protection_layers_and_bounds(baseline,kind):
    from piano_assistant.annotations import annotate
    from piano_assistant.constraints import constrain
    p=deepcopy(baseline)
    if kind=='crossing':
        p['protection']['selection']=p['protection']['allowed_range']={'start':.5,'end':3.}
    elif kind=='fragment_add': p['protection']['locked_ranges']=[{'start':2.,'end':3.}]
    elif kind=='ordinary_lock':
        p['annotations']={'version':'1','notes':[dict(note_id='a',locked=True,
            role={'status':'unknown','value':None},hand={'status':'unknown','value':None})]}
    elif kind=='preserved_role':
        p['constraints']={'version':'1','status':'user_confirmed','source':source_reference(p),
            'preserve_roles':['melody'],'protected_notes':[{'note_id':'a','role':'melody'}],'editable_range':None}
    request=build_request(p,1,'test'); reply=response(request)
    if kind=='fragment_add': op_of(reply).update(op='add',note_id='new',set=dict(pitch=80,start=2.1,end=2.2,velocity=60))
    if kind=='too_many_groups': reply['candidates'][0]['groups']*=9
    result,_=evaluate_response(p,request,reply)
    assert result['slots'][0]['status']=='rejected'


def test_candidate_ui_reads_actual_changes_and_blocks_restore(project,baseline):
    from piano_assistant.review_ui import ReviewWindow,create_root
    from tests.test_piano_roll_ui import Player
    request=request_for(baseline); result=save_batch(project,request,response(request),CALL,1)
    root=create_root(); window=ReviewWindow(root,project,player_factory=Player, language='zh')
    try:
        root.update()
        window.version.set(result['slots'][0]['version_id']); window.select_version(); root.update()
        assert 'Conservative' in window.candidate_text.get('1.0','end')
        assert '61' in window.candidate_text.get('1.0','end')
        assert '未采用' in window.overview.get()
        with pytest.raises(ValueError): window.restore()
        assert store.read_version(project)==baseline
    finally: window.close()
