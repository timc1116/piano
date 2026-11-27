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
# Snapshot default config as a dict.
DEFAULT_CONFIG = dict(
    pitch_range=[43, 76], preferred_range=[48, 69],
    max_span=24, preferred_span=16, max_adjacent_gap=12,
    min_melody_clearance=2, preferred_melody_clearance=5,
    preferred_leap=5, entry_cost=7, exit_cost=7,
    family_costs={'shell': 1, 'open': 0, 'rootless': 1},
    max_candidates_per_family=96)


def _keys(value, expected, label):
    # Reject this input when not isinstance(value, dict) or set(value) != set(expected).
    if not isinstance(value, dict) or set(value) != set(expected):
        raise ValueError('Invalid ' + label + ' fields')


def _integer(value, low, high, label):
    # Reject this input when type(value) is not int or not low <= value <= high.
    if type(value) is not int or not low <= value <= high:
        raise ValueError('Invalid ' + label)


def _number(value, low, high, label):
    if type(value) not in (int, float) or not math.isfinite(value) or not low <= value <= high:
        raise ValueError('Invalid ' + label)


# Validate config.
def validate_config(config=None):
    """Return a complete independent config with bounded nonnegative weights."""
    # Use deepcopy to compute merged.
    merged = deepcopy(DEFAULT_CONFIG)
    # Use the available config.
    if config is not None:
        if not isinstance(config, dict) or not set(config) <= set(DEFAULT_CONFIG):
            raise ValueError('Invalid voicing config fields')
        # Process key, value from config.items().
        for key, value in config.items():
            # Use deepcopy to compute merged[key].
            merged[key] = deepcopy(value)
    # Process key from ('pitch_range', 'preferred_range').
    for key in ('pitch_range', 'preferred_range'):
        value = merged[key]
        if (not isinstance(value, list) or len(value) != 2
                or any(type(item) is not int for item in value)
                or not 0 <= value[0] <= value[1] <= 127):
            raise ValueError('Invalid ' + key)
    if not (merged['pitch_range'][0] <= merged['preferred_range'][0]
            <= merged['preferred_range'][1] <= merged['pitch_range'][1]):
        raise ValueError('Preferred range must fit pitch range')
    # Process each key, high.
    for key, high in (('max_span', 60), ('preferred_span', 60),
                      ('max_adjacent_gap', 36), ('min_melody_clearance', 24),
                      ('preferred_melody_clearance', 36), ('preferred_leap', 36),
                      ('entry_cost', 100), ('exit_cost', 100)):
        # Number.
        _number(merged[key], 0, high, key)
    # Reject this input when merged['preferred_span'] > merged['max_span'].
    if merged['preferred_span'] > merged['max_span']:
        raise ValueError('Preferred span exceeds maximum')
    if merged['preferred_melody_clearance'] < merged['min_melody_clearance']:
        raise ValueError('Preferred melody clearance is below minimum')
    costs = merged['family_costs']
    # Keys.
    _keys(costs, set(FAMILIES), 'family costs')
    # Process family, value from costs.items().
    for family, value in costs.items():
        # Number.
        _number(value, 0, 100, family + ' family cost')
    # Integer.
    _integer(merged['max_candidates_per_family'], 1, 512, 'candidate limit')
    return merged


# Validate slots.
def validate_slots(slots):
    """Validate explicit harmonic and melody evidence without adding semantics."""
    # Reject this input when not isinstance(slots, list) or not 1 <= len(slots) <= 16.
    if not isinstance(slots, list) or not 1 <= len(slots) <= 16:
        raise ValueError('Need 1..16 voicing slots')
    checked, identifiers = [], set()
    # Process slot from slots.
    for slot in slots:
        # Keys.
        _keys(slot, {'id', 'root_pitch_class', 'chord_pitch_classes',
                     'guide_pitch_classes', 'bass_pitch', 'melody_pitches'}, 'voicing slot')
        if (not isinstance(slot['id'], str) or not slot['id'].strip()
                or len(slot['id']) > 80 or slot['id'] in identifiers):
            raise ValueError('Invalid or duplicate slot ID')
        # Collect slot['id'] in identifiers.
        identifiers.add(slot['id'])
        # Integer.
        _integer(slot['root_pitch_class'], 0, 11, 'root pitch class')
        # Integer.
        _integer(slot['bass_pitch'], 0, 127, 'bass pitch')
        chord = slot['chord_pitch_classes']
        guides = slot['guide_pitch_classes']
        melody = slot['melody_pitches']
        if (not isinstance(chord, list) or not 3 <= len(chord) <= 5
                or chord != sorted(set(chord))):
            raise ValueError('Chord pitch classes must be 3..5 sorted unique values')
        if any(type(value) is not int or not 0 <= value <= 11 for value in chord):
            raise ValueError('Invalid chord pitch class')
        # Reject this input when slot['root_pitch_class'] not in chord.
        if slot['root_pitch_class'] not in chord:
            raise ValueError('Root must occur in chord pitch classes')
        if (not isinstance(guides, list) or not 1 <= len(guides) <= 2
                or guides != sorted(set(guides)) or any(value not in chord for value in guides)):
            raise ValueError('Guide pitch classes must be a sorted chord subset')
        # Reject this input when slot['root_pitch_class'] in guides.
        if slot['root_pitch_class'] in guides:
            raise ValueError('Root is not a guide pitch class in this contract')
        if (not isinstance(melody, list) or melody != sorted(set(melody))
                or any(type(value) is not int or not 0 <= value <= 127 for value in melody)):
            raise ValueError('Melody pitches must be sorted unique MIDI values')
        # Collect deepcopy(slot) in checked.
        checked.append(deepcopy(slot))
    return checked


