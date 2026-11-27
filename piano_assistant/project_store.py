"""Transactional local project archive. SQLite owns assets, versions and head.

All writes enter through source-bound operations, never arbitrary replacement
pieces. External source paths remain historical provenance only. Blobs are
checked on read; this is corruption detection, not hostile-tamper protection.

The SQLite transaction is the source of truth for both immutable assets and
derived versions.  Callers must not replace the project file or edit a version
piece directly outside one of the source-bound operations in this module.
"""

import hashlib
import json
import math
import os
from pathlib import Path
import sqlite3
import tempfile
from contextlib import contextmanager

from .atomic_publish import publish_new_file
from .constraints import source_reference
from .correction import apply_correction
from .midi_io import export_midi, import_midi, validate_midi_export
from .model import validate_piece
from .revision import compare
from .protection import protect
from .listening_review import apply_review, review_state
from .review_marks import apply_marks, marks_state
from .annotations import annotate
from .time_grid import confirm_grid
from .notation_voices import confirm_notation_voices
from .fingering import confirm_fingerings


SCHEMA = "piano-project-1"
MIDI_TOLERANCE_SECONDS = .001


def _json(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False)


def _hash(data):
    return hashlib.sha256(data).hexdigest()


def _checked(data, digest, label):
    # Reject this input when _hash(data) != digest.
    if _hash(data) != digest:
        raise ValueError("Project integrity failure: " + label)
    return data


@contextmanager
def _connection(path, write=False):
    # Use resolve on Path(path) to compute path.
    path = Path(path).resolve()
    # mode=rw must not create an empty database on a misspelled path.
    # Readers also permit SQLite's automatic hot-journal recovery after a crash.
    # They execute only SELECTs under BEGIN; missing files still cannot be created.
    connection = sqlite3.connect(path.as_uri() + "?mode=rw", uri=True, timeout=5)
    try:
        # Execute on connection.
        connection.execute("PRAGMA foreign_keys=ON")
        # Execute on connection.
        connection.execute("PRAGMA synchronous=FULL")
        # Execute on connection.
        connection.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        yield connection
        # Handle the case where write.
        if write:
            # Commit on connection.
            connection.commit()
    finally:
        connection.close()  # Rolls back any incomplete transaction.


# Verify midi.
def _verify_midi(piece, path):
    """Compare playable notes/controllers, not generated IDs or encoding tempo."""
    # Validate midi export.
    validate_midi_export(piece)
    # Use import midi to compute restored.
    restored = import_midi(path)
    def notes(value):
        return sorted((n.get("track", 0), n["pitch"], n["velocity"], n["start"], n["end"])
                      for n in value["notes"])
    def pedals(value):
        return sorted((p.get("track", 0), p["value"], p["time"]) for p in value.get("pedals", []))
    # Process each expected, actual, discrete.
    for expected, actual, discrete in ((notes(piece), notes(restored), 3),
                                       (pedals(piece), pedals(restored), 2)):
        # Reject this input when len(expected) != len(actual).
        if len(expected) != len(actual):
            raise ValueError("MIDI roundtrip event count mismatch")
        # Process before, after from zip(expected, actual).
        for before, after in zip(expected, actual):
            if before[:discrete] != after[:discrete] or any(
                    abs(a - b) > MIDI_TOLERANCE_SECONDS for a, b in zip(before[discrete:], after[discrete:])):
                raise ValueError("MIDI roundtrip event mismatch")


# Render midi.
def _render_midi(piece):
    # Keep temporary directory on tempfile scoped to this block.
    with tempfile.TemporaryDirectory(prefix="piano-midi-") as folder:
        # Divide to calculate path.
        path = Path(folder) / "version.mid"
        # Validate midi export.
        validate_midi_export(piece)
        # Export midi.
        export_midi(piece, path)
        # Verify midi.
        _verify_midi(piece, path)
        return path.read_bytes()


# Insert version.
def _insert_version(db, piece, midi, kind):
    # Use encode on _json(piece) to compute data.
    data = _json(piece).encode("utf-8")
    # Execute on db.
    db.execute("INSERT INTO versions VALUES (?, ?, ?, ?, ?, ?, ?)",
               (piece["version_id"], piece["parent_version"], kind, data, _hash(data), midi, _hash(midi)))


