"""Opt-in, project-authored texture contracts; never grant editing permissions.

P0-A validates descriptions only. No rendering, model call or default integration.
"""
from copy import deepcopy
from fractions import Fraction
import re

from .candidates import digest, encoded, parse_response, validate_request
from .protection import contains, overlaps, protected_ids
from .time_grid import TimeGrid

MAX_RULE_BYTES = 32_000
MAX_PLAN_BYTES = 64_000


def _keys(obj, keys, label):
    if not isinstance(obj, dict) or set(obj) != set(keys):
        raise ValueError('Invalid fields: ' + label)


def _text(value, label, maximum=350):
    if not isinstance(value, str) or not value.strip() or len(value) > maximum:
        raise ValueError('Invalid ' + label)


def _integer(value, low, high, label):
    if type(value) is not int or not low <= value <= high:
        raise ValueError('Invalid ' + label)


def quarters(value, *, positive=False):
    """Bounded nonnegative rational string, in quarter notes, without eval."""
    if (not isinstance(value, str) or len(value) > 11
            or re.fullmatch(r'(0|[1-9][0-9]{0,3})(/[1-9][0-9]{0,3})?', value) is None):
        raise ValueError('Invalid quarter-note fraction')
    parts = value.split('/')
    numerator, denominator = int(parts[0]), int(parts[1]) if len(parts) == 2 else 1
    if denominator > 960:
        raise ValueError('Quarter-note denominator exceeds 960')
    result = Fraction(numerator, denominator)
    if result > 256 or (positive and result == 0):
        raise ValueError('Quarter-note value outside bounds')
    return result


def _size(value, limit):
    try:
        size = len(encoded(value))
    except (TypeError, ValueError, RecursionError) as exc:
        raise ValueError('Expected finite JSON data') from exc
    if size > limit:
        raise ValueError('Contract exceeds size limit')


def parse_rule(text):
    """Reject duplicate JSON keys before validating a rule."""
    if not isinstance(text, str) or len(text.encode('utf-8')) > MAX_RULE_BYTES:
        raise ValueError('Rule exceeds size limit')
    return validate_rule(parse_response(text))


def validate_rule(rule):
    """Return an independent validated copy; unsupported semantics fail closed."""
    _size(rule, MAX_RULE_BYTES)
    _keys(rule, {'version', 'id', 'provenance', 'requires', 'harmony_policy',
                 'cycle_quarters', 'layers', 'ending', 'on_unmet_requirements'}, 'rule')
    if rule['version'] != 'texture_rule_1':
        raise ValueError('Unsupported rule version')
    if not isinstance(rule['id'], str) or re.fullmatch(r'[a-z][a-z0-9_]{0,63}', rule['id']) is None:
        raise ValueError('Invalid rule ID')
    provenance = rule['provenance']
    _keys(provenance, {'kind', 'reference', 'license'}, 'provenance')
    if provenance['kind'] != 'project_authored':
        raise ValueError('Only project-authored rules supported')
    _text(provenance['reference'], 'provenance reference')
    _text(provenance['license'], 'license declaration')
    if rule['requires'] != {'time_basis': 'confirmed_beats', 'editable_role': 'accompaniment'}:
        raise ValueError('Unsupported rule prerequisites')
    if rule['harmony_policy'] != 'preserve_explicit_pitches':
        raise ValueError('Reharmonization is not implemented')
    if rule['on_unmet_requirements'] != 'unavailable':
        raise ValueError('Unsupported fallback')
    if rule['ending'] not in ('unchanged', 'omit_last_inner_attack'):
        raise ValueError('Unsupported ending')
    cycle = quarters(rule['cycle_quarters'], positive=True)
    if cycle > 16:
        raise ValueError('Cycle exceeds 16 quarters')
    layers = rule['layers']
    if not isinstance(layers, list) or not 1 <= len(layers) <= 2:
        raise ValueError('Need one or two layers')
    roles, attacks = set(), 0
    for layer in layers:
        _keys(layer, {'role', 'events'}, 'layer')
        role = layer['role']
        if not isinstance(role, str) or role not in ('bass', 'inner') or role in roles:
            raise ValueError('Invalid or duplicate layer role')
        roles.add(role)
        events = layer['events']
        if not isinstance(events, list) or not 1 <= len(events) <= 32:
            raise ValueError('Need 1..32 events per layer')
        previous = Fraction(-1)
        for event in events:
            _keys(event, {'onset_quarters', 'duration_quarters', 'pitch_indices', 'velocity'}, 'event')
            onset = quarters(event['onset_quarters'])
            duration = quarters(event['duration_quarters'], positive=True)
            if onset <= previous or onset + duration > cycle:
                raise ValueError('Events must increase strictly and fit cycle')
            previous = onset
            indices = event['pitch_indices']
            if not isinstance(indices, list) or not 1 <= len(indices) <= 6:
                raise ValueError('Need 1..6 pitch indices')
            for index in indices:
                _integer(index, 0, 0 if role == 'bass' else 5, 'pitch index')
            if len(set(indices)) != len(indices):
                raise ValueError('Duplicate pitch index')
            _integer(event['velocity'], 1, 127, 'velocity')
            attacks += len(indices)
    if rule['ending'] == 'omit_last_inner_attack' and 'inner' not in roles:
        raise ValueError('Ending requires inner layer')
    if attacks > 128:
        raise ValueError('Cycle exceeds event budget')
    return deepcopy(rule)


