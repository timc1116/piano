import copy
import base64
import pytest
from tests.test_harmony_preservation import fixture as source_fixture
from piano_assistant.harmony_preservation import prepare_auto
from piano_assistant.harmony_workspace import validate_request, HarmonyWorkspace
from piano_assistant.harmony_generator import generate
from piano_assistant.climax_midi import read_midi


def fixture(tmp_path):
    import io
    import mido
    from piano_assistant.midi_io import export_midi
    piece, _ = source_fixture(tmp_path)
    next(n for n in piece['notes'] if n['id']=='lh-c')['end'] = .5
    path = tmp_path/'auto.mid'
    export_midi(piece, path)
    midi, _ = read_midi(path.read_bytes())
    midi.tracks[0].insert(0, mido.Message('control_change',control=64,value=127))
    target=io.BytesIO(); midi.save(file=target)
    return piece, target.getvalue()


def test_auto_whole_piece_and_lossless_history(tmp_path):
    piece, raw = fixture(tmp_path)
    request = prepare_auto(piece, raw, authorized=True)
    assert request['phrase'] == dict(start=0, end=piece['duration_seconds'], status='whole_piece_auto_roles')
    assert 'lh-c' in request['allowed_ids']
    assert 'rh-g' in request['protected_ids']
    assert all(x['human_confirmed'] is False for x in request['analysis']['notes'])
    original = copy.deepcopy(piece)
    workspace = HarmonyWorkspace(request)
    for candidate in generate(request):
        workspace.select(candidate)
        assert set(candidate['changed_ids']) <= set(request['allowed_ids'])
        for before, after in zip(piece['notes'], candidate['piece']['notes']):
            if before['id'] not in request['allowed_ids']: assert before == after
        a, _ = read_midi(raw)
        b, _ = read_midi(base64.b64decode(candidate['midi_base64']))
        assert len(a.tracks) == len(b.tracks)
        for ta, tb in zip(a.tracks, b.tracks):
            assert len(ta) == len(tb)
            for x, y in zip(ta, tb):
                xd, yd = x.dict(), y.dict()
                if x.type in ('note_on', 'note_off'): xd.pop('note'); yd.pop('note')
                assert xd == yd
        saved = workspace.save(tmp_path/'saved')
        assert HarmonyWorkspace.reopen(saved).midi() == workspace.midi()
        workspace.undo(); workspace.redo()
        assert workspace.current == candidate
    assert piece == original


@pytest.mark.parametrize('field', ['authorization','phrase','allowed_ids','analysis','extra'])
def test_auto_request_tamper_rejected(tmp_path, field):
    piece, raw = fixture(tmp_path)
    request = prepare_auto(piece, raw, authorized=True)
    if field == 'phrase': request[field]['status'] = 'user_confirmed'
    elif field == 'allowed_ids': request[field].append('rh-g')
    elif field == 'analysis': request[field]['notes'][0]['human_confirmed'] = True
    else: request[field] = 'forged'
    with pytest.raises(ValueError): validate_request(request)


def test_explicit_authorization_required(tmp_path):
    piece, raw = fixture(tmp_path)
    with pytest.raises(ValueError): prepare_auto(piece, raw)


def test_independent_long_bass_is_preserved(tmp_path):
    piece, raw = source_fixture(tmp_path)
    with pytest.raises(ValueError, match='原曲保留'): prepare_auto(piece, raw, authorized=True)


def test_existing_melody_identity_overrides_low_register(tmp_path):
    piece, raw = fixture(tmp_path)
    for note in piece['annotations']['notes']:
        if note['note_id']=='lh-c': note['role'] = dict(value='melody',status='user_confirmed')
    with pytest.raises(ValueError, match='原曲保留'): prepare_auto(piece, raw, authorized=True)


def test_auto_panel_archives_editable_candidates(tmp_path):
    import tkinter as tk
    from types import SimpleNamespace
    from piano_assistant.harmony_workspace_ui import HarmonyPanel
    piece, raw=fixture(tmp_path)
    request=prepare_auto(piece, raw, authorized=True)
    root=tk.Tk();root.withdraw()
    host=SimpleNamespace(session=SimpleNamespace(path=tmp_path/'demo.piano'),stop=lambda:None)
    panel=HarmonyPanel(root,host,request)
    try:
        assert '自动全曲' in panel.status.get()
        assert '自动保留' in panel.table.item('rh-g')['values'][-1]
        panel.generate()
        first=copy.deepcopy(panel.workspace.current)
        ident=request['allowed_ids'][0]
        panel.workspace.edit({ident:next(n['pitch'] for n in piece['notes'] if n['id']==ident)})
        panel.undo();assert panel.workspace.current==first
        panel.redo();assert panel.workspace.current['provenance']['method']=='manual_pitch_proposal'
        panel.save(); panel.export()
        assert list((panel.folder/'revisions').glob('*.harmony.json'))
        assert panel.player is None
    finally: root.destroy()
