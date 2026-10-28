import json
from pathlib import Path

import pytest

from piano_assistant.sample_ingest import file_sha256, register_local_sample


def test_registers_supported_sample_with_local_only_manifest(tmp_path):
    source = tmp_path / 'source' / 'idea.m4a'
    source.parent.mkdir()
    source.write_bytes(b'local m4a fixture')
    root = tmp_path / 'samples'
    result = register_local_sample(source, root, received='2026-10-26')
    local = Path(result['local_path'])
    manifest = json.loads((local.parent / 'manifest.json').read_text('utf-8'))
    assert result['status'] == 'registered'
    assert local.read_bytes() == source.read_bytes()
    assert result['sha256'] == file_sha256(source)
    assert result['authorization'] == 'local_sample_only'
    assert result['transcription'] == 'not_run'
    assert result['external_transfer'] is False
    assert manifest['processing'] == {
        'transcription': 'not_run', 'project_creation': 'not_run',
        'music_evaluation': 'not_run'}
    assert 'external upload' in manifest['authorization']['not_allowed_without_separate_authorization']


def test_duplicate_reuses_existing_file_without_second_copy(tmp_path):
    first = tmp_path / 'first.wav'
    second = tmp_path / 'second.wav'
    first.write_bytes(b'same sample')
    second.write_bytes(b'same sample')
    root = tmp_path / 'samples'
    registered = register_local_sample(first, root, received='2026-10-26')
    duplicate = register_local_sample(second, root, received='2026-10-27')
    assert duplicate['status'] == 'already_registered'
    assert duplicate['local_path'] == registered['local_path']
    assert len(list(root.rglob('*.wav'))) == 1
    assert len(list(root.rglob('manifest.json'))) == 1


@pytest.mark.parametrize('name', ['idea.flac', 'idea.txt', 'idea.piano'])
def test_rejects_unsupported_files_without_registry_changes(tmp_path, name):
    source = tmp_path / name
    source.write_bytes(b'data')
    root = tmp_path / 'samples'
    with pytest.raises(ValueError, match='Supported formats'):
        register_local_sample(source, root)
    assert not root.exists()


def test_rejects_missing_empty_and_directory_inputs(tmp_path):
    root = tmp_path / 'samples'
    empty = tmp_path / 'empty.mp3'
    empty.write_bytes(b'')
    with pytest.raises(ValueError, match='Empty'):
        register_local_sample(empty, root)
    with pytest.raises(ValueError, match='readable file'):
        register_local_sample(tmp_path / 'missing.m4a', root)
    folder = tmp_path / 'folder.wav'
    folder.mkdir()
    with pytest.raises(ValueError, match='readable file'):
        register_local_sample(folder, root)
