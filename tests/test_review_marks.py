import copy
import sqlite3

import pytest
from piano_assistant import project_store as store
from piano_assistant.constraints import source_reference
from piano_assistant.review_marks import apply_marks, marks_state
from piano_assistant.review_session import ReviewSession
from piano_assistant.piano_roll import selected_notes, piece_position
from piano_assistant.protection import validate_transition
from tests.test_project_store import inputs, project, plan


def proposal(piece):
    return dict(version='1', kind='review_marks', source=source_reference(piece),
                marks=[dict(id='m1', start=0., end=1.1, note_ids=['a'], comment='possible wrong note')])


def test_mark_persistence_invalidation_restore_and_assets(project):
    original = store.read_version(project)
    before = store.inspect_project(project)
    result = store.mark_project(project, proposal(original), 0)
    marked = store.read_version(project)
    assert marked['notes'] == original['notes'] and marked['pedals'] == original['pedals']
    assert store.inspect_project(project)['assets'] == before['assets']
    assert store.inspect_project(project)['review_status'] == 'not_verified'
    assert marks_state(marked)['status'] == 'located'
    store.correct_project(project, plan(marked), 1)
    assert marks_state(store.read_version(project))['status'] == 'needs_relocation'
    store.restore_project(project, result['head'], 2)
    assert marks_state(store.read_version(project))['status'] == 'located'
    store.restore_project(project, 'original', 3)
    assert marks_state(store.read_version(project))['status'] == 'none'


def test_legacy_open_and_resolved_mark_statuses(project):
    original = store.read_version(project)
    legacy = proposal(original)
    opened = apply_marks(original, legacy)
    assert marks_state(opened)['marks'][0].get('status', 'open') == 'open'

    managed = proposal(original)
    managed['marks'][0]['status'] = 'resolved'
    resolved = apply_marks(original, managed)
    assert marks_state(resolved)['marks'][0]['status'] == 'resolved'

    invalid = proposal(original)
    invalid['marks'][0]['status'] = 'dismissed'
    with pytest.raises(ValueError, match='status'):
        apply_marks(original, invalid)


@pytest.mark.parametrize('key,value', [('start', float('nan')), ('start', True), ('start', -1),
    ('end', 9), ('end', 0), ('note_ids', ['b']), ('note_ids', ['missing']), ('note_ids',['a','a']),
    ('comment', ''), ('comment','a'*2001), ('resolved', True)])
def test_bad_mark_writes_nothing(project, key, value):
    p = proposal(store.read_version(project))
    p['marks'][0][key] = value
    before = project.read_bytes()
    with pytest.raises(ValueError):
        store.mark_project(project,p,0)
    assert project.read_bytes() == before


def test_stale_source_and_aba(project):
    p = proposal(store.read_version(project))
    wrong=copy.deepcopy(p)
    wrong['source']['sha256']='0'*64
    with pytest.raises(ValueError,match='source mismatch'):
        store.mark_project(project,wrong,0)
    store.mark_project(project,p,0)
    store.restore_project(project,'original',1)
    with pytest.raises(ValueError,match='Stale'):
        store.mark_project(project,p,0)


@pytest.mark.parametrize('target',['notes','record','history'])
def test_independent_replay(project,target):
    store.mark_project(project,proposal(store.read_version(project)),0)
    marked=store.read_version(project)
    with sqlite3.connect(project) as db:
        if target=='history':
            db.execute("UPDATE history SET action='review' WHERE revision=1")
        else:
            if target=='notes':
                marked['notes'][0]['velocity']=1
            else:
                marked['review_marks']['content_sha256']='0'*64
            data=store._json(marked).encode('utf-8')
            db.execute('UPDATE versions SET piece=?,piece_hash=? WHERE id=?',(data,store._hash(data),marked['version_id']))
    with pytest.raises(ValueError):
        store.inspect_project(project)


def test_mark_does_not_clear_locks_or_confirm_review(project):
    from tests.test_listening_review import protection, declaration
    p=store.read_version(project)
    config=protection(p)
    config['locked_note_ids']=['a']
    store.protect_project(project,config,0)
    p=store.read_version(project)
    store.review_project(project,declaration(p),1)
    p=store.read_version(project)
    store.mark_project(project,proposal(p),2)
    marked=store.read_version(project)
    assert marked['protection']==p['protection']
    assert marked['listening_review']==p['listening_review']
    assert store.inspect_project(project)['review_status']=='user_confirmed'
    with pytest.raises(ValueError,match='locked'):
        store.correct_project(project,plan(marked),3)
    with pytest.raises(ValueError,match='review_marks'):
        validate_transition(p,marked)


def test_rollback_and_history_readonly(project,monkeypatch):
    session=ReviewSession(project)
    before=project.read_bytes()
    with monkeypatch.context() as patch:
        patch.setattr(store,'_move_head',lambda *args: (_ for _ in ()).throw(RuntimeError('failure')))
        with pytest.raises(RuntimeError):
            session.save_marks(proposal(session.piece)['marks'])
    assert project.read_bytes()==before
    session.save_marks(proposal(session.piece)['marks'])
    session.refresh('original')
    with pytest.raises(ValueError,match='Historical'):
        session.save_marks([])


def test_empty_region_and_removed_note_marks_remain_historical(project):
    p=store.read_version(project)
    pr=proposal(p)
    pr['marks'][0].update(start=3.,end=3.5,note_ids=[])
    store.mark_project(project,pr,0)
    p=store.read_version(project)
    correction=plan(p)
    correction['operations']=[dict(op='delete',note_id='a',reason='test')]
    store.correct_project(project,correction,1)
    assert marks_state(store.read_version(project))['status']=='needs_relocation'


def test_selection_boundary_pitch_and_playback_coordinates(project):
    notes=store.read_version(project)['notes']
    assert selected_notes(notes,1.,1.25)==[]
    assert selected_notes(notes,.5,1.5)==['a','b']
    assert selected_notes(notes,.5,1.5,61,65)==['b']
    assert piece_position('midi',1500,5,12)==6.5
    assert piece_position('recording',18500,5,12)==6.5
