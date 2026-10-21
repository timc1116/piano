import copy
import json
import sqlite3
import subprocess
import sys

import pytest

from piano_assistant import project_store as store
from piano_assistant.analysis import analyze
from piano_assistant.constraints import source_reference
from piano_assistant.listening_review import apply_review, review_state
from piano_assistant.model import write_json
from piano_assistant.quality import review_quality
from piano_assistant.review_session import ReviewSession
from tests.test_project_store import inputs, project, plan


def declaration(piece, decision='user_confirmed'):
    return dict(version='1', kind='listening_review', source=source_reference(piece), decision=decision,
                scope='whole_piece', reviewer='synthetic test only', recorded_at='2026-10-15T00:00:00+00:00',
                comment='Protocol test; not a real human listening assertion')


def protection(piece):
    return dict(version='1', status='user_confirmed', source=source_reference(piece), mode='Strict',
                selection=dict(start=0, end=4), allowed_range=dict(start=0, end=4),
                included_notes=[], locked_note_ids=[], locked_ranges=[])


@pytest.mark.parametrize('decision,status', [('pending', 'not_verified'), ('skipped', 'not_verified'),
                                           ('user_confirmed', 'user_confirmed')])
def test_review_persist_replay_restore_and_original_assets(project, decision, status):
    before = store.inspect_project(project)
    piece = store.read_version(project)
    result = store.review_project(project, declaration(piece, decision), 0)
    reopened = store.inspect_project(project)
    assert reopened['review_status'] == status
    assert reopened['listening_review']['workflow'] == decision
    assert reopened['assets'] == before['assets']
    saved = store.read_version(project)
    assert saved['notes'] == piece['notes'] and saved['pedals'] == piece['pedals']
    assert saved['listening_review']['plan']['source'] == source_reference(piece)
    store.restore_project(project, 'original', 1)
    assert store.inspect_project(project)['review_status'] == 'not_verified'
    store.restore_project(project, result['head'], 2)
    assert store.inspect_project(project)['review_status'] == status


def test_sound_edit_invalidates_but_protection_preserves_review(project):
    store.review_project(project, declaration(store.read_version(project)), 0)
    reviewed = store.read_version(project)
    store.protect_project(project, protection(reviewed), 1)
    protected = store.read_version(project)
    assert store.inspect_project(project)['review_status'] == 'user_confirmed'
    assert review_quality(protected) == review_quality(reviewed)
    store.correct_project(project, plan(protected), 2)
    summary = store.inspect_project(project)
    assert summary['review_status'] == 'not_verified'
    assert summary['listening_review']['workflow'] == 'needs_review_after_edit'
    assert summary['listening_review']['reviewed_source'] == reviewed['listening_review']['plan']['source']
    assert analyze(store.read_version(project))['listening_review'] == summary['listening_review']


@pytest.mark.parametrize('field,value', [('decision', 'confirmed'), ('scope', 'partial'),
    ('reviewer', ''), ('comment', ''), ('recorded_at', '2026-10-15'), ('piece', {}), ('metadata', {})])
def test_invalid_declarations_write_nothing(project, field, value):
    proposal = declaration(store.read_version(project))
    proposal[field] = value
    before = project.read_bytes()
    with pytest.raises(ValueError):
        store.review_project(project, proposal, 0)
    assert project.read_bytes() == before


def test_wrong_source_stale_and_aba_review_rejected(project):
    proposal = declaration(store.read_version(project))
    before = project.read_bytes()
    wrong = copy.deepcopy(proposal)
    wrong['source']['sha256'] = '0'*64
    with pytest.raises(ValueError, match='source mismatch'):
        store.review_project(project, wrong, 0)
    with pytest.raises(ValueError, match='Stale'):
        store.review_project(project, proposal, 2)
    assert project.read_bytes() == before
    store.review_project(project, proposal, 0)
    store.restore_project(project, 'original', 1)
    with pytest.raises(ValueError, match='Stale'):
        store.review_project(project, proposal, 0)


