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
    # Keep closing scoped to this block.
    with closing(sqlite3.connect(Path(source).resolve().as_uri() + '?mode=ro', uri=True)) as src:
        # Keep closing scoped to this block.
        with closing(sqlite3.connect(str(target))) as dst:
            # Backup on src.
            src.backup(dst)


# Publish archive.
def publish_archive(stage, destination, grid_source=None):
    """Publish a complete project with its optional same-basename timing file."""
    # Choose grid based on grid_source.
    grid = grid_source.with_suffix('.full-grid.json') if grid_source else None
    # Handle the case where not grid or not grid.is_file().
    if not grid or not grid.is_file():
        # Publish new file.
        publish_new_file(stage, destination)
        return
    # Use with suffix on destination to compute new grid.
    new_grid = destination.with_suffix('.full-grid.json')
    # Keep temporary directory on tempfile scoped to this block.
    with tempfile.TemporaryDirectory(dir=destination.parent) as staging:
        # Divide to calculate staged grid.
        staged_grid = Path(staging) / 'grid.json'
        # Write bytes on staged grid.
        staged_grid.write_bytes(grid.read_bytes())
        # Publish new file.
        publish_new_file(staged_grid, new_grid)
        try:
            # Publish new file.
            publish_new_file(stage, destination)
        except Exception:
            # Unlink on new grid.
            new_grid.unlink()
            raise


