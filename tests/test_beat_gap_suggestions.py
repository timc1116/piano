import copy
import math
from types import SimpleNamespace

import numpy as np
import pytest

from piano_assistant import beat_review as br
from piano_assistant import beat_gap_suggestions as gap
from tests.test_beat_review import midi, document, Player


def synthetic_cases():
    normal = [.5+i*.5 for i in range(19)]
    slower = [.5+.35*math.expm1(.04*i)/.04 for i in range(19)]
    extension = normal[:9]+[t+.35 for t in normal[9:]]
    stopped = normal[:9]+[t+4 for t in normal[9:]]
    ambiguous = normal[:9]+[t+.25 for t in normal[9:]]
    return dict(normal_rest=(normal, [i for i in range(19) if i not in (8, 9)], [normal[8], normal[9]]),
        ritardando_rest=(slower, [i for i in range(19) if i not in (8, 9)], [slower[8], slower[9]]),
        extension=(extension, list(range(19)), []),
        long_stop=(stopped, list(range(19)), []),
        ambiguous_phase=(ambiguous, list(range(19)), []))


def fixture_document(base, timeline, indices):
    d = copy.deepcopy(base)
    times = [timeline[i] for i in indices]
    intervals = np.diff(times)
    median = float(np.median(intervals))
    d['selection_seconds'] = [0, timeline[-1]+1]
    d['beats'] = [dict(id='b%d' % i, seconds=t, downbeat=None, meter=None, pulse_unit='unknown',
                      origin='midi_onset_candidate', break_before=i == 0 or t-times[i-1]>1.35*median)
                  for i, t in enumerate(times)]
    d['inference']['onset_seconds'] = times
    return d


@pytest.mark.parametrize('name', list(synthetic_cases()))
def test_rests_slowing_extensions_and_stops(document, name):
    timeline, indices, reference = synthetic_cases()[name]
    original = fixture_document(document, timeline, indices)
    frozen = copy.deepcopy(original)
    proposed = gap.suggest_gaps(original)
    new = [r for r in proposed['beats'] if gap.inferred(r)]
    assert original == frozen
    assert [r for r in proposed['beats'] if not gap.inferred(r)] == original['beats']
    assert len(new) == len(reference)
    assert all(abs(r['seconds']-t) < .002 for r, t in zip(new, reference))
    assert all(r['downbeat'] is None and r['meter'] is None and r['inference_basis']['confidence']=='low_uncalibrated' for r in new)
    if name == 'ritardando_rest':
        assert new[1]['seconds']-new[0]['seconds'] > new[0]['seconds']-original['beats'][7]['seconds']
    if name in ('extension', 'long_stop', 'ambiguous_phase'):
        assert any(e['status']=='unknown' for e in proposed['gap_suggestions']['assessments'])


def test_sparse_edges_conflicts_and_no_recursive_propagation(document):
    timeline, indices, _ = synthetic_cases()['normal_rest']
    d = fixture_document(document, timeline, indices)
    s = gap.suggest_gaps(d)
    with pytest.raises(ValueError, match='original anchors'):
        gap.suggest_gaps(s)
    d['inference']['onset_seconds'].append(4.15)  # Off-phase onset hidden by the old detector.
    assert not any(gap.inferred(r) for r in gap.suggest_gaps(d)['beats'])
    d['beats'] = d['beats'][7:12]
    assert not any(gap.inferred(r) for r in gap.suggest_gaps(d)['beats'])


def test_metrically_identical_fermata_is_explicitly_ambiguous(document):
    # A two-pulse gap can be a rest OR an extension. Timing alone cannot decide.
    timeline, indices, _ = synthetic_cases()['normal_rest']
    value = gap.suggest_gaps(fixture_document(document, timeline, indices))
    for row in value['beats']:
        if gap.inferred(row):
            assert 'cannot always be distinguished' in row['inference_basis']['uncertainty']
    assert value['status'] == 'candidate'


def test_added_points_edit_cancel_reload_and_provenance(document, tmp_path):
    # Use real source-bound fixture times within its eight-second interval.
    timeline = [.5+i*.35 for i in range(19)]
    d = fixture_document(document, timeline, [i for i in range(19) if i != 8])
    d['selection_seconds'] = [0, 8]
    s = gap.suggest_gaps(d)
    added = next(r for r in s['beats'] if gap.inferred(r))
    h = br.History(tmp_path/'suggestions.sqlite')
    saved = h.append(s, 0)
    edit = br.EditSession(saved)
    edit.update(added['id'], seconds=added['seconds']+.02)
    moved = next(r for r in edit.value['beats'] if r['id']==added['id'])
    assert gap.inferred(moved) and moved['origin']=='manual'
    assert moved['inference_basis']['suggested_seconds']==added['seconds']
    edit.delete(added['id'])
    edit.undo()
    assert next(r for r in edit.value['beats'] if r['id']==added['id'])==moved
    assert h.read()==saved  # Cancel: no publication of memory edits.
    newer = h.append(edit.value, 1)
    assert h.read()==newer and h.read(1)==saved
    assert br.model_context(newer)['status']=='unknown'


def test_render_audit_catches_missing_click_and_difference_locality(document):
    timeline = [.5+i*.35 for i in range(19)]
    d = fixture_document(document, timeline, [i for i in range(19) if i!=8])
    d['selection_seconds'] = [0, 8]
    s = gap.suggest_gaps(d)
    sr = 8000
    audio = np.zeros(sr*10)
    a = br.render_clicks(audio, sr, d)
    b = br.render_clicks(audio, sr, s)
    check = gap.audit_render(audio, a, audio[:sr*8], sr, d)
    assert check['render_rebuild_max_abs_error']==0
    assert all(e['residual_peak']>.1 for e in check['events'])
    mask = np.zeros(len(a), dtype=bool)
    for row in s['beats']:
        if gap.inferred(row):
            i=round(row['seconds']*sr); mask[i:i+int(.035*sr)] = True
    assert np.max(np.abs((b-a)[~mask]))==0
    broken=a.copy();broken[round(d['beats'][2]['seconds']*sr):round(d['beats'][2]['seconds']*sr)+int(.035*sr)]=0
    assert gap.audit_render(audio, broken, audio[:sr*8], sr, d)['render_rebuild_max_abs_error']>.1


def test_real_tk_suggestion_provenance_drag_delete_cancel(document, tmp_path):
    import tkinter as tk
    from piano_assistant.beat_review_ui import BeatReviewWindow
    timeline = [.5+i*.35 for i in range(19)]
    d = fixture_document(document, timeline, [i for i in range(19) if i!=8])
    d['selection_seconds'] = [0, 8]
    s = gap.suggest_gaps(d)
    h = br.History(tmp_path/'ui.sqlite'); saved=h.append(s,0)
    root=tk.Tk();root.withdraw()
    panel=BeatReviewWindow(root,saved,h.path,player_factory=Player)
    try:
        root.update()
        row=next(r for r in saved['beats'] if gap.inferred(r))
        x=panel.x_at(row['seconds'])
        panel.press(SimpleNamespace(x=x));panel.release(SimpleNamespace(x=x+5))
        assert '推测补点' in panel.message.get()
        assert gap.inferred(next(r for r in panel.edit.value['beats'] if r['id']==row['id']))
        panel.delete();panel.undo(False)
        assert any(r['id']==row['id'] for r in panel.edit.value['beats'])
        panel.close()
        assert h.read()==saved
    finally:
        if panel.window.winfo_exists():panel.close()
        root.destroy()
