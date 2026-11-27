"""Conditional gap continuation from two-sided local timing; never edits anchors.

No observation can distinguish every rest from a metrically identical fermata.
These are deletable low-confidence suggestions, not a beat-tracking truth set.
"""
import copy
import math
import statistics

from . import beat_review as br

METHOD = 'two-sided-linear-period-gap-1'
# Snapshot policy as a dict.
POLICY = dict(context_seconds=2.4, minimum_intervals_per_side=3, maximum_intervals_per_side=4,
              maximum_context_relative_residual=.22, maximum_gap_seconds=2.0,
              maximum_cycles=3, maximum_phase_error=.18,
              maximum_relative_period_change=.35, onset_conflict_seconds=.04)


def inferred(row):
    return row.get('basis_origin', row.get('origin')) == 'inferred_gap'


def heard_suitable(document, row):
    """A local listening verdict applies only to the exact reviewed point."""
    # Use get to compute review.
    review = document.get('point_reviews', {}).get(row['id'])
    return bool(review and review.get('verdict') == 'heard_suitable' and
                review.get('point_sha256') == br.digest(br.canonical(row)))


def rest_continuation_options(document, gap_id, rest_statement, accepted_ids, feedback):
    """Explicitly scoped alternatives after a user identifies a normal rest.

    This does not relax the automatic gap policy. A smooth frequency excursion
    integrates to each adjacent plausible integer count; observed endpoints
    and endpoint rates stay fixed. All added positions remain hypotheses.
    """
    # Validate on br.
    br.validate(document)
    if rest_statement.get('status') != 'user_declared_normal_rest' or not rest_statement.get('quote'):
        raise ValueError('Explicit normal-rest statement required')
    # Use next to compute assessment.
    assessment = next(e for e in document['gap_suggestions']['assessments'] if e['gap_id'] == gap_id)
    # Reject this input when rest_statement.get('anchor_ids') != assessment['anchor_ids'].
    if rest_statement.get('anchor_ids') != assessment['anchor_ids']:
        raise ValueError('Rest statement must identify these exact anchors')
    # Index the selected entries as rows.
    rows = {r['id']: r for r in document['beats']}
    left, right = assessment['anchor_seconds']
    if [rows[i]['seconds'] for i in assessment['anchor_ids']] != [left, right]:
        raise ValueError('Anchor positions changed; recompute context')
    # Reject this input when any((left < r['seconds'] < right for r in document['beats'])).
    if any(left < r['seconds'] < right for r in document['beats']):
        raise ValueError('Gap already contains edited or inferred points')
    # Process evidence from assessment['supporting_intervals'].
    for evidence in assessment['supporting_intervals']:
        # Collect the selected entries as a, b.
        a, b = [rows[i]['seconds'] for i in evidence['ids']]
        if abs((b-a)-evidence['seconds']) > 1e-9 or abs((a+b)/2-evidence['midpoint']) > 1e-9:
            raise ValueError('Supporting points changed; recompute context')
    if not accepted_ids or len(set(accepted_ids)) != len(accepted_ids) or not feedback.strip():
        raise ValueError('Explicit point IDs and feedback required')
    # Use deepcopy on copy to compute baseline.
    baseline = copy.deepcopy(document)
    baseline['status'] = 'candidate'
    # Pop on baseline.
    baseline.pop('revision', None)
    # Pop on baseline.
    baseline.pop('parent_revision', None)
    # Snapshot baseline['derived_from'] as a dict.
    baseline['derived_from'] = dict(document_sha256=br.digest(br.canonical(document)),
                                   revision=document.get('revision'), original_points_unchanged=True)
    # Update.
    baseline.setdefault('point_reviews', {}).update({i: dict(verdict='heard_suitable',
        point_sha256=br.digest(br.canonical(rows[i])), seconds=rows[i]['seconds'], user_quote=feedback,
        scope='Only this exact point; not whole-grid, meter or downbeat confirmation') for i in accepted_ids})
    # Use deepcopy on copy to compute baseline['rest_statement'].
    baseline['rest_statement'] = copy.deepcopy(rest_statement)
    pl, pr = assessment['left_period_seconds'], assessment['right_period_seconds']
    # Subtract to find duration.
    duration = right-left
    # Reject this input when not 0 < duration <= 2 or min(pl, pr) <= 0.
    if not 0 < duration <= 2 or min(pl, pr) <= 0:
        raise ValueError('Insufficient short-gap timing evidence')
    fl, fr = 1/pl, 1/pr
    # Divide to calculate unadjusted phase.
    unadjusted_phase = duration*(fl+fr)/2
    # Order the entries for counts.
    counts = sorted(set((math.floor(unadjusted_phase), math.ceil(unadjusted_phase))),
                    key=lambda n: (abs(n-unadjusted_phase), n))
    options = []
    # Process cycles from counts.
    for cycles in counts:
        # Skip this entry when not 2 <= cycles <= 5.
        if not 2 <= cycles <= 5:
            continue
        # f(u) = linear endpoint frequency + A*sin(pi*u). Integral is analytic.
        amplitude = (cycles/duration-(fl+fr)/2)*math.pi/2
        def frequency(u):
            return fl+(fr-fl)*u+amplitude*math.sin(math.pi*u)
        def phase(u):
            return duration*(fl*u+(fr-fl)*u*u/2+amplitude*(1-math.cos(math.pi*u))/math.pi)
        # Collect the selected entries as rates.
        rates = [frequency(i/1000) for i in range(1001)]
        if min(rates) <= 0 or max(abs(frequency(i/1000)/(fl+(fr-fl)*i/1000)-1) for i in range(1001)) > .35:
            continue
        positions = []
        # Process index from range(1, cycles).
        for index in range(1, cycles):
            low, high = 0., 1.
            for _ in range(60):
                # Divide to calculate mid.
                mid = (low+high)/2
                # Handle the case where phase(mid) < index.
                if phase(mid) < index: low = mid
                else: high = mid
            # Collect this entry in positions.
            positions.append(left+duration*(low+high)/2)
        # Use deepcopy on copy to compute value.
        value = copy.deepcopy(baseline)
        # Use the remainder for variant.
        variant = 'rest-%d-cycles' % cycles
        # Snapshot metadata as a dict.
        metadata = dict(method='user-rest-smooth-frequency-1', variant=variant,
            gap_id=gap_id, anchor_ids=assessment['anchor_ids'], anchor_seconds=[left, right],
            prior_automatic_assessment=copy.deepcopy(assessment),
            cycles=cycles, added_count=len(positions), unadjusted_cycles=unadjusted_phase,
            left_period_seconds=pl, right_period_seconds=pr,
            period_range_seconds=[1/max(rates), 1/min(rates)], frequency_bump=amplitude,
            equation='u=(t-left)/duration; f(u)=fL+(fR-fL)*u+A*sin(pi*u); integral(f dt)=cycles',
            proposed_seconds=positions, uncertainty='User identified continuing rhythm, but exact pulse count/phase is unconfirmed. '
                'Endpoint phase constraint and interior tempo excursion are listening hypotheses, not measured rest timing.',
            automatic_policy_changed=False)
        # Process index, seconds from enumerate(positions, 1).
        for index, seconds in enumerate(positions, 1):
            # Combine the values for ident.
            ident = 'rest-'+br.digest(br.canonical([gap_id, variant, seconds]))[:16]
            # Collect this entry in value['beats'].
            value['beats'].append(dict(id=ident, seconds=seconds, break_before=True, downbeat=None, meter=None,
                pulse_unit='unknown', origin='inferred_gap', basis_origin='inferred_gap',
                inference_basis=dict(method=metadata['method'], variant=variant, gap_id=gap_id,
                    anchor_ids=assessment['anchor_ids'], suggested_seconds=seconds, ordinal=index, cycles=cycles,
                    confidence='low_uncalibrated', left_period_seconds=pl, right_period_seconds=pr,
                    uncertainty=metadata['uncertainty'])))
        # Sort on value['beats'].
        value['beats'].sort(key=lambda r: r['seconds'])
        value['rest_continuation'] = metadata
        # Collect br.validate(value) in options.
        options.append(br.validate(value))
    # Reject this input when no options.
    if not options:
        raise ValueError('No bounded continuation option; leave unknown')
    return br.validate(baseline), options


