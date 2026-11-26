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
    if _hash(data) != digest:
        raise ValueError("Project integrity failure: " + label)
    return data


@contextmanager
def _connection(path, write=False):
    path = Path(path).resolve()
    # mode=rw must not create an empty database on a misspelled path.
    # Readers also permit SQLite's automatic hot-journal recovery after a crash.
    # They execute only SELECTs under BEGIN; missing files still cannot be created.
    connection = sqlite3.connect(path.as_uri() + "?mode=rw", uri=True, timeout=5)
    try:
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("PRAGMA synchronous=FULL")
        connection.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        yield connection
        if write:
            connection.commit()
    finally:
        connection.close()  # Rolls back any incomplete transaction.


def _verify_midi(piece, path):
    """Compare playable notes/controllers, not generated IDs or encoding tempo."""
    validate_midi_export(piece)
    restored = import_midi(path)
    def notes(value):
        return sorted((n.get("track", 0), n["pitch"], n["velocity"], n["start"], n["end"])
                      for n in value["notes"])
    def pedals(value):
        return sorted((p.get("track", 0), p["value"], p["time"]) for p in value.get("pedals", []))
    for expected, actual, discrete in ((notes(piece), notes(restored), 3),
                                       (pedals(piece), pedals(restored), 2)):
        if len(expected) != len(actual):
            raise ValueError("MIDI roundtrip event count mismatch")
        for before, after in zip(expected, actual):
            if before[:discrete] != after[:discrete] or any(
                    abs(a - b) > MIDI_TOLERANCE_SECONDS for a, b in zip(before[discrete:], after[discrete:])):
                raise ValueError("MIDI roundtrip event mismatch")


def _render_midi(piece):
    with tempfile.TemporaryDirectory(prefix="piano-midi-") as folder:
        path = Path(folder) / "version.mid"
        validate_midi_export(piece)
        export_midi(piece, path)
        _verify_midi(piece, path)
        return path.read_bytes()


def _insert_version(db, piece, midi, kind):
    data = _json(piece).encode("utf-8")
    db.execute("INSERT INTO versions VALUES (?, ?, ?, ?, ?, ?, ?)",
               (piece["version_id"], piece["parent_version"], kind, data, _hash(data), midi, _hash(midi)))


def _binding(binding, recording, input_audio, piece):
    fields = {"recording_sha256", "input_sha256", "start_seconds", "end_seconds"}
    if not isinstance(binding, dict) or set(binding) != fields:
        raise ValueError("Audio binding requires recording/input hashes and start/end seconds")
    if binding["recording_sha256"] != _hash(recording) or binding["input_sha256"] != _hash(input_audio):
        raise ValueError("Audio binding hash mismatch")
    start, end = binding["start_seconds"], binding["end_seconds"]
    if any(type(v) not in (int, float) or not math.isfinite(v) for v in (start, end)):
        raise ValueError("Invalid audio binding time")
    if not 0 <= start < end or abs(end - start - piece["duration_seconds"]) > .001:
        raise ValueError("Audio binding duration mismatch")
    if piece["source"]["sha256"] != binding["input_sha256"]:
        raise ValueError("Transcription input does not match piece source")
    if recording == input_audio and start != 0:
        raise ValueError("An uncut input must start at zero")


