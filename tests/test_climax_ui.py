import copy
import json
import time

from piano_assistant import project_store as store
from piano_assistant.climax import RuleClimaxGenerator,bind_source
from piano_assistant.climax_midi import export_bytes,import_arranged_midi
from piano_assistant.review_ui import ReviewWindow,create_root
from tests.test_climax import source
from tests.test_project_store import inputs,project
from tests.test_climax_phrase import plan
from tests.test_climax_countermelody import counter_plan


class Player:
    device_name='test'
    def stop(self): pass
    def close(self): pass
    def status(self): return dict(mode='stopped',position_ms=0)
    def play_recording(self,*args): self.last_play=args


def wait(panel,root):
    until=time.monotonic()+10
    while panel.job is not None and time.monotonic()<until:
        panel.poll()
        root.update()
        time.sleep(.01)
    assert panel.job is None


def test_existing_editor_generate_edit_mix_undo_export_reimport(project,source,tmp_path):
    original=store.read_version(project)
    root=create_root();root.withdraw()
    window=ReviewWindow(root,project,player_factory=Player,language='zh')
    panel=window.climax_panel
    try:
        panel.imported_source=source
        panel.start.set('6');panel.end.set('14')
        panel.generate();wait(panel,root)
        assert panel.document is not None
        track=panel.document['tracks'][0]
        note=track['notes'][0]
        old_velocity=note['velocity']
        panel.edit(note['id'],{'velocity':31},'test')
        assert panel.document['tracks'][0]['notes'][0]['velocity']==31
        panel.gain.set('-10');panel.muted.set(True);panel.mix()
        assert panel.document['tracks'][0]['muted']
        panel.undo()
        assert not panel.document['tracks'][0]['muted']
        assert panel.document['tracks'][0]['notes'][0]['velocity']==31
        panel.undo()
        assert panel.document['tracks'][0]['notes'][0]['velocity']==old_velocity
        saved=copy.deepcopy(panel.document)
        panel.generate();wait(panel,root)
        assert panel.document['id']!=saved['id']
        panel.undo()
        assert panel.document['id']==saved['id']
        path=tmp_path/'result.mid';path.write_bytes(export_bytes(panel.document))
        restored=import_arranged_midi(path)
        panel.commit(restored)
        assert panel.roll.piece['piece_id']==restored['tracks'][0]['id']
        assert store.read_version(project)==original
        assert len(list((panel.folder/'versions').glob('*.json')))>=6
    finally:
        window.close()


def test_project_source_capture_preserves_archive_and_original_audio(project):
    root=create_root();root.withdraw()
    window=ReviewWindow(root,project,player_factory=Player,language='zh')
    try:
        data=project.read_bytes()
        source=window.climax_panel.capture_source()
        assert source['project']['revision']==0
        assert source['recording']['offset']==0
        assert project.read_bytes()==data
    finally:
        window.close()


def test_changed_piano_uses_current_midi_not_stale_recording(project):
    from tests.test_project_store import plan
    store.correct_project(project,plan(store.read_version(project)),0)
    root=create_root();root.withdraw()
    window=ReviewWindow(root,project,player_factory=Player,language='zh')
    try:
        source=window.climax_panel.capture_source()
        assert 'recording' not in source
        assert source['piece']['notes'][0]['pitch']==61
        assert '当前钢琴已有修改' in source['preview_note']
    finally:
        window.close()


def test_failed_generation_does_not_replace_edited_document(project,source):
    root=create_root();root.withdraw()
    window=ReviewWindow(root,project,player_factory=Player,language='zh')
    panel=window.climax_panel
    try:
        panel.commit(RuleClimaxGenerator().generate(source,6,14))
        old=copy.deepcopy(panel.document)
        panel.imported_source=source
        panel.start.set('99');panel.end.set('100')
        panel.generate();wait(panel,root)
        assert panel.document==old
        assert '失败' in panel.status.get()
    finally:
        window.close()


def test_phrase_plan_reuses_background_editor_undo_and_regeneration(project,source,plan,tmp_path):
    original=project.read_bytes()
    root=create_root();root.withdraw()
    window=ReviewWindow(root,project,player_factory=Player,language='zh')
    panel=window.climax_panel
    try:
        panel.imported_source=source
        panel.loaded_phrase_plan=plan
        panel.start.set('6');panel.end.set('14')
        panel.generate();wait(panel,root)
        assert panel.document['generator']=='reviewed_phrase_strings_v2'
        assert len(panel.document['tracks'])==1
        track=panel.document['tracks'][0];note=track['notes'][0]
        panel.edit(note['id'],{'velocity':30},'test phrase edit')
        edited=copy.deepcopy(panel.document)
        panel.generate();wait(panel,root)
        assert panel.document['id']!=edited['id']
        assert panel.document['phrase_plan']==plan
        panel.undo()
        assert panel.document['tracks'][0]['notes'][0]['velocity']==30
        saved=copy.deepcopy(panel.document)
        panel.start.set('7')
        import pytest
        with pytest.raises(ValueError,match='选区'):panel.generate()
        assert panel.document==saved and panel.job is None
        assert project.read_bytes()==original
        path=tmp_path/'phrase.mid';path.write_bytes(export_bytes(panel.document))
        restored=import_arranged_midi(path);panel.commit(restored)
        assert panel.roll.piece['piece_id']==restored['tracks'][0]['id']
    finally:
        window.close()


def test_countermelody_plan_load_edit_regenerate_and_undo(project,source,counter_plan,tmp_path,monkeypatch):
    original=project.read_bytes()
    root=create_root();root.withdraw()
    window=ReviewWindow(root,project,player_factory=Player,language='zh')
    panel=window.climax_panel
    try:
        path=tmp_path/'counter-plan.json';path.write_text(json.dumps(counter_plan),encoding='utf8')
        monkeypatch.setattr('piano_assistant.climax_ui.filedialog.askopenfilename',lambda **kw:str(path))
        panel.imported_source=source
        panel.open_phrase_plan()
        panel.generate();wait(panel,root)
        assert panel.document['generator']=='source_motive_editorial_countermelody_v1'
        assert panel.document['tracks'][0]['program']==40
        note=panel.document['tracks'][0]['notes'][0]
        panel.edit(note['id'],{'pitch':73,'velocity':31},'test counter edit')
        edited=copy.deepcopy(panel.document)
        panel.generate();wait(panel,root)
        assert panel.document['id']!=edited['id']
        assert panel.document['tracks'][0]['notes'][0]['pitch']==71
        panel.undo()
        assert panel.document['tracks'][0]['notes'][0]['pitch']==73
        assert panel.document['tracks'][0]['notes'][0]['velocity']==31
        saved=copy.deepcopy(panel.document)
        panel.loaded_phrase_plan=copy.deepcopy(counter_plan)
        panel.loaded_phrase_plan['source_midi_sha256']='wrong'
        import pytest
        with pytest.raises(ValueError):panel.generate()
        assert panel.document==saved and panel.job is None
        assert project.read_bytes()==original
        assert len(list((panel.folder/'versions').glob('*.json')))>=4
    finally:
        window.close()
