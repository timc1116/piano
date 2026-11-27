"""Bounded, source-bound beat annotations. Never writes music or quantizes notes.

An onset-supported pulse is a hypothesis, not a metric beat. Explicit downbeats
are boundaries; no boundary, beat unit, meter or missing pulse is invented.
"""
import copy
import json
import math
import sqlite3
import statistics
import uuid
from contextlib import contextmanager, ExitStack
from datetime import datetime, timezone
from pathlib import Path

from .climax_midi import canonical, digest
from . import symbolic_source as source

SCHEMA = 'beat-review-1'
METHOD = 'midi-local-onset-pulse-1'


@contextmanager
def snapshot(spec, editor_state=None, lock=False):
    """Reuse T1 raw MIDI validation and project writer reservation."""
    # Keep exit stack scoped to this block.
    with ExitStack() as stack, source.capture(spec['kind'], spec['path'], editor_state=editor_state, lock=lock) as snap:
        # Use deepcopy on copy to compute binding.
        binding = copy.deepcopy(snap['identity'])
        # Handle the case where spec['kind'] == 'project'.
        if spec['kind'] == 'project':
            from .project_store import inspect_project
            # Use inspect project to compute info.
            info = inspect_project(spec['path'])
            # Index the selected entries as binding['audio'].
            binding['audio'] = {k: info['assets'][k]['sha256'] for k in ('recording', 'transcription_input')}
            binding['audio_mapping'] = info['audio_binding']
            binding['alignment_status'] = info['audio_mapping_status']
        elif spec.get('audio'):
            # Use enter context on stack to compute audio stream.
            audio_stream = stack.enter_context(source._midi_reader(Path(spec['audio']).resolve(), lock))
            # Snapshot binding['audio'] as a dict.
            binding['audio'] = dict(path=str(Path(spec['audio']).resolve()),
                                    sha256=digest(audio_stream.read()))
            # Look up 'audio_offset_seconds' on spec for offset.
            offset = spec.get('audio_offset_seconds')
            if type(offset) not in (int, float) or not math.isfinite(offset) or offset < 0:
                raise ValueError('An explicit nonnegative audio offset is required')
            # Snapshot binding['audio_mapping'] as a dict.
            binding['audio_mapping'] = dict(start_seconds=offset)
            binding['alignment_status'] = 'caller_declared_not_acoustically_verified'
        else:
            binding['alignment_status'] = 'audio_unavailable'
        yield snap, binding


def grouped_onsets(notes, start, end):
    """40ms chord clustering anchored at the first attack; median timestamps."""
    groups = []
    # Process note from sorted(notes, key=lambda n: n['start_seconds']).
    for note in sorted(notes, key=lambda n: n['start_seconds']):
        t = note['start_seconds']
        # Handle the case where start <= t < end.
        if start <= t < end:
            # Handle the case where groups and t - groups[-1][0] <= 0.04.
            if groups and t - groups[-1][0] <= .04:
                # Collect t in groups[-1].
                groups[-1].append(t)
            else:
                # Collect t in groups.
                groups.append([t])
    return [float(statistics.median(g)) for g in groups]


def propose(onsets, start, end):
    """Adaptive observed-onset chain, with no fixed BPM or filled-in pulses.

    Median IOI initializes a *pulse level*, not a known quarter-note tempo.
    Only onset observations within 35% of a locally updated interval connect.
    Missing/offbeat attacks, abrupt changes and pauses break the chain. This
    deliberately cannot resolve syncopation or half/double-time ambiguity.
    """
    # Reject this input when not 0 <= start < end or not math.isfinite(end).
    if not 0 <= start < end or not math.isfinite(end):
        raise ValueError('Invalid selection')
    # Order the entries for times.
    times = sorted(set(float(t) for t in onsets if start <= t < end and math.isfinite(t)))
    # Collect the selected entries as intervals.
    intervals = [b-a for a, b in zip(times, times[1:]) if .12 <= b-a <= 1.5]
    # Choose period based on intervals.
    period = statistics.median(intervals) if intervals else None
    rows, breaks = [], []
    # Handle the case where len(times) >= 4 and period.
    if len(times) >= 4 and period:
        last = times[0]
        # Collect this entry in rows.
        rows.append(dict(seconds=last, break_before=True))
        # Process t from times[1:].
        for t in times[1:]:
            # Subtract to find delta.
            delta = t-last
            # Skip this entry when delta < period * 0.65.
            if delta < period*.65:
                continue
            discontinuity = delta > period*1.35
            # Handle the case where discontinuity.
            if discontinuity:
                # Collect last, t in breaks.
                breaks.append([last, t])
                # New local evidence can recover a different tempo after a pause.
                following = [b-a for a, b in zip(times, times[1:]) if a >= t and .12 <= b-a <= 1.5][:4]
                # Handle the case where following.
                if following:
                    # Use median on statistics to compute period.
                    period = statistics.median(following)
            else:
                # Combine the values for period.
                period = .6*delta + .4*period
            # Collect this entry in rows.
            rows.append(dict(seconds=t, break_before=discontinuity))
            last = t
    # Collect the selected entries as beats.
    beats = [dict(id='b%04d' % i, seconds=r['seconds'], break_before=r['break_before'],
                  downbeat=None, meter=None, pulse_unit='unknown', origin='midi_onset_candidate')
             for i, r in enumerate(rows)]
    return dict(beats=beats, inference=dict(method=METHOD, status='candidate' if beats else 'unknown',
        confidence='low' if beats else 'unknown', confidence_calibrated=False,
        meter_status='unknown', downbeat_status='unknown', onset_seconds=times,
        disconnected_intervals=breaks, initial_interval_seconds=statistics.median(intervals) if intervals else None,
        limitations=['Onsets may be subdivisions or syncopations, not beats.',
                     'Half/double pulse level and downbeat phase unresolved.',
                     'No pulse interpolation across gaps; no metric inference from MIDI tempo.',
                     'No acoustic alignment or calibrated accuracy.']))


