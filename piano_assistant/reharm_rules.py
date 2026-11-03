"""Strict, opt-in reharmonization rules for an explicit texture plan.

The module neither identifies chords nor grants editing permission.  Callers
must provide a key hypothesis, per-slot chord pitch classes, guide tones,
bass, and the actual melody pitches sounding in each slot.  A successful rule
rewrites the bass and voicing in the same ``texture_plan_1`` and then delegates
the complete voicing path to P1-A before revalidating the P0 contracts.
"""
from copy import deepcopy

from .arrangement_rules import validate_texture_plan
from .voicing_search import apply_voicing_search, validate_config


QUALITIES = (
    'major', 'minor', 'dominant7', 'major7', 'minor7',
    'diminished', 'diminished7', 'half_diminished7')
KINDS = ('extension', 'secondary_dominant', 'modal_borrowing',
         'tritone_substitution', 'passing_diminished')
MAJOR_SCALE = (0, 2, 4, 5, 7, 9, 11)
MINOR_SCALE = (0, 2, 3, 5, 7, 8, 10)


def _keys(value, expected, label):
    if not isinstance(value, dict) or set(value) != set(expected):
        raise ValueError('Invalid ' + label + ' fields')


def _integer(value, low, high, label):
    if type(value) is not int or not low <= value <= high:
        raise ValueError('Invalid ' + label)


def _pc_list(value, label, minimum=0, maximum=12):
    if (not isinstance(value, list) or not minimum <= len(value) <= maximum
            or value != sorted(set(value))
            or any(type(pc) is not int or not 0 <= pc <= 11 for pc in value)):
        raise ValueError('Invalid ' + label)
    return value


def _midi_list(value, label):
    if (not isinstance(value, list) or value != sorted(set(value))
            or any(type(pitch) is not int or not 0 <= pitch <= 127 for pitch in value)):
        raise ValueError('Invalid ' + label)
    return value


def validate_context(context):
    """Validate a complete explicit harmonic snapshot and return a copy."""
    _keys(context, {'version', 'key', 'slots'}, 'reharmonization context')
    if context['version'] != 'reharm_context_1':
        raise ValueError('Unsupported reharmonization context version')
    key = context['key']
    _keys(key, {'tonic_pitch_class', 'mode', 'status', 'evidence'}, 'key context')
    _integer(key['tonic_pitch_class'], 0, 11, 'tonic pitch class')
    if key['mode'] not in ('major', 'minor') or key['status'] not in (
            'user_confirmed', 'explicit_hypothesis'):
        raise ValueError('Invalid key context')
    if not isinstance(key['evidence'], str) or not key['evidence'].strip() or len(key['evidence']) > 350:
        raise ValueError('Invalid key evidence')
    slots = context['slots']
    if not isinstance(slots, list) or not 1 <= len(slots) <= 16:
        raise ValueError('Need 1..16 harmonic slots')
    identifiers = set()
    for slot in slots:
        _keys(slot, {'id', 'start_quarters', 'root_pitch_class', 'quality',
                     'chord_pitch_classes', 'guide_pitch_classes', 'bass_pitch',
                     'melody_pitches'}, 'harmonic slot')
        if (not isinstance(slot['id'], str) or not slot['id'].strip()
                or len(slot['id']) > 80 or slot['id'] in identifiers):
            raise ValueError('Invalid or duplicate slot ID')
        identifiers.add(slot['id'])
        if not isinstance(slot['start_quarters'], str):
            raise ValueError('Invalid slot start')
        _integer(slot['root_pitch_class'], 0, 11, 'root pitch class')
        if slot['quality'] not in QUALITIES:
            raise ValueError('Unsupported chord quality')
        chord = _pc_list(slot['chord_pitch_classes'], 'chord pitch classes', 3, 5)
        guides = _pc_list(slot['guide_pitch_classes'], 'guide pitch classes', 1, 2)
        if slot['root_pitch_class'] not in chord or any(pc not in chord for pc in guides):
            raise ValueError('Root and guides must belong to chord')
        if chord != _quality_core(slot['root_pitch_class'], slot['quality']):
            raise ValueError('Chord pitch classes do not match explicit quality')
        if slot['root_pitch_class'] in guides:
            raise ValueError('Root cannot be a guide tone')
        _integer(slot['bass_pitch'], 0, 127, 'bass pitch')
        _midi_list(slot['melody_pitches'], 'melody pitches')
    return deepcopy(context)


