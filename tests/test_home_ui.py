from pathlib import Path
from queue import Queue
from types import SimpleNamespace

from piano_assistant import review_ui
from piano_assistant.review_ui import HomeWindow, create_root


class FakeJob:
    created = []

    def __init__(self, sample, backend, project):
        self.sample = Path(sample)
        self.backend = backend
        self.project = Path(project)
        self.events = Queue()
        self.cancelled = False
        self.started = False
        self.thread = SimpleNamespace(join=lambda: None)
        self.created.append(self)

    def start(self):
        self.started = True

    def cancel(self):
        self.cancelled = True

    def drain(self):
        while not self.events.empty():
            yield self.events.get_nowait()


def ready_backends():
    return [
        dict(name='basic-pitch', available=True, detail='主环境已就绪'),
        dict(name='transkun', available=False, detail='尚未安装 Transkun 独立环境')]


def registered(sample):
    return dict(status='registered', source_name=sample.name,
                local_path=str(sample), sha256='a' * 64)


def test_home_controls_fit_the_available_window(tmp_path, monkeypatch):
    monkeypatch.setattr(review_ui, 'backend_statuses', ready_backends)
    root = create_root()
    home = HomeWindow(root, lambda _path: None, job_factory=FakeJob,
                      settings_path=tmp_path / 'language.json')
    try:
        root.update()
        pending = [root]
        widgets = []
        while pending:
            current = pending.pop()
            widgets.append(current)
            pending.extend(current.winfo_children())
        bounds = (root.winfo_rootx() + root.winfo_width(),
                  root.winfo_rooty() + root.winfo_height())
        for widget in widgets:
            if widget.winfo_ismapped() and widget.winfo_class() in {
                    'TButton', 'TEntry', 'TCombobox'}:
                assert widget.winfo_width() >= widget.winfo_reqwidth() - 2
                assert widget.winfo_rootx() + widget.winfo_width() <= bounds[0] + 2
                assert widget.winfo_rooty() + widget.winfo_height() <= bounds[1] + 2
    finally:
        home.close()


def test_double_click_launcher_uses_hidden_python_without_powershell():
    launcher = Path(__file__).parents[1] / '启动钢琴创作助手.vbs'
    payload = launcher.read_bytes()
    assert payload.startswith(b'\xff\xfe')
    text = payload.decode('utf-16')
    lowered = text.lower()
    assert 'pythonw.exe' in lowered
    assert 'desktop-diagnostics' in lowered
    assert '-m piano_assistant review-ui' in lowered
    assert 'powershell' not in lowered and 'cmd.exe' not in lowered


def test_home_is_real_cold_start_drop_target_and_bilingual(tmp_path, monkeypatch):
    sample = tmp_path / 'my idea.m4a'
    sample.write_bytes(b'fixture')
    monkeypatch.setattr(review_ui, 'backend_statuses', ready_backends)
    monkeypatch.setattr(review_ui, 'register_local_sample', lambda path: registered(sample))
    root = create_root()
    home = HomeWindow(root, lambda _path: None, job_factory=FakeJob,
                      language='zh', settings_path=tmp_path / 'language.json')
    try:
        assert home.sample_drop_zone.winfo_exists()
        assert home.sample_drop_zone.winfo_class() == 'Canvas'
        assert any(home.sample_drop_zone.type(item) == 'polygon'
                   for item in home.sample_drop_zone.find_all())
        if root.sample_drop_available:
            assert root.tk.call('bind', str(home.sample_drop_zone), '<<Drop>>')
        home.register_sample_paths([str(sample)])
        assert home.sample == sample
        assert home.backend.get() == 'basic-pitch'
        assert home.project_path.get().endswith('-aaaaaaaa.piano')
        assert str(home.start_button.cget('state')) == 'normal'
        assert '未上传' in home.sample_status.get()
        home.set_language('en')
        assert home.language_choice.get() == 'English'
        assert 'Muse' in root.title()
        assert 'not uploaded' in home.sample_status.get()
        assert 'Ready in the main environment' in home.backend_label.cget('text')
        monkeypatch.setattr('piano_assistant.desktop_diagnostics.diagnose', lambda: {
            'state': 'ready', 'app_version': 'test',
            'backends': [{'id': 'basic-pitch', 'available': True}], 'checks': []})
        home.check_installation()
        assert 'Local installation ready' in home.installation_status.get()
        assert 'manual replacement' in home.installation_status.get()
    finally:
        home.close()


def test_home_ignores_legacy_language_preference(tmp_path, monkeypatch):
    settings = tmp_path/'language.json'
    settings.write_text('{"language":"zh"}', encoding='utf-8')
    monkeypatch.setattr(review_ui, 'backend_statuses', ready_backends)
    root = create_root()
    home = HomeWindow(root, lambda _path: None, job_factory=FakeJob, settings_path=settings)
    try:
        assert home.i18n.language == 'en'
        assert not hasattr(home, 'language_box')
        assert home.start_button.cget('text') == 'Transcribe & create project'
        assert home.backend_label.cget('text').startswith('basic-pitch: Available')
    finally:
        home.close()


def test_home_background_lifecycle_cancel_failure_and_transition(tmp_path, monkeypatch):
    FakeJob.created.clear()
    sample = tmp_path / 'idea.wav'
    sample.write_bytes(b'fixture')
    monkeypatch.setattr(review_ui, 'backend_statuses', ready_backends)
    monkeypatch.setattr(review_ui, 'register_local_sample', lambda path: registered(sample))
    opened = []
    root = create_root()
    home = HomeWindow(root, opened.append, job_factory=FakeJob,
                      language='zh', settings_path=tmp_path / 'language.json')
    home.register_sample_paths([str(sample)])
    home.project_path.set(str(tmp_path / 'new.piano'))
    home.start_import()
    job = FakeJob.created[-1]
    assert job.started and home.job is job
    assert str(home.cancel_button.cget('state')) == 'normal'
    home.cancel_import()
    assert job.cancelled
    job.events.put(('cancelled', 'Import canceled'))
    home.poll_import()
    assert home.job is None and not opened
    assert not (tmp_path / 'new.piano').exists()

    home.start_import()
    job = FakeJob.created[-1]
    job.events.put(('failed', 'fixture failed'))
    home.poll_import()
    assert home.job is None and home.import_status.get() == '导入失败：fixture failed'

    home.start_import()
    job = FakeJob.created[-1]
    job.events.put(('progress', 'Preparing local transcription…'))
    home.poll_import()
    assert home.import_status.get() == 'Preparing local transcription…'
    job.events.put(('complete', {'project': str(tmp_path / 'new.piano'), 'result': {}}))
    home.poll_import()
    assert opened == [str(tmp_path / 'new.piano')]
    assert home.closed
    root.destroy()


def test_home_midi_is_registered_but_not_misrepresented_as_transcribed(tmp_path, monkeypatch):
    midi = tmp_path / 'idea.mid'
    midi.write_bytes(b'MThd')
    monkeypatch.setattr(review_ui, 'backend_statuses', ready_backends)
    monkeypatch.setattr(review_ui, 'register_local_sample', lambda path: registered(midi))
    root = create_root()
    home = HomeWindow(root, lambda _path: None, job_factory=FakeJob,
                      language='en', settings_path=tmp_path / 'language.json')
    try:
        home.register_sample_paths([str(midi)])
        assert str(home.start_button.cget('state')) == 'disabled'
        assert 'not available' in home.sample_status.get()
    finally:
        home.close()