def suggest_gaps(document):
    """Return a new draft plus assessments; use only original, unbroken intervals.

    Robust side medians estimate a linear period-in-time trend. Integrating
    its reciprocal gives pulse phase. Only a short, near-integer gap is eligible;
    phase is normalized to the observed endpoints, preserving both anchors.
    No propagation from proposed points, no extrapolation at selection edges.
    """
    # Validate on br.
    br.validate(document)
    # Reject this input when any((inferred(r) for r in document['beats'])).
    if any(inferred(r) for r in document['beats']):
        raise ValueError('Start from original anchors, not already inferred gap points')
    rows = document['beats']
    # Collect the selected entries as times.
    times = [r['seconds'] for r in rows]
    # Collect the selected entries as intervals.
    intervals = [b-a for a, b in zip(times, times[1:])]
    # Collect the selected entries as mids.
    mids = [(a+b)/2 for a, b in zip(times, times[1:])]
    assessments, added = [], []
    # Process i, gap from enumerate(intervals).
    for i, gap in enumerate(intervals):
        left, right = times[i], times[i+1]
        before = [j for j in range(i) if not rows[j+1]['break_before'] and left-mids[j] <= POLICY['context_seconds']][-POLICY['maximum_intervals_per_side']:]
        after = [j for j in range(i+1, len(intervals)) if not rows[j+1]['break_before'] and mids[j]-right <= POLICY['context_seconds']][:POLICY['maximum_intervals_per_side']]
        # Combine the values for support.
        support = before+after
        # Choose typical based on support.
        typical = statistics.median([intervals[j] for j in support]) if support else None
        if not rows[i+1]['break_before'] and (typical is None or gap < 1.5*typical):
            continue
        # Snapshot evidence as a dict.
        evidence = dict(gap_id='gap-'+rows[i]['id']+'-'+rows[i+1]['id'],
            anchor_ids=[rows[i]['id'], rows[i+1]['id']], anchor_seconds=[left, right],
            gap_seconds=gap, status='unknown', reason=None, proposed_seconds=[],
            confidence='low_uncalibrated', anchor_status=document['status'],
            supporting_intervals=[dict(ids=[rows[j]['id'], rows[j+1]['id']], seconds=intervals[j], midpoint=mids[j]) for j in support],
            uncertainty='Conditional on these anchors representing one pulse level and pulse continuing through the gap. '
                        'Rest, extension and a metrically identical stop cannot always be distinguished. No meter/downbeat inferred.')
        # Collect evidence in assessments.
        assessments.append(evidence)
        # Handle the case where gap > POLICY['maximum_gap_seconds'].
        if gap > POLICY['maximum_gap_seconds']:
            evidence['reason'] = 'long_gap_keep_unknown'
            continue
        if min(len(before), len(after)) < POLICY['minimum_intervals_per_side']:
            evidence['reason'] = 'insufficient_two_sided_context'
            continue
        # Collect the selected entries as p0, p1.
        p0, p1 = [statistics.median([intervals[j] for j in side]) for side in (before, after)]
        # Collect the selected entries as t0, t1.
        t0, t1 = [statistics.median([mids[j] for j in side]) for side in (before, after)]
        # Divide to calculate slope.
        slope = (p1-p0)/(t1-t0)
        pl, pr = p0+slope*(left-t0), p0+slope*(right-t0)
        # Take the largest value for residual.
        residual = max(abs(intervals[j]-(p0+slope*(mids[j]-t0)))/intervals[j] for j in support)
        # Merge these entries into evidence.
        evidence.update(left_period_seconds=pl, right_period_seconds=pr, period_slope=slope,
                        context_max_relative_residual=residual)
        if min(pl, pr) <= 0 or abs(pr-pl)/min(pl, pr) > POLICY['maximum_relative_period_change']:
            evidence['reason'] = 'abrupt_or_unrepresentable_tempo_change'
            continue
        # Handle the case where residual > POLICY['maximum_context_relative_residual'].
        if residual > POLICY['maximum_context_relative_residual']:
            evidence['reason'] = 'unstable_context'
            continue
        # Choose phase based on abs(slope) > 1e-10.
        phase = math.log(pr/pl)/slope if abs(slope) > 1e-10 else gap/pl
        # Round the computed cycles.
        cycles = round(phase)
        # Merge these entries into evidence.
        evidence.update(predicted_cycles=phase, proposed_cycles=cycles, phase_error=abs(phase-cycles))
        # Handle the case where not 2 <= cycles <= POLICY['maximum_cycles'].
        if not 2 <= cycles <= POLICY['maximum_cycles']:
            evidence['reason'] = 'not_a_short_missing_pulse_gap'
            continue
        # Handle the case where abs(phase - cycles) > POLICY['maximum_phase_error'].
        if abs(phase-cycles) > POLICY['maximum_phase_error']:
            evidence['reason'] = 'extension_or_ambiguous_phase'
            continue
        # Collect the selected entries as proposals.
        proposals = [left+pl*math.expm1(slope*phase*k/cycles)/slope if abs(slope)>1e-10
                     else left+gap*k/cycles for k in range(1, cycles)]
        # Collect the selected entries as hidden onsets.
        hidden_onsets = [t for t in document['inference']['onset_seconds'] if left+1e-8 < t < right-1e-8]
        evidence['unselected_onsets_inside'] = hidden_onsets
        if any(min(abs(t-p) for p in proposals) > POLICY['onset_conflict_seconds'] for t in hidden_onsets):
            evidence['reason'] = 'unselected_onset_conflicts_with_continuation'
            continue
        # Merge these entries into evidence.
        evidence.update(status='suggested', reason='two_sided_tempo_and_near_integer_phase', proposed_seconds=proposals)
        # Process k, seconds from enumerate(proposals, 1).
        for k, seconds in enumerate(proposals, 1):
            # Combine the values for ident.
            ident = 'fill-'+br.digest(br.canonical([evidence['gap_id'], seconds, METHOD]))[:16]
            # Collect this entry in added.
            added.append(dict(id=ident, seconds=seconds, break_before=True,
                downbeat=None, meter=None, pulse_unit='unknown', origin='inferred_gap', basis_origin='inferred_gap',
                inference_basis=dict(method=METHOD, gap_id=evidence['gap_id'], anchor_ids=evidence['anchor_ids'],
                    suggested_seconds=seconds, ordinal=k, cycles=cycles, confidence='low_uncalibrated',
                    phase_error=evidence['phase_error'], left_period_seconds=pl, right_period_seconds=pr,
                    uncertainty=evidence['uncertainty'])))
    # Use deepcopy on copy to compute value.
    value = copy.deepcopy(document)
    value['status'] = 'candidate'
    # Pop on value.
    value.pop('revision', None)
    # Pop on value.
    value.pop('parent_revision', None)
    # Snapshot value['derived_from'] as a dict.
    value['derived_from'] = dict(document_sha256=br.digest(br.canonical(document)), revision=document.get('revision'),
                                 method=METHOD, original_points_unchanged=True)
    # Snapshot value['gap_suggestions'] as a dict.
    value['gap_suggestions'] = dict(method=METHOD, policy=copy.deepcopy(POLICY), assessments=assessments,
                                   source_anchor_ids=[r['id'] for r in rows], added_ids=[r['id'] for r in added],
                                   boundary_policy='No extrapolation before first or after last observed anchor')
    # Merge these entries into value['beats'].
    value['beats'].extend(added)
    # Sort on value['beats'].
    value['beats'].sort(key=lambda r: r['seconds'])
    return br.validate(value)


