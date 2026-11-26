"""Actual project data transactions; Qt input/rendering is checked separately."""
from copy import deepcopy
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'.ui-runtime/site-packages'))
from PySide6.QtCore import QCoreApplication
from piano_assistant.qt_workspace import WorkspaceBridge
from piano_assistant.workspace_model import WorkspaceModel
from piano_assistant import project_store as store
from test_project_store import inputs, project
from test_workspace_model import digest


@pytest.fixture
def bridge(project):
    app = QCoreApplication.instance() or QCoreApplication([])
    b = WorkspaceBridge()
    b.model = WorkspaceModel(project)
    b.view_start, b.view_end = 0., 2.
    yield b
    b.close()


@pytest.mark.parametrize('kind,seconds,value,expected', [
    ('left', .1234567, 0, {'start': .3734567, 'end': 1.}),
    ('right', .1234567, 0, {'start': .25, 'end': 1.1234567}),
    ('move', .1234567, 3, {'start': .3734567, 'end': 1.1234567, 'pitch': 63}),
    ('velocity', 0, 17, {'velocity': 97}),
])
def test_preview_commit_once_undo_redo_roundtrip(bridge, project, tmp_path, kind, seconds, value, expected):
    b=bridge; original=deepcopy(b.model.piece); source_hash=digest(project)
    assert b.beginGesture('a',kind)
    for fraction in (.2,.5,1):
        b.updateGesture(seconds*fraction,value*fraction)
        assert b.model.piece==original and b.model.index==0
    for k,v in expected.items():
        assert b.preview[k]==pytest.approx(v)
    b.commitGesture()
    assert b.model.index==1
    changed=deepcopy(b.model.piece)
    assert next(n for n in changed['notes'] if n['id']=='b')==original['notes'][1]
    assert changed['pedals']==original['pedals']
    b.undo(); assert b.model.piece==original
    b.redo(); assert b.model.piece==changed
    destination=tmp_path/'drag.piano'
    b.model.save_as(destination)
    assert store.read_version(destination)==changed
    assert store.inspect_project(destination)['assets']==store.inspect_project(project)['assets']
    assert digest(project)==source_hash


@pytest.mark.parametrize('kind', ['left','right','move','velocity'])
def test_cancel_noop_and_invalid_numbers_leave_no_history(bridge, kind):
    b=bridge; original=deepcopy(b.model.piece)
    b.beginGesture('a',kind); b.updateGesture(.1,12); b.escape(); b.commitGesture()
    assert b.model.piece==original and b.model.index==0
    b.beginGesture('a',kind); b.updateGesture(float('nan'),0); b.commitGesture()
    assert b.model.piece==original and b.model.index==0


@pytest.mark.parametrize('kind,delta,value,key,expected', [
    ('left',-100,0,'start',0),('left',100,0,'start',.99),
    ('right',-100,0,'end',.26),('right',100,0,'end',4),
    ('move',-100,-1000,'start',0),('move',100,1000,'end',4),
    ('velocity',0,-1000,'velocity',1),('velocity',0,1000,'velocity',127),
])
def test_bounds_and_minimum(bridge,kind,delta,value,key,expected):
    b=bridge
    b.beginGesture('a',kind); b.updateGesture(delta,value)
    assert b.preview[key]==pytest.approx(expected)
    if kind=='move':
        assert b.preview['end']-b.preview['start']==pytest.approx(.75)
        assert b.preview['pitch'] in (0,127)
    b.commitGesture(); assert not b.error


def test_existing_subminimum_note_is_not_expanded(bridge):
    b=bridge
    b.model.edit('a',{'end':.254})
    b.beginGesture('a','left'); b.updateGesture(1,0)
    assert b.preview['start']==.25 and b.preview['end']==.254
    b.cancelGesture()
    b.beginGesture('a','move'); b.updateGesture(.11,1)
    assert b.preview['end']-b.preview['start']==pytest.approx(.004)
    b.commitGesture(); assert b.model.index==2


