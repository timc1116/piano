"""Desktop import orchestration with cancellable analysis and atomic publishing.

The public project is published only after a complete evidence package has
passed the existing project-store validation. Registered source samples remain
local; this module performs no provider or model-network calls.
"""
from importlib.util import find_spec
import os
from pathlib import Path
from queue import Empty, Queue
import subprocess
import sys
import tempfile
from threading import Event, Lock, Thread
import time

from .model import read_json, sha256
from . import project_store


AUDIO_EXTENSIONS = ('.m4a', '.mp3', '.wav')


class ImportCancelled(Exception):
    pass


def backend_statuses(root=None):
    """Return actual local runtime availability without loading either model."""
    root = Path(root or Path(__file__).resolve().parent.parent)
    basic_missing = [name for name in ('basic_pitch', 'onnxruntime') if find_spec(name) is None]
    transkun_python = root / '.venv-transkun' / 'Scripts' / 'python.exe'
    transkun_worker = root / 'scripts' / 'transkun_worker.py'
    return [
        dict(name='basic-pitch', available=not basic_missing,
             detail=('主环境已就绪' if not basic_missing else
                     '缺少本地组件：' + ', '.join(basic_missing))),
        dict(name='transkun', available=transkun_python.is_file() and transkun_worker.is_file(),
             detail=('独立 CPU 环境已就绪' if transkun_python.is_file() and transkun_worker.is_file()
                     else '尚未安装 Transkun 独立环境')),
    ]


def _terminate_tree(process):
    if process.poll() is not None:
        return
    if os.name == 'nt':
        subprocess.run(['taskkill', '/PID', str(process.pid), '/T', '/F'],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
    else:
        process.terminate()
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=5)


def publish_analysis(sample, analysis_dir, project_path):
    """Validate a completed analysis package and atomically publish a project."""
    sample, analysis_dir, project_path = map(Path, (sample, analysis_dir, project_path))
    status = read_json(analysis_dir / 'status.json')
    if status.get('state') != 'complete' or status.get('midi', {}).get('state') != 'available':
        raise ValueError('Transcription did not produce a playable MIDI project')
    piece_path = analysis_dir / 'piece.json'
    midi_path = analysis_dir / 'transcription.mid'
    if not piece_path.is_file() or not midi_path.is_file():
        raise ValueError('Transcription artifacts are incomplete')
    piece = read_json(piece_path)
    digest = sha256(sample)
    binding = dict(recording_sha256=digest, input_sha256=digest,
                   start_seconds=0, end_seconds=piece['duration_seconds'])
    return project_store.create_project(
        project_path, recording=sample, input_audio=sample,
        piece_path=piece_path, midi_path=midi_path, binding=binding)


class ImportJob:
    """One desktop import job; Tk code consumes events via ``drain``."""
    def __init__(self, sample, backend, project, runner=None):
        self.sample = Path(sample).resolve()
        self.backend = backend
        self.project = Path(project).resolve()
        self.runner = runner
        self.events = Queue()
        self.cancelled = Event()
        self._process = None
        self._process_lock = Lock()
        self.thread = Thread(target=self._run, daemon=False)

    def start(self):
        if not self.sample.is_file():
            raise ValueError('Local recording does not exist')
        if self.sample.suffix.lower() not in AUDIO_EXTENSIONS:
            raise ValueError('Desktop project creation currently accepts M4A, MP3 or WAV audio')
        if self.backend not in {row['name'] for row in backend_statuses() if row['available']}:
            raise ValueError('Selected transcription backend is not available locally')
        if self.project.suffix.lower() != '.piano':
            raise ValueError('Project filename must end in .piano')
        if self.project.exists():
            raise FileExistsError(self.project)
        self.thread.start()

    def cancel(self):
        self.cancelled.set()

    def _progress(self, message):
        if not self.cancelled.is_set():
            self.events.put(('progress', message))

    def _default_runner(self, source, output, backend):
        command = [sys.executable, '-m', 'piano_assistant', 'analyze',
                   str(source), '--backend', backend, '--out', str(output)]
        flags = (subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW) if os.name == 'nt' else 0
        stdout_path, stderr_path = output.parent / 'worker.stdout.log', output.parent / 'worker.stderr.log'
        with stdout_path.open('wb') as stdout, stderr_path.open('wb') as stderr:
            process = subprocess.Popen(command, cwd=Path(__file__).resolve().parent.parent,
                                       stdout=stdout, stderr=stderr, creationflags=flags)
            with self._process_lock:
                self._process = process
            try:
                while process.poll() is None:
                    if self.cancelled.is_set():
                        _terminate_tree(process)
                        raise ImportCancelled('Import canceled')
                    time.sleep(.1)
                if process.returncode:
                    detail = stderr_path.read_text('utf-8', errors='replace')[-2000:].strip()
                    raise RuntimeError(detail or 'Transcription process failed')
            finally:
                with self._process_lock:
                    self._process = None

    def _run(self):
        try:
            if self.cancelled.is_set():
                raise ImportCancelled('Import canceled')
            self.project.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(prefix='.piano-ui-import-', dir=self.project.parent) as folder:
                analysis = Path(folder) / 'analysis'
                self._progress('Preparing local transcription…')
                runner = self.runner or self._default_runner
                runner(self.sample, analysis, self.backend)
                if self.cancelled.is_set():
                    raise ImportCancelled('Import canceled')
                self._progress('Validating MIDI and creating the local project…')
                result = publish_analysis(self.sample, analysis, self.project)
                # A cancellation after atomic publication must not hide the project.
                self.events.put(('complete', dict(project=str(self.project), result=result)))
        except ImportCancelled as exc:
            self.events.put(('cancelled', str(exc)))
        except Exception as exc:
            self.events.put(('failed', str(exc)))

    def drain(self):
        while True:
            try:
                yield self.events.get_nowait()
            except Empty:
                return
