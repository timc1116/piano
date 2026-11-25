import copy
import json
import threading
import time
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
import tkinter as tk

import mido
import pytest

from piano_assistant import score_view, climax_ui
from piano_assistant.climax import bind_source, edit_document
from piano_assistant.climax_midi import export_bytes, read_midi, source_bytes, import_arranged_midi
from piano_assistant.ensemble_score import score_tree, available_parts, DRUMS
from piano_assistant.midi_io import export_midi
from tests.test_ensemble_score import sample, read_segments
from tests.test_project_store import inputs, project


def test_parts_preserve_timeline_and_concert_guitar(tmp_path):
    doc = sample(tmp_path)
    all_notes = read_segments(score_tree(doc).getroot())
    for ident, name in available_parts(doc):
        root = score_tree(doc, ident).getroot()
        assert len(root.findall('part')) == 1
        assert read_segments(root) == {k: v for k, v in all_notes.items() if k[0] == ident}
        assert root.find('.//sound').get('tempo') == '120'
        assert root.find('.//transpose') is None
    assert available_parts(sample(tmp_path, 'piano')) == [('source-piano', 'Piano')]
    with pytest.raises(ValueError, match='分谱'):
        score_tree(doc, 'absent')


@pytest.mark.parametrize('pitch', sorted(DRUMS))
def test_every_drum_route_and_head(tmp_path, pitch):
    doc = sample(tmp_path)
    doc['tracks'][-1]['notes'] = [dict(id='drum', pitch=pitch, start=2, end=2.5, velocity=80)]
    root = score_tree(doc, 'track-3').getroot()
    assert int(root.findtext('.//midi-unpitched')) == pitch + 1
    assert root.findtext('.//display-step') == DRUMS[pitch][1]
    assert root.findtext('.//display-octave') == str(DRUMS[pitch][2])
    assert root.findtext('.//notehead') == DRUMS[pitch][3]
    assert read_segments(root) == {('track-3','drum'):(pitch,3840,4800)}


def test_pedal_preserved_in_midi_but_disclosed_in_score(tmp_path):
    doc = sample(tmp_path)
    piece = copy.deepcopy(doc['source']['piece'])
    piece['pedals'] = [dict(time=0.25, value=127, track=0), dict(time=4, value=0, track=0)]
    path = tmp_path/'pedal.mid'
    export_midi(piece, path)
    doc['source'] = bind_source(piece, path.read_bytes())
    before = copy.deepcopy(doc)
    root = score_tree(doc).getroot()
    assert root.find('.//pedal') is None
    assert 'MusicXML' in root.findtext("./identification/miscellaneous/miscellaneous-field[@name='pedal-policy']")
    assert root.find('.//direction-type/words') is not None
    original, _ = read_midi(source_bytes(doc))
    exported, _ = read_midi(export_bytes(doc))
    assert exported.tracks[:len(original.tracks)] == original.tracks
    out = tmp_path/'roundtrip.mid'; out.write_bytes(export_bytes(doc))
    restored = import_arranged_midi(out)
    assert source_bytes(restored) == source_bytes(doc)
    assert read_segments(score_tree(restored).getroot()) == read_segments(root)
    assert doc == before


def test_unsupported_controller_and_triplet_refuse(tmp_path):
    doc = sample(tmp_path)
    midi, _ = read_midi(source_bytes(doc))
    midi.tracks[0].insert(0,mido.Message('control_change',control=66,value=127))
    path=tmp_path/'cc.mid'; midi.save(path)
    doc['source']=bind_source(doc['source']['piece'],path.read_bytes())
    with pytest.raises(ValueError,match='控制器'): score_tree(doc)
    doc=sample(tmp_path)
    doc['tracks'][0]['notes'][0]['end']=1/6
    with pytest.raises(ValueError): score_tree(doc)


def test_history_transactions_and_stale_source(tmp_path, monkeypatch):
    doc=sample(tmp_path)
    root=tk.Tk(); root.withdraw()
    host=SimpleNamespace(session=SimpleNamespace(path=tmp_path/'demo.piano',piece=doc['source']['piece']),
        start=tk.StringVar(root,value='0'),end=tk.StringVar(root,value='8'),stop=lambda:None)
    panel=climax_ui.ClimaxPanel(root,host)
    try:
        panel.commit(doc)
        newer=edit_document(doc,'track-0',note_id='n0-0',changes={'pitch':70})
        panel.commit(newer)
        panel.undo(); assert panel.document['tracks'][0]['notes'][0]['pitch']==69
        panel.redo(); assert panel.document['tracks'][0]['notes'][0]['pitch']==70
        panel.undo()
        old=copy.deepcopy(panel.document); future=copy.deepcopy(panel.future)
        original_save=climax_ui.save_revision
        monkeypatch.setattr(climax_ui,'save_revision',lambda *a: (_ for _ in ()).throw(OSError('disk full')))
        with pytest.raises(OSError): panel.redo()
        assert panel.document==old and panel.future==future
        monkeypatch.setattr(climax_ui,'save_revision',original_save)
        panel.commit(edit_document(panel.document,'track-0',note_id='n0-0',changes={'pitch':72}))
        assert not panel.future
        doc=copy.deepcopy(panel.document)
        doc['source']['project']=dict(path=str(host.session.path),version_id='original',revision=0)
        panel.commit(doc); panel.check_source()
        assert '一致' in panel.source_status.get()
        host.session.piece=copy.deepcopy(host.session.piece)
        host.session.piece['notes'][0]['pitch']+=1
        panel.check_source(); assert '旧来源' in panel.source_status.get()
        saved=json.loads(sorted((panel.folder/'versions').glob('*.json'),key=lambda p:p.stat().st_mtime)[-1].read_text())
        assert saved==panel.document
    finally: root.destroy()