def _pitch_options(pitch_class, low, high):
    return tuple(pitch for pitch in range(low, high + 1) if pitch % 12 == pitch_class)


def _family_pitch_classes(slot, family):
    root = slot['root_pitch_class']
    chord = slot['chord_pitch_classes']
    guides = slot['guide_pitch_classes']
    # Exit early when family == 'shell'.
    if family == 'shell':
        return tuple(sorted(set([root] + guides)))
    # Exit early when family == 'open'.
    if family == 'open':
        return tuple(chord)
    # Exit early when slot['bass_pitch'] % 12 != root.
    if slot['bass_pitch'] % 12 != root:
        return ()
    return tuple(value for value in chord if value != root)


def _local_costs(pitches, melody, family, config):
    preferred_low, preferred_high = config['preferred_range']
    # Total the values for range cost.
    range_cost = sum(max(preferred_low - pitch, 0, pitch - preferred_high) for pitch in pitches)
    # Subtract to find span.
    span = pitches[-1] - pitches[0]
    # Take the largest value for span cost.
    span_cost = max(0, span - config['preferred_span'])
    # Collect the selected entries as gaps.
    gaps = [right - left for left, right in zip(pitches, pitches[1:])]
    # Total the values for spacing cost.
    spacing_cost = sum(max(0, gap - config['max_adjacent_gap']) for gap in gaps)
    # Choose clearance based on not melody.
    clearance = None if not melody else min(melody) - pitches[-1]
    # Choose clearance cost based on clearance is None.
    clearance_cost = (0 if clearance is None else
                      max(0, config['preferred_melody_clearance'] - clearance))
    # Snapshot components as a dict.
    components = dict(range=range_cost, span=span_cost, spacing=spacing_cost,
                      melody_clearance=clearance_cost,
                      family=config['family_costs'][family])
    return components, clearance


def enumerate_voicings(slot, config=None):
    """Enumerate bounded shell/open/rootless candidates for one explicit chord."""
    slot = validate_slots([slot])[0]
    # Use validate config to compute config.
    config = validate_config(config)
    low, high = config['pitch_range']
    # Start an empty list for candidates.
    candidates = []
    # Process family from FAMILIES.
    for family in FAMILIES:
        # Use family pitch classes to compute pitch classes.
        pitch_classes = _family_pitch_classes(slot, family)
        # Skip this entry when no pitch classes.
        if not pitch_classes:
            continue
        # Collect the selected entries as options.
        options = [_pitch_options(pc, low, high) for pc in pitch_classes]
        # Start an empty list for family rows.
        family_rows = []
        # Process unordered from product(*options).
        for unordered in product(*options):
            # Snapshot ordered as a tuple.
            ordered = tuple(sorted(zip(unordered, pitch_classes)))
            # Snapshot pitches as a tuple.
            pitches = tuple(pitch for pitch, _ in ordered)
            if len(set(pitches)) != len(pitches) or pitches[-1] - pitches[0] > config['max_span']:
                continue
            # Skip this entry when family == 'open' and pitches[-1] - pitches[0] < 12.
            if family == 'open' and pitches[-1] - pitches[0] < 12:
                continue
            # Handle the case where slot['melody_pitches'].
            if slot['melody_pitches']:
                # Subtract to find clearance.
                clearance = min(slot['melody_pitches']) - pitches[-1]
                # Skip this entry when clearance < config['min_melody_clearance'].
                if clearance < config['min_melody_clearance']:
                    continue
            # Use local costs to compute components, clearance.
            components, clearance = _local_costs(pitches, slot['melody_pitches'], family, config)
            warnings = []
            # Handle the case where components['range'].
            if components['range']:
                # Collect 'outside_preferred_range' in warnings.
                warnings.append('outside_preferred_range')
            # Handle the case where components['span'].
            if components['span']:
                # Collect 'wide_span' in warnings.
                warnings.append('wide_span')
            # Handle the case where components['spacing'].
            if components['spacing']:
                # Collect 'wide_adjacent_gap' in warnings.
                warnings.append('wide_adjacent_gap')
            # Handle the case where components['melody_clearance'].
            if components['melody_clearance']:
                # Collect 'close_to_melody' in warnings.
                warnings.append('close_to_melody')
            # Collect this entry in family rows.
            family_rows.append(dict(
                family=family, pitches=list(pitches),
                pitch_classes=[pitch_class for _, pitch_class in ordered],
                pitch_sources=[dict(pitch=pitch, pitch_class=pitch_class)
                               for pitch, pitch_class in ordered],
                melody_clearance=clearance,
                local_costs=components, local_total=sum(components.values()), warnings=warnings))
        # Sort on family rows.
        family_rows.sort(key=lambda row: (row['local_total'], row['pitches']))
        # Merge these entries into candidates.
        candidates.extend(family_rows[:config['max_candidates_per_family']])
    # Sort on candidates.
    candidates.sort(key=lambda row: (row['local_total'], FAMILIES.index(row['family']), row['pitches']))
    return candidates


