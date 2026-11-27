"""Opt-in Qt Quick workspace. Existing Tk entry points and algorithms are untouched."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json
from hashlib import sha256
import math
from pathlib import Path
import sys
import time
from uuid import uuid4

from PySide6.QtCore import QObject, Property, QProcess, QStandardPaths, QTimer, QUrl, Signal, Slot, qInstallMessageHandler
from PySide6.QtGui import QGuiApplication, QFont
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuickControls2 import QQuickStyle

from .workspace_language import WorkspaceLanguage, tr, status_text, score_status_text
from .project_library import ProjectLibrary, display_title
from .workspace_model import WorkspaceModel, audio_preview
from . import suno_api_io, project_cover
from . import local_notation, full_score_review, keyboard_meter
from .workspace_score import generate_score, generate_full_score, score_requirement
from .protection import protected_ids
from .playback import WindowsPlayer, write_audition_midi
from .correction import apply_correction
from .constraints import source_reference
from .midi_io import validate_midi_export


ROOT = Path(__file__).resolve().parents[1]


def note_name(p):
    return ('C', 'C♯', 'D', 'D♯', 'E', 'F', 'F♯', 'G', 'G♯', 'A', 'A♯', 'B')[p % 12] + str(p // 12 - 1)



# Group the state and operations for workspace bridge.
class WorkspaceBridge(QObject):
    # Use signal to compute changed.
    changed = Signal()
    # Use signal to compute separated tracks ready.
    separatedTracksReady = Signal(str, "QVariantList")
    # Use signal to compute separation progress.
    separationProgress = Signal(str,str,int,int)
    # Use signal to compute project opened.
    projectOpened = Signal()
    # Use signal to compute meter copy opening.
    meterCopyOpening = Signal(str, str)
    # Use signal to compute external open.
    externalOpen = Signal(str)
    # Use signal to compute library changed.
    libraryChanged = Signal()

    @Property('QVariantList', notify=libraryChanged)
    def recentProjects(self):
        return self.library.entries()

    # Refresh library.
    @Slot()
    def refreshLibrary(self):
        # Notify listeners of library changed.
        self.libraryChanged.emit()

    @Slot(str)
    def forgetProject(self, path):
        try:
            # Merge these entries into library.
            self.library.update([path])
            # Refresh library.
            self.refreshLibrary()
        except OSError as exc:
            # Fail.
            self.fail(exc)

    # Use signal to compute language changed.
    languageChanged = Signal()

    @Property(str, notify=languageChanged)
    def language(self):
        return self.locale.code

    # Set language.
    @Slot(str)
    def setLanguage(self, code):
        # Apply on locale.
        self.locale.apply(code, self.engine)
        # Notify listeners of language changed.
        self.languageChanged.emit()
        # Notify listeners of changed.
        self.materials.changed.emit()
        # Notify listeners of changed.
        self.changed.emit()

    # Use signal to compute notes changed.
    notesChanged = Signal()
    # Use signal to compute position changed.
    positionChanged = Signal()

    # Set up the workspace bridge state and dependencies.
    def __init__(self):
        # Init on super().
        super().__init__()
        # QML bindings can query the same map dozens of times per notification.
        # Connect before QML so every observer sees the new snapshot on change.
        # This is display state only; operation gates read live state directly.
        self._state_snapshot = None
        # Connect on changed.
        self.changed.connect(self._invalidate_state_snapshot)
        # Use workspace language to compute locale.
        self.locale = WorkspaceLanguage()
        self.engine = None
        # Use project library to compute library.
        self.library = ProjectLibrary()
        self.track_peaks = {}
        self.continuations = []
        self.continuation_status = ''
        self.track_playing = ''
        self.duet_pages = {}
        self.notation_variant = None
        self.meter_handoff = None
        self.remeter_storage = None
        self.duet_issue = ''
        self.duet_track_issues = {}
        self.stem_proof, self.stem_ready, self.stem_usable, self.stem_has_grid = '', 0, 0, False
        # Start an empty mapping for stem check.
        self.stem_check = {}
        self.stem_setup_error = ''
        self.duet_full = False
        self.readable_duet_original = None
        self.duet_play = None
        self.duet_audio_cache = None
        self.last_midi = None
        self.trial_audio = None
        self.mix_playing = False
        self.stem_preview = {}
        self.candidate_beat_state = {}
        self.candidate_beat_token = ""
        self.candidate_beat_preview = None
        self.separation_state = {}
        # Connect on separation progress.
        self.separationProgress.connect(self._updateSeparationProgress)
        self.separation_quote = None
        self.separation_provider = None
        # Use qprocess to compute suno check.
        self.suno_check = QProcess(self)
        self.suno_status = ''
        self.prepared_cover = None
        self.cover_balance = ''
        # Connect on ready read standard output.
        self.suno_check.readyReadStandardOutput.connect(self.suno_progress)
        # Connect on finished.
        self.suno_check.finished.connect(self.suno_finished)
        # Connect on error occurred.
        self.suno_check.errorOccurred.connect(self.suno_error)
        self.score = None
        self.full_cache_key = None
        self.full_cache = []
        self.score_playback = False
        self.local_mode = False
        self.review_revision = 0
        self.score_revision = -1
        self.phrase_play_start = None
        self.model = None
        self.player = None
        self.wav = None
        self.peaks = []
        self.audio_duration = 0.
        self.selected = ''
        self.message = '打开一个 .piano 项目，开始核对。'
        self.error = ''
        self.busy = False
        self.task_label = ''
        self.started = 0.
        self.elapsed = 0
        self.playing = False
        self.source = 'midi'
        self._position = 0.
        self.view_start, self.view_end = 0., 12.
        self.pitch_window = None
        self.gesture = None
        self.preview = {}
        self.manual_view = False
        # Use thread pool executor to compute pool.
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.future = None
        self.callback = None
        from .qt_materials import MaterialsBridge
        # Prepare materials for this step.
        self.materials = MaterialsBridge(self)
        # Divide to calculate settings path.
        self.settings_path = ROOT / '.cache' / 'qt-workspace.json'
        try:
            # Normalize reduced to a boolean.
            self.reduced = bool(json.loads(self.settings_path.read_text('utf8')).get('reducedMotion', False))
        except (OSError, ValueError):
            self.reduced = False
        # Use qtimer to compute timer.
        self.timer = QTimer(self)
        # Set interval on timer.
        self.timer.setInterval(40)
        # Connect on timeout.
        self.timer.timeout.connect(self.tick)
        # Start on timer.
        self.timer.start()

    @Slot()
    def _invalidate_state_snapshot(self):
        self._state_snapshot = None

    @Property('QVariantMap', notify=changed)
    def state(self):
        # Handle a missing state snapshot.
        if self._state_snapshot is None:
            # Use build state to compute state snapshot.
            self._state_snapshot = self._build_state()
        return self._state_snapshot

    # Build state.
    def _build_state(self):
        # Choose piece based on self.model.
        piece = self.model.piece if self.model else None
        # Choose selected based on piece.
        selected = next((n for n in piece['notes'] if n['id'] == self.selected), {}) if piece else {}
        # Choose locks based on piece.
        locks = protected_ids(piece) if piece else set()
        # Choose pitches based on piece.
        pitches = [n['pitch'] for n in piece['notes']] if piece else []
        # Take the largest value for low.
        low = max(0, min(pitches or [48])-2)
        # Take the smallest value for high.
        high = min(127, max(pitches or [72])+2)
        # Handle the case where self.pitch_window.
        if self.pitch_window:
            low, high = self.pitch_window
        # Handle the case where self.gesture and 'pitches' in self.gesture.
        if self.gesture and 'pitches' in self.gesture:
            low, high = self.gesture['pitches']
        # Handle the case where self.preview.
        if self.preview:
            selected = self.preview
        # Use score is current to compute current score.
        current_score = self.score_is_current()
        # Choose doc based on piece and self.local_mode.
        doc = self.model.review if piece and self.local_mode else None
        # Choose requirements based on doc.
        requirements = local_notation.review_requirements(piece, doc) if doc else {}
        # Choose score issue based on doc.
        score_issue = local_notation.describe_requirements(requirements) if doc else self.score_issue()
        # Use project order on suno api io to compute cover.
        cover = suno_api_io.project_order(self.model)
        # Choose cover state based on cover.
        cover_state = suno_api_io.order_state(cover) if cover else 'unavailable'
        # Use cover mode to compute mode.
        mode = self._cover_mode(cover, cover_state)
        return dict(projectCover=mode, projectUrl=QUrl.fromLocalFile(str(self.model.source)).toString() if piece else '', projectTitle=display_title(self.model,self.model.source) if piece else '', trackPeaks=self.track_peaks, trackPlaying=self.track_playing if self.playing else '', loaded=bool(piece), title=self.model.source.stem if piece else tr('未打开项目'),
                    trials=self.model.trials if piece else [],
                    duet=(self.model.duet or {}) if piece else {}, duetPages=self.duet_pages, duetMidiParts=self.duetMidiParts(), duetIssue=status_text(self.duet_issue), duetFull=self.duet_full, duetReadable=self.readable_duet_original is not None, duetRows=self.duetRows(), separation=self.separation_state, candidateBeat=self.candidate_beat_state, notationVariant=self.notationState(),
                     stemPreview=self.stem_preview, stemCheck={key:status_text(value) for key,value in self.stem_check.items()}, stemSetupError=status_text(self.stem_setup_error), stemProof=self.stem_proof, stemReady=self.stem_ready, stemUsable=self.stem_usable, stemHasGrid=self.stem_has_grid,
                    mixes=self.model.mixes if piece else [],
                     continuations=self.continuations, continuationStatus=self.continuation_status,
                    coverExcerpt=piece.get('cover_excerpt', {}) if piece else {},
                    coverMelody=bool(piece and piece.get('cover_melody')),
                    keyboardReview=(self.model.keyboard_review or {}) if piece else {},
                    keyboardHasB=bool(piece and piece.get('keyboard_draft') and keyboard_meter.has_b(piece,self.model.binding)),
                    keyboardDraft=piece.get('keyboard_draft', {}) if piece else {},
                    sunoCheckRunning=self.suno_check.state() != QProcess.NotRunning,
                    sunoStatus=status_text(self.suno_status), coverBalance=status_text(self.cover_balance),
                    coverName=cover.name if cover else '',
                    coverOrderState=cover_state,
                    coverReady=bool(cover and cover.result.exists()),
                    adoptedTrial=piece.get('adoption',{}).get('plan',{}).get('candidate_version_id','') if piece else '',
                    trialPlaying=self.trial_audio is not None and self.playing,
                    dirty=self.model.dirty if piece else False, saved=bool(self.model and self.model.saved_path),
                    savePath=str(self.model.saved_path or '') if piece else '',
                    busy=self.busy, elapsed=self.elapsed, task=status_text(self.task_label), message=status_text(self.message),
                    midiFolder=QUrl.fromLocalFile(str(self.last_midi.parent)).toString() if self.last_midi else '',
                    draftVersion=piece['version_id'] if piece else '',
                    fullSections=self.full_sections() if piece and not self.local_mode else [],
                    scoreDraft=bool(current_score and self.score.draft),
                    scoreIssue=status_text(score_issue), scoreCurrent=current_score, phraseRequirements=requirements,
                    phrase=doc or {}, localMode=bool(doc),
                    phraseBounds=local_notation.bounds(doc) if doc else [],
                    phraseNotes=[dict(n, voiceCurrent=local_notation.voice_current(doc,n))
                                 for n in local_notation.notes_in(piece,doc)] if doc else [],
                    phrasePlaying=self.phrase_play_start is not None and self.playing,
                    scoreStale=bool(self.score and not current_score),
                    scoreOffset=self.score.offset if current_score else 0,
                    scorePlaying=self.score_playback and self.playing,
                    scoreAlignment=status_text(self.score.alignment) if current_score else '',
                    scorePages=[QUrl.fromLocalFile(str(p)).toString() for p in self.score.pages] if current_score else [],
                    error=status_text(self.error), playing=self.playing, source=self.source,
                    canUndo=bool(self.model and self.model.history_index > 0),
                    canRedo=bool(self.model and self.model.history_index < len(self.model.history)),
                    duration=piece['duration_seconds'] if piece else 0., count=len(piece['notes']) if piece else 0,
                    selected=selected, selectedName=note_name(selected['pitch']) if selected else '',
                    locked=self.selected in locks, low=low, high=high,
                    viewStart=self.view_start, viewEnd=self.view_end,
                    audioReady=bool(self.wav), peaks=self.peaks, audioDuration=self.audio_duration,
                    reducedMotion=self.reduced, preview=self.preview,
                    interacting=bool(self.gesture), gestureKind=self.gesture['kind'] if self.gesture else '')

    @Property('QVariantList', notify=notesChanged)
    def notes(self):
        # Exit early when not self.model.
        if not self.model:
            return []
        # Use protected ids to compute locks.
        locks = protected_ids(self.model.piece)
        return [dict(n, locked=n['id'] in locks, name=note_name(n['pitch'])) for n in self.model.piece['notes']]

    @Property(QObject, constant=True)
    def materialsController(self):
        return self.materials

    @Property('QStringList', notify=projectOpened)
    def archiveVersions(self):
        return self.model.archive_versions if self.model else []

    @Slot()
    def materialsStop(self):
        # Stop on materials.
        self.materials.stop()

    @Property(float, notify=positionChanged)
    def position(self):
        return self._position

    def fail(self, exc):
        # Normalize error to text.
        self.error = str(exc)
        self.message = '操作未完成；当前项目和草稿已保留。'
        # Notify listeners of changed.
        self.changed.emit()

    def task(self, label, work, callback):
        # Exit early when self.busy.
        if self.busy:
            return
        self.busy = True
        self.error = ''
        self.task_label = label
        # Use monotonic on time to compute started.
        self.started = time.monotonic()
        self.elapsed = 0
        self.callback = callback
        # Use submit on pool to compute future.
        self.future = self.pool.submit(work)
        # Notify listeners of changed.
        self.changed.emit()

    def tick(self):
        # Handle the case where self.future.
        if self.future:
            # Handle the case where self.future.done().
            if self.future.done():
                future, cb = self.future, self.callback
                self.future = self.callback = None
                self.busy = False
                try:
                    # Cb.
                    cb(future.result())
                except Exception as exc:
                    # Fail.
                    self.fail(exc)
                # Notify listeners of changed.
                self.changed.emit()
            else:
                # Normalize elapsed to an integer.
                elapsed = int(time.monotonic() - self.started)
                # Handle the case where elapsed != self.elapsed.
                if elapsed != self.elapsed:
                    self.elapsed = elapsed
                    # Notify listeners of changed.
                    self.changed.emit()
        # Handle the case where self.player and (not self.busy).
        if self.player and not self.busy:
            try:
                # Prepare status for this step.
                status = self.player.status()
                playing = status['mode'] == 'playing'
                # Handle the case where self.trial_audio.
                if self.trial_audio:
                    path, start, end, repeat = self.trial_audio
                    # Handle the case where not playing and repeat.
                    if not playing and repeat:
                        # Play recording on player.
                        self.player.play_recording(path, start, end)
                        playing = True
                    elif not playing:
                        self.trial_audio = None
                # Handle the case where playing and (not self.score_playback) and (not self.mix_playing).
                if playing and not self.score_playback and not self.mix_playing:
                    # Choose offset based on self.source == 'recording'.
                    offset = self.model.binding['start_seconds'] if self.source == 'recording' else 0
                    # Take the largest value for position.
                    self._position = max(0., status['position_ms']/1000 - offset)
                    # Use the available phrase play start.
                    if self.phrase_play_start is not None:
                        # Combine the values for position.
                        self._position = self.phrase_play_start + status['position_ms']/1000
                    if self.phrase_play_start is None and not self.manual_view and not self.gesture and not self.view_start <= self._position <= self.view_end:
                        # Subtract to find span.
                        span = self.view_end-self.view_start
                        # Take the largest value for view start.
                        self.view_start = max(0., min(self.model.piece['duration_seconds']-span, self._position))
                        # Combine the values for view end.
                        self.view_end = self.view_start+span
                        # Notify listeners of changed.
                        self.changed.emit()
                    # Notify listeners of position changed.
                    self.positionChanged.emit()
                # Handle the case where playing and self.track_playing and (self.duet_play is None).
                if playing and self.track_playing and self.duet_play is None:
                    # Choose offset based on self.track_playing == 'original'.
                    offset = self.model.binding['start_seconds'] if self.track_playing == 'original' else 0.
                    # Subtract to find position.
                    self._position = status['position_ms']/1000-offset
                    # Notify listeners of position changed.
                    self.positionChanged.emit()
                # Handle the case where playing and self.duet_play is not None.
                if playing and self.duet_play is not None:
                    # Combine the values for position.
                    self._position = self.duet_play + status['position_ms']/1000
                    # Notify listeners of position changed.
                    self.positionChanged.emit()
                # Handle the case where playing != self.playing.
                if playing != self.playing:
                    self.playing = playing
                    # Handle the case where no playing.
                    if not playing:
                        self.phrase_play_start = None
                    # Choose message based on self.phrase_play_start is not None.
                    self.message = '局部试听 · 原录音与拍点' if self.phrase_play_start is not None else '正在试听原录音' if playing and self.source == 'recording' else '正在试听钢琴 MIDI' if playing else '播放已停止'
                    # Handle the case where self.score_playback.
                    if self.score_playback:
                        # Choose message based on playing.
                        self.message = '正在试听当前谱面' if playing else '谱面试听已结束'
                        # Handle the case where no playing.
                        if not playing:
                            # Stop on player.
                            self.player.stop()
                            self.score_playback = False
                    # Notify listeners of changed.
                    self.changed.emit()
            except Exception as exc:
                # Stop.
                self.stop()
                # Fail.
                self.fail(exc)

    # Open project.
    @Slot(str)
    def openProject(self, url):
        # Open relocated.
        self.openRelocated(url, '')

    # Open relocated.
    @Slot(str, str)
    def openRelocated(self, url, old_path):
        # Exit early when self.busy.
        if self.busy:
            return
        # Cancel gesture.
        self.cancelGesture()
        # Stop.
        self.stop()
        # Choose path based on url.startswith('file:').
        path = QUrl(url).toLocalFile() if url.startswith('file:') else url
        def loaded(model):
            try:
                # Remember on library.
                self.library.remember(model, model.source, old_path)
            except OSError:
                # Close on model.
                model.close()
                raise
            previous = self.model
            self.last_midi = None
            # Clear score.
            self.clear_score()
            self.model = model
            self.prepared_cover = None
            self.stem_proof, self.stem_ready, self.stem_usable, self.stem_has_grid = '', 0, 0, False
            # Assemble the tuple for stem check, stem setup error.
            self.stem_check, self.stem_setup_error = {}, ''
            self.duet_pages = {}
            self.readable_duet_original = None
            self.duet_issue = ''
            self.duet_track_issues = {}
            self.duet_audio_cache = None
            # Use the available remeter storage.
            if self.remeter_storage is not None:
                try: self.remeter_storage.cleanup()
                except OSError: pass
                self.remeter_storage = None
            # Use the available meter handoff.
            if self.meter_handoff is not None:
                target, ident, meter, storage, prepared, pages, issues, full = self.meter_handoff
                self.meter_handoff = None
                if (model.source.resolve()==target.resolve() and (model.duet or {}).get('candidate')==ident
                        and model.duet.get('meter')==meter):
                    self.remeter_storage = storage
                    self.duet_folder, self.duet_full = prepared, full
                    self.duet_pages, self.duet_track_issues = pages, issues
                    # Use score signature to compute duet signature.
                    self.duet_signature = self.scoreSignature()
                else:
                    # Cleanup on storage.
                    storage.cleanup()
            self.local_mode = bool(model.review) and not model.full_review
            self.review_revision = 0
            self.selected = ''
            self.pitch_window = None
            self.manual_view = False
            self.wav, self.peaks, self.audio_duration = None, [], 0.
            self.view_start, self.view_end = 0., max(.1, min(12., model.piece['duration_seconds']))
            self._position = 0.
            # Notify listeners of position changed.
            self.positionChanged.emit()
            # Notify listeners of notes changed.
            self.notesChanged.emit()
            self.message = '已打开 · 原工程只读，修改请另存'
            self.track_peaks = {}
            # Read continuations.
            self.readContinuations()
            # Refresh library.
            self.refreshLibrary()
            self.separation_state = {}
            self.separation_quote = None
            self.stem_preview = {}
            from .suno_stems import attach_legacy_ids
            # Attach legacy ids.
            attach_legacy_ids(model)
            # Notify listeners of project opened.
            self.projectOpened.emit()
            # Handle the case where previous.
            if previous:
                # Close on previous.
                previous.close()
            # Task.
            self.task('读取录音波形', lambda: self.prepareWaves(model), self.audioLoaded)
        # Task.
        self.task('打开项目', lambda: WorkspaceModel(path), loaded)

    # Prepare waves.
    @staticmethod
    def prepareWaves(model):
        import numpy as np
        import soundfile as sf
        # Use audio preview to compute preview.
        preview = audio_preview(model)
        peaks = {}
        # Process row from model.mixes.
        for row in model.mixes:
            try:
                # Keep sound file on sf scoped to this block.
                with sf.SoundFile(row['path']) as stream:
                    # Take the largest value for size.
                    size = max(1, math.ceil(len(stream)/768))
                    # Collect the selected entries as peaks[row['id']].
                    peaks[row['id']] = [float(np.max(np.abs(block))) for block in
                                        stream.blocks(blocksize=size, dtype='float32') if block.size]
            except (RuntimeError, OSError, ValueError):
                # A damaged candidate must not discard the original or other waveforms.
                peaks[row['id']] = []
        doc = model.duet or {}
        # Handle the case where doc and doc.get('schema') != 'candidate-stems-v1'.
        if doc and doc.get('schema') != 'candidate-stems-v1':
            # Process role from ('piano', 'violin').
            for role in ('piano','violin'):
                try:
                    # Keep sound file on sf scoped to this block.
                    with sf.SoundFile(doc['tracks'][role]['path']) as stream:
                        a, b = (round(t * stream.samplerate) for t in (doc['beats'][0],doc['beats'][-1]))
                        # Seek on stream.
                        stream.seek(a)
                        # Use read on stream to compute data.
                        data = stream.read(b-a, dtype='float32', always_2d=True)
                        # Collect the selected entries as peaks[role].
                        peaks[role] = [float(np.max(np.abs(block))) for block in np.array_split(data, min(768,len(data)))]
                except (RuntimeError, OSError, ValueError):
                    peaks[role] = []
            # Handle the case where peaks['piano'] and peaks['violin'].
            if peaks['piano'] and peaks['violin']:
                # A file can go away between the per-stem reads and this combined read.
                from .duet_review import read_audio
                left, right = doc['beats'][0], doc['beats'][-1]
                try:
                    # Total the values for mix.
                    mix = sum(read_audio(doc['tracks'][role], left, right)[0] for role in ('piano','violin'))
                    # Choose peaks['ensemble'] based on mix.size.
                    peaks['ensemble'] = [float(np.max(np.abs(b)))
                                         for b in np.array_split(mix, min(len(mix), 768))] if mix.size else []
                except (RuntimeError, OSError, ValueError):
                    peaks['ensemble'] = []
        return preview, peaks

    def audioLoaded(self, result):
        result, self.track_peaks = result
        self.wav, self.peaks, self.audio_duration = result
        self.message = '就绪 · 原工程只读'
        # Handle the case where self.model.piece.get('keyboard_draft').
        if self.model.piece.get('keyboard_draft'):
            if not self.model.keyboard_review or self.model.keyboard_review['bars']:
                # Generate full draft.
                self.generateFullDraft()

    # Select note.
    @Slot(str)
    def selectNote(self, ident):
        # Handle the case where not self.busy and (not self.gesture).
        if not self.busy and not self.gesture:
            self.selected = ident
            # Notify listeners of changed.
            self.changed.emit()

    @Slot(int)
    def adjacentNote(self, direction):
        if not self.model or not self.model.piece['notes'] or self.busy or self.gesture:
            return
        # Collect the selected entries as ids.
        ids = [n['id'] for n in self.model.piece['notes']]
        # Choose index based on self.selected in ids.
        index = ids.index(self.selected) if self.selected in ids else (-1 if direction > 0 else len(ids))
        # Select note.
        self.selectNote(ids[max(0, min(len(ids)-1, index+direction))])
        note = self.state['selected']
        # Handle the case where not self.view_start <= note['start'] <= self.view_end.
        if not self.view_start <= note['start'] <= self.view_end:
            # Take the largest value for view start.
            self.view_start = max(0., note['start']-1)
            # Take the smallest value for view end.
            self.view_end = min(self.model.piece['duration_seconds'], self.view_start+12)
            # Notify listeners of changed.
            self.changed.emit()

    @Slot(str, str, str, str)
    def editSelected(self, pitch, start, end, velocity):
        # Exit early when not self.model or not self.selected or self.busy or self.gesture.
        if not self.model or not self.selected or self.busy or self.gesture:
            return
        try:
            # Read note from self.state['selected'].
            note = self.state['selected']
            # Snapshot values as a dict.
            values = dict(pitch=int(pitch), start=float(start), end=float(end), velocity=int(velocity))
            # Formatting is display-only: applying a pitch edit must not quantize time.
            for key, entered in [('start', start), ('end', end)]:
                # Handle the case where entered == format(note[key], '.4f').
                if entered == format(note[key], '.4f'):
                    values[key] = note[key]
            # Index the selected entries as changes.
            changes = {k:v for k,v in values.items() if note[k] != v}
            # Exit early when no changes.
            if not changes:
                return
            if values['end']-values['start'] < min(.01, note['end']-note['start'])-1e-12:
                raise ValueError('时值不得短于 10 毫秒（更短原音允许保留原时值）')
            # Stop.
            self.stop()
            # Edit on model.
            self.model.edit(self.selected, changes)
            self.error = ''
            self.message = '音符已修改 · 尚未另存'
            # Notify listeners of notes changed.
            self.notesChanged.emit()
            # Notify listeners of changed.
            self.changed.emit()
        except Exception as exc:
            # Fail.
            self.fail(exc)

    @Slot(int)
    def transpose(self, semitones):
        n = self.state['selected']
        # Handle the case where n.
        if n:
            # Edit selected.
            self.editSelected(str(n['pitch']+semitones), str(n['start']), str(n['end']), str(n['velocity']))

    @Slot()
    def undo(self):
        # History.
        self.history(False)

    @Slot()
    def redo(self):
        # History.
        self.history(True)

    def history(self, redo):
        # Handle the case where self.model and (not self.busy).
        if self.model and not self.busy:
            # Handle the case where self.gesture.
            if self.gesture:
                # Cancel gesture.
                self.cancelGesture()
                return
            # Stop.
            self.stop()
            # Choose review changed based on redo.
            review_changed = self.model.redo() if redo else self.model.undo()
            # Handle the case where review_changed.
            if review_changed:
                self.review_revision += 1
            self.error = ''
            # Choose message based on redo.
            self.message = '已重做' if redo else '已撤销'
            # Notify listeners of notes changed.
            self.notesChanged.emit()
            # Notify listeners of changed.
            self.changed.emit()

    @Slot(result=QUrl)
    def suggestedMidi(self):
        # Exit early when not self.model.
        if not self.model:
            return QUrl()
        source = self.model.saved_path or self.model.source
        # Combine the values for stem.
        stem = source.stem + '-演奏'
        # Use with name on source to compute target.
        target = source.with_name(stem + '.mid')
        sequence = 2
        # Keep processing while target.exists().
        while target.exists():
            # Use with name on source to compute target.
            target = source.with_name(f'{stem}-{sequence}.mid')
            sequence += 1
        return QUrl.fromLocalFile(str(target))

    # Export midi.
    @Slot(str)
    def exportMidi(self, url):
        # Exit early when not self.model or self.busy or (not url).
        if not self.model or self.busy or not url:
            return
        # Handle the case where self.gesture.
        if self.gesture:
            # Fail.
            self.fail('请先松开鼠标提交拖动，或按 Esc 取消。')
            return
        # Choose path based on url.startswith('file:').
        path = QUrl(url).toLocalFile() if url.startswith('file:') else url
        self.last_midi = None
        # Task.
        self.task('导出 MIDI', lambda: self.model.export_midi(path), self.midiExported)

    def midiExported(self, path):
        self.last_midi = path
        # Combine the values for message.
        self.message = 'MIDI 已导出 · ' + path.name

    # Clear score.
    def clear_score(self):
        # Handle the case where self.score.
        if self.score:
            # Cleanup on folder.
            self.score.folder.cleanup()
            self.score = None

    # Score is current.
    def score_is_current(self):
        return bool(self.model and self.score and self.score_revision == self.review_revision
                    and self.score.version == self.model.piece['version_id'])

    def full_sections(self):
        m = self.model
        key = (m.piece, m.review, m.full_review)
        if self.full_cache_key is None or any(a is not b for a,b in zip(key,self.full_cache_key)):
            # Use build on full score review to compute full cache.
            self.full_cache = full_score_review.build(*key)
            self.full_cache_key = key
        return self.full_cache

    # Score issue.
    def score_issue(self):
        # Exit early when self.model and self.local_mode.
        if self.model and self.local_mode:
            return local_notation.issue(self.model.piece, self.model.review)
        # Exit early when self.model and self.model.piece['notes'].
        if self.model and self.model.piece['notes']:
            return full_score_review.requirement(self.full_sections())
        return score_requirement(self.model.piece if self.model else None)

    @Slot(bool)
    def usePhrase(self, active):
        if not self.model or self.busy or self.gesture or active == self.local_mode:
            return
        # Handle the case where active and (not self.model.review).
        if active and not self.model.review:
            end = self.model.piece['duration_seconds']
            # Handle the case where end <= 0.
            if end <= 0:
                # Fail.
                self.fail('当前工程没有可选乐句。')
                return
            # Use begin review on local notation to compute review.
            self.model.review = local_notation.begin_review(self.model.piece)
        self.local_mode = active
        # Handle the case where self.score_playback.
        if self.score_playback:
            # Stop.
            self.stop()
        self.review_revision += 1
        # Notify listeners of changed.
        self.changed.emit()

    @Slot(str, str)
    def editPhrase(self, action, argument):
        if not self.model or not self.local_mode or self.busy or self.gesture:
            return
        # Use edit phrase inline to compute error.
        error = self.editPhraseInline(action, argument)
        # Handle the case where error.
        if error:
            # Fail.
            self.fail(error)

    @Slot(str, str, result=str)
    def editPhraseInline(self, action, argument):
        if not self.model or not self.local_mode or self.busy or self.gesture:
            return '请先结束当前操作，再核对本段。'
        try:
            # Use update on local notation to compute revised.
            revised = local_notation.update(self.model.piece, self.model.review, action, json.loads(argument))
            # Handle the case where revised == self.model.review.
            if revised == self.model.review:
                # Handle the case where action == 'adopt_v3'.
                if action == 'adopt_v3':
                    self.error = ''
                    self.message = '已核对 V3，23 音均已指定为旋律。'
                    # Notify listeners of changed.
                    self.changed.emit()
                return ''
            # Edit review on model.
            self.model.edit_review(revised)
            # Handle the case where self.score_playback.
            if self.score_playback:
                # Stop.
                self.stop()
            self.review_revision += 1
            self.error = ''
            # Choose message based on action == 'confirm'.
            self.message = '局部谱面已确认，可生成五线谱' if action == 'confirm' else '局部记录已更新 · 另存项目可保留'
            # Handle the case where action == 'adopt_v3'.
            if action == 'adopt_v3':
                self.message = '已采用 V3 旋律（23 音）· 可撤销'
            # Notify listeners of changed.
            self.changed.emit()
        except (OSError, ValueError, KeyError, IndexError, TypeError) as exc:
            return status_text(str(exc))
        return ''

    @Slot(bool)
    def auditionPhrase(self, original):
        if not self.model or not self.local_mode or self.busy or self.gesture or not self.wav:
            return
        # Stop.
        self.stop()
        # Use deepcopy to compute doc.
        doc = deepcopy(self.model.review)
        start = local_notation.bounds(doc)[0]
        # Handle the case where original and (not doc.get('original_beats')).
        if original and not doc.get('original_beats'):
            # Fail.
            self.fail('当前工程没有原 B 拍点。')
            return
        # Divide to calculate path.
        path = Path(self.model.temp.name) / 'phrase-click.wav'
        # Start clip.
        def start_clip(duration):
            # Handle a missing player.
            if self.player is None:
                # Use windows player to compute player.
                self.player = WindowsPlayer()
            # Play recording on player.
            self.player.play_recording(path, 0., duration)
            self.phrase_play_start = start
        # Task.
        self.task('准备局部录音与拍点', lambda: local_notation.click_audio(
            self.wav, self.model.binding, doc, path, original), start_clip)

    @Slot(int, result=bool)
    def beginBeatDrag(self, index):
        if (self.busy or self.gesture or not self.local_mode or not self.model
                or not 0 <= index < len(self.model.review['beats'])):
            return False
        # Snapshot gesture as a dict.
        self.gesture = dict(kind='beat', index=index)
        # Notify listeners of changed.
        self.changed.emit()
        return True

    @Slot(float)
    def finishBeatDrag(self, seconds):
        # Exit early when not self.gesture or self.gesture['kind'] != 'beat'.
        if not self.gesture or self.gesture['kind'] != 'beat':
            return
        index = self.gesture['index']
        self.gesture = None
        # Handle the case where seconds != self.model.review['beats'][index].
        if seconds != self.model.review['beats'][index]:
            # Edit phrase.
            self.editPhrase('move', json.dumps([index,seconds]))
        # Notify listeners of changed.
        self.changed.emit()

    @Slot(int,str,str,result=str)
    def editFullReview(self,index,action,text):
        # Exit early when self.busy or self.gesture or self.local_mode or (not self.model).
        if self.busy or self.gesture or self.local_mode or not self.model:
            return tr('请等待当前操作结束。')
        try:
            # Handle the case where action == 'notes'.
            if action == 'notes':
                # Only the editable hand column is localized; IDs, voices and comments
                # may contain user text. The notation model keeps its native input.
                import re
                # Use sub on re to compute text.
                text = re.sub(r'^(\s*\S+\s+)(Left|Right)(?=\s)', lambda m:
                              m[1] + {'Left':'左','Right':'右'}[m[2]], text, flags=re.MULTILINE)
            # Use update on full score review to compute revised.
            revised = full_score_review.update(self.model.piece,self.model.full_review,
                                               self.full_sections(),index,action,text)
            # Handle the case where revised != self.model.full_review.
            if revised != self.model.full_review:
                # Stop.
                self.stop()
                # Edit full review on model.
                self.model.edit_full_review(revised)
                self.review_revision += 1
                self.message = '全曲听审记录已更新 · 可撤销或另存工程'
                # Notify listeners of changed.
                self.changed.emit()
            return ''
        except (ValueError, KeyError, TypeError) as exc:
            return status_text(str(exc))

    @Slot(int,bool,str)
    def auditionFullSection(self,index,clicks,text):
        if self.busy or self.gesture or self.local_mode or not self.model or not self.wav:
            return
        # Use full sections to compute sections.
        sections = self.full_sections()
        # Exit early when not 0 <= index < len(sections).
        if not 0 <= index < len(sections):
            return
        section = sections[index]
        start,end = section['start'],section['end']
        # Stop.
        self.stop()
        # Prepare.
        def prepare():
            # Handle the case where clicks and section['nativeGrid'].
            if clicks and section['nativeGrid']:
                from .time_grid import TimeGrid
                # Use time grid to compute clock.
                clock = TimeGrid(self.model.piece['time_grid'])
                points = []
                # Process each bar.
                for bar in range(0 if clock.grid['pickup_quarters'] else 1, 100000):
                    # Use position to seconds on clock to compute t.
                    t = clock.position_to_seconds(bar,1)
                    # Handle the case where t >= end.
                    if t >= end:
                        break
                    # Use next to compute meter.
                    meter = next(m for m in reversed(clock.meters) if m['bar'] <= max(1,bar))
                    # Process i from range(meter['numerator']).
                    for i in range(meter['numerator']):
                        try:
                            # Use position to seconds on clock to compute beat.
                            beat = clock.position_to_seconds(bar,i+1)
                        except ValueError:
                            break
                        # Handle the case where start <= beat < end.
                        if start <= beat < end:
                            # Collect beat, bar and (not i) in points.
                            points.append((beat,bar and not i))
            else:
                # Choose points based on clicks.
                points = full_score_review.parse_beats(text,start,end) if clicks else []
            # Snapshot doc as a dict.
            doc = dict(beats=[t for t,m in points],bars=[],accents=[t for t,m in points if m],
                       range_seconds=[start,end],start=0,end=len(points)-1)
            # Divide to calculate path.
            path = Path(self.model.temp.name)/'full-section.wav'
            # Use click audio on local notation to compute duration.
            duration = local_notation.click_audio(self.wav,self.model.binding,doc,path)
            return path,duration
        # Play.
        def play(result):
            self.player = self.player or WindowsPlayer()
            # Play recording on player.
            self.player.play_recording(result[0],0.,result[1])
            self.phrase_play_start = start
        # Task.
        self.task('准备分段试听',prepare,play)

    # Generate full draft.
    @Slot()
    def generateFullDraft(self):
        # Exit early when self.busy or self.gesture or self.local_mode or (not self.model).
        if self.busy or self.gesture or self.local_mode or not self.model:
            return
        # Stop.
        self.stop()
        # Handle the case where self.model.piece.get('keyboard_draft').
        if self.model.piece.get('keyboard_draft'):
            from .keyboard_score import render
            from .duet_notation import keyboard_eligible
            model = self.model
            piece, review = model.piece, model.keyboard_review
            def engrave():
                # Exit early when review.
                if review:
                    return render(keyboard_meter.excerpt(piece, review), model.temp.name)
                return render(piece, model.temp.name, prefer_duet=keyboard_eligible(piece))
            # Task.
            self.task('排版键盘双谱表草稿', engrave, self.scoreGenerated)
            return
        # Handle the case where self.model.piece.get('cover_melody').
        if self.model.piece.get('cover_melody'):
            from .cover_melody import render
            # Task.
            self.task('排版改编旋律草稿',lambda: render(self.model.piece,self.model.temp.name),self.scoreGenerated)
            return
        piece, sections = self.model.piece,self.full_sections()
        # Task.
        self.task('排版全曲草稿',lambda: generate_full_score(piece,sections,self.model.temp.name,True, prefer_duet=not (self.model.review or self.model.full_review)),self.scoreGenerated)

    # Export draft xml.
    @Slot(str)
    def exportDraftXml(self,url):
        if self.busy or self.gesture or not self.score_is_current() or not self.score.draft:
            # Fail.
            self.fail('请先生成当前版本的全曲草稿。')
            return
        # Choose path based on url.startswith('file:').
        path = QUrl(url).toLocalFile() if url.startswith('file:') else url
        # Choose label based on self.model.piece.get('cover_melody').
        label = '片段旋律草稿' if self.model.piece.get('cover_melody') else '全曲草稿'
        # Handle the case where self.model.keyboard_review.
        if self.model.keyboard_review:
            label = '局部钢琴谱'
        # Task.
        self.task('导出'+label,lambda: self.score.export(path,allow_draft=True),
                  lambda p: setattr(self,'message','已导出'+label+' · '+str(p)))

    # Generate score.
    @Slot()
    def generateScore(self):
        # Exit early when self.busy or self.gesture or (not self.model).
        if self.busy or self.gesture or not self.model:
            return
        if (self.model.piece.get('cover_melody') or self.model.piece.get('keyboard_draft')) and not self.local_mode:
            # Generate full draft.
            self.generateFullDraft()
            return
        draft = self.model.piece
        # Use score issue to compute issue.
        issue = self.score_issue()
        # Handle the case where issue.
        if issue:
            # Fail.
            self.fail(issue)
            return
        # Stop.
        self.stop()
        # Handle the case where self.score_is_current() and (not self.score.draft).
        if self.score_is_current() and not self.score.draft:
            current = self.score
            # Task.
            self.task('生成五线谱', lambda: current.shifted(current.offset), self.scoreGenerated)
            return
        # Handle the case where not self.local_mode and self.model.full_review.
        if not self.local_mode and self.model.full_review:
            # Use full sections to compute sections.
            sections = self.full_sections()
            # Task.
            self.task('排版全曲钢琴谱',lambda: generate_full_score(draft,sections,self.model.temp.name,False),self.scoreGenerated)
            return
        # Choose review based on self.local_mode.
        review = deepcopy(self.model.review) if self.local_mode else None
        # Task.
        self.task('生成五线谱', lambda: generate_score(draft, self.model.temp.name, review), self.scoreGenerated)

    # Score generated.
    def scoreGenerated(self, score):
        # Clear score.
        self.clear_score()
        self.score = score
        self.score_revision = self.review_revision
        # Handle the case where score.draft and (not score.pages).
        if score.draft and not score.pages:
            # Use tr to compute message.
            self.message = tr('草稿已生成，预览暂不可用。可导出 MusicXML。')
            return
        self.message = f'五线谱已生成 · {len(score.pages)} 页'

    # Set score offset.
    @Slot(int)
    def setScoreOffset(self, offset):
        if self.busy or self.gesture or not self.score_is_current() or self.score.offset == offset:
            return
        # Stop.
        self.stop()
        # Task.
        self.task('移调排版', lambda: self.score.shifted(offset), self.scoreGenerated)

    @Slot()
    def auditionScore(self):
        # Exit early when self.busy or self.gesture or (not self.score_is_current()).
        if self.busy or self.gesture or not self.score_is_current():
            return
        was_playing = self.score_playback
        # Stop.
        self.stop()
        # Exit early when was_playing.
        if was_playing:
            return
        # Start.
        def start(result):
            path, duration = result
            # Handle a missing player.
            if self.player is None:
                # Use windows player to compute player.
                self.player = WindowsPlayer()
            # Play recording on player.
            self.player.play_recording(path, 0., duration)
            self.score_playback = True
        # Task.
        self.task('准备谱面试听', self.score.audition, start)

    @Slot(result=QUrl)
    def suggestedMusicXml(self):
        # Exit early when not self.model.
        if not self.model:
            return QUrl()
        source = self.model.saved_path or self.model.source
        # Choose suffix based on self.local_mode.
        suffix = '-局部单谱表' if self.local_mode else '-钢琴谱'
        # Handle the case where self.score_is_current() and self.score.draft.
        if self.score_is_current() and self.score.draft:
            suffix = '-全曲草稿'
        # Handle the case where self.score_is_current() and self.score.offset.
        if self.score_is_current() and self.score.offset:
            suffix += f'{self.score.offset:+d}半音'
        return QUrl.fromLocalFile(str(source.with_name(source.stem + suffix + '.musicxml')))

    # Export music xml.
    @Slot(str)
    def exportMusicXml(self, url):
        # Exit early when self.busy or not self.model or (not url).
        if self.busy or not self.model or not url:
            return
        # Handle the case where self.gesture.
        if self.gesture:
            # Fail.
            self.fail('请先松开鼠标提交拖动，或按 Esc 取消。')
            return
        # Handle the case where not self.score_is_current().
        if not self.score_is_current():
            # Fail.
            self.fail('请先为当前草稿生成五线谱。' + self.score_issue())
            return
        # Choose path based on url.startswith('file:').
        path = QUrl(url).toLocalFile() if url.startswith('file:') else url
        def exported(destination):
            # Combine the values for message.
            self.message = 'MusicXML 已导出 · ' + str(destination)
        # Task.
        self.task('导出 MusicXML', lambda: self.score.export(path), exported)

    # Save as.
    @Slot(str)
    def saveAs(self, url):
        # Handle the case where self.model and (not self.busy) and (not self.gesture).
        if self.model and not self.busy and not self.gesture:
            # Stop.
            self.stop()
            # Choose path based on url.startswith('file:').
            path = QUrl(url).toLocalFile() if url.startswith('file:') else url
            # Task.
            self.task('校验并另存项目', lambda: self.model.save_as(path), self.saved)

    def saved(self, path):
        # Combine the values for message.
        self.message = '另存成功：' + str(path)
        try:
            # Remember on library.
            self.library.remember(self.model, path)
            # Refresh library.
            self.refreshLibrary()
        except OSError as exc:
            # Combine the values for error.
            self.error = '工程已另存，最近项目记录更新失败。' + str(exc)

    # Set source.
    @Slot(str)
    def setSource(self, source):
        if source in ('midi', 'recording') and not self.busy and not self.gesture:
            # Stop.
            self.stop()
            self.source = source
            # Notify listeners of changed.
            self.changed.emit()

    # Play.
    @Slot()
    def play(self):
        # Exit early when not self.model or self.busy or self.gesture.
        if not self.model or self.busy or self.gesture:
            return
        # Handle the case where self.playing.
        if self.playing:
            # Stop.
            self.stop()
            return
        # Stop on materials.
        self.materials.stop()
        # Use deepcopy to compute piece.
        piece = deepcopy(self.model.piece)
        source = self.source
        # Prepare.
        def prepare():
            # Handle the case where source == 'midi'.
            if source == 'midi':
                # Reject this input when not piece['notes'].
                if not piece['notes']:
                    raise ValueError('项目没有音符，无法试听 MIDI')
                # Divide to calculate path.
                path = Path(self.model.temp.name) / 'audition.mid'
                # Write audition midi.
                write_audition_midi(piece, 0, piece['duration_seconds'], path)
                return path
            # Reject this input when not self.wav.
            if not self.wav:
                raise ValueError('原录音尚未解码，暂不可播放')
            return self.wav
        # Start.
        def start(path):
            # MCI aliases are thread-local. Open, poll and close on the GUI thread;
            # MIDI serialization and audio decoding stay on the worker.
            if self.player is None:
                # Use windows player to compute player.
                self.player = WindowsPlayer()
            # Handle the case where source == 'recording'.
            if source == 'recording':
                binding = self.model.binding
                # Play recording on player.
                self.player.play_recording(path, binding['start_seconds'], binding['end_seconds'])
            else:
                from .midi_output import MidiSequence
                # Stop on player.
                self.player.stop()
                # Use midi sequence to compute midi sequence.
                self.player.midi_sequence = MidiSequence(path, self.player.device_id)
        # Task.
        self.task('准备试听', prepare, start)

    # Stop.
    @Slot()
    def stop(self):
        # Stop playback.
        self._stop_playback(notify=True)

    # Stop playback.
    def _stop_playback(self, notify):
        # Exit early when self.busy.
        if self.busy:
            return
        self.track_playing = ''
        self.duet_play = None
        # Stop on materials.
        self.materials.stop()
        self.trial_audio = None
        self.mix_playing = False
        # Handle the case where self.player.
        if self.player:
            try:
                # Stop on player.
                self.player.stop()
            except Exception as exc:
                # Fail.
                self.fail(exc)
        self.playing = False
        self.phrase_play_start = None
        self.score_playback = False
        self.message = '播放已停止'
        # Handle the case where notify.
        if notify:
            # Notify listeners of changed.
            self.changed.emit()

    def coverMode(self):
        # Action gates obtain a fresh result independent of presentation snapshots.
        if not self.model:
            return dict(state='no-project', key=False, audio=False)
        # Use project order on suno api io to compute legacy.
        legacy = suno_api_io.project_order(self.model)
        return self._cover_mode(legacy, suno_api_io.order_state(legacy) if legacy else None)

    def _cover_mode(self, legacy, legacy_state):
        model=self.model
        # Exit early when no model.
        if not model:
            return dict(state='no-project', key=False, audio=False)
        # Choose order, spec based on legacy.
        order, spec = (legacy_state, legacy) if legacy else project_cover.current(model)
        try:
            # Use is file to compute key.
            key=suno_api_io.key_path().is_file()
        except (OSError, KeyError):
            key=False
        # Normalize whole to a boolean.
        whole=bool(self.wav and abs(float(model.binding['start_seconds'])) <= .025 and
                   abs(float(model.binding['end_seconds'])-self.audio_duration) <= .05)
        # Handle the case where not legacy and order == 'new' and self.wav and (not whole).
        if not legacy and order=='new' and self.wav and not whole:
            order='excerpt'
        if order=='new' and whole and self.audio_duration < project_cover.MIN_INPUT_SECONDS:
            order='too-short'
        return dict(state=order, key=key, audio=whole,
                    result=bool(spec and spec.result.is_file()),
                    supportReference=suno_api_io.support_reference(spec) if order=='unknown' and spec else '',
                    legacy=bool(legacy), name=legacy.name if legacy else display_title(model,model.source),
                    recordingName=getattr(model,'recording_name',''),
                    loadedResult=bool(spec and model.source==spec.result.resolve()))

    # Prepare project cover.
    @Slot(str,result='QVariantMap')
    def prepareProjectCover(self,prompt):
        self.prepared_cover=None
        # Exit early when not self.model or self.busy or self.gesture or self.model.dirty.
        if not self.model or self.busy or self.gesture or self.model.dirty:
            return {}
        # Use cover mode to compute mode.
        mode=self.coverMode()
        if mode['state']!='new' or not mode['audio'] or not mode['key'] or mode['legacy']:
            return {}
        try:
            # Use capture on project cover to compute snap.
            snap=project_cover.capture(self.model,mode['name'],prompt,self.audio_duration)
        except (OSError, ValueError, KeyError) as exc:
            # Fail.
            self.fail(exc)
            return {}
        token=uuid4().hex
        self.prepared_cover=(token,self.model,snap)
        return dict(token=token,name=mode['recordingName'] or snap['title'],format=snap['audio'].suffix.upper()[1:],
                    seconds=f"{snap['duration']:.2f}", size=f"{snap['size']/1024/1024:.2f}", prompt=snap['prompt'])

    # Copy cover support reference.
    @Slot()
    def copyCoverSupportReference(self):
        # Look up 'supportReference' on self.coverMode() for reference.
        reference = self.coverMode().get('supportReference')
        # Handle the case where reference.
        if reference:
            # Set text.
            QGuiApplication.clipboard().setText(reference)

    @Slot(str)
    def cancelProjectCover(self,token):
        # Handle the case where self.prepared_cover and self.prepared_cover[0] == token.
        if self.prepared_cover and self.prepared_cover[0]==token:
            self.prepared_cover=None

    @Slot(str)
    def approveProjectCover(self,token):
        prepared=self.prepared_cover
        # Exit early when not prepared or prepared[0] != token.
        if not prepared or prepared[0]!=token:
            return
        self.prepared_cover=None
        _,model,snap=prepared
        if self.model is not model or model.dirty or self.busy or self.gesture or self.coverMode()['state']!='new':
            # Fail.
            self.fail('当前项目已改变，请重新确认扩写。')
            return
        # Stop.
        self.stop()
        # Task.
        self.task('扩写',lambda:project_cover.execute(snap), self.coverComplete)

    def coverComplete(self,path):
        # Handle the case where Path(path).is_file().
        if Path(path).is_file():
            self.message='扩写候选已取回，尚未采用。'
        else:
            self.message='待取回扩写候选'

    @Slot()
    def recoverProjectCover(self):
        model=self.model
        # Exit early when not model or self.busy or self.gesture or model.dirty.
        if not model or self.busy or self.gesture or model.dirty:
            return
        # Use project order on suno api io to compute legacy.
        legacy=suno_api_io.project_order(model)
        # Handle the case where legacy.
        if legacy:
            # Handle the case where suno_api_io.order_state(legacy) == 'accepted'.
            if suno_api_io.order_state(legacy)=='accepted':
                # Run local cover.
                self.runLocalCover(False)
            return
        # Use current on project cover to compute state, spec.
        state,spec=project_cover.current(model)
        # Use cover mode to compute mode.
        mode=self.coverMode()
        if state!='accepted' or mode['loadedResult'] or not (mode['result'] or mode['key']):
            return
        # Stop.
        self.stop()
        # Task.
        self.task('取回已受理扩写',lambda:project_cover.recover(spec),lambda path:self.openProject(str(path)))

    # Check cover balance.
    @Slot()
    def checkCoverBalance(self):
        from .suno_api_io import account_balance
        # Exit early when self.busy.
        if self.busy:
            return
        self.cover_balance = ''
        def display(amounts):
            available, consumed = amounts
            # Format cover balance using the current values.
            self.cover_balance = f'可用余额 {available} 元 · 账户今日已消费 {consumed} 元'
        # Task.
        self.task('查询第三方测试账户余额', account_balance, display)

    # Run local cover.
    @Slot(bool)
    def runLocalCover(self, approve_new=False):
        # Exit early when self.busy or self.gesture or (self.model and self.model.dirty).
        if self.busy or self.gesture or (self.model and self.model.dirty):
            return
        # Stop.
        self.stop()
        # Use project order on suno api io to compute cover.
        cover = suno_api_io.project_order(self.model)
        # Exit early when no cover.
        if not cover:
            return
        # Task.
        self.task(cover.name + ' 标准 Cover · 查询并取回候选',
                  lambda: suno_api_io.run_cover(approve_new=approve_new, order_spec=cover),
                  lambda path: self.openProject(str(path)))

    # Preview cover input.
    @Slot()
    def previewCoverInput(self):
        from .suno_api_io import test_audio
        import wave
        # Exit early when self.busy.
        if self.busy:
            return
        try:
            # Use project order on suno api io to compute cover.
            cover = suno_api_io.project_order(self.model)
            # Exit early when no cover.
            if not cover:
                return
            # Handle the case where self.model.
            if self.model:
                path, duration = self.wav, self.audio_duration
                # Reject this input when no path.
                if not path:
                    raise ValueError('录音尚未就绪。')
            else:
                # Use test audio to compute path.
                path = test_audio()
                # Keep open on wave scoped to this block.
                with wave.open(str(path), 'rb') as clip:
                    # Divide to calculate duration.
                    duration = clip.getnframes() / clip.getframerate()
            # Stop.
            self.stop()
            # Handle a missing player.
            if self.player is None:
                # Use windows player to compute player.
                self.player = WindowsPlayer()
            # Play recording on player.
            self.player.play_recording(path, 0., duration)
            # Assemble the tuple for trial audio.
            self.trial_audio = (path, 0., duration, False)
            self.mix_playing = self.playing = True
            self.message = f'正在试听 {cover.name} 完整录音'
            # Notify listeners of changed.
            self.changed.emit()
        except Exception as exc:
            # Fail.
            self.fail(exc)

    # Check suno account.
    @Slot()
    def checkSunoAccount(self):
        # Exit early when self.suno_check.state() != QProcess.NotRunning.
        if self.suno_check.state() != QProcess.NotRunning:
            return
        self.suno_status = '正在核对官方授权服务…'
        # Use with name to compute python.
        python = Path(sys.executable).with_name('python.exe')
        # Start on suno check.
        self.suno_check.start(str(python), ['-X', 'utf8', str(ROOT/'scripts/inspect_suno_mcp.py')])
        # Notify listeners of changed.
        self.changed.emit()

    def suno_progress(self):
        # Use decode to compute data.
        data = bytes(self.suno_check.readAllStandardOutput()).decode('utf8', errors='replace')
        # Handle the case where 'Waiting for account approval' in data.
        if 'Waiting for account approval' in data:
            self.suno_status = '请在 Suno 官方网页批准读取账号和曲库。'
            # Notify listeners of changed.
            self.changed.emit()

    def suno_error(self, error):
        self.suno_status = '无法启动或完成授权核查。'
        # Notify listeners of changed.
        self.changed.emit()

    def suno_finished(self, code, status):
        # Handle the case where code == 0.
        if code == 0:
            self.suno_status = '已取得官方工具目录，Cover 用量与音频取回仍需核对。'
        else:
            # Use decode to compute detail.
            detail = bytes(self.suno_check.readAllStandardError()).decode('utf8', errors='replace')
            # Handle the case where '/mcp: HTTP 401' in detail.
            if '/mcp: HTTP 401' in detail:
                self.suno_status = 'Suno 已返回授权，但 MCP 拒绝了凭证（401），未取得工具目录。'
            elif '10048' in detail:
                self.suno_status = '已有授权页等待处理。'
            else:
                self.suno_status = '官方授权核查未完成。'
        # Notify listeners of changed.
        self.changed.emit()

    @Slot(str, str)
    def bindDuet(self, ident, url):
        from .duet_review import bind
        # Exit early when self.busy or not self.model or self.model.dirty.
        if self.busy or not self.model or self.model.dirty:
            return
        model = self.model
        # Use next to compute row.
        row = next((r for r in model.mixes if r['id'] == ident), None)
        # Exit early when no row.
        if not row:
            return
        # Choose profile based on url.
        profile = Path(QUrl(url).toLocalFile()) if url else model.source.parent/'双轨校对.json'
        # Stop.
        self.stop()
        # Task.
        self.task('核对候选与两轨来源并另存', lambda: bind(model.source,row,profile),
                  lambda path: self.openProject(str(path)))

    @Slot(result=str)
    def newStemId(self):
        from uuid import uuid4
        return uuid4().hex

    @staticmethod
    def _stemPath(url):
        return QUrl(url).toLocalFile() if url.startswith('file:') else url

    def _stemRequest(self, ident, request):
        model = self.model
        # Use next to compute row.
        row = next((r for r in model.mixes if r['id']==ident),None)
        # Handle a missing row.
        if row is None:
            raise ValueError('请选择已有的候选音频。')
        # Use loads on json to compute settings.
        settings = json.loads(request)
        # Use stem path to compute settings['grid'].
        settings['grid'] = self._stemPath(settings.get('grid',''))
        # Process track from settings['tracks'].
        for track in settings['tracks']:
            # Process key from ('path', 'midi').
            for key in ('path','midi'):
                # Use stem path to compute track[key].
                track[key] = self._stemPath(track.get(key,''))
        return model,row,settings

    def _stemTask(self, label, work, ready):
        # Run.
        def run():
            try:
                return work(), ''
            except Exception as exc:
                return None, str(exc)
        def done(result):
            value, self.stem_setup_error = result
            # Handle the case where not self.stem_setup_error.
            if not self.stem_setup_error:
                # Ready.
                ready(value)
        self.stem_check, self.stem_setup_error = {}, ''
        self.stem_proof, self.stem_ready, self.stem_usable, self.stem_has_grid = '', 0, 0, False
        # Task.
        self.task(label,run,done)

    # Validate stems.
    @Slot(str, str)
    def validateStems(self, ident, request):
        from . import stem_setup
        # Exit early when self.busy or not self.model.
        if self.busy or not self.model:
            return
        try:
            # Use stem request to compute model, row, settings.
            model,row,settings = self._stemRequest(ident,request)
            def reviewed(result):
                profile,self.stem_check=result
                # Use verified profile on stem setup to compute stem proof.
                self.stem_proof=stem_setup.verified_profile(profile)
                # Total the values for stem ready.
                self.stem_ready=sum('review' not in item for item in profile['tracks'])
                # Total the values for stem usable.
                self.stem_usable=sum(stem_setup.audio_usable(item) for item in profile['tracks'])
                self.stem_has_grid=not profile.get('timing_pending',False)
            # Stem task.
            self._stemTask('检查分轨资料',lambda:stem_setup.prepare(row,model.duet,model.source,settings),reviewed)
        except (ValueError, TypeError, KeyError) as exc:
            # Normalize stem setup error to text.
            self.stem_setup_error = str(exc)
            # Notify listeners of changed.
            self.changed.emit()

    # Save stems.
    @Slot(str, str, str)
    def saveStems(self, ident, request, destination):
        from . import stem_setup
        # Exit early when self.busy or self.gesture or (not self.model).
        if self.busy or self.gesture or not self.model:
            return
        # Handle the case where self.model.dirty or self.model.saved_path.
        if self.model.dirty or self.model.saved_path:
            self.stem_setup_error = '请先另存并重新打开当前工程。'
            # Notify listeners of changed.
            self.changed.emit()
            return
        try:
            # Use stem request to compute model, row, settings.
            model,row,settings = self._stemRequest(ident,request)
            # Reject this input when not self.stem_proof or settings.get('proof') != self.stem_proof.
            if not self.stem_proof or settings.get('proof') != self.stem_proof:
                raise ValueError('分轨文件或拍点已变化，请重新检查。')
            # Use stem path to compute target.
            target = self._stemPath(destination)
            # Stem task.
            self._stemTask('保存分轨副本',lambda:stem_setup.save(model.source,row,model.duet,settings,target),
                           lambda result: self.openProject(str(result[0])))
        except (ValueError, TypeError, KeyError) as exc:
            # Normalize stem setup error to text.
            self.stem_setup_error = str(exc)
            # Notify listeners of changed.
            self.changed.emit()

    def _separation(self, ident):
        from . import suno_stems
        if self.busy or not self.model or self.model.dirty or self.model.saved_path:
            return None
        # Use next to compute row.
        row = next((r for r in self.model.mixes if r["id"]==ident),None)
        # Choose source based on row.
        source = suno_stems.Source.capture(row) if row else None
        # Exit early when no source.
        if not source:
            return None
        # Use separation on suno stems to compute service.
        service = suno_stems.Separation(suno_api_io.key_path().parent/"separation-orders",
                                       self.separation_provider or suno_stems.Provider())
        return self.model,source,service

    # Check separation.
    @Slot(str, bool)
    def checkSeparation(self, ident, confirm):
        # Use separation to compute context.
        context = self._separation(ident)
        # Exit early when no context.
        if not context:
            return
        model,source,service = context
        quote,self.separation_quote = self.separation_quote,None
        if confirm and (not quote or quote[0] is not model or quote[1].source != source):
            return
        # Snapshot separation state as a dict.
        self.separation_state = dict(candidate=ident,status="checking")
        def work():
            return service.submit(source,quote[1]) if confirm else service.check(source)
        # Apply.
        def apply(result):
            # Exit early when self.model is not model.
            if self.model is not model:
                return
            state,raw = result
            # Snapshot separation state as a dict.
            self.separation_state = dict(candidate=ident,status=state)
            # Handle the case where state == 'quote'.
            if state=="quote":
                # Normalize self.separation_state['price'] to text.
                self.separation_state["price"] = str(raw.amount)
                self.separation_quote = (model,raw)
            # Handle the case where state == 'ready'.
            if state=="ready":
                # Collect the selected entries as self.separation_state['groups'].
                self.separation_state["groups"] = [
                    dict(batch=g["batch"],version=g["version"],count=len(g["tracks"]),tracks=[dict(id=t["id"],label=t["label"],role=t["role"]) for t in g["tracks"]]) for g in raw]
        # Stem task.
        self._stemTask('查询当前候选的分轨',work,apply)

    # Check local separation.
    @Slot(str)
    def checkLocalSeparation(self, ident):
        # Use separation to compute context.
        context = self._separation(ident)
        # Exit early when no context.
        if not context:
            return
        model,source,service = context
        self.separation_quote = None
        # Snapshot separation state as a dict.
        self.separation_state = dict(candidate=ident,status="checking",local=True)
        # Apply.
        def apply(groups):
            # Handle the case where self.model is model.
            if self.model is model:
                # Snapshot separation state as a dict.
                self.separation_state = dict(candidate=ident,status="ready" if groups else "local-missing",local=True,
                    groups=[dict(batch=g["batch"],version=g["version"],count=len(g["tracks"]),
                    tracks=[dict(id=t["id"],label=t["label"],role=t["role"]) for t in g["tracks"]]) for g in groups])
        # Stem task.
        self._stemTask('\u68c0\u67e5\u672c\u5730\u5206\u8f68',lambda: service.local_groups(source),apply)

    # Preview separation.
    @Slot(str, str, int, str)
    def previewSeparation(self, ident, batch, version, role):
        # Load separated.
        self._loadSeparated(ident,batch,version,role)

    # Fetch separation.
    @Slot(str, str, int)
    def fetchSeparation(self, ident, batch, version):
        # Load separated.
        self._loadSeparated(ident,batch,version,None)

    # Update separation progress.
    @Slot(str,str,int,int)
    def _updateSeparationProgress(self,ident,token,completed,total):
        current=self.separation_state
        if (not self.busy or current.get("candidate")!=ident or current.get("progressToken")!=token
                or current.get("total") not in (0,total) or not current.get("completed",0)<=completed<=total):
            return
        current["completed"],current["total"]=completed,total
        # Notify listeners of changed.
        self.changed.emit()

    # Load separated.
    def _loadSeparated(self,ident,batch,version,role):
        # Use separation to compute context.
        context=self._separation(ident)
        # Exit early when no context.
        if not context:
            return
        model,source,service=context
        if not (self.separation_state.get("candidate")==ident and any(
                g["batch"]==batch and g["version"]==version for g in self.separation_state.get("groups",[]))):
            return
        # Normalize cache only to a boolean.
        cache_only=bool(self.separation_state.get("local"))
        groups=self.separation_state["groups"]
        if role is not None and (len(groups)<2 or any(
                sum(t["role"]==role for t in g["tracks"])!=1 for g in groups)):
            return
        # Choose token based on role.
        token=[batch,version,role] if role else None
        self.separation_state["previewRequest"]=token
        progress_id=uuid4().hex
        # Merge these entries into separation state.
        self.separation_state.update(progressToken=progress_id,completed=0,total=0)
        def progress(done,total):
            # Notify listeners of separation progress.
            self.separationProgress.emit(ident,progress_id,done,total)
        # Apply.
        def apply(tracks):
            # Handle the case where self.model is model.
            if self.model is model:
                # Handle a missing role.
                if role is None:
                    # Use next to compute known.
                    known = next(g for g in groups if g["batch"]==batch and g["version"]==version)
                    # Snapshot roles as a dict.
                    roles = dict((g["id"],g["role"]) for g in known["tracks"])
                    # Notify listeners of separated tracks ready.
                    self.separatedTracksReady.emit(ident,[dict(t,role=roles.get(t["id"],"")) for t in tracks])
                elif self.separation_state.get("previewRequest")==token:
                    # Listen stem.
                    self.listenStem(tracks[0]["path"])
        # Divide to calculate path.
        path=service.folder/"tracks"/sha256((source.song+":"+batch+":"+str(version)).encode()).hexdigest()
        def work():
            try:
                return service.fetch(source,batch,version,path,preview_role=role,on_progress=progress,cache_only=cache_only)
            except Exception:
                raise ValueError('暂时取不回分轨。') from None
        # Stem task.
        self._stemTask('取回同版分轨',work,apply)

    @Slot()
    def cancelSeparationPreview(self):
        self.separation_state["previewRequest"]=None
        # Handle the case where self.track_playing == 'stem-preview'.
        if self.track_playing=="stem-preview":
            # Stop.
            self.stop()

    @Slot(str, result=bool)
    def isOpenProjectUrl(self, url):
        # Exit early when not self.model or not url.
        if not self.model or not url:
            return False
        try:
            return Path(self._stemPath(url)).resolve() == self.model.source.resolve()
        except (OSError, ValueError):
            return False

    @Slot(str)
    def listenStem(self, url):
        # Play stem.
        self._playStem(url, "", False)

    @Slot(str, str)
    def listenReviewedStem(self, url, ident):
        if self.playing and self.track_playing=="stem-preview" and self.stem_preview.get("track")==ident:
            # Stop.
            self.stop()
            return
        # Play stem.
        self._playStem(url, ident, True)

    # Play stem.
    def _playStem(self, url, ident, adaptive):
        import soundfile as sf
        from .stem_setup import AUDIO_TYPES, audition_window
        # Exit early when self.busy or not self.model.
        if self.busy or not self.model:
            return
        # Stop.
        self.stop()
        # Snapshot stem preview as a dict.
        self.stem_preview=dict(track=ident)
        try:
            # Use path to compute path.
            path=Path(self._stemPath(url))
            # Reject this input when path.suffix.lower() not in AUDIO_TYPES.
            if path.suffix.lower() not in AUDIO_TYPES:
                raise ValueError("unsupported type")
            # Handle the case where adaptive.
            if adaptive:
                # Use audition window to compute bounds.
                bounds=audition_window(path)
                # Handle the case where no bounds.
                if not bounds:
                    self.stem_preview["status"]="quiet"
                    # Notify listeners of changed.
                    self.changed.emit()
                    return
                start,end=bounds
            else:
                # Assemble the tuple for start, end.
                start,end=0.,min(15.,sf.info(path).duration)
            # Evaluate the condition for player.
            self.player=self.player or WindowsPlayer()
            # Play recording on player.
            self.player.play_recording(path,start,end)
            self.trial_audio=(path,start,end,False)
            self.mix_playing=self.playing=True
            self.track_playing='stem-preview'
            self._position=start
            # Merge these entries into stem preview.
            self.stem_preview.update(start=start,end=end,status="range")
            # Notify listeners of position changed.
            self.positionChanged.emit()
            # Notify listeners of changed.
            self.changed.emit()
        except (OSError,ValueError,RuntimeError):
            self.stem_preview["status"]="unavailable"
            # Handle the case where no adaptive.
            if not adaptive:
                self.stem_setup_error='试听未能启动。'
            # Notify listeners of changed.
            self.changed.emit()

    def _beatCandidate(self,ident):
        # Read model from self.
        model=self.model
        # Exit early when self.busy or not model or model.dirty or model.saved_path.
        if self.busy or not model or model.dirty or model.saved_path:
            return None
        doc=model.duet or {}
        # Use next to compute row.
        row=next((r for r in model.mixes if r["id"]==ident),None)
        if not row or doc.get("candidate")!=ident or doc.get("schema")!="candidate-stems-v1":
            return None
        return model,row,doc

    @Slot()
    def cancelCandidateBeatReview(self):
        self.candidate_beat_token=""
        self.candidate_beat_preview=None
        self.candidate_beat_state={}
        # Handle the case where self.track_playing == 'candidate-beat'.
        if self.track_playing=="candidate-beat":
            # Stop.
            self.stop()

    # Detect candidate beats.
    @Slot(str)
    def detectCandidateBeats(self,ident):
        from . import candidate_beat_review as beat
        # Use beat candidate to compute item.
        item=self._beatCandidate(ident)
        # Exit early when no item.
        if not item:
            return
        model,row,doc=item
        token=uuid4().hex
        self.candidate_beat_token=token
        self.candidate_beat_preview=None
        clock=doc.get("clock") or {}
        if clock.get("schema")==beat.SCHEMA and clock.get("status")=="user_confirmed":
            # Snapshot candidate beat state as a dict.
            self.candidate_beat_state=dict(candidate=ident,status="saved",pulse=clock.get("first"))
            # Notify listeners of changed.
            self.changed.emit()
            return
        # Snapshot candidate beat state as a dict.
        self.candidate_beat_state=dict(candidate=ident,status="checking")
        def work():
            try:
                return beat.detect(row)
            except Exception:
                return dict(status="weak",bpm=None,pulse=None)
        # Apply.
        def apply(result):
            # Handle the case where self.model is model and self.candidate_beat_token == token.
            if self.model is model and self.candidate_beat_token==token:
                # Merge these entries into candidate beat state.
                self.candidate_beat_state.update(result)
        # Task.
        self.task('识别候选节拍',work,apply)

    @Slot(result=float)
    def candidateBeatTapPosition(self):
        if self.busy or not self.player or self.track_playing!="candidate-beat" or self.candidate_beat_state.get("previewWithClick") is not False:
            return -1.
        try:
            # Prepare status for this step.
            status=self.player.status()
            return float(status["position_ms"]) if status["mode"]=="playing" else -1.
        except (OSError, RuntimeError, ValueError, KeyError):
            return -1.

    @Slot(str,str,bool)
    def listenCandidateBeats(self,ident,config,clicks):
        from . import candidate_beat_review as beat
        # Use beat candidate to compute item.
        item=self._beatCandidate(ident)
        # Exit early when not item or self.candidate_beat_state.get('candidate') != ident.
        if not item or self.candidate_beat_state.get("candidate")!=ident:
            return
        model,row,doc=item
        token=self.candidate_beat_token
        try:
            # Use loads on json to compute settings.
            settings=json.loads(config)
            # Parameters on beat.
            beat.parameters(row,settings,preview=True)
        except (ValueError,TypeError,AttributeError):
            self.candidate_beat_state["problem"]="settings"
            # Notify listeners of changed.
            self.changed.emit()
            return
        # Stop.
        self.stop()
        # Snapshot paths as a tuple.
        paths=tuple(Path(model.temp.name)/(token+("-click.wav" if c else "-dry.wav")) for c in (False,True))
        # Apply.
        def apply(data):
            # Exit early when self.model is not model or self.candidate_beat_token != token.
            if self.model is not model or self.candidate_beat_token!=token:
                return
            # Handle the case where no data.
            if not data:
                self.candidate_beat_state["problem"]="playback"
                return
            length,start=data
            self.candidate_beat_preview=(config,data)
            # Merge these entries into candidate beat state.
            self.candidate_beat_state.update(previewStart=start,previewWithClick=clicks,problem="")
            try:
                self.player=self.player or WindowsPlayer()
                path=paths[int(clicks)]
                # Play recording on player.
                self.player.play_recording(path,0.,length)
                self.trial_audio=(path,0.,length,False)
                self.track_playing="candidate-beat"
                self.mix_playing=self.playing=True
                self._position=0.
                # Notify listeners of position changed.
                self.positionChanged.emit()
            except (ValueError,OSError,RuntimeError):
                self.candidate_beat_state["problem"]="playback"
        if self.candidate_beat_preview and self.candidate_beat_preview[0]==config:
            # Apply.
            apply(self.candidate_beat_preview[1]);self.changed.emit()
        else:
            def work():
                try:
                    return beat.render_review(row,settings,paths)
                except (ValueError,OSError,RuntimeError):
                    return None
            # Task.
            self.task('准备节拍对听',work,apply)

    # Save candidate beats.
    @Slot(str,str,str)
    def saveCandidateBeats(self,ident,config,url):
        from . import candidate_beat_review as beat
        # Use beat candidate to compute item.
        item=self._beatCandidate(ident)
        # Exit early when not item or self.candidate_beat_state.get('candidate') != ident.
        if not item or self.candidate_beat_state.get("candidate")!=ident:
            return
        model,row,doc=item
        # Read token from self.
        token=self.candidate_beat_token
        # Use stem path to compute target.
        target=self._stemPath(url)
        # Stop.
        self.stop()
        def work():
            try:
                return beat.save_review(model.source,row,doc,json.loads(config),target),""
            except ValueError as exc:
                return None,"early" if str(exc)=="audible notes before reviewed start" else "settings"
            except OSError:
                return None,"destination"
        # Apply.
        def apply(result):
            # Exit early when self.model is not model or self.candidate_beat_token != token.
            if self.model is not model or self.candidate_beat_token!=token:
                return
            path,problem=result
            # Handle the case where path.
            if path:
                # Open project.
                self.openProject(str(path))
            else:
                self.candidate_beat_state["problem"]=problem
        # Task.
        self.task('保存候选节拍',work,apply)

    def duetMidiParts(self):
        # Exit early when not self.duet_pages.
        if not self.duet_pages:
            return []
        return [key for key in self.duet_pages
                if (self.duet_folder / key / (key + '.mid')).is_file()]

    def duetRows(self):
        # Choose doc based on self.model.
        doc = self.model.duet if self.model else None
        # Handle the case where doc and doc.get('schema') == 'candidate-stems-v1'.
        if doc and doc.get('schema') == 'candidate-stems-v1':
            from .candidate_score import score_rows
            # Use score rows to compute rows.
            rows = score_rows(doc,self.duet_pages,self.duet_track_issues,duet_only=True)
            # Process row from rows.
            for row in rows:
                # Handle the case where row['key'] == 'Ensemble'.
                if row['key']=='Ensemble':
                    # Use tr to compute row['label'].
                    row['label']=tr(row['label'])
                # Use score status text to compute row['status'].
                row['status']=score_status_text(row['status'])
            return rows
        # Handle the case where doc.
        if doc:
            from .candidate_score import piano_rows, solo_key
            # Combine the values for rows.
            rows = ([dict(key='Ensemble',label=tr('总谱'),status=self.duet_track_issues.get(
                            'Ensemble','各分轨经 DuET 记谱并对齐共同拍点。'))]
                    + piano_rows('Piano',tr('钢琴'),self.duet_pages,self.duet_track_issues)
                    + [dict(key='Piano',label=tr('钢琴')+' · DuET 对齐总谱',
                            status=self.duet_track_issues.get('Piano',
                                self.duet_track_issues.get(solo_key('Piano'),'DuET 钢琴声部，共同拍点。'))),
                       dict(key='Violin',label=tr('小提琴')+' · DuET',status=self.duet_track_issues.get(
                           'Violin','DuET 记谱，保持分轨乐器。'))])
            # Process row from rows.
            for row in rows:
                # Use score status text to compute row['status'].
                row['status']=score_status_text(row['status'])
            return rows
        return []

    @staticmethod
    def duetInputSignature(doc, project, full):
        dynamic = doc.get('schema') == 'candidate-stems-v1'
        # Collect the selected entries as paths.
        paths = [Path(track[k]) for track in doc['tracks'].values()
                 for k in ('path','midi') if track.get(k)]
        # Handle the case where full and (not dynamic).
        if full and not dynamic:
            # Collect this entry in paths.
            paths.append(project.with_suffix('.full-grid.json'))
        files = []
        # Process path from paths.
        for path in paths:
            # Use resolve on path to compute resolved.
            resolved = path.resolve()
            try:
                # Use stat on resolved to compute st.
                st = resolved.stat()
            except (FileNotFoundError, PermissionError):
                # Reject this input when no dynamic.
                if not dynamic:
                    raise
                # Collect resolved, None in files.
                files.append((resolved, None))
            else:
                # Collect this entry in files.
                files.append((resolved, st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns))
        return (project, tuple(doc['tracks']), json.dumps(doc, sort_keys=True, allow_nan=False), tuple(files))

    # Score signature.
    def scoreSignature(self):
        return self.duetInputSignature(self.model.duet, self.model.source, self.duet_full)

    # Save score meter.
    @Slot(str, int, str)
    def saveScoreMeter(self, ident, meter, url):
        from tempfile import TemporaryDirectory
        from . import candidate_beat_review as beat, candidate_score, score_remeter, duet_review
        # Use beat candidate to compute context.
        context=self._beatCandidate(ident)
        # Handle a missing context.
        if context is None:
            return
        model,row,doc=context
        try:
            # Same bar settings on beat.
            beat.same_bar_settings(doc,meter)
            # Refresh score.
            self.refreshScore()
            # Exit early when not self.duet_pages.
            if not self.duet_pages:
                return
            # Assemble the tuple for folder, signature, full.
            folder,signature,full = self.duet_folder,self.duet_signature,self.duet_full
            # Index the selected entries as sources.
            sources={key:folder/key/(key+'.musicxml') for key in self.duet_pages
                     if not candidate_score.is_standalone(key)}
            # Test for at least one match for can render.
            can_render=any(self.duet_pages.values())
            # Snapshot issues as a dict.
            issues=dict(self.duet_track_issues)
            # Use path to compute target.
            target=Path(self._stemPath(url))
        except (ValueError,OSError):
            # Fail.
            self.fail('此拍号需单独确认节拍。原谱未改变。')
            return
        def work():
            # Reject this input when self.duetInputSignature(doc, model.source, full) != signature.
            if self.duetInputSignature(doc,model.source,full)!=signature:
                raise ValueError('谱面来源已变化。请先更新乐谱。')
            # Use temporary directory to compute storage.
            storage=TemporaryDirectory(prefix='score-meter-')
            # Use path to compute prepared.
            prepared=Path(storage.name)
            try:
                paths={}
                # Process key, source from sources.items().
                for key,source in sources.items():
                    # Divide to calculate part.
                    part=prepared/key
                    # Mkdir on part.
                    part.mkdir()
                    # Divide to calculate path.
                    path=part/(key+'.musicxml')
                    # Write bytes on path.
                    path.write_bytes(score_remeter.remeter(source,meter))
                    paths[key]=path
                # Reject this input when self.duetInputSignature(doc, model.source, full) != signature.
                if self.duetInputSignature(doc,model.source,full)!=signature:
                    raise ValueError('谱面来源已变化。请先更新乐谱。')
                # Use save same bar meter on beat to compute saved.
                saved=beat.save_same_bar_meter(model.source,row,doc,meter,target)
                # Index the selected entries as pages.
                pages={key:[] for key in paths}
                # Handle the case where can_render.
                if can_render:
                    # Process key, path from paths.items().
                    for key,path in paths.items():
                        try:
                            # Collect the selected entries as pages[key].
                            pages[key]=[QUrl.fromLocalFile(str(p)).toString() for p in duet_review.render_musicxml(path)]
                        except (OSError,ValueError,RuntimeError):
                            pass
                return saved,storage,prepared,pages
            except Exception:
                # Cleanup on storage.
                storage.cleanup()
                raise
        def done(result):
            saved,storage,prepared,pages=result
            # Handle the case where self.model is not model.
            if self.model is not model:
                # Cleanup on storage.
                storage.cleanup()
                return
            self.meter_handoff=(saved,ident,meter,storage,prepared,pages,issues,full)
            # Notify listeners of meter copy opening.
            self.meterCopyOpening.emit(str(saved),ident)
            # Open project.
            self.openProject(str(saved))
        # Task.
        self.task('正在另存新拍号的乐谱',work,done)

    def notationState(self):
        entry = self.notation_variant
        if not (entry and self.duet_pages and entry['model'] is self.model and
                (entry['meta']['part']=='@melody' or self.duet_pages.get(entry['meta']['part']) is not None) and
                entry['folder'] == self.duet_folder and entry['signature'] == self.duet_signature):
            return {}
        return entry['meta']

    # Prepare notation variant.
    @Slot(str, str, str, bool)
    def prepareNotationVariant(self, ident, part, target, allow_draft=False):
        from tempfile import mkdtemp
        if self.busy or not self.model or not self.duet_pages or (self.model.duet or {}).get('candidate') != ident:
            return
        if target not in ('', 'C', 'Db', 'D', 'Eb', 'E', 'F', 'F#', 'G', 'Ab', 'A', 'Bb', 'B'):
            return
        # Refresh score.
        self.refreshScore()
        automatic = part=='@melody'
        from .candidate_score import is_standalone
        if not self.duet_pages or part == 'Ensemble' or is_standalone(part) or not automatic and part not in self.duet_pages:
            return
        # Use notation state to compute current.
        current = self.notationState()
        language = self.locale.code
        if (current.get('part') == part and current.get('target') == target and
                current.get('language') == language and current.get('allowDraft') == allow_draft):
            return
        model, folder, signature = self.model, self.duet_folder, self.duet_signature
        # Choose sources based on automatic.
        sources = ([key for key in self.duet_pages if key!='Ensemble' and not is_standalone(key)] if automatic else [part])
        # Choose export key based on automatic.
        export_key = 'Melody' if automatic else part
        accompaniment = None
        score_folder = folder
        raw = self.readable_duet_original
        # Use the available raw.
        if raw is not None:
            score_folder = raw[0]
        doc = model.duet
        # Look up 'tracks' on doc for tracks.
        tracks = doc.get('tracks', {})
        # Choose piano parts based on doc.get('schema') == 'candidate-stems-v1'.
        piano_parts = ([t['key'] for t in tracks.values() if t.get('program') == 0 and t.get('key') in self.duet_pages]
                       if doc.get('schema') == 'candidate-stems-v1' else ['Piano'])
        # Handle the case where len(piano_parts) == 1.
        if len(piano_parts) == 1:
            # Read key from piano_parts[0].
            key = piano_parts[0]
            # Divide to calculate candidate.
            candidate = score_folder/key/(key+'.musicxml')
            # Handle the case where candidate.is_file().
            if candidate.is_file():
                accompaniment = candidate
        # Use path to compute dest.
        dest = Path(mkdtemp(prefix='notation-', dir=model.temp.name))
        # Choose roles based on doc.get('schema') == 'candidate-stems-v1'.
        roles = {t['key']:t.get('program') for t in tracks.values()} if doc.get('schema')=='candidate-stems-v1' else {'Violin':40,'Piano':0}
        # Handle the case where automatic.
        if automatic:
            # Sort on sources.
            sources.sort(key=lambda key: (0 if roles.get(key)==40 else 2 if key in piano_parts else 1))
        # Collect the selected entries as draft sources.
        draft_sources = [key for key in piano_parts if automatic or allow_draft and key==part]
        # Snapshot entry as a dict.
        entry = dict(model=model, folder=folder, signature=signature, dest=dest, export_key=export_key,
                     meta=dict(part=part, target=target, language=language, allowDraft=allow_draft, status='working'))
        self.notation_variant = entry

        def work():
            from . import jianpu_score
            artifact, source_part, extracted = None, '', False
            unreadable=False
            # Process key from sources.
            for key in sources:
                # Divide to calculate source.
                source = folder/key/(key+'.musicxml')
                # Handle the case where not source.is_file().
                if not source.is_file():
                    unreadable=True
                    continue
                try:
                    # Use build on jianpu score to compute artifact.
                    artifact = jianpu_score.build(source, target or None, None if key in piano_parts else accompaniment,language=language,make_readable=allow_draft)
                    source_part = key
                    break
                except (jianpu_score.InvalidScore, OSError, TypeError, KeyError, AttributeError, OverflowError):
                    unreadable=True
                except ValueError:
                    continue
            # Handle the case where artifact is None and draft_sources.
            if artifact is None and draft_sources:
                from . import jianpu_melody
                # Process key from draft_sources.
                for key in draft_sources:
                    # Divide to calculate source.
                    source = folder/key/(key+'.musicxml')
                    try:
                        # Use extract on jianpu melody to compute melody.
                        melody = jianpu_melody.extract(source)
                        # Use build on jianpu score to compute artifact.
                        artifact = jianpu_score.build(melody, target or None, source, draft=True,language=language,make_readable=True)
                        source_part, extracted = key, True
                        break
                    except (jianpu_score.InvalidScore, OSError, TypeError, KeyError, AttributeError, OverflowError):
                        unreadable=True
                    except ValueError:
                        continue
            # Handle a missing artifact.
            if artifact is None:
                return dict(status='failed' if unreadable else 'unsupported')
            # Divide to calculate output.
            output = dest/export_key
            try:
                # Mkdir on output.
                output.mkdir()
                # Divide to calculate xml.
                xml = output/(export_key+'.musicxml')
                # Divide to calculate jp.
                jp = output/(export_key+'.svg')
                # Divide to calculate staff.
                staff = output/(export_key+'-Staff.svg')
                # Write bytes on xml.
                xml.write_bytes(artifact.musicxml)
                # Write bytes on jp.
                jp.write_bytes(artifact.readable_svg or artifact.svg)
                # Write bytes on staff.
                staff.write_bytes(artifact.staff_svg)
            except OSError:
                return dict(status='failed')
            return dict(status='ready', jianpu=QUrl.fromLocalFile(str(jp)).toString(),
                        staff=QUrl.fromLocalFile(str(staff)).toString(),
                        offset=artifact.offset, key=artifact.key, suggestions=artifact.suggestions,
                        sourcePart=source_part, extracted=extracted,
                        smoothedGaps=artifact.smoothed_gaps)

        def done(meta):
            if (self.notation_variant is entry and self.model is model and self.duet_folder == folder
                    and self.scoreSignature() == signature):
                # Merge these entries into entry['meta'].
                entry['meta'].update(meta)
            elif self.notation_variant is entry:
                self.notation_variant = None
        # Task.
        self.task('正在准备简谱与移调', work, done)

    # Export notation variant.
    @Slot(str, str, str)
    def exportNotationVariant(self, part, target, view):
        from . import duet_review
        # Exit early when self.busy or view not in ('jianpu', 'staff').
        if self.busy or view not in ('jianpu', 'staff'):
            return
        # Refresh score.
        self.refreshScore()
        # Use notation state to compute current.
        current = self.notationState()
        if (current.get('status') != 'ready' or current.get('part') != part
                or current.get('target') != target or current.get('language') != self.locale.code
                or view=='staff' and current.get('extracted')):
            return
        # Choose suffix based on view == 'staff'.
        suffix = '.musicxml' if view == 'staff' else '.svg'
        # Read key from self.notation_variant['export_key'].
        key = self.notation_variant['export_key']
        try:
            # Use export on duet review to compute folder.
            folder = duet_review.export(self.notation_variant['dest'], self.model.source.parent, self.duet_full,
                                        (key,), (suffix,),
                                        label=tr('简谱导出') if view != 'staff' else tr('移调谱导出'))
        except (OSError, ValueError) as exc:
            # Fail.
            self.fail(exc)
            return
        # Combine the values for message.
        self.message = '谱件已导出 · ' + str(folder)
        # Notify listeners of changed.
        self.changed.emit()

    # Refresh score.
    @Slot()
    def refreshScore(self):
        # Exit early when not self.duet_pages.
        if not self.duet_pages:
            return
        try:
            # Exit early when self.scoreSignature() == self.duet_signature.
            if self.scoreSignature() == self.duet_signature:
                return
            self.duet_issue = '分轨或拍点已改变，请重新生成全曲三谱。'
        except OSError:
            self.duet_issue = '分轨或全曲拍点文件已移走。请恢复文件或在编配页重新关联。'
        self.duet_pages = {}
        self.notation_variant = None
        self.readable_duet_original = None
        # Notify listeners of changed.
        self.changed.emit()

    # Toggle readable duet.
    @Slot()
    def toggleReadableDuet(self):
        from tempfile import mkdtemp
        from . import readable_score, duet_review, candidate_score
        from shutil import copyfile
        # Exit early when self.busy or not self.duet_pages.
        if self.busy or not self.duet_pages:
            return
        # Refresh score.
        self.refreshScore()
        # Exit early when not self.duet_pages.
        if not self.duet_pages:
            return
        # Use the available readable duet original.
        if self.readable_duet_original is not None:
            self.duet_folder, self.duet_pages = self.readable_duet_original
            self.readable_duet_original = None
            # Notify listeners of changed.
            self.changed.emit()
            return
        model = self.model
        signature = self.duet_signature
        source, current_pages = self.duet_folder, self.duet_pages
        # Divide to calculate dest.
        dest = Path(mkdtemp(dir=model.temp.name)) / 'readable'

        def finish(result):
            if self.model is not model or self.duet_signature != signature or self.scoreSignature() != signature:
                raise ValueError('分轨或拍点已改变，请重新生成乐谱。')
            pages, changes = result
            # Handle the case where no changes.
            if not changes:
                self.message = '没有需要整理的记谱。'
                return
            self.readable_duet_original = source, current_pages
            self.duet_folder = dest
            # Index the selected entries as duet pages.
            self.duet_pages = {key:[QUrl.fromLocalFile(str(page)).toString() for page in value]
                               for key,value in pages.items()}

        def work():
            # Snapshot aligned as a tuple.
            aligned=tuple(key for key in current_pages if not candidate_score.is_standalone(key))
            # Use prepare on readable score to compute pages, changes.
            pages, changes = readable_score.prepare(source, dest, aligned, duet_review.render_musicxml)
            # Process key from current_pages.
            for key in current_pages:
                # Handle the case where candidate_score.is_standalone(key).
                if candidate_score.is_standalone(key):
                    # Mkdir on dest / key.
                    (dest/key).mkdir()
                    # Copyfile.
                    copyfile(source/key/(key+'.musicxml'),dest/key/(key+'.musicxml'))
                    # Collect the selected entries as pages[key].
                    pages[key]=[QUrl(url).toLocalFile() for url in current_pages[key]]
            return pages,changes
        # Task.
        self.task('正在排版', work, finish)

    # Export duet.
    @Slot(str, str)
    def exportDuet(self, part, fmt):
        from . import duet_review as duet
        # Exit early when self.busy or not self.duet_pages.
        if self.busy or not self.duet_pages:
            return
        try:
            # Refresh score.
            self.refreshScore()
            # Handle the case where self.duet_issue.
            if self.duet_issue:
                # Fail.
                self.fail(self.duet_issue)
                return
            # Reject this input when part and part not in self.duet_pages.
            if part and part not in self.duet_pages:
                raise ValueError('所选谱件不可导出。')
            dynamic = self.model.duet.get('schema') == 'candidate-stems-v1'
            from .candidate_score import is_standalone
            # Normalize solo to a boolean.
            solo = bool(part and is_standalone(part))
            # Choose parts based on part.
            parts = (part,) if part else tuple(k for k in self.duet_pages if not is_standalone(k))
            # Choose suffixes based on fmt in ('.musicxml', '.mid').
            suffixes = (fmt,) if fmt in ('.musicxml','.mid') else ('.musicxml','.mid')
            if solo or '.mid' in suffixes and any(key not in self.duetMidiParts() for key in parts):
                # Reject this input when fmt == '.mid'.
                if fmt == '.mid':
                    raise ValueError('这一谱件目前只能导出 MusicXML。')
                # Assemble the tuple for suffixes.
                suffixes = ('.musicxml',)
            # Handle the case where solo.
            if solo:
                # Use export on duet to compute folder.
                folder = duet.export(self.duet_folder,self.model.source.parent,self.duet_full,
                                     parts,suffixes,label='DuET 独立钢琴谱')
            elif dynamic:
                # Use export on duet to compute folder.
                folder = duet.export(self.duet_folder,self.model.source.parent,self.duet_full,
                                     parts,suffixes,label=tr('多乐器全曲导出'))
            else:
                # Use tr to compute label.
                label=tr('双轨全曲导出' if self.duet_full else '双轨局部导出')
                # Use export on duet to compute folder.
                folder = duet.export(self.duet_folder,self.model.source.parent,self.duet_full,parts,suffixes,label=label)
            self.error = ''
            # Combine the values for message.
            self.message = '谱件已导出 · ' + str(folder)
            # Notify listeners of changed.
            self.changed.emit()
        except PermissionError:
            # Fail.
            self.fail('无法读取谱件或写入导出目录。请关闭占用文件的程序，检查目录写入权限后再次导出。')
        except Exception as exc:
            # Fail.
            self.fail(exc)

    @Slot(str, str, float)
    def reviewDuet(self, ident, action, start):
        from . import duet_review as duet
        from tempfile import mkdtemp
        # Exit early when self.busy or not self.model or (not self.model.duet).
        if self.busy or not self.model or not self.model.duet:
            return
        doc = self.model.duet
        # Handle the case where doc['candidate'] != ident.
        if doc['candidate'] != ident:
            # Fail.
            self.fail('请选择已关联的候选。')
            return
        # Use path to compute root.
        root = Path(self.model.temp.name)
        # A stem switch publishes one state after the new playback command succeeds.
        self._stop_playback(notify=action not in (*duet.PARTS, 'generate', 'generateFull'))
        try:
            # Handle the case where action == 'export'.
            if action == 'export':
                # Export duet.
                self.exportDuet('', '')
                return
            # Handle the case where action in duet.PARTS.
            if action in duet.PARTS:
                # Reject this input when doc.get('schema') == 'candidate-stems-v1'.
                if doc.get('schema') == 'candidate-stems-v1':
                    raise ValueError('请在编配页试听完整候选。')
                left,right = doc['beats'][0],doc['beats'][-1]
                # Reject this input when not left <= start < right.
                if not left <= start < right:
                    raise ValueError('起点须在双轨校对段内。')
                # Use duet input signature to compute signature.
                signature = self.duetInputSignature(doc, self.model.source, False)
                cached = self.duet_audio_cache
                # Handle the case where not cached or cached[0] != signature or (not cached[1].is_dir()).
                if not cached or cached[0] != signature or not cached[1].is_dir():
                    # Divide to calculate audio.
                    audio = Path(mkdtemp(prefix='duet-audio-', dir=root))/'audio'
                    # Prepare audio on duet.
                    duet.prepare_audio(doc, audio)
                    if self.duetInputSignature(doc, self.model.source, False) != signature:
                        raise ValueError('分轨在准备试听期间已改变，请重试。')
                    self.duet_audio_cache = signature, audio
                else:
                    # Read audio from cached[1].
                    audio = cached[1]
                # Divide to calculate path.
                path = audio/(action+'.wav')
                # Evaluate the condition for player.
                self.player = self.player or WindowsPlayer()
                # Play recording on player.
                self.player.play_recording(path,start-left,right-left)
                self.trial_audio = (path,start-left,right-left,False)
                self.track_playing = action
                self.duet_play = left
                self.mix_playing = self.playing = True
                self._position = start
                self.message = f'{action} · 从 {start:.3f} 秒试听'
                # Notify listeners of position changed.
                self.positionChanged.emit()
            elif action in ('generate', 'generateFull'):
                # Reject this input when doc.get('timing_pending').
                if doc.get('timing_pending'):
                    raise ValueError('分轨已保存，确认节拍后才能出谱。')
                full = action == 'generateFull'
                model = self.model
                # Read project from model.
                project = model.source
                # Use deepcopy to compute profile.
                profile = deepcopy(doc)
                # Use next to compute row.
                row = next((r for r in model.mixes if r['id']==ident),None)
                # Handle the case where row and row.get('coverVersion').
                if row and row.get('coverVersion'):
                    profile['title'] = row['label']
                # Choose scope based on full.
                scope = '全曲' if full else '局部'
                self.duet_pages = {}
                self.duet_track_issues = {}
                self.readable_duet_original = None
                # Use duet input signature to compute signature.
                signature = self.duetInputSignature(doc, project, full)
                # Divide to calculate folder.
                folder = Path(mkdtemp(dir=root))/'score'
                def require_unchanged(current):
                    # Reject this input when self.duetInputSignature(current, project, full) != signature.
                    if self.duetInputSignature(current, project, full) != signature:
                        raise ValueError('分轨或拍点在制谱期间已改变，请重新生成。')
                # Generate.
                def generate():
                    # Require unchanged.
                    require_unchanged(doc)
                    # Choose source profile based on full.
                    source_profile = duet.full_score_profile(profile, project) if full else profile
                    # Use generate on duet to compute pages.
                    pages = duet.generate(source_profile, folder, standalone_piano=True)
                    # Require unchanged.
                    require_unchanged(doc)
                    return pages
                def ready(result):
                    # Reject this input when self.model is not model.
                    if self.model is not model:
                        raise ValueError('当前工程已改变，未采用生成结果。')
                    # Require unchanged.
                    require_unchanged(model.duet)
                    # Choose pages, issues based on isinstance(result, tuple).
                    pages, issues = result if isinstance(result,tuple) else (result,{})
                    self.duet_full = full
                    self.duet_track_issues = issues
                    # Choose duet issue based on pages.
                    self.duet_issue = '' if pages else (issues.get('Ensemble') or
                        next(iter(issues.values()),'没有可验证的 DuET 钢琴谱。'))
                    self.duet_signature = signature
                    self.duet_folder = folder
                    # Index the selected entries as duet pages.
                    self.duet_pages = {k:[QUrl.fromLocalFile(str(p)).toString() for p in v]
                                       for k,v in pages.items()}
                    # Choose message based on pages.
                    self.message = (scope + '乐谱已生成' if pages else self.duet_issue)
                # Task.
                self.task('正在从本地双轨识别音符并生成' + scope + '三份谱面', generate, ready)
                return  # task() already notified QML.
            self.changed.emit()
        except Exception as exc:
            # Fail.
            self.fail(exc)

    # Generate keyboard draft.
    @Slot(str, str, str, str)
    def generateKeyboardDraft(self, ident, audio, midi, destination):
        from .keyboard_draft import generate
        # Exit early when self.busy or self.gesture or (not self.model).
        if self.busy or self.gesture or not self.model:
            return
        # Handle the case where self.model.dirty.
        if self.model.dirty:
            # Fail.
            self.fail('请先另存当前修改')
            return
        # Use next to compute row.
        row = next((r for r in self.model.mixes if r['id'] == ident), None)
        # Handle the case where no row.
        if not row:
            # Fail.
            self.fail('候选已变更，请重新选择')
            return
        def local(url):
            return QUrl(url).toLocalFile() if url.startswith('file:') else url
        # Choose sources based on audio.
        sources = dict(audio=local(audio), midi=local(midi)) if audio else row.get('keyboard', {})
        # Stop.
        self.stop()
        # Task.
        self.task('从独立键盘分轨生成钢琴谱草稿',
                  lambda: generate(row, sources, local(destination)), lambda result: self.openProject(str(result)))

    @Slot(str, int, float)
    def editKeyboardMeter(self, action, index, seconds):
        if not self.model or self.busy or self.gesture or not self.model.piece.get('keyboard_draft'):
            return
        try:
            doc = self.model.keyboard_review
            # Handle the case where action == 'begin' and (not doc).
            if action == 'begin' and not doc:
                # Use begin on keyboard meter to compute revised.
                revised = keyboard_meter.begin(self.model.piece, self.model.binding)
            elif doc and action in ('first', 'move', 'meter'):
                # Choose value based on action == 'move'.
                value = [index, seconds] if action == 'move' else index
                # Use update on local notation to compute revised.
                revised = local_notation.update(self.model.piece, doc, action, value)
            else:
                return
            # Handle the case where revised != doc.
            if revised != doc:
                # Stop.
                self.stop()
                # Edit keyboard review on model.
                self.model.edit_keyboard_review(revised)
                self.review_revision += 1
                self.message = '局部拍点已改 · 请更新谱面'
                # Notify listeners of changed.
                self.changed.emit()
        except (ValueError, IndexError) as exc:
            # Fail.
            self.fail(exc)

    @Slot(bool, float)
    @Slot(bool, float, bool)
    def listenKeyboard(self, score, start, clicks=True):
        if self.busy or self.gesture or not self.model or not self.model.piece.get('keyboard_draft'):
            return
        # Handle the case where not 0 <= start < self.model.piece['duration_seconds'].
        if not 0 <= start < self.model.piece['duration_seconds']:
            # Fail.
            self.fail('请输入曲内的试听起点（秒）。')
            return
        # Handle the case where score and (not self.score_is_current()).
        if score and not self.score_is_current():
            # Fail.
            self.fail('音符或拍点已改变，请先更新谱面。')
            return
        # Stop.
        self.stop()
        doc = self.model.keyboard_review
        # Handle the case where doc.
        if doc:
            # Use bounds on local notation to compute left, right.
            left, right = local_notation.bounds(doc)
            # Take the largest value for start.
            start = max(left, start)
            # Handle the case where start >= right.
            if start >= right:
                # Fail.
                self.fail('试听起点须在开头校对范围内。')
                return
            def local_play(result):
                path, duration = result
                # Subtract to find position.
                position = start-left
                self.player = self.player or WindowsPlayer()
                # Play recording on player.
                self.player.play_recording(path, position, min(duration, right-left))
                self.phrase_play_start = left
                # Assemble the tuple for trial audio.
                self.trial_audio = (path, position, min(duration, right-left), False)
                self.playing = True
                # Combine the values for message.
                self.message = ('局部谱面' if score else '合奏与节拍' if clicks else '原录音') + f' · 从 {start:.3f} 秒播放'
            # Handle the case where score.
            if score:
                # Task.
                self.task('准备局部谱面试听', self.score.audition, local_play)
            else:
                # Divide to calculate path.
                path = Path(self.model.temp.name) / ('keyboard-click.wav' if clicks else 'keyboard-original.wav')
                # Choose proposed based on clicks.
                proposed = doc if clicks else dict(doc, beats=[], bars=[], accents=[], current_accents=[],
                                                    range_seconds=[left, right], start=0, end=-1)
                # Task.
                self.task('准备合奏与节拍' if clicks else '准备分段试听', lambda: (path, local_notation.click_audio(
                    self.wav, self.model.binding, proposed, path)), local_play)
            return
        # Play.
        def play(result):
            path, end = result
            # Reject this input when start >= end.
            if start >= end:
                raise ValueError('起点已超过谱面回放末尾。')
            self.player = self.player or WindowsPlayer()
            # Play recording on player.
            self.player.play_recording(path,start,end)
            self.trial_audio = (path,start,end,False)
            self.playing = True
            # Combine the values for message.
            self.message = ('谱面回放' if score else 'Cover') + f' · 从 {start:.2f} 秒播放'
        # Handle the case where score.
        if score:
            # Task.
            self.task('准备当前谱面回放',self.score.audition,play)
        else:
            try:
                # Play.
                play((self.wav,self.audio_duration))
                # Notify listeners of changed.
                self.changed.emit()
            except Exception as exc:
                # Fail.
                self.fail(exc)

    def continuationJournal(self):
        from .continuation_preview import Journal
        # Use path to compute data.
        data = Path(QStandardPaths.writableLocation(QStandardPaths.GenericDataLocation))
        return Journal(data/'PianoWorkspace'/'continuation-preview', self.model.source)

    # Read continuations.
    def readContinuations(self):
        self.continuations, self.continuation_status = [], ''
        try:
            # Use continuation journal to compute journal.
            journal = self.continuationJournal()
            # Use records on journal to compute jobs.
            jobs = journal.records()
            # Use candidates on journal to compute continuations.
            self.continuations = journal.candidates()
            # Handle the case where any((j['status'] == 'unknown' for j in jobs)).
            if any(j['status']=='unknown' for j in jobs):
                self.continuation_status = '受理未知 · 不会重发'
            elif any(c['state']=='pending' for j in jobs for c in j['clips']):
                self.continuation_status = '测试候选待取回'
            elif any(c['state']=='failed' for j in jobs for c in j['clips']):
                self.continuation_status = '部分候选无法取回'
        except Exception:
            # A damaged local receipt store must not block opening the project.
            self.continuation_status = '无法读取本地续写记录'

    # Preview continuation.
    @Slot(str, float, str)
    def previewContinuation(self, ident, seconds, prompt):
        # Exit early when self.busy or self.gesture or (not self.model).
        if self.busy or self.gesture or not self.model:
            return
        model = self.model
        try:
            # Handle the case where ident == 'original'.
            if ident == 'original':
                path, duration = self.wav, model.piece['duration_seconds']
                source = {'id':'original:' + model.original['version_id'],
                          'offset':model.binding['start_seconds']}
            else:
                # Use next to compute chosen.
                chosen = next((r for r in model.mixes if r['id']==ident),None)
                # Reject this input when no chosen.
                if not chosen:
                    raise ValueError('请选择原琴或已有编配。')
                path, duration = chosen['path'], chosen['duration']
                source = {'id':ident,'songId':chosen.get('songId','')}
            # Reject this input when no path.
            if not path:
                raise ValueError('来源音频尚未就绪。')
            # Use continuation journal to compute journal.
            journal = self.continuationJournal()
        except (ValueError, KeyError) as exc:
            # Fail.
            self.fail(exc)
            return
        # Stop.
        self.stop()
        # Submit.
        def submit():
            try:
                # Submit on journal.
                journal.submit(path,source,seconds,duration,prompt)
            except Exception as exc:
                return str(exc)
            return ''
        def done(error):
            # Read continuations.
            self.readContinuations()
            # Handle the case where error.
            if error:
                # Fail.
                self.fail(error)
            else:
                self.message = '本地试听测试完成 · 未生成新音乐'
        # Task.
        self.task('准备本地续写试听测试',submit,done)

    # Refresh continuations.
    @Slot()
    def refreshContinuations(self):
        # Exit early when self.busy or not self.model.
        if self.busy or not self.model:
            return
        # Use continuation journal to compute journal.
        journal = self.continuationJournal()
        # Task.
        self.task('取回本地测试候选',journal.refresh,lambda _: self.readContinuations())

    # Save continuation.
    @Slot(str, str)
    def saveContinuation(self, ident, destination):
        # Use next to compute row.
        row = next((r for r in self.continuations if r['id']==ident),None)
        # Handle the case where row.
        if row:
            # Mix file.
            self.mixFile('import_continuation','',row['path'],destination,0.,0.,0.,0.)

    @Slot(str, str, float, float)
    def listenMix(self, ident, side, start, end):
        from .arrangement_audio import interval
        # Exit early when self.busy or self.gesture or (not self.model).
        if self.busy or self.gesture or not self.model:
            return
        try:
            # Handle the case where side == 'original'.
            if side == 'original':
                # Interval.
                interval(start, end, self.model.piece['duration_seconds'])
                offset = self.model.binding['start_seconds']
                path, start, end = self.wav, start + offset, end + offset
            else:
                # Use next to compute row.
                row = next(r for r in self.model.mixes + self.continuations if r['id'] == ident)
                # Interval.
                interval(start, end, row['duration'])
                path = row['path']
            # Stop.
            self.stop()
            # Handle a missing player.
            if self.player is None:
                # Use windows player to compute player.
                self.player = WindowsPlayer()
            # Play recording on player.
            self.player.play_recording(path, start, end)
            self.trial_audio = (path, start, end, False)
            self.mix_playing = True
            self.playing = True
            # Choose track playing based on side != 'original'.
            self.track_playing = ident if side != 'original' else 'original'
            # Subtract to find position.
            self._position = start - (offset if side == 'original' else 0.)
            # Notify listeners of position changed.
            self.positionChanged.emit()
            # Choose message based on side == 'original'.
            self.message = '正在试听原琴' if side == 'original' else '正在试听编配 · ' + row['label']
            # Notify listeners of changed.
            self.changed.emit()
        except Exception as exc:
            # Fail.
            self.fail(exc)

    @Slot(str, str, str, str, float, float, float, float)
    def mixFile(self, action, ident, audio, destination, a, b, c, d):
        from . import arrangement_audio as mixes
        from .phrase_trial import publish
        model = self.model
        # Exit early when self.busy or self.gesture or (not model).
        if self.busy or self.gesture or not model:
            return
        if model.dirty or model.piece != model.original or model.review != model.saved_review or model.saved_path:
            # Fail.
            self.fail('请先另存并重新打开当前工程，再保存编配。')
            return
        # Stop.
        self.stop()
        def local(url):
            return QUrl(url).toLocalFile() if url.startswith('file:') else url
        def change(path):
            duration = model.piece['duration_seconds']
            # Handle the case where action in ('import', 'import_continuation').
            if action in ('import', 'import_continuation'):
                # Handle the case where action == 'import_continuation'.
                if action == 'import_continuation':
                    # Collect path in mixes.
                    mixes.add(path, local(audio), duration, label='续写片段 · 本地测试')
                else:
                    # Collect path in mixes.
                    mixes.add(path, local(audio), duration)
                return
            # Use next to compute row.
            row = next(r for r in model.mixes if r['id'] == ident)
            # Choose original based on action != 'restore'.
            original = mixes.interval(a, b, duration) if action != 'restore' else ()
            # Choose selected based on action != 'restore'.
            selected = mixes.interval(c, d, row['duration']) if action != 'restore' else ()
            # Merge these entries into mixes.
            mixes.update(path, ident, action, original, selected)
        # Task.
        self.task('保存独立音频候选', lambda: publish(model.base, local(destination), change, model.source if model.duet else None),
                  lambda path: self.openProject(str(path)))

    @Slot(int, bool, bool)
    def listenTrial(self, index, focus, repeat):
        from .phrase_trial import trial_profile
        import wave
        # Exit early when self.busy or not self.model or self.gesture.
        if self.busy or not self.model or self.gesture:
            return
        try:
            if not self.model.trials or not -1 <= index < len(self.model.trials):
                raise ValueError('请选择已载入的试听版本')
            # Keep open on wave scoped to this block.
            with wave.open(self.model.trials[max(0,index)]['path'], 'rb') as clip:
                start, end = 0., clip.getnframes() / clip.getframerate()
            # Handle the case where focus.
            if focus:
                try:
                    start, end = trial_profile()['focus']
                except ValueError:
                    pass
            # Choose path based on index == -1.
            path = self.wav if index == -1 else self.model.trials[index]['path']
            resume = start
            # Handle the case where self.trial_audio and self.trial_audio[1:3] == (start, end).
            if self.trial_audio and self.trial_audio[1:3] == (start,end):
                # Prepare status for this step.
                status = self.player.status()
                # Divide to calculate t.
                t = status['position_ms']/1000
                # Handle the case where status['mode'] == 'playing' and start <= t < end - 0.08.
                if status['mode']=='playing' and start <= t < end-.08:
                    resume = t
            # Stop.
            self.stop()
            # Handle a missing player.
            if self.player is None:
                # Use windows player to compute player.
                self.player = WindowsPlayer()
            # Play recording on player.
            self.player.play_recording(path, resume, end)
            self.trial_audio = (path,start,end,repeat)
            self.playing = True
            # Choose message based on index == -1.
            self.message = '原录音参考' if index == -1 else '同琴色试听 · '+self.model.trials[index]['label']
            # Notify listeners of changed.
            self.changed.emit()
        except Exception as exc:
            # Fail.
            self.fail(exc)

    @Slot(str, int, str)
    def trialFile(self, action, index, url):
        from . import phrase_trial as trial, project_store as store
        model = self.model
        # Exit early when self.busy or not model.
        if self.busy or not model:
            return
        # Handle the case where model.dirty or model.piece != model.original.
        if model.dirty or model.piece != model.original:
            # Fail.
            self.fail('当前草稿已偏离打开时的版本，请另存重开并重新核对基准。')
            return
        # Stop.
        self.stop()
        # Use path to compute target.
        target = Path(QUrl(url).toLocalFile() if url.startswith('file:') else url)
        # Read rows from model.
        rows = model.trials
        # Read head from model.piece['version_id'].
        head = model.piece['version_id']
        def work():
            # Exit early when action == 'prepare' and (not rows).
            if action == 'prepare' and not rows:
                return trial.publish(model.base, target, trial.prepare)
            # Reject this input when not rows or not 0 <= index < len(rows).
            if not rows or not 0 <= index < len(rows):
                raise ValueError('请选择当前工程的试听版本')
            ident, baseline = rows[index]['id'], rows[0]['id']
            # Handle the case where action == 'midi'.
            if action == 'midi':
                # Reject this input when target.suffix.lower() not in ('.mid', '.midi').
                if target.suffix.lower() not in ('.mid','.midi'):
                    raise ValueError('请选择 MIDI 文件')
                # Use read version on store to compute piece.
                piece = store.read_version(model.base, ident)
                # Use render midi on store to compute data.
                data = store._render_midi(piece)
                from tempfile import TemporaryDirectory
                import os
                # Keep temporary directory scoped to this block.
                with TemporaryDirectory(dir=target.parent) as folder:
                    # Divide to calculate temp.
                    temp = Path(folder)/'version.mid'
                    # Write bytes on temp.
                    temp.write_bytes(data)
                    # Link on os.
                    os.link(temp,target)
                return target
            def change(path):
                # Use inspect project on store to compute info.
                info = store.inspect_project(path)
                # Reject this input when head != info['head'].
                if head != info['head']:
                    raise ValueError('基准版本过期')
                if action == 'restore' and head.startswith('adoption-') and model.piece.get('adoption',{}).get('plan',{}).get('source',{}).get('version_id') == baseline:
                    # Restore project on store.
                    store.restore_project(path, baseline, info['revision'])
                elif head != baseline:
                    raise ValueError('基准版本过期，请先回退到受保护基准。')
                elif action == 'adopt' and index:
                    # Restoring an earlier adoption retains its feedback and history.
                    from .candidate_adoption import adoption_plan, apply_adoption
                    # Use read version on store to compute parent.
                    parent = store.read_version(path)
                    # Use read version on store to compute candidate.
                    candidate = store.read_version(path,ident)
                    expected = apply_adoption(parent,candidate,adoption_plan(parent,candidate))['version_id']
                    if any(v['kind']=='adoption' and v['version_id']==expected for v in info['versions']):
                        # Restore project on store.
                        store.restore_project(path,expected,info['revision'])
                    else:
                        # Adopt candidate on store.
                        store.adopt_candidate(path, ident, info['revision'])
                elif action == 'feedback' and index and '测试' not in rows[index]['label']:
                    if any(r['label']==rows[index]['label']+'·测试疏版' for r in rows):
                        raise ValueError('本工程已有该版本的测试疏版')
                    # Revise on trial.
                    trial.revise(path, ident, baseline)
                else:
                    raise ValueError('请选择可用的候选和操作')
            return trial.publish(model.base,target,change)
        def done(path):
            # Handle the case where action == 'midi'.
            if action == 'midi':
                # Combine the values for message.
                self.message = '候选 MIDI 已导出 · '+str(path)
            else:
                # Open project.
                self.openProject(str(path))
        # Task.
        self.task('另存并核对局部候选',work,done)

    @Slot(float)
    def zoom(self, factor):
        # Exit early when not self.model or self.gesture.
        if not self.model or self.gesture:
            return
        self.manual_view = True
        # Take the largest value for duration.
        duration = max(.1, self.model.piece['duration_seconds'])
        # Divide to calculate center.
        center = (self.view_start+self.view_end)/2
        # Take the smallest value for span.
        span = min(duration, max(.5, (self.view_end-self.view_start)*factor))
        # Take the largest value for view start.
        self.view_start = max(0., min(duration-span, center-span/2))
        # Combine the values for view end.
        self.view_end = self.view_start+span
        # Notify listeners of changed.
        self.changed.emit()

    @Slot(float)
    def pan(self, fraction):
        # Handle the case where self.model and (not self.gesture).
        if self.model and not self.gesture:
            self.manual_view = True
            # Subtract to find span.
            span = self.view_end-self.view_start
            # Take the largest value for view start.
            self.view_start = max(0., min(self.model.piece['duration_seconds']-span,
                                         self.view_start+fraction*span))
            # Combine the values for view end.
            self.view_end = self.view_start+span
            # Notify listeners of changed.
            self.changed.emit()

    @Slot(bool)
    def reduceMotion(self, enabled):
        self.reduced = enabled
        # Mkdir on parent.
        self.settings_path.parent.mkdir(parents=True, exist_ok=True)
        # Write text on settings path.
        self.settings_path.write_text(json.dumps(dict(reducedMotion=enabled)), encoding='utf8')
        # Notify listeners of changed.
        self.changed.emit()

    @Slot()
    def pitchZoom(self):
        # Exit early when self.gesture.
        if self.gesture:
            return
        # Handle the case where self.pitch_window.
        if self.pitch_window:
            self.pitch_window = None
        else:
            n = self.state['selected']
            # Choose center based on n.
            center = n['pitch'] if n else (self.state['low']+self.state['high'])//2
            # Take the largest value for low.
            low = max(0, min(103, center-12))
            self.pitch_window = (low, low+24)
        # Notify listeners of changed.
        self.changed.emit()

    @Slot(int)
    def panPitch(self, amount):
        # Handle the case where self.pitch_window and (not self.gesture).
        if self.pitch_window and not self.gesture:
            # Take the largest value for low.
            low = max(0, min(103, self.pitch_window[0]+amount))
            # Assemble the tuple for pitch window.
            self.pitch_window = (low, low+24)
            # Notify listeners of changed.
            self.changed.emit()

    @Slot()
    def dismissError(self):
        self.error = ''
        # Notify listeners of changed.
        self.changed.emit()

    @Slot(str, str, result=bool)
    def beginGesture(self, ident, kind):
        # Exit early when self.busy or self.gesture or (not self.model).
        if self.busy or self.gesture or not self.model:
            return False
        # Exit early when kind not in ('move', 'left', 'right', 'velocity').
        if kind not in ('move', 'left', 'right', 'velocity'):
            return False
        # Use next to compute note.
        note = next((n for n in self.model.piece['notes'] if n['id'] == ident), None)
        # Handle a missing note.
        if note is None:
            return False
        self.selected = ident
        # Handle the case where ident in protected_ids(self.model.piece).
        if ident in protected_ids(self.model.piece):
            self.message = '此音符已保护，不能修改'
            # Notify listeners of changed.
            self.changed.emit()
            return False
        # Stop.
        self.stop()
        # Snapshot gesture as a dict.
        self.gesture = dict(kind=kind, note=deepcopy(note), valid=True,
                            pitches=(self.state['low'], self.state['high']))
        # Use deepcopy to compute preview.
        self.preview = deepcopy(note)
        self.error = ''
        # Notify listeners of changed.
        self.changed.emit()
        return True

    # Update gesture.
    @Slot(float, float)
    def updateGesture(self, delta_seconds, delta_value):
        g = self.gesture
        if not g or 'note' not in g or not all(map(math.isfinite, (delta_seconds, delta_value))):
            return
        n = g['note']; p = deepcopy(n)
        # Take the largest value for duration.
        duration = max(self.model.piece['duration_seconds'], n['end'])
        # Take the smallest value for minimum.
        minimum = min(.01, n['end']-n['start'])
        # Handle the case where g['kind'] == 'left'.
        if g['kind'] == 'left':
            # Take the largest value for p['start'].
            p['start'] = max(0., min(n['end']-minimum, n['start']+delta_seconds))
        elif g['kind'] == 'right':
            # Take the smallest value for p['end'].
            p['end'] = min(duration, max(n['start']+minimum, n['end']+delta_seconds))
        elif g['kind'] == 'move':
            # Take the largest value for delta.
            delta = max(-n['start'], min(duration-n['end'], delta_seconds))
            p['start'], p['end'] = n['start']+delta, n['end']+delta
            # Take the largest value for p['pitch'].
            p['pitch'] = max(0, min(127, n['pitch']+round(delta_value)))
        else:
            # Take the largest value for p['velocity'].
            p['velocity'] = max(1, min(127, n['velocity']+round(delta_value)))
        # Index the selected entries as changes.
        changes = {k:p[k] for k in ('start','end','pitch','velocity') if n[k] != p[k]}
        try:
            # Handle the case where changes.
            if changes:
                # Use apply correction to compute revised.
                revised = apply_correction(self.model.piece, dict(version='1', kind='transcription_correction',
                    source=source_reference(self.model.piece), operations=[dict(
                        op='update', note_id=n['id'], set=changes, reason='拖动预览校验')]))
                # Validate midi export.
                validate_midi_export(revised)
            g['valid'] = True
            self.preview = p
            self.message = f"{note_name(p['pitch'])} · {p['start']:.3f}–{p['end']:.3f} 秒 · 力度 {p['velocity']} · 松开提交 / Esc 取消"
        except ValueError as exc:
            g['valid'] = False
            # Combine the values for message.
            self.message = '此位置无法提交（保护约束或 MIDI 冲突）：' + str(exc)
        # Notify listeners of changed.
        self.changed.emit()

    @Slot(str, result=bool)
    def beginRange(self, edge):
        if not self.model or self.busy or self.gesture or edge not in ('left','right','move'):
            return False
        # Snapshot gesture as a dict.
        self.gesture = dict(kind='range', edge=edge, start=self.view_start, end=self.view_end,
                            manual=self.manual_view)
        self.manual_view = True
        # Notify listeners of changed.
        self.changed.emit()
        return True

    # Update range.
    @Slot(float)
    def updateRange(self, delta):
        # Read g from self.
        g = self.gesture
        # Exit early when not g or g['kind'] != 'range' or (not math.isfinite(delta)).
        if not g or g['kind'] != 'range' or not math.isfinite(delta):
            return
        # Take the largest value for duration.
        duration = max(.1, self.model.piece['duration_seconds'])
        # Take the smallest value for minimum.
        minimum = min(.1, duration)
        a,b = g['start'],g['end']
        # Handle the case where g['edge'] == 'left'.
        if g['edge'] == 'left':
            # Take the largest value for view start.
            self.view_start = max(0., min(b-minimum, a+delta))
        elif g['edge'] == 'right':
            # Take the smallest value for view end.
            self.view_end = min(duration, max(a+minimum, b+delta))
        else:
            # Take the largest value for delta.
            delta = max(-a, min(duration-b, delta))
            self.view_start, self.view_end = a+delta, b+delta
        # Notify listeners of changed.
        self.changed.emit()

    @Slot()
    def commitGesture(self):
        g = self.gesture
        # Exit early when not g or g['kind'] == 'beat'.
        if not g or g['kind'] == 'beat':
            return
        # Read preview from self.
        preview = self.preview
        self.gesture, self.preview = None, {}
        # Handle the case where g['kind'] == 'range'.
        if g['kind'] == 'range':
            self.message = '视图范围已调整；仅影响显示，播放与另存仍为完整项目'
        elif g['valid']:
            # Index the selected entries as changes.
            changes = {k:preview[k] for k in ('start','end','pitch','velocity') if preview[k] != g['note'][k]}
            # Handle the case where changes.
            if changes:
                try:
                    # Edit on model.
                    self.model.edit(g['note']['id'], changes)
                    self.message = '拖动修改已提交 · 可撤销'
                    # Notify listeners of notes changed.
                    self.notesChanged.emit()
                except ValueError as exc:
                    # Fail.
                    self.fail(exc)
        # Notify listeners of changed.
        self.changed.emit()

    @Slot()
    def cancelGesture(self):
        g = self.gesture
        # Exit early when no g.
        if not g:
            return
        # Handle the case where g['kind'] == 'range'.
        if g['kind'] == 'range':
            self.view_start,self.view_end = g['start'],g['end']
            # Read manual view from g['manual'].
            self.manual_view = g['manual']
        self.gesture,self.preview = None,{}
        self.message = '已取消拖动，数据未修改'
        # Notify listeners of changed.
        self.changed.emit()

    @Slot()
    def escape(self):
        # Handle the case where self.gesture.
        if self.gesture:
            # Cancel gesture.
            self.cancelGesture()
        else:
            # Stop.
            self.stop()

    # Close.
    def close(self):
        # Stop on timer.
        self.timer.stop()
        # Handle the case where self.suno_check.state() != QProcess.NotRunning.
        if self.suno_check.state() != QProcess.NotRunning:
            # Kill on suno check.
            self.suno_check.kill()
            # Wait for finished on suno check.
            self.suno_check.waitForFinished(2000)
        # Shutdown on pool.
        self.pool.shutdown(wait=True)
        # Process each storage.
        for storage in (self.remeter_storage,self.meter_handoff[3] if self.meter_handoff else None):
            # Use the available storage.
            if storage is not None:
                try: storage.cleanup()
                except OSError: pass
        # Close on materials.
        self.materials.close()
        try:
            # Handle the case where self.player.
            if self.player:
                # Close on player.
                self.player.close()
        finally:
            # Clear score.
            self.clear_score()
            # Handle the case where self.model.
            if self.model:
                # Close on model.
                self.model.close()


def main():
    # Divide to calculate log.
    log = ROOT / '.cache' / 'qt-workspace.log'
    # Mkdir on parent.
    log.parent.mkdir(parents=True, exist_ok=True)
    def qt_message(kind, context, message):
        # Keep open on log scoped to this block.
        with log.open('a', encoding='utf8') as output:
            # Write on output.
            output.write(message+'\n')
    # Q install message handler.
    qInstallMessageHandler(qt_message)
    # Use qgui application to compute app.
    app = QGuiApplication(sys.argv)
    # Set application name on app.
    app.setApplicationName('Piano 钢琴工作区')
    # Set font on app.
    app.setFont(QFont('Microsoft YaHei UI', 10))
    # Set style on qquick style.
    QQuickStyle.setStyle('Basic')
    from .workspace_instance import WorkspaceInstance, register_file_type, workspace_build
    legacy = '--legacy' in sys.argv
    # Choose entry based on legacy.
    entry = 'LegacyWorkspace.qml' if legacy else 'Workspace.qml'
    # Use next to compute path.
    path = next((str(Path(arg).resolve()) for arg in sys.argv[1:] if arg.lower().endswith('.piano')), '')
    # Use workspace instance to compute instance.
    instance = WorkspaceInstance(ROOT, workspace_build(ROOT, entry))
    # Exit early when not instance.acquire(path).
    if not instance.acquire(path):
        return
    # Connect on about to quit.
    app.aboutToQuit.connect(instance.close)
    # Register file type.
    register_file_type(ROOT)
    # Use workspace bridge to compute bridge.
    bridge = WorkspaceBridge()
    # Use qqml application engine to compute engine.
    engine = QQmlApplicationEngine()
    bridge.engine = engine
    # Handle the case where no legacy.
    if not legacy:
        # Apply on locale.
        bridge.locale.apply(bridge.language, engine)
    # Set context property.
    engine.rootContext().setContextProperty('workspace', bridge)
    # Set context property.
    engine.rootContext().setContextProperty('materials', bridge.materials)
    # Load on engine.
    engine.load(QUrl.fromLocalFile(str(Path(__file__).with_name('qml') / entry)))
    # Handle the case where not engine.rootObjects().
    if not engine.rootObjects():
        # Close on bridge.
        bridge.close()
        raise SystemExit(1)
    win = engine.rootObjects()[0]
    def activate(request):
        from PySide6.QtCore import Qt
        # Handle the case where win.windowState() == Qt.WindowMinimized.
        if win.windowState() == Qt.WindowMinimized:
            # Show normal on win.
            win.showNormal()
        # Raise on win.
        win.raise_()
        # Request activate on win.
        win.requestActivate()
        # Handle the case where request.
        if request:
            # Notify listeners of external open.
            bridge.externalOpen.emit(request)
    # Connect on requested.
    instance.requested.connect(activate)
    # Handle the case where path.
    if path:
        # Single shot on qtimer.
        QTimer.singleShot(0, lambda: bridge.openProject(path))
    # Connect on about to quit.
    app.aboutToQuit.connect(bridge.close)
    # Exec on app.
    app.exec()
    # Destroy QML bindings while their Python context objects are still alive.
    import shiboken6
    bridge.engine = None
    # Delete on shiboken6.
    shiboken6.delete(engine)


# Handle the case where __name__ == '__main__'.
if __name__ == '__main__':
    # Main.
    main()
