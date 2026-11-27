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
    # Reject this input when not isinstance(value, dict) or set(value) != expected.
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
    # Validate request.
    validate_request(piece, request)
    # Reject this input when len(encoded(proposal)) > MAX_BYTES.
    if len(encoded(proposal)) > MAX_BYTES:
        raise ValueError('Phrase proposal exceeds size limit')
    # Fields.
    _fields(proposal, {'version', 'request_sha256', 'source', 'span', 'source_note_ids',
                      'anchor_note_ids', 'brief', 'events'}, 'phrase proposal')
    if (proposal['version'] != 'phrase_target_1' or proposal['source'] != request['source']
            or proposal['request_sha256'] != request['sha256']):
        raise ValueError('Phrase source/fingerprint mismatch')
    span = proposal['span']
    # Fields.
    _fields(span, {'start', 'end'}, 'span')
    if any(type(span[k]) not in (float, int) or not math.isfinite(span[k]) for k in span):
        raise ValueError('Invalid phrase span')
    allowed = piece['protection']['allowed_range']
    if not allowed['start'] <= span['start'] < span['end'] <= allowed['end']:
        raise ValueError('Phrase span outside allowed range')
    brief = proposal['brief']
    # Fields.
    _fields(brief, {'source_basis', 'preserve', 'direction', 'arrival', 'uncertainty'}, 'brief')
    # Process key, value from brief.items().
    for key, value in brief.items():
        # Text.
        _text(value, key, 350)
    # Index the selected entries as notes.
    notes = {n['id']: n for n in piece['notes']}
    # Use ids to compute sources.
    sources = _ids(proposal['source_note_ids'], notes, 'source IDs')
    # Use ids to compute anchors.
    anchors = _ids(proposal['anchor_note_ids'], notes, 'anchor IDs')
    # Reject this input when not sources or not anchors or sources & anchors.
    if not sources or not anchors or sources & anchors:
        raise ValueError('Need disjoint nonempty source and anchor IDs')
    # Process ident from sources.
    for ident in sources:
        # Read n from notes[ident].
        n = notes[ident]
        # Reject this input when not span['start'] <= n['start'] < n['end'] <= span['end'].
        if not span['start'] <= n['start'] < n['end'] <= span['end']:
            raise ValueError('Source note outside phrase span')
    events = proposal['events']
    # Reject this input when not isinstance(events, list) or len(events) > 128.
    if not isinstance(events, list) or len(events) > 128:
        raise ValueError('At most 128 target events')
    # Assemble the tuple for mapped, event ids, operations, mapping.
    mapped, event_ids, operations, mapping = set(), set(), [], []
    reason = brief['direction']
    # Process index, event from enumerate(events).
    for index, event in enumerate(events):
        # Fields.
        _fields(event, {'id', 'source_note_id', *FIELDS}, 'target event')
        # Text.
        _text(event['id'], 'event ID', 80)
        # Reject this input when event['id'] in event_ids.
        if event['id'] in event_ids:
            raise ValueError('Duplicate target event ID')
        # Collect event['id'] in event ids.
        event_ids.add(event['id'])
        # Index the selected entries as values.
        values = {key: event[key] for key in FIELDS}
        # Validate even unchanged events (bool == int must not bypass checks).
        for key, low, high in [('pitch', 0, 127), ('velocity', 1, 127)]:
            # Reject this input when type(values[key]) is not int or not low <= values[key] <= high.
            if type(values[key]) is not int or not low <= values[key] <= high:
                raise ValueError('Invalid target ' + key)
        if (any(type(values[k]) not in (float, int) or not math.isfinite(values[k])
                for k in ('start', 'end'))
                or not span['start'] <= values['start'] < values['end'] <= span['end']):
            raise ValueError('Invalid target timing or outside phrase span')
        ident = event['source_note_id']
        # Handle a missing ident.
        if ident is None:
            # Combine the values for ident.
            ident = 'r3-' + request['sha256'][:16] + '-' + str(index)
            # Reject this input when ident in notes.
            if ident in notes:
                raise ValueError('Generated note ID collision')
            op = 'add'
            # Collect this entry in operations.
            operations.append(dict(op=op, note_id=ident, set=values, reason=reason))
        else:
            if not isinstance(ident, str) or ident not in sources or ident in mapped:
                raise ValueError('Target source must map once to selected source IDs')
            # Collect ident in mapped.
            mapped.add(ident)
            # Index the selected entries as changes.
            changes = {k: v for k, v in values.items() if notes[ident][k] != v}
            # Choose op based on changes.
            op = 'update' if changes else 'retain'
            # Handle the case where changes.
            if changes:
                # Collect this entry in operations.
                operations.append(dict(op=op, note_id=ident, set=changes, reason=reason))
        # Collect this entry in mapping.
        mapping.append(dict(event_id=event['id'], note_id=ident, action=op))
    # Order the entries for deleted.
    deleted = sorted(sources - mapped)
    # Combine the values for operations.
    operations = [dict(op='delete', note_id=i, reason=reason) for i in deleted] + operations
    # Reject this input when len(operations) > 128.
    if len(operations) > 128:
        raise ValueError(f'Phrase needs {len(operations)} operations; limit is 128 (no splitting)')
    # Reject this input when no operations.
    if not operations:
        raise ValueError('Phrase retains original; no candidate needed')
    # Use join on '\n' to compute summary.
    summary = '\n'.join(key + ': ' + value for key, value in brief.items())
    # Snapshot slot as a dict.
    slot = dict(strategy='Experimental', status='proposed', reason=summary,
                groups=[dict(id='phrase-1', reason=summary, operations=operations)])
    # Validate slot.
    validate_slot(slot)
    # Snapshot plan as a dict.
    plan = dict(version='1', kind='creative_candidate', source=deepcopy(request['source']),
                request_sha256=request['sha256'], slot=slot)
    # Use apply candidate to compute realized.
    realized = apply_candidate(piece, plan)
    # Index the selected entries as after.
    after = {n['id']: n for n in realized['notes']}
    if any(after[i] != n for i, n in notes.items() if i not in sources):
        raise ValueError('Unselected source or anchor changed')
    # Process event, row from zip(events, mapping).
    for event, row in zip(events, mapping):
        # Reject this input when any((after[row['note_id']][k] != event[k] for k in FIELDS)).
        if any(after[row['note_id']][k] != event[k] for k in FIELDS):
            raise ValueError('Target realization mismatch')
    # Snapshot audit as a dict.
    audit = dict(version='phrase_mapping_1', request_sha256=request['sha256'],
                 proposal=deepcopy(proposal), mapping=mapping, deleted_note_ids=deleted,
                 operation_count=len(operations), remaining_budget=128-len(operations),
                 anchors_unchanged=True, unselected_notes_unchanged=True,
                 target_events_exact=True, role_assignment='model_or_author_hypothesis',
                 music_acceptance='not_verified')
    return plan, audit
