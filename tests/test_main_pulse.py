import copy
import json
from pathlib import Path

import numpy as np
import pytest

from piano_assistant import beat_review as br
from piano_assistant import main_pulse as mp
from tests.test_beat_review import midi, document, Player


def synthetic_cases():
    two=[.5+i*.25 for i in range(25)]
    three=[.5+i*.2 for i in range(31)]
    accel=[.5]
    slow=[.5]
    for i in range(24):
        accel.append(accel[-1]+.32-i*.004)
        slow.append(slow[-1]+.18+i*.004)
    return {
        'two_subdivisions':dict(dense=two,truth=two[::2]),
        'three_subdivisions':dict(dense=three,truth=three[::3]),
        'syncopated_melody':dict(dense=two,truth=two[::2],melody_shift=.125),
        'accelerando':dict(dense=accel,truth=accel[::2]),
        'ritardando':dict(dense=slow,truth=slow[::2]),
        'missing_point':dict(dense=two[:9]+two[10:],truth=two[::2]),
        'extra_point':dict(dense=sorted(two+[2.83]),truth=two[::2]),
        'normal_rest':dict(dense=two,truth=two[::2],rest=[2.0,3.0]),
        'free_pause':dict(dense=two[:10]+[t+2 for t in two[10:]],truth=None),
        'empty':dict(dense=[],truth=None),
    }


def make_case(template, case):
    d=copy.deepcopy(template)
    d['beats']=[dict(id='dense%d'%i,seconds=t,downbeat=None,meter=None,pulse_unit='unknown',
        break_before=(i==0),origin='inferred_gap' if case.get('rest',[0,0])[0]<t<case.get('rest',[0,0])[1]
        else 'midi_onset_candidate') for i,t in enumerate(case['dense'])]
    d['selection_seconds']=[0,12]
    d['inference']['onset_seconds']=[r['seconds'] for r in d['beats'] if r['origin']!='inferred_gap']
    notes=[]
    for i,t in enumerate(case['dense']):
        if case.get('rest',[0,0])[0]<t<case.get('rest',[0,0])[1]:continue
        notes.append(dict(id='n%d'%i,pitch=48,start_seconds=t,end_seconds=t+.1))
    for i,t in enumerate(case['truth'] or []):
        t+=case.get('melody_shift',0)
        notes.append(dict(id='m%d'%i,pitch=76,start_seconds=t,end_seconds=t+.4))
    return d,notes


def synthetic_report(template):
    report={}
    for name,case in synthetic_cases().items():
        d,notes=make_case(template,case)
        phases=[mp.phase_candidate(d,i,notes) for i in (0,1)]
        truth=case['truth']
        results=[]
        for phase in phases:
            times=[r['seconds'] for r in phase['beats']]
            error=[min(abs(t-b) for b in truth) for t in times] if truth else []
            covered=[min(abs(t-b) for t in times) for b in truth] if truth and times else []
            results.append(dict(seconds=times,nearest_reference_max_ms=max(error)*1000 if error else None,
                reference_covered_50ms=sum(e<=.05 for e in covered),reference_count=len(truth) if truth else None,
                unknown_intervals=[e for e in phase['pulse_layers']['interval_evidence'] if e['status']=='unknown'],
                status=phase['status']))
        report[name]=dict(reference_basis='Hand-authored synthetic main-pulse seconds; not real-song accuracy',
            dense_seconds=case['dense'],reference_seconds=truth,phases=results)
        if name=='three_subdivisions':
            anchors=[dict(seconds=truth[0],ordinal=0),dict(seconds=truth[-1],ordinal=len(truth)-1)]
            fitted=mp.constrain_with_anchors(phases[0],anchors)
            times=[r['seconds'] for r in fitted['beats']]
            report[name]['explicit_3_to_1_anchor_example']=dict(seconds=times,
                max_error_ms=max(abs(a-b) for a,b in zip(times,truth))*1000,
                anchors=anchors,spans=fitted['pulse_layers']['anchor_spans'])
    return report


@pytest.mark.parametrize('name',list(synthetic_cases()))
def test_synthetic_main_pulse_hypotheses(document,name):
    case=synthetic_cases()[name];d,notes=make_case(document,case);before=copy.deepcopy(d)
    p,q=[mp.phase_candidate(d,i,notes) for i in (0,1)]
    assert d==before
    assert [r['seconds'] for r in p['beats']]==case['dense'][::2]
    assert [r['seconds'] for r in q['beats']]==case['dense'][1::2]
    assert all(r['downbeat'] is None and r['meter'] is None and r['pulse_unit']=='unknown' for r in p['beats'])
    assert p['status']=='candidate' and not p['pulse_layers']['ratio_confirmed']
    if name in ('two_subdivisions','normal_rest','syncopated_melody','accelerando','ritardando'):
        assert [r['seconds'] for r in p['beats']]==case['truth']
    if name in ('missing_point','extra_point','free_pause'):
        assert any(e['status']=='unknown' for e in p['pulse_layers']['interval_evidence'])
        assert any(r['main_basis']['status']=='unknown' for r in p['beats'])
    if name=='three_subdivisions':
        assert [r['seconds'] for r in p['beats']]!=case['truth']
        fitted=mp.constrain_with_anchors(p,[dict(seconds=.5,ordinal=0),dict(seconds=6.5,ordinal=10)])
        assert np.allclose([r['seconds'] for r in fitted['beats']],case['truth'])
        assert fitted['pulse_layers']['anchor_spans'][0]['dense_intervals_per_main']==3
    if name=='empty':assert p['inference']['status']=='unknown'


