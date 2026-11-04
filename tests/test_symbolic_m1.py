"""M1 engineering fixtures only: no generated music, network or real input."""
import copy
import io
import json
import os
from pathlib import Path
from threading import Event

import mido
import pytest

from piano_assistant import symbolic_m1 as m1, symbolic_source as src
from piano_assistant import climax_midi as cm, project_store as store
from piano_assistant.climax import Cancelled, edit_document
from piano_assistant.midi_io import import_midi
from tests.test_project_store import inputs, project, plan


@pytest.fixture
def mock_midi(tmp_path):
    midi = mido.MidiFile(type=1, ticks_per_beat=480)
    midi.tracks = [mido.MidiTrack([
        mido.MetaMessage('set_tempo', tempo=480000),
        mido.MetaMessage('time_signature', numerator=3, denominator=4),
        mido.MetaMessage('set_tempo', tempo=600000, time=480),
        mido.MetaMessage('set_tempo', tempo=300000, time=480),
        mido.MetaMessage('time_signature', numerator=6, denominator=8),
        mido.MetaMessage('end_of_track', time=1440)])]
    events = [(0, mido.Message('program_change', channel=2, program=0)),
              (0, mido.Message('control_change', channel=2, control=64, value=127)),
              (120, mido.Message('note_on', channel=2, note=60, velocity=70)),
              (360, mido.Message('pitchwheel', channel=2, pitch=120)),
              (480, mido.Message('control_change', channel=2, control=11, value=85)),
              (960, mido.Message('sysex', data=(1, 2, 3))),
              (1100, mido.Message('note_off', channel=2, note=60, velocity=23)),
              (1440, mido.Message('note_on', channel=2, note=64, velocity=80)),
              (1680, mido.Message('note_on', channel=2, note=64, velocity=0)),
              (1920, mido.Message('control_change', channel=2, control=64, value=0)),
              (2400, mido.MetaMessage('end_of_track'))]
    track, last = mido.MidiTrack(), 0
    for tick, event in events:
        track.append(event.copy(time=tick-last))
        last = tick
    midi.tracks.append(track)
    path = tmp_path/'mock-source.mid'
    midi.save(path)
    return path


def config(end=1920, context_end=2400):
    return dict(schema=m1.CONFIG, selection=dict(start_tick=0, end_tick=end, context_start_tick=0,
                 context_end_tick=context_end), target=dict(id='mock-violin', name='Mock violin', channel=1,
                 program=40, bank_msb=0, bank_lsb=0, range=[55, 96], polyphony=1),
                 intent=dict(input_role='B', emotion=None, climax_tick=None))


def proposal(request):
    return dict(schema=m1.PROPOSAL, request_id=request['request_id'], source=copy.deepcopy(request['source']),
                track=copy.deepcopy(request['config']['target']), notes=[
                    dict(id='mock-note-1', pitch=61, velocity=65, start_tick=240, end_tick=1101),
                    dict(id='mock-note-2', pitch=68, velocity=75, start_tick=1200, end_tick=1800)])


@pytest.fixture
def request_m1(mock_midi, tmp_path):
    return m1.export_request('midi', mock_midi, config(), tmp_path/'request')


def encode(midi):
    output = io.BytesIO()
    midi.save(file=output)
    return output.getvalue()


def probe(path):
    def read():
        with store._connection(path) as db:
            state, _, versions, _ = store._load(db)
            return dict(has_draft=False, head=state[1], revision=state[2],
                        piece_sha256=cm.digest(cm.canonical(versions[state[1]]['piece'])))
    return read


def test_mock_time_maps_and_source_context(mock_midi, request_m1):
    with src.capture('midi', mock_midi) as snap:
        clock = snap['info']['clock']
        assert [clock.to_seconds(t) for t in (0, 480, 960, 1440)] == pytest.approx([0, .48, 1.08, 1.38])
        assert all(clock.to_tick(clock.to_seconds(t)) == t for t in range(2401))
        assert src.quarter(120, 480) == dict(numerator=1, denominator=4)
    assert len(request_m1['tempo_map']) == 3 and len(request_m1['meter_map']) == 2
    assert request_m1['notes'][0]['start_tick'] == 120  # pickup is not an invented bar
    assert request_m1['notes'][0]['end_tick'] == 1100  # crosses tempo/meter boundary
    assert request_m1['evidence']['melody'] is None
    assert request_m1['evidence']['time_grid'] is None
    assert {e['message']['type'] for e in request_m1['events']} >= {'pitchwheel', 'sysex', 'control_change'}