def validate_instruction(instruction):
    _keys(instruction, {'version', 'kind', 'slot_id', 'target_slot_id', 'variant'},
          'reharmonization instruction')
    if instruction['version'] != 'reharm_instruction_1' or instruction['kind'] not in KINDS:
        raise ValueError('Unsupported reharmonization instruction')
    for key in ('slot_id', 'target_slot_id', 'variant'):
        value = instruction[key]
        if value is not None and (not isinstance(value, str) or not value.strip() or len(value) > 80):
            raise ValueError('Invalid instruction ' + key)
    if instruction['slot_id'] is None:
        raise ValueError('Instruction needs a slot ID')
    needs_target = instruction['kind'] in (
        'secondary_dominant', 'tritone_substitution', 'passing_diminished')
    needs_variant = instruction['kind'] in ('extension', 'modal_borrowing')
    if (instruction['target_slot_id'] is None) == needs_target:
        raise ValueError('Instruction target does not match rule kind')
    if (instruction['variant'] is None) == needs_variant:
        raise ValueError('Instruction variant does not match rule kind')
    return deepcopy(instruction)


def _quality_core(root, quality):
    intervals = {
        'major': (0, 4, 7), 'minor': (0, 3, 7),
        'dominant7': (0, 4, 7, 10), 'major7': (0, 4, 7, 11),
        'minor7': (0, 3, 7, 10), 'diminished': (0, 3, 6),
        'diminished7': (0, 3, 6, 9), 'half_diminished7': (0, 3, 6, 10)}[quality]
    return sorted({(root + interval) % 12 for interval in intervals})


def _scale(key):
    intervals = MAJOR_SCALE if key['mode'] == 'major' else MINOR_SCALE
    return {(key['tonic_pitch_class'] + value) % 12 for value in intervals}


def _nearest_pitch(pitch, pitch_class):
    choices = [value for value in range(max(0, pitch - 6), min(127, pitch + 6) + 1)
               if value % 12 == pitch_class]
    if not choices:
        choices = [value for value in range(128) if value % 12 == pitch_class]
    return min(choices, key=lambda value: (abs(value - pitch), value))


def _pc_distance(left, right):
    value = abs(left - right) % 12
    return min(value, 12 - value)


def _melody_conflicts(slot, chord, next_slot=None):
    """Return melody PCs that neither fit nor resolve by step into the next chord."""
    result = []
    next_chord = set() if next_slot is None else set(next_slot['chord_pitch_classes'])
    next_melody = set() if next_slot is None else {pitch % 12 for pitch in next_slot['melody_pitches']}
    for pitch_class in sorted({pitch % 12 for pitch in slot['melody_pitches']}):
        if pitch_class in chord:
            continue
        resolves = any(target in next_chord and _pc_distance(pitch_class, target) <= 2
                       for target in next_melody)
        if not resolves:
            result.append(pitch_class)
    return result


def _extension(slot, variant):
    allowed = {
        ('major', 'major7'): 11,
        ('major', 'major6'): 9,
        ('minor', 'minor7'): 10,
        ('minor', 'minor6'): 9,
        ('dominant7', 'ninth'): 2,
        ('major7', 'ninth'): 2,
        ('minor7', 'ninth'): 2,
    }
    interval = allowed.get((slot['quality'], variant))
    if interval is None:
        return None, 'extension_not_supported_for_quality'
    extension = (slot['root_pitch_class'] + interval) % 12
    chord = sorted(set(slot['chord_pitch_classes'] + [extension]))
    if len(chord) > 5:
        return None, 'extension_exceeds_voicing_contract'
    return dict(root=slot['root_pitch_class'], chord=chord,
                quality=slot['quality'] if variant == 'ninth' else variant, guides=None,
                evidence='explicit_bounded_extension:' + variant), None


def _secondary_dominant(slots, index, target_id, key):
    if index + 1 >= len(slots) or target_id != slots[index + 1]['id']:
        return None, 'secondary_target_must_be_immediate_next_slot'
    target = slots[index + 1]
    if target['root_pitch_class'] not in _scale(key):
        return None, 'secondary_target_not_diatonic'
    if target['root_pitch_class'] == key['tonic_pitch_class']:
        return None, 'primary_dominant_is_not_secondary'
    root = (target['root_pitch_class'] + 7) % 12
    chord = _quality_core(root, 'dominant7')
    target_thirds = {(target['root_pitch_class'] + value) % 12 for value in (3, 4)}
    if not target_thirds.intersection(target['chord_pitch_classes']):
        return None, 'secondary_target_has_no_explicit_third'
    return dict(root=root, chord=chord, quality='dominant7',
                guides=sorted({(root + 4) % 12, (root + 10) % 12}),
                evidence='dominant_resolves_to_explicit_diatonic_target'), None


