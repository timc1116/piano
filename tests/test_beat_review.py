"""Synthetic ground truth and source-bound review lifecycle; no human accuracy claims."""
import copy
import json
import math
import wave
from types import SimpleNamespace

import mido
import numpy as np
import pytest

from piano_assistant import beat_review as br
from piano_assistant import project_store as store
from tests.test_project_store import inputs, project, plan


def cases():
    stable = [.5+i*.5 for i in range(16)]
    accelerating = [.5]
    slowing = [.5]
    for i in range(15):
        accelerating.append(accelerating[-1]+.65-i*.018)
        slowing.append(slowing[-1]+.35+i*.018)
    return {
        'constant': (stable, stable),
        'accelerando': (accelerating, accelerating),
        'ritardando': (slowing, slowing),
        'pause': (stable[:8]+[t+3 for t in stable[8:]], stable[:8]+[t+3 for t in stable[8:]]),
        'pickup': ([.25]+stable, [.25]+stable),
        'syncopation': ([t if i%3 else t+.25 for i, t in enumerate(stable)], stable),
        'missing_downbeat': (stable[1:], stable),
        'ambiguous_downbeat': (stable, stable),
        'free': ([.2, .41, .95, 2.7, 3.01, 4.4, 6.9, 7.1], []),
        'silence': ([], []),
    }


def synthetic_report():
    report = {}
    for name, (observed, reference) in cases().items():
        candidate = br.propose(observed, 0, 15)
        detected = [r['seconds'] for r in candidate['beats']]
        distances = [min(abs(a-b) for b in reference) for a in detected] if reference else []
        covered = [min(abs(a-b) for b in detected) for a in reference] if detected else []
        report[name] = dict(reference_basis='hand-authored synthetic pulse timestamps; free/silence no beat truth',
            observed_onsets=observed, reference_beats=reference, candidate_beats=detected,
            candidate_to_nearest_reference_max_ms=max(distances)*1000 if distances else None,
            reference_coverage_within_70ms=sum(d<=.07 for d in covered)/len(reference) if reference else None,
            candidate_fraction_within_70ms=sum(d<=.07 for d in distances)/len(distances) if distances else None,
            meter='unknown', downbeat='unknown', breaks=candidate['inference']['disconnected_intervals'])
    return report


@pytest.mark.parametrize('name', list(cases()))
def test_synthetic_uncertainty_and_timing(name):
    observed, truth = cases()[name]
    result = br.propose(observed, 0, 15)
    assert all(r['seconds'] in observed and r['downbeat'] is None and r['meter'] is None for r in result['beats'])
    assert result['inference']['confidence_calibrated'] is False
    if name in ('constant', 'accelerando', 'ritardando', 'pause', 'ambiguous_downbeat'):
        assert [r['seconds'] for r in result['beats']] == truth
    if name == 'pause':
        assert result['inference']['disconnected_intervals'] == [[4.0, 7.5]]
    if name == 'silence':
        assert result['inference']['status'] == 'unknown'
    if name in ('syncopation', 'missing_downbeat', 'free'):
        assert result['inference']['confidence'] == 'low'


@pytest.fixture
def midi(tmp_path):
    path = tmp_path/'source.mid'
    mid = mido.MidiFile(ticks_per_beat=960)
    track = mido.MidiTrack()
    mid.tracks.append(track)
    # Deliberately non-120 encoding and two source tempo sections.
    track.append(mido.MetaMessage('set_tempo', tempo=600000))
    for i in range(16):
        if i == 8:
            track.append(mido.MetaMessage('set_tempo', tempo=420000))
        track.append(mido.Message('note_on', note=60, velocity=70, time=768 if i else 800))
        track.append(mido.Message('note_off', note=60, time=192))
    mid.save(path)
    return path


@pytest.fixture
def document(midi, tmp_path):
    audio = tmp_path/'audio.wav'
    with wave.open(str(audio), 'wb') as f:
        f.setparams((1, 2, 8000, 0, 'NONE', 'not compressed'))
        f.writeframes(b'\0\0'*8000*10)
    return br.new_candidate(dict(kind='midi', path=str(midi), audio=str(audio), audio_offset_seconds=0), 0, 8)


def test_chord_grouping_is_not_chained():
    assert br.grouped_onsets([dict(start_seconds=t) for t in [.2, .22, .24, .26]], 0, 1) == [.22, .26]