# Group the state and operations for workspace model.
class WorkspaceModel:
    # Set up the workspace model state and dependencies.
    def __init__(self, source):
        # Use resolve on Path(source) to compute source.
        self.source = Path(source).resolve()
        # Use temporary directory on tempfile to compute temp.
        self.temp = tempfile.TemporaryDirectory(prefix='piano-workspace-')
        # Divide to calculate base.
        self.base = Path(self.temp.name) / 'base.piano'
        try:
            # Snapshot.
            snapshot(self.source, self.base)
            # Keep connection on store scoped to this block.
            with store._connection(self.base) as db:
                # Use load on store to compute state, assets, versions, .
                state, assets, versions, _ = store._load(db)
                from .phrase_trial import read_trials
                # Use read trials to compute trials.
                self.trials = read_trials(db, self.temp.name, versions)
                # Use loads on json to compute binding.
                self.binding = json.loads(state[3])
                # Snapshot archive versions as a list.
                self.archive_versions = list(versions)
                # Use deepcopy to compute original.
                self.original = deepcopy(versions[state[1]]['piece'])
                from .arrangement_audio import read as read_mixes
                # Use read mixes to compute mixes.
                self.mixes = read_mixes(db, self.temp.name, self.original['duration_seconds'])
                from .keyboard_draft import linked_sources
                # Linked sources.
                linked_sources(self.source, self.mixes)
                # Divide to calculate mapping.
                mapping = self.source.parent / 'candidate-audio.json'
                # Handle the case where self.mixes and mapping.is_file().
                if self.mixes and mapping.is_file():
                    # Use loads on json to compute song ids.
                    song_ids = json.loads(mapping.read_text(encoding='utf8'))
                    # Process row from self.mixes.
                    for row in self.mixes:
                        row['songId'] = row.get('songId') or song_ids.get(row['id'], '')
                from .duet_review import read_binding
                # Use read binding to compute duet.
                self.duet = read_binding(db)
                # Handle the case where self.duet.
                if self.duet:
                    # Process row from self.mixes.
                    for row in self.mixes:
                        # Handle the case where row['id'] == self.duet['candidate'] and (not row.get('songId')).
                        if row['id'] == self.duet['candidate'] and not row.get('songId'):
                            row['songId'] = self.duet['song']
                self.full_review = {}
                if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='qt_full_score'").fetchone():
                    # Use loads on json to compute full review.
                    self.full_review = json.loads(db.execute("SELECT document FROM qt_full_score WHERE id=1").fetchone()[0])
                # Use deepcopy to compute saved full review.
                self.saved_full_review = deepcopy(self.full_review)
                self.keyboard_review = None
                if db.execute("SELECT 1 FROM sqlite_master WHERE name='qt_keyboard_meter'").fetchone():
                    # Use loads on json to compute keyboard review.
                    self.keyboard_review = json.loads(db.execute("SELECT document FROM qt_keyboard_meter WHERE id=1").fetchone()[0])
                # Use deepcopy to compute saved keyboard review.
                self.saved_keyboard_review = deepcopy(self.keyboard_review)
                # Use read review to compute review.
                self.review = read_review(db)
                # Use deepcopy to compute saved review.
                self.saved_review = deepcopy(self.review)
                self.recording_name = Path(assets['recording']['filename']).name
                # Divide to calculate recording.
                self.recording = Path(self.temp.name) / ('recording' + Path(self.recording_name).suffix)
                # Write bytes on recording.
                self.recording.write_bytes(assets['recording']['data'])
            self.states = [self.original]
            self.plans = []
            self.index = 0
            self.history = []
            self.history_index = 0
            # Read saved version from self.piece['version_id'].
            self.saved_version = self.piece['version_id']
            self.saved_path = None
        except Exception:
            # Close.
            self.close()
            raise

    @property
    def piece(self):
        return self.states[self.index]

    @property
    def dirty(self):
        return self.keyboard_review != self.saved_keyboard_review or self.piece['version_id'] != self.saved_version or self.review != self.saved_review or self.full_review != self.saved_full_review

    def edit(self, ident, changes):
        # Snapshot plan as a dict.
        plan = dict(version='1', kind='transcription_correction', source=source_reference(self.piece),
                    operations=[dict(op='update', note_id=ident, set=changes,
                                     reason='新工作区人工音符校正')])
        # Use apply correction to compute revised.
        revised = apply_correction(self.piece, plan)
        # Record change.
        self.record_change(None)
        # Combine the values for states.
        self.states = self.states[:self.index + 1] + [revised]
        # Combine the values for plans.
        self.plans = self.plans[:self.index] + [plan]
        self.index += 1

    # Record change.
    def record_change(self, review_change):
        # None denotes one step in the existing performance correction history.
        self.history[self.history_index:] = [review_change]
        self.history_index += 1

    def edit_keyboard_review(self, revised):
        # Record change.
        self.record_change(('keyboard_review', self.keyboard_review, revised))
        self.keyboard_review = revised

    def edit_review(self, revised):
        # Record change.
        self.record_change(('review', self.review, revised))
        self.review = revised

    def edit_full_review(self, revised):
        # Record change.
        self.record_change(('full_review', self.full_review, revised))
        self.full_review = revised

    def undo(self):
        # Handle the case where self.history_index.
        if self.history_index:
            self.history_index -= 1
            change = self.history[self.history_index]
            # Handle a missing change.
            if change is None:
                self.index -= 1
            else:
                # Setattr.
                setattr(self, change[0], change[1])
                return True

    def redo(self):
        # Handle the case where self.history_index < len(self.history).
        if self.history_index < len(self.history):
            change = self.history[self.history_index]
            self.history_index += 1
            # Handle a missing change.
            if change is None:
                self.index += 1
            else:
                # Setattr.
                setattr(self, change[0], change[2])
                return True

    # Save as.
    def save_as(self, destination):
        # Use resolve on Path(destination) to compute destination.
        destination = Path(destination).resolve()
        # Reject this input when destination.exists() or destination == self.source.
        if destination.exists() or destination == self.source:
            raise FileExistsError('为保护原工程，请选择一个不存在的新文件名。')
        # Reject this input when destination.suffix.lower() != '.piano'.
        if destination.suffix.lower() != '.piano':
            raise ValueError('项目文件必须以 .piano 结尾')
        # Use mkstemp on tempfile to compute handle, temporary.
        handle, temporary = tempfile.mkstemp(prefix='.piano-workspace-', suffix='.piano', dir=destination.parent)
        # Close on os.
        os.close(handle)
        try:
            # Snapshot.
            snapshot(self.base, temporary)
            revision = store.inspect_project(temporary)['revision']
            # Process plan from self.plans[:self.index].
            for plan in self.plans[:self.index]:
                revision = store.correct_project(temporary, plan, revision)['revision']
            # Reject this input when store.read_version(temporary) != self.piece.
            if store.read_version(temporary) != self.piece:
                raise ValueError('另存校验失败：音符版本不一致')
            # Use the available review.
            if self.review is not None:
                # Keep connection on store scoped to this block.
                with store._connection(temporary, write=True) as db:
                    # Write review.
                    write_review(db, self.review)
                    # Reject this input when read_review(db) != self.review.
                    if read_review(db) != self.review:
                        raise ValueError('局部确认记录另存失败')
            # Handle the case where self.full_review.
            if self.full_review:
                # Keep connection on store scoped to this block.
                with store._connection(temporary, write=True) as db:
                    # Execute on db.
                    db.execute("CREATE TABLE IF NOT EXISTS qt_full_score (id INTEGER PRIMARY KEY, document TEXT NOT NULL)")
                    # Execute on db.
                    db.execute("INSERT OR REPLACE INTO qt_full_score VALUES (1, ?)", (json.dumps(self.full_review, allow_nan=False),))
            if self.keyboard_review is not None or self.saved_keyboard_review is not None:
                # Keep connection on store scoped to this block.
                with store._connection(temporary, write=True) as db:
                    # Execute on db.
                    db.execute("CREATE TABLE IF NOT EXISTS qt_keyboard_meter (id INTEGER PRIMARY KEY, document TEXT NOT NULL)")
                    # Execute on db.
                    db.execute("INSERT OR REPLACE INTO qt_keyboard_meter VALUES (1, ?)", (json.dumps(self.keyboard_review, allow_nan=False),))
            # Same-directory exclusive publication: even a racing creator is not overwritten.
            publish_archive(temporary, destination, self.source if self.duet else None)
            # Use deepcopy to compute saved full review.
            self.saved_full_review = deepcopy(self.full_review)
            # Use deepcopy to compute saved keyboard review.
            self.saved_keyboard_review = deepcopy(self.keyboard_review)
            self.saved_path = destination
            self.saved_version = self.piece['version_id']
            # Use deepcopy to compute saved review.
            self.saved_review = deepcopy(self.review)
        finally:
            # Unlink on Path(temporary).
            Path(temporary).unlink(missing_ok=True)
        return destination

    # Export midi.
    def export_midi(self, destination):
        # Use path to compute destination.
        destination = Path(destination)
        # Reject this input when destination.suffix.lower() not in ('.mid', '.midi').
        if destination.suffix.lower() not in ('.mid', '.midi'):
            raise ValueError('请选择 .mid 或 .midi 文件。')
        # Reject this input when destination.exists().
        if destination.exists():
            raise FileExistsError('同名文件已存在，请选择新文件名。')
        # Use render midi on store to compute data.
        data = store._render_midi(self.piece)
        # Use named temporary file on tempfile to compute output.
        output = tempfile.NamedTemporaryFile(dir=destination.parent, delete=False)
        # Use path to compute temporary.
        temporary = Path(output.name)
        try:
            with output:
                # Write on output.
                output.write(data)
            # Handle the case where os.name == 'nt'.
            if os.name == 'nt':
                os.rename(temporary, destination)  # Windows rejects existing destinations.
            else:
                # Link on os.
                os.link(temporary, destination)
        finally:
            # Unlink on temporary.
            temporary.unlink(missing_ok=True)
        return destination

    # Close.
    def close(self):
        # Cleanup on temp.
        self.temp.cleanup()


