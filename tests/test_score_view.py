import tkinter as tk
import pytest

from piano_assistant import score_view
from tests.test_ensemble_score import sample


def test_switch_clears_pages_and_rejects_stale_worker(tmp_path, monkeypatch):
    # Suppress the renderer thread; deliver completions in deliberately wrong order.
    monkeypatch.setattr(score_view.threading.Thread, 'start', lambda self: None)
    root=tk.Tk(); root.withdraw()
    window=score_view.ScoreWindow(root,sample(tmp_path),tmp_path/'scores')
    try:
        old=window.serial
        window.canvas.create_text(20,20,text='old score')
        window.set_document(sample(tmp_path,'piano'))
        assert not window.canvas.find_all()
        window.results.put((old, 'stale failure'))
        window.poll()
        assert 'stale' not in window.status.get()
        window.set_document(sample(tmp_path,'empty'))
        assert not window.canvas.find_all() and not window.photos
        assert '全曲无音符' in window.status.get()
        window.results.put((old+1,'obsolete piano'))
        window.poll()
        assert '全曲无音符' in window.status.get()
    finally:
        root.destroy()
