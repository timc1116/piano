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
    with ExitStack() as stack, source.capture(spec['kind'], spec['path'], editor_state=editor_state, lock=lock) as snap:
        binding = copy.deepcopy(snap['identity'])
        if spec['kind'] == 'project':
            from .project_store import inspect_project
            info = inspect_project(spec['path'])
            binding['audio'] = {k: info['assets'][k]['sha256'] for k in ('recording', 'transcription_input')}
            binding['audio_mapping'] = info['audio_binding']
            binding['alignment_status'] = info['audio_mapping_status']
        elif spec.get('audio'):
            audio_stream = stack.enter_context(source._midi_reader(Path(spec['audio']).resolve(), lock))
            binding['audio'] = dict(path=str(Path(spec['audio']).resolve()),
                                    sha256=digest(audio_stream.read()))
            offset = spec.get('audio_offset_seconds')
            if type(offset) not in (int, float) or not math.isfinite(offset) or offset < 0:
                raise ValueError('An explicit nonnegative audio offset is required')
            binding['audio_mapping'] = dict(start_seconds=offset)
            binding['alignment_status'] = 'caller_declared_not_acoustically_verified'
        else:
            binding['alignment_status'] = 'audio_unavailable'
        yield snap, binding


def grouped_onsets(notes, start, end):
    """40ms chord clustering anchored at the first attack; median timestamps."""
    groups = []
    for note in sorted(notes, key=lambda n: n['start_seconds']):
        t = note['start_seconds']
        if start <= t < end:
            if groups and t - groups[-1][0] <= .04:
                groups[-1].append(t)
            else:
                groups.append([t])
    return [float(statistics.median(g)) for g in groups]


def propose(onsets, start, end):
    """Adaptive observed-onset chain, with no fixed BPM or filled-in pulses.

    Median IOI initializes a *pulse level*, not a known quarter-note tempo.
    Only onset observations within 35% of a locally updated interval connect.
    Missing/offbeat attacks, abrupt changes and pauses break the chain. This
    deliberately cannot resolve syncopation or half/double-time ambiguity.
    """
    if not 0 <= start < end or not math.isfinite(end):
        raise ValueError('Invalid selection')
    times = sorted(set(float(t) for t in onsets if start <= t < end and math.isfinite(t)))
    intervals = [b-a for a, b in zip(times, times[1:]) if .12 <= b-a <= 1.5]
    period = statistics.median(intervals) if intervals else None
    rows, breaks = [], []
    if len(times) >= 4 and period:
        last = times[0]
        rows.append(dict(seconds=last, break_before=True))
        for t in times[1:]:
            delta = t-last
            if delta < period*.65:
                continue
            discontinuity = delta > period*1.35
            if discontinuity:
                breaks.append([last, t])
                # New local evidence can recover a different tempo after a pause.
                following = [b-a for a, b in zip(times, times[1:]) if a >= t and .12 <= b-a <= 1.5][:4]
                if following:
                    period = statistics.median(following)
            else:
                period = .6*delta + .4*period
            rows.append(dict(seconds=t, break_before=discontinuity))
            last = t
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


def validate(document):
    if document.get('schema') != SCHEMA or document.get('status') not in ('candidate', 'user_confirmed'):
        raise ValueError('Invalid beat review schema/status')
    start, end = document['selection_seconds']
    if any(type(x) not in (int, float) or not math.isfinite(x) for x in (start, end)) or not 0 <= start < end:
        raise ValueError('Invalid selection')
    previous, ids = -1, set()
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
        if row['meter'] is not None:
            m = row['meter']
            if row['downbeat'] is not True or set(m) != {'numerator', 'denominator'}:
                raise ValueError('Meter changes require an explicit downbeat')
            if type(m['numerator']) is not int or not 1 <= m['numerator'] <= 32 or type(m['denominator']) is not int or m['denominator'] not in (1, 2, 4, 8, 16, 32):
                raise ValueError('Invalid meter')
        previous = t
        ids.add(row['id'])
    if document['status'] == 'user_confirmed' and not document['beats']:
        raise ValueError('Cannot confirm an empty grid')
    if 'pulse_layers' in document:
        from .main_pulse import validate_layers
        validate_layers(document)
    return document


def new_candidate(spec, start, end, editor_state=None):
    with snapshot(spec, editor_state) as (snap, binding):
        if end > snap['info']['clock'].duration + 1e-9:
            raise ValueError('Selection exceeds source MIDI duration')
        estimated = propose(grouped_onsets(snap['notes'], start, end), start, end)
    return validate(dict(schema=SCHEMA, status='candidate', source_spec=copy.deepcopy(spec), source=binding,
                         selection_seconds=[start, end], coordinate='source_midi_seconds',
                         **estimated))


def require_fresh(document, editor_state=None):
    with snapshot(document['source_spec'], editor_state) as (_, binding):
        if binding != document['source']:
            raise ValueError('stale_source: MIDI/project/audio changed; regenerate and review')


