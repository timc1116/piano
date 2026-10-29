from queue import Empty, Queue
from threading import Event, Thread
import time

from piano_assistant.account_job import AccountJob
from piano_assistant.analysis_view import analysis_summary
from piano_assistant import review_ui
from piano_assistant.constraints import source_reference
from piano_assistant.review_ui import ReviewWindow, create_root
from tests.test_project_store import inputs, project


class Player:
    device_name = 'test'
    def stop(self): pass
    def close(self): pass
    def status(self): return {'mode': 'stopped', 'position_ms': 0}


class FakeBackend:
    class AuthError(ValueError): pass
    class Transport:
        def __init__(self, proxy=None): self.proxy = proxy
    @staticmethod
    def status(folder=None):
        return {'active': 'one', 'billing': 'chatgpt_plan',
                'accounts': [{'id': 'one', 'email': 'person@example.test', 'signed_in': True}]}
    @staticmethod
    def login(transport, folder=None, account=None, cancelled=None):
        return {'state': 'authenticated', 'email': 'person@example.test', 'billing': 'chatgpt_plan'}
    @staticmethod
    def logout(transport, folder=None):
        return {'state': 'signed_out', 'remote_revocation_confirmed': True, 'notice': None}
    class Vault:
        def __enter__(self): return ({'active': 'one'}, lambda: None)
        def __exit__(self, *args): pass
    @staticmethod
    def vault(folder=None): return FakeBackend.Vault()
    @staticmethod
    def active_record(data, save, transport): return {'access_token': 'not-exposed'}
    @staticmethod
    def models(transport, record): return [{'id': 'model-test', 'name': 'Model Test'}]


class BlockingBackend(FakeBackend):
    entered = Event()
    @staticmethod
    def login(transport, folder=None, account=None, cancelled=None):
        BlockingBackend.entered.set()
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and not cancelled():
            time.sleep(.005)
        raise BlockingBackend.AuthError('ChatGPT authorization cancelled')


def finish_job(job):
    deadline = time.monotonic() + 5
    terminal = None
    while terminal is None and time.monotonic() < deadline:
        for event in job.drain(): terminal = event
        time.sleep(.005)
    job.thread.join(1)
    assert terminal is not None
    return terminal


def test_account_worker_uses_fake_transport_and_redacts_credentials(tmp_path):
    job = AccountJob('models', proxy='http://proxy.test:8080', folder=tmp_path,
                     backend=FakeBackend)
    job.start()
    kind, value = finish_job(job)
    assert kind == 'complete'
    assert value == {'state': 'models_available',
                     'models': [{'id': 'model-test', 'name': 'Model Test'}],
                     'billing': 'chatgpt_plan'}
    assert 'access_token' not in repr(value)


def test_account_login_worker_is_cancellable(tmp_path):
    BlockingBackend.entered.clear()
    job = AccountJob('login', folder=tmp_path, backend=BlockingBackend)
    job.start()
    assert BlockingBackend.entered.wait(2)
    job.cancel()
    kind, value = finish_job(job)
    assert kind == 'cancelled'
    assert 'cancelled' in value


class ImmediateJob:
    def __init__(self, operation, proxy=None):
        self.operation = operation
        self.events = Queue()
        self.cancelled = Event()
        self.thread = Thread(target=self._run, daemon=False)
    def _run(self):
        self.events.put(('complete', {'state': 'models_available', 'billing': 'chatgpt_plan',
            'models': [{'id': 'model-test', 'name': 'Model Test'}]}))
    def start(self): self.thread.start()
    def cancel(self): self.cancelled.set()
    def drain(self):
        while True:
            try: yield self.events.get_nowait()
            except Empty: return


def test_ui_shows_analysis_raw_report_and_preserves_draft_during_account_check(project):
    root = create_root()
    w = ReviewWindow(root, project, player_factory=Player, language='zh',
                     account_job_factory=ImmediateJob)
    try:
        summary = w.analysis_summary_text.get('1.0', 'end')
        raw = w.analysis_report_text.get('1.0', 'end')
        assert all(label in summary for label in ('【计算结果】', '【候选解释】', '【未知与不确定】', '【人工确认】'))
        assert '这是程序计算的证据报告，尚不是 AI 创作评论' in raw

        w.session.protect(dict(version='1', status='user_confirmed',
            source=source_reference(w.session.piece), mode='Free',
            selection=dict(start=0, end=4), allowed_range=dict(start=0, end=4),
            included_notes=[], locked_note_ids=[], locked_ranges=[]))
        w.refresh_view()
        original = next(n for n in w.draft_piece['notes'] if n['id'] == 'a')['pitch']
        w.roll_edit('a', {'pitch': original + 1}, 'synthetic UI-U2 draft')
        assert w.has_draft()
        assert '未保存草稿' in w.analysis_summary_text.get('1.0', 'end')

        w.start_account_operation('models')
        deadline = time.monotonic() + 5
        while w.account_job is not None and time.monotonic() < deadline:
            root.update()
            w.poll_account_job()
        assert w.account_job is None
        assert 'Model Test' in w.account_models.get()
        assert w.has_draft()
        assert next(n for n in w.draft_piece['notes'] if n['id'] == 'a')['pitch'] == original + 1
        assert w.session.revision == 1
    finally:
        if w.has_draft(): w.discard_draft(confirm=False)
        w.close()


def test_analysis_summary_has_distinct_evidence_categories(project):
    from piano_assistant.review_session import ReviewSession
    session = ReviewSession(project)
    text = analysis_summary(session.piece, session.analysis, session.review, 'en')
    assert '[Computed results]' in text
    assert '[Candidate interpretations]' in text
    assert '[Unknown and uncertain]' in text
    assert '[Human confirmation]' in text
    assert 'not an aesthetic verdict' in text
