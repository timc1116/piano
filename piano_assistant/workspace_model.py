"""Isolated prototype adapter: read-only source, validated drafts, exclusive save-as.

No UI imports; the existing correction and project-store contracts remain authoritative.
"""
from copy import deepcopy
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import tempfile

from .atomic_publish import publish_new_file
from . import project_store as store
from .constraints import source_reference
from .correction import apply_correction
from .local_notation import read_review, write_review


def snapshot(source, target):
    with closing(sqlite3.connect(Path(source).resolve().as_uri() + '?mode=ro', uri=True)) as src:
        with closing(sqlite3.connect(str(target))) as dst:
            src.backup(dst)


def publish_archive(stage, destination, grid_source=None):
    """Publish a complete project with its optional same-basename timing file."""
    grid = grid_source.with_suffix('.full-grid.json') if grid_source else None
    if not grid or not grid.is_file():
        publish_new_file(stage, destination)
        return
    new_grid = destination.with_suffix('.full-grid.json')
    with tempfile.TemporaryDirectory(dir=destination.parent) as staging:
        staged_grid = Path(staging) / 'grid.json'
        staged_grid.write_bytes(grid.read_bytes())
        publish_new_file(staged_grid, new_grid)
        try:
            publish_new_file(stage, destination)
        except Exception:
            new_grid.unlink()
            raise