def test_edit_save_reload_undo_restore_and_cancel(document, tmp_path):
    history = br.History(tmp_path/'review.sqlite')
    editor = br.EditSession(document)
    before = {p: br.digest(p.read_bytes()) for p in [__import__('pathlib').Path(document['source_spec'][k]) for k in ('path', 'audio')]}
    editor.add(.2)
    editor.undo()
    assert editor.value == document
    assert not history.path.exists()  # cancelled in-memory session has no artifact
    first = history.append(document, 0)
    editor = br.EditSession(first)
    ident = editor.value['beats'][0]['id']
    editor.update(ident, seconds=.3, downbeat=True, meter={'numerator': 3, 'denominator': 4}, pulse_unit='quarter')
    editor.add(.1)
    editor.delete(ident)
    editor.undo()
    editor.redo()
    editor.undo()
    second = history.append(editor.value, 1, confirm=True)
    assert second['status'] == 'user_confirmed'
    assert history.read() == second and history.read(1) == first
    restored = copy.deepcopy(history.read(1))
    restored['restored_from_revision'] = 1
    third = history.append(restored, 2, action='restore')
    assert third['status'] == 'candidate' and third['restored_from_revision'] == 1
    assert history.read(2) == second
    assert before == {p: br.digest(p.read_bytes()) for p in before}
    assert history.versions() == [(3, 'candidate'), (2, 'user_confirmed'), (1, 'candidate')]


@pytest.mark.parametrize('key', ['path', 'audio'])
def test_source_mutation_blocks_confirmation_and_context(document, tmp_path, key):
    from pathlib import Path
    history = br.History(tmp_path/'review.sqlite')
    first = history.append(document, 0)
    p = Path(document['source_spec'][key])
    if key == 'path':
        m = mido.MidiFile(p)
        next(msg for msg in m.tracks[0] if msg.type == 'note_on').velocity = 71
        m.save(p)
    else:
        p.write_bytes(p.read_bytes()+b'changed')
    with pytest.raises(ValueError, match='stale_source'):
        history.append(first, 1, confirm=True)
    assert history.read() == first
    assert br.model_context(first, include_candidates=True)['status'] == 'stale'


def test_concurrent_review_prevents_lost_save(document, tmp_path):
    history = br.History(tmp_path/'review.sqlite')
    history.append(document, 0)
    with pytest.raises(ValueError, match='stale_review'):
        history.append(document, 0)
    assert len(history.versions()) == 1


def test_source_path_cannot_be_archive(document):
    with pytest.raises(ValueError, match='separate'):
        br.History(document['source_spec']['path']).append(document, 0)


def test_optional_model_context_never_promotes_candidates(document, tmp_path):
    assert br.model_context(document)['status'] == 'unknown'
    assert br.model_context(document, include_candidates=True)['status'] == 'candidate'
    confirmed = br.History(tmp_path/'review.sqlite').append(document, 0, confirm=True)
    assert br.model_context(confirmed)['status'] == 'user_confirmed'
    editor = br.EditSession(confirmed)
    editor.update(editor.value['beats'][0]['id'], downbeat=True)
    context = br.model_context(editor.value, include_candidates=True)
    assert context['status'] == 'candidate' and context['revision'] is None
    assert 'time_grid' not in context


@pytest.mark.parametrize('changes', [dict(seconds=float('nan')), dict(seconds=8), dict(seconds=True),
    dict(meter=dict(numerator=4, denominator=4)), dict(downbeat='yes'), dict(pulse_unit='beat')])
def test_invalid_edits_do_not_change_document(document, changes):
    editor = br.EditSession(document)
    with pytest.raises(ValueError):
        editor.update(editor.value['beats'][0]['id'], **changes)
    assert editor.value == document


def test_clicks_exact_bounded_timestamps_and_pause(document):
    d = copy.deepcopy(document)
    d['beats'] = [dict(d['beats'][0], seconds=1., downbeat=True), dict(d['beats'][1], seconds=6.)]
    y = np.zeros(80000)
    out = br.render_clicks(y, 8000, d)
    assert len(out) == 64000 and np.max(np.abs(out[16000:40000])) == 0
    assert np.max(np.abs(out[8000:8300])) > .1
    assert np.max(np.abs(y)) == 0


