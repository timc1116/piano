import copy
from pathlib import Path

import numpy as np
import pytest

from piano_assistant import beat_review as br
from piano_assistant import main_pulse as mp
from tests.test_beat_review import midi, document, Player


def case(template, variable=False):
    d=copy.deepcopy(template)
    times=[.3]
    for i in range(27):times.append(times[-1]+(.20+i*.001 if variable else .22))
    # Missing subdivisions at indices 10 and 22; stop repair at second gap.
    d['beats']=[dict(id='d%d'%i,seconds=t,downbeat=None,meter=None,pulse_unit='unknown',
        break_before=i==0,origin='midi_onset_candidate') for i,t in enumerate(times) if i not in (10,22)]
    d['inference']['onset_seconds']=[r['seconds'] for r in d['beats']]
    return mp.phase_candidate(d,1),times


def reconnect(d):
    return mp.reconnect_after_gap(d,'d9','d11',dict(pulse_continues=True,quote='The first part matches; pulse continues here.'))


@pytest.mark.parametrize('variable',[False,True])
def test_local_reconnect_preserves_prefix_dense_suffix_and_variable_time(document,variable):
    d,times=case(document,variable);before=copy.deepcopy(d);v=reconnect(d)
    assert d==before and v['pulse_layers']['dense_document']==d['pulse_layers']['dense_document']
    assert v['status']=='candidate' and v['pulse_layers']['phase'] is None
    assert v['pulse_layers']['stride_hypothesis'] is None
    assert [r for r in v['beats'] if r['seconds']<=times[9]]==[r for r in d['beats'] if r['seconds']<=times[9]]
    assert [r for r in v['beats'] if r['seconds']>times[21]]==[r for r in d['beats'] if r['seconds']>times[21]]
    repaired=[r for r in v['beats'] if times[9]<r['seconds']<=times[21]]
    assert [r['seconds'] for r in repaired]==times[11:22:2]
    if variable:assert np.ptp(np.diff([r['seconds'] for r in repaired]))>.005
    assert all(r['meter'] is None and r['downbeat'] is None and r['pulse_unit']=='unknown' for r in repaired)
    assert v['pulse_layers']['reconnection']['next_unknown_interval']['left_id']=='d21'
    assert not any(mp.segment_supported(v,r) for r in repaired)


def test_requires_feedback_and_matching_unedited_anchors(document):
    d,_=case(document)
    with pytest.raises(ValueError,match='continuity'):mp.reconnect_after_gap(d,'d9','d11',{})
    edit=br.EditSession(d);left=next(r for r in d['beats'] if r['main_basis']['dense_id']=='d9')
    edit.update(left['id'],seconds=left['seconds']+.01)
    with pytest.raises(ValueError,match='changed'):reconnect(edit.value)
    with pytest.raises(ValueError,match='adjacent'):mp.reconnect_after_gap(d,'d9','d12',dict(pulse_continues=True,quote='yes'))


def test_reject_long_pause_or_single_regular_interval(document):
    d,_=case(document);dense=copy.deepcopy(d['pulse_layers']['dense_document'])
    for row in dense['beats']:
        if row['seconds']>dense['beats'][9]['seconds']:row['seconds']+=2
    dense['selection_seconds']=[0,10]
    paused=mp.phase_candidate(dense,1)
    with pytest.raises(ValueError,match='short gap'):reconnect(paused)
    dense=copy.deepcopy(document)
    p=mp.phase_candidate(dense,1)
    # Its adjacent normal interval must never trigger the one-missing-cycle rule.
    with pytest.raises(ValueError):
        mp.reconnect_after_gap(p,dense['beats'][1]['id'],dense['beats'][2]['id'],dict(pulse_continues=True,quote='yes'))


