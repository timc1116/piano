from pathlib import Path
from types import SimpleNamespace

from piano_assistant import review_ui
from piano_assistant.review_ui import ReviewWindow, create_root
from tests.test_piano_roll_ui import Player
from tests.test_project_store import inputs, project


def test_ui_has_visible_drop_zone_and_file_chooser(project):
    root = create_root()
    window = ReviewWindow(root, project, player_factory=Player, language='zh')
    try:
        assert window.sample_drop_zone.winfo_exists()
        assert window.sample_choose_button.cget('text') == '选择文件…'
        assert '不转录、不上传' in window.sample_status.get()
        if root.sample_drop_available:
            assert root.tk.call('bind', str(window.sample_drop_zone), '<<Drop>>')
    finally:
        window.close()


def test_drop_and_chooser_share_one_local_registration_path(tmp_path, project, monkeypatch):
    sample = tmp_path / 'My idea.m4a'
    sample.write_bytes(b'fixture')
    calls = []

    def register(path):
        calls.append(str(path))
        return dict(status='already_registered', source_name=Path(path).name,
                    local_path=str(tmp_path / 'existing' / 'audio.m4a'))

    monkeypatch.setattr(review_ui, 'register_local_sample', register)
    root = create_root()
    window = ReviewWindow(root, project, player_factory=Player, language='zh')
    try:
        result = window.register_sample_paths([str(sample)])
        assert result['status'] == 'already_registered'
        assert calls == [str(sample)]
        assert '复用现有本地样本' in window.sample_status.get()
        event = SimpleNamespace(data=root.tk.call('list', str(sample)))
        if root.sample_drop_available:
            assert window._sample_drop(event) == window._drop_copy_action
            assert calls[-1] == str(sample)
    finally:
        window.close()


def test_ui_rejects_batch_drop_and_preserves_local_only_boundary(project):
    root = create_root()
    window = ReviewWindow(root, project, player_factory=Player, language='en')
    try:
        try:
            window.register_sample_paths(['one.wav', 'two.wav'])
        except ValueError as exc:
            assert 'one file' in window.t(str(exc))
        else:
            raise AssertionError('batch drop was accepted')
        assert 'no transcription or upload' in window.sample_status.get().lower()
    finally:
        window.close()