def _transition(previous, current, config):
    """Find a minimum-cost monotone one-to-one voice alignment with gaps."""
    # Assemble the tuple for old, new.
    old, new = tuple(previous), tuple(current)

    @lru_cache(None)
    def solve(i, j):
        # Exit early when i == len(old) and j == len(new).
        if i == len(old) and j == len(new):
            return (0, ())
        choices = []
        # Handle the case where i < len(old) and j < len(new).
        if i < len(old) and j < len(new):
            # Use abs to compute movement.
            movement = abs(old[i] - new[j])
            # Take the largest value for leap.
            leap = max(0, movement - config['preferred_leap'])
            # Use solve to compute cost, steps.
            cost, steps = solve(i + 1, j + 1)
            # Collect movement + leap + cost,  in choices.
            choices.append((movement + leap + cost, (('match', i, j, movement, leap),) + steps))
        # Handle the case where i < len(old).
        if i < len(old):
            # Use solve to compute cost, steps.
            cost, steps = solve(i + 1, j)
            # Collect this entry in choices.
            choices.append((config['exit_cost'] + cost, (('exit', i),) + steps))
        # Handle the case where j < len(new).
        if j < len(new):
            # Use solve to compute cost, steps.
            cost, steps = solve(i, j + 1)
            # Collect this entry in choices.
            choices.append((config['entry_cost'] + cost, (('entry', j),) + steps))
        return min(choices, key=lambda item: (item[0], item[1]))

    # Use solve to compute , steps.
    _, steps = solve(0, 0)
    matches, entries, exits = [], [], []
    motion = leap = 0
    # Process step from steps.
    for step in steps:
        # Handle the case where step[0] == 'match'.
        if step[0] == 'match':
            _, old_index, new_index, distance, excess = step
            # Collect this entry in matches.
            matches.append(dict(from_index=old_index, to_index=new_index, semitones=distance))
            motion += distance
            # Accumulate leap for this step.
            leap += excess
        elif step[0] == 'entry':
            # Collect step[1] in entries.
            entries.append(step[1])
        else:
            # Collect step[1] in exits.
            exits.append(step[1])
    # Snapshot components as a dict.
    components = dict(motion=motion, leap=leap,
                      entry=len(entries) * config['entry_cost'],
                      exit=len(exits) * config['exit_cost'])
    return dict(matches=matches, entries=entries, exits=exits,
                costs=components, total=sum(components.values()))


