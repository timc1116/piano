import pytest

from piano_assistant import project_store as store
from piano_assistant.review_ui import ReviewWindow, create_root
from tests.test_review_marks import proposal
from tests.test_project_store import inputs, project


class Player:
    device_name = 'test'

    def stop(self):
        pass

    def close(self):
        pass

    def status(self):
        return {'mode': 'stopped', 'position_ms': 0}


def test_ui_resolves_reopens_and_deletes_issue_atomically(project, monkeypatch):
    store.mark_project(project, proposal(store.read_version(project)), 0)
    root = create_root()
    window = ReviewWindow(root, project, player_factory=Player, language='zh')
    monkeypatch.setattr('piano_assistant.review_ui.messagebox.askyesno', lambda *a, **k: True)
    try:
        window.mark_box.current(0)
        window.draft_piece['notes'][0]['velocity'] += 1
        monkeypatch.setattr('piano_assistant.review_ui.messagebox.askyesnocancel',
                            lambda *a, **k: False)
        assert window.set_mark_resolved(True)
        assert not window.has_draft()
        resolved = store.read_version(project)
        assert resolved['review_marks']['plan']['marks'][0]['status'] == 'resolved'
        assert resolved['notes'] == store.read_version(project, 'original')['notes']
        assert store.inspect_project(project)['history'][-1]['action'] == 'marks'

        window.mark_box.current(0)
        assert window.set_mark_resolved(False)
        assert store.read_version(project)['review_marks']['plan']['marks'][0]['status'] == 'open'

        window.mark_box.current(0)
        assert window.delete_mark()
        assert store.read_version(project)['review_marks']['plan']['marks'] == []
        assert store.inspect_project(project)['history'][-1]['action'] == 'marks'
    finally:
        window.close()


def test_ui_refuses_to_rebind_stale_issue_status(project):
    from tests.test_project_store import plan

    store.mark_project(project, proposal(store.read_version(project)), 0)
    store.correct_project(project, plan(store.read_version(project)), 1)
    root = create_root()
    window = ReviewWindow(root, project, player_factory=Player, language='en')
    try:
        window.mark_box.current(0)
        with pytest.raises(ValueError, match='位置已失效'):
            window.set_mark_resolved(True)
        assert store.inspect_project(project)['revision'] == 2
    finally:
        window.close()