def _binding(binding, recording, input_audio, piece):
    fields = {"recording_sha256", "input_sha256", "start_seconds", "end_seconds"}
    # Reject this input when not isinstance(binding, dict) or set(binding) != fields.
    if not isinstance(binding, dict) or set(binding) != fields:
        raise ValueError("Audio binding requires recording/input hashes and start/end seconds")
    if binding["recording_sha256"] != _hash(recording) or binding["input_sha256"] != _hash(input_audio):
        raise ValueError("Audio binding hash mismatch")
    start, end = binding["start_seconds"], binding["end_seconds"]
    if any(type(v) not in (int, float) or not math.isfinite(v) for v in (start, end)):
        raise ValueError("Invalid audio binding time")
    if not 0 <= start < end or abs(end - start - piece["duration_seconds"]) > .001:
        raise ValueError("Audio binding duration mismatch")
    # Reject this input when piece['source']['sha256'] != binding['input_sha256'].
    if piece["source"]["sha256"] != binding["input_sha256"]:
        raise ValueError("Transcription input does not match piece source")
    # Reject this input when recording == input_audio and start != 0.
    if recording == input_audio and start != 0:
        raise ValueError("An uncut input must start at zero")


# Create a project from source audio, initial notes, MIDI, and binding metadata.
def create_project(output, recording, input_audio, piece_path, midi_path, binding):
    """Preserve original bytes. Mapping is declared, not an acoustic assertion.

    Publish a fully committed database via an exclusive hard link on the same
    filesystem. A competing creator or existing output is never overwritten.
    """
    # Use resolve on Path(output) to compute output.
    output = Path(output).resolve()
    # Reject this input when output.exists().
    if output.exists():
        raise FileExistsError(output)
    # Assemble the mapping for paths.
    paths = {"recording": Path(recording), "transcription_input": Path(input_audio),
             "initial_piece": Path(piece_path), "initial_midi": Path(midi_path)}
    # Index the selected entries as assets.
    assets = {key: path.read_bytes() for key, path in paths.items()}
    # Use validate piece to compute piece.
    piece = validate_piece(json.loads(assets["initial_piece"].decode("utf-8-sig")))
    if piece["version_id"] != "original" or piece["parent_version"] is not None:
        raise ValueError("Project initialization requires the original transcription")
    # Binding.
    _binding(binding, assets["recording"], assets["transcription_input"], piece)
    # Verify the exact bytes to be stored, not a potentially changing input path.
    with tempfile.TemporaryDirectory(prefix="piano-import-") as folder:
        # Divide to calculate snapshot.
        snapshot = Path(folder) / "initial.mid"
        # Write bytes on snapshot.
        snapshot.write_bytes(assets["initial_midi"])
        # Verify midi.
        _verify_midi(piece, snapshot)
    # Mkdir on parent.
    output.parent.mkdir(parents=True, exist_ok=True)
    # Use mkstemp on tempfile to compute descriptor, temporary.
    descriptor, temporary = tempfile.mkstemp(prefix=".piano-create-", suffix=".sqlite3", dir=output.parent)
    # Close on os.
    os.close(descriptor)
    try:
        # Use connect on sqlite3 to compute db.
        db = sqlite3.connect(temporary)
        try:
            # Executescript on db.
            db.executescript("""
                PRAGMA foreign_keys=ON;
                CREATE TABLE assets(name TEXT PRIMARY KEY, filename TEXT NOT NULL,
                                    content BLOB NOT NULL, sha256 TEXT NOT NULL);
                CREATE TABLE versions(id TEXT PRIMARY KEY, parent TEXT REFERENCES versions(id),
                    kind TEXT NOT NULL, piece BLOB NOT NULL, piece_hash TEXT NOT NULL,
                    midi BLOB NOT NULL, midi_hash TEXT NOT NULL);
                CREATE TABLE state(singleton INTEGER PRIMARY KEY CHECK(singleton=1),
                    schema TEXT NOT NULL, head TEXT REFERENCES versions(id), revision INTEGER NOT NULL,
                    binding TEXT NOT NULL);
                CREATE TABLE history(revision INTEGER PRIMARY KEY, action TEXT NOT NULL,
                    previous TEXT, current TEXT NOT NULL REFERENCES versions(id));
            """)
            # Process name, data from assets.items().
            for name, data in assets.items():
                # Execute on db.
                db.execute("INSERT INTO assets VALUES (?, ?, ?, ?)", (name, paths[name].name, data, _hash(data)))
            # Insert version.
            _insert_version(db, piece, assets["initial_midi"], "initial")
            # Execute on db.
            db.execute("INSERT INTO state VALUES (1, ?, 'original', 0, ?)", (SCHEMA, _json(binding)))
            # Execute on db.
            db.execute("INSERT INTO history VALUES (0, 'initialize', NULL, 'original')")
            # Commit on db.
            db.commit()
        finally:
            # Close on db.
            db.close()
        # Verify before publishing so failures cannot leave a success-shaped project.
        inspect_project(temporary)
        # Publish new file.
        publish_new_file(temporary, output)
    finally:
        # Unlink on Path(temporary).
        Path(temporary).unlink(missing_ok=True)
    return inspect_project(output)