class History:
    """Append-only independent SQLite archive, CAS head prevents lost reviews.

    Constructing/reading does not create files. Cancel only discards memory.
    A restore is a new candidate requiring another explicit confirmation.
    """
    def __init__(self, path):
        self.path = Path(path)

    def read(self, version=None):
        if not self.path.exists():
            return None
        with sqlite3.connect(self.path.resolve().as_uri() + '?mode=ro', uri=True) as db:
            query = 'SELECT document FROM versions ' + ('WHERE revision=?' if version is not None else 'ORDER BY revision DESC LIMIT 1')
            row = db.execute(query, (version,) if version is not None else ()).fetchone()
        if row is None:
            raise ValueError('Unknown review revision')
        return validate(json.loads(row[0]))

    def versions(self):
        if not self.path.exists():
            return []
        with sqlite3.connect(self.path.resolve().as_uri() + '?mode=ro', uri=True) as db:
            return db.execute('SELECT revision, status FROM versions ORDER BY revision DESC').fetchall()

    def append(self, document, expected_revision, *, confirm=False, editor_state=None, action='save_candidate'):
        value = copy.deepcopy(document)
        value['status'] = 'user_confirmed' if confirm else 'candidate'
        validate(value)
        # Prevent an accidental database path from being the source itself.
        protected = [Path(value['source_spec']['path']).resolve()]
        if value['source_spec'].get('audio'):
            protected.append(Path(value['source_spec']['audio']).resolve())
        if self.path.resolve() in protected:
            raise ValueError('Review archive must be separate from music source')
        with snapshot(value['source_spec'], editor_state, lock=True) as (_, binding):
            if binding != value['source']:
                raise ValueError('stale_source: source changed; cannot save/confirm old beats')
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with sqlite3.connect(self.path, timeout=5) as db:
                db.execute('BEGIN IMMEDIATE')
                db.execute('CREATE TABLE IF NOT EXISTS versions (revision INTEGER PRIMARY KEY, status TEXT NOT NULL, document TEXT NOT NULL)')
                current = db.execute('SELECT MAX(revision) FROM versions').fetchone()[0] or 0
                if current != expected_revision:
                    raise ValueError('stale_review: another review was saved; reload')
                # Recheck external audio immediately before publication too.
                require_fresh(value, editor_state)
                value.update(revision=current+1, parent_revision=current or None,
                             restored_from_revision=document.get('restored_from_revision'),
                             action='explicit_user_confirmation' if confirm else action,
                             created_at=datetime.now(timezone.utc).isoformat())
                db.execute('INSERT INTO versions VALUES (?, ?, ?)',
                           (value['revision'], value['status'], canonical(value).decode('utf-8')))
        return value


class EditSession:
    def __init__(self, document):
        self.value = copy.deepcopy(document)
        self.undo_stack, self.redo_stack = [], []

    def change(self, mutate):
        updated = copy.deepcopy(self.value)
        mutate(updated['beats'])
        updated['beats'].sort(key=lambda r: r['seconds'])
        updated['status'] = 'candidate'
        updated['edited_from_revision'] = updated.pop('revision', None) or updated.get('edited_from_revision')
        validate(updated)
        self.replace(updated)

    def replace(self, updated):
        """Undoable document-level candidate edit (including sparse anchors)."""
        updated = copy.deepcopy(updated)
        updated['status'] = 'candidate'
        updated['edited_from_revision'] = updated.pop('revision', None) or updated.get('edited_from_revision')
        validate(updated)
        self.undo_stack.append(self.value)
        self.redo_stack.clear()
        self.value = updated

    def add(self, seconds):
        self.change(lambda rows: rows.append(dict(id=uuid.uuid4().hex, seconds=seconds,
            downbeat=None, meter=None, pulse_unit='unknown', break_before=True, origin='manual')))

    def update(self, ident, **changes):
        def edit(rows):
            row = next(r for r in rows if r['id'] == ident)
            row.update(changes, origin='manual')
        self.change(edit)

    def delete(self, ident):
        self.change(lambda rows: rows.__setitem__(slice(None), [r for r in rows if r['id'] != ident]))

    def undo(self):
        if self.undo_stack:
            self.redo_stack.append(self.value)
            self.value = self.undo_stack.pop()

    def redo(self):
        if self.redo_stack:
            self.undo_stack.append(self.value)
            self.value = self.redo_stack.pop()


def model_context(document, editor_state=None, include_candidates=False):
    """Explicit opt-in; never inserts an unbounded legacy time_grid into piece."""
    validate(document)
    try:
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


def render_clicks(samples, sample_rate, document, audio_offset_seconds=0):
    """Overlay only explicit timestamps; no extrapolated clock over a pause."""
    import numpy as np
    validate(document)
    y = np.asarray(samples, dtype=float).copy()
    if y.ndim != 1 or not y.size or not np.all(np.isfinite(y)):
        raise ValueError('Expected finite mono audio')
    start, end = document['selection_seconds']
    size = int(round((end-start)*sample_rate))
    offset = int(round((start+audio_offset_seconds)*sample_rate))
    if offset < 0 or offset+size > len(y):
        raise ValueError('Audio does not cover the declared interval')
    out = y[offset:offset+size].copy()
    t = np.arange(max(1, int(.035*sample_rate)))/sample_rate
    for row in document['beats']:
        i = int(round((row['seconds']-start)*sample_rate))
        click = .18*np.sin(2*np.pi*(1320 if row['downbeat'] is True else 880)*t)*np.exp(-90*t)
        n = min(len(click), len(out)-i)
        if n > 0:
            out[i:i+n] += click[:n]
    peak = float(np.max(np.abs(out)))
    if peak > .98:
        out *= .98/peak
    return out.astype('float32')
