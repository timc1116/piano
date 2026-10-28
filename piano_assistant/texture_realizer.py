"""Deterministic, opt-in realization of validated project-authored textures.

This module does not select accompaniment notes, infer harmony, or grant edit
permission.  It expands an already bound ``texture_plan_1`` into the existing
``phrase_target_1`` protocol and lets ``compile_phrase`` enforce the final
creative-edit boundary.
"""
from copy import deepcopy
from pathlib import Path

from .arrangement_plan import compile_phrase
from .arrangement_rules import parse_rule, quarters, validate_texture_plan, validate_rule
from .time_grid import TimeGrid


RULE_DIRECTORY = Path(__file__).with_name('rules') / 'textures'


def available_texture_rules():
    """Return the exact bundled rule IDs; filenames are never caller-controlled."""
    return tuple(sorted(path.stem for path in RULE_DIRECTORY.glob('*.json')))


def load_texture_rule(rule_id):
    """Load one bundled project-authored rule by its validated public ID."""
    if not isinstance(rule_id, str) or rule_id not in available_texture_rules():
        raise ValueError('Unknown bundled texture rule')
    rule = parse_rule((RULE_DIRECTORY / (rule_id + '.json')).read_text(encoding='utf-8'))
    if rule.get('id') != rule_id:
        raise ValueError('Bundled rule ID/filename mismatch')
    return validate_rule(rule)


def realize_texture(piece, request, rule, texture_plan):
    """Return a phrase target and note-level provenance without mutating inputs."""
    rule = validate_rule(rule)
    texture_plan = validate_texture_plan(piece, request, rule, texture_plan)
    grid = TimeGrid(piece['time_grid'])
    events, provenance = [], []
    last_slot_index = len(texture_plan['slots']) - 1
    inner_events = next((layer['events'] for layer in rule['layers']
                         if layer['role'] == 'inner'), [])
    last_inner_onset = max((quarters(event['onset_quarters']) for event in inner_events),
                           default=None)

    for slot_index, slot in enumerate(texture_plan['slots']):
        slot_start = quarters(slot['start_quarters'])
        for layer_index, layer in enumerate(rule['layers']):
            for event_index, event in enumerate(layer['events']):
                event_onset = quarters(event['onset_quarters'])
                if (rule['ending'] == 'omit_last_inner_attack'
                        and slot_index == last_slot_index and layer['role'] == 'inner'
                        and event_onset == last_inner_onset):
                    continue
                start_beat = slot_start + event_onset
                end_beat = start_beat + quarters(event['duration_quarters'])
                pitches = ([slot['bass_pitch']] if layer['role'] == 'bass'
                           else [slot['voicing'][index] for index in event['pitch_indices']])
                for pitch_position, pitch in enumerate(pitches):
                    ident = 'tx-%s-%02d-%s-%02d-%02d' % (
                        request['sha256'][:12], slot_index, layer['role'],
                        event_index, pitch_position)
                    target = dict(id=ident, source_note_id=None, pitch=pitch,
                                  start=grid.beat_to_seconds(float(start_beat)),
                                  end=grid.beat_to_seconds(float(end_beat)),
                                  velocity=event['velocity'])
                    events.append(target)
                    provenance.append(dict(
                        event_id=ident, rule_id=rule['id'], rule_sha256=texture_plan['rule_sha256'],
                        slot_id=slot['id'], slot_index=slot_index, layer=layer['role'],
                        layer_index=layer_index, rule_event_index=event_index,
                        pitch_position=pitch_position,
                        pitch_source='bass_pitch' if layer['role'] == 'bass' else 'voicing',
                        pitch_index=0 if layer['role'] == 'bass' else event['pitch_indices'][pitch_position]))

    start = quarters(texture_plan['span']['start_quarters'])
    end = quarters(texture_plan['span']['end_quarters'])
    proposal = dict(
        version='phrase_target_1', request_sha256=request['sha256'],
        source=deepcopy(request['source']),
        span=dict(start=grid.beat_to_seconds(float(start)), end=grid.beat_to_seconds(float(end))),
        source_note_ids=deepcopy(texture_plan['source_note_ids']),
        anchor_note_ids=deepcopy(texture_plan['anchor_note_ids']),
        brief=dict(
            source_basis=texture_plan['role_basis']['evidence'],
            preserve='Keep all anchors, unselected notes, explicit pitches, locks and timing metadata',
            direction='Realize project-authored texture rule ' + rule['id'],
            arrival=('Omit the last inner attack for phrase release' if rule['ending'] != 'unchanged'
                     else 'Keep the final scheduled attack'),
            uncertainty='Engineering realization only; musical value and playability are not verified'),
        events=events)
    audit = dict(
        version='texture_realization_1', request_sha256=request['sha256'],
        texture_plan=deepcopy(texture_plan), rule=deepcopy(rule),
        target_event_count=len(events), omitted_last_inner_attack=rule['ending'] != 'unchanged',
        event_provenance=provenance, music_acceptance='not_verified')
    return proposal, audit


def compile_texture(piece, request, rule, texture_plan):
    """Realize and compile through the existing permission/MIDI validation path."""
    proposal, realization_audit = realize_texture(piece, request, rule, texture_plan)
    candidate_plan, phrase_audit = compile_phrase(piece, request, proposal)
    return candidate_plan, dict(realization=realization_audit, phrase=phrase_audit)