def test_mock_roundtrip_exact_source_and_independent_edit(mock_midi, request_m1, tmp_path):
    before = mock_midi.read_bytes()
    raw = json.dumps(proposal(request_m1), indent=3).encode()
    out = tmp_path/'published'
    report = m1.import_proposal(request_m1, raw, out, provenance='mock')
    assert report['status'] == 'passed' and report['musical_acceptance'] is None
    assert report['added_music_tracks'] == 1 and report['metadata_tracks'] == 1
    assert (out/'proposal-original.json').read_bytes() == raw
    assert mock_midi.read_bytes() == before
    doc = cm.import_arranged_midi(out/'arranged.mid')
    assert doc['tracks'][0]['notes'][0]['pitch'] == 61  # no chord snapping
    assert [n['id'] for n in doc['tracks'][0]['notes']] == ['mock-note-1', 'mock-note-2']
    edited = edit_document(doc, 'mock-violin', note_id='mock-note-1', changes={'velocity':31})
    edited_path = tmp_path/'edited.mid'
    edited_path.write_bytes(cm.export_bytes(edited))
    with src.capture('midi', mock_midi) as snap:
        m1.verify_roundtrip(snap, edited, edited_path)
    assert cm.source_bytes(doc) == cm.source_bytes(edited) == before
    with pytest.raises(ValueError):
        edit_document(doc, 'mock-violin', note_id='mock-note-1', changes={'end':99})


@pytest.mark.parametrize('field,value', [('pitch',128), ('pitch',True), ('pitch',54), ('velocity',0),
    ('velocity',128), ('start_tick',-1), ('end_tick',1921), ('end_tick',240), ('start_tick',240.1)])
def test_bad_notes_rejected_without_publication(request_m1, tmp_path, field, value):
    p = proposal(request_m1)
    p['notes'][0][field] = value
    with pytest.raises(ValueError):
        m1.import_proposal(request_m1, cm.canonical(p), tmp_path/'bad', provenance='mock')
    assert not (tmp_path/'bad').exists() and not list(tmp_path.glob('.m1-pending-*'))


@pytest.mark.parametrize('case', ['source', 'request', 'instrument', 'channel', 'second_track', 'unknown_note_field',
                                  'duplicate_id', 'overlap', 'empty', 'schema', 'wrong_range', 'boolean_channel'])
def test_proposal_contract_rejections(request_m1, tmp_path, case):
    p = proposal(request_m1)
    if case == 'source': p['source']['midi_sha256'] = '0'*64
    if case == 'request': p['request_id'] = 'wrong'
    if case == 'instrument': p['track']['program'] = 0
    if case == 'channel': p['track']['channel'] = 2
    if case == 'second_track': p['tracks'] = [p['track'], p['track']]
    if case == 'unknown_note_field': p['notes'][0]['start_seconds'] = 0
    if case == 'duplicate_id': p['notes'][1]['id'] = p['notes'][0]['id']
    if case == 'overlap': p['notes'][1]['start_tick'] = 800
    if case == 'empty': p['notes'] = []
    if case == 'schema': p['schema'] = 'old-piano-patch'
    if case == 'wrong_range': p['track']['range'] = [0, 127]
    if case == 'boolean_channel': p['track']['channel'] = True
    with pytest.raises(ValueError):
        m1.import_proposal(request_m1, cm.canonical(p), tmp_path/'bad', provenance='mock')
    assert not (tmp_path/'bad').exists()


@pytest.mark.parametrize('raw', [b'{"a":1,"a":2}', b'{"a":NaN}', b'{"a":Infinity}', b'{', b'\xff'])
def test_strict_json(raw):
    with pytest.raises(ValueError): m1.strict_json(raw)


def test_source_change_and_request_tamper_rejected(mock_midi, request_m1, tmp_path):
    changed = copy.deepcopy(request_m1)
    changed['notes'][0]['pitch'] += 1
    with pytest.raises(ValueError, match='request_mismatch'):
        m1.import_proposal(changed, cm.canonical(proposal(changed)), tmp_path/'tampered', provenance='mock')
    midi, _ = cm.read_midi(mock_midi.read_bytes())
    midi.tracks[0][0].tempo += 1
    mock_midi.write_bytes(encode(midi))
    with pytest.raises(ValueError, match='stale_source'):
        m1.import_proposal(request_m1, cm.canonical(proposal(request_m1)), tmp_path/'stale', provenance='mock')
    assert not (tmp_path/'stale').exists()