# Validate.
def validate(document):
    if document.get('schema') != SCHEMA or document.get('status') not in ('candidate', 'user_confirmed'):
        raise ValueError('Invalid beat review schema/status')
    start, end = document['selection_seconds']
    if any(type(x) not in (int, float) or not math.isfinite(x) for x in (start, end)) or not 0 <= start < end:
        raise ValueError('Invalid selection')
    previous, ids = -1, set()
    # Process row from document['beats'].
    for row in document['beats']:
        t = row['seconds']
        if type(t) not in (int, float) or not math.isfinite(t) or not start <= t < end or t <= previous:
            raise ValueError('Beat times must strictly increase inside selection')
        if not isinstance(row['id'], str) or not row['id'] or row['id'] in ids:
            raise ValueError('Duplicate/invalid beat ID')
        if row['downbeat'] is not None and type(row['downbeat']) is not bool:
            raise ValueError('Downbeat must be true, false or unknown')
        if type(row['break_before']) is not bool or row['pulse_unit'] not in ('unknown', 'quarter', 'eighth', 'dotted_quarter'):
            raise ValueError('Invalid continuity/pulse unit')
        # Use the available row['meter'].
        if row['meter'] is not None:
            m = row['meter']
            if row['downbeat'] is not True or set(m) != {'numerator', 'denominator'}:
                raise ValueError('Meter changes require an explicit downbeat')
            if type(m['numerator']) is not int or not 1 <= m['numerator'] <= 32 or type(m['denominator']) is not int or m['denominator'] not in (1, 2, 4, 8, 16, 32):
                raise ValueError('Invalid meter')
        previous = t
        # Collect row['id'] in ids.
        ids.add(row['id'])
    if document['status'] == 'user_confirmed' and not document['beats']:
        raise ValueError('Cannot confirm an empty grid')
    # Handle the case where 'pulse_layers' in document.
    if 'pulse_layers' in document:
        from .main_pulse import validate_layers
        # Validate layers.
        validate_layers(document)
    return document


def new_candidate(spec, start, end, editor_state=None):
    # Keep snapshot scoped to this block.
    with snapshot(spec, editor_state) as (snap, binding):
        # Reject this input when end > snap['info']['clock'].duration + 1e-09.
        if end > snap['info']['clock'].duration + 1e-9:
            raise ValueError('Selection exceeds source MIDI duration')
        # Use propose to compute estimated.
        estimated = propose(grouped_onsets(snap['notes'], start, end), start, end)
    return validate(dict(schema=SCHEMA, status='candidate', source_spec=copy.deepcopy(spec), source=binding,
                         selection_seconds=[start, end], coordinate='source_midi_seconds',
                         **estimated))


def require_fresh(document, editor_state=None):
    # Keep snapshot scoped to this block.
    with snapshot(document['source_spec'], editor_state) as (_, binding):
        # Reject this input when binding != document['source'].
        if binding != document['source']:
            raise ValueError('stale_source: MIDI/project/audio changed; regenerate and review')


