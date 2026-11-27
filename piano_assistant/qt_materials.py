"""Qt-only materials adapter; reuse local ingestion, transcription and project contracts."""
from importlib.util import find_spec
import json
from pathlib import Path
import re
import shutil
import tempfile
import time
import uuid

from PySide6.QtCore import QObject, Property, QTimer, QUrl, Signal, Slot

from .workspace_language import tr, status_text
from .import_workflow import AUDIO_EXTENSIONS, ImportJob, backend_statuses
from .sample_ingest import register_local_sample
from .playback import decode_recording, WindowsPlayer
from .windows_data import data_path

ROOT = Path(__file__).resolve().parents[1]


def local_backends():
    # Use backend statuses to compute rows.
    rows = backend_statuses()
    # Use find spec to compute basic.
    basic = find_spec('basic_pitch')
    # Choose weights based on basic.
    weights = (Path(basic.origin).parent / 'saved_models/icassp_2022/nmp.onnx') if basic else Path('__missing__')
    files = {'basic-pitch': [weights], 'transkun': [
        ROOT / '.venv-transkun/Lib/site-packages/transkun/pretrained/2.0.pt',
        ROOT / '.venv-transkun/Lib/site-packages/transkun/pretrained/2.0.conf']}
    # Process row from rows.
    for row in rows:
        row['available'] = row['available'] and all(p.is_file() and p.stat().st_size for p in files[row['name']])
        # Choose row['label'] based on row['name'] == 'transkun'.
        row['label'] = 'Transkun · 钢琴 / CPU' if row['name'] == 'transkun' else 'Basic Pitch · 通用 / ONNX'
        # Choose row['detail'] based on row['available'].
        row['detail'] = ('本地组件与权重文件已找到；运行结果以实际转录为准' if row['available'] else '本地组件或权重缺失，暂不可用')
    return sorted(rows, key=lambda row: row['name'] != 'transkun')


# Group the state and operations for evidence import job.
class EvidenceImportJob(ImportJob):
    """Keep raw outputs/logs independently, including failed or cancelled runs."""
    # Set up the evidence import job state and dependencies.
    def __init__(self, *args, evidence, **kwargs):
        # Init on super().
        super().__init__(*args, **kwargs)
        # Use path to compute evidence.
        self.evidence = Path(evidence)

    def _default_runner(self, source, output, backend):
        try:
            return super()._default_runner(source, output, backend)
        finally:
            # Copytree on shutil.
            shutil.copytree(output.parent, self.evidence, dirs_exist_ok=True)