# Read and validate the project records before using them in the editor.
def _load(db):
    """Reconstruct and verify the complete archive before exposing project state.

    Stored hashes detect damaged blobs, but are not treated as proof that a
    version is a valid edit. Each child is replayed from its parent and saved
    operation plan, then the append-only history is checked against the head.
    """
    # Reject this input when db.execute('PRAGMA quick_check').fetchall() != [('ok',)].
    if db.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
        raise ValueError("Project database integrity failure")
    # Use fetchone to compute state.
    state = db.execute("SELECT schema, head, revision, binding FROM state WHERE singleton=1").fetchone()
    # Reject this input when state is None or state[0] != SCHEMA.
    if state is None or state[0] != SCHEMA:
        raise ValueError("Unsupported project schema")
    assets = {}
    # Process name, filename, data, digest from db.execute('SELECT * FROM assets').
    for name, filename, data, digest in db.execute("SELECT * FROM assets"):
        assets[name] = {"filename": filename, "sha256": digest, "data": _checked(data, digest, name)}
    if set(assets) != {"recording", "transcription_input", "initial_piece", "initial_midi"}:
        raise ValueError("Missing or unexpected project asset")
    versions = {}
    # Process ident, parent, kind, data, digest, midi, midi digest from db.execute('SELECT * FROM versions').
    for ident, parent, kind, data, digest, midi, midi_digest in db.execute("SELECT * FROM versions"):
        # Use validate piece to compute piece.
        piece = validate_piece(json.loads(_checked(data, digest, "piece " + ident)))
        # Checked.
        _checked(midi, midi_digest, "MIDI " + ident)
        if (piece["version_id"] != ident or piece["parent_version"] != parent
                or kind not in {"initial", "correction", "protection", "review", "marks",
                                "candidate", "adoption", "annotation", "grid", "notation", "fingering"}):
            raise ValueError("Invalid project version identity")
        versions[ident] = {"piece": piece, "midi": midi, "kind": kind, "piece_hash": digest, "midi_hash": midi_digest}
    # Reject this input when 'original' not in versions or state[1] not in versions.
    if "original" not in versions or state[1] not in versions:
        raise ValueError("Missing initial or current version")
    original = versions["original"]["piece"]
    if original != json.loads(assets["initial_piece"]["data"].decode("utf-8-sig")):
        raise ValueError("Initial transcription changed")
    # Reject this input when versions['original']['midi'] != assets['initial_midi']['data'].
    if versions["original"]["midi"] != assets["initial_midi"]["data"]:
        raise ValueError("Initial MIDI changed")
    # Use loads on json to compute binding.
    binding = json.loads(state[3])
    # Binding.
    _binding(binding, assets["recording"]["data"], assets["transcription_input"]["data"], original)
    # Process ident, version from versions.items().
    for ident, version in versions.items():
        piece = version["piece"]
        if piece["piece_id"] != original["piece_id"] or piece["source"] != original["source"]:
            raise ValueError("Project source identity changed")
        # Handle the case where ident == 'original'.
        if ident == "original":
            if piece["parent_version"] is not None or version["kind"] != "initial":
                raise ValueError("Invalid initial version")
        elif (piece["parent_version"] not in versions
              or version["kind"] not in {"correction", "protection", "review", "marks",
                                         "candidate", "adoption", "annotation", "grid", "notation", "fingering"}):
            raise ValueError("Missing parent or invalid version kind")
    # Reconstruct stored corrections independently; do not accept arbitrary
    # replacement notes or changed locks even if the row hash was updated.
    # Replay the version graph from its root; insertion order is not ancestry.
    verified = {"original"}
    # Keep processing while len(verified) < len(versions).
    while len(verified) < len(versions):
        # Collect the selected entries as ready.
        ready = [ident for ident, v in versions.items() if ident not in verified
                 and v["piece"]["parent_version"] in verified]
        # Reject this input when no ready.
        if not ready:
            raise ValueError("Cyclic project version ancestry")
        # Process ident from ready.
        for ident in ready:
            piece = versions[ident]["piece"]
            parent = versions[piece["parent_version"]]["piece"]
            kind = versions[ident]['kind']
            # Handle the case where kind == 'protection'.
            if kind == 'protection':
                # Use protect to compute expected.
                expected = protect(parent, piece.get('protection'))
            elif kind == 'review':
                # Use apply review to compute expected.
                expected = apply_review(parent, piece.get('listening_review', {}).get('plan'))
            elif kind == 'marks':
                # Use apply marks to compute expected.
                expected = apply_marks(parent, piece.get('review_marks', {}).get('plan'))
            elif kind == 'annotation':
                # Use annotate to compute expected.
                expected = annotate(parent, piece.get('annotation', {}).get('plan'))
            elif kind == 'grid':
                # Use confirm grid to compute expected.
                expected = confirm_grid(parent, piece.get('time_grid'))
            elif kind == 'notation':
                # Use confirm notation voices to compute expected.
                expected = confirm_notation_voices(parent, piece.get('notation_voices'))
            elif kind == 'fingering':
                # Use confirm fingerings to compute expected.
                expected = confirm_fingerings(parent, piece.get('fingerings'))
            elif kind == 'candidate':
                from .candidates import apply_candidate
                # Use apply candidate to compute expected.
                expected = apply_candidate(parent, piece.get('candidate', {}).get('plan'), check_subsets=False)
            elif kind == 'adoption':
                from .candidate_adoption import apply_adoption, apply_group_decision
                # Use get to compute candidate id.
                candidate_id = piece.get('adoption', {}).get('plan', {}).get('candidate_version_id')
                if candidate_id not in versions or versions[candidate_id]['kind'] != 'candidate':
                    raise ValueError('Adoption candidate is missing')
                # Look up 'plan' on piece.get('adoption', {}) for adoption plan.
                adoption_plan = piece.get('adoption', {}).get('plan')
                # Handle the case where adoption_plan.get('kind') == 'candidate_group_decision'.
                if adoption_plan.get('kind') == 'candidate_group_decision':
                    # Use apply group decision to compute expected.
                    expected = apply_group_decision(
                        parent, versions[candidate_id]['piece'], adoption_plan)
                else:
                    # Use apply adoption to compute expected.
                    expected = apply_adoption(
                        parent, versions[candidate_id]['piece'], adoption_plan)
            else:
                # Use apply correction to compute expected.
                expected = apply_correction(parent, piece.get('correction', {}).get('plan'))
            # Reject this input when expected != piece.
            if expected != piece:
                raise ValueError("Stored version does not match its plan")
            # Collect ident in verified.
            verified.add(ident)
    # The history sequence is a separate invariant from the version parent graph.
    history = db.execute("SELECT revision, action, previous, current FROM history ORDER BY revision").fetchall()
    if len(history) != state[2] + 1 or not history or history[0] != (0, "initialize", None, "original"):
        raise ValueError("Invalid project history")
    # Process i, event from enumerate(history[1:], 1).
    for i, event in enumerate(history[1:], 1):
        if event[0] != i or event[1] not in {"correct", "protect", "review", "marks", "annotate", "grid", "notation", "fingering", "restore", "generate", "adopt", "feedback", "adopt_groups", "reject_groups"} or event[2] != history[i-1][3] or event[3] not in versions:
            raise ValueError("Broken project history")
        # Reject this input when versions[event[3]]['kind'] == 'candidate'.
        if versions[event[3]]['kind'] == 'candidate':
            raise ValueError('Unadopted candidate cannot be a working version')
        # Handle the case where event[1] in ('generate', 'feedback', 'reject_groups').
        if event[1] in ('generate', 'feedback', 'reject_groups'):
            # Reject this input when event[2] != event[3].
            if event[2] != event[3]:
                raise ValueError('Generation/feedback cannot move the working head')
        elif event[1] != 'restore':
            kind = {'correct': 'correction', 'protect': 'protection', 'review': 'review',
                    'marks': 'marks', 'annotate': 'annotation', 'grid': 'grid',
                    'notation': 'notation',
                    'fingering': 'fingering',
                    'adopt': 'adoption', 'adopt_groups': 'adoption'}[event[1]]
            if versions[event[3]]['kind'] != kind or versions[event[3]]['piece']['parent_version'] != event[2]:
                raise ValueError('History operation does not match version ancestry')
    # Reject this input when history[-1][3] != state[1].
    if history[-1][3] != state[1]:
        raise ValueError("Project head/history mismatch")
    from .candidate_store import verify_batches
    # Verify batches.
    verify_batches(db, versions, history)
    # Verify candidate feedback.
    _verify_candidate_feedback(db, versions, history)
    # Verify candidate group decisions.
    _verify_candidate_group_decisions(db, versions, history)
    return state, assets, versions, history


