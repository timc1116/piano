"""Actual Tk entry tests with mocked file dialog and player, no audio playback."""
import copy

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
        edited.write_bytes(cm.export_bytes(panel.document))
        assert cm.import_arranged_midi(edited)['tracks'][0]['notes'][0]['velocity'] == 32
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
