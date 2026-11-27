"""Optional pulse hierarchy hypotheses, separate from performed MIDI and meter.

Dense points are observations/suggestions, not a trusted subdivision clock.
The two parity views are deliberately hypotheses. Sparse numbered anchors can
constrain other local ratios and off-grid positions without changing notes.
"""
import copy
import math
import statistics
from bisect import bisect_right

from . import beat_review as br

METHOD = 'main-pulse-hypotheses-1'


def interval_evidence(dense):
    # Read rows from dense['beats'].
    rows = dense['beats']
    # Collect the selected entries as dt.
    dt = [b['seconds']-a['seconds'] for a, b in zip(rows, rows[1:])]
    evidence = []
    # Process i, duration from enumerate(dt).
    for i, duration in enumerate(dt):
        # Combine the values for neighbours.
        neighbours = dt[max(0, i-4):i]+dt[i+1:i+5]
        # Choose period based on neighbours.
        period = statistics.median(neighbours) if neighbours else duration
        # Divide to calculate ratio.
        ratio = duration/period
        # break_before in older files also marks conservative inferred points.
        # Timing regularity does NOT confirm that these are musical beats.
        reasons = []
        # Handle the case where duration > 1.5.
        if duration > 1.5:
            # Collect 'long_gap_or_free_pause' in reasons.
            reasons.append('long_gap_or_free_pause')
        # Handle the case where ratio > 1.55.
        if ratio > 1.55:
            # Collect this entry in reasons.
            reasons.append('missing_subdivision_or_slowing_or_pause')
        # Handle the case where ratio < 0.6.
        if ratio < .60:
            # Collect 'extra_attack_or_acceleration' in reasons.
            reasons.append('extra_attack_or_acceleration')
        # Collect this entry in evidence.
        evidence.append(dict(left_id=rows[i]['id'], right_id=rows[i+1]['id'],
            source_seconds=[rows[i]['seconds'], rows[i+1]['seconds']],
            duration=duration, neighbouring_median=period, relative_interval=ratio,
            status='unknown' if reasons else 'candidate', reasons=reasons,
            inherited_break=rows[i+1]['break_before']))
    return evidence


def note_evidence(notes, dense):
    """Transparent weak register/duration proxy, never labels a confirmed voice."""
    start, end = dense['selection_seconds']
    # Collect the selected entries as notes.
    notes = [n for n in notes if n['start_seconds'] < end and n['end_seconds'] > start]
    # Exit early when no notes.
    if not notes:
        return dict(method='register-duration-proxy-1', status='unknown', notes=[])
    # Order the entries for pitches.
    pitches = sorted(n['pitch'] for n in notes)
    threshold = pitches[int(.65*(len(pitches)-1))]
    # Collect the selected entries as durations.
    durations = [n['end_seconds']-n['start_seconds'] for n in notes]
    # Use median on statistics to compute duration threshold.
    duration_threshold = statistics.median(durations)
    records = []
    # Process n from notes.
    for n in notes:
        # Subtract to find duration.
        duration = n['end_seconds']-n['start_seconds']
        high_long = n['pitch'] >= threshold and duration >= duration_threshold
        lower_short = n['pitch'] < threshold and duration < duration_threshold
        # Collect this entry in records.
        records.append(dict(note_id=n['id'], seconds=n['start_seconds'], end_seconds=n['end_seconds'],
            pitch=n['pitch'], duration=duration,
            possible_role='upper_sustained' if high_long else 'lower_short' if lower_short else 'unassigned'))
    return dict(method='register-duration-proxy-1', status='unconfirmed', pitch_threshold=threshold,
        duration_threshold=duration_threshold, notes=records,
        limitation='Register and MIDI duration are weak proxies, not hands/voices. Pedal, overlap, '
                   'arpeggio tops and syncopation can contradict them. No note is forced to be one beat.')


