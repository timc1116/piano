"""Offline regression of both public duet export routes and waveform loading."""
from pathlib import Path
import sys
from types import SimpleNamespace
import wave

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'.ui-runtime/site-packages'))
from PySide6.QtCore import QCoreApplication
from piano_assistant import duet_review, qt_workspace


@pytest.fixture
def duet_bridge(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    b = qt_workspace.WorkspaceBridge()
    source = tmp_path/'sample.piano'
    source.touch()
    source.with_suffix('.full-grid.json').write_text('{}')
    tracks = {}
    for name in ('piano', 'violin'):
        path = tmp_path/(name+'.wav')
        path.write_bytes(b'fixture')
        tracks[name] = {'path': str(path)}
    b.model = SimpleNamespace(source=source, temp=SimpleNamespace(name=str(tmp_path)),
                              duet={'candidate':'cover-1','beats':[0, 1],'tracks':tracks})
    yield b
    b.model = None
    b.close()


@pytest.mark.parametrize('legacy', [False, True])
def test_export_revalidates_bound_inputs(duet_bridge, monkeypatch, tmp_path, legacy):
    b = duet_bridge
    b.duet_full = True
    b.duet_folder = tmp_path
    b.duet_pages = {'Ensemble': ['page.svg']}
    b.duet_signature = b.scoreSignature()
    calls = []
    monkeypatch.setattr(duet_review, 'export', lambda *args, **kwargs: calls.append((args,kwargs)) or tmp_path)
    export = (lambda: b.reviewDuet('cover-1', 'export', 0)) if legacy else (lambda: b.exportDuet('', ''))
    export()
    assert len(calls) == 1
    b.model.source.with_suffix('.full-grid.json').write_text('{"changed": true}')
    export()
    assert len(calls) == 1
    assert b.duet_pages == {} and b.error


@pytest.mark.parametrize('change_during_worker', [True, False])
def test_generation_cannot_publish_after_input_changes(duet_bridge, monkeypatch, change_during_worker):
    b = duet_bridge
    stem = Path(b.model.duet['tracks']['piano']['path'])

    def fake_generate(profile, destination, *, standalone_piano=False):
        if change_during_worker:
            stem.write_bytes(b'replaced while generating')
        return {'Piano': [destination/'page.svg']}

    def simulate_task(label, work, ready):
        result = work()
        if not change_during_worker:
            stem.write_bytes(b'replaced before publishing')
        ready(result)

    monkeypatch.setattr(duet_review, 'generate', fake_generate)
    monkeypatch.setattr(b, 'task', simulate_task)
    b.reviewDuet('cover-1', 'generate', 0)
    assert b.duet_pages == {} and b.error


def test_audition_invalidates_cache_after_stem_replacement(duet_bridge, monkeypatch):
    b = duet_bridge
    played, preparations = [], []

    def prepare(doc, path):
        path.mkdir()
        (path/'Piano.wav').write_bytes(b'local fixture')
        preparations.append(path)

    class Player:
        def play_recording(self, path, start, end):
            played.append(path)
        def stop(self):
            pass
        def close(self):
            pass

    monkeypatch.setattr(duet_review, 'prepare_audio', prepare)
    monkeypatch.setattr(qt_workspace, 'WindowsPlayer', Player)
    b.reviewDuet('cover-1', 'Piano', 0)
    b.reviewDuet('cover-1', 'Piano', 0)
    assert len(preparations) == 1 and played[0] == played[1]
    Path(b.model.duet['tracks']['piano']['path']).write_bytes(b'modified recording')
    b.reviewDuet('cover-1', 'Piano', 0)
    assert len(preparations) == 2 and played[-1] != played[0]


def test_unreadable_mix_does_not_hide_valid_candidate_or_original(tmp_path, monkeypatch):
    corrupt = tmp_path/'broken.wav'
    corrupt.write_bytes(b'not an audio file')
    valid = tmp_path/'valid.wav'
    with wave.open(str(valid), 'wb') as stream:
        stream.setparams((1, 2, 8000, 0, 'NONE', 'not compressed'))
        stream.writeframes(b'\x10\x00'*800)
    original = (tmp_path/'original.wav', [.3], .1)
    monkeypatch.setattr(qt_workspace, 'audio_preview', lambda model: original)
    model = SimpleNamespace(duet={}, mixes=[{'id':'broken','path':str(corrupt)},
                                           {'id':'valid','path':str(valid)}])
    preview, peaks = qt_workspace.WorkspaceBridge.prepareWaves(model)
    assert preview == original
    assert peaks['broken'] == [] and peaks['valid']

def test_readable_preview_never_publishes_after_inputs_change(duet_bridge, monkeypatch, tmp_path):
    from piano_assistant import readable_score

    b = duet_bridge
    b.duet_folder = tmp_path / "original"
    b.duet_pages = {"Piano": ["original.svg"]}
    b.duet_signature = b.scoreSignature()
    path = Path(b.model.duet["tracks"]["piano"]["path"])

    def after_work(label, work, finish):
        result = work()
        path.write_bytes(b"changed before publish")
        with pytest.raises(ValueError):
            finish(result)

    monkeypatch.setattr(b, "task", after_work)
    monkeypatch.setattr(readable_score, "prepare", lambda *args: ({"Piano": [tmp_path/"readable.png"]}, 3))
    b.toggleReadableDuet()
    assert b.readable_duet_original is None
    assert b.duet_pages == {"Piano": ["original.svg"]}
    b.refreshScore()
    assert b.duet_pages == {}
