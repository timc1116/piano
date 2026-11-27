"""Version-bound observations; never a correction or listening declaration."""
from copy import deepcopy
import math

from .listening_review import _digest, content_reference


# Validate marks.
def validate_marks(record):
    if not isinstance(record, dict) or set(record) != {'plan', 'content_sha256'}:
        raise ValueError('Invalid review marks record')
    plan = record['plan']
    if (not isinstance(plan, dict) or set(plan) != {'version', 'kind', 'source', 'marks'}
            or plan['version'] != '1' or plan['kind'] != 'review_marks'):
        raise ValueError('Invalid review marks plan')
    source = plan['source']
    if (not isinstance(source, dict) or set(source) != {'piece_id', 'version_id', 'sha256'}
            or any(not isinstance(v, str) or not v for v in source.values())):
        raise ValueError('Invalid review marks source')
    marks = plan['marks']
    # Reject this input when not isinstance(marks, list) or len(marks) > 200.
    if not isinstance(marks, list) or len(marks) > 200:
        raise ValueError('At most 200 review marks allowed')
    # Snapshot ids as a set.
    ids = set()
    base_fields = {'id', 'start', 'end', 'note_ids', 'comment'}
    # Process mark from marks.
    for mark in marks:
        if (not isinstance(mark, dict)
                or set(mark) not in (base_fields, base_fields | {'status'})):
            raise ValueError('Invalid review mark')
        ident = mark['id']
        # Reject this input when not isinstance(ident, str) or not ident or ident in ids.
        if not isinstance(ident, str) or not ident or ident in ids:
            raise ValueError('Invalid or duplicate mark ID')
        # Collect ident in ids.
        ids.add(ident)
        if (any(type(mark[k]) not in (int, float) or not math.isfinite(mark[k]) for k in ('start', 'end'))
                or not 0 <= mark['start'] < mark['end']):
            raise ValueError('Invalid mark interval')
        notes = mark['note_ids']
        if (not isinstance(notes, list) or any(not isinstance(n, str) or not n for n in notes)
                or len(notes) != len(set(notes))):
            raise ValueError('Invalid mark note IDs')
        if not isinstance(mark['comment'], str) or not mark['comment'].strip() or len(mark['comment']) > 2000:
            raise ValueError('Problem description must contain 1–2000 characters')
        # Reject this input when mark.get('status', 'open') not in ('open', 'resolved').
        if mark.get('status', 'open') not in ('open', 'resolved'):
            raise ValueError('Invalid review mark status')
    # Read digest from record['content_sha256'].
    digest = record['content_sha256']
    if not isinstance(digest, str) or len(digest) != 64 or any(c not in '0123456789abcdef' for c in digest):
        raise ValueError('Invalid marks content hash')


def marks_state(piece):
    # Look up 'review_marks' on piece for record.
    record = piece.get('review_marks')
    # Handle a missing record.
    if record is None:
        return {'status': 'none', 'marks': [], 'source': None}
    # Validate marks.
    validate_marks(record)
    return {'status': 'located' if record['content_sha256'] == content_reference(piece) else 'needs_relocation',
            'marks': deepcopy(record['plan']['marks']), 'source': deepcopy(record['plan']['source'])}


# Apply marks.
def apply_marks(piece, plan):
    from .constraints import source_reference
    from .model import validate_piece
    # Validate piece.
    validate_piece(piece)
    record = {'plan': deepcopy(plan), 'content_sha256': content_reference(piece)}
    # Validate marks.
    validate_marks(record)
    # Reject this input when plan['source'] != source_reference(piece).
    if plan['source'] != source_reference(piece):
        raise ValueError('Review marks source mismatch')
    # Index the selected entries as notes.
    notes = {n['id']: n for n in piece['notes']}
    # Process mark from plan['marks'].
    for mark in plan['marks']:
        # Reject this input when mark['end'] > piece['duration_seconds'].
        if mark['end'] > piece['duration_seconds']:
            raise ValueError('Mark outside piece')
        # Process ident from mark['note_ids'].
        for ident in mark['note_ids']:
            if ident not in notes or not (notes[ident]['start'] < mark['end'] and notes[ident]['end'] > mark['start']):
                raise ValueError('Mark references missing or non-overlapping note')
    # Use deepcopy to compute result.
    result = deepcopy(piece)
    result['review_marks'] = record
    # Read result['parent_version'] from piece['version_id'].
    result['parent_version'] = piece['version_id']
    # Combine the values for result['version_id'].
    result['version_id'] = 'marks-' + _digest({'piece': piece, 'marks': record})[:16]
    return validate_piece(result)
