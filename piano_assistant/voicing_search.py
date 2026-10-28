"""Deterministic fixed-harmony voicing candidates and path search.

All harmonic roles are explicit inputs.  The module does not parse chord names,
infer melody, grant edit permission, or claim that the lowest-cost path is good
music.  Costs are inspectable engineering hints for a later arrangement plan.
"""
from copy import deepcopy
from functools import lru_cache
from itertools import product
import math

from .arrangement_rules import validate_texture_plan


FAMILIES = ('shell', 'open', 'rootless')
DEFAULT_CONFIG = dict(
    pitch_range=[43, 76], preferred_range=[48, 69],
    max_span=24, preferred_span=16, max_adjacent_gap=12,
    min_melody_clearance=2, preferred_melody_clearance=5,
    preferred_leap=5, entry_cost=7, exit_cost=7,
    family_costs={'shell': 1, 'open': 0, 'rootless': 1},
    max_candidates_per_family=96)


def _keys(value, expected, label):
    if not isinstance(value, dict) or set(value) != set(expected):
        raise ValueError('Invalid ' + label + ' fields')


def _integer(value, low, high, label):
    if type(value) is not int or not low <= value <= high:
        raise ValueError('Invalid ' + label)


def _number(value, low, high, label):
    if type(value) not in (int, float) or not math.isfinite(value) or not low <= value <= high:
        raise ValueError('Invalid ' + label)


def validate_config(config=None):
    """Return a complete independent config with bounded nonnegative weights."""
    merged = deepcopy(DEFAULT_CONFIG)
    if config is not None:
        if not isinstance(config, dict) or not set(config) <= set(DEFAULT_CONFIG):
            raise ValueError('Invalid voicing config fields')
        for key, value in config.items():
            merged[key] = deepcopy(value)
    for key in ('pitch_range', 'preferred_range'):
        value = merged[key]
        if (not isinstance(value, list) or len(value) != 2
                or any(type(item) is not int for item in value)
                or not 0 <= value[0] <= value[1] <= 127):
            raise ValueError('Invalid ' + key)
    if not (merged['pitch_range'][0] <= merged['preferred_range'][0]
            <= merged['preferred_range'][1] <= merged['pitch_range'][1]):
        raise ValueError('Preferred range must fit pitch range')
    for key, high in (('max_span', 60), ('preferred_span', 60),
                      ('max_adjacent_gap', 36), ('min_melody_clearance', 24),
                      ('preferred_melody_clearance', 36), ('preferred_leap', 36),
                      ('entry_cost', 100), ('exit_cost', 100)):
        _number(merged[key], 0, high, key)
    if merged['preferred_span'] > merged['max_span']:
        raise ValueError('Preferred span exceeds maximum')
    if merged['preferred_melody_clearance'] < merged['min_melody_clearance']:
        raise ValueError('Preferred melody clearance is below minimum')
    costs = merged['family_costs']
    _keys(costs, set(FAMILIES), 'family costs')
    for family, value in costs.items():
        _number(value, 0, 100, family + ' family cost')
    _integer(merged['max_candidates_per_family'], 1, 512, 'candidate limit')
    return merged


def validate_slots(slots):
    """Validate explicit harmonic and melody evidence without adding semantics."""
    if not isinstance(slots, list) or not 1 <= len(slots) <= 16:
        raise ValueError('Need 1..16 voicing slots')
    checked, identifiers = [], set()
    for slot in slots:
        _keys(slot, {'id', 'root_pitch_class', 'chord_pitch_classes',
                     'guide_pitch_classes', 'bass_pitch', 'melody_pitches'}, 'voicing slot')
        if (not isinstance(slot['id'], str) or not slot['id'].strip()
                or len(slot['id']) > 80 or slot['id'] in identifiers):
            raise ValueError('Invalid or duplicate slot ID')
        identifiers.add(slot['id'])
        _integer(slot['root_pitch_class'], 0, 11, 'root pitch class')
        _integer(slot['bass_pitch'], 0, 127, 'bass pitch')
        chord = slot['chord_pitch_classes']
        guides = slot['guide_pitch_classes']
        melody = slot['melody_pitches']
        if (not isinstance(chord, list) or not 3 <= len(chord) <= 5
                or chord != sorted(set(chord))):
            raise ValueError('Chord pitch classes must be 3..5 sorted unique values')
        if any(type(value) is not int or not 0 <= value <= 11 for value in chord):
            raise ValueError('Invalid chord pitch class')
        if slot['root_pitch_class'] not in chord:
            raise ValueError('Root must occur in chord pitch classes')
        if (not isinstance(guides, list) or not 1 <= len(guides) <= 2
                or guides != sorted(set(guides)) or any(value not in chord for value in guides)):
            raise ValueError('Guide pitch classes must be a sorted chord subset')
        if slot['root_pitch_class'] in guides:
            raise ValueError('Root is not a guide pitch class in this contract')
        if (not isinstance(melody, list) or melody != sorted(set(melody))
                or any(type(value) is not int or not 0 <= value <= 127 for value in melody)):
            raise ValueError('Melody pitches must be sorted unique MIDI values')
        checked.append(deepcopy(slot))
    return checked