def search_voicing_path(slots, config=None):
    """Select a whole-voice path across slots using deterministic dynamic programming."""
    # Use validate slots to compute slots.
    slots = validate_slots(slots)
    # Use validate config to compute config.
    config = validate_config(config)
    # Collect the selected entries as layers.
    layers = [enumerate_voicings(slot, config) for slot in slots]
    # Collect the selected entries as unavailable.
    unavailable = [slot['id'] for slot, candidates in zip(slots, layers) if not candidates]
    # Exit early when unavailable.
    if unavailable:
        return dict(version='voicing_path_1', status='unavailable',
                    unavailable_slot_ids=unavailable, slots=[], transitions=[],
                    costs=None, config=config,
                    limitation='No candidate satisfies explicit range, span and melody clearance')

    # Collect the selected entries as states.
    states = [(candidate['local_total'], (index,), [])
              for index, candidate in enumerate(layers[0])]
    # Process layer index from range(1, len(layers)).
    for layer_index in range(1, len(layers)):
        next_states = []
        # Process current index, current from enumerate(layers[layer_index]).
        for current_index, current in enumerate(layers[layer_index]):
            choices = []
            # Process previous index, state from enumerate(states).
            for previous_index, state in enumerate(states):
                # Use transition to compute transition.
                transition = _transition(layers[layer_index - 1][previous_index]['pitches'],
                                         current['pitches'], config)
                # Collect this entry in choices.
                choices.append((state[0] + current['local_total'] + transition['total'],
                                state[1] + (current_index,), state[2] + [transition]))
            # Collect this entry in next states.
            next_states.append(min(choices, key=lambda item: (item[0], item[1])))
        states = next_states
    # Take the smallest value for total, indices, transitions.
    total, indices, transitions = min(states, key=lambda item: (item[0], item[1]))
    # Collect the selected entries as selected.
    selected = [deepcopy(layer[index]) for layer, index in zip(layers, indices)]

    # Count items for next voice id.
    next_voice_id = len(selected[0]['pitches'])
    voice_ids = [list(range(next_voice_id))]
    # Process transition from transitions.
    for transition in transitions:
        # Scale the value for current ids.
        current_ids = [None] * len(selected[len(voice_ids)]['pitches'])
        # Process match from transition['matches'].
        for match in transition['matches']:
            current_ids[match['to_index']] = voice_ids[-1][match['from_index']]
        # Process index from transition['entries'].
        for index in transition['entries']:
            current_ids[index] = next_voice_id
            next_voice_id += 1
        # Collect current ids in voice ids.
        voice_ids.append(current_ids)
    slot_rows = []
    # Process slot, candidate, identities from zip(slots, selected, voice_ids).
    for slot, candidate, identities in zip(slots, selected, voice_ids):
        # Merge these entries into candidate.
        candidate.update(slot_id=slot['id'], voice_ids=identities)
        # Collect candidate in slot rows.
        slot_rows.append(candidate)
    # Index the selected entries as local totals.
    local_totals = {key: sum(row['local_costs'][key] for row in slot_rows)
                    for key in ('range', 'span', 'spacing', 'melody_clearance', 'family')}
    # Index the selected entries as transition totals.
    transition_totals = {key: sum(row['costs'][key] for row in transitions)
                         for key in ('motion', 'leap', 'entry', 'exit')}
    # Snapshot components as a dict.
    components = dict(local=local_totals, transition=transition_totals)
    return dict(version='voicing_path_1', status='selected', unavailable_slot_ids=[],
                slots=slot_rows, transitions=transitions,
                costs=dict(components=components, total=total), config=config,
                limitation='Soft costs are engineering hints, not musical quality or playability proof')


# Apply voicing search.
def apply_voicing_search(piece, request, rule, texture_plan, voicing_slots, config=None):
    """Bind a fresh deterministic path into a copied P0-A texture plan.

    Slot identity and bass evidence must agree with the existing plan.  The
    resulting plan is revalidated by the P0-A contract before it is returned.
    """
    # Use search voicing path to compute path.
    path = search_voicing_path(voicing_slots, config)
    # Reject this input when path['status'] != 'selected'.
    if path['status'] != 'selected':
        raise ValueError('Voicing path unavailable for: ' + ', '.join(path['unavailable_slot_ids']))
    if not isinstance(texture_plan, dict) or not isinstance(texture_plan.get('slots'), list):
        raise ValueError('Invalid texture plan')
    # Reject this input when len(texture_plan['slots']) != len(voicing_slots).
    if len(texture_plan['slots']) != len(voicing_slots):
        raise ValueError('Voicing slots do not match texture plan')
    # Use deepcopy to compute plan.
    plan = deepcopy(texture_plan)
    # Process plan slot, source slot, selected from zip(plan['slots'], voicing_slots, path['slots']).
    for plan_slot, source_slot, selected in zip(plan['slots'], voicing_slots, path['slots']):
        if (not isinstance(plan_slot, dict) or plan_slot.get('id') != source_slot['id']
                or selected['slot_id'] != source_slot['id']
                or plan_slot.get('bass_pitch') != source_slot['bass_pitch']):
            raise ValueError('Voicing slot identity or bass mismatch')
        # Use deepcopy to compute plan_slot['voicing'].
        plan_slot['voicing'] = deepcopy(selected['pitches'])
    return validate_texture_plan(piece, request, rule, plan), path