def test_render_switch_coalesces_and_close_cancels(tmp_path, monkeypatch):
    running=threading.Event(); finished=threading.Event(); seen=[]
    def render(doc, folder, cancel, part_id):
        seen.append((doc['id'],part_id)); running.set()
        assert cancel.wait(3)
        finished.set()
        raise ValueError('cancelled')
    monkeypatch.setattr(score_view,'render_score',render)
    root=tk.Tk(); root.withdraw()
    window=score_view.ScoreWindow(root,sample(tmp_path),tmp_path/'scores')
    try:
        window.poll()
        assert running.wait(2)
        window.set_document(sample(tmp_path,'piano'))
        window.set_document(sample(tmp_path,'empty'))
        assert finished.wait(2)
        window.worker.join(2)
        window.poll()
        assert len(seen)==1 and '全曲无音符' in window.status.get()
        window.destroy()
        assert window.closed and window.after_id is None and window.cancel_event.is_set()
    finally: root.destroy()


def test_missing_renderer_explicit(tmp_path, monkeypatch):
    monkeypatch.setattr(score_view,'MUSESCORE',tmp_path/'missing.exe')
    with pytest.raises(ValueError,match='不会自动安装'):
        score_view.render_score(sample(tmp_path),tmp_path/'render')


def test_corrupt_render_page_stays_empty_and_poll_survives(tmp_path,monkeypatch):
    monkeypatch.setattr(score_view.threading.Thread,'start',lambda self:None)
    root=tk.Tk();root.withdraw()
    window=score_view.ScoreWindow(root,sample(tmp_path),tmp_path/'scores')
    try:
        bad=tmp_path/'bad.png';bad.write_bytes(b'not a PNG')
        window.results.put((window.serial,[bad]))
        window.poll()
        assert not window.photos and not window.canvas.find_all()
        assert '读取失败' in window.status.get() and window.after_id is not None
    finally:root.destroy()


@pytest.mark.parametrize('program', range(24,32))
def test_guitar_programs_concert_pitch(tmp_path, program):
    doc=sample(tmp_path)
    doc['tracks'][1]['program']=program
    root=score_tree(doc,'track-1').getroot()
    assert root.findtext('.//midi-program')==str(program+1)
    assert read_segments(root)[('track-1','n1-0')][0]==60
    assert root.find('.//transpose') is None


def test_cancel_terminates_owned_process(monkeypatch):
    from piano_assistant import climax_render
    from piano_assistant.climax import Cancelled
    real_popen=subprocess.Popen
    processes=[]
    def start(*args,**kwargs):
        p=real_popen(*args,**kwargs); processes.append(p); return p
    monkeypatch.setattr(climax_render.subprocess,'Popen',start)
    cancel=threading.Event(); cancel.set()
    with pytest.raises(Cancelled):
        climax_render.run_process([sys.executable,'-c','import time; time.sleep(30)'],cancel)
    assert len(processes)==1 and processes[0].poll() is not None


def test_hand_confirmation_persists_without_changing_notes_or_pedal(project):
    from piano_assistant.review_session import ReviewSession
    from piano_assistant import project_store as store
    session=ReviewSession(project)
    original=copy.deepcopy(session.piece)
    session.annotate_hands(['a'],'left')
    session.annotate_hands(['b'],'right')
    reopened=ReviewSession(project)
    assert reopened.piece['notes']==original['notes']
    assert reopened.piece['pedals']==original['pedals']
    assert {a['note_id']:a['hand']['value'] for a in reopened.piece['annotations']['notes']}=={'a':'left','b':'right'}
    session.annotate_hands(['a'],None)
    assert store.read_version(project)['annotations']['notes'][0]['hand']['status']=='unknown'


def test_part_export_callbacks_and_readback(tmp_path, monkeypatch):
    doc=sample(tmp_path)
    root=tk.Tk(); root.withdraw()
    host=SimpleNamespace(session=SimpleNamespace(path=tmp_path/'demo.piano',piece=doc['source']['piece']),
        start=tk.StringVar(root,value='0'),end=tk.StringVar(root,value='8'),stop=lambda:None)
    panel=climax_ui.ClimaxPanel(root,host)
    monkeypatch.setattr(score_view.threading.Thread,'start',lambda self:None)
    try:
        panel.commit(doc); panel.show_score()
        for part_id, _ in available_parts(doc):
            panel.score_window.part_id=part_id
            target=tmp_path/(part_id+'.mid')
            monkeypatch.setattr(climax_ui.filedialog,'asksaveasfilename',lambda **kw:str(target))
            panel.export_part()
            import pretty_midi
            parsed=pretty_midi.PrettyMIDI(str(target))
            expected=doc['source']['piece']['notes'] if part_id=='source-piano' else next(t['notes'] for t in doc['tracks'] if t['id']==part_id)
            assert sorted((n.pitch,n.start,n.end) for i in parsed.instruments for n in i.notes)==sorted((n['pitch'],n['start'],n['end']) for n in expected)
            target=tmp_path/(part_id+'.musicxml')
            panel.score_window.export()
            import xml.etree.ElementTree as ET
            assert len(ET.parse(target).findall('part'))==1
    finally: root.destroy()