def phase_candidate(dense, phase, notes=None, feedback=None):
    # Validate on br.
    br.validate(dense)
    # Reject this input when phase not in (0, 1).
    if phase not in (0, 1):
        raise ValueError('Phase must be 0 or 1')
    # Reject this input when dense.get('pulse_layers').
    if dense.get('pulse_layers'):
        raise ValueError('Use the preserved dense snapshot, not a thinned candidate')
    # Use interval evidence to compute intervals.
    intervals = interval_evidence(dense)
    # Index the selected entries as result.
    result = {k: copy.deepcopy(dense[k]) for k in
              ('schema', 'source_spec', 'source', 'selection_seconds', 'coordinate')}
    # Use note evidence to compute roles.
    roles = note_evidence(notes or [], dense)
    # Merge these entries into result.
    result.update(status='candidate', beats=[], inference=dict(method=METHOD, status='candidate',
        confidence='low_uncalibrated', confidence_calibrated=False,
        onset_seconds=copy.deepcopy(dense['inference']['onset_seconds']),
        meter_status='unknown', downbeat_status='unknown'))
    # Snapshot result['pulse_layers'] as a dict.
    result['pulse_layers'] = dict(schema=METHOD, role='main_pulse_candidate', dense_role='possible_subdivision',
        dense_document=copy.deepcopy(dense), dense_document_sha256=br.digest(br.canonical(dense)),
        phase=phase, stride_hypothesis=2, ratio_confirmed=False, interval_evidence=intervals,
        note_evidence=roles, feedback=copy.deepcopy(feedback or {}), anchors=[],
        limitation='Every-other-index audition only. Missing/extra observations can flip parity downstream. '
                   'No global BPM, quarter-note unit, meter or bar inference. No extrapolation.')
    # Use next to compute first issue.
    first_issue = next((i for i, item in enumerate(intervals) if item['status']=='unknown'), None)
    # Process index from range(phase, len(dense['beats']), 2).
    for index in range(phase, len(dense['beats']), 2):
        # Read original from dense['beats'][index].
        original = dense['beats'][index]
        span = intervals[max(0, index-2):index]
        uncertain = first_issue is not None and index > first_issue
        support = {}
        # Process role from ('upper_sustained', 'lower_short').
        for role in ('upper_sustained', 'lower_short'):
            # Collect the selected entries as near.
            near = [abs(n['seconds']-original['seconds']) for n in roles['notes'] if n['possible_role']==role]
            # Choose support[role + '_nearest_onset_seconds'] based on near.
            support[role+'_nearest_onset_seconds'] = min(near) if near else None
        # Collect this entry in result['beats'].
        result['beats'].append(dict(id='main-%d-%s' % (phase, original['id']), seconds=original['seconds'],
            downbeat=None, meter=None, pulse_unit='unknown', break_before=index<2 or any(
                e['status']=='unknown' for e in span), origin='main_phase_hypothesis',
            main_basis=dict(dense_id=original['id'], dense_index=index, dense_origin=original['origin'],
                status='unknown' if uncertain else 'low_candidate',
                reason='Parity after irregular interval unresolved' if uncertain else 'Every other dense point; ratio/phase unconfirmed',
                note_support=support, dense_listening_support_is_not_main_confirmation=True)))
    # Handle the case where not result['beats'].
    if not result['beats']:
        result['inference']['status']='unknown'
    return br.validate(result)


# Parse anchors.
def parse_anchors(text, selection):
    """UI format: player seconds:local beat ordinal, separated by semicolons."""
    anchors = []
    for token in text.replace('；', ';').split(';'):
        # Handle the case where token.strip().
        if token.strip():
            # Use split to compute t, ordinal.
            t, ordinal = token.replace('：', ':').split(':')
            # Collect this entry in anchors.
            anchors.append(dict(seconds=selection[0]+float(t), ordinal=int(ordinal),
                                origin='manual_numbered_anchor'))
    return anchors


def _interp(x, xs, ys):
    # Take the largest value for i.
    i = max(0, min(len(xs)-2, bisect_right(xs, x)-1))
    return ys[i]+(x-xs[i])/(xs[i+1]-xs[i])*(ys[i+1]-ys[i])