def test_save_read_edit_undo_cancel_and_local_feedback(document,tmp_path):
    d,_=case(document);v=reconnect(d);h=br.History(tmp_path/'repair.sqlite');saved=h.append(v,0)
    assert h.read()==saved
    edit=br.EditSession(saved);prefix=saved['beats'][1]
    assert mp.segment_supported(saved,prefix)
    edit.update(prefix['id'],seconds=prefix['seconds']+.01)
    assert not mp.segment_supported(edit.value,next(r for r in edit.value['beats'] if r['id']==prefix['id']))
    edit.undo();assert edit.value==saved
    row=next(r for r in saved['beats'] if r['origin']=='local_phase_reconnection_candidate')
    edit.delete(row['id']);edit.undo();assert edit.value==saved
    edit.redo();second=h.append(edit.value,1);assert h.read()==second and h.read(1)==saved
    edit.update(prefix['id'],seconds=prefix['seconds']+.02)
    assert h.read()==second  # Discarding memory changes does not save them.
    assert br.model_context(saved)['status']=='unknown'
    p=Path(d['source_spec']['audio']);p.write_bytes(p.read_bytes()+b'changed')
    with pytest.raises(ValueError,match='stale_source'):br.require_fresh(saved)


def test_audio_unchanged_outside_removed_and_added_clicks(document):
    d,_=case(document);v=reconnect(d);sr=8000;samples=np.zeros(sr*10)
    a,b=[br.render_clicks(samples,sr,x) for x in (d,v)]
    r=v['pulse_layers']['reconnection'];mask=np.zeros(len(a),dtype=bool)
    for point in r['removed_main_points']+r['new_main_points']:
        i=round(point['seconds']*sr);mask[i:i+int(.035*sr)]=True
    assert np.max(np.abs((b-a)[~mask]))==0
    assert np.max(np.abs(b-a))>.1


def test_actual_tk_local_repair_drag_undo_close(document,tmp_path):
    import tkinter as tk
    from piano_assistant.beat_review_ui import BeatReviewWindow
    d,_=case(document);h=br.History(tmp_path/'gui.sqlite');saved=h.append(reconnect(d),0)
    root=tk.Tk();root.withdraw();ui=BeatReviewWindow(root,saved,h.path,player_factory=Player)
    try:
        root.update();r=next(r for r in saved['beats'] if r['origin']=='local_phase_reconnection_candidate')
        ui.select(saved['beats'][0]['id']);ui.move(r['id'],r['seconds']+.01)
        ui.undo(False);assert ui.edit.value==saved
        ui.select(r['id']);ui.delete();ui.close();assert h.read()==saved
    finally:
        if ui.window.winfo_exists():ui.close()
        root.destroy()


def test_second_repair_retains_history_without_extending_heard_prefix(document):
    d,times=case(document,True)
    first=reconnect(d)
    # The next missing subdivision leaves the current phase on d23; arrange a
    # second short ambiguous interval after that point in a separate fixture.
    dense=copy.deepcopy(first['pulse_layers']['dense_document'])
    dense['beats']=[r for r in dense['beats'] if r['id']!='d24']
    second_input=mp.phase_candidate(dense,1)
    left=next(r for r in dense['beats'] if r['id']=='d23')
    # Explicit local phase at d23 then d26, preserving the original feedback.
    before=[r for r in first['beats'] if r['seconds']<=left['seconds']]
    if not any(r['seconds']==left['seconds'] for r in before):
        before.append(dict(id='manual-d23',seconds=left['seconds'],downbeat=None,meter=None,
            pulse_unit='unknown',break_before=True,origin='manual',main_basis={'dense_id':'d23'}))
    after=[dict(id='old-d26',seconds=times[26],downbeat=None,meter=None,pulse_unit='unknown',
        break_before=True,origin='main_phase_hypothesis',main_basis={'dense_id':'d26'})]
    second_input['beats']=before+after
    second_input['segment_review']=copy.deepcopy(first['segment_review'])
    second_input['pulse_layers']['reconnection']=copy.deepcopy(first['pulse_layers']['reconnection'])
    v=mp.reconnect_after_gap(second_input,'d23','d25',{'pulse_continues':True,'quote':'Still continuous here'},
        preserve_existing_feedback=True)
    assert v['segment_review']==first['segment_review']
    assert v['pulse_layers']['reconnection_history']==[first['pulse_layers']['reconnection']]
    assert v['beats'][:len(before)]==before
    assert not any(mp.segment_supported(v,r) for r in v['beats'] if r['seconds']>times[9])