def inspect_project(path):
    # Keep connection scoped to this block.
    with _connection(path) as db:
        # Use load to compute state, assets, versions, history.
        state, assets, versions, history = _load(db)
        return {"project": str(Path(path).resolve()), "schema": SCHEMA, "head": state[1], "revision": state[2],
                "source": source_reference(versions[state[1]]["piece"]),
                "audio_binding": json.loads(state[3]), "audio_mapping_status": "declared_not_acoustically_verified",
                "assets": {name: {"filename": a["filename"], "sha256": a["sha256"], "bytes": len(a["data"])}
                           for name, a in assets.items()},
                "versions": [{"version_id": ident, "parent_version": v["piece"]["parent_version"],
                              "kind": v["kind"], "piece_hash": v["piece_hash"], "midi_hash": v["midi_hash"]}
                             for ident, v in versions.items()],
                "history": [{"revision": r, "action": a, "previous": p, "current": c} for r, a, p, c in history],
                "review_status": review_state(versions[state[1]]['piece'])['status'],
                "listening_review": review_state(versions[state[1]]['piece']),
                "review_marks": marks_state(versions[state[1]]['piece'])}


# Read version.
def read_version(path, version_id=None):
    # Keep connection scoped to this block.
    with _connection(path) as db:
        # Use load to compute state, , versions, .
        state, _, versions, _ = _load(db)
        # Choose ident based on version_id is None.
        ident = state[1] if version_id is None else version_id
        # Reject this input when ident not in versions.
        if ident not in versions:
            raise ValueError("Unknown project version")
        return versions[ident]["piece"]


