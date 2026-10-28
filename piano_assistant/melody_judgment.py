"""Explainable melody-role alternatives and context cues, never an aesthetic verdict.

This layer ranks already extracted continuity strands.  It deliberately omits
absolute register: the highest strand is not privileged.  Scores are audit aids,
not probabilities, labels, or permission to edit.
"""

from collections import Counter, defaultdict
from statistics import median

from .time_grid import TimeGrid


def _signature(values):
    if not values:
        return ()
    base = median(values) or 1.0
    return tuple(round(value / base, 2) for value in values)


def melody_role_hypotheses(piece, analysis):
    melodic = analysis.get('melodic_structure', {})
    strands = [s for s in melodic.get('strands', []) if s.get('status') == 'candidate']
    fragments = {f['id']: f for f in melodic.get('fragments', [])}
    saved = {r['note_id']: r for r in piece.get('annotations', {}).get('notes', [])}
    note_order = {n['id']: (n['start'], n['id']) for n in piece.get('notes', [])}
    confirmed_melody = sorted(
        (ident for ident, row in saved.items()
         if ident in note_order and row.get('role', {}).get('status') == 'user_confirmed'
         and row.get('role', {}).get('value') == 'melody'),
        key=note_order.get)
    same_strand = Counter()
    relation_ids = defaultdict(list)
    for relation in melodic.get('relationships', []):
        a, b = fragments.get(relation.get('from_fragment_id')), fragments.get(relation.get('to_fragment_id'))
        if a and b and a['strand_id'] == b['strand_id']:
            same_strand[a['strand_id']] += 1
            relation_ids[a['strand_id']].append(relation['id'])
    phrases = Counter(r.get('strand_id') for r in melodic.get('structure', {}).get('phrase_candidates', []))
    syncopated = Counter(r.get('strand_id') for r in melodic.get('syncopation', {}).get('checks', [])
                         if r.get('status') == 'candidate' and r.get('reason') == 'weak_onset_crosses_pulse')
    rhythm_counts = Counter(_signature(s.get('ioi', [])) for s in strands)

    rows = []
    for strand in strands:
        ident, ids = strand['id'], strand['note_ids']
        confirmed = [saved[k]['role']['value'] for k in ids if k in saved and
                     saved[k]['role']['status'] == 'user_confirmed']
        families, contrary = [], []
        if confirmed:
            values = sorted(set(confirmed))
            if values == ['melody']:
                families.append(dict(kind='confirmed_melody_anchor', weight=100,
                                     note_ids=[k for k in ids if k in saved and
                                               saved[k]['role']['status'] == 'user_confirmed']))
            else:
                contrary.append(dict(kind='confirmed_non_melody_anchor', values=values))
        if same_strand[ident]:
            families.append(dict(kind='same_strand_motif_recurrence', weight=2,
                                 count=same_strand[ident], relation_ids=relation_ids[ident][:12]))
        if phrases[ident]:
            families.append(dict(kind='phrase_articulation', weight=2, count=phrases[ident]))
        signature = _signature(strand.get('ioi', []))
        if len(set(signature)) > 1 and rhythm_counts[signature] == 1:
            families.append(dict(kind='distinct_nonuniform_rhythm', weight=1, signature=list(signature)))
        if syncopated[ident]:
            families.append(dict(kind='meter_supported_syncopation', weight=1, count=syncopated[ident]))
        score = sum(f['weight'] for f in families)
        rows.append(dict(strand_id=ident, note_ids=list(ids), score=score,
                         evidence_families=families, contrary_evidence=contrary,
                         mean_pitch=(sum(strand['pitches']) / len(strand['pitches'])
                                     if strand.get('pitches') else None),
                         status='excluded' if contrary else 'alternative', confidence=None))

    eligible = sorted((r for r in rows if not r['contrary_evidence']), key=lambda r: (-r['score'], r['strand_id']))
    selected = []
    # Explicit note labels are authoritative even when automatic continuity
    # extraction splits the melody into short/unknown strands.  Do not require
    # those notes to coincide with a candidate strand before using them.
    if len(confirmed_melody) < 2 and eligible:
        lead = eligible[0]
        kinds = {f['kind'] for f in lead['evidence_families']}
        anchored = 'confirmed_melody_anchor' in kinds
        runner = eligible[1]['score'] if len(eligible) > 1 else -1
        # Two independent musical evidence families and separation from alternatives
        # are required when there is no user-confirmed role.
        if anchored or (len(kinds) >= 2 and lead['score'] >= 3 and lead['score'] - runner >= 2):
            lead['status'] = 'leading_hypothesis'
            selected.append(lead['strand_id'])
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
    notes = {n['id']: n for n in piece.get('notes', [])}
    melodic = analysis.get('melodic_structure', {})
    strands = {s['id']: s for s in melodic.get('strands', [])}
    phrase_ends = {round(r['end'], 6) for r in melodic.get('structure', {}).get('phrase_candidates', [])}
    sync = {r['note_id']: r for r in melodic.get('syncopation', {}).get('checks', [])}
    all_notes = list(piece.get('notes', []))
    clock = TimeGrid(piece['time_grid']) if piece.get('time_grid') else None
    rows = []
    lines = []
    confirmed = [notes[k] for k in roles.get('confirmed_melody_note_ids', []) if k in notes]
    if len(confirmed) >= 2:
        lines.append(('confirmed-melody', sorted(confirmed, key=lambda n: (n['start'], n['id']))))
    for strand_id in roles.get('selected_strand_ids', []):
        strand = strands.get(strand_id)
        if not strand:
            continue
        sequence = [notes[k] for k in strand['note_ids'] if k in notes]
        sequence.sort(key=lambda n: (n['start'], n['id']))
        lines.append((strand_id, sequence))
    for strand_id, sequence in lines:
        use_grid = clock is not None and all(n['start'] >= clock.grid['origin_seconds'] for n in sequence)
        coordinate = (lambda n: clock.seconds_to_beat(n['start'])) if use_grid else (lambda n: n['start'])
        iois = [coordinate(b) - coordinate(a) for a, b in zip(sequence, sequence[1:])]
        for index, (a, b) in enumerate(zip(sequence, sequence[1:])):
            neighbors = iois[max(0, index-2):index] + iois[index+1:index+3]
            reference = median(neighbors) if len(neighbors) >= 2 else None
            ratio = iois[index] / reference if reference else None
            gap = b['start'] - a['end']
            interval = b['pitch'] - a['pitch']
            interpretations = []
            if ratio is not None and ratio >= 1.8:
                interpretations.append(dict(kind='possible_hesitation', support=['locally_longer_onset_spacing']))
                if not piece.get('time_grid'):
                    interpretations.append(dict(kind='possible_rubato_or_tempo_flex',
                                                support=['no_confirmed_grid']))
            if round(a['end'], 6) in phrase_ends or gap > 0 and round(b['start'], 6) in phrase_ends:
                interpretations.append(dict(kind='intentional_phrase_breath', support=['tentative_phrase_boundary']))
            check = sync.get(a['id']) or sync.get(b['id'])
            if check and check.get('reason') == 'weak_onset_crosses_pulse':
                interpretations.append(dict(kind='meter_supported_syncopation', support=[check['note_id']]))
            if abs(interval) in (1, 2) and index + 2 < len(sequence):
                c = sequence[index+2]
                if (b['pitch']-a['pitch']) * (c['pitch']-b['pitch']) < 0:
                    interpretations.append(dict(kind='passing_or_neighbor_ornament', support=[a['id'], b['id'], c['id']]))
            if abs(interval) == 1:
                interpretations.append(dict(kind='chromatic_tension_appoggiatura_or_ornament',
                                            support=['semitone_is_not_error']))
            if abs(interval) >= 7:
                interpretations.append(dict(kind='expressive_leap_or_register_change', support=['leap_is_not_error']))
            if interpretations:
                own = {n['id'] for n in sequence}
                overlaps = []
                for other in all_notes:
                    if other['id'] in own or other['start'] >= b['end'] or other['end'] <= a['start']:
                        continue
                    overlaps.append(dict(note_id=other['id'], start=other['start'], end=other['end'],
                                         attack_offset_seconds=other['start']-a['start'],
                                         interval_to_arrival_semitones=other['pitch']-b['pitch']))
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
