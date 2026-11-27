"""Explainable melody-role alternatives and context cues, never an aesthetic verdict.

This layer ranks already extracted continuity strands.  It deliberately omits
absolute register: the highest strand is not privileged.  Scores are audit aids,
not probabilities, labels, or permission to edit.
"""

from collections import Counter, defaultdict
from statistics import median

from .time_grid import TimeGrid


def _signature(values):
    # Exit early when no values.
    if not values:
        return ()
    base = median(values) or 1.0
    return tuple(round(value / base, 2) for value in values)


def melody_role_hypotheses(piece, analysis):
    # Look up 'melodic_structure' on analysis for melodic.
    melodic = analysis.get('melodic_structure', {})
    # Collect the selected entries as strands.
    strands = [s for s in melodic.get('strands', []) if s.get('status') == 'candidate']
    # Index the selected entries as fragments.
    fragments = {f['id']: f for f in melodic.get('fragments', [])}
    # Index the selected entries as saved.
    saved = {r['note_id']: r for r in piece.get('annotations', {}).get('notes', [])}
    # Index the selected entries as note order.
    note_order = {n['id']: (n['start'], n['id']) for n in piece.get('notes', [])}
    # Order the entries for confirmed melody.
    confirmed_melody = sorted(
        (ident for ident, row in saved.items()
         if ident in note_order and row.get('role', {}).get('status') == 'user_confirmed'
         and row.get('role', {}).get('value') == 'melody'),
        key=note_order.get)
    # Use counter to compute same strand.
    same_strand = Counter()
    # Create relation ids buckets on first use.
    relation_ids = defaultdict(list)
    # Process relation from melodic.get('relationships', []).
    for relation in melodic.get('relationships', []):
        a, b = fragments.get(relation.get('from_fragment_id')), fragments.get(relation.get('to_fragment_id'))
        # Handle the case where a and b and (a['strand_id'] == b['strand_id']).
        if a and b and a['strand_id'] == b['strand_id']:
            same_strand[a['strand_id']] += 1
            # Collect relation['id'] in relation_ids[a['strand_id']].
            relation_ids[a['strand_id']].append(relation['id'])
    # Use counter to compute phrases.
    phrases = Counter(r.get('strand_id') for r in melodic.get('structure', {}).get('phrase_candidates', []))
    # Use counter to compute syncopated.
    syncopated = Counter(r.get('strand_id') for r in melodic.get('syncopation', {}).get('checks', [])
                         if r.get('status') == 'candidate' and r.get('reason') == 'weak_onset_crosses_pulse')
    # Use counter to compute rhythm counts.
    rhythm_counts = Counter(_signature(s.get('ioi', [])) for s in strands)

    rows = []
    # Process strand from strands.
    for strand in strands:
        ident, ids = strand['id'], strand['note_ids']
        # Collect the selected entries as confirmed.
        confirmed = [saved[k]['role']['value'] for k in ids if k in saved and
                     saved[k]['role']['status'] == 'user_confirmed']
        families, contrary = [], []
        # Handle the case where confirmed.
        if confirmed:
            # Order the entries for values.
            values = sorted(set(confirmed))
            # Handle the case where values == ['melody'].
            if values == ['melody']:
                # Collect this entry in families.
                families.append(dict(kind='confirmed_melody_anchor', weight=100,
                                     note_ids=[k for k in ids if k in saved and
                                               saved[k]['role']['status'] == 'user_confirmed']))
            else:
                # Collect this entry in contrary.
                contrary.append(dict(kind='confirmed_non_melody_anchor', values=values))
        # Handle the case where same_strand[ident].
        if same_strand[ident]:
            # Collect this entry in families.
            families.append(dict(kind='same_strand_motif_recurrence', weight=2,
                                 count=same_strand[ident], relation_ids=relation_ids[ident][:12]))
        # Handle the case where phrases[ident].
        if phrases[ident]:
            # Collect this entry in families.
            families.append(dict(kind='phrase_articulation', weight=2, count=phrases[ident]))
        # Use signature to compute signature.
        signature = _signature(strand.get('ioi', []))
        # Handle the case where len(set(signature)) > 1 and rhythm_counts[signature] == 1.
        if len(set(signature)) > 1 and rhythm_counts[signature] == 1:
            # Collect this entry in families.
            families.append(dict(kind='distinct_nonuniform_rhythm', weight=1, signature=list(signature)))
        # Handle the case where syncopated[ident].
        if syncopated[ident]:
            # Collect this entry in families.
            families.append(dict(kind='meter_supported_syncopation', weight=1, count=syncopated[ident]))
        # Total the values for score.
        score = sum(f['weight'] for f in families)
        # Collect this entry in rows.
        rows.append(dict(strand_id=ident, note_ids=list(ids), score=score,
                         evidence_families=families, contrary_evidence=contrary,
                         mean_pitch=(sum(strand['pitches']) / len(strand['pitches'])
                                     if strand.get('pitches') else None),
                         status='excluded' if contrary else 'alternative', confidence=None))

    # Order the entries for eligible.
    eligible = sorted((r for r in rows if not r['contrary_evidence']), key=lambda r: (-r['score'], r['strand_id']))
    selected = []
    # Explicit note labels are authoritative even when automatic continuity
    # extraction splits the melody into short/unknown strands.  Do not require
    # those notes to coincide with a candidate strand before using them.
    if len(confirmed_melody) < 2 and eligible:
        # Read lead from eligible[0].
        lead = eligible[0]
        # Deduplicate entries for kinds.
        kinds = {f['kind'] for f in lead['evidence_families']}
        anchored = 'confirmed_melody_anchor' in kinds
        # Choose runner based on len(eligible) > 1.
        runner = eligible[1]['score'] if len(eligible) > 1 else -1
        # Two independent musical evidence families and separation from alternatives
        # are required when there is no user-confirmed role.
        if anchored or (len(kinds) >= 2 and lead['score'] >= 3 and lead['score'] - runner >= 2):
            lead['status'] = 'leading_hypothesis'
            # Collect lead['strand_id'] in selected.
            selected.append(lead['strand_id'])
    # Choose status based on len(confirmed_melody) >= 2.
    status = ('confirmed_melody' if len(confirmed_melody) >= 2 else
              ('leading_hypothesis' if selected else ('ambiguous' if rows else 'unavailable')))
    return dict(version='melody_role_hypotheses_1', status=status,
                selected_strand_ids=selected, confirmed_melody_note_ids=confirmed_melody,
                alternatives=rows,
                scoring=dict(semantics='additive audit weights, not probabilities',
                             selection='confirmed anchor, or >=2 evidence families, score >=3, lead >=2',
                             excluded_features=['absolute pitch', 'highest note', 'longest note', 'velocity alone']),
                limitations=[
                    'A leading hypothesis is not a saved role label and must not be written back automatically.',
                    'Motif recurrence can belong to accompaniment; rhythm contrast can belong to an inner voice.',
                    'If alternatives remain close, diagnosis must abstain instead of choosing the highest strand.',
                    'Continuity extraction can split or merge voices; pedal and acoustic salience are unavailable.'
                ])


