import json
import gc
import weakref
import time
from threading import Event

import pytest

from test_project_store import inputs, project
from test_candidates import baseline, response, CALL, request_for
from piano_assistant import project_store as store
from piano_assistant.candidate_store import save_batch
from piano_assistant.review_ui import ReviewWindow, create_root


class Player:
    device_name = 'test piano'
    def __init__(self):
        self.calls = []
        self.mode = 'stopped'
    def play_piece(self, piece, start, end):
        self.calls.append(('midi', piece['version_id'], start, end))
        self.mode = 'playing'
    def play_recording(self, path, start, end):
        self.calls.append(('recording', str(path), start, end))
        self.mode = 'playing'
    def status(self): return dict(mode=self.mode, position_ms=500)
    def stop(self): self.mode = 'stopped'
    def close(self): self.stop()


class Provider:
    def __init__(self, failed=False, partial=False):
        self.entered, self.release = Event(), Event()
        self.failed, self.partial = failed, partial
    def generate(self, request, cancelled=None):
        self.entered.set()
        assert self.release.wait(8), 'test provider timed out'
        if self.failed: raise ValueError('simulated interrupted stream')
        reply = response(request)
        if self.partial: reply['candidates'][0]['groups'][0]['operations'][0]['note_id'] = 'b'
        return json.dumps(reply), CALL


def finish(window):
    limit = time.monotonic()+10
    while window.generation is not None and time.monotonic() < limit:
        window.root.update()
        window.poll_generation()
        time.sleep(.01)
    assert window.generation is None


@pytest.mark.parametrize('outcome', ['success', 'partial', 'failure', 'cancel', 'stale', 'aba', 'close'])
def test_background_generation_lifecycle(project, baseline, tmp_path, outcome):
    root = create_root()
    w = ReviewWindow(root, project, player_factory=Player, language='zh')
    provider = Provider(failed=outcome=='failure', partial=outcome=='partial')
    before = store.inspect_project(project)
    try:
        w.start_generation(provider=provider, output=tmp_path/'call')
        assert provider.entered.wait(5)
        assert w.generation is not None
        root.update()  # Tk remains usable while the network waits.
        with pytest.raises(ValueError, match='正在生成'): w.save_protection('range')
        with pytest.raises(ValueError, match='正在生成'): w.start_generation(provider=provider)
        if outcome in ('stale', 'aba'):
            store.restore_project(project, 'original', 1)
            if outcome=='aba': store.restore_project(project, baseline['version_id'], 2)
        if outcome=='cancel': w.cancel_generation()
        if outcome=='close':
            w.close()
            assert not w.closed and w.closing
        provider.release.set()
        finish(w)
        state = store.inspect_project(project)
        status = json.loads((tmp_path/'call'/'status.json').read_text())['state']
        if outcome in ('success', 'partial'):
            assert status == ('complete' if outcome=='success' else 'partial')
            assert state['revision']==2 and store.read_version(project)==baseline
            assert state['assets']==before['assets']
            assert len(w.session.versions)==(5 if outcome=='success' else 4)
            # Check the generation tab too, including a long real-world outcome.
            def walk(widget):
                for child in widget.winfo_children():
                    yield child
                    yield from walk(child)
            for widget in list(walk(root)):
                if widget.winfo_class()=='TNotebook':
                    for tab in widget.tabs():
                        if widget.tab(tab, 'text')=='AI 生成': widget.select(tab)
            w.generation_status.set('complete · '+('候选校验通过，保留原有动机并改进局部和声。'*12))
            root.update()
            for widget in walk(root):
                if widget.winfo_ismapped() and widget.winfo_class() in ('TButton','TLabel','TEntry'):
                    assert widget.winfo_rooty()+widget.winfo_height() <= root.winfo_rooty()+root.winfo_height()
                    assert widget.winfo_rootx()+widget.winfo_width() <= root.winfo_rootx()+root.winfo_width()
        elif outcome in ('cancel', 'close'):
            assert status=='cancelled' and state==before
            if outcome=='close': assert w.closed
        elif outcome=='failure':
            assert status=='failed' and state==before
        else:
            assert status=='failed' and len(state['versions'])==2
        # Offline reopen independently replays the saved batch.
        assert store.inspect_project(project)==state
    finally:
        provider.release.set()
        if w.generation is not None: finish(w)
        w.close()


def test_ab_loop_uses_candidate_parent_and_freezes_interval(project, baseline):
    request = request_for(baseline)
    result = save_batch(project, request, response(request), CALL, 1)
    candidate = result['slots'][0]['version_id']
    store.restore_project(project, 'original', 2)  # Work head is no longer the candidate parent.
    root = create_root(); w = ReviewWindow(root, project, player_factory=Player, language='zh')
    try:
        w.start.set('.2'); w.end.set('2.5')
        w.version.set(candidate); w.select_version()
        w.loop_enabled.set(True)
        w.play_comparison(0)
        assert w.player.calls[-1]==('midi', baseline['version_id'], .2, 2.5)
        w.player.mode='stopped'; w.poll()
        assert w.player.calls[-1]==w.player.calls[-2]
        w.play_comparison(1)
        assert w.player.calls[-1]==('midi', candidate, .2, 2.5)
        assert store.read_version(project)['version_id']=='original'
        w.end.set('3')  # Editing the interval must stop the old frozen loop.
        assert w.loop_target is None and w.player.mode=='stopped'
        w.play_midi(); w.stop(); count=len(w.player.calls); w.poll()
        assert len(w.player.calls)==count
        w.recording_wav='test.wav'
        w.play_recording(); w.player.mode='stopped'; w.poll()
        assert w.player.calls[-1]==('recording', 'test.wav', .2+w.session.binding['start_seconds'], 3+w.session.binding['start_seconds'])
        w.select_version(); assert w.loop_target is None
    finally: w.close()


def test_playback_failure_disarms_loop(project, baseline):
    root=create_root(); w=ReviewWindow(root, project, player_factory=Player, language='zh')
    try:
        w.loop_enabled.set(True); w.play_midi(); w.player.mode='stopped'
        def fail(*args): raise RuntimeError('device lost')
        w.player.play_piece=fail
        w.poll()
        assert w.loop_target is None
        assert 'device lost' in w.playback_label.cget('text')
    finally: w.close()


def test_closed_window_releases_tcl_traces_before_next_worker(project):
    # Disable automatic GC so it cannot accidentally hide a retained cycle.
    enabled = gc.isenabled()
    gc.disable()
    try:
        for _ in range(5):
            assert_window_released(project)
    finally:
        if enabled:
            gc.enable()


def assert_window_released(project):
    root=create_root(); w=ReviewWindow(root,project,player_factory=Player, language='zh')
    variables=(w.start,w.end)
    assert all(v.trace_info() for v in variables)
    reference=weakref.ref(w)
    w.close()
    assert all(not v.trace_info() for v in variables)
    del w
    assert reference() is None
    root_reference = weakref.ref(root)
    del variables, root
    assert root_reference() is None