@pytest.mark.parametrize('mutation', ['note', 'track', 'program', 'pedal', 'tempo', 'meter'])
def test_piece_midi_disagreement_is_explicit(mock_midi, mutation):
    piece = import_midi(mock_midi)
    info = src.inspect_midi(mock_midi.read_bytes())
    src.check_piece(piece, info)
    if mutation == 'note': piece['notes'][0]['pitch'] += 1
    if mutation == 'track': piece['notes'][0]['track'] = 4
    if mutation == 'program': piece['notes'][0]['program'] = 40
    if mutation == 'pedal': piece['pedals'][0]['value'] = 1
    if mutation == 'tempo': piece['tempo']['source_map'][0]['bpm'] = 100
    if mutation == 'meter': piece['meter']['value'][0]['numerator'] = 4
    with pytest.raises(ValueError, match='source_mismatch'): src.check_piece(piece, info)


def test_project_current_saved_version_and_stale_head_revision(project, tmp_path):
    observer = probe(project)
    original_bytes = project.read_bytes()
    req = m1.export_request('project', project, config(3500, 4000), tmp_path/'r0', editor_state=observer)
    assert req['source']['head'] == 'original' and req['source']['revision'] == 0
    p = proposal(req)
    m1.import_proposal(req, cm.canonical(p), tmp_path/'p0', provenance='mock', editor_state=observer)
    assert project.read_bytes() == original_bytes
    store.correct_project(project, plan(store.read_version(project)), 0)
    with pytest.raises(ValueError, match='stale_source'):
        m1.import_proposal(req, cm.canonical(p), tmp_path/'stale', provenance='mock', editor_state=observer)
    req1 = m1.export_request('project', project, config(3500, 4000), tmp_path/'r1', editor_state=observer)
    assert req1['notes'][0]['pitch'] == 61
    assert req1['source']['head'] != 'original' and req1['source']['revision'] == 1
    store.restore_project(project, 'original', 1)  # same head, newer revision
    with pytest.raises(ValueError, match='stale_source'):
        m1.import_proposal(req, cm.canonical(p), tmp_path/'stale2', provenance='mock', editor_state=observer)


@pytest.mark.parametrize('state', ['unknown', 'dirty', 'stale_editor'])
def test_project_unsaved_or_unknown_editor_refused(project, tmp_path, state):
    observed = probe(project)()
    observer = None
    if state == 'dirty':
        observed['has_draft'] = True
        observer = lambda: observed
    if state == 'stale_editor':
        observed['revision'] = 100
        observer = lambda: observed
    with pytest.raises(ValueError, match='draft|stale_source'):
        m1.export_request('project', project, config(3500, 4000), tmp_path/'bad', editor_state=observer)
    assert not (tmp_path/'bad').exists()


def test_project_inconsistent_saved_midi_refused(project, tmp_path):
    # Corruption fixture: retain valid blob checksums, change MIDI alone.
    with store._connection(project, write=True) as db:
        row = db.execute('SELECT * FROM versions').fetchone()
        midi, _ = cm.read_midi(row[5])
        for track in midi.tracks:
            for msg in track:
                if msg.type in ('note_on', 'note_off') and msg.note == 60: msg.note = 62
        raw = encode(midi)
        db.execute('UPDATE versions SET midi=?, midi_hash=?', (raw, cm.digest(raw)))
        db.execute("UPDATE assets SET content=?, sha256=? WHERE name='initial_midi'", (raw, cm.digest(raw)))
    with pytest.raises(ValueError, match='source_mismatch'):
        m1.export_request('project', project, config(3500, 4000), tmp_path/'bad', editor_state=probe(project))


@pytest.mark.parametrize('mode', ['write', 'roundtrip', 'cancel', 'rename'])
def test_failure_atomicity(request_m1, tmp_path, monkeypatch, mode):
    cancelled = Event()
    if mode == 'write': monkeypatch.setattr(m1, '_write', lambda *args: (_ for _ in ()).throw(OSError('mock disk full')))
    if mode == 'roundtrip': monkeypatch.setattr(m1, 'export_bytes', lambda doc: b'bad midi')
    if mode == 'cancel': cancelled.set()
    if mode == 'rename': monkeypatch.setattr(m1, '_publish', lambda *args: (_ for _ in ()).throw(OSError('mock rename failure')))
    with pytest.raises((ValueError, OSError, EOFError, Cancelled)):
        m1.import_proposal(request_m1, cm.canonical(proposal(request_m1)), tmp_path/'bad', provenance='mock', cancel=cancelled)
    assert not (tmp_path/'bad').exists() and not list(tmp_path.glob('.m1-pending-*'))