# Group the state and operations for history.
class History:
    """Append-only independent SQLite archive, CAS head prevents lost reviews.

    Constructing/reading does not create files. Cancel only discards memory.
    A restore is a new candidate requiring another explicit confirmation.
    """
    # Set up the history state and dependencies.
    def __init__(self, path):
        # Use path to compute path.
        self.path = Path(path)

    # Read.
    def read(self, version=None):
        # Exit early when not self.path.exists().
        if not self.path.exists():
            return None
        # Keep connect on sqlite3 scoped to this block.
        with sqlite3.connect(self.path.resolve().as_uri() + '?mode=ro', uri=True) as db:
            # Combine the values for query.
            query = 'SELECT document FROM versions ' + ('WHERE revision=?' if version is not None else 'ORDER BY revision DESC LIMIT 1')
            # Use fetchone to compute row.
            row = db.execute(query, (version,) if version is not None else ()).fetchone()
        # Handle a missing row.
        if row is None:
            raise ValueError('Unknown review revision')
        return validate(json.loads(row[0]))

    def versions(self):
        # Exit early when not self.path.exists().
        if not self.path.exists():
            return []
        # Keep connect on sqlite3 scoped to this block.
        with sqlite3.connect(self.path.resolve().as_uri() + '?mode=ro', uri=True) as db:
            return db.execute('SELECT revision, status FROM versions ORDER BY revision DESC').fetchall()

    # Append.
    def append(self, document, expected_revision, *, confirm=False, editor_state=None, action='save_candidate'):
        # Use deepcopy on copy to compute value.
        value = copy.deepcopy(document)
        # Choose value['status'] based on confirm.
        value['status'] = 'user_confirmed' if confirm else 'candidate'
        # Validate.
        validate(value)
        # Prevent an accidental database path from being the source itself.
        protected = [Path(value['source_spec']['path']).resolve()]
        # Handle the case where value['source_spec'].get('audio').
        if value['source_spec'].get('audio'):
            # Collect this entry in protected.
            protected.append(Path(value['source_spec']['audio']).resolve())
        # Reject this input when self.path.resolve() in protected.
        if self.path.resolve() in protected:
            raise ValueError('Review archive must be separate from music source')
        # Keep snapshot scoped to this block.
        with snapshot(value['source_spec'], editor_state, lock=True) as (_, binding):
            # Reject this input when binding != value['source'].
            if binding != value['source']:
                raise ValueError('stale_source: source changed; cannot save/confirm old beats')
            # Mkdir on parent.
            self.path.parent.mkdir(parents=True, exist_ok=True)
            # Keep connect on sqlite3 scoped to this block.
            with sqlite3.connect(self.path, timeout=5) as db:
                # Execute on db.
                db.execute('BEGIN IMMEDIATE')
                # Execute on db.
                db.execute('CREATE TABLE IF NOT EXISTS versions (revision INTEGER PRIMARY KEY, status TEXT NOT NULL, document TEXT NOT NULL)')
                current = db.execute('SELECT MAX(revision) FROM versions').fetchone()[0] or 0
                # Reject this input when current != expected_revision.
                if current != expected_revision:
                    raise ValueError('stale_review: another review was saved; reload')
                # Recheck external audio immediately before publication too.
                require_fresh(value, editor_state)
                # Merge these entries into value.
                value.update(revision=current+1, parent_revision=current or None,
                             restored_from_revision=document.get('restored_from_revision'),
                             action='explicit_user_confirmation' if confirm else action,
                             created_at=datetime.now(timezone.utc).isoformat())
                # Execute on db.
                db.execute('INSERT INTO versions VALUES (?, ?, ?)',
                           (value['revision'], value['status'], canonical(value).decode('utf-8')))
        return value


