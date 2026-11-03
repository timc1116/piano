import json
from pathlib import Path
import zipfile

from scripts.audit_windows_release import audit, REQUIRED_ROOT_FILES


def make_root(tmp_path):
    root = tmp_path / 'source'
    for relative in REQUIRED_ROOT_FILES:
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('fixture', encoding='utf-8')
    package = root / 'piano_assistant'
    package.mkdir(exist_ok=True)
    (package / '__init__.py').write_text('__version__ = "0.6.0rc1"\n', encoding='utf-8')
    (root / 'release/windows/manifest.json').write_text(json.dumps({
        'app_version': '0.6.0rc1',
        'channel': 'release_candidate',
        'launch_entry': '启动钢琴创作助手.vbs',
        'diagnostic_entry': '诊断钢琴创作助手.vbs',
        'install_entry': '安装或修复钢琴创作助手.vbs',
        'maintenance_entry': '卸载或清理钢琴创作助手.vbs',
        'update_policy': 'manual_release_only',
        'validated_python_architecture': 'CPython x86-64',
        'data_root': r'%LOCALAPPDATA%\PianoAssistant',
        'legacy_data_migration': 'copy_verify_keep_source',
        'uninstall_user_data_policy': 'preserve_by_default',
        'runtime_lock': 'requirements-windows-py39.lock.txt',
        'development_dependencies_included': False,
        'diagnostics_import_probe': 'isolated_subprocess',
    }), encoding='utf-8')
    return root


def make_archive(root, archive, skip=(), extra=None):
    prefix = 'piano-assistant-0.6.0rc1-windows-source'
    with zipfile.ZipFile(archive, 'w') as target:
        for path in root.rglob('*'):
            if path.is_file() and path.relative_to(root).as_posix() not in skip:
                target.write(path, (Path(prefix) / path.relative_to(root)).as_posix())
        if extra:
            target.writestr(prefix + '/' + extra[0], extra[1])
    return archive


def test_current_whitelist_archive_passes_without_claiming_clean_machine(tmp_path):
    root = make_root(tmp_path)
    result = audit(root, make_archive(root, tmp_path / 'release.zip'))
    assert result['state'] == 'pass'
    assert result['network_access'] is False
    assert result['clean_machine_acceptance'] is False
    assert result['entry_count'] == result['expected_file_count']


def test_stale_or_sensitive_archive_fails(tmp_path):
    root = make_root(tmp_path)
    (root / 'piano_assistant/new_feature.py').write_text('VALUE = 1\n', encoding='utf-8')
    archive = make_archive(
        root, tmp_path / 'stale.zip', skip={'piano_assistant/new_feature.py'},
        extra=('work/.chatgpt-auth/token.txt', 'sk-' + 'a' * 24))
    result = audit(root, archive)
    assert result['state'] == 'fail'
    assert any('new_feature.py' in failure for failure in result['failures'])
    assert any('forbidden release content' in failure for failure in result['failures'])
    assert any('possible secret material' in failure for failure in result['failures'])


def test_modified_payload_fails(tmp_path):
    root = make_root(tmp_path)
    archive = make_archive(root, tmp_path / 'modified.zip')
    prefix = 'piano-assistant-0.6.0rc1-windows-source'
    rewritten = tmp_path / 'rewritten.zip'
    with zipfile.ZipFile(archive) as source, zipfile.ZipFile(rewritten, 'w') as target:
        for info in source.infolist():
            data = source.read(info)
            if info.filename == prefix + '/README.md':
                data = b'changed'
            target.writestr(info, data)
    result = audit(root, rewritten)
    assert result['state'] == 'fail'
    assert any('README.md' in failure for failure in result['failures'])


def test_development_channel_and_pytest_runtime_dependency_fail(tmp_path):
    root = make_root(tmp_path)
    manifest = root / 'release/windows/manifest.json'
    value = json.loads(manifest.read_text('utf-8'))
    value['channel'] = 'development'
    manifest.write_text(json.dumps(value), encoding='utf-8')
    (root / 'requirements.txt').write_text('pytest==8.3.5\n', encoding='utf-8')
    (root / 'requirements-windows-py39.lock.txt').write_text(
        'pytest==8.3.5\n', encoding='utf-8')
    result = audit(root, make_archive(root, tmp_path / 'development.zip'))
    assert result['state'] == 'fail'
    assert any('channel' in failure for failure in result['failures'])
    assert any('requirements include pytest' in failure for failure in result['failures'])
    assert any('lock includes pytest' in failure for failure in result['failures'])
