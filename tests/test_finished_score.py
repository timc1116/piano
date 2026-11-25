import copy
import json
import pytest
from piano_assistant import finished_score as fs
from piano_assistant.climax_midi import export_bytes, import_arranged_midi
from tests.test_ensemble_score import sample, read_segments
from piano_assistant.ensemble_score import score_tree


def envelope(tmp_path,kind='ensemble'):
    doc=sample(tmp_path,kind)
    audio=tmp_path/'asset.bin';audio.write_bytes(b'fixture, not listening audio')
    return fs.create(doc,assets={'audio':fs.asset(audio)},parts={k:dict(origin='model_note_json',evidence='synthetic fixture')
        for k in ['source-piano']+[t['id'] for t in doc['tracks']]},model={'name':'synthetic'},evidence='fixture explicit source membership',label='synthetic')


def preview(value):
    piece=value['document']['source']['piece']
    return fs.proposal(value,piece['time_grid'],{n['note_id']:n['hand']['value'] for n in piece['annotations']['notes']})


def test_save_readback_and_tamper(tmp_path):
    value=envelope(tmp_path)
    assert not value['selected_as_final'] and value['timeline'] is None
    path=fs.save(value,tmp_path/'saved')
    assert fs.validate(json.loads(path.read_text()))==value
    Path=__import__('pathlib').Path
    Path(value['assets']['audio']['path']).write_bytes(b'changed')
    with pytest.raises(ValueError,match='校验'): fs.validate(value)


@pytest.mark.parametrize('kind',['ensemble','piano','melody'])
def test_preview_cancel_confirm_exact_events(tmp_path,kind):
    value=envelope(tmp_path,kind);before=copy.deepcopy(value)
    proposed=preview(value)
    assert not proposed['issues']
    assert value==before # cancellation has no mutation
    confirmed=fs.confirm(value,proposed)
    assert confirmed['document']==before['document']
    assert export_bytes(confirmed['document'])==export_bytes(before['document'])
    assert read_segments(score_tree(proposed['document']))==read_segments(score_tree(before['document']))
    path=tmp_path/'roundtrip.mid';path.write_bytes(export_bytes(confirmed['document']))
    assert import_arranged_midi(path)['tracks']==before['document']['tracks']


def test_revision_invalidates_and_preview_stale(tmp_path):
    value=envelope(tmp_path);p=preview(value)
    doc=copy.deepcopy(value['document']);doc['revision']+=1
    doc['tracks'][0]['notes'][0]['pitch']+=1
    changed=fs.revise(fs.confirm(value,p),doc)
    assert changed['notation'] is None and changed['timeline'] is None
    assert changed['audio_document_sha256']!=changed['document_sha256']
    with pytest.raises(ValueError,match='过期'):fs.confirm(changed,p)
    other=copy.deepcopy(value);other['output_id']='other'
    with pytest.raises(ValueError,match='过期'):fs.confirm(other,p)


def test_unknown_grid_and_hands_rejected(tmp_path):
    value=envelope(tmp_path)
    with pytest.raises(ValueError):fs.proposal(value,{}, {})
    with pytest.raises(ValueError,match='左右手'):fs.proposal(value,value['document']['source']['piece']['time_grid'],{})
    with pytest.raises(ValueError,match='三连音'):fs.proposal(value,{}, {},3)


def test_full_rearrangement_and_missing_identity_rejected(tmp_path):
    value=envelope(tmp_path);value['mode']='full_rearrangement'
    with pytest.raises(ValueError,match='整曲'):fs.validate(value)
    value['mode']='verified_additive';value['parts'].pop('source-piano')
    with pytest.raises(ValueError,match='来源'):fs.validate(value)


def test_panel_selection_edit_undo_redo_reopen(tmp_path,monkeypatch):
    import tkinter as tk
    from types import SimpleNamespace
    from piano_assistant.finished_ui import FinishedPanel
    from piano_assistant import finished_ui
    from piano_assistant.climax import edit_document
    value=envelope(tmp_path)
    path=fs.save(value,tmp_path/'candidates')
    root=tk.Tk();root.withdraw()
    host=SimpleNamespace(session=SimpleNamespace(path=tmp_path/'demo.piano'),
        start=tk.StringVar(root,value='0'),end=tk.StringVar(root,value='8'),stop=lambda:None)
    panel=FinishedPanel(root,host)
    try:
        assert panel.finished is None
        monkeypatch.setattr(finished_ui.filedialog,'askopenfilename',lambda **k:str(path))
        panel.open_version()
        assert panel.finished['output_id']==value['output_id'] and not panel.history
        panel.commit(edit_document(panel.document,'track-0',note_id='n0-0',changes={'pitch':70}))
        assert panel.finished['parts']['track-0']['origin']=='manual_correction'
        assert panel.finished['parts']['source-piano']['origin']=='model_note_json'
        with pytest.raises(ValueError,match='修改前'): panel.play_audio()
        panel.undo();assert panel.document['tracks'][0]['notes'][0]['pitch']==69
        panel.redo();assert panel.document['tracks'][0]['notes'][0]['pitch']==70
        saved=fs.save(panel.finished,panel.folder/'outputs')
        panel.open_version();assert not panel.future and not panel.history
        monkeypatch.setattr(finished_ui.filedialog,'askopenfilename',lambda **k:str(saved))
        panel.open_version();assert panel.document['tracks'][0]['notes'][0]['pitch']==70
        assert panel.finished['notation'] is None
    finally:
        panel.destroy();root.destroy()


def test_quantization_displacement_zero_duration_and_source_bytes(tmp_path):
    value=envelope(tmp_path)
    doc=value['document'];doc['tracks'][0]['notes'][0]['start']=.02
    value['document_sha256']=fs.digest(fs.canonical(doc))
    p=preview(value)
    row=next(r for r in p['rows'] if r['note_id']=='n0-0')
    assert row['displacement_ms'][0]==pytest.approx(-20)
    assert value['document']['tracks'][0]['notes'][0]['start']==.02
    assert p['document']['source']['midi_base64']==doc['source']['midi_base64']
    doc['tracks'][0]['notes'][0].update(start=.01,end=.02)
    value['document_sha256']=fs.digest(fs.canonical(doc))
    p=preview(value)
    assert any('零时值' in issue for issue in p['issues'])
    with pytest.raises(ValueError,match='冲突'):fs.confirm(value,p)
