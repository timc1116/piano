"""Elect one desktop workspace and deliver Explorer open requests over a user-only pipe."""
import ctypes
import hashlib
import json
import os
import sys
import time
from pathlib import Path

from PySide6.QtCore import QLockFile, QObject, QStandardPaths, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket


class WorkspaceBuildMismatch(RuntimeError):
    """A different loaded build owns the normal workspace slot."""


def workspace_build(root, entry):
    """Fingerprint the loaded UI source; never use the project or personal data."""
    source = root / 'piano_assistant'
    digest = hashlib.sha256(entry.encode())
    files = [*source.glob('*.py'), *(source / 'qml').rglob('*.qml'),
             *(source / 'translations').glob('*.qm')]
    for path in sorted(files):
        digest.update(path.relative_to(source).as_posix().encode() + b'\0')
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


class WorkspaceInstance(QObject):
    requested = Signal(str)

    def __init__(self, root, build):
        super().__init__()
        self.build = build
        base = Path(QStandardPaths.writableLocation(QStandardPaths.AppLocalDataLocation))
        base.mkdir(parents=True, exist_ok=True)
        key = hashlib.sha256(str(base / root.name).casefold().encode()).hexdigest()[:24]
        self.name = 'PianoWorkspace-' + key
        self.lock = QLockFile(str(base / (self.name + '.lock')))
        self.server = QLocalServer(self)
        self.server.setSocketOptions(QLocalServer.UserAccessOption)
        self.server.newConnection.connect(self.accept)

    def acquire(self, path):
        deadline = time.monotonic() + 12
        while time.monotonic() < deadline:
            if self.lock.tryLock(0):
                if not self.server.listen(self.name):
                    raise RuntimeError(self.server.errorString())
                return True
            client = QLocalSocket()
            client.connectToServer(self.name)
            if not client.waitForConnected(250):
                time.sleep(.08)
                continue
            if not client.canReadLine() and not client.waitForReadyRead(10000):
                raise RuntimeError('The existing workspace did not respond.')
            pid = int(bytes(client.readLine()).strip())
            if sys.platform == 'win32':
                ctypes.windll.user32.AllowSetForegroundWindow(pid)
            client.write(json.dumps({'path': path, 'build': self.build}).encode() + b'\n')
            client.flush()
            if not client.canReadLine():
                client.waitForReadyRead(5000)
            ack = bytes(client.readLine()).strip()
            # Pre-versioned builds reject the object without delivering the path.
            if ack in (b'build-mismatch', b'invalid'):
                raise WorkspaceBuildMismatch()
            if ack != b'ok':
                raise RuntimeError('The existing workspace could not receive the request.')
            return False
        raise RuntimeError('The existing workspace is still starting.')

    def accept(self):
        while self.server.hasPendingConnections():
            socket = self.server.nextPendingConnection()
            socket.setReadBufferSize(262144)
            socket.disconnected.connect(socket.deleteLater)
            socket.readyRead.connect(lambda sock=socket: self.receive(sock))
            socket.write(str(os.getpid()).encode() + b'\n')
            socket.flush()

    def receive(self, socket):
        if not socket.canReadLine():
            return
        try:
            request = json.loads(bytes(socket.readLine()))
            if not isinstance(request, dict) or request.get('build') != self.build:
                # A pre-versioned caller cannot understand our build but must
                # not route an open request to a different edition.
                socket.write(b'build-mismatch\n')
                socket.flush()
                socket.disconnectFromServer()
                return
            path = request.get('path')
            if not isinstance(path, str) or path and Path(path).suffix.lower() != '.piano':
                raise ValueError('Unsupported request')
            socket.write(b'ok\n')
            socket.flush()
            self.requested.emit(path)
        except (ValueError, UnicodeError):
            socket.write(b'invalid\n')
        socket.disconnectFromServer()

    def close(self):
        self.server.close()
        self.lock.unlock()


def register_file_type(root):
    """Offer this launcher for .piano and default only an unassociated extension."""
    if sys.platform != 'win32':
        return
    import winreg
    classes = 'Software\\Classes\\'
    prog = 'WindowsPiano.Project'
    def set_value(subkey, value):
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, classes + subkey) as key:
            winreg.SetValueEx(key, '', 0, winreg.REG_SZ, value)
    set_value(prog, 'Windows Piano project')
    launcher = root / 'Open Piano.vbs'
    if not launcher.is_file():
        launcher = root / 'Piano 钢琴工作区.vbs'
    set_value(prog + r'\shell\open\command', f'wscript.exe "{launcher}" "%1"')
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, classes + r'.piano\OpenWithProgids') as key:
        winreg.SetValueEx(key, prog, 0, winreg.REG_NONE, b'')
    try:
        existing = winreg.QueryValue(winreg.HKEY_CLASSES_ROOT, '.piano')
    except FileNotFoundError:
        existing = ''
    if not existing:
        set_value('.piano', prog)
        ctypes.windll.shell32.SHChangeNotify(0x08000000, 0, None, None)
