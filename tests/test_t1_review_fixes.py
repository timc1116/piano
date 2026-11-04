"""Independent T1 review regressions; all music/project fixtures are synthetic."""
import copy
import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest

from piano_assistant import climax_midi as cm, symbolic_m1 as m1, symbolic_source as src
from piano_assistant import project_store as store
from piano_assistant.climax import edit_document, save_revision, validate_document
from tests.test_project_store import inputs, project, plan
from tests.test_symbolic_m1 import mock_midi, config, proposal, probe


@pytest.fixture
def document(mock_midi, tmp_path):
    request = m1.export_request('midi', mock_midi, config(), tmp_path/'request')
    with src.capture('midi', mock_midi) as snapshot:
        return m1.compile_proposal(snapshot, request, proposal(request), provenance='mock')


@pytest.mark.parametrize('field,value', [
    ('id', '../escaped'), ('id', '..\\escaped'), ('id', '/absolute'),
    ('id', 'C:\\absolute'), ('id', 'C:relative'), ('id', '\\\\server\\share'),
    ('id', '.'), ('id', '..'), ('id', ''), ('id', 'trailing.'), ('id', 'trailing '),
    ('id', 'CON'), ('id', 'nul.json'), ('id', 'COM1'), ('id', 'LPT9.txt'),
    ('id', 'bad:stream'), ('id', 'bad*id'), ('id', 'bad?id'), ('id', 'bad|id'),
    ('id', 'bad<id'), ('id', 'bad>id'), ('id', 'bad"id'), ('id', 'bad\x00id'),
    ('id', 'bad\nid'), ('id', True), ('id', 7),
    ('revision', '../escape'), ('revision', '/absolute'), ('revision', 'C:\\escape'),
    ('revision', '..\\escape'), ('revision', '0'), ('revision', -1),
    ('revision', 1.5), ('revision', True), ('revision', None),
])
def test_unsafe_document_path_rejected_before_any_write(document, tmp_path, monkeypatch, field, value):
    document[field] = value
    before = set(tmp_path.rglob('*'))
    def forbidden_write(*args):
        raise AssertionError('Unsafe input reached filesystem writer')
    monkeypatch.setattr('piano_assistant.climax.atomic_create', forbidden_write)
    with pytest.raises(ValueError, match='document (ID|revision)'):
        save_revision(document, tmp_path/'versions')
    assert set(tmp_path.rglob('*')) == before


@pytest.mark.parametrize('ident,revision', [
    ('climax-0123456789abcdef', 0), ('m1-0123456789abcdef', 2),
    ('legacy_version.1', 100), ('old legal name', 1), ('\u94a2\u7434\u7f16\u914d', 0),
])
def test_legal_document_names_remain_compatible(document, tmp_path, ident, revision):
    document['id'], document['revision'] = ident, revision
    folder = tmp_path/'versions'
    path = save_revision(document, folder)
    assert path.resolve().parent == folder.resolve()
    assert json.loads(path.read_text('utf8')) == document


@pytest.mark.parametrize('bounds', [None, {}, {'start_tick':0, 'end_tick':1921},
    {'start_tick':False, 'end_tick':1920}, {'start_tick':0, 'end_tick':1920, 'extra':1}])
def test_m1_persisted_range_must_match_selection(document, bounds):
    document['m1']['target_range'] = bounds
    with pytest.raises(ValueError, match='target tick range'):
        validate_document(document)


