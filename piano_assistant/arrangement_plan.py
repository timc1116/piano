"""Opt-in R3 research compiler. Not used by the default candidate provider.

One explicitly selected phrase layer becomes one atomic dependency group.
Selection and musical claims remain hypotheses, never permissions or taste scores.
"""
from copy import deepcopy
import math

from .candidates import (MAX_BYTES, _text, apply_candidate, encoded,
                         validate_request, validate_slot)

FIELDS = {'pitch', 'start', 'end', 'velocity'}


def _fields(value, expected, label):
    if not isinstance(value, dict) or set(value) != expected:
        raise ValueError('Invalid ' + label + ' fields')


def _ids(value, notes, label):
    if (not isinstance(value, list) or any(not isinstance(i, str) or i not in notes for i in value)
            or len(set(value)) != len(value)):
        raise ValueError('Invalid ' + label)
    return set(value)


def compile_phrase(piece, request, proposal):
    """Validate, compile and apply without mutation; return legacy plan + audit.

    source_note_id identifies an existing event retained/updated in the new layer.
    None means a new attack. Unmapped source IDs are removed, including in a
    subtraction-only plan. Everything outside source_note_ids is unchanged.

    The proposal is an atomic dependency group, not a set of independent wishes:
    its source IDs, anchors, target events, and deleted IDs must jointly replay
    under the protection and allowed-range contracts.  The audit distinguishes
    exact realization (which is testable) from role assignment and musical
    acceptance (which remain hypotheses for later human review).
    """
    validate_request(piece, request)
    if len(encoded(proposal)) > MAX_BYTES:
        raise ValueError('Phrase proposal exceeds size limit')
    _fields(proposal, {'version', 'request_sha256', 'source', 'span', 'source_note_ids',
                      'anchor_note_ids', 'brief', 'events'}, 'phrase proposal')
    if (proposal['version'] != 'phrase_target_1' or proposal['source'] != request['source']
            or proposal['request_sha256'] != request['sha256']):
        raise ValueError('Phrase source/fingerprint mismatch')
    span = proposal['span']
    _fields(span, {'start', 'end'}, 'span')
    if any(type(span[k]) not in (float, int) or not math.isfinite(span[k]) for k in span):
        raise ValueError('Invalid phrase span')
    allowed = piece['protection']['allowed_range']
    if not allowed['start'] <= span['start'] < span['end'] <= allowed['end']:
        raise ValueError('Phrase span outside allowed range')
    brief = proposal['brief']
    _fields(brief, {'source_basis', 'preserve', 'direction', 'arrival', 'uncertainty'}, 'brief')
    for key, value in brief.items():
        _text(value, key, 350)
    notes = {n['id']: n for n in piece['notes']}
    sources = _ids(proposal['source_note_ids'], notes, 'source IDs')
    anchors = _ids(proposal['anchor_note_ids'], notes, 'anchor IDs')
    if not sources or not anchors or sources & anchors:
        raise ValueError('Need disjoint nonempty source and anchor IDs')
    for ident in sources:
        n = notes[ident]
        if not span['start'] <= n['start'] < n['end'] <= span['end']:
            raise ValueError('Source note outside phrase span')
    events = proposal['events']
    if not isinstance(events, list) or len(events) > 128:
        raise ValueError('At most 128 target events')
    mapped, event_ids, operations, mapping = set(), set(), [], []
    reason = brief['direction']
    for index, event in enumerate(events):
        _fields(event, {'id', 'source_note_id', *FIELDS}, 'target event')
        _text(event['id'], 'event ID', 80)
        if event['id'] in event_ids:
            raise ValueError('Duplicate target event ID')
        event_ids.add(event['id'])
        values = {key: event[key] for key in FIELDS}
        # Validate even unchanged events (bool == int must not bypass checks).
        for key, low, high in [('pitch', 0, 127), ('velocity', 1, 127)]:
            if type(values[key]) is not int or not low <= values[key] <= high:
                raise ValueError('Invalid target ' + key)
        if (any(type(values[k]) not in (float, int) or not math.isfinite(values[k])
                for k in ('start', 'end'))
                or not span['start'] <= values['start'] < values['end'] <= span['end']):
            raise ValueError('Invalid target timing or outside phrase span')
        ident = event['source_note_id']
        if ident is None:
            ident = 'r3-' + request['sha256'][:16] + '-' + str(index)
            if ident in notes:
                raise ValueError('Generated note ID collision')
            op = 'add'
            operations.append(dict(op=op, note_id=ident, set=values, reason=reason))
        else:
            if not isinstance(ident, str) or ident not in sources or ident in mapped:
                raise ValueError('Target source must map once to selected source IDs')
            mapped.add(ident)
            changes = {k: v for k, v in values.items() if notes[ident][k] != v}
            op = 'update' if changes else 'retain'
            if changes:
                operations.append(dict(op=op, note_id=ident, set=changes, reason=reason))
        mapping.append(dict(event_id=event['id'], note_id=ident, action=op))
    deleted = sorted(sources - mapped)
    operations = [dict(op='delete', note_id=i, reason=reason) for i in deleted] + operations
    if len(operations) > 128:
        raise ValueError(f'Phrase needs {len(operations)} operations; limit is 128 (no splitting)')
    if not operations:
        raise ValueError('Phrase retains original; no candidate needed')
    summary = '\n'.join(key + ': ' + value for key, value in brief.items())
    slot = dict(strategy='Experimental', status='proposed', reason=summary,
                groups=[dict(id='phrase-1', reason=summary, operations=operations)])
    validate_slot(slot)
    plan = dict(version='1', kind='creative_candidate', source=deepcopy(request['source']),
                request_sha256=request['sha256'], slot=slot)
    realized = apply_candidate(piece, plan)
    after = {n['id']: n for n in realized['notes']}
    if any(after[i] != n for i, n in notes.items() if i not in sources):
        raise ValueError('Unselected source or anchor changed')
    for event, row in zip(events, mapping):
        if any(after[row['note_id']][k] != event[k] for k in FIELDS):
            raise ValueError('Target realization mismatch')
    audit = dict(version='phrase_mapping_1', request_sha256=request['sha256'],
                 proposal=deepcopy(proposal), mapping=mapping, deleted_note_ids=deleted,
                 operation_count=len(operations), remaining_budget=128-len(operations),
                 anchors_unchanged=True, unselected_notes_unchanged=True,
                 target_events_exact=True, role_assignment='model_or_author_hypothesis',
                 music_acceptance='not_verified')
    return plan, audit
