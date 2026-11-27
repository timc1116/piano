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


# Assemble the tuple for audio extensions.
AUDIO_EXTENSIONS = ('.m4a', '.mp3', '.wav')


# Group the state and operations for import cancelled.
class ImportCancelled(Exception):
    pass


def backend_statuses(root=None):
    """Return actual local runtime availability without loading either model."""
    # Use path to compute root.
    root = Path(root or Path(__file__).resolve().parent.parent)
    # Collect the selected entries as basic missing.
    basic_missing = [name for name in ('basic_pitch', 'onnxruntime') if find_spec(name) is None]
    # Divide to calculate transkun python.
    transkun_python = root / '.venv-transkun' / 'Scripts' / 'python.exe'
    # Divide to calculate transkun worker.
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
    # Use the available process.poll().
    if process.poll() is not None:
        return
    # Handle the case where os.name == 'nt'.
    if os.name == 'nt':
        # Run on subprocess.
        subprocess.run(['taskkill', '/PID', str(process.pid), '/T', '/F'],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
    else:
        # Terminate on process.
        process.terminate()
    try:
        # Wait on process.
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        # Kill on process.
        process.kill()
        # Wait on process.
        process.wait(timeout=5)


# Publish analysis.
def publish_analysis(sample, analysis_dir, project_path):
    """Validate a completed analysis package and atomically publish a project."""
    # Use map to compute sample, analysis dir, project path.
    sample, analysis_dir, project_path = map(Path, (sample, analysis_dir, project_path))
    # Use read json to compute status.
    status = read_json(analysis_dir / 'status.json')
    if status.get('state') != 'complete' or status.get('midi', {}).get('state') != 'available':
        raise ValueError('Transcription did not produce a playable MIDI project')
    # Divide to calculate piece path.
    piece_path = analysis_dir / 'piece.json'
    # Divide to calculate midi path.
    midi_path = analysis_dir / 'transcription.mid'
    # Reject this input when not piece_path.is_file() or not midi_path.is_file().
    if not piece_path.is_file() or not midi_path.is_file():
        raise ValueError('Transcription artifacts are incomplete')
    # Use read json to compute piece.
    piece = read_json(piece_path)
    # Use sha256 to compute digest.
    digest = sha256(sample)
    # Snapshot binding as a dict.
    binding = dict(recording_sha256=digest, input_sha256=digest,
                   start_seconds=0, end_seconds=piece['duration_seconds'])
    return project_store.create_project(
        project_path, recording=sample, input_audio=sample,
        piece_path=piece_path, midi_path=midi_path, binding=binding)


# Group the state and operations for import job.
class ImportJob:
    """One desktop import job; Tk code consumes events via ``drain``."""
    # Set up the import job state and dependencies.
    def __init__(self, sample, backend, project, runner=None):
        # Use resolve on Path(sample) to compute sample.
        self.sample = Path(sample).resolve()
        self.backend = backend
        # Use resolve on Path(project) to compute project.
        self.project = Path(project).resolve()
        self.runner = runner
        # Use queue to compute events.
        self.events = Queue()
        # Use event to compute cancelled.
        self.cancelled = Event()
        self._process = None
        # Use lock to compute process lock.
        self._process_lock = Lock()
        # Use thread to compute thread.
        self.thread = Thread(target=self._run, daemon=False)

    # Start.
    def start(self):
        # Reject this input when not self.sample.is_file().
        if not self.sample.is_file():
            raise ValueError('Local recording does not exist')
        # Reject this input when self.sample.suffix.lower() not in AUDIO_EXTENSIONS.
        if self.sample.suffix.lower() not in AUDIO_EXTENSIONS:
            raise ValueError('Desktop project creation currently accepts M4A, MP3 or WAV audio')
        if self.backend not in {row['name'] for row in backend_statuses() if row['available']}:
            raise ValueError('Selected transcription backend is not available locally')
        # Reject this input when self.project.suffix.lower() != '.piano'.
        if self.project.suffix.lower() != '.piano':
            raise ValueError('Project filename must end in .piano')
        # Reject this input when self.project.exists().
        if self.project.exists():
            raise FileExistsError(self.project)
        # Start on thread.
        self.thread.start()

    def cancel(self):
        # Set on cancelled.
        self.cancelled.set()

    def _progress(self, message):
        # Handle the case where not self.cancelled.is_set().
        if not self.cancelled.is_set():
            # Put on events.
            self.events.put(('progress', message))

    def _default_runner(self, source, output, backend):
        command = [sys.executable, '-m', 'piano_assistant', 'analyze',
                   str(source), '--backend', backend, '--out', str(output)]
        # Choose flags based on os.name == 'nt'.
        flags = (subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW) if os.name == 'nt' else 0
        stdout_path, stderr_path = output.parent / 'worker.stdout.log', output.parent / 'worker.stderr.log'
        # Keep open on stdout path scoped to this block.
        with stdout_path.open('wb') as stdout, stderr_path.open('wb') as stderr:
            # Use popen on subprocess to compute process.
            process = subprocess.Popen(command, cwd=Path(__file__).resolve().parent.parent,
                                       stdout=stdout, stderr=stderr, creationflags=flags)
            with self._process_lock:
                self._process = process
            try:
                # Keep processing while process.poll() is None.
                while process.poll() is None:
                    # Handle the case where self.cancelled.is_set().
                    if self.cancelled.is_set():
                        # Terminate tree.
                        _terminate_tree(process)
                        raise ImportCancelled('Import canceled')
                    # Sleep on time.
                    time.sleep(.1)
                # Handle the case where process.returncode.
                if process.returncode:
                    # Use strip to compute detail.
                    detail = stderr_path.read_text('utf-8', errors='replace')[-2000:].strip()
                    raise RuntimeError(detail or 'Transcription process failed')
            finally:
                with self._process_lock:
                    self._process = None

    # Run.
    def _run(self):
        try:
            # Reject this input when self.cancelled.is_set().
            if self.cancelled.is_set():
                raise ImportCancelled('Import canceled')
            # Mkdir on parent.
            self.project.parent.mkdir(parents=True, exist_ok=True)
            # Keep temporary directory on tempfile scoped to this block.
            with tempfile.TemporaryDirectory(prefix='.piano-ui-import-', dir=self.project.parent) as folder:
                # Divide to calculate analysis.
                analysis = Path(folder) / 'analysis'
                # Progress.
                self._progress('Preparing local transcription…')
                # Evaluate the condition for runner.
                runner = self.runner or self._default_runner
                # Runner.
                runner(self.sample, analysis, self.backend)
                # Reject this input when self.cancelled.is_set().
                if self.cancelled.is_set():
                    raise ImportCancelled('Import canceled')
                # Progress.
                self._progress('Validating MIDI and creating the local project…')
                # Use publish analysis to compute result.
                result = publish_analysis(self.sample, analysis, self.project)
                # A cancellation after atomic publication must not hide the project.
                self.events.put(('complete', dict(project=str(self.project), result=result)))
        except ImportCancelled as exc:
            # Put on events.
            self.events.put(('cancelled', str(exc)))
        except Exception as exc:
            # Put on events.
            self.events.put(('failed', str(exc)))

    def drain(self):
        # Keep processing while True.
        while True:
            try:
                yield self.events.get_nowait()
            except Empty:
                return