@pytest.mark.parametrize('legacy', [False, True])
@pytest.mark.parametrize('start,end', [(120, 480), (480, 960), (960, 1920)])
def test_m1_edit_exact_tick_bounds_across_tempos(mock_midi, tmp_path, legacy, start, end):
    cfg = config(end)
    cfg['selection']['start_tick'] = start
    request = m1.export_request('midi', mock_midi, cfg, tmp_path/'request')
    prop = proposal(request)
    prop['notes'] = [dict(id='boundary', pitch=61, velocity=60, start_tick=start, end_tick=end)]
    with src.capture('midi', mock_midi) as snapshot:
        doc = m1.compile_proposal(snapshot, request, prop, provenance='mock')
        clock = snapshot['info']['clock']
    if legacy:
        doc['m1'].pop('target_range', None)
    exact = edit_document(doc, 'mock-violin', note_id='boundary', changes={'end':clock.to_seconds(end)})
    path = tmp_path/'exact.mid'
    path.write_bytes(cm.export_bytes(exact))
    restored = cm.import_arranged_midi(path)
    assert clock.to_tick(restored['tracks'][0]['notes'][0]['end']) == end
    for change in ({'end':clock.to_seconds(end+1)}, {'start':clock.to_seconds(start-1)}):
        with pytest.raises(ValueError, match='(target tick|context range)'):
            edit_document(doc, 'mock-violin', note_id='boundary', changes=change)
    assert doc['revision'] == 0


@pytest.mark.parametrize('operation', ['export', 'import'])
@pytest.mark.parametrize('journal', ['delete', 'wal'])
def test_sqlite_competing_save_is_blocked_until_publication(project, tmp_path, monkeypatch, operation, journal):
    # Real SQLite connections and production save API; no lock is mocked.
    with sqlite3.connect(project) as db:
        assert db.execute('PRAGMA journal_mode='+journal).fetchone()[0] == journal
    observer = probe(project)
    req = m1.export_request('project', project, config(3500, 4000), tmp_path/'initial', editor_state=observer)
    original_piece = store.read_version(project)
    with src.capture('project', project, editor_state=observer) as snapshot:
        original_bytes = snapshot['raw']
    correction = plan(original_piece)
    real_publish = m1._publish
    attempts, waiting, finished = [], Event(), Event()
    writer_thread = [None]
    real_connect = sqlite3.connect

    def connect(*args, **kwargs):
        connection = real_connect(*args, **kwargs)
        # Observe the production writer actually attempting BEGIN IMMEDIATE.
        from threading import current_thread
        if current_thread().ident == writer_thread[0]:
            connection.set_trace_callback(lambda sql: waiting.set() if sql == 'BEGIN IMMEDIATE' else None)
        return connection

    monkeypatch.setattr(store.sqlite3, 'connect', connect)

    def save():
        from threading import current_thread
        writer_thread[0] = current_thread().ident
        try:
            return store.correct_project(project, correction, 0)
        finally:
            finished.set()

    with ThreadPoolExecutor(max_workers=1) as executor:
        futures = []

        def during_publish(stage, output):
            # A second actual connection cannot update even the revision field.
            db = real_connect(project, timeout=.05)
            try:
                with pytest.raises(sqlite3.OperationalError, match='locked'):
                    db.execute('UPDATE state SET revision=revision+1 WHERE singleton=1')
                db.rollback()
            finally:
                db.close()
            futures.append(executor.submit(save))
            assert waiting.wait(2), 'Production writer did not reach BEGIN IMMEDIATE'
            assert not finished.wait(.1), 'Writer saved while publication lock was held'
            assert observer()['revision'] == 0
            real_publish(stage, output)
            assert json.loads((output/'context.json').read_text('utf8'))['source'] == req['source']
            assert observer()['revision'] == 0
            attempts.append('blocked_during_publication')

        monkeypatch.setattr(m1, '_publish', during_publish)
        out = tmp_path/'published'
        if operation == 'export':
            result = m1.export_request('project', project, config(3500, 4000), out, editor_state=observer)
            assert result['source'] == req['source']
        else:
            result = m1.import_proposal(req, cm.canonical(proposal(req)), out,
                                        provenance='mock', editor_state=observer)
            restored = cm.import_arranged_midi(out/'arranged.mid')
            assert cm.source_bytes(restored) == original_bytes
            assert restored['m1']['source'] == req['source']
            assert result['source_sha256'] == req['source']['midi_sha256']
        assert futures[0].result(timeout=5)['revision'] == 1
    assert attempts == ['blocked_during_publication']
    assert observer()['revision'] == 1
    assert store.read_version(project)['notes'][0]['pitch'] == 61
    assert json.loads((out/'context.json').read_text('utf8'))['source']['revision'] == 0
