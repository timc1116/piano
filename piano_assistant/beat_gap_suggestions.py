"""Conditional gap continuation from two-sided local timing; never edits anchors.

No observation can distinguish every rest from a metrically identical fermata.
These are deletable low-confidence suggestions, not a beat-tracking truth set.
"""
import copy
import math
import statistics

from . import beat_review as br

METHOD = 'two-sided-linear-period-gap-1'
POLICY = dict(context_seconds=2.4, minimum_intervals_per_side=3, maximum_intervals_per_side=4,
              maximum_context_relative_residual=.22, maximum_gap_seconds=2.0,
              maximum_cycles=3, maximum_phase_error=.18,
              maximum_relative_period_change=.35, onset_conflict_seconds=.04)


def inferred(row):
    return row.get('basis_origin', row.get('origin')) == 'inferred_gap'


def heard_suitable(document, row):
    """A local listening verdict applies only to the exact reviewed point."""
    review = document.get('point_reviews', {}).get(row['id'])
    return bool(review and review.get('verdict') == 'heard_suitable' and
                review.get('point_sha256') == br.digest(br.canonical(row)))


def rest_continuation_options(document, gap_id, rest_statement, accepted_ids, feedback):
    """Explicitly scoped alternatives after a user identifies a normal rest.

    This does not relax the automatic gap policy. A smooth frequency excursion
    integrates to each adjacent plausible integer count; observed endpoints
    and endpoint rates stay fixed. All added positions remain hypotheses.
    """
    br.validate(document)
    if rest_statement.get('status') != 'user_declared_normal_rest' or not rest_statement.get('quote'):
        raise ValueError('Explicit normal-rest statement required')
    assessment = next(e for e in document['gap_suggestions']['assessments'] if e['gap_id'] == gap_id)
    if rest_statement.get('anchor_ids') != assessment['anchor_ids']:
        raise ValueError('Rest statement must identify these exact anchors')
    rows = {r['id']: r for r in document['beats']}
    left, right = assessment['anchor_seconds']
    if [rows[i]['seconds'] for i in assessment['anchor_ids']] != [left, right]:
        raise ValueError('Anchor positions changed; recompute context')
    if any(left < r['seconds'] < right for r in document['beats']):
        raise ValueError('Gap already contains edited or inferred points')
    for evidence in assessment['supporting_intervals']:
        a, b = [rows[i]['seconds'] for i in evidence['ids']]
        if abs((b-a)-evidence['seconds']) > 1e-9 or abs((a+b)/2-evidence['midpoint']) > 1e-9:
            raise ValueError('Supporting points changed; recompute context')
    if not accepted_ids or len(set(accepted_ids)) != len(accepted_ids) or not feedback.strip():
        raise ValueError('Explicit point IDs and feedback required')
    baseline = copy.deepcopy(document)
    baseline['status'] = 'candidate'
    baseline.pop('revision', None)
    baseline.pop('parent_revision', None)
    baseline['derived_from'] = dict(document_sha256=br.digest(br.canonical(document)),
                                   revision=document.get('revision'), original_points_unchanged=True)
    baseline.setdefault('point_reviews', {}).update({i: dict(verdict='heard_suitable',
        point_sha256=br.digest(br.canonical(rows[i])), seconds=rows[i]['seconds'], user_quote=feedback,
        scope='Only this exact point; not whole-grid, meter or downbeat confirmation') for i in accepted_ids})
    baseline['rest_statement'] = copy.deepcopy(rest_statement)
    pl, pr = assessment['left_period_seconds'], assessment['right_period_seconds']
    duration = right-left
    if not 0 < duration <= 2 or min(pl, pr) <= 0:
        raise ValueError('Insufficient short-gap timing evidence')
    fl, fr = 1/pl, 1/pr
    unadjusted_phase = duration*(fl+fr)/2
    counts = sorted(set((math.floor(unadjusted_phase), math.ceil(unadjusted_phase))),
                    key=lambda n: (abs(n-unadjusted_phase), n))
    options = []
    for cycles in counts:
        if not 2 <= cycles <= 5:
            continue
        # f(u) = linear endpoint frequency + A*sin(pi*u). Integral is analytic.
        amplitude = (cycles/duration-(fl+fr)/2)*math.pi/2
        def frequency(u):
            return fl+(fr-fl)*u+amplitude*math.sin(math.pi*u)
        def phase(u):
            return duration*(fl*u+(fr-fl)*u*u/2+amplitude*(1-math.cos(math.pi*u))/math.pi)
        rates = [frequency(i/1000) for i in range(1001)]
        if min(rates) <= 0 or max(abs(frequency(i/1000)/(fl+(fr-fl)*i/1000)-1) for i in range(1001)) > .35:
            continue
        positions = []
        for index in range(1, cycles):
            low, high = 0., 1.
            for _ in range(60):
                mid = (low+high)/2
                if phase(mid) < index: low = mid
                else: high = mid
            positions.append(left+duration*(low+high)/2)
        value = copy.deepcopy(baseline)
        variant = 'rest-%d-cycles' % cycles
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
        for index, seconds in enumerate(positions, 1):
            ident = 'rest-'+br.digest(br.canonical([gap_id, variant, seconds]))[:16]
            value['beats'].append(dict(id=ident, seconds=seconds, break_before=True, downbeat=None, meter=None,
                pulse_unit='unknown', origin='inferred_gap', basis_origin='inferred_gap',
                inference_basis=dict(method=metadata['method'], variant=variant, gap_id=gap_id,
                    anchor_ids=assessment['anchor_ids'], suggested_seconds=seconds, ordinal=index, cycles=cycles,
                    confidence='low_uncalibrated', left_period_seconds=pl, right_period_seconds=pr,
                    uncertainty=metadata['uncertainty'])))
        value['beats'].sort(key=lambda r: r['seconds'])
        value['rest_continuation'] = metadata
        options.append(br.validate(value))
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
    br.validate(document)
    if any(inferred(r) for r in document['beats']):
        raise ValueError('Start from original anchors, not already inferred gap points')
    rows = document['beats']
    times = [r['seconds'] for r in rows]
    intervals = [b-a for a, b in zip(times, times[1:])]
    mids = [(a+b)/2 for a, b in zip(times, times[1:])]
    assessments, added = [], []
    for i, gap in enumerate(intervals):
        left, right = times[i], times[i+1]
        before = [j for j in range(i) if not rows[j+1]['break_before'] and left-mids[j] <= POLICY['context_seconds']][-POLICY['maximum_intervals_per_side']:]
        after = [j for j in range(i+1, len(intervals)) if not rows[j+1]['break_before'] and mids[j]-right <= POLICY['context_seconds']][:POLICY['maximum_intervals_per_side']]
        support = before+after
        typical = statistics.median([intervals[j] for j in support]) if support else None
        if not rows[i+1]['break_before'] and (typical is None or gap < 1.5*typical):
            continue
        evidence = dict(gap_id='gap-'+rows[i]['id']+'-'+rows[i+1]['id'],
            anchor_ids=[rows[i]['id'], rows[i+1]['id']], anchor_seconds=[left, right],
            gap_seconds=gap, status='unknown', reason=None, proposed_seconds=[],
            confidence='low_uncalibrated', anchor_status=document['status'],
            supporting_intervals=[dict(ids=[rows[j]['id'], rows[j+1]['id']], seconds=intervals[j], midpoint=mids[j]) for j in support],
            uncertainty='Conditional on these anchors representing one pulse level and pulse continuing through the gap. '
                        'Rest, extension and a metrically identical stop cannot always be distinguished. No meter/downbeat inferred.')
        assessments.append(evidence)
        if gap > POLICY['maximum_gap_seconds']:
            evidence['reason'] = 'long_gap_keep_unknown'
            continue
        if min(len(before), len(after)) < POLICY['minimum_intervals_per_side']:
            evidence['reason'] = 'insufficient_two_sided_context'
            continue
        p0, p1 = [statistics.median([intervals[j] for j in side]) for side in (before, after)]
        t0, t1 = [statistics.median([mids[j] for j in side]) for side in (before, after)]
        slope = (p1-p0)/(t1-t0)
        pl, pr = p0+slope*(left-t0), p0+slope*(right-t0)
        residual = max(abs(intervals[j]-(p0+slope*(mids[j]-t0)))/intervals[j] for j in support)
        evidence.update(left_period_seconds=pl, right_period_seconds=pr, period_slope=slope,
                        context_max_relative_residual=residual)
        if min(pl, pr) <= 0 or abs(pr-pl)/min(pl, pr) > POLICY['maximum_relative_period_change']:
            evidence['reason'] = 'abrupt_or_unrepresentable_tempo_change'
            continue
        if residual > POLICY['maximum_context_relative_residual']:
            evidence['reason'] = 'unstable_context'
            continue
        phase = math.log(pr/pl)/slope if abs(slope) > 1e-10 else gap/pl
        cycles = round(phase)
        evidence.update(predicted_cycles=phase, proposed_cycles=cycles, phase_error=abs(phase-cycles))
        if not 2 <= cycles <= POLICY['maximum_cycles']:
            evidence['reason'] = 'not_a_short_missing_pulse_gap'
            continue
        if abs(phase-cycles) > POLICY['maximum_phase_error']:
            evidence['reason'] = 'extension_or_ambiguous_phase'
            continue
        proposals = [left+pl*math.expm1(slope*phase*k/cycles)/slope if abs(slope)>1e-10
                     else left+gap*k/cycles for k in range(1, cycles)]
        hidden_onsets = [t for t in document['inference']['onset_seconds'] if left+1e-8 < t < right-1e-8]
        evidence['unselected_onsets_inside'] = hidden_onsets
        if any(min(abs(t-p) for p in proposals) > POLICY['onset_conflict_seconds'] for t in hidden_onsets):
            evidence['reason'] = 'unselected_onset_conflicts_with_continuation'
            continue
        evidence.update(status='suggested', reason='two_sided_tempo_and_near_integer_phase', proposed_seconds=proposals)
        for k, seconds in enumerate(proposals, 1):
            ident = 'fill-'+br.digest(br.canonical([evidence['gap_id'], seconds, METHOD]))[:16]
            added.append(dict(id=ident, seconds=seconds, break_before=True,
                downbeat=None, meter=None, pulse_unit='unknown', origin='inferred_gap', basis_origin='inferred_gap',
                inference_basis=dict(method=METHOD, gap_id=evidence['gap_id'], anchor_ids=evidence['anchor_ids'],
                    suggested_seconds=seconds, ordinal=k, cycles=cycles, confidence='low_uncalibrated',
                    phase_error=evidence['phase_error'], left_period_seconds=pl, right_period_seconds=pr,
                    uncertainty=evidence['uncertainty'])))
    value = copy.deepcopy(document)
    value['status'] = 'candidate'
    value.pop('revision', None)
    value.pop('parent_revision', None)
    value['derived_from'] = dict(document_sha256=br.digest(br.canonical(document)), revision=document.get('revision'),
                                 method=METHOD, original_points_unchanged=True)
    value['gap_suggestions'] = dict(method=METHOD, policy=copy.deepcopy(POLICY), assessments=assessments,
                                   source_anchor_ids=[r['id'] for r in rows], added_ids=[r['id'] for r in added],
                                   boundary_policy='No extrapolation before first or after last observed anchor')
    value['beats'].extend(added)
    value['beats'].sort(key=lambda r: r['seconds'])
    return br.validate(value)