def create_project(output, recording, input_audio, piece_path, midi_path, binding):
    """Preserve original bytes. Mapping is declared, not an acoustic assertion.

    Publish a fully committed database via an exclusive hard link on the same
    filesystem. A competing creator or existing output is never overwritten.
    """
    output = Path(output).resolve()
    if output.exists():
        raise FileExistsError(output)
    paths = {"recording": Path(recording), "transcription_input": Path(input_audio),
             "initial_piece": Path(piece_path), "initial_midi": Path(midi_path)}
    assets = {key: path.read_bytes() for key, path in paths.items()}
    piece = validate_piece(json.loads(assets["initial_piece"].decode("utf-8-sig")))
    if piece["version_id"] != "original" or piece["parent_version"] is not None:
        raise ValueError("Project initialization requires the original transcription")
    _binding(binding, assets["recording"], assets["transcription_input"], piece)
    # Verify the exact bytes to be stored, not a potentially changing input path.
    with tempfile.TemporaryDirectory(prefix="piano-import-") as folder:
        snapshot = Path(folder) / "initial.mid"
        snapshot.write_bytes(assets["initial_midi"])
        _verify_midi(piece, snapshot)
    output.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=".piano-create-", suffix=".sqlite3", dir=output.parent)
    os.close(descriptor)
    try:
        db = sqlite3.connect(temporary)
        try:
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
            for name, data in assets.items():
                db.execute("INSERT INTO assets VALUES (?, ?, ?, ?)", (name, paths[name].name, data, _hash(data)))
            _insert_version(db, piece, assets["initial_midi"], "initial")
            db.execute("INSERT INTO state VALUES (1, ?, 'original', 0, ?)", (SCHEMA, _json(binding)))
            db.execute("INSERT INTO history VALUES (0, 'initialize', NULL, 'original')")
            db.commit()
        finally:
            db.close()
        # Verify before publishing so failures cannot leave a success-shaped project.
        inspect_project(temporary)
        publish_new_file(temporary, output)
    finally:
        Path(temporary).unlink(missing_ok=True)
    return inspect_project(output)


def _load(db):
    """Reconstruct and verify the complete archive before exposing project state.

    Stored hashes detect damaged blobs, but are not treated as proof that a
    version is a valid edit. Each child is replayed from its parent and saved
    operation plan, then the append-only history is checked against the head.
    """
    if db.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
        raise ValueError("Project database integrity failure")
    state = db.execute("SELECT schema, head, revision, binding FROM state WHERE singleton=1").fetchone()
    if state is None or state[0] != SCHEMA:
        raise ValueError("Unsupported project schema")
    assets = {}
    for name, filename, data, digest in db.execute("SELECT * FROM assets"):
        assets[name] = {"filename": filename, "sha256": digest, "data": _checked(data, digest, name)}
    if set(assets) != {"recording", "transcription_input", "initial_piece", "initial_midi"}:
        raise ValueError("Missing or unexpected project asset")
    versions = {}
    for ident, parent, kind, data, digest, midi, midi_digest in db.execute("SELECT * FROM versions"):
        piece = validate_piece(json.loads(_checked(data, digest, "piece " + ident)))
        _checked(midi, midi_digest, "MIDI " + ident)
        if (piece["version_id"] != ident or piece["parent_version"] != parent
                or kind not in {"initial", "correction", "protection", "review", "marks",
                                "candidate", "adoption", "annotation", "grid", "notation", "fingering"}):
            raise ValueError("Invalid project version identity")
        versions[ident] = {"piece": piece, "midi": midi, "kind": kind, "piece_hash": digest, "midi_hash": midi_digest}
    if "original" not in versions or state[1] not in versions:
        raise ValueError("Missing initial or current version")
    original = versions["original"]["piece"]
    if original != json.loads(assets["initial_piece"]["data"].decode("utf-8-sig")):
        raise ValueError("Initial transcription changed")
    if versions["original"]["midi"] != assets["initial_midi"]["data"]:
        raise ValueError("Initial MIDI changed")
    binding = json.loads(state[3])
    _binding(binding, assets["recording"]["data"], assets["transcription_input"]["data"], original)
    for ident, version in versions.items():
        piece = version["piece"]
        if piece["piece_id"] != original["piece_id"] or piece["source"] != original["source"]:
            raise ValueError("Project source identity changed")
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
    while len(verified) < len(versions):
        ready = [ident for ident, v in versions.items() if ident not in verified
                 and v["piece"]["parent_version"] in verified]
        if not ready:
            raise ValueError("Cyclic project version ancestry")
        for ident in ready:
            piece = versions[ident]["piece"]
            parent = versions[piece["parent_version"]]["piece"]
            kind = versions[ident]['kind']
            if kind == 'protection':
                expected = protect(parent, piece.get('protection'))
            elif kind == 'review':
                expected = apply_review(parent, piece.get('listening_review', {}).get('plan'))
            elif kind == 'marks':
                expected = apply_marks(parent, piece.get('review_marks', {}).get('plan'))
            elif kind == 'annotation':
                expected = annotate(parent, piece.get('annotation', {}).get('plan'))
            elif kind == 'grid':
                expected = confirm_grid(parent, piece.get('time_grid'))
            elif kind == 'notation':
                expected = confirm_notation_voices(parent, piece.get('notation_voices'))
            elif kind == 'fingering':
                expected = confirm_fingerings(parent, piece.get('fingerings'))
            elif kind == 'candidate':
                from .candidates import apply_candidate
                expected = apply_candidate(parent, piece.get('candidate', {}).get('plan'), check_subsets=False)
            elif kind == 'adoption':
                from .candidate_adoption import apply_adoption, apply_group_decision
                candidate_id = piece.get('adoption', {}).get('plan', {}).get('candidate_version_id')
                if candidate_id not in versions or versions[candidate_id]['kind'] != 'candidate':
                    raise ValueError('Adoption candidate is missing')
                adoption_plan = piece.get('adoption', {}).get('plan')
                if adoption_plan.get('kind') == 'candidate_group_decision':
                    expected = apply_group_decision(
                        parent, versions[candidate_id]['piece'], adoption_plan)
                else:
                    expected = apply_adoption(
                        parent, versions[candidate_id]['piece'], adoption_plan)
            else:
                expected = apply_correction(parent, piece.get('correction', {}).get('plan'))
            if expected != piece:
                raise ValueError("Stored version does not match its plan")
            verified.add(ident)
    # The history sequence is a separate invariant from the version parent graph.
    history = db.execute("SELECT revision, action, previous, current FROM history ORDER BY revision").fetchall()
    if len(history) != state[2] + 1 or not history or history[0] != (0, "initialize", None, "original"):
        raise ValueError("Invalid project history")
    for i, event in enumerate(history[1:], 1):
        if event[0] != i or event[1] not in {"correct", "protect", "review", "marks", "annotate", "grid", "notation", "fingering", "restore", "generate", "adopt", "feedback", "adopt_groups", "reject_groups"} or event[2] != history[i-1][3] or event[3] not in versions:
            raise ValueError("Broken project history")
        if versions[event[3]]['kind'] == 'candidate':
            raise ValueError('Unadopted candidate cannot be a working version')
        if event[1] in ('generate', 'feedback', 'reject_groups'):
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
    if history[-1][3] != state[1]:
        raise ValueError("Project head/history mismatch")
    from .candidate_store import verify_batches
    verify_batches(db, versions, history)
    _verify_candidate_feedback(db, versions, history)
    _verify_candidate_group_decisions(db, versions, history)
    return state, assets, versions, history