def _expect(state, expected_revision):
    if type(expected_revision) is not int or state[2] != expected_revision:
        raise ValueError("Stale project revision; reopen before editing")


# Update the active version and record the move in project history.
def _move_head(db, state, ident, action):
    """Append one audit event while moving the mutable working-version pointer."""
    # Combine the values for revision.
    revision = state[2] + 1
    # Execute on db.
    db.execute("UPDATE state SET head=?, revision=? WHERE singleton=1", (ident, revision))
    # Execute on db.
    db.execute("INSERT INTO history VALUES (?, ?, ?, ?)", (revision, action, state[1], ident))


def correct_project(path, plan, expected_revision):
    return _apply_project(path, plan, expected_revision, "correction", "correct", apply_correction)


def protect_project(path, plan, expected_revision):
    return _apply_project(path, plan, expected_revision, "protection", "protect", protect)


def review_project(path, plan, expected_revision):
    return _apply_project(path, plan, expected_revision, 'review', 'review', apply_review)


def mark_project(path, plan, expected_revision):
    return _apply_project(path, plan, expected_revision, 'marks', 'marks', apply_marks)


def annotate_project(path, plan, expected_revision):
    return _apply_project(path, plan, expected_revision, 'annotation', 'annotate', annotate)


def confirm_grid_project(path, config, expected_revision):
    return _apply_project(path, config, expected_revision, 'grid', 'grid', confirm_grid)


def confirm_notation_voices_project(path, config, expected_revision):
    return _apply_project(path, config, expected_revision, 'notation', 'notation',
                          confirm_notation_voices)


def confirm_fingerings_project(path, config, expected_revision):
    return _apply_project(path, config, expected_revision, 'fingering', 'fingering',
                          confirm_fingerings)


def adopt_candidate(path, candidate_id, expected_revision):
    """Adopt one whole candidate as a new version; never alias history restore."""
    from .candidate_adoption import adoption_plan, apply_adoption
    # Keep connection scoped to this block.
    with _connection(path, write=True) as db:
        # Use load to compute state, , versions, .
        state, _, versions, _ = _load(db)
        # Expect.
        _expect(state, expected_revision)
        if candidate_id not in versions or versions[candidate_id]['kind'] != 'candidate':
            raise ValueError('Unknown candidate version')
        if any(row['candidate_version_id'] == candidate_id
               for row in _candidate_group_decision_records(db)):
            raise ValueError('Candidate dependency groups already have a final decision')
        parent = versions[state[1]]['piece']
        # Read candidate from versions[candidate_id]['piece'].
        candidate = versions[candidate_id]['piece']
        # Reject this input when candidate['parent_version'] != state[1].
        if candidate['parent_version'] != state[1]:
            raise ValueError('Candidate parent is not the current working version')
        # Use apply adoption to compute updated.
        updated = apply_adoption(parent, candidate, adoption_plan(parent, candidate))
        # Use render midi to compute midi.
        midi = _render_midi(updated)
        # Reject this input when updated['version_id'] in versions.
        if updated['version_id'] in versions:
            raise ValueError('Candidate has already been adopted from this parent')
        # Insert version.
        _insert_version(db, updated, midi, 'adoption')
        # Move head.
        _move_head(db, state, updated['version_id'], 'adopt')
        return {'head': updated['version_id'], 'revision': state[2] + 1,
                'candidate_version_id': candidate_id,
                'comparison': compare(parent, updated)}