def test_protected_note_refused(project):
    app=QCoreApplication.instance() or QCoreApplication([])
    store.annotate_project(project,dict(version='1',status='user_confirmed',updates=[dict(note_id='a',locked=True)]),0)
    b=WorkspaceBridge(); b.model=WorkspaceModel(project)
    try:
        for kind in ('left','right','move','velocity'):
            assert not b.beginGesture('a',kind)
            assert '保护' in b.message
        assert b.model.index==0
    finally:
        b.close()


@pytest.mark.parametrize('edge,delta,result',[
    ('move',.25,(.25,2.25)),('move',100,(2,4)),('move',-100,(0,2)),
    ('left',.7,(.7,2)),('left',100,(1.9,2)),('right',100,(0,4)),('right',-100,(0,.1)),
])
def test_view_range_never_changes_data(bridge,edge,delta,result):
    b=bridge; original=deepcopy(b.model.piece)
    b.beginRange(edge); b.updateRange(delta)
    assert (b.view_start,b.view_end)==pytest.approx(result)
    b.cancelGesture(); assert (b.view_start,b.view_end)==(0,2)
    b.beginRange(edge); b.updateRange(delta); b.commitGesture()
    assert (b.view_start,b.view_end)==pytest.approx(result)
    assert b.model.piece==original and b.model.index==0 and not b.model.dirty
    assert b.manual_view


def test_save_blocked_during_preview(bridge,tmp_path):
    b=bridge; path=tmp_path/'not-published.piano'
    b.beginGesture('a','move'); b.updateGesture(.5,2)
    b.saveAs(str(path)); assert not b.busy and not path.exists()
    b.cancelGesture()


def test_same_pitch_overlap_rejected_without_changing_neighbor(bridge):
    b=bridge; original=deepcopy(b.model.piece)
    b.beginGesture('a','move'); b.updateGesture(1.,4)
    assert not b.gesture['valid'] and 'MIDI' in b.message
    b.commitGesture()
    assert b.model.piece==original and b.model.index==0

def test_workspace_display_snapshot_invalidates_before_observers(bridge, monkeypatch):
    b = bridge
    seen = []
    build = b._build_state
    monkeypatch.setattr(b, '_build_state', lambda: seen.append(b.selected) or build())
    observed = []
    b.changed.connect(lambda: observed.append((b.state['selected'].get('id'), b.state['count'])))
    assert not b.state['selected']
    assert b.state['count'] == 2
    assert seen == ['']
    b.selectNote('a')
    assert observed == [('a', 2)]
    assert b.state['selected']['id'] == 'a'
    assert seen == ['', 'a']
    b.selectNote('b')
    assert observed[-1] == ('b', 2)
    assert seen == ['', 'a', 'b']


def test_legacy_cover_display_snapshot_does_not_cache_action_gate(bridge, monkeypatch):
    from types import SimpleNamespace
    from piano_assistant import suno_api_io

    result = bridge.model.source
    legacy = SimpleNamespace(name='local receipt', result=result)
    states = iter(('unknown', 'accepted', 'ready'))
    reads = []

    def status(spec):
        assert spec is legacy
        value = next(states)
        reads.append(value)
        return value

    monkeypatch.setattr(suno_api_io, 'project_order', lambda model: legacy)
    monkeypatch.setattr(suno_api_io, 'order_state', status)
    monkeypatch.setattr(suno_api_io, 'support_reference', lambda spec: 'trace-fixture')
    assert bridge.state['coverOrderState'] == bridge.state['projectCover']['state'] == 'unknown'
    assert bridge.state['projectCover']['supportReference'] == 'trace-fixture'
    assert reads == ['unknown']
    assert bridge.coverMode()['state'] == 'accepted'
    bridge.changed.emit()
    assert bridge.state['coverOrderState'] == 'ready'
    assert reads == ['unknown', 'accepted', 'ready']