def inspect_project(path):
    with _connection(path) as db:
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


def read_version(path, version_id=None):
    with _connection(path) as db:
        state, _, versions, _ = _load(db)
        ident = state[1] if version_id is None else version_id
        if ident not in versions:
            raise ValueError("Unknown project version")
        return versions[ident]["piece"]


def _expect(state, expected_revision):
    if type(expected_revision) is not int or state[2] != expected_revision:
        raise ValueError("Stale project revision; reopen before editing")


def _move_head(db, state, ident, action):
    """Append one audit event while moving the mutable working-version pointer."""
    revision = state[2] + 1
    db.execute("UPDATE state SET head=?, revision=? WHERE singleton=1", (ident, revision))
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
    with _connection(path, write=True) as db:
        state, _, versions, _ = _load(db)
        _expect(state, expected_revision)
        if candidate_id not in versions or versions[candidate_id]['kind'] != 'candidate':
            raise ValueError('Unknown candidate version')
        if any(row['candidate_version_id'] == candidate_id
               for row in _candidate_group_decision_records(db)):
            raise ValueError('Candidate dependency groups already have a final decision')
        parent = versions[state[1]]['piece']
        candidate = versions[candidate_id]['piece']
        if candidate['parent_version'] != state[1]:
            raise ValueError('Candidate parent is not the current working version')
        updated = apply_adoption(parent, candidate, adoption_plan(parent, candidate))
        midi = _render_midi(updated)
        if updated['version_id'] in versions:
            raise ValueError('Candidate has already been adopted from this parent')
        _insert_version(db, updated, midi, 'adoption')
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
    with _connection(path, write=True) as db:
        state, _, versions, _ = _load(db)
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
        if candidate['parent_version'] != state[1]:
            raise ValueError('Candidate parent is not the current working version')
        plan = group_decision_plan(parent, candidate, accepted_group_ids)
        updated = apply_group_decision(parent, candidate, plan)
        midi = _render_midi(updated) if updated is not None else None
        if updated is not None and updated['version_id'] in versions:
            raise ValueError('Candidate dependency groups have already been adopted')
        revision = state[2] + 1
        record = group_decision_record(
            candidate, plan, revision,
            updated['version_id'] if updated is not None else None)
        db.execute('CREATE TABLE IF NOT EXISTS candidate_group_decisions '
                   '(id TEXT PRIMARY KEY, record BLOB NOT NULL, sha256 TEXT NOT NULL)')
        data = _json(record).encode('utf-8')
        db.execute('INSERT INTO candidate_group_decisions VALUES (?, ?, ?)',
                   (record['id'], data, _hash(data)))
        if updated is None:
            _move_head(db, state, state[1], 'reject_groups')
        else:
            _insert_version(db, updated, midi, 'adoption')
            _move_head(db, state, updated['version_id'], 'adopt_groups')
        return {
            'head': state[1] if updated is None else updated['version_id'],
            'revision': revision, 'decision': record,
            'comparison': compare(parent, updated) if updated is not None else compare(parent, parent),
        }