def audio_preview(model):
    """Real peak envelope, decoded locally; failure must not become a fake waveform."""
    import numpy as np
    import soundfile as sf
    from .playback import decode_recording
    # Divide to calculate wav.
    wav = Path(model.temp.name) / 'preview.wav'
    # Decode recording.
    decode_recording(model.recording, wav)
    peaks = []
    # Keep sound file on sf scoped to this block.
    with sf.SoundFile(str(wav)) as stream:
        # Divide to calculate duration.
        duration = len(stream) / stream.samplerate
        # Round the computed start.
        start = round(model.binding['start_seconds'] * stream.samplerate)
        # Take the smallest value for finish.
        finish = min(len(stream), round(model.binding['end_seconds'] * stream.samplerate))
        # Seek on stream.
        stream.seek(start)
        # Subtract to find remaining.
        remaining = finish-start
        # Take the largest value for block.
        block = max(1, remaining // 700)
        # Keep processing while remaining > 0.
        while remaining > 0:
            # Use read on stream to compute frames.
            frames = stream.read(min(block, remaining), dtype='float32', always_2d=True)
            # Handle the case where not len(frames).
            if not len(frames):
                break
            # Adjust remaining for this step.
            remaining -= len(frames)
            # Collect float(np.max(np.abs(frames))) in peaks.
            peaks.append(float(np.max(np.abs(frames))))
    return wav, peaks, duration