def constrain_with_anchors(document, anchors, continuous=False):
    """Replace only the anchor-bounded span; keep uncertain outside proposals.

    Numbered anchors specify the user's count, not a guessed count from time.
    Map main ordinal through the dense-index clock, retaining local rubato.
    Across anomalous timing, explicit continuity allows a *local* seconds
    interpolation, marked unknown; long/free gaps still never filled.
    """
    # Use deepcopy on copy to compute result.
    result = copy.deepcopy(document)
    dense = result['pulse_layers']['dense_document']
    # Collect the selected entries as times.
    times = [r['seconds'] for r in dense['beats']]
    # Use deepcopy on copy to compute anchors.
    anchors = copy.deepcopy(anchors)
    # Reject this input when len(times) < 2 or len(anchors) < 2.
    if len(times)<2 or len(anchors)<2:
        raise ValueError('至少需要两个按时间排序的主拍锚点，并填写相对拍序')
    # Process i, a from enumerate(anchors).
    for i, a in enumerate(anchors):
        if (type(a.get('seconds')) not in (int, float) or not math.isfinite(a['seconds']) or
            not times[0] <= a['seconds'] <= times[-1] or type(a.get('ordinal')) is not int):
            raise ValueError('锚点须在细分证据范围内，拍序须为整数')
        if i and (a['seconds']<=anchors[i-1]['seconds'] or a['ordinal']<=anchors[i-1]['ordinal']):
            raise ValueError('锚点时间和拍序必须严格递增')
    generated, spans = [], []
    # Use interval evidence to compute intervals.
    intervals = interval_evidence(dense)
    # Process left, right from zip(anchors, anchors[1:]).
    for left, right in zip(anchors, anchors[1:]):
        # Subtract to find count.
        count = right['ordinal']-left['ordinal']
        # Reject this input when count > 64.
        if count>64:
            raise ValueError('单段最多64个主拍间隔；请缩小范围')
        # Collect the selected entries as evidence.
        evidence = [e for e in intervals if e['source_seconds'][0]<right['seconds'] and
                    e['source_seconds'][1]>left['seconds']]
        # Test for at least one match for unknown.
        unknown = any(e['status']=='unknown' for e in evidence)
        # Test for at least one match for long gap.
        long_gap = any('long_gap_or_free_pause' in e['reasons'] for e in evidence)
        fill = not long_gap and (not unknown or continuous)
        # Use interp to compute li.
        li = _interp(left['seconds'], times, list(range(len(times))))
        # Use interp to compute ri.
        ri = _interp(right['seconds'], times, list(range(len(times))))
        # Snapshot span as a dict.
        span = dict(source_seconds=[left['seconds'], right['seconds']], main_intervals=count,
            dense_intervals_per_main=(ri-li)/count, explicit_continuity=bool(continuous),
            status='candidate' if fill and not unknown else 'unknown',
            method='seconds_interpolation_user_continuity' if unknown else 'dense_clock_interpolation',
            filled=fill, reason='Long/free gap or insufficient timing remains unknown' if not fill else
            'Count supplied by user; interior locations remain candidates, not measured beat truth')
        # Collect span in spans.
        spans.append(span)
        # Process k from range(count).
        for k in range(count):
            # Skip this entry when k and (not fill).
            if k and not fill:
                continue
            # Choose t based on unknown.
            t = (left['seconds']+(right['seconds']-left['seconds'])*k/count if unknown else
                 _interp(li+(ri-li)*k/count, list(range(len(times))), times))
            # Handle the case where k == 0.
            if k==0:
                t=left['seconds']
            # Collect this entry in generated.
            generated.append(_anchor_row(t, left['ordinal']+k, k==0, span))
    # Collect this entry in generated.
    generated.append(_anchor_row(anchors[-1]['seconds'], anchors[-1]['ordinal'], True, spans[-1]))
    lo, hi = anchors[0]['seconds'], anchors[-1]['seconds']
    # Collect the selected entries as outside.
    outside = [r for r in result['beats'] if not lo <= r['seconds'] <= hi]
    # Process r from outside.
    for r in outside:
        # Handle the case where r['seconds'] > hi.
        if r['seconds']>hi:
            r['break_before']=True
            # Merge these entries into r.setdefault('main_basis', {}).
            r.setdefault('main_basis', {}).update(status='unknown', reason='Outside anchor span; phase not propagated')
    # Order the entries for result['beats'].
    result['beats']=sorted(outside+generated, key=lambda r:r['seconds'])
    result['status']='candidate'
    # Merge these entries into result['pulse_layers'].
    result['pulse_layers'].update(anchors=anchors, anchor_spans=spans, anchor_scope=[lo,hi])
    result['pulse_layers']['anchor_result_sha256']=br.digest(br.canonical(result['beats']))
    return br.validate(result)


