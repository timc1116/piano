import json
from pathlib import Path

import pytest

from piano_assistant.windows_data import data_path, migrate_legacy_data


def test_release_data_root_can_be_outside_install(monkeypatch, tmp_path):
    external = tmp_path / 'LocalAppData' / 'PianoAssistant'
    monkeypatch.setenv('PIANO_ASSISTANT_DATA_ROOT', str(external))
    assert data_path('work/user-projects') == external / 'work' / 'user-projects'
    assert data_path('work/user-samples') == external / 'work' / 'user-samples'
    assert data_path('work/.chatgpt-auth') == external / 'work' / '.chatgpt-auth'
    assert data_path('.cache') == external / '.cache'


def test_migration_copies_and_verifies_without_deleting_source(tmp_path):
    source, target = tmp_path / 'release-old', tmp_path / 'data'
    fixtures = {
        'work/user-projects/example.piano': b'project',
        'work/user-samples/take.wav': b'audio',
        'work/.chatgpt-auth/account.json': b'encrypted',
        '.cache/review-ui.json': b'{}',
    }
    for relative, payload in fixtures.items():
        path = source / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(payload)
    result = migrate_legacy_data(source, target)
    assert result['state'] == 'complete'
    assert result['source_deleted'] is False
    assert {row['status'] for row in result['items']} == {'copied_verified'}
    for relative, payload in fixtures.items():
        assert (source / relative).read_bytes() == payload
        assert (target / relative).read_bytes() == payload
    repeated = migrate_legacy_data(source, target)
    assert {row['status'] for row in repeated['items']} == {'already_copied'}


def test_migration_refuses_preserved_data_conflict_and_keeps_both(tmp_path):
    source, target = tmp_path / 'old', tmp_path / 'new'
    for root, payload in ((source, b'old'), (target, b'new')):
        path = root / 'work/user-projects/song.piano'
        path.parent.mkdir(parents=True)
        path.write_bytes(payload)
    with pytest.raises(FileExistsError, match='refusing to overwrite'):
        migrate_legacy_data(source, target)
    assert (source / 'work/user-projects/song.piano').read_bytes() == b'old'
    assert (target / 'work/user-projects/song.piano').read_bytes() == b'new'


def test_cache_conflict_is_non_destructive(tmp_path):
    source, target = tmp_path / 'old', tmp_path / 'new'
    for root, payload in ((source, b'old-cache'), (target, b'new-cache')):
        path = root / '.cache/state.json'
        path.parent.mkdir(parents=True)
        path.write_bytes(payload)
    result = migrate_legacy_data(source, target)
    cache = next(row for row in result['items'] if row['relative'] == '.cache')
    assert cache['status'] == 'cache_conflict_preserved_both'
    assert (source / '.cache/state.json').read_bytes() == b'old-cache'
    assert (target / '.cache/state.json').read_bytes() == b'new-cache'


def test_windows_entries_set_external_data_root_and_installer_validates_x64():
    root = Path(__file__).parents[1]
    for name in (
        '启动钢琴创作助手.vbs', '诊断钢琴创作助手.vbs',
        '安装或修复钢琴创作助手.vbs', '卸载或清理钢琴创作助手.vbs',
    ):
        payload = (root / name).read_bytes()
        assert payload.startswith(b'\xff\xfe')
        text = payload.decode('utf-16')
        assert 'PIANO_ASSISTANT_DATA_ROOT' in text
        assert '%LOCALAPPDATA%\\PianoAssistant' in text
    installer = (root / 'scripts/install.ps1').read_text('utf-8')
    assert "struct.calcsize('P')*8" in installer
    assert "platform.python_implementation()" in installer
    assert "@('-3.9-64')" in installer
    assert 'requirements-windows-py39.lock.txt' in installer
    assert "'-r' 'requirements.txt'" not in installer
    assert 'pytest==' not in (root / 'requirements-windows-py39.lock.txt').read_text('utf-8').lower()
    assert 'pytest==' not in (root / 'requirements.txt').read_text('utf-8').lower()
    assert 'pytest==' in (root / 'requirements-dev.txt').read_text('utf-8').lower()


def test_maintenance_entry_separates_cache_credentials_and_preserved_data():
    root = Path(__file__).parents[1]
    script = (root / 'scripts/manage-windows-data.ps1').read_text('utf-8')
    assert "[ValidateSet('Menu', 'Status', 'ClearCache', 'ClearCredentials', 'UninstallInstructions')]" in script
    assert "Join-Path $dataRoot '.cache'" in script
    assert "Join-Path $dataRoot 'work\\.chatgpt-auth'" in script
    assert 'Projects and imported audio are never removed by this tool.' in script
    assert "Remove-Item -LiteralPath $fullTarget" in script
    assert 'delete-all-user-data' in script