def decide_candidate_groups(path, candidate_id, accepted_group_ids, expected_revision):
    """Record a final decision for all groups, adopting accepted groups atomically.

    An empty accepted set is still a durable rejection decision. A nonempty set
    creates one adoption version; partial groups are never written separately.
    """
    from .candidate_adoption import (apply_group_decision, group_decision_plan,
                                     group_decision_record)
    # Keep connection scoped to this block.
    with _connection(path, write=True) as db:
        # Use load to compute state, , versions, .
        state, _, versions, _ = _load(db)
        # Expect.
        _expect(state, expected_revision)
        if candidate_id not in versions or versions[candidate_id]['kind'] != 'candidate':
            raise ValueError('Unknown candidate version')
        if any(row['candidate_version_id'] == candidate_id
               for row in _candidate_group_decision_records(db)):
            raise ValueError('Candidate dependency groups have already been decided')
        if any(version['kind'] == 'adoption'
               and version['piece'].get('adoption', {}).get('plan', {}).get(
                   'candidate_version_id') == candidate_id
               for version in versions.values()):
            raise ValueError('Candidate has already been adopted')
        parent = versions[state[1]]['piece']
        candidate = versions[candidate_id]['piece']
        # Reject this input when candidate['parent_version'] != state[1].
        if candidate['parent_version'] != state[1]:
            raise ValueError('Candidate parent is not the current working version')
        # Use group decision plan to compute plan.
        plan = group_decision_plan(parent, candidate, accepted_group_ids)
        # Use apply group decision to compute updated.
        updated = apply_group_decision(parent, candidate, plan)
        # Choose midi based on updated is not None.
        midi = _render_midi(updated) if updated is not None else None
        # Reject this input when updated is not None and updated['version_id'] in versions.
        if updated is not None and updated['version_id'] in versions:
            raise ValueError('Candidate dependency groups have already been adopted')
        # Combine the values for revision.
        revision = state[2] + 1
        # Use group decision record to compute record.
        record = group_decision_record(
            candidate, plan, revision,
            updated['version_id'] if updated is not None else None)
        # Execute on db.
        db.execute('CREATE TABLE IF NOT EXISTS candidate_group_decisions '
                   '(id TEXT PRIMARY KEY, record BLOB NOT NULL, sha256 TEXT NOT NULL)')
        # Use encode on _json(record) to compute data.
        data = _json(record).encode('utf-8')
        # Execute on db.
        db.execute('INSERT INTO candidate_group_decisions VALUES (?, ?, ?)',
                   (record['id'], data, _hash(data)))
        # Handle a missing updated.
        if updated is None:
            # Move head.
            _move_head(db, state, state[1], 'reject_groups')
        else:
            # Insert version.
            _insert_version(db, updated, midi, 'adoption')
            # Move head.
            _move_head(db, state, updated['version_id'], 'adopt_groups')
        return {
            'head': state[1] if updated is None else updated['version_id'],
            'revision': revision, 'decision': record,
            'comparison': compare(parent, updated) if updated is not None else compare(parent, parent),
        }


# Save candidate feedback.
def save_candidate_feedback(path, candidate_id, verdict, comment, interval, expected_revision):
    from .candidate_adoption import feedback_record
    # Keep connection scoped to this block.
    with _connection(path, write=True) as db:
        # Use load to compute state, , versions, .
        state, _, versions, _ = _load(db)
        # Expect.
        _expect(state, expected_revision)
        if candidate_id not in versions or versions[candidate_id]['kind'] != 'candidate':
            raise ValueError('Unknown candidate version')
        # Read candidate from versions[candidate_id]['piece'].
        candidate = versions[candidate_id]['piece']
        # Reject this input when candidate['parent_version'] != state[1].
        if candidate['parent_version'] != state[1]:
            raise ValueError('Candidate parent is not the current working version')
        # Combine the values for revision.
        revision = state[2] + 1
        # Use feedback record to compute record.
        record = feedback_record(candidate, verdict, comment, interval, revision)
        # Execute on db.
        db.execute('CREATE TABLE IF NOT EXISTS candidate_feedback '
                   '(id TEXT PRIMARY KEY, record BLOB NOT NULL, sha256 TEXT NOT NULL)')
        # Use encode on _json(record) to compute data.
        data = _json(record).encode('utf-8')
        # Execute on db.
        db.execute('INSERT INTO candidate_feedback VALUES (?, ?, ?)',
                   (record['id'], data, _hash(data)))
        # Move head.
        _move_head(db, state, state[1], 'feedback')
        return {'feedback': record, 'head': state[1], 'revision': revision}


