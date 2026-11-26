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



class WorkspaceBridge(QObject):
    changed = Signal()
    separatedTracksReady = Signal(str, "QVariantList")
    separationProgress = Signal(str,str,int,int)
    projectOpened = Signal()
    meterCopyOpening = Signal(str, str)
    externalOpen = Signal(str)
    libraryChanged = Signal()

    @Property('QVariantList', notify=libraryChanged)
    def recentProjects(self):
        return self.library.entries()

    @Slot()
    def refreshLibrary(self):
        self.libraryChanged.emit()

    @Slot(str)
    def forgetProject(self, path):
        try:
            self.library.update([path])
            self.refreshLibrary()
        except OSError as exc:
            self.fail(exc)

    languageChanged = Signal()

    @Property(str, notify=languageChanged)
    def language(self):
        return self.locale.code

    @Slot(str)
    def setLanguage(self, code):
        self.locale.apply(code, self.engine)
        self.languageChanged.emit()
        self.materials.changed.emit()
        self.changed.emit()

    notesChanged = Signal()
    positionChanged = Signal()

    def __init__(self):
        super().__init__()
        # QML bindings can query the same map dozens of times per notification.
        # Connect before QML so every observer sees the new snapshot on change.
        # This is display state only; operation gates read live state directly.
        self._state_snapshot = None
        self.changed.connect(self._invalidate_state_snapshot)
        self.locale = WorkspaceLanguage()
        self.engine = None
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
        self.separationProgress.connect(self._updateSeparationProgress)
        self.separation_quote = None
        self.separation_provider = None
        self.suno_check = QProcess(self)
        self.suno_status = ''
        self.prepared_cover = None
        self.cover_balance = ''
        self.suno_check.readyReadStandardOutput.connect(self.suno_progress)
        self.suno_check.finished.connect(self.suno_finished)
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
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.future = None
        self.callback = None
        from .qt_materials import MaterialsBridge
        self.materials = MaterialsBridge(self)
        self.settings_path = ROOT / '.cache' / 'qt-workspace.json'
        try:
            self.reduced = bool(json.loads(self.settings_path.read_text('utf8')).get('reducedMotion', False))
        except (OSError, ValueError):
            self.reduced = False
        self.timer = QTimer(self)
        self.timer.setInterval(40)
        self.timer.timeout.connect(self.tick)
        self.timer.start()

    @Slot()
    def _invalidate_state_snapshot(self):
        self._state_snapshot = None

    @Property('QVariantMap', notify=changed)
    def state(self):
        if self._state_snapshot is None:
            self._state_snapshot = self._build_state()
        return self._state_snapshot

    def _build_state(self):
        piece = self.model.piece if self.model else None
        selected = next((n for n in piece['notes'] if n['id'] == self.selected), {}) if piece else {}
        locks = protected_ids(piece) if piece else set()
        pitches = [n['pitch'] for n in piece['notes']] if piece else []
        low = max(0, min(pitches or [48])-2)
        high = min(127, max(pitches or [72])+2)
        if self.pitch_window:
            low, high = self.pitch_window
        if self.gesture and 'pitches' in self.gesture:
            low, high = self.gesture['pitches']
        if self.preview:
            selected = self.preview
        current_score = self.score_is_current()
        doc = self.model.review if piece and self.local_mode else None
        requirements = local_notation.review_requirements(piece, doc) if doc else {}
        score_issue = local_notation.describe_requirements(requirements) if doc else self.score_issue()
        cover = suno_api_io.project_order(self.model)
        cover_state = suno_api_io.order_state(cover) if cover else 'unavailable'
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
        if not self.model:
            return []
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
        self.materials.stop()

    @Property(float, notify=positionChanged)
    def position(self):
        return self._position

    def fail(self, exc):
        self.error = str(exc)
        self.message = '操作未完成；当前项目和草稿已保留。'
        self.changed.emit()

    def task(self, label, work, callback):
        if self.busy:
            return
        self.busy = True
        self.error = ''
        self.task_label = label
        self.started = time.monotonic()
        self.elapsed = 0
        self.callback = callback
        self.future = self.pool.submit(work)
        self.changed.emit()

    def tick(self):
        if self.future:
            if self.future.done():
                future, cb = self.future, self.callback
                self.future = self.callback = None
                self.busy = False
                try:
                    cb(future.result())
                except Exception as exc:
                    self.fail(exc)
                self.changed.emit()
            else:
                elapsed = int(time.monotonic() - self.started)
                if elapsed != self.elapsed:
                    self.elapsed = elapsed
                    self.changed.emit()
        if self.player and not self.busy:
            try:
                status = self.player.status()
                playing = status['mode'] == 'playing'
                if self.trial_audio:
                    path, start, end, repeat = self.trial_audio
                    if not playing and repeat:
                        self.player.play_recording(path, start, end)
                        playing = True
                    elif not playing:
                        self.trial_audio = None
                if playing and not self.score_playback and not self.mix_playing:
                    offset = self.model.binding['start_seconds'] if self.source == 'recording' else 0
                    self._position = max(0., status['position_ms']/1000 - offset)
                    if self.phrase_play_start is not None:
                        self._position = self.phrase_play_start + status['position_ms']/1000
                    if self.phrase_play_start is None and not self.manual_view and not self.gesture and not self.view_start <= self._position <= self.view_end:
                        span = self.view_end-self.view_start
                        self.view_start = max(0., min(self.model.piece['duration_seconds']-span, self._position))
                        self.view_end = self.view_start+span
                        self.changed.emit()
                    self.positionChanged.emit()
                if playing and self.track_playing and self.duet_play is None:
                    offset = self.model.binding['start_seconds'] if self.track_playing == 'original' else 0.
                    self._position = status['position_ms']/1000-offset
                    self.positionChanged.emit()
                if playing and self.duet_play is not None:
                    self._position = self.duet_play + status['position_ms']/1000
                    self.positionChanged.emit()
                if playing != self.playing:
                    self.playing = playing
                    if not playing:
                        self.phrase_play_start = None
                    self.message = '局部试听 · 原录音与拍点' if self.phrase_play_start is not None else '正在试听原录音' if playing and self.source == 'recording' else '正在试听钢琴 MIDI' if playing else '播放已停止'
                    if self.score_playback:
                        self.message = '正在试听当前谱面' if playing else '谱面试听已结束'
                        if not playing:
                            self.player.stop()
                            self.score_playback = False
                    self.changed.emit()
            except Exception as exc:
                self.stop()
                self.fail(exc)

    @Slot(str)
    def openProject(self, url):
        self.openRelocated(url, '')

    @Slot(str, str)
    def openRelocated(self, url, old_path):
        if self.busy:
            return
        self.cancelGesture()
        self.stop()
        path = QUrl(url).toLocalFile() if url.startswith('file:') else url
        def loaded(model):
            try:
                self.library.remember(model, model.source, old_path)
            except OSError:
                model.close()
                raise
            previous = self.model
            self.last_midi = None
            self.clear_score()
            self.model = model
            self.prepared_cover = None
            self.stem_proof, self.stem_ready, self.stem_usable, self.stem_has_grid = '', 0, 0, False
            self.stem_check, self.stem_setup_error = {}, ''
            self.duet_pages = {}
            self.readable_duet_original = None
            self.duet_issue = ''
            self.duet_track_issues = {}
            self.duet_audio_cache = None
            if self.remeter_storage is not None:
                try: self.remeter_storage.cleanup()
                except OSError: pass
                self.remeter_storage = None
            if self.meter_handoff is not None:
                target, ident, meter, storage, prepared, pages, issues, full = self.meter_handoff
                self.meter_handoff = None
                if (model.source.resolve()==target.resolve() and (model.duet or {}).get('candidate')==ident
                        and model.duet.get('meter')==meter):
                    self.remeter_storage = storage
                    self.duet_folder, self.duet_full = prepared, full
                    self.duet_pages, self.duet_track_issues = pages, issues
                    self.duet_signature = self.scoreSignature()
                else:
                    storage.cleanup()
            self.local_mode = bool(model.review) and not model.full_review
            self.review_revision = 0
            self.selected = ''
            self.pitch_window = None
            self.manual_view = False
            self.wav, self.peaks, self.audio_duration = None, [], 0.
            self.view_start, self.view_end = 0., max(.1, min(12., model.piece['duration_seconds']))
            self._position = 0.
            self.positionChanged.emit()
            self.notesChanged.emit()
            self.message = '已打开 · 原工程只读，修改请另存'
            self.track_peaks = {}
            self.readContinuations()
            self.refreshLibrary()
            self.separation_state = {}
            self.separation_quote = None
            self.stem_preview = {}
            from .suno_stems import attach_legacy_ids
            attach_legacy_ids(model)
            self.projectOpened.emit()
            if previous:
                previous.close()
            self.task('读取录音波形', lambda: self.prepareWaves(model), self.audioLoaded)
        self.task('打开项目', lambda: WorkspaceModel(path), loaded)

    @staticmethod
    def prepareWaves(model):
        import numpy as np
        import soundfile as sf
        preview = audio_preview(model)
        peaks = {}
        for row in model.mixes:
            try:
                with sf.SoundFile(row['path']) as stream:
                    size = max(1, math.ceil(len(stream)/768))
                    peaks[row['id']] = [float(np.max(np.abs(block))) for block in
                                        stream.blocks(blocksize=size, dtype='float32') if block.size]
            except (RuntimeError, OSError, ValueError):
                # A damaged candidate must not discard the original or other waveforms.
                peaks[row['id']] = []
        doc = model.duet or {}
        if doc and doc.get('schema') != 'candidate-stems-v1':
            for role in ('piano','violin'):
                try:
                    with sf.SoundFile(doc['tracks'][role]['path']) as stream:
                        a, b = (round(t * stream.samplerate) for t in (doc['beats'][0],doc['beats'][-1]))
                        stream.seek(a)
                        data = stream.read(b-a, dtype='float32', always_2d=True)
                        peaks[role] = [float(np.max(np.abs(block))) for block in np.array_split(data, min(768,len(data)))]
                except (RuntimeError, OSError, ValueError):
                    peaks[role] = []
            if peaks['piano'] and peaks['violin']:
                # A file can go away between the per-stem reads and this combined read.
                from .duet_review import read_audio
                left, right = doc['beats'][0], doc['beats'][-1]
                try:
                    mix = sum(read_audio(doc['tracks'][role], left, right)[0] for role in ('piano','violin'))
                    peaks['ensemble'] = [float(np.max(np.abs(b)))
                                         for b in np.array_split(mix, min(len(mix), 768))] if mix.size else []
                except (RuntimeError, OSError, ValueError):
                    peaks['ensemble'] = []
        return preview, peaks

    def audioLoaded(self, result):
        result, self.track_peaks = result
        self.wav, self.peaks, self.audio_duration = result
        self.message = '就绪 · 原工程只读'
        if self.model.piece.get('keyboard_draft'):
            if not self.model.keyboard_review or self.model.keyboard_review['bars']:
                self.generateFullDraft()

    @Slot(str)
    def selectNote(self, ident):
        if not self.busy and not self.gesture:
            self.selected = ident
            self.changed.emit()

    @Slot(int)
    def adjacentNote(self, direction):
        if not self.model or not self.model.piece['notes'] or self.busy or self.gesture:
            return
        ids = [n['id'] for n in self.model.piece['notes']]
        index = ids.index(self.selected) if self.selected in ids else (-1 if direction > 0 else len(ids))
        self.selectNote(ids[max(0, min(len(ids)-1, index+direction))])
        note = self.state['selected']
        if not self.view_start <= note['start'] <= self.view_end:
            self.view_start = max(0., note['start']-1)
            self.view_end = min(self.model.piece['duration_seconds'], self.view_start+12)
            self.changed.emit()

    @Slot(str, str, str, str)
    def editSelected(self, pitch, start, end, velocity):
        if not self.model or not self.selected or self.busy or self.gesture:
            return
        try:
            note = self.state['selected']
            values = dict(pitch=int(pitch), start=float(start), end=float(end), velocity=int(velocity))
            # Formatting is display-only: applying a pitch edit must not quantize time.
            for key, entered in [('start', start), ('end', end)]:
                if entered == format(note[key], '.4f'):
                    values[key] = note[key]
            changes = {k:v for k,v in values.items() if note[k] != v}
            if not changes:
                return
            if values['end']-values['start'] < min(.01, note['end']-note['start'])-1e-12:
                raise ValueError('时值不得短于 10 毫秒（更短原音允许保留原时值）')
            self.stop()
            self.model.edit(self.selected, changes)
            self.error = ''
            self.message = '音符已修改 · 尚未另存'
            self.notesChanged.emit()
            self.changed.emit()
        except Exception as exc:
            self.fail(exc)

    @Slot(int)
    def transpose(self, semitones):
        n = self.state['selected']
        if n:
            self.editSelected(str(n['pitch']+semitones), str(n['start']), str(n['end']), str(n['velocity']))

    @Slot()
    def undo(self):
        self.history(False)

    @Slot()
    def redo(self):
        self.history(True)

    def history(self, redo):
        if self.model and not self.busy:
            if self.gesture:
                self.cancelGesture()
                return
            self.stop()
            review_changed = self.model.redo() if redo else self.model.undo()
            if review_changed:
                self.review_revision += 1
            self.error = ''
            self.message = '已重做' if redo else '已撤销'
            self.notesChanged.emit()
            self.changed.emit()

    @Slot(result=QUrl)
    def suggestedMidi(self):
        if not self.model:
            return QUrl()
        source = self.model.saved_path or self.model.source
        stem = source.stem + '-演奏'
        target = source.with_name(stem + '.mid')
        sequence = 2
        while target.exists():
            target = source.with_name(f'{stem}-{sequence}.mid')
            sequence += 1
        return QUrl.fromLocalFile(str(target))

    @Slot(str)
    def exportMidi(self, url):
        if not self.model or self.busy or not url:
            return
        if self.gesture:
            self.fail('请先松开鼠标提交拖动，或按 Esc 取消。')
            return
        path = QUrl(url).toLocalFile() if url.startswith('file:') else url
        self.last_midi = None
        self.task('导出 MIDI', lambda: self.model.export_midi(path), self.midiExported)

    def midiExported(self, path):
        self.last_midi = path
        self.message = 'MIDI 已导出 · ' + path.name

    def clear_score(self):
        if self.score:
            self.score.folder.cleanup()
            self.score = None

    def score_is_current(self):
        return bool(self.model and self.score and self.score_revision == self.review_revision
                    and self.score.version == self.model.piece['version_id'])

    def full_sections(self):
        m = self.model
        key = (m.piece, m.review, m.full_review)
        if self.full_cache_key is None or any(a is not b for a,b in zip(key,self.full_cache_key)):
            self.full_cache = full_score_review.build(*key)
            self.full_cache_key = key
        return self.full_cache

    def score_issue(self):
        if self.model and self.local_mode:
            return local_notation.issue(self.model.piece, self.model.review)
        if self.model and self.model.piece['notes']:
            return full_score_review.requirement(self.full_sections())
        return score_requirement(self.model.piece if self.model else None)

    @Slot(bool)
    def usePhrase(self, active):
        if not self.model or self.busy or self.gesture or active == self.local_mode:
            return
        if active and not self.model.review:
            end = self.model.piece['duration_seconds']
            if end <= 0:
                self.fail('当前工程没有可选乐句。')
                return
            self.model.review = local_notation.begin_review(self.model.piece)
        self.local_mode = active
        if self.score_playback:
            self.stop()
        self.review_revision += 1
        self.changed.emit()

    @Slot(str, str)
    def editPhrase(self, action, argument):
        if not self.model or not self.local_mode or self.busy or self.gesture:
            return
        error = self.editPhraseInline(action, argument)
        if error:
            self.fail(error)

    @Slot(str, str, result=str)
    def editPhraseInline(self, action, argument):
        if not self.model or not self.local_mode or self.busy or self.gesture:
            return '请先结束当前操作，再核对本段。'
        try:
            revised = local_notation.update(self.model.piece, self.model.review, action, json.loads(argument))
            if revised == self.model.review:
                if action == 'adopt_v3':
                    self.error = ''
                    self.message = '已核对 V3，23 音均已指定为旋律。'
                    self.changed.emit()
                return ''
            self.model.edit_review(revised)
            if self.score_playback:
                self.stop()
            self.review_revision += 1
            self.error = ''
            self.message = '局部谱面已确认，可生成五线谱' if action == 'confirm' else '局部记录已更新 · 另存项目可保留'
            if action == 'adopt_v3':
                self.message = '已采用 V3 旋律（23 音）· 可撤销'
            self.changed.emit()
        except (OSError, ValueError, KeyError, IndexError, TypeError) as exc:
            return status_text(str(exc))
        return ''

    @Slot(bool)
    def auditionPhrase(self, original):
        if not self.model or not self.local_mode or self.busy or self.gesture or not self.wav:
            return
        self.stop()
        doc = deepcopy(self.model.review)
        start = local_notation.bounds(doc)[0]
        if original and not doc.get('original_beats'):
            self.fail('当前工程没有原 B 拍点。')
            return
        path = Path(self.model.temp.name) / 'phrase-click.wav'
        def start_clip(duration):
            if self.player is None:
                self.player = WindowsPlayer()
            self.player.play_recording(path, 0., duration)
            self.phrase_play_start = start
        self.task('准备局部录音与拍点', lambda: local_notation.click_audio(
            self.wav, self.model.binding, doc, path, original), start_clip)

    @Slot(int, result=bool)
    def beginBeatDrag(self, index):
        if (self.busy or self.gesture or not self.local_mode or not self.model
                or not 0 <= index < len(self.model.review['beats'])):
            return False
        self.gesture = dict(kind='beat', index=index)
        self.changed.emit()
        return True

    @Slot(float)
    def finishBeatDrag(self, seconds):
        if not self.gesture or self.gesture['kind'] != 'beat':
            return
        index = self.gesture['index']
        self.gesture = None
        if seconds != self.model.review['beats'][index]:
            self.editPhrase('move', json.dumps([index,seconds]))
        self.changed.emit()

    @Slot(int,str,str,result=str)
    def editFullReview(self,index,action,text):
        if self.busy or self.gesture or self.local_mode or not self.model:
            return tr('请等待当前操作结束。')
        try:
            if action == 'notes':
                # Only the editable hand column is localized; IDs, voices and comments
                # may contain user text. The notation model keeps its native input.
                import re
                text = re.sub(r'^(\s*\S+\s+)(Left|Right)(?=\s)', lambda m:
                              m[1] + {'Left':'左','Right':'右'}[m[2]], text, flags=re.MULTILINE)
            revised = full_score_review.update(self.model.piece,self.model.full_review,
                                               self.full_sections(),index,action,text)
            if revised != self.model.full_review:
                self.stop()
                self.model.edit_full_review(revised)
                self.review_revision += 1
                self.message = '全曲听审记录已更新 · 可撤销或另存工程'
                self.changed.emit()
            return ''
        except (ValueError, KeyError, TypeError) as exc:
            return status_text(str(exc))

    @Slot(int,bool,str)
    def auditionFullSection(self,index,clicks,text):
        if self.busy or self.gesture or self.local_mode or not self.model or not self.wav:
            return
        sections = self.full_sections()
        if not 0 <= index < len(sections):
            return
        section = sections[index]
        start,end = section['start'],section['end']
        self.stop()
        def prepare():
            if clicks and section['nativeGrid']:
                from .time_grid import TimeGrid
                clock = TimeGrid(self.model.piece['time_grid'])
                points = []
                for bar in range(0 if clock.grid['pickup_quarters'] else 1, 100000):
                    t = clock.position_to_seconds(bar,1)
                    if t >= end:
                        break
                    meter = next(m for m in reversed(clock.meters) if m['bar'] <= max(1,bar))
                    for i in range(meter['numerator']):
                        try:
                            beat = clock.position_to_seconds(bar,i+1)
                        except ValueError:
                            break
                        if start <= beat < end:
                            points.append((beat,bar and not i))
            else:
                points = full_score_review.parse_beats(text,start,end) if clicks else []
            doc = dict(beats=[t for t,m in points],bars=[],accents=[t for t,m in points if m],
                       range_seconds=[start,end],start=0,end=len(points)-1)
            path = Path(self.model.temp.name)/'full-section.wav'
            duration = local_notation.click_audio(self.wav,self.model.binding,doc,path)
            return path,duration
        def play(result):
            self.player = self.player or WindowsPlayer()
            self.player.play_recording(result[0],0.,result[1])
            self.phrase_play_start = start
        self.task('准备分段试听',prepare,play)

    @Slot()
    def generateFullDraft(self):
        if self.busy or self.gesture or self.local_mode or not self.model:
            return
        self.stop()
        if self.model.piece.get('keyboard_draft'):
            from .keyboard_score import render
            from .duet_notation import keyboard_eligible
            model = self.model
            piece, review = model.piece, model.keyboard_review
            def engrave():
                if review:
                    return render(keyboard_meter.excerpt(piece, review), model.temp.name)
                return render(piece, model.temp.name, prefer_duet=keyboard_eligible(piece))
            self.task('排版键盘双谱表草稿', engrave, self.scoreGenerated)
            return
        if self.model.piece.get('cover_melody'):
            from .cover_melody import render
            self.task('排版改编旋律草稿',lambda: render(self.model.piece,self.model.temp.name),self.scoreGenerated)
            return
        piece, sections = self.model.piece,self.full_sections()
        self.task('排版全曲草稿',lambda: generate_full_score(piece,sections,self.model.temp.name,True, prefer_duet=not (self.model.review or self.model.full_review)),self.scoreGenerated)

    @Slot(str)
    def exportDraftXml(self,url):
        if self.busy or self.gesture or not self.score_is_current() or not self.score.draft:
            self.fail('请先生成当前版本的全曲草稿。')
            return
        path = QUrl(url).toLocalFile() if url.startswith('file:') else url
        label = '片段旋律草稿' if self.model.piece.get('cover_melody') else '全曲草稿'
        if self.model.keyboard_review:
            label = '局部钢琴谱'
        self.task('导出'+label,lambda: self.score.export(path,allow_draft=True),
                  lambda p: setattr(self,'message','已导出'+label+' · '+str(p)))

    @Slot()
    def generateScore(self):
        if self.busy or self.gesture or not self.model:
            return
        if (self.model.piece.get('cover_melody') or self.model.piece.get('keyboard_draft')) and not self.local_mode:
            self.generateFullDraft()
            return
        draft = self.model.piece
        issue = self.score_issue()
        if issue:
            self.fail(issue)
            return
        self.stop()
        if self.score_is_current() and not self.score.draft:
            current = self.score
            self.task('生成五线谱', lambda: current.shifted(current.offset), self.scoreGenerated)
            return
        if not self.local_mode and self.model.full_review:
            sections = self.full_sections()
            self.task('排版全曲钢琴谱',lambda: generate_full_score(draft,sections,self.model.temp.name,False),self.scoreGenerated)
            return
        review = deepcopy(self.model.review) if self.local_mode else None
        self.task('生成五线谱', lambda: generate_score(draft, self.model.temp.name, review), self.scoreGenerated)

    def scoreGenerated(self, score):
        self.clear_score()
        self.score = score
        self.score_revision = self.review_revision
        if score.draft and not score.pages:
            self.message = tr('草稿已生成，预览暂不可用。可导出 MusicXML。')
            return
        self.message = f'五线谱已生成 · {len(score.pages)} 页'

    @Slot(int)
    def setScoreOffset(self, offset):
        if self.busy or self.gesture or not self.score_is_current() or self.score.offset == offset:
            return
        self.stop()
        self.task('移调排版', lambda: self.score.shifted(offset), self.scoreGenerated)

    @Slot()
    def auditionScore(self):
        if self.busy or self.gesture or not self.score_is_current():
            return
        was_playing = self.score_playback
        self.stop()
        if was_playing:
            return
        def start(result):
            path, duration = result
            if self.player is None:
                self.player = WindowsPlayer()
            self.player.play_recording(path, 0., duration)
            self.score_playback = True
        self.task('准备谱面试听', self.score.audition, start)

    @Slot(result=QUrl)
    def suggestedMusicXml(self):
        if not self.model:
            return QUrl()
        source = self.model.saved_path or self.model.source
        suffix = '-局部单谱表' if self.local_mode else '-钢琴谱'
        if self.score_is_current() and self.score.draft:
            suffix = '-全曲草稿'
        if self.score_is_current() and self.score.offset:
            suffix += f'{self.score.offset:+d}半音'
        return QUrl.fromLocalFile(str(source.with_name(source.stem + suffix + '.musicxml')))

    @Slot(str)
    def exportMusicXml(self, url):
        if self.busy or not self.model or not url:
            return
        if self.gesture:
            self.fail('请先松开鼠标提交拖动，或按 Esc 取消。')
            return
        if not self.score_is_current():
            self.fail('请先为当前草稿生成五线谱。' + self.score_issue())
            return
        path = QUrl(url).toLocalFile() if url.startswith('file:') else url
        def exported(destination):
            self.message = 'MusicXML 已导出 · ' + str(destination)
        self.task('导出 MusicXML', lambda: self.score.export(path), exported)

    @Slot(str)
    def saveAs(self, url):
        if self.model and not self.busy and not self.gesture:
            self.stop()
            path = QUrl(url).toLocalFile() if url.startswith('file:') else url
            self.task('校验并另存项目', lambda: self.model.save_as(path), self.saved)

    def saved(self, path):
        self.message = '另存成功：' + str(path)
        try:
            self.library.remember(self.model, path)
            self.refreshLibrary()
        except OSError as exc:
            self.error = '工程已另存，最近项目记录更新失败。' + str(exc)

    @Slot(str)
    def setSource(self, source):
        if source in ('midi', 'recording') and not self.busy and not self.gesture:
            self.stop()
            self.source = source
            self.changed.emit()

    @Slot()
    def play(self):
        if not self.model or self.busy or self.gesture:
            return
        if self.playing:
            self.stop()
            return
        self.materials.stop()
        piece = deepcopy(self.model.piece)
        source = self.source
        def prepare():
            if source == 'midi':
                if not piece['notes']:
                    raise ValueError('项目没有音符，无法试听 MIDI')
                path = Path(self.model.temp.name) / 'audition.mid'
                write_audition_midi(piece, 0, piece['duration_seconds'], path)
                return path
            if not self.wav:
                raise ValueError('原录音尚未解码，暂不可播放')
            return self.wav
        def start(path):
            # MCI aliases are thread-local. Open, poll and close on the GUI thread;
            # MIDI serialization and audio decoding stay on the worker.
            if self.player is None:
                self.player = WindowsPlayer()
            if source == 'recording':
                binding = self.model.binding
                self.player.play_recording(path, binding['start_seconds'], binding['end_seconds'])
            else:
                from .midi_output import MidiSequence
                self.player.stop()
                self.player.midi_sequence = MidiSequence(path, self.player.device_id)
        self.task('准备试听', prepare, start)

    @Slot()
    def stop(self):
        self._stop_playback(notify=True)

    def _stop_playback(self, notify):
        if self.busy:
            return
        self.track_playing = ''
        self.duet_play = None
        self.materials.stop()
        self.trial_audio = None
        self.mix_playing = False
        if self.player:
            try:
                self.player.stop()
            except Exception as exc:
                self.fail(exc)
        self.playing = False
        self.phrase_play_start = None
        self.score_playback = False
        self.message = '播放已停止'
        if notify:
            self.changed.emit()

    def coverMode(self):
        # Action gates obtain a fresh result independent of presentation snapshots.
        if not self.model:
            return dict(state='no-project', key=False, audio=False)
        legacy = suno_api_io.project_order(self.model)
        return self._cover_mode(legacy, suno_api_io.order_state(legacy) if legacy else None)

    def _cover_mode(self, legacy, legacy_state):
        model=self.model
        if not model:
            return dict(state='no-project', key=False, audio=False)
        order, spec = (legacy_state, legacy) if legacy else project_cover.current(model)
        try:
            key=suno_api_io.key_path().is_file()
        except (OSError, KeyError):
            key=False
        whole=bool(self.wav and abs(float(model.binding['start_seconds'])) <= .025 and
                   abs(float(model.binding['end_seconds'])-self.audio_duration) <= .05)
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

    @Slot(str,result='QVariantMap')
    def prepareProjectCover(self,prompt):
        self.prepared_cover=None
        if not self.model or self.busy or self.gesture or self.model.dirty:
            return {}
        mode=self.coverMode()
        if mode['state']!='new' or not mode['audio'] or not mode['key'] or mode['legacy']:
            return {}
        try:
            snap=project_cover.capture(self.model,mode['name'],prompt,self.audio_duration)
        except (OSError, ValueError, KeyError) as exc:
            self.fail(exc)
            return {}
        token=uuid4().hex
        self.prepared_cover=(token,self.model,snap)
        return dict(token=token,name=mode['recordingName'] or snap['title'],format=snap['audio'].suffix.upper()[1:],
                    seconds=f"{snap['duration']:.2f}", size=f"{snap['size']/1024/1024:.2f}", prompt=snap['prompt'])

    @Slot()
    def copyCoverSupportReference(self):
        reference = self.coverMode().get('supportReference')
        if reference:
            QGuiApplication.clipboard().setText(reference)

    @Slot(str)
    def cancelProjectCover(self,token):
        if self.prepared_cover and self.prepared_cover[0]==token:
            self.prepared_cover=None

    @Slot(str)
    def approveProjectCover(self,token):
        prepared=self.prepared_cover
        if not prepared or prepared[0]!=token:
            return
        self.prepared_cover=None
        _,model,snap=prepared
        if self.model is not model or model.dirty or self.busy or self.gesture or self.coverMode()['state']!='new':
            self.fail('当前项目已改变，请重新确认扩写。')
            return
        self.stop()
        self.task('扩写',lambda:project_cover.execute(snap), self.coverComplete)

    def coverComplete(self,path):
        if Path(path).is_file():
            self.message='扩写候选已取回，尚未采用。'
        else:
            self.message='待取回扩写候选'

    @Slot()
    def recoverProjectCover(self):
        model=self.model
        if not model or self.busy or self.gesture or model.dirty:
            return
        legacy=suno_api_io.project_order(model)
        if legacy:
            if suno_api_io.order_state(legacy)=='accepted':
                self.runLocalCover(False)
            return
        state,spec=project_cover.current(model)
        mode=self.coverMode()
        if state!='accepted' or mode['loadedResult'] or not (mode['result'] or mode['key']):
            return
        self.stop()
        self.task('取回已受理扩写',lambda:project_cover.recover(spec),lambda path:self.openProject(str(path)))

    @Slot()
    def checkCoverBalance(self):
        from .suno_api_io import account_balance
        if self.busy:
            return
        self.cover_balance = ''
        def display(amounts):
            available, consumed = amounts
            self.cover_balance = f'可用余额 {available} 元 · 账户今日已消费 {consumed} 元'
        self.task('查询第三方测试账户余额', account_balance, display)

    @Slot(bool)
    def runLocalCover(self, approve_new=False):
        if self.busy or self.gesture or (self.model and self.model.dirty):
            return
        self.stop()
        cover = suno_api_io.project_order(self.model)
        if not cover:
            return
        self.task(cover.name + ' 标准 Cover · 查询并取回候选',
                  lambda: suno_api_io.run_cover(approve_new=approve_new, order_spec=cover),
                  lambda path: self.openProject(str(path)))

    @Slot()
    def previewCoverInput(self):
        from .suno_api_io import test_audio
        import wave
        if self.busy:
            return
        try:
            cover = suno_api_io.project_order(self.model)
            if not cover:
                return
            if self.model:
                path, duration = self.wav, self.audio_duration
                if not path:
                    raise ValueError('录音尚未就绪。')
            else:
                path = test_audio()
                with wave.open(str(path), 'rb') as clip:
                    duration = clip.getnframes() / clip.getframerate()
            self.stop()
            if self.player is None:
                self.player = WindowsPlayer()
            self.player.play_recording(path, 0., duration)
            self.trial_audio = (path, 0., duration, False)
            self.mix_playing = self.playing = True
            self.message = f'正在试听 {cover.name} 完整录音'
            self.changed.emit()
        except Exception as exc:
            self.fail(exc)

    @Slot()
    def checkSunoAccount(self):
        if self.suno_check.state() != QProcess.NotRunning:
            return
        self.suno_status = '正在核对官方授权服务…'
        python = Path(sys.executable).with_name('python.exe')
        self.suno_check.start(str(python), ['-X', 'utf8', str(ROOT/'scripts/inspect_suno_mcp.py')])
        self.changed.emit()

    def suno_progress(self):
        data = bytes(self.suno_check.readAllStandardOutput()).decode('utf8', errors='replace')
        if 'Waiting for account approval' in data:
            self.suno_status = '请在 Suno 官方网页批准读取账号和曲库。'
            self.changed.emit()

    def suno_error(self, error):
        self.suno_status = '无法启动或完成授权核查。'
        self.changed.emit()

    def suno_finished(self, code, status):
        if code == 0:
            self.suno_status = '已取得官方工具目录，Cover 用量与音频取回仍需核对。'
        else:
            detail = bytes(self.suno_check.readAllStandardError()).decode('utf8', errors='replace')
            if '/mcp: HTTP 401' in detail:
                self.suno_status = 'Suno 已返回授权，但 MCP 拒绝了凭证（401），未取得工具目录。'
            elif '10048' in detail:
                self.suno_status = '已有授权页等待处理。'
            else:
                self.suno_status = '官方授权核查未完成。'
        self.changed.emit()

    @Slot(str, str)
    def bindDuet(self, ident, url):
        from .duet_review import bind
        if self.busy or not self.model or self.model.dirty:
            return
        model = self.model
        row = next((r for r in model.mixes if r['id'] == ident), None)
        if not row:
            return
        profile = Path(QUrl(url).toLocalFile()) if url else model.source.parent/'双轨校对.json'
        self.stop()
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
        row = next((r for r in model.mixes if r['id']==ident),None)
        if row is None:
            raise ValueError('请选择已有的候选音频。')
        settings = json.loads(request)
        settings['grid'] = self._stemPath(settings.get('grid',''))
        for track in settings['tracks']:
            for key in ('path','midi'):
                track[key] = self._stemPath(track.get(key,''))
        return model,row,settings

    def _stemTask(self, label, work, ready):
        def run():
            try:
                return work(), ''
            except Exception as exc:
                return None, str(exc)
        def done(result):
            value, self.stem_setup_error = result
            if not self.stem_setup_error:
                ready(value)
        self.stem_check, self.stem_setup_error = {}, ''
        self.stem_proof, self.stem_ready, self.stem_usable, self.stem_has_grid = '', 0, 0, False
        self.task(label,run,done)

    @Slot(str, str)
    def validateStems(self, ident, request):
        from . import stem_setup
        if self.busy or not self.model:
            return
        try:
            model,row,settings = self._stemRequest(ident,request)
            def reviewed(result):
                profile,self.stem_check=result
                self.stem_proof=stem_setup.verified_profile(profile)
                self.stem_ready=sum('review' not in item for item in profile['tracks'])
                self.stem_usable=sum(stem_setup.audio_usable(item) for item in profile['tracks'])
                self.stem_has_grid=not profile.get('timing_pending',False)
            self._stemTask('检查分轨资料',lambda:stem_setup.prepare(row,model.duet,model.source,settings),reviewed)
        except (ValueError, TypeError, KeyError) as exc:
            self.stem_setup_error = str(exc)
            self.changed.emit()

    @Slot(str, str, str)
    def saveStems(self, ident, request, destination):
        from . import stem_setup
        if self.busy or self.gesture or not self.model:
            return
        if self.model.dirty or self.model.saved_path:
            self.stem_setup_error = '请先另存并重新打开当前工程。'
            self.changed.emit()
            return
        try:
            model,row,settings = self._stemRequest(ident,request)
            if not self.stem_proof or settings.get('proof') != self.stem_proof:
                raise ValueError('分轨文件或拍点已变化，请重新检查。')
            target = self._stemPath(destination)
            self._stemTask('保存分轨副本',lambda:stem_setup.save(model.source,row,model.duet,settings,target),
                           lambda result: self.openProject(str(result[0])))
        except (ValueError, TypeError, KeyError) as exc:
            self.stem_setup_error = str(exc)
            self.changed.emit()

    def _separation(self, ident):
        from . import suno_stems
        if self.busy or not self.model or self.model.dirty or self.model.saved_path:
            return None
        row = next((r for r in self.model.mixes if r["id"]==ident),None)
        source = suno_stems.Source.capture(row) if row else None
        if not source:
            return None
        service = suno_stems.Separation(suno_api_io.key_path().parent/"separation-orders",
                                       self.separation_provider or suno_stems.Provider())
        return self.model,source,service

    @Slot(str, bool)
    def checkSeparation(self, ident, confirm):
        context = self._separation(ident)
        if not context:
            return
        model,source,service = context
        quote,self.separation_quote = self.separation_quote,None
        if confirm and (not quote or quote[0] is not model or quote[1].source != source):
            return
        self.separation_state = dict(candidate=ident,status="checking")
        def work():
            return service.submit(source,quote[1]) if confirm else service.check(source)
        def apply(result):
            if self.model is not model:
                return
            state,raw = result
            self.separation_state = dict(candidate=ident,status=state)
            if state=="quote":
                self.separation_state["price"] = str(raw.amount)
                self.separation_quote = (model,raw)
            if state=="ready":
                self.separation_state["groups"] = [
                    dict(batch=g["batch"],version=g["version"],count=len(g["tracks"]),tracks=[dict(id=t["id"],label=t["label"],role=t["role"]) for t in g["tracks"]]) for g in raw]
        self._stemTask('查询当前候选的分轨',work,apply)

    @Slot(str)
    def checkLocalSeparation(self, ident):
        context = self._separation(ident)
        if not context:
            return
        model,source,service = context
        self.separation_quote = None
        self.separation_state = dict(candidate=ident,status="checking",local=True)
        def apply(groups):
            if self.model is model:
                self.separation_state = dict(candidate=ident,status="ready" if groups else "local-missing",local=True,
                    groups=[dict(batch=g["batch"],version=g["version"],count=len(g["tracks"]),
                    tracks=[dict(id=t["id"],label=t["label"],role=t["role"]) for t in g["tracks"]]) for g in groups])
        self._stemTask('\u68c0\u67e5\u672c\u5730\u5206\u8f68',lambda: service.local_groups(source),apply)

    @Slot(str, str, int, str)
    def previewSeparation(self, ident, batch, version, role):
        self._loadSeparated(ident,batch,version,role)

    @Slot(str, str, int)
    def fetchSeparation(self, ident, batch, version):
        self._loadSeparated(ident,batch,version,None)

    @Slot(str,str,int,int)
    def _updateSeparationProgress(self,ident,token,completed,total):
        current=self.separation_state
        if (not self.busy or current.get("candidate")!=ident or current.get("progressToken")!=token
                or current.get("total") not in (0,total) or not current.get("completed",0)<=completed<=total):
            return
        current["completed"],current["total"]=completed,total
        self.changed.emit()

    def _loadSeparated(self,ident,batch,version,role):
        context=self._separation(ident)
        if not context:
            return
        model,source,service=context
        if not (self.separation_state.get("candidate")==ident and any(
                g["batch"]==batch and g["version"]==version for g in self.separation_state.get("groups",[]))):
            return
        cache_only=bool(self.separation_state.get("local"))
        groups=self.separation_state["groups"]
        if role is not None and (len(groups)<2 or any(
                sum(t["role"]==role for t in g["tracks"])!=1 for g in groups)):
            return
        token=[batch,version,role] if role else None
        self.separation_state["previewRequest"]=token
        progress_id=uuid4().hex
        self.separation_state.update(progressToken=progress_id,completed=0,total=0)
        def progress(done,total):
            self.separationProgress.emit(ident,progress_id,done,total)
        def apply(tracks):
            if self.model is model:
                if role is None:
                    known = next(g for g in groups if g["batch"]==batch and g["version"]==version)
                    roles = dict((g["id"],g["role"]) for g in known["tracks"])
                    self.separatedTracksReady.emit(ident,[dict(t,role=roles.get(t["id"],"")) for t in tracks])
                elif self.separation_state.get("previewRequest")==token:
                    self.listenStem(tracks[0]["path"])
        path=service.folder/"tracks"/sha256((source.song+":"+batch+":"+str(version)).encode()).hexdigest()
        def work():
            try:
                return service.fetch(source,batch,version,path,preview_role=role,on_progress=progress,cache_only=cache_only)
            except Exception:
                raise ValueError('暂时取不回分轨。') from None
        self._stemTask('取回同版分轨',work,apply)

    @Slot()
    def cancelSeparationPreview(self):
        self.separation_state["previewRequest"]=None
        if self.track_playing=="stem-preview":
            self.stop()

    @Slot(str, result=bool)
    def isOpenProjectUrl(self, url):
        if not self.model or not url:
            return False
        try:
            return Path(self._stemPath(url)).resolve() == self.model.source.resolve()
        except (OSError, ValueError):
            return False

    @Slot(str)
    def listenStem(self, url):
        self._playStem(url, "", False)

    @Slot(str, str)
    def listenReviewedStem(self, url, ident):
        if self.playing and self.track_playing=="stem-preview" and self.stem_preview.get("track")==ident:
            self.stop()
            return
        self._playStem(url, ident, True)

    def _playStem(self, url, ident, adaptive):
        import soundfile as sf
        from .stem_setup import AUDIO_TYPES, audition_window
        if self.busy or not self.model:
            return
        self.stop()
        self.stem_preview=dict(track=ident)
        try:
            path=Path(self._stemPath(url))
            if path.suffix.lower() not in AUDIO_TYPES:
                raise ValueError("unsupported type")
            if adaptive:
                bounds=audition_window(path)
                if not bounds:
                    self.stem_preview["status"]="quiet"
                    self.changed.emit()
                    return
                start,end=bounds
            else:
                start,end=0.,min(15.,sf.info(path).duration)
            self.player=self.player or WindowsPlayer()
            self.player.play_recording(path,start,end)
            self.trial_audio=(path,start,end,False)
            self.mix_playing=self.playing=True
            self.track_playing='stem-preview'
            self._position=start
            self.stem_preview.update(start=start,end=end,status="range")
            self.positionChanged.emit()
            self.changed.emit()
        except (OSError,ValueError,RuntimeError):
            self.stem_preview["status"]="unavailable"
            if not adaptive:
                self.stem_setup_error='试听未能启动。'
            self.changed.emit()

    def _beatCandidate(self,ident):
        model=self.model
        if self.busy or not model or model.dirty or model.saved_path:
            return None
        doc=model.duet or {}
        row=next((r for r in model.mixes if r["id"]==ident),None)
        if not row or doc.get("candidate")!=ident or doc.get("schema")!="candidate-stems-v1":
            return None
        return model,row,doc

    @Slot()
    def cancelCandidateBeatReview(self):
        self.candidate_beat_token=""
        self.candidate_beat_preview=None
        self.candidate_beat_state={}
        if self.track_playing=="candidate-beat":
            self.stop()

    @Slot(str)
    def detectCandidateBeats(self,ident):
        from . import candidate_beat_review as beat
        item=self._beatCandidate(ident)
        if not item:
            return
        model,row,doc=item
        token=uuid4().hex
        self.candidate_beat_token=token
        self.candidate_beat_preview=None
        clock=doc.get("clock") or {}
        if clock.get("schema")==beat.SCHEMA and clock.get("status")=="user_confirmed":
            self.candidate_beat_state=dict(candidate=ident,status="saved",pulse=clock.get("first"))
            self.changed.emit()
            return
        self.candidate_beat_state=dict(candidate=ident,status="checking")
        def work():
            try:
                return beat.detect(row)
            except Exception:
                return dict(status="weak",bpm=None,pulse=None)
        def apply(result):
            if self.model is model and self.candidate_beat_token==token:
                self.candidate_beat_state.update(result)
        self.task('识别候选节拍',work,apply)

    @Slot(result=float)
    def candidateBeatTapPosition(self):
        if self.busy or not self.player or self.track_playing!="candidate-beat" or self.candidate_beat_state.get("previewWithClick") is not False:
            return -1.
        try:
            status=self.player.status()
            return float(status["position_ms"]) if status["mode"]=="playing" else -1.
        except (OSError, RuntimeError, ValueError, KeyError):
            return -1.

    @Slot(str,str,bool)
    def listenCandidateBeats(self,ident,config,clicks):
        from . import candidate_beat_review as beat
        item=self._beatCandidate(ident)
        if not item or self.candidate_beat_state.get("candidate")!=ident:
            return
        model,row,doc=item
        token=self.candidate_beat_token
        try:
            settings=json.loads(config)
            beat.parameters(row,settings,preview=True)
        except (ValueError,TypeError,AttributeError):
            self.candidate_beat_state["problem"]="settings"
            self.changed.emit()
            return
        self.stop()
        paths=tuple(Path(model.temp.name)/(token+("-click.wav" if c else "-dry.wav")) for c in (False,True))
        def apply(data):
            if self.model is not model or self.candidate_beat_token!=token:
                return
            if not data:
                self.candidate_beat_state["problem"]="playback"
                return
            length,start=data
            self.candidate_beat_preview=(config,data)
            self.candidate_beat_state.update(previewStart=start,previewWithClick=clicks,problem="")
            try:
                self.player=self.player or WindowsPlayer()
                path=paths[int(clicks)]
                self.player.play_recording(path,0.,length)
                self.trial_audio=(path,0.,length,False)
                self.track_playing="candidate-beat"
                self.mix_playing=self.playing=True
                self._position=0.
                self.positionChanged.emit()
            except (ValueError,OSError,RuntimeError):
                self.candidate_beat_state["problem"]="playback"
        if self.candidate_beat_preview and self.candidate_beat_preview[0]==config:
            apply(self.candidate_beat_preview[1]);self.changed.emit()
        else:
            def work():
                try:
                    return beat.render_review(row,settings,paths)
                except (ValueError,OSError,RuntimeError):
                    return None
            self.task('准备节拍对听',work,apply)

    @Slot(str,str,str)
    def saveCandidateBeats(self,ident,config,url):
        from . import candidate_beat_review as beat
        item=self._beatCandidate(ident)
        if not item or self.candidate_beat_state.get("candidate")!=ident:
            return
        model,row,doc=item
        token=self.candidate_beat_token
        target=self._stemPath(url)
        self.stop()
        def work():
            try:
                return beat.save_review(model.source,row,doc,json.loads(config),target),""
            except ValueError as exc:
                return None,"early" if str(exc)=="audible notes before reviewed start" else "settings"
            except OSError:
                return None,"destination"
        def apply(result):
            if self.model is not model or self.candidate_beat_token!=token:
                return
            path,problem=result
            if path:
                self.openProject(str(path))
            else:
                self.candidate_beat_state["problem"]=problem
        self.task('保存候选节拍',work,apply)

    def duetMidiParts(self):
        if not self.duet_pages:
            return []
        return [key for key in self.duet_pages
                if (self.duet_folder / key / (key + '.mid')).is_file()]

    def duetRows(self):
        doc = self.model.duet if self.model else None
        if doc and doc.get('schema') == 'candidate-stems-v1':
            from .candidate_score import score_rows
            rows = score_rows(doc,self.duet_pages,self.duet_track_issues,duet_only=True)
            for row in rows:
                if row['key']=='Ensemble':
                    row['label']=tr(row['label'])
                row['status']=score_status_text(row['status'])
            return rows
        if doc:
            from .candidate_score import piano_rows, solo_key
            rows = ([dict(key='Ensemble',label=tr('总谱'),status=self.duet_track_issues.get(
                            'Ensemble','各分轨经 DuET 记谱并对齐共同拍点。'))]
                    + piano_rows('Piano',tr('钢琴'),self.duet_pages,self.duet_track_issues)
                    + [dict(key='Piano',label=tr('钢琴')+' · DuET 对齐总谱',
                            status=self.duet_track_issues.get('Piano',
                                self.duet_track_issues.get(solo_key('Piano'),'DuET 钢琴声部，共同拍点。'))),
                       dict(key='Violin',label=tr('小提琴')+' · DuET',status=self.duet_track_issues.get(
                           'Violin','DuET 记谱，保持分轨乐器。'))])
            for row in rows:
                row['status']=score_status_text(row['status'])
            return rows
        return []

    @staticmethod
    def duetInputSignature(doc, project, full):
        dynamic = doc.get('schema') == 'candidate-stems-v1'
        paths = [Path(track[k]) for track in doc['tracks'].values()
                 for k in ('path','midi') if track.get(k)]
        if full and not dynamic:
            paths.append(project.with_suffix('.full-grid.json'))
        files = []
        for path in paths:
            resolved = path.resolve()
            try:
                st = resolved.stat()
            except (FileNotFoundError, PermissionError):
                if not dynamic:
                    raise
                files.append((resolved, None))
            else:
                files.append((resolved, st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns))
        return (project, tuple(doc['tracks']), json.dumps(doc, sort_keys=True, allow_nan=False), tuple(files))

    def scoreSignature(self):
        return self.duetInputSignature(self.model.duet, self.model.source, self.duet_full)

    @Slot(str, int, str)
    def saveScoreMeter(self, ident, meter, url):
        from tempfile import TemporaryDirectory
        from . import candidate_beat_review as beat, candidate_score, score_remeter, duet_review
        context=self._beatCandidate(ident)
        if context is None:
            return
        model,row,doc=context
        try:
            beat.same_bar_settings(doc,meter)
            self.refreshScore()
            if not self.duet_pages:
                return
            folder,signature,full = self.duet_folder,self.duet_signature,self.duet_full
            sources={key:folder/key/(key+'.musicxml') for key in self.duet_pages
                     if not candidate_score.is_standalone(key)}
            can_render=any(self.duet_pages.values())
            issues=dict(self.duet_track_issues)
            target=Path(self._stemPath(url))
        except (ValueError,OSError):
            self.fail('此拍号需单独确认节拍。原谱未改变。')
            return
        def work():
            if self.duetInputSignature(doc,model.source,full)!=signature:
                raise ValueError('谱面来源已变化。请先更新乐谱。')
            storage=TemporaryDirectory(prefix='score-meter-')
            prepared=Path(storage.name)
            try:
                paths={}
                for key,source in sources.items():
                    part=prepared/key
                    part.mkdir()
                    path=part/(key+'.musicxml')
                    path.write_bytes(score_remeter.remeter(source,meter))
                    paths[key]=path
                if self.duetInputSignature(doc,model.source,full)!=signature:
                    raise ValueError('谱面来源已变化。请先更新乐谱。')
                saved=beat.save_same_bar_meter(model.source,row,doc,meter,target)
                pages={key:[] for key in paths}
                if can_render:
                    for key,path in paths.items():
                        try:
                            pages[key]=[QUrl.fromLocalFile(str(p)).toString() for p in duet_review.render_musicxml(path)]
                        except (OSError,ValueError,RuntimeError):
                            pass
                return saved,storage,prepared,pages
            except Exception:
                storage.cleanup()
                raise
        def done(result):
            saved,storage,prepared,pages=result
            if self.model is not model:
                storage.cleanup()
                return
            self.meter_handoff=(saved,ident,meter,storage,prepared,pages,issues,full)
            self.meterCopyOpening.emit(str(saved),ident)
            self.openProject(str(saved))
        self.task('正在另存新拍号的乐谱',work,done)

    def notationState(self):
        entry = self.notation_variant
        if not (entry and self.duet_pages and entry['model'] is self.model and
                (entry['meta']['part']=='@melody' or self.duet_pages.get(entry['meta']['part']) is not None) and
                entry['folder'] == self.duet_folder and entry['signature'] == self.duet_signature):
            return {}
        return entry['meta']

    @Slot(str, str, str, bool)
    def prepareNotationVariant(self, ident, part, target, allow_draft=False):
        from tempfile import mkdtemp
        if self.busy or not self.model or not self.duet_pages or (self.model.duet or {}).get('candidate') != ident:
            return
        if target not in ('', 'C', 'Db', 'D', 'Eb', 'E', 'F', 'F#', 'G', 'Ab', 'A', 'Bb', 'B'):
            return
        self.refreshScore()
        automatic = part=='@melody'
        from .candidate_score import is_standalone
        if not self.duet_pages or part == 'Ensemble' or is_standalone(part) or not automatic and part not in self.duet_pages:
            return
        current = self.notationState()
        language = self.locale.code
        if (current.get('part') == part and current.get('target') == target and
                current.get('language') == language and current.get('allowDraft') == allow_draft):
            return
        model, folder, signature = self.model, self.duet_folder, self.duet_signature
        sources = ([key for key in self.duet_pages if key!='Ensemble' and not is_standalone(key)] if automatic else [part])
        export_key = 'Melody' if automatic else part
        accompaniment = None
        score_folder = folder
        raw = self.readable_duet_original
        if raw is not None:
            score_folder = raw[0]
        doc = model.duet
        tracks = doc.get('tracks', {})
        piano_parts = ([t['key'] for t in tracks.values() if t.get('program') == 0 and t.get('key') in self.duet_pages]
                       if doc.get('schema') == 'candidate-stems-v1' else ['Piano'])
        if len(piano_parts) == 1:
            key = piano_parts[0]
            candidate = score_folder/key/(key+'.musicxml')
            if candidate.is_file():
                accompaniment = candidate
        dest = Path(mkdtemp(prefix='notation-', dir=model.temp.name))
        roles = {t['key']:t.get('program') for t in tracks.values()} if doc.get('schema')=='candidate-stems-v1' else {'Violin':40,'Piano':0}
        if automatic:
            sources.sort(key=lambda key: (0 if roles.get(key)==40 else 2 if key in piano_parts else 1))
        draft_sources = [key for key in piano_parts if automatic or allow_draft and key==part]
        entry = dict(model=model, folder=folder, signature=signature, dest=dest, export_key=export_key,
                     meta=dict(part=part, target=target, language=language, allowDraft=allow_draft, status='working'))
        self.notation_variant = entry

        def work():
            from . import jianpu_score
            artifact, source_part, extracted = None, '', False
            unreadable=False
            for key in sources:
                source = folder/key/(key+'.musicxml')
                if not source.is_file():
                    unreadable=True
                    continue
                try:
                    artifact = jianpu_score.build(source, target or None, None if key in piano_parts else accompaniment,language=language,make_readable=allow_draft)
                    source_part = key
                    break
                except (jianpu_score.InvalidScore, OSError, TypeError, KeyError, AttributeError, OverflowError):
                    unreadable=True
                except ValueError:
                    continue
            if artifact is None and draft_sources:
                from . import jianpu_melody
                for key in draft_sources:
                    source = folder/key/(key+'.musicxml')
                    try:
                        melody = jianpu_melody.extract(source)
                        artifact = jianpu_score.build(melody, target or None, source, draft=True,language=language,make_readable=True)
                        source_part, extracted = key, True
                        break
                    except (jianpu_score.InvalidScore, OSError, TypeError, KeyError, AttributeError, OverflowError):
                        unreadable=True
                    except ValueError:
                        continue
            if artifact is None:
                return dict(status='failed' if unreadable else 'unsupported')
            output = dest/export_key
            try:
                output.mkdir()
                xml = output/(export_key+'.musicxml')
                jp = output/(export_key+'.svg')
                staff = output/(export_key+'-Staff.svg')
                xml.write_bytes(artifact.musicxml)
                jp.write_bytes(artifact.readable_svg or artifact.svg)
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
                entry['meta'].update(meta)
            elif self.notation_variant is entry:
                self.notation_variant = None
        self.task('正在准备简谱与移调', work, done)

    @Slot(str, str, str)
    def exportNotationVariant(self, part, target, view):
        from . import duet_review
        if self.busy or view not in ('jianpu', 'staff'):
            return
        self.refreshScore()
        current = self.notationState()
        if (current.get('status') != 'ready' or current.get('part') != part
                or current.get('target') != target or current.get('language') != self.locale.code
                or view=='staff' and current.get('extracted')):
            return
        suffix = '.musicxml' if view == 'staff' else '.svg'
        key = self.notation_variant['export_key']
        try:
            folder = duet_review.export(self.notation_variant['dest'], self.model.source.parent, self.duet_full,
                                        (key,), (suffix,),
                                        label=tr('简谱导出') if view != 'staff' else tr('移调谱导出'))
        except (OSError, ValueError) as exc:
            self.fail(exc)
            return
        self.message = '谱件已导出 · ' + str(folder)
        self.changed.emit()

    @Slot()
    def refreshScore(self):
        if not self.duet_pages:
            return
        try:
            if self.scoreSignature() == self.duet_signature:
                return
            self.duet_issue = '分轨或拍点已改变，请重新生成全曲三谱。'
        except OSError:
            self.duet_issue = '分轨或全曲拍点文件已移走。请恢复文件或在编配页重新关联。'
        self.duet_pages = {}
        self.notation_variant = None
        self.readable_duet_original = None
        self.changed.emit()

    @Slot()
    def toggleReadableDuet(self):
        from tempfile import mkdtemp
        from . import readable_score, duet_review, candidate_score
        from shutil import copyfile
        if self.busy or not self.duet_pages:
            return
        self.refreshScore()
        if not self.duet_pages:
            return
        if self.readable_duet_original is not None:
            self.duet_folder, self.duet_pages = self.readable_duet_original
            self.readable_duet_original = None
            self.changed.emit()
            return
        model = self.model
        signature = self.duet_signature
        source, current_pages = self.duet_folder, self.duet_pages
        dest = Path(mkdtemp(dir=model.temp.name)) / 'readable'

        def finish(result):
            if self.model is not model or self.duet_signature != signature or self.scoreSignature() != signature:
                raise ValueError('分轨或拍点已改变，请重新生成乐谱。')
            pages, changes = result
            if not changes:
                self.message = '没有需要整理的记谱。'
                return
            self.readable_duet_original = source, current_pages
            self.duet_folder = dest
            self.duet_pages = {key:[QUrl.fromLocalFile(str(page)).toString() for page in value]
                               for key,value in pages.items()}

        def work():
            aligned=tuple(key for key in current_pages if not candidate_score.is_standalone(key))
            pages, changes = readable_score.prepare(source, dest, aligned, duet_review.render_musicxml)
            for key in current_pages:
                if candidate_score.is_standalone(key):
                    (dest/key).mkdir()
                    copyfile(source/key/(key+'.musicxml'),dest/key/(key+'.musicxml'))
                    pages[key]=[QUrl(url).toLocalFile() for url in current_pages[key]]
            return pages,changes
        self.task('正在排版', work, finish)

    @Slot(str, str)
    def exportDuet(self, part, fmt):
        from . import duet_review as duet
        if self.busy or not self.duet_pages:
            return
        try:
            self.refreshScore()
            if self.duet_issue:
                self.fail(self.duet_issue)
                return
            if part and part not in self.duet_pages:
                raise ValueError('所选谱件不可导出。')
            dynamic = self.model.duet.get('schema') == 'candidate-stems-v1'
            from .candidate_score import is_standalone
            solo = bool(part and is_standalone(part))
            parts = (part,) if part else tuple(k for k in self.duet_pages if not is_standalone(k))
            suffixes = (fmt,) if fmt in ('.musicxml','.mid') else ('.musicxml','.mid')
            if solo or '.mid' in suffixes and any(key not in self.duetMidiParts() for key in parts):
                if fmt == '.mid':
                    raise ValueError('这一谱件目前只能导出 MusicXML。')
                suffixes = ('.musicxml',)
            if solo:
                folder = duet.export(self.duet_folder,self.model.source.parent,self.duet_full,
                                     parts,suffixes,label='DuET 独立钢琴谱')
            elif dynamic:
                folder = duet.export(self.duet_folder,self.model.source.parent,self.duet_full,
                                     parts,suffixes,label=tr('多乐器全曲导出'))
            else:
                label=tr('双轨全曲导出' if self.duet_full else '双轨局部导出')
                folder = duet.export(self.duet_folder,self.model.source.parent,self.duet_full,parts,suffixes,label=label)
            self.error = ''
            self.message = '谱件已导出 · ' + str(folder)
            self.changed.emit()
        except PermissionError:
            self.fail('无法读取谱件或写入导出目录。请关闭占用文件的程序，检查目录写入权限后再次导出。')
        except Exception as exc:
            self.fail(exc)

    @Slot(str, str, float)
    def reviewDuet(self, ident, action, start):
        from . import duet_review as duet
        from tempfile import mkdtemp
        if self.busy or not self.model or not self.model.duet:
            return
        doc = self.model.duet
        if doc['candidate'] != ident:
            self.fail('请选择已关联的候选。')
            return
        root = Path(self.model.temp.name)
        # A stem switch publishes one state after the new playback command succeeds.
        self._stop_playback(notify=action not in (*duet.PARTS, 'generate', 'generateFull'))
        try:
            if action == 'export':
                self.exportDuet('', '')
                return
            if action in duet.PARTS:
                if doc.get('schema') == 'candidate-stems-v1':
                    raise ValueError('请在编配页试听完整候选。')
                left,right = doc['beats'][0],doc['beats'][-1]
                if not left <= start < right:
                    raise ValueError('起点须在双轨校对段内。')
                signature = self.duetInputSignature(doc, self.model.source, False)
                cached = self.duet_audio_cache
                if not cached or cached[0] != signature or not cached[1].is_dir():
                    audio = Path(mkdtemp(prefix='duet-audio-', dir=root))/'audio'
                    duet.prepare_audio(doc, audio)
                    if self.duetInputSignature(doc, self.model.source, False) != signature:
                        raise ValueError('分轨在准备试听期间已改变，请重试。')
                    self.duet_audio_cache = signature, audio
                else:
                    audio = cached[1]
                path = audio/(action+'.wav')
                self.player = self.player or WindowsPlayer()
                self.player.play_recording(path,start-left,right-left)
                self.trial_audio = (path,start-left,right-left,False)
                self.track_playing = action
                self.duet_play = left
                self.mix_playing = self.playing = True
                self._position = start
                self.message = f'{action} · 从 {start:.3f} 秒试听'
                self.positionChanged.emit()
            elif action in ('generate', 'generateFull'):
                if doc.get('timing_pending'):
                    raise ValueError('分轨已保存，确认节拍后才能出谱。')
                full = action == 'generateFull'
                model = self.model
                project = model.source
                profile = deepcopy(doc)
                row = next((r for r in model.mixes if r['id']==ident),None)
                if row and row.get('coverVersion'):
                    profile['title'] = row['label']
                scope = '全曲' if full else '局部'
                self.duet_pages = {}
                self.duet_track_issues = {}
                self.readable_duet_original = None
                signature = self.duetInputSignature(doc, project, full)
                folder = Path(mkdtemp(dir=root))/'score'
                def require_unchanged(current):
                    if self.duetInputSignature(current, project, full) != signature:
                        raise ValueError('分轨或拍点在制谱期间已改变，请重新生成。')
                def generate():
                    require_unchanged(doc)
                    source_profile = duet.full_score_profile(profile, project) if full else profile
                    pages = duet.generate(source_profile, folder, standalone_piano=True)
                    require_unchanged(doc)
                    return pages
                def ready(result):
                    if self.model is not model:
                        raise ValueError('当前工程已改变，未采用生成结果。')
                    require_unchanged(model.duet)
                    pages, issues = result if isinstance(result,tuple) else (result,{})
                    self.duet_full = full
                    self.duet_track_issues = issues
                    self.duet_issue = '' if pages else (issues.get('Ensemble') or
                        next(iter(issues.values()),'没有可验证的 DuET 钢琴谱。'))
                    self.duet_signature = signature
                    self.duet_folder = folder
                    self.duet_pages = {k:[QUrl.fromLocalFile(str(p)).toString() for p in v]
                                       for k,v in pages.items()}
                    self.message = (scope + '乐谱已生成' if pages else self.duet_issue)
                self.task('正在从本地双轨识别音符并生成' + scope + '三份谱面', generate, ready)
                return  # task() already notified QML.
            self.changed.emit()
        except Exception as exc:
            self.fail(exc)

    @Slot(str, str, str, str)
    def generateKeyboardDraft(self, ident, audio, midi, destination):
        from .keyboard_draft import generate
        if self.busy or self.gesture or not self.model:
            return
        if self.model.dirty:
            self.fail('请先另存当前修改')
            return
        row = next((r for r in self.model.mixes if r['id'] == ident), None)
        if not row:
            self.fail('候选已变更，请重新选择')
            return
        def local(url):
            return QUrl(url).toLocalFile() if url.startswith('file:') else url
        sources = dict(audio=local(audio), midi=local(midi)) if audio else row.get('keyboard', {})
        self.stop()
        self.task('从独立键盘分轨生成钢琴谱草稿',
                  lambda: generate(row, sources, local(destination)), lambda result: self.openProject(str(result)))

    @Slot(str, int, float)
    def editKeyboardMeter(self, action, index, seconds):
        if not self.model or self.busy or self.gesture or not self.model.piece.get('keyboard_draft'):
            return
        try:
            doc = self.model.keyboard_review
            if action == 'begin' and not doc:
                revised = keyboard_meter.begin(self.model.piece, self.model.binding)
            elif doc and action in ('first', 'move', 'meter'):
                value = [index, seconds] if action == 'move' else index
                revised = local_notation.update(self.model.piece, doc, action, value)
            else:
                return
            if revised != doc:
                self.stop()
                self.model.edit_keyboard_review(revised)
                self.review_revision += 1
                self.message = '局部拍点已改 · 请更新谱面'
                self.changed.emit()
        except (ValueError, IndexError) as exc:
            self.fail(exc)

    @Slot(bool, float)
    @Slot(bool, float, bool)
    def listenKeyboard(self, score, start, clicks=True):
        if self.busy or self.gesture or not self.model or not self.model.piece.get('keyboard_draft'):
            return
        if not 0 <= start < self.model.piece['duration_seconds']:
            self.fail('请输入曲内的试听起点（秒）。')
            return
        if score and not self.score_is_current():
            self.fail('音符或拍点已改变，请先更新谱面。')
            return
        self.stop()
        doc = self.model.keyboard_review
        if doc:
            left, right = local_notation.bounds(doc)
            start = max(left, start)
            if start >= right:
                self.fail('试听起点须在开头校对范围内。')
                return
            def local_play(result):
                path, duration = result
                position = start-left
                self.player = self.player or WindowsPlayer()
                self.player.play_recording(path, position, min(duration, right-left))
                self.phrase_play_start = left
                self.trial_audio = (path, position, min(duration, right-left), False)
                self.playing = True
                self.message = ('局部谱面' if score else '合奏与节拍' if clicks else '原录音') + f' · 从 {start:.3f} 秒播放'
            if score:
                self.task('准备局部谱面试听', self.score.audition, local_play)
            else:
                path = Path(self.model.temp.name) / ('keyboard-click.wav' if clicks else 'keyboard-original.wav')
                proposed = doc if clicks else dict(doc, beats=[], bars=[], accents=[], current_accents=[],
                                                    range_seconds=[left, right], start=0, end=-1)
                self.task('准备合奏与节拍' if clicks else '准备分段试听', lambda: (path, local_notation.click_audio(
                    self.wav, self.model.binding, proposed, path)), local_play)
            return
        def play(result):
            path, end = result
            if start >= end:
                raise ValueError('起点已超过谱面回放末尾。')
            self.player = self.player or WindowsPlayer()
            self.player.play_recording(path,start,end)
            self.trial_audio = (path,start,end,False)
            self.playing = True
            self.message = ('谱面回放' if score else 'Cover') + f' · 从 {start:.2f} 秒播放'
        if score:
            self.task('准备当前谱面回放',self.score.audition,play)
        else:
            try:
                play((self.wav,self.audio_duration))
                self.changed.emit()
            except Exception as exc:
                self.fail(exc)

    def continuationJournal(self):
        from .continuation_preview import Journal
        data = Path(QStandardPaths.writableLocation(QStandardPaths.GenericDataLocation))
        return Journal(data/'PianoWorkspace'/'continuation-preview', self.model.source)

    def readContinuations(self):
        self.continuations, self.continuation_status = [], ''
        try:
            journal = self.continuationJournal()
            jobs = journal.records()
            self.continuations = journal.candidates()
            if any(j['status']=='unknown' for j in jobs):
                self.continuation_status = '受理未知 · 不会重发'
            elif any(c['state']=='pending' for j in jobs for c in j['clips']):
                self.continuation_status = '测试候选待取回'
            elif any(c['state']=='failed' for j in jobs for c in j['clips']):
                self.continuation_status = '部分候选无法取回'
        except Exception:
            # A damaged local receipt store must not block opening the project.
            self.continuation_status = '无法读取本地续写记录'

    @Slot(str, float, str)
    def previewContinuation(self, ident, seconds, prompt):
        if self.busy or self.gesture or not self.model:
            return
        model = self.model
        try:
            if ident == 'original':
                path, duration = self.wav, model.piece['duration_seconds']
                source = {'id':'original:' + model.original['version_id'],
                          'offset':model.binding['start_seconds']}
            else:
                chosen = next((r for r in model.mixes if r['id']==ident),None)
                if not chosen:
                    raise ValueError('请选择原琴或已有编配。')
                path, duration = chosen['path'], chosen['duration']
                source = {'id':ident,'songId':chosen.get('songId','')}
            if not path:
                raise ValueError('来源音频尚未就绪。')
            journal = self.continuationJournal()
        except (ValueError, KeyError) as exc:
            self.fail(exc)
            return
        self.stop()
        def submit():
            try:
                journal.submit(path,source,seconds,duration,prompt)
            except Exception as exc:
                return str(exc)
            return ''
        def done(error):
            self.readContinuations()
            if error:
                self.fail(error)
            else:
                self.message = '本地试听测试完成 · 未生成新音乐'
        self.task('准备本地续写试听测试',submit,done)

    @Slot()
    def refreshContinuations(self):
        if self.busy or not self.model:
            return
        journal = self.continuationJournal()
        self.task('取回本地测试候选',journal.refresh,lambda _: self.readContinuations())

    @Slot(str, str)
    def saveContinuation(self, ident, destination):
        row = next((r for r in self.continuations if r['id']==ident),None)
        if row:
            self.mixFile('import_continuation','',row['path'],destination,0.,0.,0.,0.)

    @Slot(str, str, float, float)
    def listenMix(self, ident, side, start, end):
        from .arrangement_audio import interval
        if self.busy or self.gesture or not self.model:
            return
        try:
            if side == 'original':
                interval(start, end, self.model.piece['duration_seconds'])
                offset = self.model.binding['start_seconds']
                path, start, end = self.wav, start + offset, end + offset
            else:
                row = next(r for r in self.model.mixes + self.continuations if r['id'] == ident)
                interval(start, end, row['duration'])
                path = row['path']
            self.stop()
            if self.player is None:
                self.player = WindowsPlayer()
            self.player.play_recording(path, start, end)
            self.trial_audio = (path, start, end, False)
            self.mix_playing = True
            self.playing = True
            self.track_playing = ident if side != 'original' else 'original'
            self._position = start - (offset if side == 'original' else 0.)
            self.positionChanged.emit()
            self.message = '正在试听原琴' if side == 'original' else '正在试听编配 · ' + row['label']
            self.changed.emit()
        except Exception as exc:
            self.fail(exc)

    @Slot(str, str, str, str, float, float, float, float)
    def mixFile(self, action, ident, audio, destination, a, b, c, d):
        from . import arrangement_audio as mixes
        from .phrase_trial import publish
        model = self.model
        if self.busy or self.gesture or not model:
            return
        if model.dirty or model.piece != model.original or model.review != model.saved_review or model.saved_path:
            self.fail('请先另存并重新打开当前工程，再保存编配。')
            return
        self.stop()
        def local(url):
            return QUrl(url).toLocalFile() if url.startswith('file:') else url
        def change(path):
            duration = model.piece['duration_seconds']
            if action in ('import', 'import_continuation'):
                if action == 'import_continuation':
                    mixes.add(path, local(audio), duration, label='续写片段 · 本地测试')
                else:
                    mixes.add(path, local(audio), duration)
                return
            row = next(r for r in model.mixes if r['id'] == ident)
            original = mixes.interval(a, b, duration) if action != 'restore' else ()
            selected = mixes.interval(c, d, row['duration']) if action != 'restore' else ()
            mixes.update(path, ident, action, original, selected)
        self.task('保存独立音频候选', lambda: publish(model.base, local(destination), change, model.source if model.duet else None),
                  lambda path: self.openProject(str(path)))

    @Slot(int, bool, bool)
    def listenTrial(self, index, focus, repeat):
        from .phrase_trial import trial_profile
        import wave
        if self.busy or not self.model or self.gesture:
            return
        try:
            if not self.model.trials or not -1 <= index < len(self.model.trials):
                raise ValueError('请选择已载入的试听版本')
            with wave.open(self.model.trials[max(0,index)]['path'], 'rb') as clip:
                start, end = 0., clip.getnframes() / clip.getframerate()
            if focus:
                try:
                    start, end = trial_profile()['focus']
                except ValueError:
                    pass
            path = self.wav if index == -1 else self.model.trials[index]['path']
            resume = start
            if self.trial_audio and self.trial_audio[1:3] == (start,end):
                status = self.player.status()
                t = status['position_ms']/1000
                if status['mode']=='playing' and start <= t < end-.08:
                    resume = t
            self.stop()
            if self.player is None:
                self.player = WindowsPlayer()
            self.player.play_recording(path, resume, end)
            self.trial_audio = (path,start,end,repeat)
            self.playing = True
            self.message = '原录音参考' if index == -1 else '同琴色试听 · '+self.model.trials[index]['label']
            self.changed.emit()
        except Exception as exc:
            self.fail(exc)

    @Slot(str, int, str)
    def trialFile(self, action, index, url):
        from . import phrase_trial as trial, project_store as store
        model = self.model
        if self.busy or not model:
            return
        if model.dirty or model.piece != model.original:
            self.fail('当前草稿已偏离打开时的版本，请另存重开并重新核对基准。')
            return
        self.stop()
        target = Path(QUrl(url).toLocalFile() if url.startswith('file:') else url)
        rows = model.trials
        head = model.piece['version_id']
        def work():
            if action == 'prepare' and not rows:
                return trial.publish(model.base, target, trial.prepare)
            if not rows or not 0 <= index < len(rows):
                raise ValueError('请选择当前工程的试听版本')
            ident, baseline = rows[index]['id'], rows[0]['id']
            if action == 'midi':
                if target.suffix.lower() not in ('.mid','.midi'):
                    raise ValueError('请选择 MIDI 文件')
                piece = store.read_version(model.base, ident)
                data = store._render_midi(piece)
                from tempfile import TemporaryDirectory
                import os
                with TemporaryDirectory(dir=target.parent) as folder:
                    temp = Path(folder)/'version.mid'
                    temp.write_bytes(data)
                    os.link(temp,target)
                return target
            def change(path):
                info = store.inspect_project(path)
                if head != info['head']:
                    raise ValueError('基准版本过期')
                if action == 'restore' and head.startswith('adoption-') and model.piece.get('adoption',{}).get('plan',{}).get('source',{}).get('version_id') == baseline:
                    store.restore_project(path, baseline, info['revision'])
                elif head != baseline:
                    raise ValueError('基准版本过期，请先回退到受保护基准。')
                elif action == 'adopt' and index:
                    # Restoring an earlier adoption retains its feedback and history.
                    from .candidate_adoption import adoption_plan, apply_adoption
                    parent = store.read_version(path)
                    candidate = store.read_version(path,ident)
                    expected = apply_adoption(parent,candidate,adoption_plan(parent,candidate))['version_id']
                    if any(v['kind']=='adoption' and v['version_id']==expected for v in info['versions']):
                        store.restore_project(path,expected,info['revision'])
                    else:
                        store.adopt_candidate(path, ident, info['revision'])
                elif action == 'feedback' and index and '测试' not in rows[index]['label']:
                    if any(r['label']==rows[index]['label']+'·测试疏版' for r in rows):
                        raise ValueError('本工程已有该版本的测试疏版')
                    trial.revise(path, ident, baseline)
                else:
                    raise ValueError('请选择可用的候选和操作')
            return trial.publish(model.base,target,change)
        def done(path):
            if action == 'midi':
                self.message = '候选 MIDI 已导出 · '+str(path)
            else:
                self.openProject(str(path))
        self.task('另存并核对局部候选',work,done)

    @Slot(float)
    def zoom(self, factor):
        if not self.model or self.gesture:
            return
        self.manual_view = True
        duration = max(.1, self.model.piece['duration_seconds'])
        center = (self.view_start+self.view_end)/2
        span = min(duration, max(.5, (self.view_end-self.view_start)*factor))
        self.view_start = max(0., min(duration-span, center-span/2))
        self.view_end = self.view_start+span
        self.changed.emit()

    @Slot(float)
    def pan(self, fraction):
        if self.model and not self.gesture:
            self.manual_view = True
            span = self.view_end-self.view_start
            self.view_start = max(0., min(self.model.piece['duration_seconds']-span,
                                         self.view_start+fraction*span))
            self.view_end = self.view_start+span
            self.changed.emit()

    @Slot(bool)
    def reduceMotion(self, enabled):
        self.reduced = enabled
        self.settings_path.parent.mkdir(parents=True, exist_ok=True)
        self.settings_path.write_text(json.dumps(dict(reducedMotion=enabled)), encoding='utf8')
        self.changed.emit()

    @Slot()
    def pitchZoom(self):
        if self.gesture:
            return
        if self.pitch_window:
            self.pitch_window = None
        else:
            n = self.state['selected']
            center = n['pitch'] if n else (self.state['low']+self.state['high'])//2
            low = max(0, min(103, center-12))
            self.pitch_window = (low, low+24)
        self.changed.emit()

    @Slot(int)
    def panPitch(self, amount):
        if self.pitch_window and not self.gesture:
            low = max(0, min(103, self.pitch_window[0]+amount))
            self.pitch_window = (low, low+24)
            self.changed.emit()

    @Slot()
    def dismissError(self):
        self.error = ''
        self.changed.emit()

    @Slot(str, str, result=bool)
    def beginGesture(self, ident, kind):
        if self.busy or self.gesture or not self.model:
            return False
        if kind not in ('move', 'left', 'right', 'velocity'):
            return False
        note = next((n for n in self.model.piece['notes'] if n['id'] == ident), None)
        if note is None:
            return False
        self.selected = ident
        if ident in protected_ids(self.model.piece):
            self.message = '此音符已保护，不能修改'
            self.changed.emit()
            return False
        self.stop()
        self.gesture = dict(kind=kind, note=deepcopy(note), valid=True,
                            pitches=(self.state['low'], self.state['high']))
        self.preview = deepcopy(note)
        self.error = ''
        self.changed.emit()
        return True

    @Slot(float, float)
    def updateGesture(self, delta_seconds, delta_value):
        g = self.gesture
        if not g or 'note' not in g or not all(map(math.isfinite, (delta_seconds, delta_value))):
            return
        n = g['note']; p = deepcopy(n)
        duration = max(self.model.piece['duration_seconds'], n['end'])
        minimum = min(.01, n['end']-n['start'])
        if g['kind'] == 'left':
            p['start'] = max(0., min(n['end']-minimum, n['start']+delta_seconds))
        elif g['kind'] == 'right':
            p['end'] = min(duration, max(n['start']+minimum, n['end']+delta_seconds))
        elif g['kind'] == 'move':
            delta = max(-n['start'], min(duration-n['end'], delta_seconds))
            p['start'], p['end'] = n['start']+delta, n['end']+delta
            p['pitch'] = max(0, min(127, n['pitch']+round(delta_value)))
        else:
            p['velocity'] = max(1, min(127, n['velocity']+round(delta_value)))
        changes = {k:p[k] for k in ('start','end','pitch','velocity') if n[k] != p[k]}
        try:
            if changes:
                revised = apply_correction(self.model.piece, dict(version='1', kind='transcription_correction',
                    source=source_reference(self.model.piece), operations=[dict(
                        op='update', note_id=n['id'], set=changes, reason='拖动预览校验')]))
                validate_midi_export(revised)
            g['valid'] = True
            self.preview = p
            self.message = f"{note_name(p['pitch'])} · {p['start']:.3f}–{p['end']:.3f} 秒 · 力度 {p['velocity']} · 松开提交 / Esc 取消"
        except ValueError as exc:
            g['valid'] = False
            self.message = '此位置无法提交（保护约束或 MIDI 冲突）：' + str(exc)
        self.changed.emit()

    @Slot(str, result=bool)
    def beginRange(self, edge):
        if not self.model or self.busy or self.gesture or edge not in ('left','right','move'):
            return False
        self.gesture = dict(kind='range', edge=edge, start=self.view_start, end=self.view_end,
                            manual=self.manual_view)
        self.manual_view = True
        self.changed.emit()
        return True

    @Slot(float)
    def updateRange(self, delta):
        g = self.gesture
        if not g or g['kind'] != 'range' or not math.isfinite(delta):
            return
        duration = max(.1, self.model.piece['duration_seconds'])
        minimum = min(.1, duration)
        a,b = g['start'],g['end']
        if g['edge'] == 'left':
            self.view_start = max(0., min(b-minimum, a+delta))
        elif g['edge'] == 'right':
            self.view_end = min(duration, max(a+minimum, b+delta))
        else:
            delta = max(-a, min(duration-b, delta))
            self.view_start, self.view_end = a+delta, b+delta
        self.changed.emit()

    @Slot()
    def commitGesture(self):
        g = self.gesture
        if not g or g['kind'] == 'beat':
            return
        preview = self.preview
        self.gesture, self.preview = None, {}
        if g['kind'] == 'range':
            self.message = '视图范围已调整；仅影响显示，播放与另存仍为完整项目'
        elif g['valid']:
            changes = {k:preview[k] for k in ('start','end','pitch','velocity') if preview[k] != g['note'][k]}
            if changes:
                try:
                    self.model.edit(g['note']['id'], changes)
                    self.message = '拖动修改已提交 · 可撤销'
                    self.notesChanged.emit()
                except ValueError as exc:
                    self.fail(exc)
        self.changed.emit()

    @Slot()
    def cancelGesture(self):
        g = self.gesture
        if not g:
            return
        if g['kind'] == 'range':
            self.view_start,self.view_end = g['start'],g['end']
            self.manual_view = g['manual']
        self.gesture,self.preview = None,{}
        self.message = '已取消拖动，数据未修改'
        self.changed.emit()

    @Slot()
    def escape(self):
        if self.gesture:
            self.cancelGesture()
        else:
            self.stop()

    def close(self):
        self.timer.stop()
        if self.suno_check.state() != QProcess.NotRunning:
            self.suno_check.kill()
            self.suno_check.waitForFinished(2000)
        self.pool.shutdown(wait=True)
        for storage in (self.remeter_storage,self.meter_handoff[3] if self.meter_handoff else None):
            if storage is not None:
                try: storage.cleanup()
                except OSError: pass
        self.materials.close()
        try:
            if self.player:
                self.player.close()
        finally:
            self.clear_score()
            if self.model:
                self.model.close()