def parse_texture_plan(text, piece, request, rule):
    if not isinstance(text, str) or len(text.encode('utf-8')) > MAX_PLAN_BYTES:
        raise ValueError('Plan exceeds size limit')
    return validate_texture_plan(piece, request, rule, parse_response(text))


def validate_texture_plan(piece, request, rule, plan):
    """Validate a bound replacement-layer plan, not realized notes or musical merit.

    The first realizer will replace all selected notes. Budget is conservatively
    deletions + additions before ending omissions; no reuse or group splitting.
    """
    rule = validate_rule(rule)
    validate_request(piece, request)
    _size(plan, MAX_PLAN_BYTES)
    _keys(plan, {'version', 'request_sha256', 'source', 'rule_id', 'rule_sha256',
                 'grid_sha256', 'span', 'source_note_ids', 'anchor_note_ids',
                 'role_basis', 'harmony_basis', 'slots'}, 'texture plan')
    if (plan['version'] != 'texture_plan_1' or plan['source'] != request['source']
            or plan['request_sha256'] != request['sha256']
            or plan['rule_id'] != rule['id'] or plan['rule_sha256'] != digest(rule)):
        raise ValueError('Plan source/request/rule binding mismatch')
    grid = TimeGrid(piece.get('time_grid'))
    if plan['grid_sha256'] != digest(piece['time_grid']):
        raise ValueError('Grid binding mismatch')
    span = plan['span']
    _keys(span, {'start_quarters', 'end_quarters'}, 'span')
    start, end = (quarters(span[k]) for k in ('start_quarters', 'end_quarters'))
    if not start < end:
        raise ValueError('Empty or reversed span')
    seconds = {'start': grid.beat_to_seconds(float(start)), 'end': grid.beat_to_seconds(float(end))}
    if seconds['end'] - seconds['start'] > 64 or not contains(piece['protection']['allowed_range'], seconds):
        raise ValueError('Span exceeds 64 seconds or allowed range')
    intent_range = piece.get('constraints', {}).get('editable_range')
    if intent_range is not None and not contains(intent_range, seconds):
        raise ValueError('Span outside intent editable range')
    if any(overlaps(interval, seconds) for interval in piece['protection']['locked_ranges']):
        raise ValueError('Span overlaps a locked fragment')
    if piece.get('constraints', {}).get('preserve_roles'):
        raise ValueError('Replacement additions unavailable with preserved roles')
    notes = {n['id']: n for n in piece['notes']}
    selected = []
    for key in ('source_note_ids', 'anchor_note_ids'):
        ids = plan[key]
        if (not isinstance(ids, list) or not 1 <= len(ids) <= 128
                or any(not isinstance(i, str) or i not in notes for i in ids)
                or len(set(ids)) != len(ids)):
            raise ValueError('Invalid ' + key)
        selected.append(set(ids))
    sources, anchors = selected
    if sources & anchors or sources & protected_ids(piece):
        raise ValueError('Selected source overlaps anchors or protected notes')
    if any(not contains(seconds, notes[i]) for i in sources):
        raise ValueError('Source note outside span')
    for key, statuses in (('role_basis', ('explicit_selection', 'candidate_hypothesis')),
                          ('harmony_basis', ('explicit_pitches', 'candidate_hypothesis'))):
        basis = plan[key]
        _keys(basis, {'status', 'evidence'}, key)
        if basis['status'] not in statuses:
            raise ValueError('Unsupported ' + key)
        _text(basis['evidence'], key + ' evidence')
    slots = plan['slots']
    if not isinstance(slots, list) or not 1 <= len(slots) <= 16:
        raise ValueError('Need 1..16 slots')
    cursor, ids = start, set()
    cycle = quarters(rule['cycle_quarters'])
    for slot in slots:
        _keys(slot, {'id', 'start_quarters', 'bass_pitch', 'voicing'}, 'harmony slot')
        _text(slot['id'], 'slot ID', 80)
        if slot['id'] in ids or quarters(slot['start_quarters']) != cursor:
            raise ValueError('Duplicate slot or noncontiguous timeline')
        ids.add(slot['id'])
        _integer(slot['bass_pitch'], 0, 127, 'bass pitch')
        voicing = slot['voicing']
        if not isinstance(voicing, list) or not 1 <= len(voicing) <= 6:
            raise ValueError('Need 1..6 explicit voicing pitches')
        for pitch in voicing:
            _integer(pitch, 0, 127, 'voicing pitch')
        if voicing != sorted(set(voicing)):
            raise ValueError('Voicing must increase strictly')
        for layer in rule['layers']:
            for event in layer['events']:
                if layer['role'] == 'inner' and max(event['pitch_indices']) >= len(voicing):
                    raise ValueError('Unresolved voicing index')
        cursor += cycle
    if cursor != end:
        raise ValueError('Slots must exactly fill span')
    targets = len(slots) * sum(len(e['pitch_indices']) for layer in rule['layers'] for e in layer['events'])
    if len(sources) + targets > 128:
        raise ValueError('Replacement exceeds 128 operations; no splitting')
    return deepcopy(plan)
