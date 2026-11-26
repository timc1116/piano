"""Snapshot-bound controller shared by the desktop window and integration checks."""

from datetime import datetime, timezone

from . import project_store as store
from .analysis import analyze
from .constraints import source_reference
from .listening_review import review_state
from .review_marks import marks_state


class ReviewSession:
    """Snapshot-bound application service for project review and user decisions.

    The UI delegates mutations to this controller; it supplies the revision
    read with the displayed Piece and refreshes from the archive after writes.
    """
    def __init__(self, path):
        self.path = path
        self.refresh()

    def refresh(self, version_id=None):
        """Load project head, revision, version, and binding from one read snapshot."""
        # Piece and revision must come from the same SQLite read transaction.
        with store._connection(self.path) as db:
            state, _, versions, _ = store._load(db)
            ident = state[1] if version_id is None else version_id
            if ident not in versions:
                raise ValueError('Unknown project version')
            self.piece = versions[ident]['piece']
            self.revision, self.head = state[2], state[1]
            import json
            self.binding = json.loads(state[3])
            self.versions = [(key, v['kind']) for key, v in versions.items()]
        self.analysis = analyze(self.piece)
        self.review = review_state(self.piece)
        self.marks = marks_state(self.piece)

    def _current(self):
        """Prevent edits to a historical view until it is explicitly restored."""
        if self.piece['version_id'] != self.head:
            raise ValueError('Historical version is read-only; restore it explicitly before editing')

    def correct(self, operations):
        self._current()
        plan = dict(version='1', kind='transcription_correction', source=source_reference(self.piece),
                    operations=operations)
        result = store.correct_project(self.path, plan, self.revision)
        self.refresh()
        return result

    def protect(self, config):
        self._current()
        plan = dict(config, version='1', status='user_confirmed', source=source_reference(self.piece))
        result = store.protect_project(self.path, plan, self.revision)
        self.refresh()
        return result

    def review_decision(self, decision, reviewer, comment):
        self._current()
        plan = dict(version='1', kind='listening_review', source=source_reference(self.piece),
                    decision=decision, scope='whole_piece', reviewer=reviewer,
                    recorded_at=datetime.now(timezone.utc).isoformat(), comment=comment)
        result = store.review_project(self.path, plan, self.revision)
        self.refresh()
        return result

    def restore(self):
        result = store.restore_project(self.path, self.piece['version_id'], self.revision)
        self.refresh()
        return result

    def save_marks(self, marks):
        self._current()
        plan = dict(version='1', kind='review_marks', source=source_reference(self.piece), marks=marks)
        result = store.mark_project(self.path, plan, self.revision)
        self.refresh()
        return result

    def annotate_roles(self, note_ids, role):
        """Persist an explicit user role decision for the selected notes."""
        self._current()
        if role not in ('melody', 'bass', 'inner', None):
            raise ValueError('Invalid note role')
        label = dict(value=role, status='user_confirmed') if role else dict(value=None, status='unknown')
        plan = dict(version='1', status='user_confirmed', updates=[
            dict(note_id=ident, role=label) for ident in note_ids])
        result = store.annotate_project(self.path, plan, self.revision)
        self.refresh()
        return result

    def annotate_hands(self, note_ids, hand):
        """Persist explicit selected-note hand labels, never infer from pitch."""
        self._current()
        if hand not in ('left', 'right', None):
            raise ValueError('Invalid piano hand')
        label = dict(value=hand, status='user_confirmed') if hand else dict(value=None, status='unknown')
        result = store.annotate_project(self.path, dict(version='1', status='user_confirmed',
            updates=[dict(note_id=ident, hand=label) for ident in note_ids]), self.revision)
        self.refresh()
        return result

    def confirm_time_grid(self, config):
        """Persist the user's explicit tempo, meter and downbeat decision."""
        self._current()
        result = store.confirm_grid_project(self.path, config, self.revision)
        self.refresh()
        return result

    def confirm_notation_voices(self, config):
        """Persist a complete explicit musical-voice assignment."""
        self._current()
        result = store.confirm_notation_voices_project(
            self.path, config, self.revision)
        self.refresh()
        return result

    def confirm_fingerings(self, config):
        """Persist a complete explicit user fingering decision."""
        self._current()
        result = store.confirm_fingerings_project(self.path, config, self.revision)
        self.refresh()
        return result

    def adopt_candidate(self, candidate_id):
        result = store.adopt_candidate(self.path, candidate_id, self.revision)
        self.refresh()
        return result

    def decide_candidate_groups(self, candidate_id, accepted_group_ids):
        result = store.decide_candidate_groups(
            self.path, candidate_id, accepted_group_ids, self.revision)
        self.refresh()
        return result

    def save_candidate_feedback(self, candidate_id, verdict, comment, interval):
        result = store.save_candidate_feedback(
            self.path, candidate_id, verdict, comment, interval, self.revision)
        # Keep the candidate selected for continued A/B review while refreshing
        # the project revision from the same durable archive.
        self.refresh(candidate_id)
        return result