def joint_melody_diagnosis(piece, analysis, roles):
    """Emit competing interpretations for timing/pitch events, not repair commands."""
    # Index the selected entries as notes.
    notes = {n['id']: n for n in piece.get('notes', [])}
    # Look up 'melodic_structure' on analysis for melodic.
    melodic = analysis.get('melodic_structure', {})
    # Index the selected entries as strands.
    strands = {s['id']: s for s in melodic.get('strands', [])}
    # Deduplicate entries for phrase ends.
    phrase_ends = {round(r['end'], 6) for r in melodic.get('structure', {}).get('phrase_candidates', [])}
    # Index the selected entries as sync.
    sync = {r['note_id']: r for r in melodic.get('syncopation', {}).get('checks', [])}
    # Snapshot all notes as a list.
    all_notes = list(piece.get('notes', []))
    # Choose clock based on piece.get('time_grid').
    clock = TimeGrid(piece['time_grid']) if piece.get('time_grid') else None
    rows = []
    lines = []
    # Collect the selected entries as confirmed.
    confirmed = [notes[k] for k in roles.get('confirmed_melody_note_ids', []) if k in notes]
    # Handle the case where len(confirmed) >= 2.
    if len(confirmed) >= 2:
        # Collect 'confirmed-melody',  in lines.
        lines.append(('confirmed-melody', sorted(confirmed, key=lambda n: (n['start'], n['id']))))
    # Process strand id from roles.get('selected_strand_ids', []).
    for strand_id in roles.get('selected_strand_ids', []):
        # Look up strand_id on strands for strand.
        strand = strands.get(strand_id)
        # Skip this entry when no strand.
        if not strand:
            continue
        # Collect the selected entries as sequence.
        sequence = [notes[k] for k in strand['note_ids'] if k in notes]
        # Sort on sequence.
        sequence.sort(key=lambda n: (n['start'], n['id']))
        # Collect strand id, sequence in lines.
        lines.append((strand_id, sequence))
    # Process strand id, sequence from lines.
    for strand_id, sequence in lines:
        use_grid = clock is not None and all(n['start'] >= clock.grid['origin_seconds'] for n in sequence)
        # Choose coordinate based on use_grid.
        coordinate = (lambda n: clock.seconds_to_beat(n['start'])) if use_grid else (lambda n: n['start'])
        # Collect the selected entries as iois.
        iois = [coordinate(b) - coordinate(a) for a, b in zip(sequence, sequence[1:])]
        # Process index, a, b from enumerate(zip(sequence, sequence[1:])).
        for index, (a, b) in enumerate(zip(sequence, sequence[1:])):
            # Combine the values for neighbors.
            neighbors = iois[max(0, index-2):index] + iois[index+1:index+3]
            # Choose reference based on len(neighbors) >= 2.
            reference = median(neighbors) if len(neighbors) >= 2 else None
            # Choose ratio based on reference.
            ratio = iois[index] / reference if reference else None
            # Subtract to find gap.
            gap = b['start'] - a['end']
            # Subtract to find interval.
            interval = b['pitch'] - a['pitch']
            interpretations = []
            # Handle the case where ratio is not None and ratio >= 1.8.
            if ratio is not None and ratio >= 1.8:
                # Collect this entry in interpretations.
                interpretations.append(dict(kind='possible_hesitation', support=['locally_longer_onset_spacing']))
                # Handle the case where not piece.get('time_grid').
                if not piece.get('time_grid'):
                    # Collect this entry in interpretations.
                    interpretations.append(dict(kind='possible_rubato_or_tempo_flex',
                                                support=['no_confirmed_grid']))
            if round(a['end'], 6) in phrase_ends or gap > 0 and round(b['start'], 6) in phrase_ends:
                # Collect this entry in interpretations.
                interpretations.append(dict(kind='intentional_phrase_breath', support=['tentative_phrase_boundary']))
            check = sync.get(a['id']) or sync.get(b['id'])
            # Handle the case where check and check.get('reason') == 'weak_onset_crosses_pulse'.
            if check and check.get('reason') == 'weak_onset_crosses_pulse':
                # Collect this entry in interpretations.
                interpretations.append(dict(kind='meter_supported_syncopation', support=[check['note_id']]))
            # Handle the case where abs(interval) in (1, 2) and index + 2 < len(sequence).
            if abs(interval) in (1, 2) and index + 2 < len(sequence):
                c = sequence[index+2]
                # Handle the case where (b['pitch'] - a['pitch']) * (c['pitch'] - b['pitch']) < 0.
                if (b['pitch']-a['pitch']) * (c['pitch']-b['pitch']) < 0:
                    # Collect this entry in interpretations.
                    interpretations.append(dict(kind='passing_or_neighbor_ornament', support=[a['id'], b['id'], c['id']]))
            # Handle the case where abs(interval) == 1.
            if abs(interval) == 1:
                # Collect this entry in interpretations.
                interpretations.append(dict(kind='chromatic_tension_appoggiatura_or_ornament',
                                            support=['semitone_is_not_error']))
            # Handle the case where abs(interval) >= 7.
            if abs(interval) >= 7:
                # Collect this entry in interpretations.
                interpretations.append(dict(kind='expressive_leap_or_register_change', support=['leap_is_not_error']))
            # Handle the case where interpretations.
            if interpretations:
                # Deduplicate entries for own.
                own = {n['id'] for n in sequence}
                overlaps = []
                # Process other from all_notes.
                for other in all_notes:
                    if other['id'] in own or other['start'] >= b['end'] or other['end'] <= a['start']:
                        continue
                    # Collect this entry in overlaps.
                    overlaps.append(dict(note_id=other['id'], start=other['start'], end=other['end'],
                                         attack_offset_seconds=other['start']-a['start'],
                                         interval_to_arrival_semitones=other['pitch']-b['pitch']))
                # Collect this entry in rows.
                rows.append(dict(strand_id=strand_id, note_ids=[a['id'], b['id']], start=a['start'], end=b['end'],
                                 ioi=iois[index], local_reference=reference, ratio=ratio,
                                 rhythm_basis='quarter_beats' if use_grid else 'seconds',
                                 gap_seconds=gap, interval_semitones=interval,
                                 interpretations=interpretations,
                                 supporting_voice_context=dict(status=('observed' if overlaps else 'none'),
                                                               overlaps=overlaps[:12],
                                                               omitted=max(0, len(overlaps)-12)),
                                 verdict='context_required', confidence=None))
    return dict(version='joint_melody_diagnosis_1', role_status=roles.get('status'),
                status='cues_available' if rows else ('no_review_cues' if lines else 'abstained_role_ambiguity'),
                cues=rows[:64], total_cues=len(rows), omitted=max(0, len(rows)-64),
                accompaniment_semantics='Inspect overlapping voices jointly; none is confirmed accompaniment without a saved role.',
                limitations=['Cues are competing explanations, not defects or edit operations.',
                             'Rubato requires comparison across a longer phrase; a single long interval cannot prove it.',
                             'Harmonic tension and appoggiatura identity require contextual listening or stronger harmonic evidence.'])
