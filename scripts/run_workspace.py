"""Explicit opt-in launcher; never installs or changes the existing environment."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / '.ui-runtime' / 'site-packages'))

def check_runtime():
    """Verify the release runtime without creating a window or registering file types."""
    from importlib.metadata import version
    from PySide6 import QtCore, QtNetwork, QtQml, QtQuickControls2
    import shiboken6
    import resvg_py
    import verovio
    from piano_assistant import qt_workspace

    ui = ROOT / '.ui-runtime' / 'site-packages'
    for module in (QtCore, shiboken6, resvg_py, verovio):
        if ui.resolve() not in Path(module.__file__).resolve().parents:
            raise RuntimeError('A workspace dependency is not loaded from this release')
    qml = Path(qt_workspace.__file__).with_name('qml')
    if not (qml / 'Workspace.qml').is_file():
        raise RuntimeError('Current Workspace QML entry is missing')
    qt_qml = Path(QtCore.QLibraryInfo.path(QtCore.QLibraryInfo.LibraryPath.QmlImportsPath))
    if not (qt_qml / 'QtQuick' / 'Controls' / 'qmldir').is_file():
        raise RuntimeError('Qt Quick Controls runtime is missing')
    print('Piano Workspace runtime ready: ' + version('PySide6-Essentials'))


if __name__ == '__main__':
    if sys.argv[1:] == ['--check-runtime']:
        check_runtime()
        raise SystemExit(0)
    from piano_assistant.workspace_instance import WorkspaceBuildMismatch
    try:
        from piano_assistant.qt_workspace import main
        main()
    except WorkspaceBuildMismatch:
        import ctypes
        ctypes.windll.user32.MessageBoxW(
            None, '已打开的 Piano 窗口不是本次启动的版本。请先保存手上的工程并关闭该窗口，再从桌面重新打开。已打开的工程没有被更换。', 'Piano', 48)
        raise SystemExit(2)
    except Exception:
        import traceback
        log = ROOT / '.cache' / 'qt-workspace-startup-error.log'
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text(traceback.format_exc(), encoding='utf8')
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, '原型启动失败，详细信息：\n'+str(log), 'piano', 16)
        raise
