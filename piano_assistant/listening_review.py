"""Explicit listening declarations, independent from heuristic flags and labels."""

from copy import deepcopy
from datetime import datetime
import hashlib
import json


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                     allow_nan=False).encode('utf-8')).hexdigest()


def content_reference(piece):
    # Only non-performance metadata can inherit a listening declaration.
    return _digest({key: (sorted(piece[key], key=lambda n: n['id']) if key == 'notes'
                         else piece.get(key)) for key in
                    ('piece_id', 'source', 'engine', 'duration_seconds', 'notes', 'pedals', 'tempo', 'meter')})


# Validate review.
def validate_review(record):
    if not isinstance(record, dict) or set(record) != {'plan', 'content_sha256'}:
        raise ValueError('Invalid listening review record')
    plan = record['plan']
    if (not isinstance(plan, dict) or set(plan) !=
            {'version', 'kind', 'source', 'decision', 'scope', 'reviewer', 'recorded_at', 'comment'}
            or plan['version'] != '1' or plan['kind'] != 'listening_review'
            or plan['decision'] not in ('pending', 'skipped', 'user_confirmed')
            or plan['scope'] != 'whole_piece'):
        raise ValueError('Invalid listening review plan')
    source = plan['source']
    if (not isinstance(source, dict) or set(source) != {'piece_id', 'version_id', 'sha256'}
            or any(not isinstance(v, str) or not v for v in source.values())):
        raise ValueError('Invalid listening review source')
    # Process key from ('reviewer', 'recorded_at', 'comment').
    for key in ('reviewer', 'recorded_at', 'comment'):
        # Reject this input when not isinstance(plan[key], str) or not plan[key].strip().
        if not isinstance(plan[key], str) or not plan[key].strip():
            raise ValueError('Listening review requires ' + key)
    try:
        # Use fromisoformat on datetime to compute timestamp.
        timestamp = datetime.fromisoformat(plan['recorded_at'].replace('Z', '+00:00'))
        # Handle a missing timestamp.utcoffset().
        if timestamp.utcoffset() is None:
            raise ValueError('Timezone required')
    except (TypeError, ValueError) as exc:
        raise ValueError('Invalid listening review timestamp with timezone') from exc
    digest = record['content_sha256']
    if not isinstance(digest, str) or len(digest) != 64 or any(c not in '0123456789abcdef' for c in digest):
        raise ValueError('Invalid review content hash')


def review_state(piece):
    # Look up 'listening_review' on piece for record.
    record = piece.get('listening_review')
    # Handle a missing record.
    if record is None:
        return {'status': 'not_verified', 'workflow': 'pending', 'content_matches': None,
                'reviewed_source': None, 'scope': 'whole_piece'}
    # Validate review.
    validate_review(record)
    # Evaluate the condition for matches.
    matches = record['content_sha256'] == content_reference(piece)
    decision = record['plan']['decision']
    return {'status': 'user_confirmed' if matches and decision == 'user_confirmed' else 'not_verified',
            'workflow': decision if matches else 'needs_review_after_edit', 'content_matches': matches,
            'reviewed_source': deepcopy(record['plan']['source']), 'scope': 'whole_piece'}


# Apply review.
def apply_review(piece, plan):
    from .constraints import source_reference
    from .model import validate_piece
    # Validate piece.
    validate_piece(piece)
    record = {'plan': deepcopy(plan), 'content_sha256': content_reference(piece)}
    # Validate review.
    validate_review(record)
    # Reject this input when plan['source'] != source_reference(piece).
    if plan['source'] != source_reference(piece):
        raise ValueError('Listening review source mismatch')
    # Use deepcopy to compute result.
    result = deepcopy(piece)
    result['listening_review'] = record
    result['parent_version'] = piece['version_id']
    # Combine the values for result['version_id'].
    result['version_id'] = 'review-' + _digest({'piece': piece, 'review': record})[:16]
    return validate_piece(result)
