import copy
from types import SimpleNamespace

import numpy as np
import pytest

from piano_assistant import beat_review as br
from piano_assistant import beat_gap_suggestions as gap
from tests.test_beat_review import midi, document, Player


@pytest.fixture
def source_document(document):
    d=copy.deepcopy(document)
    times=[.3+i*.22 for i in range(7)]+[2.42+i*.22 for i in range(10)]
    d['beats']=[dict(id='b%d'%i,seconds=t,break_before=i in (0,7),downbeat=None,meter=None,
                     pulse_unit='unknown',origin='midi_onset_candidate') for i,t in enumerate(times)]
    d['inference']['onset_seconds']=times
    d['gap_suggestions']=gap.suggest_gaps(d)['gap_suggestions']
    return d


def build(d):
    return gap.rest_continuation_options(d,'gap-b6-b7',
        dict(status='user_declared_normal_rest',anchor_ids=['b6','b7'],quote='正常休止，节拍应该持续'),
        ['b14','b15','b16'],'前三个新增补点听起来合适')


def test_two_count_options_keep_all_points_and_local_feedback(source_document):
    before=copy.deepcopy(source_document)
    baseline,options=build(source_document)
    assert source_document==before
    assert [v['rest_continuation']['cycles'] for v in options]==[4,3]
    assert baseline['beats']==before['beats'] and baseline['status']=='candidate'
    for value in options:
        old={r['id']:r for r in before['beats']}
        assert [r for r in value['beats'] if r['id'] in old]==before['beats']
        assert sum(gap.heard_suitable(value,r) for r in value['beats'])==3
        new=[r for r in value['beats'] if r['id'] not in old]
        assert len(new)==value['rest_continuation']['cycles']-1
        assert all(r['meter'] is None and r['downbeat'] is None and not gap.heard_suitable(value,r) for r in new)
        positions=[before['beats'][6]['seconds']]+[r['seconds'] for r in new]+[before['beats'][7]['seconds']]
        assert np.ptp(np.diff(positions))>.001  # Smooth tempo excursion, not forced equal spacing.


@pytest.mark.parametrize('target',['anchor','support','existing_inside'])
def test_stale_context_or_existing_points_not_silently_reused(source_document,target):
    d=copy.deepcopy(source_document)
    if target=='anchor':d['beats'][6]['seconds']+=.01
    elif target=='support':d['beats'][2]['seconds']+=.01
    else:
        row=dict(d['beats'][6],id='inside',seconds=1.9)
        d['beats'].append(row);d['beats'].sort(key=lambda r:r['seconds'])
    with pytest.raises(ValueError):build(d)


def test_user_rest_statement_is_required(source_document):
    with pytest.raises(ValueError,match='normal-rest'):
        gap.rest_continuation_options(source_document,'gap-b6-b7',{},['b14'],'suitable')


def test_save_reload_delete_undo_and_local_verdict_invalidation(source_document,tmp_path):
    baseline,options=build(source_document)
    original=copy.deepcopy(options[0])
    h=br.History(tmp_path/'review.sqlite');saved=h.append(original,0)
    assert h.read()==saved
    edit=br.EditSession(saved)
    accepted=next(r for r in edit.value['beats'] if gap.heard_suitable(edit.value,r))
    edit.update(accepted['id'],seconds=accepted['seconds']+.02)
    moved=next(r for r in edit.value['beats'] if r['id']==accepted['id'])
    assert not gap.heard_suitable(edit.value,moved)
    edit.undo()
    assert gap.heard_suitable(edit.value,next(r for r in edit.value['beats'] if r['id']==accepted['id']))
    added=next(r for r in edit.value['beats'] if r['id'].startswith('rest-'))
    edit.delete(added['id']);edit.undo();assert edit.value==saved
    edit.redo();second=h.append(edit.value,1)
    assert h.read()==second and h.read(1)==saved
    assert second['status']=='candidate' and br.model_context(second)['status']=='unknown'


def test_audition_changes_only_new_click_windows(source_document):
    baseline,options=build(source_document)
    sr=8000;y=np.zeros(80000);a=br.render_clicks(y,sr,baseline)
    for value in options:
        b=br.render_clicks(y,sr,value);mask=np.zeros(len(a),dtype=bool)
        for row in value['beats']:
            if row['id'].startswith('rest-'):
                i=round(row['seconds']*sr);mask[i:i+int(.035*sr)]=True
        assert np.max(np.abs((b-a)[~mask]))==0


def test_actual_tk_new_point_drag_undo_cancel(source_document,tmp_path):
    import tkinter as tk
    from piano_assistant.beat_review_ui import BeatReviewWindow
    _,options=build(source_document)
    h=br.History(tmp_path/'gui.sqlite');saved=h.append(options[0],0)
    root=tk.Tk();root.withdraw();panel=BeatReviewWindow(root,saved,h.path,player_factory=Player)
    try:
        root.update()
        row=next(r for r in saved['beats'] if r['id'].startswith('rest-'))
        x=panel.x_at(row['seconds']);panel.press(SimpleNamespace(x=x));panel.release(SimpleNamespace(x=x+6))
        assert next(r for r in panel.edit.value['beats'] if r['id']==row['id'])['seconds']!=row['seconds']
        panel.undo(False);assert panel.edit.value==saved
        panel.select(row['id']);panel.delete();panel.close()
        assert h.read()==saved  # Closing does not save deletions.
    finally:
        if panel.window.winfo_exists():panel.close()
        root.destroy()
