"""Official portable startup. All runtime paths are relative to the extracted ZIP."""
import os
import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = Path(os.environ['LOCALAPPDATA']) / 'PianoTeam'
UI = ROOT / '.ui-runtime' / 'site-packages'


def configure():
    executable = Path(sys.executable).resolve()
    if executable.parent != ROOT / 'Runtime' or executable.name.lower() not in ('python.exe', 'pythonw.exe'):
        raise RuntimeError('Use the bundled runtime.')
    python = ROOT / 'DuET' / 'Runtime' / 'python.exe'
    model = ROOT / 'DuET' / 'Model'
    basic = ROOT / 'Runtime' / 'Lib' / 'site-packages'
    ffmpeg = next((basic / 'imageio_ffmpeg' / 'binaries').glob('ffmpeg*.exe'), None)
    if not ffmpeg:
        raise FileNotFoundError('Missing bundled FFmpeg.')
    for path in (python, model / 'config.json', model / 'model.safetensors',
                 basic / 'basic_pitch/saved_models/icassp_2022/nmp.onnx',
                 ROOT / 'Transkun/Packages/transkun/pretrained/2.0.pt',
                 ROOT / 'Transkun/Packages/transkun/pretrained/2.0.conf',
                 ROOT / 'Transkun/Packages/torchaudio/__init__.py',
                 ROOT / 'scripts/transkun_worker.py',
                 UI / 'PySide6/plugins/platforms/qwindows.dll'):
        if not path.is_file() or not path.stat().st_size:
            raise FileNotFoundError(str(path.relative_to(ROOT)))
    os.environ.update(
        PIANO_PORTABLE='1', PIANO_ASSISTANT_DATA_ROOT=str(DATA),
        PIANO_DUET_PYTHON=str(python), PIANO_DUET_MODEL=str(model),
        PIANO_DUET_LIBRARIES='', PIANO_DUET_FONT='', PIANO_DUET_CONFIG=str(ROOT / 'DuET' / 'bundled.json'),
        IMAGEIO_FFMPEG_EXE=str(ffmpeg), NUMBA_CACHE_DIR=str(DATA / 'cache' / 'numba'),
        MPLCONFIGDIR=str(DATA / 'cache' / 'matplotlib'),
        QT_PLUGIN_PATH=str(UI / 'PySide6' / 'plugins'), QML2_IMPORT_PATH=str(UI / 'PySide6' / 'qml'),
    )
    sys.path.insert(0, str(UI))


def main():
    phase = 'Prepare the local data folder'
    report = DATA / 'startup-error.txt'
    try:
        DATA.mkdir(parents=True, exist_ok=True)
        report.unlink(missing_ok=True)
        phase = 'Locate bundled runtime files'
        configure()
        phase = 'Load Qt and the score renderer'
        from run_workspace import check_runtime
        check_runtime()
        if sys.argv[1:] == ['--check-runtime']:
            return 0
        phase = 'Open the Piano workspace'
        from piano_assistant.qt_workspace import main as open_workspace
        open_workspace()
        return 0
    except (Exception, SystemExit) as exc:
        if isinstance(exc, SystemExit) and exc.code in (None, 0):
            return 0
        message = (f'{phase} failed: {exc}\n'
                   'Extract the complete ZIP to a new folder. If it fails again, send this report to the team.\n')
        try:
            report.write_text(message + traceback.format_exc(), encoding='utf-16')
        except OSError:
            pass
        print(message, file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.path.insert(0, str(ROOT / 'scripts'))
    raise SystemExit(main())