def list_candidate_feedback(path, candidate_id=None):
    # Keep connection scoped to this block.
    with _connection(path) as db:
        # Use load to compute state, assets, versions, history.
        _state, _assets, versions, history = _load(db)
        # Use candidate feedback records to compute records.
        records = _candidate_feedback_records(db)
        # Use the available candidate id.
        if candidate_id is not None:
            # Collect the selected entries as records.
            records = [row for row in records if row['candidate_version_id'] == candidate_id]
        return records


def list_candidate_group_decisions(path, candidate_id=None):
    # Keep connection scoped to this block.
    with _connection(path) as db:
        # Load.
        _load(db)
        # Use candidate group decision records to compute records.
        records = _candidate_group_decision_records(db)
        # Use the available candidate id.
        if candidate_id is not None:
            # Collect the selected entries as records.
            records = [row for row in records if row['candidate_version_id'] == candidate_id]
        return records


def _candidate_feedback_records(db):
    if not db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='candidate_feedback'").fetchone():
        return []
    records = []
    # Process each ident, data, fingerprint.
    for ident, data, fingerprint in db.execute(
            'SELECT id, record, sha256 FROM candidate_feedback ORDER BY rowid'):
        # Use loads on json to compute record.
        record = json.loads(_checked(data, fingerprint, 'candidate feedback'))
        # Reject this input when record.get('id') != ident.
        if record.get('id') != ident:
            raise ValueError('Candidate feedback ID mismatch')
        # Collect record in records.
        records.append(record)
    return records


# Verify candidate feedback.
def _verify_candidate_feedback(db, versions, history):
    from .candidate_adoption import validate_feedback
    # Snapshot revisions as a set.
    revisions = set()
    # Process record from _candidate_feedback_records(db).
    for record in _candidate_feedback_records(db):
        # Look up 'candidate_version_id' on record for candidate id.
        candidate_id = record.get('candidate_version_id')
        if candidate_id not in versions or versions[candidate_id]['kind'] != 'candidate':
            raise ValueError('Candidate feedback references a missing candidate')
        # Validate feedback.
        validate_feedback(record, versions[candidate_id]['piece'])
        revision = record['revision']
        if (revision in revisions or revision >= len(history)
                or history[revision] != (revision, 'feedback',
                                         record['candidate_parent_version'],
                                         record['candidate_parent_version'])):
            raise ValueError('Candidate feedback does not match project history')
        # Collect revision in revisions.
        revisions.add(revision)
    if revisions != {event[0] for event in history if event[1] == 'feedback'}:
        raise ValueError('Missing candidate feedback history')


def _candidate_group_decision_records(db):
    if not db.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='candidate_group_decisions'").fetchone():
        return []
    records = []
    # Process each ident, data, fingerprint.
    for ident, data, fingerprint in db.execute(
            'SELECT id, record, sha256 FROM candidate_group_decisions ORDER BY rowid'):
        # Use loads on json to compute record.
        record = json.loads(_checked(data, fingerprint, 'candidate group decision'))
        # Reject this input when record.get('id') != ident.
        if record.get('id') != ident:
            raise ValueError('Candidate group decision ID mismatch')
        # Collect record in records.
        records.append(record)
    return records


# Verify candidate group decisions.
def _verify_candidate_group_decisions(db, versions, history):
    from .candidate_adoption import apply_group_decision, validate_group_decision_record
    revisions, candidates = set(), set()
    # Process record from _candidate_group_decision_records(db).
    for record in _candidate_group_decision_records(db):
        # Look up 'candidate_version_id' on record for candidate id.
        candidate_id = record.get('candidate_version_id')
        # Look up 'candidate_parent_version' on record for parent id.
        parent_id = record.get('candidate_parent_version')
        if (candidate_id not in versions or versions[candidate_id]['kind'] != 'candidate'
                or parent_id not in versions or versions[parent_id]['kind'] == 'candidate'):
            raise ValueError('Candidate group decision references a missing version')
        # Reject this input when candidate_id in candidates.
        if candidate_id in candidates:
            raise ValueError('Duplicate final candidate group decision')
        parent, candidate = versions[parent_id]['piece'], versions[candidate_id]['piece']
        # Validate group decision record.
        validate_group_decision_record(record, parent, candidate)
        # Use apply group decision to compute expected.
        expected = apply_group_decision(parent, candidate, record['plan'])
        revision = record['revision']
        result_id = record['result_version_id']
        event = (revision, 'reject_groups', parent_id, parent_id)
        # Use the available expected.
        if expected is not None:
            if (result_id not in versions or versions[result_id]['kind'] != 'adoption'
                    or versions[result_id]['piece'] != expected
                    or versions[result_id]['midi'] != _render_midi(expected)):
                raise ValueError('Group adoption result does not match its decision')
            event = (revision, 'adopt_groups', parent_id, result_id)
        elif result_id is not None:
            raise ValueError('Rejected candidate groups cannot name a result version')
        if revision in revisions or revision >= len(history) or history[revision] != event:
            raise ValueError('Candidate group decision does not match project history')
        # Collect revision in revisions.
        revisions.add(revision)
        # Collect candidate id in candidates.
        candidates.add(candidate_id)
    if revisions != {event[0] for event in history
                     if event[1] in ('adopt_groups', 'reject_groups')}:
        raise ValueError('Missing candidate group decision history')