def audit_render(samples, original_mix, original_audio, sample_rate, document):
    """Verify delivered PCM against the real renderer, including every beat."""
    import numpy as np
    rebuilt = br.render_clicks(samples, sample_rate, document,
                               document['source'].get('audio_mapping', {}).get('start_seconds', 0))
    if original_mix.shape != rebuilt.shape or original_audio.shape != rebuilt.shape:
        raise ValueError('Delivered audio lengths do not match selection')
    residual = original_mix-original_audio
    mask = np.zeros(len(rebuilt), dtype=bool)
    events = []
    start = document['selection_seconds'][0]
    for row in document['beats']:
        i = round((row['seconds']-start)*sample_rate)
        n = min(int(.035*sample_rate), len(mask)-i)
        mask[i:i+n] = True
        events.append(dict(id=row['id'], source_seconds=row['seconds'], player_seconds=row['seconds']-start,
                           sample_index=i, residual_peak=float(np.max(np.abs(residual[i:i+n])))))
    return dict(render_rebuild_max_abs_error=float(np.max(np.abs(rebuilt-original_mix))),
        events=events, click_count=len(events),
        off_click_window_residual_peak=float(np.max(np.abs(residual[~mask]))) if np.any(~mask) else 0,
        scope='File/render verification only; no observation of browser, sound device or acoustic audibility')
