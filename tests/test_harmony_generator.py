import copy
import base64
import pytest
from tests.test_harmony_preservation import fixture
from piano_assistant.harmony_preservation import prepare
from piano_assistant.harmony_generator import generate
from piano_assistant.harmony_workspace import HarmonyWorkspace
from piano_assistant.climax_midi import read_midi


def test_generated_candidates_preserve_events_and_survive_history(tmp_path):
    piece,raw=fixture(tmp_path)
    request=prepare(piece,raw,0,1,['lh-c'],['rh-c','rh-e','rh-g'],True)
    before=copy.deepcopy(request)
    candidates=generate(request)
    assert 1<=len(candidates)<=2 and request==before
    a,_=read_midi(raw)
    w=HarmonyWorkspace(request)
    for value in candidates:
        assert value['provenance']['method']=='local_triad_rules_v1'
        assert value['changed_ids']==['lh-c']
        b,_=read_midi(base64.b64decode(value['midi_base64']))
        assert len(a.tracks)==len(b.tracks)
        for ta,tb in zip(a.tracks,b.tracks):
            assert len(ta)==len(tb)
            for x,y in zip(ta,tb):
                xd,yd=x.dict(),y.dict()
                if x.type in ('note_on','note_off'):xd.pop('note');yd.pop('note')
                assert xd==yd
        w.select(value);w.undo();w.redo();assert w.current==value
        saved=w.save(tmp_path/'saved');opened=HarmonyWorkspace.reopen(saved)
        assert opened.current==value and opened.export(tmp_path/'midi').read_bytes()==w.midi()
        assert w.midi(True)==raw
    assert [v['midi_sha256'] for v in generate(request)]==[v['midi_sha256'] for v in candidates]


def test_no_automatic_confirmation(tmp_path):
    piece,raw=fixture(tmp_path)
    request=prepare(piece,raw,0,1,['lh-c'],['rh-c'],True)
    request['phrase']['status']='candidate'
    with pytest.raises(ValueError):generate(request)


def test_generate_button_archives_and_selects_without_playing(tmp_path):
    import tkinter as tk
    from types import SimpleNamespace
    from piano_assistant.harmony_workspace_ui import HarmonyPanel
    piece,raw=fixture(tmp_path)
    request=prepare(piece,raw,0,1,['lh-c'],['rh-c','rh-e','rh-g'],True)
    root=tk.Tk();root.withdraw()
    host=SimpleNamespace(session=SimpleNamespace(path=tmp_path/'demo.piano'),stop=lambda:None)
    panel=HarmonyPanel(root,host,request)
    try:
        panel.generate()
        assert panel.player is None
        assert panel.workspace.current['provenance']['method']=='local_triad_rules_v1'
        paths=list((panel.folder/'revisions').glob('*.harmony.json'))
        assert paths
        for path in paths:assert HarmonyWorkspace.reopen(path).midi(True)==raw
        panel.undo();assert panel.workspace.current is None
        panel.redo();assert panel.workspace.current is not None
    finally:
        panel.destroy();root.destroy()