@pytest.mark.parametrize('target', ['notes', 'record', 'history'])
def test_replay_rejects_review_tampering_even_with_updated_row_hash(project, target):
    result = store.review_project(project, declaration(store.read_version(project)), 0)
    piece = store.read_version(project)
    with sqlite3.connect(project) as db:
        if target == 'history':
            db.execute("UPDATE history SET action='correct' WHERE revision=1")
        else:
            if target == 'notes':
                piece['notes'][0]['pitch'] += 1
            else:
                piece['listening_review']['content_sha256'] = '0'*64
            data = store._json(piece).encode('utf-8')
            db.execute('UPDATE versions SET piece=?,piece_hash=? WHERE id=?', (data, store._hash(data), result['head']))
    with pytest.raises(ValueError):
        store.inspect_project(project)


def test_failed_review_transaction_rolls_back(project, monkeypatch):
    before = project.read_bytes()
    def fail(*args):
        raise RuntimeError('transaction failure')
    monkeypatch.setattr(store, '_move_head', fail)
    with pytest.raises(RuntimeError):
        store.review_project(project, declaration(store.read_version(project)), 0)
    assert project.read_bytes() == before
    assert store.inspect_project(project)['revision'] == 0


def test_cli_review_and_session_edit_restore_and_stale_snapshot(project, tmp_path):
    path = tmp_path/'review.json'
    write_json(path, declaration(store.read_version(project), 'skipped'))
    process = subprocess.run([sys.executable, '-m', 'piano_assistant', 'project-review', str(project),
                              str(path), '--expected-revision', '0'], capture_output=True, timeout=30)
    assert process.returncode == 0, process.stderr
    session, stale = ReviewSession(project), ReviewSession(project)
    session.protect(protection(session.piece))
    session.correct([dict(op='update', note_id='a', set={'pitch': 63}, reason='test')])
    assert session.analysis['version_id'] == session.piece['version_id']
    assert session.piece['notes'][0]['pitch'] == 63
    with pytest.raises(ValueError, match='Stale'):
        stale.review_decision('skipped', 'test', 'test')
    session.refresh('original')
    with pytest.raises(ValueError, match='Historical'):
        session.review_decision('user_confirmed', 'test', 'test')
    session.restore()
    assert session.review['status'] == 'not_verified'


def test_flags_survive_metadata_and_user_confirmation(project):
    piece = store.read_version(project)
    piece['notes'].append(dict(piece['notes'][0], id='duplicate'))
    original = copy.deepcopy(piece)
    reviewed = apply_review(piece, declaration(piece))
    assert review_quality(reviewed) == review_quality(piece)
    assert review_quality(reviewed)[1][0]['kind'] == 'possible_duplicate'
    assert piece == original


def test_real_metadata_operations_preserve_flags_and_declaration(project):
    from pathlib import Path
    from piano_assistant.annotations import annotate
    from piano_assistant.time_grid import confirm_grid
    from piano_assistant.protection import protect
    from piano_assistant.model import read_json
    piece = store.read_version(project)
    piece['notes'].append(dict(piece['notes'][0], id='duplicate'))
    reviewed = apply_review(piece, declaration(piece))
    annotated = annotate(reviewed, {'version': '1', 'status': 'user_confirmed', 'updates':
                                   [{'note_id': 'a', 'role': {'status': 'user_confirmed', 'value': 'melody'}}]})
    grid = read_json(Path(__file__).resolve().parents[1]/'examples/time-grid.json')
    mapped = confirm_grid(annotated, grid)
    protected = protect(mapped, protection(mapped))
    for result in (annotated, mapped, protected):
        assert review_quality(result) == review_quality(piece)
        assert review_state(result)['status'] == 'user_confirmed'


def test_desktop_module_imports_without_creating_a_window():
    from piano_assistant.review_ui import ReviewWindow, create_root
    assert callable(create_root) and callable(ReviewWindow)


def test_note_transition_cannot_forge_review_metadata(project):
    from piano_assistant.protection import validate_transition
    piece = store.read_version(project)
    forged = apply_review(piece, declaration(piece))
    with pytest.raises(ValueError, match='listening_review'):
        validate_transition(piece, forged)
