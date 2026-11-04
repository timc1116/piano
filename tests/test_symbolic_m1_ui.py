"""Actual Tk entry tests with mocked file dialog and player, no audio playback."""
import copy
import base64

import mido
import pytest

from piano_assistant import climax_midi as cm, symbolic_m1 as m1, symbolic_source as src
from piano_assistant.review_ui import ReviewWindow, create_root
from tests.test_climax_ui import Player
from tests.test_project_store import inputs, project
from tests.test_symbolic_m1 import mock_midi, config, proposal, encode


@pytest.mark.parametrize('chunked', [False, True])
def test_real_gui_import_edit_export_m1(project, mock_midi, tmp_path, monkeypatch, chunked):
    if chunked:
        monkeypatch.setattr(cm, 'MANIFEST_CHUNK', 1200)
    req = m1.export_request('midi', mock_midi, config(), tmp_path/'request')
    m1.import_proposal(req, cm.canonical(proposal(req)), tmp_path/'result', provenance='mock')
    path = tmp_path/'result'/'arranged.mid'
    project_before = project.read_bytes()
    root = create_root()
    root.withdraw()
    window = ReviewWindow(root, project, player_factory=Player, language='zh')
    panel = window.climax_panel
    monkeypatch.setattr('piano_assistant.climax_ui.filedialog.askopenfilename', lambda **kw: str(path))
    try:
        panel.open_midi()
        assert panel.document['generator'] == 'symbolic_m1_import_mock'
        assert panel.current_track()['id'] == 'mock-violin'
        panel.edit('mock-note-1', {'velocity':32}, 'mock edit')
        edited = tmp_path/'gui-edited.mid'
        monkeypatch.setattr('piano_assistant.climax_ui.filedialog.asksaveasfilename', lambda **kw: str(edited))
        panel.export()
        assert cm.import_arranged_midi(edited)['tracks'][0]['notes'][0]['velocity'] == 32
        assert str(edited) in panel.status.get()
        # Exercise the real edit handler at exact source-tick boundaries.
        _, clock = cm.read_midi(mock_midi.read_bytes())
        panel.edit('mock-note-2', {'end':clock.to_seconds(1920)}, 'exact end')
        saved_at_boundary = copy.deepcopy(panel.document)
        versions_at_boundary = set((panel.folder/'versions').glob('*'))
        with pytest.raises(ValueError, match='target tick'):
            panel.edit('mock-note-2', {'end':clock.to_seconds(1921)}, 'one tick too far')
        assert panel.document == saved_at_boundary
        assert set((panel.folder/'versions').glob('*')) == versions_at_boundary
        # Cancel and existing-output failures must not report a new success.
        status = panel.status.get()
        before_output = edited.read_bytes()
        with pytest.raises(FileExistsError): panel.export()
        assert edited.read_bytes() == before_output and panel.status.get() == status
        monkeypatch.setattr('piano_assistant.climax_ui.filedialog.asksaveasfilename', lambda **kw: '')
        panel.export()
        assert panel.status.get() == status
        assert cm.source_bytes(panel.document) == mock_midi.read_bytes()
        assert project.read_bytes() == project_before
        # A broken chunk must take the strict arrangement branch, not source import.
        saved = copy.deepcopy(panel.document)
        midi, _ = cm.read_midi(path.read_bytes())
        midi.tracks[-1] = mido.MidiTrack([mido.MetaMessage('text', text=cm.PART_PREFIX+'broken')])
        bad = tmp_path/'bad.mid'
        bad.write_bytes(encode(midi))
        monkeypatch.setattr('piano_assistant.climax_ui.filedialog.askopenfilename', lambda **kw: str(bad))
        versions_before = set((panel.folder/'versions').glob('*'))
        with pytest.raises(ValueError): panel.open_midi()
        assert panel.document == saved
        assert set((panel.folder/'versions').glob('*')) == versions_before
    finally:
        window.close()


def test_live_editor_probe_rejects_unsaved_draft(project, tmp_path):
    root = create_root()
    root.withdraw()
    window = ReviewWindow(root, project, player_factory=Player, language='zh')
    try:
        observer = src.editor_probe(window)
        req = m1.export_request('project', project, config(3500, 4000), tmp_path/'clean', editor_state=observer)
        assert req['comparison']['editor_state_basis'] == 'live_ReviewWindow'
        window.draft_piece['notes'][0]['pitch'] += 1
        with pytest.raises(ValueError, match='unsaved_draft'):
            m1.export_request('project', project, config(3500, 4000), tmp_path/'dirty', editor_state=observer)
        assert not (tmp_path/'dirty').exists()
        window.draft_piece = copy.deepcopy(window.draft_base)
    finally:
        window.close()


@pytest.mark.parametrize('file_kind', ['json', 'midi'])
@pytest.mark.parametrize('field,value', [('id', '../escaped'), ('revision', '../escaped')])
def test_gui_rejects_unsafe_import_without_saving(project, mock_midi, tmp_path, monkeypatch, file_kind, field, value):
    req = m1.export_request('midi', mock_midi, config(), tmp_path/'request')
    m1.import_proposal(req, cm.canonical(proposal(req)), tmp_path/'result', provenance='mock')
    good = tmp_path/'result'/'arranged.mid'
    doc = cm.import_arranged_midi(good)
    doc[field] = value
    if file_kind == 'json':
        malicious = tmp_path/'untrusted.climax.json'
        malicious.write_bytes(cm.canonical(doc))
    else:
        midi, _ = cm.read_midi(good.read_bytes())
        midi.tracks[-1] = mido.MidiTrack([mido.MetaMessage('text',
            text=cm.PREFIX+base64.b64encode(cm.canonical(doc)).decode('ascii'))])
        malicious = tmp_path/'untrusted.mid'
        malicious.write_bytes(encode(midi))
    root = create_root()
    root.withdraw()
    window = ReviewWindow(root, project, player_factory=Player, language='zh')
    panel = window.climax_panel
    try:
        monkeypatch.setattr('piano_assistant.climax_ui.filedialog.askopenfilename', lambda **kw: str(good))
        panel.open_midi()
        before = copy.deepcopy(panel.document)
        files = {p: p.read_bytes() for p in tmp_path.rglob('*') if p.is_file()}
        dirs = set(tmp_path.rglob('*'))
        monkeypatch.setattr('piano_assistant.climax_ui.filedialog.askopenfilename', lambda **kw: str(malicious))
        with pytest.raises(ValueError, match='document (ID|revision)'):
            (panel.open_version if file_kind == 'json' else panel.open_midi)()
        assert panel.document == before
        assert set(tmp_path.rglob('*')) == dirs
        assert {p: p.read_bytes() for p in tmp_path.rglob('*') if p.is_file()} == files
    finally:
        window.close()