def main():
    log = ROOT / '.cache' / 'qt-workspace.log'
    log.parent.mkdir(parents=True, exist_ok=True)
    def qt_message(kind, context, message):
        with log.open('a', encoding='utf8') as output:
            output.write(message+'\n')
    qInstallMessageHandler(qt_message)
    app = QGuiApplication(sys.argv)
    app.setApplicationName('Piano 钢琴工作区')
    app.setFont(QFont('Microsoft YaHei UI', 10))
    QQuickStyle.setStyle('Basic')
    from .workspace_instance import WorkspaceInstance, register_file_type, workspace_build
    legacy = '--legacy' in sys.argv
    entry = 'LegacyWorkspace.qml' if legacy else 'Workspace.qml'
    path = next((str(Path(arg).resolve()) for arg in sys.argv[1:] if arg.lower().endswith('.piano')), '')
    instance = WorkspaceInstance(ROOT, workspace_build(ROOT, entry))
    if not instance.acquire(path):
        return
    app.aboutToQuit.connect(instance.close)
    register_file_type(ROOT)
    bridge = WorkspaceBridge()
    engine = QQmlApplicationEngine()
    bridge.engine = engine
    if not legacy:
        bridge.locale.apply(bridge.language, engine)
    engine.rootContext().setContextProperty('workspace', bridge)
    engine.rootContext().setContextProperty('materials', bridge.materials)
    engine.load(QUrl.fromLocalFile(str(Path(__file__).with_name('qml') / entry)))
    if not engine.rootObjects():
        bridge.close()
        raise SystemExit(1)
    win = engine.rootObjects()[0]
    def activate(request):
        from PySide6.QtCore import Qt
        if win.windowState() == Qt.WindowMinimized:
            win.showNormal()
        win.raise_()
        win.requestActivate()
        if request:
            bridge.externalOpen.emit(request)
    instance.requested.connect(activate)
    if path:
        QTimer.singleShot(0, lambda: bridge.openProject(path))
    app.aboutToQuit.connect(bridge.close)
    app.exec()
    # Destroy QML bindings while their Python context objects are still alive.
    import shiboken6
    bridge.engine = None
    shiboken6.delete(engine)


if __name__ == '__main__':
    main()