def save_candidate_feedback(path, candidate_id, verdict, comment, interval, expected_revision):
    from .candidate_adoption import feedback_record
    with _connection(path, write=True) as db:
        state, _, versions, _ = _load(db)
        _expect(state, expected_revision)
        if candidate_id not in versions or versions[candidate_id]['kind'] != 'candidate':
            raise ValueError('Unknown candidate version')
        candidate = versions[candidate_id]['piece']
        if candidate['parent_version'] != state[1]:
            raise ValueError('Candidate parent is not the current working version')
        revision = state[2] + 1
        record = feedback_record(candidate, verdict, comment, interval, revision)
        db.execute('CREATE TABLE IF NOT EXISTS candidate_feedback '
                   '(id TEXT PRIMARY KEY, record BLOB NOT NULL, sha256 TEXT NOT NULL)')
        data = _json(record).encode('utf-8')
        db.execute('INSERT INTO candidate_feedback VALUES (?, ?, ?)',
                   (record['id'], data, _hash(data)))
        _move_head(db, state, state[1], 'feedback')
        return {'feedback': record, 'head': state[1], 'revision': revision}


def list_candidate_feedback(path, candidate_id=None):
    with _connection(path) as db:
        _state, _assets, versions, history = _load(db)
        records = _candidate_feedback_records(db)
        if candidate_id is not None:
            records = [row for row in records if row['candidate_version_id'] == candidate_id]
        return records


def list_candidate_group_decisions(path, candidate_id=None):
    with _connection(path) as db:
        _load(db)
        records = _candidate_group_decision_records(db)
        if candidate_id is not None:
            records = [row for row in records if row['candidate_version_id'] == candidate_id]
        return records


def _candidate_feedback_records(db):
    if not db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='candidate_feedback'").fetchone():
        return []
    records = []
    for ident, data, fingerprint in db.execute(
            'SELECT id, record, sha256 FROM candidate_feedback ORDER BY rowid'):
        record = json.loads(_checked(data, fingerprint, 'candidate feedback'))
        if record.get('id') != ident:
            raise ValueError('Candidate feedback ID mismatch')
        records.append(record)
    return records


def _verify_candidate_feedback(db, versions, history):
    from .candidate_adoption import validate_feedback
    revisions = set()
    for record in _candidate_feedback_records(db):
        candidate_id = record.get('candidate_version_id')
        if candidate_id not in versions or versions[candidate_id]['kind'] != 'candidate':
            raise ValueError('Candidate feedback references a missing candidate')
        validate_feedback(record, versions[candidate_id]['piece'])
        revision = record['revision']
        if (revision in revisions or revision >= len(history)
                or history[revision] != (revision, 'feedback',
                                         record['candidate_parent_version'],
                                         record['candidate_parent_version'])):
            raise ValueError('Candidate feedback does not match project history')
        revisions.add(revision)
    if revisions != {event[0] for event in history if event[1] == 'feedback'}:
        raise ValueError('Missing candidate feedback history')