def _pitch_options(pitch_class, low, high):
    return tuple(pitch for pitch in range(low, high + 1) if pitch % 12 == pitch_class)


def _family_pitch_classes(slot, family):
    root = slot['root_pitch_class']
    chord = slot['chord_pitch_classes']
    guides = slot['guide_pitch_classes']
    if family == 'shell':
        return tuple(sorted(set([root] + guides)))
    if family == 'open':
        return tuple(chord)
    if slot['bass_pitch'] % 12 != root:
        return ()
    return tuple(value for value in chord if value != root)


def _local_costs(pitches, melody, family, config):
    preferred_low, preferred_high = config['preferred_range']
    range_cost = sum(max(preferred_low - pitch, 0, pitch - preferred_high) for pitch in pitches)
    span = pitches[-1] - pitches[0]
    span_cost = max(0, span - config['preferred_span'])
    gaps = [right - left for left, right in zip(pitches, pitches[1:])]
    spacing_cost = sum(max(0, gap - config['max_adjacent_gap']) for gap in gaps)
    clearance = None if not melody else min(melody) - pitches[-1]
    clearance_cost = (0 if clearance is None else
                      max(0, config['preferred_melody_clearance'] - clearance))
    components = dict(range=range_cost, span=span_cost, spacing=spacing_cost,
                      melody_clearance=clearance_cost,
                      family=config['family_costs'][family])
    return components, clearance


def enumerate_voicings(slot, config=None):
    """Enumerate bounded shell/open/rootless candidates for one explicit chord."""
    slot = validate_slots([slot])[0]
    config = validate_config(config)
    low, high = config['pitch_range']
    candidates = []
    for family in FAMILIES:
        pitch_classes = _family_pitch_classes(slot, family)
        if not pitch_classes:
            continue
        options = [_pitch_options(pc, low, high) for pc in pitch_classes]
        family_rows = []
        for unordered in product(*options):
            ordered = tuple(sorted(zip(unordered, pitch_classes)))
            pitches = tuple(pitch for pitch, _ in ordered)
            if len(set(pitches)) != len(pitches) or pitches[-1] - pitches[0] > config['max_span']:
                continue
            if family == 'open' and pitches[-1] - pitches[0] < 12:
                continue
            if slot['melody_pitches']:
                clearance = min(slot['melody_pitches']) - pitches[-1]
                if clearance < config['min_melody_clearance']:
                    continue
            components, clearance = _local_costs(pitches, slot['melody_pitches'], family, config)
            warnings = []
            if components['range']:
                warnings.append('outside_preferred_range')
            if components['span']:
                warnings.append('wide_span')
            if components['spacing']:
                warnings.append('wide_adjacent_gap')
            if components['melody_clearance']:
                warnings.append('close_to_melody')
            family_rows.append(dict(
                family=family, pitches=list(pitches),
                pitch_classes=[pitch_class for _, pitch_class in ordered],
                pitch_sources=[dict(pitch=pitch, pitch_class=pitch_class)
                               for pitch, pitch_class in ordered],
                melody_clearance=clearance,
                local_costs=components, local_total=sum(components.values()), warnings=warnings))
        family_rows.sort(key=lambda row: (row['local_total'], row['pitches']))
        candidates.extend(family_rows[:config['max_candidates_per_family']])
    candidates.sort(key=lambda row: (row['local_total'], FAMILIES.index(row['family']), row['pitches']))
    return candidates


def _transition(previous, current, config):
    """Find a minimum-cost monotone one-to-one voice alignment with gaps."""
    old, new = tuple(previous), tuple(current)

    @lru_cache(None)
    def solve(i, j):
        if i == len(old) and j == len(new):
            return (0, ())
        choices = []
        if i < len(old) and j < len(new):
            movement = abs(old[i] - new[j])
            leap = max(0, movement - config['preferred_leap'])
            cost, steps = solve(i + 1, j + 1)
            choices.append((movement + leap + cost, (('match', i, j, movement, leap),) + steps))
        if i < len(old):
            cost, steps = solve(i + 1, j)
            choices.append((config['exit_cost'] + cost, (('exit', i),) + steps))
        if j < len(new):
            cost, steps = solve(i, j + 1)
            choices.append((config['entry_cost'] + cost, (('entry', j),) + steps))
        return min(choices, key=lambda item: (item[0], item[1]))

    _, steps = solve(0, 0)
    matches, entries, exits = [], [], []
    motion = leap = 0
    for step in steps:
        if step[0] == 'match':
            _, old_index, new_index, distance, excess = step
            matches.append(dict(from_index=old_index, to_index=new_index, semitones=distance))
            motion += distance
            leap += excess
        elif step[0] == 'entry':
            entries.append(step[1])
        else:
            exits.append(step[1])
    components = dict(motion=motion, leap=leap,
                      entry=len(entries) * config['entry_cost'],
                      exit=len(exits) * config['exit_cost'])
    return dict(matches=matches, entries=entries, exits=exits,
                costs=components, total=sum(components.values()))


