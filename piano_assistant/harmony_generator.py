"""Deterministic local triad proposals, independent from Suno and remote models.

Only explicitly permitted accompaniment is changed. No beat/hand inference.
"""
from .harmony_workspace import validate_request
from .harmony_preservation import apply_pitch_proposal


# Generate.
def generate(request):
    # Use validate request to compute raw.
    raw = validate_request(request)
    piece = request['context']
    # Snapshot allowed as a set.
    allowed = set(request['allowed_ids'])
    notes = piece['notes']
    # Start an empty list for alternatives.
    alternatives = []
    # Process quality, intervals from [('major', (0, 4, 7)), ('minor', (0, 3, 7))].
    for quality, intervals in [('major', (0, 4, 7)), ('minor', (0, 3, 7))]:
        # Start an empty mapping for pitches.
        pitches = {}
        # Process n from sorted(notes, key=lambda n: (n['start'], n['id'])).
        for n in sorted(notes, key=lambda n: (n['start'], n['id'])):
            # Skip this entry when n['id'] not in allowed.
            if n['id'] not in allowed:
                continue
            # Sounding protected notes are evidence, not an inferred melody identity.
            fixed = [x for x in notes if x['id'] not in allowed and
                     x['start'] < n['end'] and x['end'] > n['start']]
            # Skip this entry when no fixed.
            if not fixed:
                continue
            # Start an empty list for choices.
            choices = []
            # Process root from range(12).
            for root in range(12):
                # Deduplicate entries for chord.
                chord = {(root + i) % 12 for i in intervals}
                # Total the values for fit.
                fit = sum(min(n['end'], x['end']) - max(n['start'], x['start'])
                          for x in fixed if x['pitch'] % 12 in chord)
                # Process each pitch.
                for pitch in range(max(0, n['pitch']-3), min(127, n['pitch']+3)+1):
                    # Skip this entry when pitch == n['pitch'] or pitch % 12 not in chord.
                    if pitch == n['pitch'] or pitch % 12 not in chord:
                        continue
                    # Avoid crossings of the sounding protected upper notes.
                    if any(n['pitch'] < x['pitch'] <= pitch for x in fixed):
                        continue
                    # Collect this entry in choices.
                    choices.append((-fit, abs(pitch-n['pitch']), root, pitch))
            # Process , , , pitch from sorted(choices).
            for _, _, _, pitch in sorted(choices):
                # Snapshot proposed as a dict.
                proposed = dict(pitches, **{n['id']: pitch})
                try:
                    # Apply pitch proposal.
                    apply_pitch_proposal(piece, raw, request, proposed,
                                         {'method': 'local_triad_rules_v1', 'quality': quality})
                except ValueError:
                    continue
                pitches = proposed
                break
        # Handle the case where pitches.
        if pitches:
            # Use apply pitch proposal to compute value.
            value = apply_pitch_proposal(piece, raw, request, pitches,
                {'method': 'local_triad_rules_v1', 'quality': quality,
                 'description': '本地三和弦规则草稿；非 AI/Suno；未听审，无乐理或审美保证'})
            if not any(v['midi_sha256'] == value['midi_sha256'] for v in alternatives):
                # Collect value in alternatives.
                alternatives.append(value)
    # Reject this input when no alternatives.
    if not alternatives:
        raise ValueError('当前保护范围没有可安全修改且有保护音上下文的伴奏；未生成候选')
    return alternatives
