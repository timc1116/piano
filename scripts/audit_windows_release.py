"""Offline integrity audit for a Windows source-bootstrap release archive.

This is a preflight gate, not clean-machine acceptance.  It compares the ZIP
with the current whitelisted source inputs without importing the application,
loading a model, reading credentials, or accessing the network.
"""

import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import zipfile


WORKSPACE_ENTRY = 'Piano 钢琴工作区.vbs'
LEGACY_ENTRY = '启动钢琴创作助手.vbs'
WORKSPACE_LOCK = 'requirements-ui.txt'
WORKSPACE_PINS = {'PySide6-Essentials==6.10.3', 'shiboken6==6.10.3'}


REQUIRED_ROOT_FILES = {
    WORKSPACE_ENTRY, WORKSPACE_LOCK,
    'scripts/run_workspace.py', 'scripts/install-workspace-runtime.ps1', 'scripts/inspect_suno_mcp.py',
    'piano_assistant/qml/Workspace.qml',
    '启动钢琴创作助手.vbs',
    '诊断钢琴创作助手.vbs',
    '安装或修复钢琴创作助手.vbs',
    '卸载或清理钢琴创作助手.vbs',
    'README.md', 'README_EN.md', 'README-教师版.md', 'docs/WINDOWS_WORKSPACE.md',
    'USER_GUIDE.md',
    '使用指南.md',
    'requirements.txt',
    'requirements-chatgpt-auth.txt',
    'requirements-windows-py39.lock.txt',
    'docs/v0.6/CLEAN_WINDOWS_ACCEPTANCE_CONTRACT.md',
    'docs/v0.6/WINDOWS_DATA_MIGRATION_CONTRACT.md',
    'docs/v0.6/WINDOWS_RELEASE_CONTRACT.md',
    'release/windows/manifest.json',
    'scripts/install.ps1',
    'scripts/manage-windows-data.ps1',
    'scripts/start-review.ps1',
    'scripts/transkun_worker.py',
}

FORBIDDEN_PARTS = {
    '.git', '.ui-runtime', '.runtimes', '.venv', '.venv-transkun', '.cache', '__pycache__',
    'work', 'models', 'weights', '.chatgpt-auth',
}

FORBIDDEN_SUFFIXES = {'.pyc', '.pyo', '.onnx', '.pt', '.pth', '.ckpt'}

SECRET_PATTERNS = (
    re.compile(rb'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----'),
    re.compile(rb'\bsk-[A-Za-z0-9_-]{20,}\b'),
)


def _sha256_bytes(value):
    return hashlib.sha256(value).hexdigest().upper()


