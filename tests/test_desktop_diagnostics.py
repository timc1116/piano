import json
from pathlib import Path
import zipfile

from piano_assistant import __version__
from piano_assistant.desktop_diagnostics import diagnose, format_report, write_report
from scripts.build_release_archive import build


def release_root(tmp_path):
    for relative in (
            '启动钢琴创作助手.vbs', '诊断钢琴创作助手.vbs', '安装或修复钢琴创作助手.vbs',
            'requirements.txt', 'requirements-chatgpt-auth.txt'):
        (tmp_path / relative).write_text('fixture', encoding='utf-8')
    (tmp_path / 'piano_assistant').mkdir()
    manifest = tmp_path / 'release' / 'windows' / 'manifest.json'
    manifest.parent.mkdir(parents=True)
    manifest.write_text(json.dumps({
        'app_version': __version__, 'channel': 'release_candidate'}), encoding='utf-8')
    return tmp_path


def all_modules(_name):
    return object()


def all_imports(name):
    return True, name + ' imported'


def read_vbs(path):
    payload = Path(path).read_bytes()
    assert payload.startswith(b'\xff\xfe')
    return payload.decode('utf-16')


def test_ready_diagnostic_is_offline_and_distinguishes_optional_transkun(tmp_path):
    root = release_root(tmp_path)
    result = diagnose(root, module_finder=all_modules, module_importer=all_imports,
                      version_info=(3, 9, 7))
    assert result['state'] == 'ready'
    assert result['network_access'] is False
    assert result['online_update_checked'] is False
    assert result['update_policy'] == 'manual_release_only'
    assert result['backends'][0]['available'] is True
    assert result['backends'][1]['available'] is False


def test_missing_dependency_and_mixed_release_require_repair(tmp_path):
    root = release_root(tmp_path)
    (root / 'release/windows/manifest.json').write_text(json.dumps({
        'app_version': 'different', 'channel': 'development'}), encoding='utf-8')
    result = diagnose(
        root, module_finder=lambda name: None if name == 'basic_pitch' else object(),
        version_info=(3, 11, 0), module_importer=all_imports)
    assert result['state'] == 'repair_required'
    failed = {row['id'] for row in result['checks'] if row['status'] == 'failed'}
    assert {'python-version', 'module-basic-pitch', 'release-version'} <= failed


def test_wrong_python_architecture_requires_repair(tmp_path):
    result = diagnose(release_root(tmp_path), module_finder=all_modules,
                      module_importer=all_imports,
                      version_info=(3, 9, 7), pointer_bits=32,
                      implementation='CPython')
    assert result['state'] == 'repair_required'
    failed = {row['id'] for row in result['checks'] if row['status'] == 'failed'}
    assert 'python-architecture' in failed


def test_report_is_bilingual_atomic_and_contains_no_online_claim(tmp_path):
    result = diagnose(release_root(tmp_path), module_finder=all_modules,
                      module_importer=all_imports,
                      version_info=(3, 9, 7))
    report = tmp_path / '.cache' / 'diagnostics.txt'
    written = write_report(result, report)
    text = report.read_text('utf-8')
    assert Path(written) == report.resolve()
    assert '本机安装诊断 / Piano Assistant local diagnostics' in text
    assert 'Network access: none' in text
    assert 'updates are manual only' in text
    assert not report.with_name(report.name + '.tmp').exists()
    assert format_report(result) == text


def test_broken_binary_import_requires_repair(tmp_path):
    def importer(name):
        return (False, 'import failed: bad DLL') if name == 'onnxruntime' else (True, 'ok')
    result = diagnose(release_root(tmp_path), module_finder=all_modules,
                      module_importer=importer, version_info=(3, 9, 7))
    assert result['state'] == 'repair_required'
    row = next(item for item in result['checks'] if item['id'] == 'module-onnxruntime')
    assert row['status'] == 'failed' and 'bad DLL' in row['detail']


def test_double_click_entries_separate_offline_launch_from_explicit_install():
    root = Path(__file__).parents[1]
    launcher = read_vbs(root / '启动钢琴创作助手.vbs').lower()
    installer = read_vbs(root / '安装或修复钢琴创作助手.vbs').lower()
    diagnostic = read_vbs(root / '诊断钢琴创作助手.vbs').lower()
    assert 'desktop-diagnostics' in launcher and 'review-ui' in launcher
    assert 'powershell' not in launcher and 'http://' not in launcher and 'https://' not in launcher
    assert 'install.ps1' in installer and 'powershell.exe' in installer
    assert 'msgbox' in installer
    assert 'desktop-diagnostics' in diagnostic and 'notepad.exe' in diagnostic
    assert '“' not in launcher and '”' not in launcher


def test_release_builder_is_whitelisted_and_manifest_matches_package():
    root = Path(__file__).parents[1]
    manifest = json.loads((root / 'release/windows/manifest.json').read_text('utf-8'))
    script_payload = (root / 'scripts/build-windows-release.ps1').read_bytes()
    assert script_payload.startswith(b'\xef\xbb\xbf')
    script = script_payload.decode('utf-8-sig')
    assert manifest['app_version'] == __version__
    assert manifest['channel'] == 'release_candidate'
    assert manifest['update_policy'] == 'manual_release_only'
    assert manifest['validated_python_architecture'] == 'CPython x86-64'
    assert manifest['uninstall_user_data_policy'] == 'preserve_by_default'
    assert manifest['runtime_lock'] == 'requirements-windows-py39.lock.txt'
    assert manifest['development_dependencies_included'] is False
    assert manifest['diagnostics_import_probe'] == 'isolated_subprocess'
    assert "'piano_assistant'" in script and "'release/windows'" in script
    assert "'work'" not in script and "'.venv'" not in script and "'.git'" not in script


def test_release_archive_preserves_unicode_entry_names(tmp_path):
    stage = tmp_path / 'release-stage'
    stage.mkdir()
    (stage / '启动钢琴创作助手.vbs').write_text('fixture', encoding='utf-8')
    archive = build(stage, tmp_path / 'release.zip')
    with zipfile.ZipFile(archive) as source:
        assert source.namelist() == ['release-stage/启动钢琴创作助手.vbs']
        assert source.read(source.namelist()[0]) == b'fixture'

def test_qt_team_release_requires_current_launcher_not_legacy(tmp_path):
    root = release_root(tmp_path)
    previous = root / '启动钢琴创作助手.vbs'
    previous.unlink()
    (root / 'scripts').mkdir()
    (root / 'scripts' / 'run_workspace.py').touch()
    current = root / 'Piano 钢琴工作区.vbs'
    current.touch()
    def check():
        return diagnose(root, module_finder=all_modules, module_importer=all_imports,
                        version_info=(3, 9, 7))
    assert check()['state'] == 'ready'
    current.unlink()
    previous.touch()
    assert check()['state'] == 'repair_required'

def test_english_team_launchers(tmp_path):
    root = release_root(tmp_path)
    for old, new in (
        ('启动钢琴创作助手.vbs', 'Open Piano.vbs'),
        ('诊断钢琴创作助手.vbs', 'Diagnose Piano.vbs'),
        ('安装或修复钢琴创作助手.vbs', 'Install or Repair Piano.vbs'),
    ):
        (root / old).rename(root / new)
    def check():
        return diagnose(root, module_finder=all_modules, module_importer=all_imports,
                        version_info=(3, 9, 7))
    assert check()['state'] == 'ready'
    (root / 'Open Piano.vbs').unlink()
    assert check()['state'] == 'repair_required'