def test_anchors_off_grid_variable_timing_and_bounds(document):
    d,notes=make_case(document,synthetic_cases()['ritardando']);p=mp.phase_candidate(d,0,notes)
    times=[r['seconds'] for r in d['beats']]
    anchors=[dict(seconds=times[2]+.03,ordinal=0),dict(seconds=times[20]+.05,ordinal=7)]
    fitted=mp.constrain_with_anchors(p,anchors)
    new=[r for r in fitted['beats'] if r['origin'] in ('manual_main_anchor','anchor_interpolation_hypothesis')]
    assert len(new)==8 and new[0]['seconds']==anchors[0]['seconds'] and new[-1]['seconds']==anchors[-1]['seconds']
    assert np.ptp(np.diff([r['seconds'] for r in new]))>.01
    assert fitted['pulse_layers']['dense_document']==d
    assert fitted['status']=='candidate'


def test_free_pause_no_fabricated_bridge_even_if_continuity_checked(document):
    d,notes=make_case(document,synthetic_cases()['free_pause']);p=mp.phase_candidate(d,0,notes)
    a,b=d['beats'][8]['seconds'],d['beats'][12]['seconds']
    for continuity in (False,True):
        v=mp.constrain_with_anchors(p,[dict(seconds=a,ordinal=0),dict(seconds=b,ordinal=4)],continuity)
        assert not [r for r in v['beats'] if a<r['seconds']<b]
        assert v['pulse_layers']['anchor_spans'][0]['status']=='unknown'


def test_missing_extra_require_explicit_local_continuity(document):
    for name in ('missing_point','extra_point'):
        d,_=make_case(document,synthetic_cases()[name]);p=mp.phase_candidate(d,0)
        anchors=[dict(seconds=2,ordinal=0),dict(seconds=4,ordinal=4)]
        v=mp.constrain_with_anchors(p,anchors)
        assert not [r for r in v['beats'] if 2<r['seconds']<4]
        v=mp.constrain_with_anchors(p,anchors,True)
        assert [r['seconds'] for r in v['beats'] if 2<r['seconds']<4]==[2.5,3,3.5]
        assert v['pulse_layers']['anchor_spans'][0]['status']=='unknown'


def test_bad_anchors_and_dense_binding(document):
    p=mp.phase_candidate(document,0)
    for anchors in ([dict(seconds=.1,ordinal=0)],
                    [dict(seconds=1,ordinal=0),dict(seconds=2,ordinal=0)],
                    [dict(seconds=float('nan'),ordinal=0),dict(seconds=2,ordinal=1)]):
        with pytest.raises(ValueError):mp.constrain_with_anchors(p,anchors)
    p['pulse_layers']['dense_document']['beats'][0]['seconds']+=.01
    with pytest.raises(ValueError):br.validate(p)


def test_save_reload_undo_cancel_and_stale_source(document,tmp_path):
    p=mp.phase_candidate(document,0);h=br.History(tmp_path/'main.sqlite');saved=h.append(p,0)
    assert h.read()==saved
    edit=br.EditSession(saved)
    a,b=[saved['beats'][i]['seconds'] for i in (1,4)]
    edit.replace(mp.constrain_with_anchors(edit.value,[dict(seconds=a,ordinal=0),dict(seconds=b,ordinal=3)]))
    edit.undo();assert edit.value==saved
    edit.redo();v2=h.append(edit.value,1);assert h.read()==v2 and h.read(1)==saved
    edit.delete(edit.value['beats'][0]['id']);assert h.read()==v2
    assert br.model_context(v2)['status']=='unknown'
    context=br.model_context(v2,include_candidates=True)
    assert context['pulse_role']=='main_pulse_candidate' and context['subdivision_status']=='candidate'
    path=Path(document['source_spec']['audio']);path.write_bytes(path.read_bytes()+b'changed')
    with pytest.raises(ValueError,match='stale_source'):br.require_fresh(v2)
    with pytest.raises(ValueError,match='stale_source'):h.append(v2,2)


def test_tk_sparse_anchor_phase_undo_cancel(document,tmp_path):
    import tkinter as tk
    from piano_assistant.beat_review_ui import BeatReviewWindow
    p=mp.phase_candidate(document,0);h=br.History(tmp_path/'gui.sqlite');saved=h.append(p,0)
    root=tk.Tk();root.withdraw();ui=BeatReviewWindow(root,saved,h.path,player_factory=Player)
    try:
        root.update();assert ui.main_mode
        a,b=[saved['beats'][i]['seconds'] for i in (1,4)]
        ui.anchor_text.set('%s:0;%s:3'%(a,b));ui.apply_anchors()
        assert len(ui.edit.value['pulse_layers']['anchors'])==2
        ui.undo(False);assert ui.edit.value==saved
        ui.thin(1);assert ui.edit.value['pulse_layers']['phase']==1
        ui.undo(False);assert ui.edit.value==saved
        ui.move(saved['beats'][1]['id'],a+.01);ui.close()
        assert h.read()==saved
    finally:
        if ui.window.winfo_exists():ui.close()
        root.destroy()
