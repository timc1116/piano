"""Prototype boundary tests, using real project storage and MIDI round trips."""
import hashlib
import sqlite3
import pytest
from test_project_store import inputs, project
from piano_assistant import project_store as store
from piano_assistant.workspace_model import WorkspaceModel
from piano_assistant.constraints import source_reference


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_edit_undo_save_reopen_keeps_source_and_assets(project, tmp_path):
    before = digest(project)
    model = WorkspaceModel(project)
    try:
        original = model.piece
        model.edit('a', {'pitch': 62, 'velocity': 91})
        assert model.dirty
        model.undo()
        assert model.piece == original and not model.dirty
        model.redo()
        destination = tmp_path / 'new.piano'
        model.save_as(destination)
        assert not model.dirty and digest(project) == before
        reopened = WorkspaceModel(destination)
        try:
            assert reopened.piece == model.piece
            assert reopened.piece['pedals'] == original['pedals']
            assert store.inspect_project(project)['assets'] == store.inspect_project(destination)['assets']
        finally:
            reopened.close()
        with pytest.raises(FileExistsError):
            model.save_as(project)
        with pytest.raises(FileExistsError):
            model.save_as(destination)
        assert digest(project) == before
    finally:
        model.close()


def test_invalid_edit_is_atomic_and_branch_drops_redo(project, tmp_path):
    model = WorkspaceModel(project)
    try:
        with pytest.raises(ValueError):
            model.edit('a', {'end': -1})
        assert model.index == 0
        for values in ({'pitch': 128}, {'velocity': 0}, {'start': float('nan')}):
            with pytest.raises(ValueError):
                model.edit('a', values)
        model.edit('a', {'pitch': 62})
        model.undo()
        model.edit('b', {'pitch': 66})
        model.redo()
        assert model.index == 1
        model.save_as(tmp_path / 'branch.piano')
        assert store.read_version(tmp_path / 'branch.piano') == model.piece
    finally:
        model.close()


def test_saved_lock_cannot_be_bypassed(project):
    piece = store.read_version(project)
    store.annotate_project(project, dict(version='1', status='user_confirmed', updates=[
        dict(note_id='a', locked=True)]), 0)
    before = digest(project)
    model = WorkspaceModel(project)
    try:
        with pytest.raises(ValueError, match='locked'):
            model.edit('a', {'pitch': 65})
        assert model.index == 0 and digest(project) == before
    finally:
        model.close()


def test_corrupt_source_fails_without_modification(tmp_path):
    path = tmp_path / 'bad.piano'
    path.write_bytes(b'not a database')
    before = digest(path)
    with pytest.raises(sqlite3.DatabaseError):
        WorkspaceModel(path)
    assert digest(path) == before


def test_failed_save_does_not_publish(project, tmp_path, monkeypatch):
    model = WorkspaceModel(project)
    before = digest(project)
    try:
        model.edit('a', {'pitch': 66})
        def fail(*args):
            raise OSError('simulated write failure')
        monkeypatch.setattr(store, 'correct_project', fail)
        with pytest.raises(OSError):
            model.save_as(tmp_path/'failed.piano')
        assert not (tmp_path/'failed.piano').exists()
        assert model.dirty and digest(project)==before
    finally:
        model.close()


def test_empty_project_load_and_roundtrip(inputs, tmp_path):
    from piano_assistant.model import read_json, write_json
    from piano_assistant.midi_io import export_midi
    value = read_json(inputs['piece_path'])
    value['notes'], value['pedals'] = [], []
    write_json(inputs['piece_path'], value)
    export_midi(value, inputs['midi_path'])
    path = tmp_path/'empty.piano'
    store.create_project(path, **inputs)
    model = WorkspaceModel(path)
    try:
        assert model.piece['notes'] == []
        model.save_as(tmp_path/'empty-copy.piano')
        assert store.read_version(tmp_path/'empty-copy.piano') == value
    finally:
        model.close()

def test_exclusive_archive_publish_never_replaces_existing_files(tmp_path):
    from piano_assistant.workspace_model import publish_archive
    source = tmp_path / "source.piano"
    source.with_suffix(".full-grid.json").write_text("original clock")
    stage = tmp_path / "stage.piano"
    stage.write_bytes(b"validated score project")
    target = tmp_path / "target.piano"
    target.write_bytes(b"user existing")
    with pytest.raises(FileExistsError):
        publish_archive(stage, target, source)
    assert target.read_bytes() == b"user existing"
    assert stage.read_bytes() == b"validated score project"
    assert not target.with_suffix(".full-grid.json").exists()
    target = tmp_path / "fresh.piano"
    publish_archive(stage, target, source)
    assert target.read_bytes() == b"validated score project"
    assert target.with_suffix(".full-grid.json").read_text() == "original clock"