def _sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open('rb') as source:
        for block in iter(lambda: source.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest().upper()


def _current_release_files(root):
    root = Path(root).resolve()
    files = set(REQUIRED_ROOT_FILES)
    for path in (root / 'piano_assistant').rglob('*'):
        if path.name != 'unnamed_phrase_v3.json' and path.is_file() and '__pycache__' not in path.parts and path.suffix not in {'.pyc', '.pyo'}:
            files.add(path.relative_to(root).as_posix())
    return files


def audit(root, archive):
    root, archive = Path(root).resolve(), Path(archive).resolve()
    failures, warnings = [], []
    archive_hash = _sha256_file(archive)
    expected = _current_release_files(root)
    with zipfile.ZipFile(str(archive)) as source:
        infos = source.infolist()
        names = [info.filename for info in infos if not info.is_dir()]
        if not names:
            failures.append('archive is empty')
            prefix = ''
        else:
            roots = {PurePosixPath(name).parts[0] for name in names}
            if len(roots) != 1:
                failures.append('archive must contain exactly one top-level directory')
            prefix = sorted(roots)[0] + '/'

        relative_names = []
        normalized = set()
        payloads = {}
        for info in infos:
            name = info.filename
            path = PurePosixPath(name)
            if path.is_absolute() or '..' in path.parts or '\\' in name:
                failures.append('unsafe archive path: ' + name)
                continue
            lowered = name.casefold()
            if lowered in normalized:
                failures.append('duplicate or case-colliding archive path: ' + name)
            normalized.add(lowered)
            if info.is_dir():
                continue
            if not prefix or not name.startswith(prefix):
                failures.append('entry outside release root: ' + name)
                continue
            relative = name[len(prefix):]
            relative_names.append(relative)
            parts = {part.casefold() for part in PurePosixPath(relative).parts}
            forbidden = sorted(parts & {part.casefold() for part in FORBIDDEN_PARTS})
            if forbidden or PurePosixPath(relative).suffix.casefold() in FORBIDDEN_SUFFIXES:
                failures.append('forbidden release content: ' + relative)
            data = source.read(info)
            payloads[relative] = data
            if any(pattern.search(data) for pattern in SECRET_PATTERNS):
                failures.append('possible secret material: ' + relative)

        actual = set(relative_names)
        missing = sorted(expected - actual)
        extra = sorted(actual - expected)
        if missing:
            failures.append('missing current whitelisted inputs: ' + ', '.join(missing))
        if extra:
            failures.append('unexpected archive inputs: ' + ', '.join(extra))
        for relative in sorted(expected & actual):
            source_path = root / Path(relative)
            if source_path.is_file() and payloads.get(relative) != source_path.read_bytes():
                failures.append('archive content differs from current source: ' + relative)

        manifest_name = 'release/windows/manifest.json'
        package_name = 'piano_assistant/__init__.py'
        if manifest_name in payloads and package_name in payloads:
            try:
                manifest = json.loads(payloads[manifest_name].decode('utf-8'))
                package_text = payloads[package_name].decode('utf-8')
                match = re.search(r'^__version__\s*=\s*[\'\"]([^\'\"]+)', package_text, re.MULTILINE)
                package_version = match.group(1) if match else None
                if manifest.get('app_version') != package_version:
                    failures.append('release manifest and package versions differ')
                if manifest.get('channel') not in ('release_candidate', 'stable'):
                    failures.append('release manifest channel is not releasable')
                entry_fields = {
                    'launch_entry': WORKSPACE_ENTRY,
                    'legacy_launch_entry': LEGACY_ENTRY,
                    'diagnostic_entry': '诊断钢琴创作助手.vbs',
                    'install_entry': '安装或修复钢琴创作助手.vbs',
                    'maintenance_entry': '卸载或清理钢琴创作助手.vbs',
                }
                for field, expected_name in entry_fields.items():
                    if manifest.get(field) != expected_name or expected_name not in actual:
                        failures.append('manifest entry mismatch: ' + field)
                if manifest.get('update_policy') != 'manual_release_only':
                    failures.append('release update policy is not manual_release_only')
                if manifest.get('validated_python_architecture') != 'CPython x86-64':
                    failures.append('release Python architecture is not CPython x86-64')
                if manifest.get('data_root') != r'%LOCALAPPDATA%\PianoAssistant':
                    failures.append('release data root is not outside the install directory')
                if manifest.get('legacy_data_migration') != 'copy_verify_keep_source':
                    failures.append('release legacy migration is not copy/verify/keep-source')
                if manifest.get('uninstall_user_data_policy') != 'preserve_by_default':
                    failures.append('release uninstall policy does not preserve user data by default')
                if manifest.get('runtime_lock') != 'requirements-windows-py39.lock.txt':
                    failures.append('release runtime lock metadata is invalid')
                if manifest.get('workspace_runtime_lock') != WORKSPACE_LOCK:
                    failures.append('workspace runtime lock metadata is invalid')
                ui_lock = payloads.get(WORKSPACE_LOCK, b'').decode('utf-8')
                ui_pins = {line.strip() for line in ui_lock.splitlines()
                           if line.strip() and not line.lstrip().startswith('#')}
                if ui_pins != WORKSPACE_PINS:
                    failures.append('workspace runtime lock does not match the supported Qt pins')
                if manifest.get('development_dependencies_included') is not False:
                    failures.append('release includes development dependencies')
                if manifest.get('diagnostics_import_probe') != 'isolated_subprocess':
                    failures.append('release diagnostics do not require isolated imports')
                runtime_requirements = payloads.get('requirements.txt', b'').decode('utf-8')
                runtime_lock = payloads.get(
                    'requirements-windows-py39.lock.txt', b'').decode('utf-8')
                if re.search(r'^pytest(?:\[.*\])?\s*[=<>!~]', runtime_requirements,
                             re.MULTILINE | re.IGNORECASE):
                    failures.append('runtime requirements include pytest')
                if re.search(r'^pytest==', runtime_lock, re.MULTILINE | re.IGNORECASE):
                    failures.append('runtime lock includes pytest')
            except (UnicodeDecodeError, ValueError, TypeError) as exc:
                failures.append('invalid release metadata: ' + str(exc))

    return {
        'schema': 'windows_release_preflight_1',
        'state': 'pass' if not failures else 'fail',
        'archive': str(archive),
        'archive_sha256': archive_hash,
        'entry_count': len(names),
        'expected_file_count': len(expected),
        'failures': failures,
        'warnings': warnings,
        'network_access': False,
        'clean_machine_acceptance': False,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('archive')
    parser.add_argument('--root', default=Path(__file__).resolve().parent.parent)
    parser.add_argument('--out')
    args = parser.parse_args()
    result = audit(args.root, args.archive)
    encoded = json.dumps(result, ensure_ascii=False, indent=2) + '\n'
    if args.out:
        output = Path(args.out)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(encoded, encoding='utf-8')
    print(encoded, end='')
    return 0 if result['state'] == 'pass' else 2


if __name__ == '__main__':
    raise SystemExit(main())