def _anchor_row(seconds, ordinal, manual, span):
    return dict(id='anchor-'+br.digest(br.canonical([seconds,ordinal]))[:16], seconds=seconds,
        downbeat=None, meter=None, pulse_unit='unknown', break_before=manual or span['status']=='unknown',
        origin='manual_main_anchor' if manual else 'anchor_interpolation_hypothesis',
        main_basis=dict(ordinal=ordinal, status='manual_anchor' if manual else span['status'],
                        reason=span['reason'], span=copy.deepcopy(span)))


# Validate layers.
def validate_layers(document):
    layers=document['pulse_layers']
    if layers.get('schema')!=METHOD or layers.get('role')!='main_pulse_candidate':
        raise ValueError('Invalid pulse layers')
    dense=layers['dense_document']
    # Reject this input when dense.get('pulse_layers').
    if dense.get('pulse_layers'):
        raise ValueError('Nested pulse layers are not supported')
    # Validate on br.
    br.validate(dense)
    if (br.digest(br.canonical(dense))!=layers['dense_document_sha256'] or
        any(document[k]!=dense[k] for k in ('source', 'source_spec', 'selection_seconds', 'coordinate'))):
        raise ValueError('Dense snapshot/source binding changed')


def reconnect_after_gap(document, left_id, right_id, feedback, *, preserve_existing_feedback=False):
    """One local parity-reconnection hypothesis, stopping at the next ambiguity.

    Requires an existing main pulse at the left anchor and explicit feedback
    that the pulse continues. No dense point is inserted/moved. One unrepresented
    dense cycle is a hypothesis, not an observation or a globally fixed ratio.
    """
    # Validate on br.
    br.validate(document)
    if feedback.get('pulse_continues') is not True or not feedback.get('quote'):
        raise ValueError('Explicit local pulse-continuity feedback required')
    dense=document['pulse_layers']['dense_document']
    rows=dense['beats'];lookup={r['id']:i for i,r in enumerate(rows)}
    # Assemble the tuple for li, ri.
    li,ri=lookup[left_id],lookup[right_id]
    # Reject this input when ri != li + 1.
    if ri!=li+1:
        raise ValueError('Choose adjacent frozen dense anchors')
    # Use interval evidence to compute evidence.
    evidence=interval_evidence(dense)
    target=evidence[li]
    if (target['status']!='unknown' or 'long_gap_or_free_pause' in target['reasons'] or
            not 1.55 < target['relative_interval'] < 2.45):
        raise ValueError('Not a short gap plausibly spanning two dense intervals')
    left,right=rows[li]['seconds'],rows[ri]['seconds']
    # Use next to compute previous.
    previous=next((r for r in document['beats'] if r.get('main_basis',{}).get('dense_id')==left_id),None)
    if previous is None or previous['seconds']!=left or any(left<r['seconds']<=right for r in document['beats']):
        raise ValueError('Main phase/anchor changed; diagnose the edited version first')
    # Use next to compute following.
    following=next((r for r in document['beats'] if r['seconds']>left),None)
    if ri+1>=len(rows) or following is None or following['seconds']!=rows[ri+1]['seconds']:
        raise ValueError('Expected the original every-other-point continuation')
    # Use next to compute next issue.
    next_issue=next((i for i in range(ri,len(evidence)) if evidence[i]['status']=='unknown'),len(rows)-1)
    # Keep the entire change bounded, even if no subsequent anomaly is seen.
    cap=next((i-1 for i in range(ri,len(rows)) if rows[i]['seconds']-left>6),len(rows)-1)
    # Take the smallest value for last index.
    last_index=min(next_issue,cap)
    # Snapshot indices as a list.
    indices=list(range(ri,last_index+1,2))
    # Reject this input when no indices.
    if not indices:
        raise ValueError('Insufficient local continuation evidence')
    # Read end from rows[indices[-1]]['seconds'].
    end=rows[indices[-1]]['seconds']
    # Use deepcopy on copy to compute value.
    value=copy.deepcopy(document)
    # Pop on value.
    value.pop('revision',None);value.pop('parent_revision',None)
    # Merge these entries into value.
    value.update(status='candidate',derived_from=dict(document_sha256=br.digest(br.canonical(document)),
        revision=document.get('revision'),method='local-main-phase-reconnection-1'))
    # Collect the selected entries as kept prefix.
    kept_prefix=[copy.deepcopy(r) for r in document['beats'] if r['seconds']<=left]
    # Collect the selected entries as suffix.
    suffix=[copy.deepcopy(r) for r in document['beats'] if r['seconds']>end]
    # Collect the selected entries as removed.
    removed=[r for r in document['beats'] if left<r['seconds']<=end]
    additions=[]
    # Process index from indices.
    for index in indices:
        r=rows[index]
        # Collect this entry in additions.
        additions.append(dict(id='rejoin-'+r['id'],seconds=r['seconds'],downbeat=None,meter=None,
            pulse_unit='unknown',break_before=index==ri,origin='local_phase_reconnection_candidate',
            main_basis=dict(dense_id=r['id'],dense_index=index,dense_origin=r['origin'],status='low_candidate',
                reason='Local phase reconnects after a hypothesized unrepresented subdivision; user listening required',
                dense_listening_support_is_not_main_confirmation=True)))
    # Combine the values for value['beats'].
    value['beats']=kept_prefix+additions+suffix
    # Handle the case where no preserve existing feedback.
    if not preserve_existing_feedback:
        # Snapshot value['segment_review'] as a dict.
        value['segment_review']=dict(status='heard_matches_approximately',quote=feedback['quote'],
            source_seconds=[document['selection_seconds'][0],left],
            scope='User reports first approximately 9 seconds match; not a precise per-beat timing certification',
            point_sha256={r['id']:br.digest(br.canonical(r)) for r in kept_prefix})
    # A later continuity statement must not silently enlarge an earlier
    # approximate listening endorsement, or erase the first repair's basis.
    if document['pulse_layers'].get('reconnection'):
        # Append.
        value['pulse_layers'].setdefault('reconnection_history',[]).append(
            copy.deepcopy(document['pulse_layers']['reconnection']))
    # Merge these entries into value['pulse_layers'].
    value['pulse_layers'].update(phase=None,stride_hypothesis=None,
        original_phase=document['pulse_layers'].get('phase') if document['pulse_layers'].get('phase') is not None
            else document['pulse_layers'].get('original_phase'),
        reconnection=dict(method='local-main-phase-reconnection-1',feedback=copy.deepcopy(feedback),
            anchor_ids=[left_id,right_id],gap_evidence=copy.deepcopy(target),
            missing_dense_cycles_hypothesis=1,virtual_dense_points_written=0,
            protected_through_seconds=left,repair_through_seconds=end,
            next_unknown_interval=copy.deepcopy(evidence[next_issue]) if next_issue<len(evidence) else None,
            removed_main_points=copy.deepcopy(removed),new_main_points=copy.deepcopy(additions),
            preserved_prefix_count=len(kept_prefix),preserved_suffix_count=len(suffix),
            ratio_scope='Local every-other observation audition only; no global 2:1 or fixed tempo',
            unchanged_tail_status='unknown; original points retained, not repaired or confirmed'))
    return br.validate(value)


def segment_supported(document,row):
    """Approximate segment feedback stays attached only to unchanged rows."""
    # Look up 'segment_review' on document for review.
    review=document.get('segment_review',{})
    return (review.get('status')=='heard_matches_approximately' and
            review.get('point_sha256',{}).get(row['id'])==br.digest(br.canonical(row)))