def _modal_borrowing(slot, variant, key):
    if key['mode'] != 'major':
        return None, 'modal_borrowing_variant_requires_major_key'
    tonic = key['tonic_pitch_class']
    variants = {
        'minor_iv': ((tonic + 5) % 12, 'minor'),
        'flat_vi_major': ((tonic + 8) % 12, 'major'),
        'flat_vii_major': ((tonic + 10) % 12, 'major'),
    }
    if variant not in variants:
        return None, 'unsupported_modal_borrowing_variant'
    root, quality = variants[variant]
    if slot['root_pitch_class'] != root:
        return None, 'borrowed_variant_root_does_not_match_slot'
    chord = _quality_core(root, quality)
    if set(chord) <= _scale(key):
        return None, 'borrowed_chord_is_not_outside_home_mode'
    return dict(root=root, chord=chord, quality=quality, guides=None,
                evidence='single_slot_parallel_minor_color:' + variant), None


def _tritone_substitution(slots, index, target_id):
    slot = slots[index]
    if slot['quality'] != 'dominant7' or slot['chord_pitch_classes'] != _quality_core(
            slot['root_pitch_class'], 'dominant7'):
        return None, 'tritone_substitution_requires_exact_dominant7'
    if index + 1 >= len(slots) or target_id != slots[index + 1]['id']:
        return None, 'tritone_target_must_be_immediate_next_slot'
    target = slots[index + 1]
    if target['root_pitch_class'] != (slot['root_pitch_class'] + 5) % 12:
        return None, 'dominant_does_not_resolve_to_target_root'
    root = (slot['root_pitch_class'] + 6) % 12
    return dict(root=root, chord=_quality_core(root, 'dominant7'), quality='dominant7',
                guides=sorted({(root + 4) % 12, (root + 10) % 12}),
                evidence='same_target_dominant_tritone_substitute'), None


def _passing_diminished(slots, index, target_id):
    if index == 0 or index + 1 >= len(slots) or target_id != slots[index + 1]['id']:
        return None, 'passing_diminished_requires_explicit_neighbors'
    previous, target = slots[index - 1], slots[index + 1]
    if target['root_pitch_class'] != (previous['root_pitch_class'] + 2) % 12:
        return None, 'passing_diminished_requires_whole_step_outer_roots'
    root = (previous['root_pitch_class'] + 1) % 12
    chord = _quality_core(root, 'diminished7')
    semitone_resolutions = sum(any(_pc_distance(pc, target_pc) == 1
                                   for target_pc in target['chord_pitch_classes'])
                               for pc in chord)
    if semitone_resolutions < 2:
        return None, 'passing_diminished_lacks_voice_leading_resolution'
    return dict(root=root, chord=chord, quality='diminished7',
                guides=sorted(chord[1:3]),
                evidence='chromatic_passing_diminished_between_whole_step_roots'), None


def _guides(root, chord, quality):
    preferred = {
        'major': (4, 7), 'minor': (3, 7), 'major6': (4, 9), 'minor6': (3, 9),
        'major7': (4, 11), 'minor7': (3, 10), 'dominant7': (4, 10),
        'ninth': (4, 10), 'diminished7': (3, 9),
    }.get(quality, (3, 6))
    result = [(root + interval) % 12 for interval in preferred]
    result = sorted(pc for pc in set(result) if pc in chord and pc != root)
    if not result:
        result = [pc for pc in chord if pc != root][:1]
    return result[:2]


def _unavailable(instruction, reasons):
    return dict(version='reharm_result_1', status='unavailable',
                instruction=deepcopy(instruction), reason_codes=sorted(set(reasons)),
                plan=None, audit=None, voicing_path=None)