def test_no_overwrite(request_m1, tmp_path):
    out = tmp_path/'keep'
    out.mkdir()
    (out/'keep.txt').write_text('existing')
    with pytest.raises(FileExistsError):
        m1.import_proposal(request_m1, cm.canonical(proposal(request_m1)), out, provenance='mock')
    assert list(out.iterdir()) == [out/'keep.txt']


def test_editor_changes_during_compilation_refused(project, tmp_path, monkeypatch):
    observer = probe(project)
    req = m1.export_request('project', project, config(3500, 4000), tmp_path/'request', editor_state=observer)
    observed = observer()
    original_write = m1._write
    def write(path, raw):
        original_write(path, raw)
        observed['has_draft'] = True
    monkeypatch.setattr(m1, '_write', write)
    with pytest.raises(ValueError, match='unsaved_draft'):
        m1.import_proposal(req, cm.canonical(proposal(req)), tmp_path/'bad', provenance='mock', editor_state=lambda: observed)
    assert not (tmp_path/'bad').exists()


@pytest.mark.skipif(os.name != 'nt', reason='Windows source-file share lock')
def test_source_write_during_publication_is_blocked(mock_midi, request_m1, tmp_path, monkeypatch):
    original_write = m1._write
    before = mock_midi.read_bytes()
    def write(path, raw):
        original_write(path, raw)
        mock_midi.write_bytes(b'changed')
    monkeypatch.setattr(m1, '_write', write)
    with pytest.raises(OSError):
        m1.import_proposal(request_m1, cm.canonical(proposal(request_m1)), tmp_path/'bad', provenance='mock')
    assert mock_midi.read_bytes() == before and not (tmp_path/'bad').exists()


@pytest.mark.parametrize('case', ['tempo', 'meter', 'overlap', 'program', 'port', 'type2'])
def test_ambiguous_source_refused(mock_midi, case):
    midi, _ = cm.read_midi(mock_midi.read_bytes())
    if case == 'tempo': midi.tracks[0].insert(1, mido.MetaMessage('set_tempo', tempo=400000))
    if case == 'meter': midi.tracks[0].insert(2, mido.MetaMessage('time_signature', numerator=4, denominator=4))
    if case == 'overlap': midi.tracks[1].insert(3, mido.Message('note_on', channel=2, note=60, velocity=20))
    if case == 'program': midi.tracks[1].insert(4, mido.Message('program_change', channel=2, program=40))
    if case == 'port': midi.tracks[1].insert(0, mido.MetaMessage('midi_port', port=2))
    if case == 'type2': midi.type = 2
    with pytest.raises(ValueError): src.inspect_midi(encode(midi))


def test_unknown_meter_and_default_encoding_tempo(mock_midi, tmp_path):
    midi, _ = cm.read_midi(mock_midi.read_bytes())
    midi.tracks[0] = mido.MidiTrack([mido.MetaMessage('end_of_track', time=2400)])
    mock_midi.write_bytes(encode(midi))
    req = m1.export_request('midi', mock_midi, config(), tmp_path/'unknown')
    assert req['meter_map'] == []
    assert req['tempo_map'][0]['origin'] == 'midi_default'
    assert req['evidence']['time_grid'] is None


@pytest.mark.parametrize('chunked', [False, True])
def test_single_and_chunked_manifest_roundtrip(request_m1, tmp_path, monkeypatch, chunked):
    if chunked: monkeypatch.setattr(cm, 'MANIFEST_CHUNK', 1200)
    out = tmp_path/'out'
    m1.import_proposal(request_m1, cm.canonical(proposal(request_m1)), out, provenance='mock')
    midi, _ = cm.read_midi((out/'arranged.mid').read_bytes())
    assert cm.has_arrangement_manifest(midi)
    assert any(m.type == 'text' and m.text.startswith(cm.PART_PREFIX) for t in midi.tracks for m in t) == chunked
    if chunked:
        # Reverse metadata messages without moving end_of_track.
        messages = [m for m in midi.tracks[-1] if m.type == 'text']
        midi.tracks[-1] = mido.MidiTrack(list(reversed(messages)))
        shuffled = tmp_path/'shuffled.mid'
        shuffled.write_bytes(encode(midi))
        doc = cm.import_arranged_midi(shuffled)
        assert [n['id'] for n in doc['tracks'][0]['notes']] == ['mock-note-1', 'mock-note-2']