# Group the state and operations for materials bridge.
class MaterialsBridge(QObject):
    # Use signal to compute changed.
    changed = Signal()

    # Set up the materials bridge state and dependencies.
    def __init__(self, workspace):
        # Init on super().
        super().__init__(workspace)
        self.workspace = workspace
        # Use local backends to compute rows.
        self.rows = local_backends()
        # Use next to compute backend.
        self.backend = next((r['name'] for r in self.rows if r['available']), '')
        self.sample = None
        self.preview_temp = None
        self.wav = None
        self.duration = 0.
        self.peaks = []
        self.player = None
        self.playing = False
        self.position = 0.
        self.target = ''
        self.result = ''
        self.result_count = 0
        self.evidence = ''
        self.error = ''
        self.status = '选择一段本地钢琴录音'
        self.phase = 'idle'
        self.job = None
        self.started = 0.
        self.elapsed = 0
        self.cancel_pending = False
        # Use qtimer to compute timer.
        self.timer = QTimer(self)
        # Set interval on timer.
        self.timer.setInterval(100)
        # Connect on timeout.
        self.timer.timeout.connect(self.tick)
        # Start on timer.
        self.timer.start()

    @Property('QVariantMap', notify=changed)
    def state(self):
        return dict(sample=self.sample or {}, ready=bool(self.wav), duration=self.duration,
                    peaks=self.peaks, playing=self.playing, position=self.position,
                    backends=[dict(r,label=tr(r["label"]),detail=tr(r["detail"])) for r in self.rows], backend=self.backend, target=self.target,
                    result=self.result, count=self.result_count, evidence=self.evidence,
                    error=status_text(self.error), status=status_text(self.status), phase=self.phase,
                    running=bool(self.job), elapsed=self.elapsed, cancelPending=self.cancel_pending)

    # Select audio.
    @Slot(str)
    def selectAudio(self, url):
        # Exit early when self.workspace.busy.
        if self.workspace.busy:
            return
        # Stop on workspace.
        self.workspace.stop()
        # Use path to compute path.
        path = Path(QUrl(url).toLocalFile() if url.startswith('file:') else url)
        # Handle the case where path.suffix.lower() not in AUDIO_EXTENSIONS.
        if path.suffix.lower() not in AUDIO_EXTENSIONS:
            self.error = '请选择 M4A、MP3 或 WAV 录音'
            # Notify listeners of changed.
            self.changed.emit()
            return
        self.phase, self.error, self.status = 'preparing', '', '正在保留录音副本并解码试听'
        # Prepare.
        def prepare():
            # Use temporary directory on tempfile to compute folder.
            folder = tempfile.TemporaryDirectory(prefix='piano-materials-')
            try:
                # Use register local sample to compute sample.
                sample = register_local_sample(path)
                # Divide to calculate wav.
                wav = Path(folder.name) / 'preview.wav'
                # Decode recording.
                decode_recording(sample['local_path'], wav)
                import soundfile as sf
                import numpy as np
                # Keep sound file on sf scoped to this block.
                with sf.SoundFile(str(wav)) as stream:
                    # Divide to calculate duration.
                    duration = len(stream) / stream.samplerate
                    # Reject this input when duration <= 0.
                    if duration <= 0:
                        raise ValueError('录音没有可播放的采样')
                    # Take the largest value for block.
                    block = max(1, (len(stream)+699)//700)
                    # Collect the selected entries as peaks.
                    peaks = [float(np.max(np.abs(frames))) for frames in stream.blocks(blocksize=block, dtype='float32', always_2d=True)]
                return sample, folder, wav, duration, peaks, ''
            except Exception as exc:
                # Cleanup on folder.
                folder.cleanup()
                return None, None, None, 0, [], str(exc)
        def prepared(value):
            sample, folder, wav, duration, peaks, error = value
            # Handle the case where error.
            if error:
                self.phase, self.error, self.status = 'failed', error, '录音导入失败；之前的素材仍保留'
            else:
                # Handle the case where self.preview_temp.
                if self.preview_temp:
                    # Cleanup on preview temp.
                    self.preview_temp.cleanup()
                self.sample, self.preview_temp, self.wav = sample, folder, wav
                # Assemble the tuple for duration, peaks, position.
                self.duration, self.peaks, self.position = duration, peaks, 0.
                stem = re.sub(r'[^\w.-]+', '-', Path(sample['source_name']).stem).strip('.-') or 'piano'
                # Divide to calculate base.
                base = data_path('work/user-projects') / (stem+'-'+sample['sha256'][:8]+'.piano')
                target, number = base, 2
                # Keep processing while target.exists().
                while target.exists():
                    # Use with name on base to compute target.
                    target = base.with_name(base.stem+'-'+str(number)+'.piano'); number += 1
                # Normalize target to text.
                self.target = str(target)
                self.result, self.evidence = '', ''
                self.phase, self.status = 'ready', '录音已就绪'
            # Notify listeners of changed.
            self.changed.emit()
        # Task on workspace.
        self.workspace.task('导入录音', prepare, prepared)
        # Notify listeners of changed.
        self.changed.emit()

    # Set backend.
    @Slot(str)
    def setBackend(self, name):
        if not self.workspace.busy and any(r['name'] == name and r['available'] for r in self.rows):
            self.backend = name
            # Notify listeners of changed.
            self.changed.emit()

    # Set target.
    @Slot(str)
    def setTarget(self, url):
        # Handle the case where not self.workspace.busy.
        if not self.workspace.busy:
            # Choose target based on url.startswith('file:').
            self.target = QUrl(url).toLocalFile() if url.startswith('file:') else url
            # Notify listeners of changed.
            self.changed.emit()

    # Play.
    @Slot()
    def play(self):
        # Exit early when self.workspace.busy or not self.wav.
        if self.workspace.busy or not self.wav:
            return
        # Handle the case where self.playing.
        if self.playing:
            # Stop.
            self.stop(); return
        # Stop on workspace.
        self.workspace.stop()
        try:
            # Handle a missing player.
            if self.player is None:
                # Use windows player to compute player.
                self.player = WindowsPlayer()
            # Play recording on player.
            self.player.play_recording(self.wav, 0., self.duration)
            self.playing = True
            self.error = ''
        except Exception as exc:
            # Normalize error to text.
            self.error = str(exc)
        # Notify listeners of changed.
        self.changed.emit()

    # Stop.
    @Slot()
    def stop(self):
        # Handle the case where self.player.
        if self.player:
            try:
                # Stop on player.
                self.player.stop()
            except Exception as exc:
                # Normalize error to text.
                self.error = str(exc)
        self.playing = False
        # Notify listeners of changed.
        self.changed.emit()

    # Start.
    @Slot()
    def start(self):
        # Exit early when self.workspace.busy or not self.wav.
        if self.workspace.busy or not self.wav:
            return
        # Stop on workspace.
        self.workspace.stop()
        try:
            # Use local backends to compute rows.
            self.rows = local_backends()
            if not any(r['name'] == self.backend and r['available'] for r in self.rows):
                raise ValueError('所选转录方式的本地组件或权重缺失')
            # Reject this input when not self.target.strip().
            if not self.target.strip():
                raise ValueError('请选择新项目保存位置')
            # Divide to calculate evidence.
            evidence = data_path('work/transcription-runs') / uuid.uuid4().hex
            # Use evidence import job to compute job.
            job = EvidenceImportJob(self.sample['local_path'], self.backend, self.target, evidence=evidence)
            # Start on job.
            job.start()
            self.job, self.evidence = job, str(evidence)
            self.result, self.error = '', ''
            self.started, self.elapsed = time.monotonic(), 0
            self.cancel_pending = False
            self.phase, self.status = 'running', '正在本地转录'
            self.workspace.busy = True
            self.workspace.task_label = '本地转录'
            self.workspace.elapsed = 0
            # Notify listeners of changed.
            self.workspace.changed.emit()
        except Exception as exc:
            self.phase, self.status, self.error = 'failed', '转录未启动', str(exc)
        # Notify listeners of changed.
        self.changed.emit()

    @Slot()
    def cancel(self):
        # Handle the case where self.job and (not self.cancel_pending).
        if self.job and not self.cancel_pending:
            # Cancel on job.
            self.job.cancel()
            self.cancel_pending = True
            self.status = '正在停止后台进程；若项目已完成保存，将保留结果'
            # Notify listeners of changed.
            self.changed.emit()

    def tick(self):
        # Handle the case where self.job.
        if self.job:
            # Normalize elapsed to an integer.
            elapsed = int(time.monotonic()-self.started)
            # Handle the case where elapsed != self.elapsed.
            if elapsed != self.elapsed:
                self.elapsed = self.workspace.elapsed = elapsed
                # Notify listeners of changed.
                self.workspace.changed.emit(); self.changed.emit()
            # Process kind, value from self.job.drain().
            for kind, value in self.job.drain():
                # Handle the case where kind == 'progress'.
                if kind == 'progress':
                    # Handle the case where not self.cancel_pending.
                    if not self.cancel_pending:
                        # Choose status based on value.startswith('Validating').
                        self.status = ('正在校验 MIDI 并保存项目' if value.startswith('Validating') else '正在本地转录')
                else:
                    # Terminal event is emitted after cleanup/publication; no GUI-thread join.
                    self.job = None
                    self.workspace.busy = False
                    self.cancel_pending = False
                    self.phase = kind
                    try:
                        # Use path to compute folder.
                        folder = Path(self.evidence)
                        # Mkdir on folder.
                        folder.mkdir(parents=True, exist_ok=True)
                        # Write text.
                        (folder / 'qt-outcome.json').write_text(json.dumps(dict(
                            state=kind, elapsed_seconds=self.elapsed, backend=self.backend,
                            project=self.target, source_sha256=self.sample['sha256'],
                            error=value if kind == 'failed' else ''), ensure_ascii=False, indent=2), encoding='utf8')
                    except OSError:
                        # A journal failure must never hide an already published project.
                        self.error = '任务记录写入失败；请保留当前提示与结果路径'
                    # Handle the case where kind == 'complete'.
                    if kind == 'complete':
                        # Read result from value['project'].
                        self.result = value['project']
                        # Choose result count based on 'notes' in value['result'].
                        self.result_count = value['result']['notes'] if 'notes' in value['result'] else 0
                        self.status = '转录完成 · 可进入编辑与核对'
                    elif kind == 'cancelled':
                        self.status = '已取消；录音保留，可重新开始'
                    else:
                        self.status, self.error = '转录失败；录音保留，可重试', value
                    self.workspace.message = self.status
                    # Notify listeners of changed.
                    self.workspace.changed.emit()
                # Notify listeners of changed.
                self.changed.emit()
        # Handle the case where self.player and self.playing.
        if self.player and self.playing:
            try:
                # Use status on player to compute state.
                state = self.player.status()
                # Divide to calculate position.
                self.position = state['position_ms']/1000
                self.playing = state['mode'] == 'playing'
            except Exception as exc:
                # Stop.
                self.stop(); self.error = str(exc)
            # Notify listeners of changed.
            self.changed.emit()

    # Close.
    def close(self):
        # Stop on timer.
        self.timer.stop()
        # Handle the case where self.job.
        if self.job:
            # Cancel on job.
            self.job.cancel()
            # Join on thread.
            self.job.thread.join()
        # Handle the case where self.player.
        if self.player:
            # Close on player.
            self.player.close()
        # Handle the case where self.preview_temp.
        if self.preview_temp:
            # Cleanup on preview temp.
            self.preview_temp.cleanup()
