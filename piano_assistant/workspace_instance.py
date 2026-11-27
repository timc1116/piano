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


# Group the state and operations for workspace build mismatch.
class WorkspaceBuildMismatch(RuntimeError):
    """A different loaded build owns the normal workspace slot."""


def workspace_build(root, entry):
    """Fingerprint the loaded UI source; never use the project or personal data."""
    # Divide to calculate source.
    source = root / 'piano_assistant'
    # Use sha256 on hashlib to compute digest.
    digest = hashlib.sha256(entry.encode())
    files = [*source.glob('*.py'), *(source / 'qml').rglob('*.qml'),
             *(source / 'translations').glob('*.qm')]
    # Process path from sorted(files).
    for path in sorted(files):
        # Merge these entries into digest.
        digest.update(path.relative_to(source).as_posix().encode() + b'\0')
        # Merge these entries into digest.
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


# Group the state and operations for workspace instance.
class WorkspaceInstance(QObject):
    # Use signal to compute requested.
    requested = Signal(str)

    # Set up the workspace instance state and dependencies.
    def __init__(self, root, build):
        # Init on super().
        super().__init__()
        self.build = build
        # Use path to compute base.
        base = Path(QStandardPaths.writableLocation(QStandardPaths.AppLocalDataLocation))
        # Mkdir on base.
        base.mkdir(parents=True, exist_ok=True)
        key = hashlib.sha256(str(base / root.name).casefold().encode()).hexdigest()[:24]
        # Combine the values for name.
        self.name = 'PianoWorkspace-' + key
        # Use qlock file to compute lock.
        self.lock = QLockFile(str(base / (self.name + '.lock')))
        # Use qlocal server to compute server.
        self.server = QLocalServer(self)
        # Set socket options on server.
        self.server.setSocketOptions(QLocalServer.UserAccessOption)
        # Connect on new connection.
        self.server.newConnection.connect(self.accept)

    def acquire(self, path):
        # Combine the values for deadline.
        deadline = time.monotonic() + 12
        # Keep processing while time.monotonic() < deadline.
        while time.monotonic() < deadline:
            # Handle the case where self.lock.tryLock(0).
            if self.lock.tryLock(0):
                # Reject this input when not self.server.listen(self.name).
                if not self.server.listen(self.name):
                    raise RuntimeError(self.server.errorString())
                return True
            # Use qlocal socket to compute client.
            client = QLocalSocket()
            # Connect to server on client.
            client.connectToServer(self.name)
            # Handle the case where not client.waitForConnected(250).
            if not client.waitForConnected(250):
                # Sleep on time.
                time.sleep(.08)
                continue
            if not client.canReadLine() and not client.waitForReadyRead(10000):
                raise RuntimeError('The existing workspace did not respond.')
            # Normalize pid to an integer.
            pid = int(bytes(client.readLine()).strip())
            # Handle the case where sys.platform == 'win32'.
            if sys.platform == 'win32':
                # Allow set foreground window on user32.
                ctypes.windll.user32.AllowSetForegroundWindow(pid)
            # Write on client.
            client.write(json.dumps({'path': path, 'build': self.build}).encode() + b'\n')
            # Flush on client.
            client.flush()
            # Handle the case where not client.canReadLine().
            if not client.canReadLine():
                # Wait for ready read on client.
                client.waitForReadyRead(5000)
            # Use strip to compute ack.
            ack = bytes(client.readLine()).strip()
            # Pre-versioned builds reject the object without delivering the path.
            if ack in (b'build-mismatch', b'invalid'):
                raise WorkspaceBuildMismatch()
            # Reject this input when ack != b'ok'.
            if ack != b'ok':
                raise RuntimeError('The existing workspace could not receive the request.')
            return False
        raise RuntimeError('The existing workspace is still starting.')

    def accept(self):
        # Keep processing while self.server.hasPendingConnections().
        while self.server.hasPendingConnections():
            # Use next pending connection on server to compute socket.
            socket = self.server.nextPendingConnection()
            # Set read buffer size on socket.
            socket.setReadBufferSize(262144)
            # Connect on disconnected.
            socket.disconnected.connect(socket.deleteLater)
            # Connect on ready read.
            socket.readyRead.connect(lambda sock=socket: self.receive(sock))
            # Write on socket.
            socket.write(str(os.getpid()).encode() + b'\n')
            # Flush on socket.
            socket.flush()

    def receive(self, socket):
        # Exit early when not socket.canReadLine().
        if not socket.canReadLine():
            return
        try:
            # Use loads on json to compute request.
            request = json.loads(bytes(socket.readLine()))
            if not isinstance(request, dict) or request.get('build') != self.build:
                # A pre-versioned caller cannot understand our build but must
                # not route an open request to a different edition.
                socket.write(b'build-mismatch\n')
                # Flush on socket.
                socket.flush()
                # Disconnect from server on socket.
                socket.disconnectFromServer()
                return
            # Look up 'path' on request for path.
            path = request.get('path')
            if not isinstance(path, str) or path and Path(path).suffix.lower() != '.piano':
                raise ValueError('Unsupported request')
            # Write on socket.
            socket.write(b'ok\n')
            # Flush on socket.
            socket.flush()
            # Notify listeners of requested.
            self.requested.emit(path)
        except (ValueError, UnicodeError):
            # Write on socket.
            socket.write(b'invalid\n')
        # Disconnect from server on socket.
        socket.disconnectFromServer()

    # Close.
    def close(self):
        # Close on server.
        self.server.close()
        # Unlock on lock.
        self.lock.unlock()


def register_file_type(root):
    """Offer this launcher for .piano and default only an unassociated extension."""
    # Exit early when sys.platform != 'win32'.
    if sys.platform != 'win32':
        return
    import winreg
    classes = 'Software\\Classes\\'
    from .windows_data import portable
    prog = 'WindowsPiano.PortableProject' if portable() else 'WindowsPiano.Project'
    # Set value.
    def set_value(subkey, value):
        # Keep create key on winreg scoped to this block.
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, classes + subkey) as key:
            # Set value ex on winreg.
            winreg.SetValueEx(key, '', 0, winreg.REG_SZ, value)
    # Set value.
    set_value(prog, 'Windows Piano project')
    launcher = root / 'Open Piano.vbs'
    if not launcher.is_file():
        launcher = root / 'Piano 钢琴工作区.vbs'
    set_value(prog + r'\shell\open\command', f'wscript.exe "{launcher}" "%1"')
    # Keep create key on winreg scoped to this block.
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, classes + r'.piano\OpenWithProgids') as key:
        # Set value ex on winreg.
        winreg.SetValueEx(key, prog, 0, winreg.REG_NONE, b'')
    try:
        # Use query value on winreg to compute existing.
        existing = winreg.QueryValue(winreg.HKEY_CLASSES_ROOT, '.piano')
    except FileNotFoundError:
        existing = ''
    # Handle the case where no existing.
    if not existing:
        # Set value.
        set_value('.piano', prog)
        # Shchange notify on shell32.
        ctypes.windll.shell32.SHChangeNotify(0x08000000, 0, None, None)
