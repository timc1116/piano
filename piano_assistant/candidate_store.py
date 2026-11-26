"""Archive and verify AI candidate batches.

Candidate responses are not project writes by themselves.  They remain in an
independent evidence directory until every dependency group and MIDI artifact
passes validation and the user starts an explicit adoption transaction.
"""
import json
import math

from . import project_store as store
from .candidates import evaluate_response


def validate_call(call):
    """Validate the provider/audit record without treating usage as a score."""
    if not isinstance(call, dict) or set(call) != {
            'provider', 'model', 'requested_model', 'usage', 'elapsed_seconds', 'state'}:
        raise ValueError('Invalid provider call record')
    if call['provider'] not in ('chatgpt_plan', 'manual_offline') or call['state'] != 'completed':
        raise ValueError('Invalid call provenance/state')
    for key in ('model', 'requested_model'):
        if not isinstance(call[key], str) or not 0 < len(call[key]) <= 160:
            raise ValueError('Invalid model record')
    if (type(call['elapsed_seconds']) not in (int, float)
            or not math.isfinite(call['elapsed_seconds']) or call['elapsed_seconds'] < 0):
        raise ValueError('Invalid call elapsed time')
    if (not isinstance(call['usage'], dict) or not set(call['usage']) <= {'input_tokens', 'output_tokens', 'total_tokens'}
            or any(type(v) is not int or v < 0 for v in call['usage'].values())):
        raise ValueError('Invalid call usage')


def _records(db):
    """Read hash-checked candidate evidence records in stable insertion order."""
    if not db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='candidate_batches'").fetchone():
        return []
    records = []
    for ident, data, fingerprint in db.execute('SELECT id, record, sha256 FROM candidate_batches ORDER BY rowid'):
        record = json.loads(store._checked(data, fingerprint, 'candidate batch'))
        if not isinstance(record, dict) or set(record) != {'request', 'response', 'call', 'result'}:
            raise ValueError('Invalid saved candidate batch')
        if record['request'].get('request_id') != ident:
            raise ValueError('Candidate batch ID mismatch')
        records.append(record)
    return records


def verify_batches(db, versions, history):
    """Recompute every stored response and match it to versions and history.

    This rejects orphaned candidate versions, omitted generation events, and
    stored plans whose regenerated Piece or MIDI differs from the archive.
    """
    registered, revisions = set(), set()
    for record in _records(db):
        request = record['request']
        parent_id = request['source']['version_id']
        if parent_id not in versions or versions[parent_id]['kind'] == 'candidate':
            raise ValueError('Invalid candidate baseline')
        validate_call(record['call'])
        result, pieces = evaluate_response(versions[parent_id]['piece'], request, record['response'])
        if result != record['result']:
            raise ValueError('Stored candidate validation result mismatch')
        revision = request['revision'] + 1
        if (revision >= len(history) or revision in revisions
                or history[revision] != (revision, 'generate', parent_id, parent_id)):
            raise ValueError('Candidate batch does not match project history')
        revisions.add(revision)
        for ident, piece in pieces.items():
            if ident in registered or ident not in versions or versions[ident]['kind'] != 'candidate':
                raise ValueError('Missing/duplicate candidate version')
            if versions[ident]['piece'] != piece or versions[ident]['midi'] != store._render_midi(piece):
                raise ValueError('Stored candidate does not match its plan/MIDI')
            registered.add(ident)
    if registered != {key for key, value in versions.items() if value['kind'] == 'candidate'}:
        raise ValueError('Unregistered candidate version')
    if revisions != {event[0] for event in history if event[1] == 'generate'}:
        raise ValueError('Missing candidate batch history')


def save_batch(path, request, response, call, expected_revision, cancelled=None):
    """Validate and atomically archive a candidate batch without adopting it."""
    validate_call(call)
    with store._connection(path, write=True) as db:
        state, _, versions, _ = store._load(db)
        store._expect(state, expected_revision)
        if request.get('revision') != expected_revision:
            raise ValueError('Candidate request revision mismatch')
        result, pieces = evaluate_response(versions[state[1]]['piece'], request, response)
        # Render and round-trip all candidates before publishing any batch row.
        midis = {ident: store._render_midi(piece) for ident, piece in pieces.items()}
        if cancelled and cancelled():
            raise ValueError('Generation cancelled')
        db.execute('CREATE TABLE IF NOT EXISTS candidate_batches '
                   '(id TEXT PRIMARY KEY, record BLOB NOT NULL, sha256 TEXT NOT NULL)')
        record = dict(request=request, response=response, call=call, result=result)
        data = store._json(record).encode('utf-8')
        db.execute('INSERT INTO candidate_batches VALUES (?, ?, ?)',
                   (request['request_id'], data, store._hash(data)))
        for ident, piece in pieces.items():
            store._insert_version(db, piece, midis[ident], 'candidate')
        store._move_head(db, state, state[1], 'generate')
        if cancelled and cancelled():
            raise ValueError('Generation cancelled')
    return dict(result, request_id=request['request_id'], head=state[1], revision=state[2]+1,
                provider=call['provider'])


def list_batches(path):
    with store._connection(path) as db:
        store._load(db)
        return _records(db)


def prepare_request(path, intent, expected_revision):
    """Build a request from the current head only, rejecting stale UI snapshots."""
    from .candidates import build_request
    with store._connection(path) as db:
        state, _, versions, _ = store._load(db)
        store._expect(state, expected_revision)
        return build_request(versions[state[1]]['piece'], state[2], intent)