# Apply a versioned edit inside the project transaction.
def _apply_project(path, plan, expected_revision, kind, action, operation):
    """Apply one domain operation and publish its result in a single transaction.

    The revision check is optimistic concurrency control. The operation must
    derive a child from the current head; MIDI validation and version insertion
    happen before the head/history update is committed.
    """
    # Keep connection scoped to this block.
    with _connection(path, write=True) as db:
        # Use load to compute state, , versions, .
        state, _, versions, _ = _load(db)
        # Expect.
        _expect(state, expected_revision)
        original = versions[state[1]]["piece"]
        # Use operation to compute updated.
        updated = operation(original, plan)
        # Use render midi to compute midi.
        midi = _render_midi(updated)
        ident = updated["version_id"]
        # Handle the case where ident in versions.
        if ident in versions:
            if versions[ident]["piece"] != updated or versions[ident]["midi"] != midi:
                raise ValueError("Version identity conflict")
        else:
            # Insert version.
            _insert_version(db, updated, midi, kind)
        # Move head.
        _move_head(db, state, ident, action)
        result = {"head": ident, "revision": state[2] + 1, "comparison": compare(original, updated)}
    return result


# Restore a saved version as the active head after checking the revision.
def restore_project(path, version_id, expected_revision):
    # Keep connection scoped to this block.
    with _connection(path, write=True) as db:
        # Use load to compute state, , versions, .
        state, _, versions, _ = _load(db)
        # Expect.
        _expect(state, expected_revision)
        # Reject this input when version_id not in versions.
        if version_id not in versions:
            raise ValueError("Unknown project version")
        # Reject this input when versions[version_id]['kind'] == 'candidate'.
        if versions[version_id]['kind'] == 'candidate':
            raise ValueError('Candidate adoption is not available through history restore')
        # Reject this input when version_id == state[1].
        if version_id == state[1]:
            raise ValueError("Version is already current")
        # Move head.
        _move_head(db, state, version_id, "restore")
        # Assemble the mapping for result.
        result = {"head": version_id, "revision": state[2] + 1}
    return result


# Export asset.
def export_asset(path, name, output):
    # Keep connection scoped to this block.
    with _connection(path) as db:
        # Use load to compute , assets, , .
        _, assets, _, _ = _load(db)
        # Reject this input when name not in assets.
        if name not in assets:
            raise ValueError("Unknown project asset")
        data = assets[name]["data"]
    # Keep open on Path(output) scoped to this block.
    with Path(output).open("xb") as stream:
        # Write on stream.
        stream.write(data)
    return {"output": str(Path(output).resolve()), "sha256": _hash(data)}


# Export version.
def export_version(path, output, version_id=None):
    # Keep connection scoped to this block.
    with _connection(path) as db:
        # Use load to compute state, , versions, .
        state, _, versions, _ = _load(db)
        # Choose ident based on version_id is None.
        ident = state[1] if version_id is None else version_id
        # Reject this input when ident not in versions.
        if ident not in versions:
            raise ValueError("Unknown project version")
        version = versions[ident]
    # Use path to compute output.
    output = Path(output)
    # Mkdir on output.
    output.mkdir(parents=True, exist_ok=False)
    # A failed export cannot modify the archive or any existing directory.
    (output / "piece.json").write_text(_json(version["piece"]) + "\n", encoding="utf-8")
    # Write bytes.
    (output / "version.mid").write_bytes(version["midi"])
    return {"output": str(output.resolve()), "version_id": ident}


# Export musicxml version.
def export_musicxml_version(path, output, version_id=None):
    """Export one archived version without changing project state or history."""
    # Keep connection scoped to this block.
    with _connection(path) as db:
        # Use load to compute state, , versions, .
        state, _, versions, _ = _load(db)
        # Choose ident based on version_id is None.
        ident = state[1] if version_id is None else version_id
        # Reject this input when ident not in versions.
        if ident not in versions:
            raise ValueError("Unknown project version")
        piece = versions[ident]["piece"]
    from .musicxml_io import export_musicxml
    return export_musicxml(piece, output)