@pytest.mark.parametrize('case', ['missing', 'duplicate', 'mixed', 'checksum', 'oversize', 'malformed'])
def test_malformed_chunks_rejected(request_m1, tmp_path, monkeypatch, case):
    monkeypatch.setattr(cm, 'MANIFEST_CHUNK', 1200)
    out = tmp_path/'out'
    m1.import_proposal(request_m1, cm.canonical(proposal(request_m1)), out, provenance='mock')
    midi, _ = cm.read_midi((out/'arranged.mid').read_bytes())
    track = midi.tracks[-1]
    if case == 'missing': del track[0]
    if case == 'duplicate': track.insert(0, track[0].copy())
    if case == 'mixed': track.insert(0, mido.MetaMessage('text', text=cm.PREFIX+'e30='))
    if case == 'checksum': track[0].text = track[0].text[:-1]+('A' if track[0].text[-1] != 'A' else 'B')
    if case == 'oversize': monkeypatch.setattr(cm, 'MANIFEST_LIMIT', 1)
    if case == 'malformed': track[0].text = cm.PART_PREFIX+'broken'
    path = tmp_path/'bad.mid'
    path.write_bytes(encode(midi))
    assert cm.has_arrangement_manifest(midi)  # must not fall back to piano-source import
    with pytest.raises(ValueError): cm.import_arranged_midi(path)


def test_cli_mock_export_import(mock_midi, tmp_path):
    cfg = tmp_path/'config.json'
    cfg.write_bytes(cm.canonical(config()))
    m1.main(['export', '--midi', str(mock_midi), '--config', str(cfg), '--out', str(tmp_path/'cli-request')])
    req = m1.strict_json((tmp_path/'cli-request'/'context.json').read_bytes())
    prop = tmp_path/'proposal.json'
    prop.write_bytes(cm.canonical(proposal(req)))
    m1.main(['import', '--request', str(tmp_path/'cli-request'/'context.json'), '--proposal', str(prop),
             '--provenance', 'mock', '--out', str(tmp_path/'cli-result')])
    assert (tmp_path/'cli-result'/'verification.json').exists()


def test_confirmed_pickup_grid_retained_separately_from_midi(project, tmp_path):
    grid = dict(version='1', status='user_confirmed', origin_seconds=.25,
                tempo_map=[dict(beat=0, bpm=96), dict(beat=2, bpm=100)],
                meter_map=[dict(bar=1, numerator=3, denominator=4), dict(bar=2, numerator=6, denominator=8)],
                pickup_quarters=1)
    store.confirm_grid_project(project, grid, 0)
    req = m1.export_request('project', project, config(3500, 4000), tmp_path/'grid', editor_state=probe(project))
    assert req['evidence']['time_grid'] == grid
    assert req['tempo_map'][0]['microseconds_per_quarter'] == 500000
    assert req['meter_map'] == []  # human grid is not invented MIDI metadata


def test_distinct_source_tracks_and_note_identity(mock_midi):
    midi, _ = cm.read_midi(mock_midi.read_bytes())
    twin = mido.MidiTrack(m.copy(channel=4) if hasattr(m, 'channel') else m.copy() for m in midi.tracks[1])
    midi.tracks.append(twin)
    mock_midi.write_bytes(encode(midi))
    piece = import_midi(mock_midi)
    info = src.inspect_midi(mock_midi.read_bytes())
    mapped, _ = src.check_piece(piece, info)
    assert len(mapped) == 4
    assert len({n['id'] for n in mapped}) == len({n['piece_note_id'] for n in mapped}) == 4
    assert {n['track'] for n in mapped} == {1, 2}
    assert {n['piece_track'] for n in mapped} == {0, 1}


def test_type_zero_source_preserved(mock_midi, tmp_path):
    midi, _ = cm.read_midi(mock_midi.read_bytes())
    midi.tracks = [mido.merge_tracks(midi.tracks)]
    midi.type = 0
    mock_midi.write_bytes(encode(midi))
    req = m1.export_request('midi', mock_midi, config(), tmp_path/'type0-request')
    report = m1.import_proposal(req, cm.canonical(proposal(req)), tmp_path/'type0-result', provenance='mock')
    assert report['source_tracks'] == 1 and report['source_event_comparison'].startswith('all_messages')


def test_default_real_chunk_threshold(request_m1, mock_midi, tmp_path):
    with src.capture('midi', mock_midi) as snap:
        doc = m1.compile_proposal(snap, request_m1, proposal(request_m1), provenance='mock')
        doc['warnings'].append('mock padding only ' * 20000)
        path = tmp_path/'large.mid'
        path.write_bytes(cm.export_bytes(doc))
        midi, _ = cm.read_midi(path.read_bytes())
        chunks = [m for t in midi.tracks for m in t if m.type == 'text' and m.text.startswith(cm.PART_PREFIX)]
        assert len(chunks) >= 2
        m1.verify_roundtrip(snap, doc, path)