def search_voicing_path(slots, config=None):
    """Select a whole-voice path across slots using deterministic dynamic programming."""
    slots = validate_slots(slots)
    config = validate_config(config)
    layers = [enumerate_voicings(slot, config) for slot in slots]
    unavailable = [slot['id'] for slot, candidates in zip(slots, layers) if not candidates]
    if unavailable:
        return dict(version='voicing_path_1', status='unavailable',
                    unavailable_slot_ids=unavailable, slots=[], transitions=[],
                    costs=None, config=config,
                    limitation='No candidate satisfies explicit range, span and melody clearance')

    states = [(candidate['local_total'], (index,), [])
              for index, candidate in enumerate(layers[0])]
    for layer_index in range(1, len(layers)):
        next_states = []
        for current_index, current in enumerate(layers[layer_index]):
            choices = []
            for previous_index, state in enumerate(states):
                transition = _transition(layers[layer_index - 1][previous_index]['pitches'],
                                         current['pitches'], config)
                choices.append((state[0] + current['local_total'] + transition['total'],
                                state[1] + (current_index,), state[2] + [transition]))
            next_states.append(min(choices, key=lambda item: (item[0], item[1])))
        states = next_states
    total, indices, transitions = min(states, key=lambda item: (item[0], item[1]))
    selected = [deepcopy(layer[index]) for layer, index in zip(layers, indices)]

    next_voice_id = len(selected[0]['pitches'])
    voice_ids = [list(range(next_voice_id))]
    for transition in transitions:
        current_ids = [None] * len(selected[len(voice_ids)]['pitches'])
        for match in transition['matches']:
            current_ids[match['to_index']] = voice_ids[-1][match['from_index']]
        for index in transition['entries']:
            current_ids[index] = next_voice_id
            next_voice_id += 1
        voice_ids.append(current_ids)
    slot_rows = []
    for slot, candidate, identities in zip(slots, selected, voice_ids):
        candidate.update(slot_id=slot['id'], voice_ids=identities)
        slot_rows.append(candidate)
    local_totals = {key: sum(row['local_costs'][key] for row in slot_rows)
                    for key in ('range', 'span', 'spacing', 'melody_clearance', 'family')}
    transition_totals = {key: sum(row['costs'][key] for row in transitions)
                         for key in ('motion', 'leap', 'entry', 'exit')}
    components = dict(local=local_totals, transition=transition_totals)
    return dict(version='voicing_path_1', status='selected', unavailable_slot_ids=[],
                slots=slot_rows, transitions=transitions,
                costs=dict(components=components, total=total), config=config,
                limitation='Soft costs are engineering hints, not musical quality or playability proof')


def apply_voicing_search(piece, request, rule, texture_plan, voicing_slots, config=None):
    """Bind a fresh deterministic path into a copied P0-A texture plan.

    Slot identity and bass evidence must agree with the existing plan.  The
    resulting plan is revalidated by the P0-A contract before it is returned.
    """
    path = search_voicing_path(voicing_slots, config)
    if path['status'] != 'selected':
        raise ValueError('Voicing path unavailable for: ' + ', '.join(path['unavailable_slot_ids']))
    if not isinstance(texture_plan, dict) or not isinstance(texture_plan.get('slots'), list):
        raise ValueError('Invalid texture plan')
    if len(texture_plan['slots']) != len(voicing_slots):
        raise ValueError('Voicing slots do not match texture plan')
    plan = deepcopy(texture_plan)
    for plan_slot, source_slot, selected in zip(plan['slots'], voicing_slots, path['slots']):
        if (not isinstance(plan_slot, dict) or plan_slot.get('id') != source_slot['id']
                or selected['slot_id'] != source_slot['id']
                or plan_slot.get('bass_pitch') != source_slot['bass_pitch']):
            raise ValueError('Voicing slot identity or bass mismatch')
        plan_slot['voicing'] = deepcopy(selected['pitches'])
    return validate_texture_plan(piece, request, rule, plan), path
