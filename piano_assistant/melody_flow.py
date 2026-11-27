"""Bounded melody/other-voice observations for a contextual creative judgment.

No taste score, automatic correction, role confirmation or permission grant.
Use existing continuity hypotheses; never replace an ambiguous line by top notes.
"""
from copy import deepcopy
from statistics import median

from .time_grid import TimeGrid


def _bounded(rows, limit):
    # Count items for count.
    count = len(rows)
    # Choose indices based on count <= limit.
    indices = range(count) if count <= limit else [round(i*(count-1)/(limit-1)) for i in range(limit)]
    return dict(items=[rows[i] for i in indices], total=count,
                omitted=max(0, count-limit), sampling='all' if count <= limit else 'uniform chronological indices')


def melody_flow_evidence(piece, analysis, role_hypotheses=None):
    """Read saved note events and existing analysis without mutating either.

    All timings are observations. A large IOI can be a held note, breath or
    hesitation; a semitone with another voice can be an intentional suspension.
    Neither is an instruction to move or remove a note.
    """
    # Index the selected entries as notes.
    notes = {n['id']: n for n in piece.get('notes', [])}
    # Order the entries for chronological.
    chronological = sorted(notes.values(), key=lambda r: (r['start'], r['id']))
    # Look up 'melodic_structure' on analysis for melodic.
    melodic = analysis.get('melodic_structure', {})
    # Index the selected entries as saved.
    saved = {r['note_id']: r for r in piece.get('annotations', {}).get('notes', [])}
    # Choose clock based on piece.get('time_grid').
    clock = TimeGrid(piece['time_grid']) if piece.get('time_grid') else None
    # Look up 'allowed_range' on piece.get('protection', {}) for scope.
    scope = piece.get('protection', {}).get('allowed_range',
                dict(start=0., end=piece.get('duration_seconds', 0.)))
    lo, hi = max(0., scope['start']-2.), min(piece.get('duration_seconds', 0.), scope['end']+2.)

    def nearby(start, end):
        return start < hi and end > lo

    def role(ident):
        return deepcopy(saved.get(ident, {}).get('role', dict(value=None, status='unknown')))

    lines, connections, interactions = [], [], []
    # Snapshot eligible as a set.
    eligible = set()
    # Snapshot selected as a set.
    selected = set((role_hypotheses or {}).get('selected_strand_ids', []))
    # Collect the selected entries as confirmed ids.
    confirmed_ids = [k for k in (role_hypotheses or {}).get('confirmed_melody_note_ids', [])
                     if k in notes]
    # Start an empty list for strand inputs.
    strand_inputs = []
    # Handle the case where len(confirmed_ids) >= 2.
    if len(confirmed_ids) >= 2:
        # Collect this entry in strand inputs.
        strand_inputs.append(dict(id='confirmed-melody', note_ids=confirmed_ids,
            status='confirmed', role=dict(value='melody', status='user_confirmed'),
            role_hypothesis_source='saved_note_annotations'))
    # Merge these entries into strand inputs.
    strand_inputs.extend(melodic.get('strands', []))
    # Process strand from strand_inputs.
    for strand in strand_inputs:
        # Look up 'note_ids' on strand for ids.
        ids = strand.get('note_ids', [])
        # Look up 'role' on strand for hypothesis.
        hypothesis = strand.get('role', {})
        directly_confirmed = strand.get('id') == 'confirmed-melody'
        usable = ((directly_confirmed or strand.get('status') == 'candidate') and
                  (directly_confirmed or hypothesis.get('value') == 'melody' or strand.get('id') in selected) and
                  all(ident in notes for ident in ids) and
                  len(ids) >= (2 if directly_confirmed else 3))
        # Skip this entry when no usable.
        if not usable:
            continue
        # A confirmed incompatible role cannot be silently reinterpreted.
        if any(role(k)['status'] == 'user_confirmed' and role(k)['value'] != 'melody' for k in ids):
            continue
        # Collect strand['id'] in eligible.
        eligible.add(strand['id'])
        # Order the entries for sequence.
        sequence = sorted((notes[k] for k in ids), key=lambda n: (n['start'], n['id']))
        use_grid = clock is not None and all(n['start'] >= clock.grid['origin_seconds'] for n in sequence)
        # Choose coordinate based on use_grid.
        coordinate = (lambda n: clock.seconds_to_beat(n['start'])) if use_grid else (lambda n: n['start'])
        # Collect the selected entries as iois.
        iois = [coordinate(b)-coordinate(a) for a, b in zip(sequence, sequence[1:])]
        # Handle the case where any((value <= 0 for value in iois)).
        if any(value <= 0 for value in iois):
            # Discard on eligible.
            eligible.discard(strand['id'])
            continue
        # Collect this entry in lines.
        lines.append(dict(strand_id=strand['id'], note_ids=[n['id'] for n in sequence],
                          role=hypothesis.copy(), status=('user_confirmed' if directly_confirmed else 'hypothesis'),
                          role_hypothesis_source=(strand.get('role_hypothesis_source') if directly_confirmed else
                              ('mf_b_explainable_ranking' if strand['id'] in selected
                               and hypothesis.get('value') != 'melody' else 'upstream_role')),
                          confirmed_melody_note_ids=[k for k in ids if role(k)['status'] == 'user_confirmed'],
                          rhythm_basis='quarter_beats' if use_grid else 'seconds'))
        # Process i, a, b from enumerate(zip(sequence, sequence[1:])).
        for i, (a, b) in enumerate(zip(sequence, sequence[1:])):
            # Skip this entry when not nearby(a['start'], b['end']).
            if not nearby(a['start'], b['end']):
                continue
            # Combine the values for neighbors.
            neighbors = iois[max(0, i-2):i] + iois[i+1:i+3]
            # Choose reference based on len(neighbors) >= 2.
            reference = median(neighbors) if len(neighbors) >= 2 else None
            # Choose ratio based on reference.
            ratio = iois[i]/reference if reference else None
            # Collect this entry in connections.
            connections.append(dict(strand_id=strand['id'], note_ids=[a['id'], b['id']],
                start=a['start'], end=b['end'], interval_semitones=b['pitch']-a['pitch'],
                ioi=iois[i], rhythm_basis='quarter_beats' if use_grid else 'seconds',
                note_gap_seconds=b['start']-a['end'], neighbor_ioi_median=reference,
                ioi_ratio_to_neighbors=ratio,
                review_cue='longer_local_spacing' if ratio is not None and ratio >= 2 else 'context',
                status='observation', confidence=None))
        # Snapshot own as a set.
        own = set(ids)
        # Process n from sequence.
        for n in sequence:
            # Skip this entry when not nearby(n['start'], n['end']).
            if not nearby(n['start'], n['end']):
                continue
            # Include later attacks during a sustained melody note, not just its onset.
            overlaps = []
            # Process other from chronological.
            for other in chronological:
                if other['id'] in own or other['start'] >= n['end'] or other['end'] <= n['start']:
                    continue
                # Collect this entry in overlaps.
                overlaps.append(dict(note_id=other['id'], role=role(other['id']),
                    start=max(n['start'], other['start']), end=min(n['end'], other['end']),
                    attack_offset_seconds=other['start']-n['start'],
                    interval_semitones=other['pitch']-n['pitch'],
                    pitch_class_distance=(other['pitch']-n['pitch']) % 12,
                    velocity_delta=other['velocity']-n['velocity'],
                    velocity_source=other.get('velocity_source', 'unknown')))
            # Collect this entry in interactions.
            interactions.append(dict(strand_id=strand['id'], melody_note_id=n['id'],
                melody_velocity_source=n.get('velocity_source', 'unknown'),
                start=n['start'], end=n['end'], other_voice_overlaps=_bounded(overlaps, 12),
                status='observation'))

    # Index the selected entries as fragments.
    fragments = {f['id']: f for f in melodic.get('fragments', [])}
    # Start an empty list for motifs.
    motifs = []
    # Process relation from melodic.get('relationships', []).
    for relation in melodic.get('relationships', []):
        # Look up relation['from_fragment_id'] on fragments for a.
        a = fragments.get(relation['from_fragment_id'])
        # Look up relation['to_fragment_id'] on fragments for b.
        b = fragments.get(relation['to_fragment_id'])
        if not a or not b or a['strand_id'] not in eligible or b['strand_id'] not in eligible:
            continue
        if not (nearby(a['start'], a['end']) or nearby(b['start'], b['end'])):
            continue
        keys = ('id', 'note_ids', 'strand_id', 'start', 'end', 'ioi', 'durations',
                'pitches', 'intervals_semitones', 'rhythm_basis')
        # Collect this entry in motifs.
        motifs.append(dict(relation_id=relation['id'], kind=relation['kind'],
            rhythm_relation=relation['rhythm_relation'], same_candidate_strand=relation['same_candidate_strand'],
            reference={k: deepcopy(a[k]) for k in keys if k in a},
            comparison={k: deepcopy(b[k]) for k in keys if k in b},
            status='pattern_similarity_not_confirmed_core_motif'))
    # Sort on connections.
    connections.sort(key=lambda r: (r['start'], r['strand_id']))
    # Sort on interactions.
    interactions.sort(key=lambda r: (r['start'], r['strand_id']))
    # Sort on motifs.
    motifs.sort(key=lambda r: (r['comparison']['start'], r['reference']['start']))
    # Choose status based on confirmed_ids and lines.
    status = ('confirmed_melody_available' if confirmed_ids and lines else
              ('hypotheses_available' if lines else 'insufficient_role_or_continuity'))
    return dict(version='melody_flow_1', status=status,
        read_only_context_range=dict(start=lo, end=hi),
        lines=_bounded(lines, 24), connections=_bounded(connections, 64),
        motif_comparisons=_bounded(motifs, 32), accompaniment_interactions=_bounded(interactions, 48),
        upstream_pattern_coverage=deepcopy(melodic.get('coverage', {})),
        limitations=[
            'No calibrated mainstream-taste score or verified hesitation detector. Cues require contextual judgment.',
            'Unanchored polyphony is unresolved; never assume the highest note is melody or assign hands.',
            'Pattern similarity does not identify the intended core motif; the earlier occurrence is not a correction target.',
            'IOI ratios use neighboring onsets, not BPM; seconds may reflect rubato or tempo change.',
            'Longer spacing, leaps, chromatic intervals and stronger other voices can be intentional.',
            'Overlap records use note events, not pedal resonance or acoustic masking. Velocity is not measured loudness.',
            'Unlisted overlaps or connections may be omitted; inspect coverage and full notes before judging absence.',
            'Other voices are not confirmed accompaniment. Saved role labels remain authoritative per note.',
            'Context and motif references outside allowed_range are read-only; all existing locks still apply.'
        ])