def test_project_revision_and_unsaved_draft_binding(project, tmp_path):
    from piano_assistant.review_session import ReviewSession
    session = ReviewSession(project)
    def probe():
        return dict(has_draft=False, head=session.head, revision=session.revision, piece_sha256=br.digest(br.canonical(session.piece)))
    spec = dict(kind='project', path=str(project))
    d = br.new_candidate(spec, 0, 2.4, probe)
    with pytest.raises(ValueError, match='unsaved_draft'):
        br.new_candidate(spec, 0, 2.4, lambda: dict(has_draft=True))
    history = br.History(tmp_path/'grid.sqlite')
    history.append(d, 0, editor_state=probe)
    store.correct_project(project, plan(session.piece), 0)
    session.refresh()
    with pytest.raises(ValueError, match='stale_source'):
        history.append(d, 1, editor_state=probe)


class Player:
    def __init__(self): self.calls = []
    def play_piece(self, *args): self.calls.append(('midi', args))
    def play_recording(self, *args): self.calls.append(('audio', args))
    def stop(self): pass
    def close(self): pass


def test_actual_tk_drag_confirm_cancel_history_and_playback(document, tmp_path, monkeypatch):
    import tkinter as tk
    from piano_assistant.beat_review_ui import BeatReviewWindow
    root = tk.Tk()
    root.withdraw()
    history = br.History(tmp_path/'ui.sqlite')
    first = history.append(document, 0)
    panel = BeatReviewWindow(root, first, history.path, player_factory=Player)
    try:
        root.update()
        assert panel.window.title() == 'Beat candidates and human confirmation · performance unchanged'
        assert panel.downbeat.get() == 'Unknown'
        assert panel.i18n.text('撤销') == 'Undo'
        row = first['beats'][0]
        x = panel.x_at(row['seconds'])
        panel.press(SimpleNamespace(x=x))
        panel.drag(SimpleNamespace(x=x+6))
        panel.release(SimpleNamespace(x=x+6))
        assert panel.edit.value['beats'][0]['seconds'] != row['seconds']
        panel.downbeat.set(panel.i18n.text('首拍'))
        panel.meter.set('3/4')
        panel.unit.set('quarter')
        panel.apply_fields()
        assert panel.edit.value['beats'][0]['downbeat'] is True
        before_thinning = copy.deepcopy(panel.edit.value)
        panel.thin(1)
        assert len(panel.edit.value['beats']) == len(before_thinning['beats'])//2
        assert all(r['meter'] is None and r['downbeat'] is None for r in panel.edit.value['beats'])
        panel.undo(False)
        assert panel.edit.value == before_thinning
        panel.add(.1)
        panel.delete()
        panel.undo(False)
        panel.undo(True)
        panel.play('midi')
        panel.play('clicks')
        assert [c[0] for c in panel.player.calls] == ['midi', 'audio']
        # Render the MIDI+clicks handler with a local synthetic renderer, never a device.
        import soundfile as sf
        def render(args, cancel, timeout):
            sf.write(str(args[3]), np.zeros(22050*10), 22050)
        monkeypatch.setattr('piano_assistant.climax_render.resolve_tools', lambda: ('mock-synth', 'mock-font'))
        monkeypatch.setattr('piano_assistant.climax_render.run_process', render)
        panel.play('midi_clicks')
        assert panel.player.calls[-1][0] == 'audio'
        monkeypatch.setattr('piano_assistant.beat_review_ui.messagebox.askyesno', lambda *a, **k: False)
        panel.save(True)
        assert history.read() == first
        monkeypatch.setattr('piano_assistant.beat_review_ui.messagebox.askyesno', lambda *a, **k: True)
        panel.save(True)
        assert history.read()['status'] == 'user_confirmed'
        panel.reload()
        assert panel.edit.value == history.read()
        panel.revision_choice.set('1 · candidate')
        panel.restore()
        assert panel.edit.value['status'] == 'candidate'
        panel.add(.2)
        saved = history.read()
        panel.close()
        assert history.read() == saved
    finally:
        if panel.window.winfo_exists():
            panel.close()
        root.destroy()


def test_review_window_actual_entry(project, monkeypatch):
    from piano_assistant.review_ui import ReviewWindow, create_root
    root = create_root()
    root.withdraw()
    window = ReviewWindow(root, project, player_factory=Player, language='zh')
    try:
        window.start.set('0')
        window.end.set('2.4')
        window.open_beat_review()
        panel = window.beat_review_window
        assert panel.edit.value['source']['revision'] == 0
        assert panel.edit.value['source']['alignment_status'] == 'declared_not_acoustically_verified'
        panel.close()
    finally:
        window.close()
