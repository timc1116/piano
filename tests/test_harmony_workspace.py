import copy
import json
import wave
import pytest
from piano_assistant.harmony_preservation import prepare
from piano_assistant.harmony_workspace import HarmonyWorkspace, validate_revision
from piano_assistant import suno_local
from tests.test_harmony_preservation import fixture


def workspace(tmp_path):
    piece, raw=fixture(tmp_path)
    return HarmonyWorkspace(prepare(piece,raw,0,1,['lh-c'],['rh-c'],True))


def test_history_export_reopen_and_original(tmp_path):
    w=workspace(tmp_path); original=w.midi(); request=copy.deepcopy(w.request)
    w.edit({'lh-c':47}); first=copy.deepcopy(w.current)
    w.edit({'lh-c':46}); second=copy.deepcopy(w.current)
    w.undo(); assert w.current==first
    w.undo(); assert w.current is None and w.midi()==original
    w.redo(); w.redo(); assert w.current==second
    saved=w.save(tmp_path/'outputs'); reopened=HarmonyWorkspace.reopen(saved)
    assert reopened.current==second
    assert reopened.export(tmp_path/'exports').read_bytes()==w.midi()
    assert reopened.export(tmp_path/'exports').read_bytes()==w.midi()
    assert w.save(tmp_path/'outputs')==saved
    assert w.midi(True)==original and request==w.request
    w.undo(); w.edit({'lh-c':45})
    with pytest.raises(ValueError):w.redo()


@pytest.mark.parametrize('field',['midi','piece','audio','notation','provenance'])
def test_tampered_candidate_refused(tmp_path,field):
    w=workspace(tmp_path); w.edit({'lh-c':47}); value=copy.deepcopy(w.current)
    if field=='midi':value['midi_base64']=w.request['source_midi_base64']
    if field=='piece':value['piece']['notes'][-1]['velocity']+=1
    if field=='audio':value['audio']={'path':'old.wav'}
    if field=='notation':value['notation']={'old':True}
    if field=='provenance':value['provenance']={'method':'suno'}
    with pytest.raises(ValueError):validate_revision(value)


def test_other_request_and_invalid_edit_do_not_switch(tmp_path):
    w=workspace(tmp_path); w.edit({'lh-c':47}); before=copy.deepcopy(w.current)
    other=workspace(tmp_path); other.edit({'lh-c':46})
    with pytest.raises(ValueError):w.select(other.current)
    with pytest.raises(ValueError):w.edit({'rh-c':61})
    assert w.current==before and len(w.history)==1


def wav(path):
    with wave.open(str(path),'wb') as f:
        f.setparams((1,2,8000,0,'NONE','not compressed'));f.writeframes(b'\0\0'*800)
    return path


def test_audition_setup_only_and_controller_retention(tmp_path):
    from piano_assistant.harmony_workspace_ui import audition_bytes
    from piano_assistant.climax_midi import read_midi
    w=workspace(tmp_path); raw=w.midi(); a,_=read_midi(raw); b,_=read_midi(audition_bytes(raw))
    added=len(b.tracks[0])-len(a.tracks[0])
    assert added>0 and b.tracks[0][added:]==a.tracks[0]
    assert b.tracks[1:]==a.tracks[1:] and w.midi()==raw
    assert all(m.time==0 for m in b.tracks[0][:added])


def test_audio_only_intake_reopen_and_corruption(tmp_path):
    source=wav(tmp_path/'synthetic-silent-fixture.wav'); before=source.read_bytes()
    path=suno_local.register(source,tmp_path/'suno','synthetic test','fixture; NOT actual Suno output')
    value=suno_local.load(path)
    assert value['mode']=='audio_only_independent' and value['parts']==[]
    assert value['midi'] is None and value['timeline'] is None and not value['selected_as_final']
    assert not value['origin']['provider_verified'] and source.read_bytes()==before
    from pathlib import Path
    Path(value['audio']['path']).write_bytes(b'broken test copy')
    with pytest.raises(ValueError):suno_local.load(path)
    assert source.read_bytes()==before


def test_widget_selection_history_play_binding_and_close(tmp_path,monkeypatch):
    """Automated callbacks with silent test doubles, NOT Windows desktop/listening QA."""
    import tkinter as tk
    from types import SimpleNamespace
    from piano_assistant import harmony_workspace_ui as ui
    from piano_assistant.climax_midi import read_midi
    w=workspace(tmp_path); root=tk.Tk(); root.withdraw()
    stopped=[]; played=[]; closed=[]
    class Player:
        device_id=0
        def stop(self):stopped.append(True)
        def status(self):return {'mode':'stopped'}
        def close(self):closed.append(True)
    def sequence(path,device_id):
        played.append(path.read_bytes());return None
    monkeypatch.setattr(ui,'WindowsPlayer',Player)
    monkeypatch.setattr(ui,'MidiSequence',sequence)
    host=SimpleNamespace(session=SimpleNamespace(path=tmp_path/'test.piano'),stop=lambda:stopped.append(True))
    panel=ui.HarmonyPanel(root,host,w.request)
    try:
        panel.table.selection_set('lh-c')
        monkeypatch.setattr(ui.simpledialog,'askinteger',lambda *a,**k:47)
        panel.edit(); first=copy.deepcopy(panel.workspace.current)
        panel.play(True); panel.play(False)
        assert played[0]!=played[1] and stopped
        midi,_=read_midi(played[1]); assert any(m.type=='note_on' and m.note==47 for t in midi.tracks for m in t)
        panel.undo(); assert panel.workspace.current is None
        panel.redo(); assert panel.workspace.current==first
        path=panel.workspace.save(tmp_path/'saved')
        monkeypatch.setattr(ui.filedialog,'askopenfilename',lambda **k:str(path))
        panel.open_revision(); assert panel.workspace.current==first
    finally:
        root.destroy()
    assert closed and not __import__('pathlib').Path(panel.temp.name).exists()


@pytest.mark.parametrize('field',['parts','midi','selected_as_final','provider'])
def test_audio_cannot_claim_note_data_or_api_verification(tmp_path,field):
    path=suno_local.register(wav(tmp_path/'test.wav'),tmp_path/'suno','test','synthetic')
    value=json.loads(path.read_text('utf8'))
    if field=='parts':value[field]=[{'id':'old-piano'}]
    elif field=='midi':value[field]='old.mid'
    elif field=='selected_as_final':value[field]=True
    else:value['origin']['provider_verified']=True
    path.write_text(json.dumps(value),'utf8')
    with pytest.raises(ValueError):suno_local.load(path)