class WorkspaceModel:
    def __init__(self, source):
        self.source = Path(source).resolve()
        self.temp = tempfile.TemporaryDirectory(prefix='piano-workspace-')
        self.base = Path(self.temp.name) / 'base.piano'
        try:
            snapshot(self.source, self.base)
            with store._connection(self.base) as db:
                state, assets, versions, _ = store._load(db)
                from .phrase_trial import read_trials
                self.trials = read_trials(db, self.temp.name, versions)
                self.binding = json.loads(state[3])
                self.archive_versions = list(versions)
                self.original = deepcopy(versions[state[1]]['piece'])
                from .arrangement_audio import read as read_mixes
                self.mixes = read_mixes(db, self.temp.name, self.original['duration_seconds'])
                from .keyboard_draft import linked_sources
                linked_sources(self.source, self.mixes)
                mapping = self.source.parent / 'candidate-audio.json'
                if self.mixes and mapping.is_file():
                    song_ids = json.loads(mapping.read_text(encoding='utf8'))
                    for row in self.mixes:
                        row['songId'] = row.get('songId') or song_ids.get(row['id'], '')
                from .duet_review import read_binding
                self.duet = read_binding(db)
                if self.duet:
                    for row in self.mixes:
                        if row['id'] == self.duet['candidate'] and not row.get('songId'):
                            row['songId'] = self.duet['song']
                self.full_review = {}
                if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='qt_full_score'").fetchone():
                    self.full_review = json.loads(db.execute("SELECT document FROM qt_full_score WHERE id=1").fetchone()[0])
                self.saved_full_review = deepcopy(self.full_review)
                self.keyboard_review = None
                if db.execute("SELECT 1 FROM sqlite_master WHERE name='qt_keyboard_meter'").fetchone():
                    self.keyboard_review = json.loads(db.execute("SELECT document FROM qt_keyboard_meter WHERE id=1").fetchone()[0])
                self.saved_keyboard_review = deepcopy(self.keyboard_review)
                self.review = read_review(db)
                self.saved_review = deepcopy(self.review)
                self.recording_name = Path(assets['recording']['filename']).name
                self.recording = Path(self.temp.name) / ('recording' + Path(self.recording_name).suffix)
                self.recording.write_bytes(assets['recording']['data'])
            self.states = [self.original]
            self.plans = []
            self.index = 0
            self.history = []
            self.history_index = 0
            self.saved_version = self.piece['version_id']
            self.saved_path = None
        except Exception:
            self.close()
            raise

    @property
    def piece(self):
        return self.states[self.index]

    @property
    def dirty(self):
        return self.keyboard_review != self.saved_keyboard_review or self.piece['version_id'] != self.saved_version or self.review != self.saved_review or self.full_review != self.saved_full_review

    def edit(self, ident, changes):
        plan = dict(version='1', kind='transcription_correction', source=source_reference(self.piece),
                    operations=[dict(op='update', note_id=ident, set=changes,
                                     reason='新工作区人工音符校正')])
        revised = apply_correction(self.piece, plan)
        self.record_change(None)
        self.states = self.states[:self.index + 1] + [revised]
        self.plans = self.plans[:self.index] + [plan]
        self.index += 1

    def record_change(self, review_change):
        # None denotes one step in the existing performance correction history.
        self.history[self.history_index:] = [review_change]
        self.history_index += 1

    def edit_keyboard_review(self, revised):
        self.record_change(('keyboard_review', self.keyboard_review, revised))
        self.keyboard_review = revised

    def edit_review(self, revised):
        self.record_change(('review', self.review, revised))
        self.review = revised

    def edit_full_review(self, revised):
        self.record_change(('full_review', self.full_review, revised))
        self.full_review = revised

    def undo(self):
        if self.history_index:
            self.history_index -= 1
            change = self.history[self.history_index]
            if change is None:
                self.index -= 1
            else:
                setattr(self, change[0], change[1])
                return True

    def redo(self):
        if self.history_index < len(self.history):
            change = self.history[self.history_index]
            self.history_index += 1
            if change is None:
                self.index += 1
            else:
                setattr(self, change[0], change[2])
                return True

    def save_as(self, destination):
        destination = Path(destination).resolve()
        if destination.exists() or destination == self.source:
            raise FileExistsError('为保护原工程，请选择一个不存在的新文件名。')
        if destination.suffix.lower() != '.piano':
            raise ValueError('项目文件必须以 .piano 结尾')
        handle, temporary = tempfile.mkstemp(prefix='.piano-workspace-', suffix='.piano', dir=destination.parent)
        os.close(handle)
        try:
            snapshot(self.base, temporary)
            revision = store.inspect_project(temporary)['revision']
            for plan in self.plans[:self.index]:
                revision = store.correct_project(temporary, plan, revision)['revision']
            if store.read_version(temporary) != self.piece:
                raise ValueError('另存校验失败：音符版本不一致')
            if self.review is not None:
                with store._connection(temporary, write=True) as db:
                    write_review(db, self.review)
                    if read_review(db) != self.review:
                        raise ValueError('局部确认记录另存失败')
            if self.full_review:
                with store._connection(temporary, write=True) as db:
                    db.execute("CREATE TABLE IF NOT EXISTS qt_full_score (id INTEGER PRIMARY KEY, document TEXT NOT NULL)")
                    db.execute("INSERT OR REPLACE INTO qt_full_score VALUES (1, ?)", (json.dumps(self.full_review, allow_nan=False),))
            if self.keyboard_review is not None or self.saved_keyboard_review is not None:
                with store._connection(temporary, write=True) as db:
                    db.execute("CREATE TABLE IF NOT EXISTS qt_keyboard_meter (id INTEGER PRIMARY KEY, document TEXT NOT NULL)")
                    db.execute("INSERT OR REPLACE INTO qt_keyboard_meter VALUES (1, ?)", (json.dumps(self.keyboard_review, allow_nan=False),))
            # Same-directory exclusive publication: even a racing creator is not overwritten.
            publish_archive(temporary, destination, self.source if self.duet else None)
            self.saved_full_review = deepcopy(self.full_review)
            self.saved_keyboard_review = deepcopy(self.keyboard_review)
            self.saved_path = destination
            self.saved_version = self.piece['version_id']
            self.saved_review = deepcopy(self.review)
        finally:
            Path(temporary).unlink(missing_ok=True)
        return destination

    def export_midi(self, destination):
        destination = Path(destination)
        if destination.suffix.lower() not in ('.mid', '.midi'):
            raise ValueError('请选择 .mid 或 .midi 文件。')
        if destination.exists():
            raise FileExistsError('同名文件已存在，请选择新文件名。')
        data = store._render_midi(self.piece)
        output = tempfile.NamedTemporaryFile(dir=destination.parent, delete=False)
        temporary = Path(output.name)
        try:
            with output:
                output.write(data)
            if os.name == 'nt':
                os.rename(temporary, destination)  # Windows rejects existing destinations.
            else:
                os.link(temporary, destination)
        finally:
            temporary.unlink(missing_ok=True)
        return destination

    def close(self):
        self.temp.cleanup()


def audio_preview(model):
    """Real peak envelope, decoded locally; failure must not become a fake waveform."""
    import numpy as np
    import soundfile as sf
    from .playback import decode_recording
    wav = Path(model.temp.name) / 'preview.wav'
    decode_recording(model.recording, wav)
    peaks = []
    with sf.SoundFile(str(wav)) as stream:
        duration = len(stream) / stream.samplerate
        start = round(model.binding['start_seconds'] * stream.samplerate)
        finish = min(len(stream), round(model.binding['end_seconds'] * stream.samplerate))
        stream.seek(start)
        remaining = finish-start
        block = max(1, remaining // 700)
        while remaining > 0:
            frames = stream.read(min(block, remaining), dtype='float32', always_2d=True)
            if not len(frames):
                break
            remaining -= len(frames)
            peaks.append(float(np.max(np.abs(frames))))
    return wav, peaks, duration
