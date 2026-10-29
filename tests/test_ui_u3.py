import json

import pytest

from piano_assistant import project_store as store
from piano_assistant.candidate_adoption import regeneration_intent
from piano_assistant.candidate_store import save_batch
from piano_assistant.review_ui import ReviewWindow, create_root
from tests.test_candidates import CALL, baseline, request_for, response
from tests.test_project_store import inputs, project


class Player:
    device_name = 'test'
    def stop(self): pass
    def close(self): pass
    def status(self): return {'mode': 'stopped', 'position_ms': 0}


def generated(project):
    baseline = store.read_version(project)
    request = request_for(baseline)
    result = save_batch(project, request, response(request), CALL, 1)
    return baseline, result['slots'][0]['version_id']


def test_feedback_and_whole_candidate_adoption_are_distinct_transactions(project, baseline):
    parent, candidate_id = generated(project)
    candidate = store.read_version(project, candidate_id)
    candidate_midi = next(row['midi_hash'] for row in store.inspect_project(project)['versions']
                          if row['version_id'] == candidate_id)

    feedback = store.save_candidate_feedback(
        project, candidate_id, 'needs_changes', 'The attack at 0.25 s is too bright',
        {'start': 0, 'end': 1.5}, 2)
    assert feedback['revision'] == 3 and store.read_version(project) == parent
    assert store.list_candidate_feedback(project, candidate_id) == [feedback['feedback']]
    text = regeneration_intent(candidate, feedback['feedback'])
    assert '0.000–1.500' in text and 'too bright' in text

    result = store.adopt_candidate(project, candidate_id, 3)
    adopted = store.read_version(project)
    info = store.inspect_project(project)
    assert result['revision'] == 4 and adopted['version_id'].startswith('adoption-')
    assert adopted['parent_version'] == parent['version_id']
    assert adopted['notes'] == candidate['notes'] and 'candidate' not in adopted
    assert adopted['adoption']['plan']['candidate_version_id'] == candidate_id
    assert info['history'][-2]['action'] == 'feedback'
    assert info['history'][-1]['action'] == 'adopt'
    adopted_row = next(row for row in info['versions'] if row['version_id'] == adopted['version_id'])
    assert adopted_row['kind'] == 'adoption' and adopted_row['midi_hash'] == candidate_midi
    with pytest.raises(ValueError, match='adoption'):
        store.restore_project(project, candidate_id, 4)


def test_adoption_rejects_wrong_parent_and_rolls_back_render_failure(project, baseline, monkeypatch):
    _parent, candidate_id = generated(project)
    store.restore_project(project, 'original', 2)
    before = store.inspect_project(project)
    with pytest.raises(ValueError, match='parent'):
        store.adopt_candidate(project, candidate_id, 3)
    assert store.inspect_project(project) == before

    store.restore_project(project, baseline['version_id'], 3)
    before = store.inspect_project(project)
    with monkeypatch.context() as patch:
        patch.setattr(store, '_render_midi',
                      lambda _piece: (_ for _ in ()).throw(OSError('render failed')))
        with pytest.raises(OSError, match='render failed'):
            store.adopt_candidate(project, candidate_id, 4)
    assert store.inspect_project(project) == before


def test_feedback_failure_is_atomic_and_revision_bound(project, baseline):
    _parent, candidate_id = generated(project)
    before = store.inspect_project(project)
    with pytest.raises(ValueError, match='concrete comment'):
        store.save_candidate_feedback(project, candidate_id, 'needs_changes', ' ',
                                      {'start': 0, 'end': 1}, 2)
    with pytest.raises(ValueError, match='Stale'):
        store.save_candidate_feedback(project, candidate_id, 'reject', 'not useful',
                                      {'start': 0, 'end': 1}, 1)
    assert store.inspect_project(project) == before


def test_ui_saves_feedback_prepares_without_provider_and_adopts(project, baseline, monkeypatch):
    _parent, candidate_id = generated(project)
    root = create_root()
    window = ReviewWindow(root, project, player_factory=Player, language='zh')
    monkeypatch.setattr('piano_assistant.review_ui.messagebox.askyesno', lambda *a, **k: True)
    try:
        window.session.refresh(candidate_id)
        window.refresh_view()
        window.start.set('0'); window.end.set('1.5')
        window.feedback_verdict.set('需要改进')
        window.feedback_comment.set('0.25 秒起音太亮，希望更柔和')
        window.save_candidate_feedback()
        assert store.inspect_project(project)['history'][-1]['action'] == 'feedback'
        assert '已保存试听反馈' in window.candidate_text.get('1.0', 'end')

        window.prepare_feedback_regeneration()
        assert window.session.piece['version_id'] == window.session.head
        assert '0.25 秒起音太亮' in window.intent.get()
        assert window.generation is None
        monkeypatch.setattr('piano_assistant.review_ui.messagebox.askyesno', lambda *a, **k: False)
        window.start_generation(provider=object())
        assert window.generation is None and window.feedback_regeneration_pending

        monkeypatch.setattr('piano_assistant.review_ui.messagebox.askyesno', lambda *a, **k: True)
        window.session.refresh(candidate_id)
        window.refresh_view()
        window.adopt_candidate()
        assert window.session.piece['version_id'].startswith('adoption-')
        assert store.inspect_project(project)['history'][-1]['action'] == 'adopt'
    finally:
        window.close()
