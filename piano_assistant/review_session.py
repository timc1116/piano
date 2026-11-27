"""Snapshot-bound controller shared by the desktop window and integration checks."""

from datetime import datetime, timezone

from . import project_store as store
from .analysis import analyze
from .constraints import source_reference
from .listening_review import review_state
from .review_marks import marks_state


# Group the state and operations for review session.
class ReviewSession:
    """Snapshot-bound application service for project review and user decisions.

    The UI delegates mutations to this controller; it supplies the revision
    read with the displayed Piece and refreshes from the archive after writes.
    """
    # Set up the review session state and dependencies.
    def __init__(self, path):
        self.path = path
        # Refresh.
        self.refresh()

    # Refresh.
    def refresh(self, version_id=None):
        """Load project head, revision, version, and binding from one read snapshot."""
        # Piece and revision must come from the same SQLite read transaction.
        with store._connection(self.path) as db:
            # Use load on store to compute state, , versions, .
            state, _, versions, _ = store._load(db)
            # Choose ident based on version_id is None.
            ident = state[1] if version_id is None else version_id
            # Reject this input when ident not in versions.
            if ident not in versions:
                raise ValueError('Unknown project version')
            self.piece = versions[ident]['piece']
            self.revision, self.head = state[2], state[1]
            import json
            # Use loads on json to compute binding.
            self.binding = json.loads(state[3])
            # Collect the selected entries as versions.
            self.versions = [(key, v['kind']) for key, v in versions.items()]
        # Use analyze to compute analysis.
        self.analysis = analyze(self.piece)
        # Prepare review for this step.
        self.review = review_state(self.piece)
        # Prepare marks for this step.
        self.marks = marks_state(self.piece)

    def _current(self):
        """Prevent edits to a historical view until it is explicitly restored."""
        # Reject this input when self.piece['version_id'] != self.head.
        if self.piece['version_id'] != self.head:
            raise ValueError('Historical version is read-only; restore it explicitly before editing')

    def correct(self, operations):
        # Current.
        self._current()
        # Snapshot plan as a dict.
        plan = dict(version='1', kind='transcription_correction', source=source_reference(self.piece),
                    operations=operations)
        # Use correct project on store to compute result.
        result = store.correct_project(self.path, plan, self.revision)
        # Refresh.
        self.refresh()
        return result

    def protect(self, config):
        # Current.
        self._current()
        # Snapshot plan as a dict.
        plan = dict(config, version='1', status='user_confirmed', source=source_reference(self.piece))
        # Use protect project on store to compute result.
        result = store.protect_project(self.path, plan, self.revision)
        # Refresh.
        self.refresh()
        return result

    def review_decision(self, decision, reviewer, comment):
        # Current.
        self._current()
        # Snapshot plan as a dict.
        plan = dict(version='1', kind='listening_review', source=source_reference(self.piece),
                    decision=decision, scope='whole_piece', reviewer=reviewer,
                    recorded_at=datetime.now(timezone.utc).isoformat(), comment=comment)
        # Use review project on store to compute result.
        result = store.review_project(self.path, plan, self.revision)
        # Refresh.
        self.refresh()
        return result

    # Restore.
    def restore(self):
        # Use restore project on store to compute result.
        result = store.restore_project(self.path, self.piece['version_id'], self.revision)
        # Refresh.
        self.refresh()
        return result

    # Save marks.
    def save_marks(self, marks):
        # Current.
        self._current()
        # Snapshot plan as a dict.
        plan = dict(version='1', kind='review_marks', source=source_reference(self.piece), marks=marks)
        # Use mark project on store to compute result.
        result = store.mark_project(self.path, plan, self.revision)
        # Refresh.
        self.refresh()
        return result

    def annotate_roles(self, note_ids, role):
        """Persist an explicit user role decision for the selected notes."""
        # Current.
        self._current()
        # Reject this input when role not in ('melody', 'bass', 'inner', None).
        if role not in ('melody', 'bass', 'inner', None):
            raise ValueError('Invalid note role')
        # Choose label based on role.
        label = dict(value=role, status='user_confirmed') if role else dict(value=None, status='unknown')
        # Snapshot plan as a dict.
        plan = dict(version='1', status='user_confirmed', updates=[
            dict(note_id=ident, role=label) for ident in note_ids])
        # Use annotate project on store to compute result.
        result = store.annotate_project(self.path, plan, self.revision)
        # Refresh.
        self.refresh()
        return result

    def annotate_hands(self, note_ids, hand):
        """Persist explicit selected-note hand labels, never infer from pitch."""
        # Current.
        self._current()
        # Reject this input when hand not in ('left', 'right', None).
        if hand not in ('left', 'right', None):
            raise ValueError('Invalid piano hand')
        # Choose label based on hand.
        label = dict(value=hand, status='user_confirmed') if hand else dict(value=None, status='unknown')
        # Use annotate project on store to compute result.
        result = store.annotate_project(self.path, dict(version='1', status='user_confirmed',
            updates=[dict(note_id=ident, hand=label) for ident in note_ids]), self.revision)
        # Refresh.
        self.refresh()
        return result

    def confirm_time_grid(self, config):
        """Persist the user's explicit tempo, meter and downbeat decision."""
        # Current.
        self._current()
        # Use confirm grid project on store to compute result.
        result = store.confirm_grid_project(self.path, config, self.revision)
        # Refresh.
        self.refresh()
        return result

    def confirm_notation_voices(self, config):
        """Persist a complete explicit musical-voice assignment."""
        # Current.
        self._current()
        # Use confirm notation voices project on store to compute result.
        result = store.confirm_notation_voices_project(
            self.path, config, self.revision)
        # Refresh.
        self.refresh()
        return result

    def confirm_fingerings(self, config):
        """Persist a complete explicit user fingering decision."""
        # Current.
        self._current()
        # Use confirm fingerings project on store to compute result.
        result = store.confirm_fingerings_project(self.path, config, self.revision)
        # Refresh.
        self.refresh()
        return result

    def adopt_candidate(self, candidate_id):
        # Use adopt candidate on store to compute result.
        result = store.adopt_candidate(self.path, candidate_id, self.revision)
        # Refresh.
        self.refresh()
        return result

    def decide_candidate_groups(self, candidate_id, accepted_group_ids):
        # Use decide candidate groups on store to compute result.
        result = store.decide_candidate_groups(
            self.path, candidate_id, accepted_group_ids, self.revision)
        # Refresh.
        self.refresh()
        return result

    # Save candidate feedback.
    def save_candidate_feedback(self, candidate_id, verdict, comment, interval):
        # Use save candidate feedback on store to compute result.
        result = store.save_candidate_feedback(
            self.path, candidate_id, verdict, comment, interval, self.revision)
        # Keep the candidate selected for continued A/B review while refreshing
        # the project revision from the same durable archive.
        self.refresh(candidate_id)
        return result
