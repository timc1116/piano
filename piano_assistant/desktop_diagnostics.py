"""Offline Windows desktop installation diagnostics.

The checks in this module never contact the network, refresh credentials, load
transcription models, or inspect user projects.  They are safe to run from the
double-click launcher before the graphical application starts.
"""

from importlib.util import find_spec
import json
import os
from pathlib import Path
import platform
import subprocess
import struct
import sys

from . import __version__


REQUIRED_MODULES = (
    ('numpy', 'NumPy'),
    ('librosa', 'librosa'),
    ('pretty_midi', 'pretty-midi'),
    ('mido', 'mido'),
    ('soundfile', 'soundfile'),
    ('imageio_ffmpeg', 'FFmpeg runtime'),
    ('tkinter', 'Tk desktop runtime'),
    ('tkinterdnd2', 'desktop file drop'),
    ('onnxruntime', 'ONNX Runtime'),
    ('basic_pitch', 'Basic Pitch'),
)

OPTIONAL_ACCOUNT_MODULES = (
    ('requests', 'HTTP transport'),
    ('jwt', 'ChatGPT identity validation'),
    ('cryptography', 'ChatGPT identity cryptography'),
)


def _check(ident, label, ok, severity='error', detail='', repair=''):
    return dict(id=ident, label=label, status='ok' if ok else 'failed',
                severity=severity, detail=detail, repair=repair)


def _probe_import(module):
    """Import a module in an isolated child so a broken native wheel cannot kill diagnostics."""
    flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
    try:
        completed = subprocess.run(
            [sys.executable, '-I', '-c',
             'import importlib; importlib.import_module(%r)' % module],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True,
            timeout=30, creationflags=flags)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, 'import probe failed: %s' % exc
    if completed.returncode == 0:
        return True, 'installed and imported successfully'
    detail = (completed.stderr or completed.stdout or
              'child process exited with code %s' % completed.returncode).strip()
    return False, 'import failed: ' + detail[-500:]