def reharmonize_plan(piece, request, texture_rule, texture_plan, context, instruction,
                     voicing_config=None):
    """Apply one strict harmonic rule and revoice the complete shared plan."""
    context = validate_context(context)
    instruction = validate_instruction(instruction)
    original_plan = validate_texture_plan(piece, request, texture_rule, texture_plan)
    slots = context['slots']
    if len(slots) != len(original_plan['slots']):
        raise ValueError('Harmonic context does not match texture plan')
    for harmonic, planned in zip(slots, original_plan['slots']):
        if (harmonic['id'] != planned['id']
                or harmonic['start_quarters'] != planned['start_quarters']
                or harmonic['bass_pitch'] != planned['bass_pitch']
                or harmonic['bass_pitch'] % 12 != harmonic['root_pitch_class']
                or any(pitch % 12 not in harmonic['chord_pitch_classes']
                       for pitch in planned['voicing'])):
            raise ValueError('Stale or inconsistent harmonic context')
    indexes = {slot['id']: index for index, slot in enumerate(slots)}
    if instruction['slot_id'] not in indexes:
        raise ValueError('Unknown instruction slot')
    index = indexes[instruction['slot_id']]
    slot = slots[index]
    next_slot = slots[index + 1] if index + 1 < len(slots) else None
    kind = instruction['kind']
    if kind == 'extension':
        replacement, reason = _extension(slot, instruction['variant'])
    elif kind == 'secondary_dominant':
        replacement, reason = _secondary_dominant(
            slots, index, instruction['target_slot_id'], context['key'])
    elif kind == 'modal_borrowing':
        replacement, reason = _modal_borrowing(slot, instruction['variant'], context['key'])
    elif kind == 'tritone_substitution':
        replacement, reason = _tritone_substitution(slots, index, instruction['target_slot_id'])
    else:
        replacement, reason = _passing_diminished(slots, index, instruction['target_slot_id'])
    if reason:
        return _unavailable(instruction, [reason])
    if (kind == 'extension' and instruction['variant'] == 'ninth'
            and slot['quality'] == 'dominant7'
            and (next_slot is None or next_slot['root_pitch_class'] !=
                 (slot['root_pitch_class'] + 5) % 12)):
        return _unavailable(instruction, ['dominant_ninth_has_no_explicit_resolution'])
    conflicts = _melody_conflicts(slot, set(replacement['chord']), next_slot)
    if conflicts:
        return _unavailable(instruction, ['melody_conflict_pc_' + str(pc) for pc in conflicts])

    changed_slots = deepcopy(slots)
    changed = changed_slots[index]
    before = deepcopy(changed)
    changed.update(root_pitch_class=replacement['root'], quality=replacement['quality'],
                   chord_pitch_classes=replacement['chord'],
                   guide_pitch_classes=(replacement['guides'] or _guides(
                       replacement['root'], replacement['chord'], replacement['quality'])),
                   bass_pitch=_nearest_pitch(changed['bass_pitch'], replacement['root']))
    plan = deepcopy(original_plan)
    plan['slots'][index]['bass_pitch'] = changed['bass_pitch']
    voicing_slots = [dict(
        id=value['id'], root_pitch_class=value['root_pitch_class'],
        chord_pitch_classes=value['chord_pitch_classes'],
        guide_pitch_classes=value['guide_pitch_classes'], bass_pitch=value['bass_pitch'],
        melody_pitches=value['melody_pitches']) for value in changed_slots]
    effective_config = validate_config(voicing_config)
    inner_low = max(effective_config['pitch_range'][0],
                    max(value['bass_pitch'] for value in changed_slots) + 1)
    if inner_low > effective_config['pitch_range'][1]:
        return _unavailable(instruction, ['voicing_range_cannot_clear_bass'])
    effective_config['pitch_range'][0] = inner_low
    effective_config['preferred_range'][0] = max(
        effective_config['preferred_range'][0], inner_low)
    if effective_config['preferred_range'][0] > effective_config['preferred_range'][1]:
        effective_config['preferred_range'][1] = effective_config['preferred_range'][0]
    try:
        bound, path = apply_voicing_search(
            piece, request, texture_rule, plan, voicing_slots, effective_config)
    except ValueError as exc:
        return _unavailable(instruction, ['voicing_path_unavailable:' + str(exc)])
    audit = dict(
        version='reharm_audit_1', kind=kind, slot_id=changed['id'],
        target_slot_id=instruction['target_slot_id'], key=deepcopy(context['key']),
        before=before, after=deepcopy(changed), evidence=replacement['evidence'],
        melody_pitch_classes=sorted({pitch % 12 for pitch in slot['melody_pitches']}),
        melody_conflicts=[], resolution_checked=kind in (
            'secondary_dominant', 'tritone_substitution', 'passing_diminished'),
        scope='single_slot_color_not_key_change' if kind == 'modal_borrowing' else 'single_slot')
    return dict(version='reharm_result_1', status='selected', instruction=instruction,
                reason_codes=[], plan=bound, audit=audit, voicing_path=path)