def _candidate_group_decision_records(db):
    if not db.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='candidate_group_decisions'").fetchone():
        return []
    records = []
    for ident, data, fingerprint in db.execute(
            'SELECT id, record, sha256 FROM candidate_group_decisions ORDER BY rowid'):
        record = json.loads(_checked(data, fingerprint, 'candidate group decision'))
        if record.get('id') != ident:
            raise ValueError('Candidate group decision ID mismatch')
        records.append(record)
    return records


def _verify_candidate_group_decisions(db, versions, history):
    from .candidate_adoption import apply_group_decision, validate_group_decision_record
    revisions, candidates = set(), set()
    for record in _candidate_group_decision_records(db):
        candidate_id = record.get('candidate_version_id')
        parent_id = record.get('candidate_parent_version')
        if (candidate_id not in versions or versions[candidate_id]['kind'] != 'candidate'
                or parent_id not in versions or versions[parent_id]['kind'] == 'candidate'):
            raise ValueError('Candidate group decision references a missing version')
        if candidate_id in candidates:
            raise ValueError('Duplicate final candidate group decision')
        parent, candidate = versions[parent_id]['piece'], versions[candidate_id]['piece']
        validate_group_decision_record(record, parent, candidate)
        expected = apply_group_decision(parent, candidate, record['plan'])
        revision = record['revision']
        result_id = record['result_version_id']
        event = (revision, 'reject_groups', parent_id, parent_id)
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
        revisions.add(revision)
        candidates.add(candidate_id)
    if revisions != {event[0] for event in history
                     if event[1] in ('adopt_groups', 'reject_groups')}:
        raise ValueError('Missing candidate group decision history')


def _apply_project(path, plan, expected_revision, kind, action, operation):
    """Apply one domain operation and publish its result in a single transaction.

    The revision check is optimistic concurrency control. The operation must
    derive a child from the current head; MIDI validation and version insertion
    happen before the head/history update is committed.
    """
    with _connection(path, write=True) as db:
        state, _, versions, _ = _load(db)
        _expect(state, expected_revision)
        original = versions[state[1]]["piece"]
        updated = operation(original, plan)
        midi = _render_midi(updated)
        ident = updated["version_id"]
        if ident in versions:
            if versions[ident]["piece"] != updated or versions[ident]["midi"] != midi:
                raise ValueError("Version identity conflict")
        else:
            _insert_version(db, updated, midi, kind)
        _move_head(db, state, ident, action)
        result = {"head": ident, "revision": state[2] + 1, "comparison": compare(original, updated)}
    return result


def restore_project(path, version_id, expected_revision):
    with _connection(path, write=True) as db:
        state, _, versions, _ = _load(db)
        _expect(state, expected_revision)
        if version_id not in versions:
            raise ValueError("Unknown project version")
        if versions[version_id]['kind'] == 'candidate':
            raise ValueError('Candidate adoption is not available through history restore')
        if version_id == state[1]:
            raise ValueError("Version is already current")
        _move_head(db, state, version_id, "restore")
        result = {"head": version_id, "revision": state[2] + 1}
    return result


def export_asset(path, name, output):
    with _connection(path) as db:
        _, assets, _, _ = _load(db)
        if name not in assets:
            raise ValueError("Unknown project asset")
        data = assets[name]["data"]
    with Path(output).open("xb") as stream:
        stream.write(data)
    return {"output": str(Path(output).resolve()), "sha256": _hash(data)}


def export_version(path, output, version_id=None):
    with _connection(path) as db:
        state, _, versions, _ = _load(db)
        ident = state[1] if version_id is None else version_id
        if ident not in versions:
            raise ValueError("Unknown project version")
        version = versions[ident]
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    # A failed export cannot modify the archive or any existing directory.
    (output / "piece.json").write_text(_json(version["piece"]) + "\n", encoding="utf-8")
    (output / "version.mid").write_bytes(version["midi"])
    return {"output": str(output.resolve()), "version_id": ident}


def export_musicxml_version(path, output, version_id=None):
    """Export one archived version without changing project state or history."""
    with _connection(path) as db:
        state, _, versions, _ = _load(db)
        ident = state[1] if version_id is None else version_id
        if ident not in versions:
            raise ValueError("Unknown project version")
        piece = versions[ident]["piece"]
    from .musicxml_io import export_musicxml
    return export_musicxml(piece, output)