def audit_render(samples, original_mix, original_audio, sample_rate, document):
    """Verify delivered PCM against the real renderer, including every beat."""
    import numpy as np
    # Use render clicks on br to compute rebuilt.
    rebuilt = br.render_clicks(samples, sample_rate, document,
                               document['source'].get('audio_mapping', {}).get('start_seconds', 0))
    if original_mix.shape != rebuilt.shape or original_audio.shape != rebuilt.shape:
        raise ValueError('Delivered audio lengths do not match selection')
    # Subtract to find residual.
    residual = original_mix-original_audio
    # Use zeros on np to compute mask.
    mask = np.zeros(len(rebuilt), dtype=bool)
    events = []
    start = document['selection_seconds'][0]
    # Process row from document['beats'].
    for row in document['beats']:
        # Round the computed i.
        i = round((row['seconds']-start)*sample_rate)
        # Take the smallest value for n.
        n = min(int(.035*sample_rate), len(mask)-i)
        mask[i:i+n] = True
        # Collect this entry in events.
        events.append(dict(id=row['id'], source_seconds=row['seconds'], player_seconds=row['seconds']-start,
                           sample_index=i, residual_peak=float(np.max(np.abs(residual[i:i+n])))))
    return dict(render_rebuild_max_abs_error=float(np.max(np.abs(rebuilt-original_mix))),
        events=events, click_count=len(events),
        off_click_window_residual_peak=float(np.max(np.abs(residual[~mask]))) if np.any(~mask) else 0,
        scope='File/render verification only; no observation of browser, sound device or acoustic audibility')