def diagnose(root=None, module_finder=find_spec, version_info=None, pointer_bits=None,
             implementation=None, module_importer=_probe_import):
    """Return a deterministic, JSON-safe snapshot of the local installation."""
    root = Path(root or Path(__file__).resolve().parent.parent).resolve()
    version_info = version_info or sys.version_info
    pointer_bits = pointer_bits or struct.calcsize('P') * 8
    implementation = implementation or platform.python_implementation()
    checks = []
    validated_python = version_info[:2] == (3, 9)
    checks.append(_check(
        'python-version', 'Python runtime', validated_python,
        detail='%s.%s.%s (%s)' % (version_info[0], version_info[1], version_info[2], sys.executable),
        repair='Use the project installer with 64-bit CPython 3.9.'))
    valid_architecture = pointer_bits == 64 and implementation == 'CPython'
    checks.append(_check(
        'python-architecture', 'Python architecture', valid_architecture,
        detail='%s-bit %s' % (pointer_bits, implementation),
        repair='Install official Windows x86-64 CPython 3.9; 32-bit and Store aliases are unsupported.'))

    english_entry = ('Open Piano.vbs', 'Diagnose Piano.vbs', 'Install or Repair Piano.vbs')
    if any((root / entry).is_file() for entry in english_entry):
        launcher, diagnostic, installer = english_entry
    else:
        workspace_entry = 'Piano 钢琴工作区.vbs'
        launcher = (workspace_entry if (root / workspace_entry).is_file()
                    or (root / 'scripts' / 'run_workspace.py').is_file()
                    else '启动钢琴创作助手.vbs')
        diagnostic = '诊断钢琴创作助手.vbs'
        installer = '安装或修复钢琴创作助手.vbs'
    required_available = {}
    for module, label in REQUIRED_MODULES:
        present = module_finder(module) is not None
        available, detail = module_importer(module) if present else (False, 'missing')
        required_available[module] = available
        checks.append(_check(
            'module-' + module.replace('_', '-'), label, available,
            detail=detail,
            repair=f'Run {installer}.'))

    for relative, label in (
            (launcher, 'double-click launcher'),
            (diagnostic, 'double-click diagnostic entry'),
            (installer, 'double-click installer/repair entry'),
            ('requirements.txt', 'base dependency manifest'),
            ('requirements-chatgpt-auth.txt', 'ChatGPT dependency manifest'),
            ('piano_assistant', 'application package')):
        present = (root / relative).exists()
        checks.append(_check(
            'file-' + relative.replace('.', '-').replace('/', '-').replace('\\', '-'),
            label, present, detail=str(root / relative),
            repair='Restore this file from the same release bundle.'))

    optional = []
    for module, label in OPTIONAL_ACCOUNT_MODULES:
        available = module_finder(module) is not None
        optional.append(dict(id=module, label=label, available=available))

    transkun_python = root / '.venv-transkun' / 'Scripts' / 'python.exe'
    transkun_worker = root / 'scripts' / 'transkun_worker.py'
    backends = [
        dict(id='basic-pitch', available=(required_available.get('basic_pitch', False) and
                                          required_available.get('onnxruntime', False)),
             detail='included in the main environment'),
        dict(id='transkun', available=transkun_python.is_file() and transkun_worker.is_file(),
             detail='optional isolated CPU environment'),
    ]

    release = dict(present=False, app_version=None, channel=None)
    manifest = root / 'release' / 'windows' / 'manifest.json'
    if manifest.is_file():
        try:
            value = json.loads(manifest.read_text(encoding='utf-8'))
            release.update(present=True, app_version=value.get('app_version'),
                           channel=value.get('channel'))
            matches = value.get('app_version') == __version__
            checks.append(_check(
                'release-version', 'release manifest version', matches,
                detail='manifest %s / application %s' % (value.get('app_version'), __version__),
                repair='Use files from one complete release bundle.'))
            channel = value.get('channel')
            checks.append(_check(
                'release-channel', 'release manifest channel',
                channel in ('release_candidate', 'stable'),
                detail=str(channel),
                repair='Use a release-candidate or stable bundle, not a development build.'))
        except (OSError, ValueError, TypeError) as exc:
            checks.append(_check('release-manifest', 'release manifest', False,
                                 detail=str(exc), repair='Restore release/windows/manifest.json.'))
    else:
        checks.append(_check('release-manifest', 'release manifest', False,
                             severity='warning', detail='development checkout without release metadata'))

    errors = [row for row in checks if row['status'] == 'failed' and row['severity'] == 'error']
    warnings = [row for row in checks if row['status'] == 'failed' and row['severity'] == 'warning']
    return dict(
        schema='desktop_diagnostics_1', state='repair_required' if errors else 'ready',
        app_version=__version__, root=str(root), platform=platform.platform(),
        python_executable=sys.executable, network_access=False,
        python_bits=pointer_bits, python_implementation=implementation,
        online_update_checked=False, update_policy='manual_release_only',
        checks=checks, optional_account_components=optional, backends=backends,
        release=release, error_count=len(errors), warning_count=len(warnings))


def format_report(result):
    lines = [
        '钢琴创作助手 · 本机安装诊断 / Piano Assistant local diagnostics',
        '状态 / State: ' + result['state'],
        '应用版本 / App version: ' + result['app_version'],
        '项目目录 / Root: ' + result['root'],
        '网络访问 / Network access: none',
        '在线更新 / Online update: not checked; updates are manual only',
        '', '必需检查 / Required checks:',
    ]
    for row in result['checks']:
        mark = 'OK' if row['status'] == 'ok' else row['severity'].upper()
        lines.append('[%s] %s — %s' % (mark, row['label'], row['detail']))
        if row['status'] != 'ok' and row.get('repair'):
            lines.append('    修复 / Repair: ' + row['repair'])
    lines += ['', '转录后端 / Transcription backends:']
    for row in result['backends']:
        lines.append('[%s] %s — %s' % ('OK' if row['available'] else 'OPTIONAL',
                                       row['id'], row['detail']))
    lines += ['', '账号可选组件 / Optional account components:']
    for row in result['optional_account_components']:
        lines.append('[%s] %s' % ('OK' if row['available'] else 'OPTIONAL', row['label']))
    return '\n'.join(lines) + '\n'


def write_report(result, path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + '.tmp')
    temporary.write_text(format_report(result), encoding='utf-8')
    os.replace(str(temporary), str(path))
    return str(path.resolve())