# Group the state and operations for edit session.
class EditSession:
    # Set up the edit session state and dependencies.
    def __init__(self, document):
        # Use deepcopy on copy to compute value.
        self.value = copy.deepcopy(document)
        self.undo_stack, self.redo_stack = [], []

    def change(self, mutate):
        # Use deepcopy on copy to compute updated.
        updated = copy.deepcopy(self.value)
        # Mutate.
        mutate(updated['beats'])
        # Sort on updated['beats'].
        updated['beats'].sort(key=lambda r: r['seconds'])
        updated['status'] = 'candidate'
        updated['edited_from_revision'] = updated.pop('revision', None) or updated.get('edited_from_revision')
        # Validate.
        validate(updated)
        # Replace.
        self.replace(updated)

    # Replace.
    def replace(self, updated):
        """Undoable document-level candidate edit (including sparse anchors)."""
        # Use deepcopy on copy to compute updated.
        updated = copy.deepcopy(updated)
        updated['status'] = 'candidate'
        updated['edited_from_revision'] = updated.pop('revision', None) or updated.get('edited_from_revision')
        # Validate.
        validate(updated)
        # Collect value in undo stack.
        self.undo_stack.append(self.value)
        # Clear on redo stack.
        self.redo_stack.clear()
        self.value = updated

    def add(self, seconds):
        # Change.
        self.change(lambda rows: rows.append(dict(id=uuid.uuid4().hex, seconds=seconds,
            downbeat=None, meter=None, pulse_unit='unknown', break_before=True, origin='manual')))

    # Update.
    def update(self, ident, **changes):
        def edit(rows):
            # Use next to compute row.
            row = next(r for r in rows if r['id'] == ident)
            # Merge these entries into row.
            row.update(changes, origin='manual')
        # Change.
        self.change(edit)

    def delete(self, ident):
        # Change.
        self.change(lambda rows: rows.__setitem__(slice(None), [r for r in rows if r['id'] != ident]))

    def undo(self):
        # Handle the case where self.undo_stack.
        if self.undo_stack:
            # Collect value in redo stack.
            self.redo_stack.append(self.value)
            # Use pop on undo stack to compute value.
            self.value = self.undo_stack.pop()

    def redo(self):
        # Handle the case where self.redo_stack.
        if self.redo_stack:
            # Collect value in undo stack.
            self.undo_stack.append(self.value)
            # Use pop on redo stack to compute value.
            self.value = self.redo_stack.pop()


def model_context(document, editor_state=None, include_candidates=False):
    """Explicit opt-in; never inserts an unbounded legacy time_grid into piece."""
    # Validate.
    validate(document)
    try:
        # Require fresh.
        require_fresh(document, editor_state)
    except (ValueError, OSError) as error:
        return dict(schema=SCHEMA, status='stale', beats=[], reason=str(error))
    if document['status'] != 'user_confirmed' and not include_candidates:
        return dict(schema=SCHEMA, status='unknown', beats=[], reason='User confirmation required')
    return dict(schema=SCHEMA, status=document['status'], source=copy.deepcopy(document['source']),
        revision=document.get('revision'), edited_from_revision=document.get('edited_from_revision'),
        selection_seconds=document['selection_seconds'],
        coordinate=document['coordinate'], beats=copy.deepcopy(document['beats']),
        pulse_role=document.get('pulse_layers', {}).get('role', 'unspecified_pulse'),
        subdivision_status='candidate' if document.get('pulse_layers') else 'unknown',
        boundaries_seconds=[r['seconds'] for r in document['beats'] if r['downbeat'] is True],
        usage='Alignment context only. No quantization. No extrapolation outside selection or across breaks. '
              'Unknown pulse units/meter/downbeats remain unknown. Explicit boundaries only; no bar numbering inferred.')


# Render clicks.
def render_clicks(samples, sample_rate, document, audio_offset_seconds=0):
    """Overlay only explicit timestamps; no extrapolated clock over a pause."""
    import numpy as np
    # Validate.
    validate(document)
    # Use copy to compute y.
    y = np.asarray(samples, dtype=float).copy()
    # Reject this input when y.ndim != 1 or not y.size or (not np.all(np.isfinite(y))).
    if y.ndim != 1 or not y.size or not np.all(np.isfinite(y)):
        raise ValueError('Expected finite mono audio')
    start, end = document['selection_seconds']
    # Normalize size to an integer.
    size = int(round((end-start)*sample_rate))
    # Normalize offset to an integer.
    offset = int(round((start+audio_offset_seconds)*sample_rate))
    # Reject this input when offset < 0 or offset + size > len(y).
    if offset < 0 or offset+size > len(y):
        raise ValueError('Audio does not cover the declared interval')
    # Use copy on y[offset:offset + size] to compute out.
    out = y[offset:offset+size].copy()
    # Divide to calculate t.
    t = np.arange(max(1, int(.035*sample_rate)))/sample_rate
    # Process row from document['beats'].
    for row in document['beats']:
        # Normalize i to an integer.
        i = int(round((row['seconds']-start)*sample_rate))
        # Scale the value for click.
        click = .18*np.sin(2*np.pi*(1320 if row['downbeat'] is True else 880)*t)*np.exp(-90*t)
        # Take the smallest value for n.
        n = min(len(click), len(out)-i)
        # Handle the case where n > 0.
        if n > 0:
            out[i:i+n] += click[:n]
    # Normalize peak to a floating-point value.
    peak = float(np.max(np.abs(out)))
    # Handle the case where peak > 0.98.
    if peak > .98:
        # Adjust out for this step.
        out *= .98/peak
    return out.astype('float32')
