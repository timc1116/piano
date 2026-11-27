"""Offline, optional listening reference beside the unchanged T1 request.

Hashes bind the feedback to an exact candidate snapshot, not to later edits.
No musical confirmation, note transformation, or model invocation occurs here.
"""
import argparse
import copy
import json
import statistics
from contextlib import contextmanager
from pathlib import Path

from . import beat_review as br, symbolic_m1 as m1, symbolic_source as source
from .climax_midi import canonical, digest

REFERENCE = 'piano-rhythm-listening-reference-1'
BUNDLE = 'piano-m1-optional-context-1'
STATUS = 'user_heard_approximately_suitable_candidate'


def audit(document):
    # Validate on br.
    br.validate(document)
    rows = document['beats']; start, end = document['selection_seconds']
    # Collect the selected entries as intervals.
    intervals = [b['seconds']-a['seconds'] for a, b in zip(rows, rows[1:])]
    # Choose median based on intervals.
    median = statistics.median(intervals) if intervals else None
    uncertain = []
    def add(a, b, reason):
        # Handle the case where b > a.
        if b > a:
            # Collect this entry in uncertain.
            uncertain.append(dict(source_seconds=[a,b], player_seconds=[a-start,b-start], reason=reason,
                                  status='unresolved_exact_timing_not_intended_stop'))
    # Handle the case where rows.
    if rows:
        # Add.
        add(start, rows[0]['seconds'], 'selection_start_to_first_candidate_not_extrapolated')
        # Process a, b from zip(rows, rows[1:]).
        for a, b in zip(rows, rows[1:]):
            # Handle the case where b['break_before'].
            if b['break_before']:
                # Add.
                add(a['seconds'], b['seconds'], 'inherited_algorithm_break_not_proof_of_pause')
            # Subtract to find delta.
            delta = b['seconds']-a['seconds']
            # Handle the case where median and (not 0.8 * median <= delta <= 1.25 * median).
            if median and not .8*median <= delta <= 1.25*median:
                # Add.
                add(a['seconds'], b['seconds'], 'interval_outside_0.8_to_1.25_median_display_heuristic')
        # Add.
        add(rows[-1]['seconds'], end, 'last_candidate_to_selection_end_not_extrapolated')
    else:
        # Add.
        add(start,end,'no_candidates')
    return dict(selection_source_seconds=[start,end], candidate_count=len(rows),
                duplicate_times=False, click_windows_overlap=any(x < .035 for x in intervals),
                interval_median_seconds=median, interval_seconds=intervals,
                uncertain_intervals=uncertain,
                coverage='full_selection_document_not_exhaustive_pulse_coverage',
                exact_timing_accuracy=None)


def make_reference(document, feedback, provenance):
    """Caller supplies explicit user feedback; never upgrades beat-review status."""
    # Validate on br.
    br.validate(document)
    # Reject this input when document['status'] != 'candidate'.
    if document['status'] != 'candidate':
        raise ValueError('This adapter records approximate candidate listening only')
    if feedback.get('status') != STATUS or feedback.get('precise_point_confirmation') is not False:
        raise ValueError('Approximate listening feedback required')
    if feedback.get('selection_source_seconds') != document['selection_seconds']:
        raise ValueError('Feedback selection mismatch')
    # Deduplicate entries for ids.
    ids = {r['id'] for r in document['beats']}
    # Read segments from feedback['segments'].
    segments = feedback['segments']
    # Collect the selected entries as covered.
    covered = [i for s in segments for i in s['point_ids']]
    # Reject this input when set(covered) != ids or len(covered) != len(ids).
    if set(covered) != ids or len(covered) != len(ids):
        raise ValueError('Feedback segments must cover each snapshot point exactly once')
    # Snapshot value as a dict.
    value = dict(schema=REFERENCE, revision=1, status=STATUS,
                 candidate=copy.deepcopy(document), candidate_sha256=digest(canonical(document)),
                 feedback=copy.deepcopy(feedback), provenance=copy.deepcopy(provenance), audit=audit(document),
                 meter='unknown', downbeat='unknown', notation_durations='unknown',
                 whole_grid_confirmed=False, full_piece_scope=False)
    # Use digest to compute value['reference_id'].
    value['reference_id'] = digest(canonical(value))
    return value


# Validate reference.
def validate_reference(value):
    # Reject this input when value.get('schema') != REFERENCE.
    if value.get('schema') != REFERENCE:
        raise ValueError('Unknown rhythm reference schema')
    # Use make reference to compute expected.
    expected = make_reference(value['candidate'],value['feedback'],value['provenance'])
    # Reject this input when canonical(expected) != canonical(value).
    if canonical(expected) != canonical(value):
        raise ValueError('reference_mismatch: edited snapshot or feedback; create a new reviewed reference')
    return value


def model_context(value, include_subdivisions=False):
    """Pure projection. Freshness is enforced by bundle creation/validation."""
    # Validate reference.
    validate_reference(value)
    d=value['candidate']; start,end=d['selection_seconds']
    # Index the selected entries as segment by id.
    segment_by_id = {i:s['id'] for s in value['feedback']['segments'] for i in s['point_ids']}
    def row(point, main):
        return dict(point=copy.deepcopy(point), source_seconds=point['seconds'],
                    player_seconds=point['seconds']-start, point_sha256=digest(canonical(point)),
                    listening_status=STATUS if main else 'possible_subdivision_reference_not_main_confirmation',
                    feedback_segment=segment_by_id.get(point['id']) if main else None,
                    precise_point_confirmation=False)
    # Look up 'dense_document' on d.get('pulse_layers', {}) for dense.
    dense=d.get('pulse_layers',{}).get('dense_document')
    # Snapshot result as a dict.
    result=dict(schema=REFERENCE, reference_id=value['reference_id'], reference_revision=value['revision'],
        candidate_sha256=value['candidate_sha256'], candidate_revision=d.get('revision'),
        status=STATUS, source_binding=copy.deepcopy(d['source']),
        time_mapping=dict(coordinate='source_midi_seconds', selection_source_seconds=[start,end],
                          full_player_zero_source_seconds=start,
                          audio_mapping=copy.deepcopy(d['source'].get('audio_mapping'))),
        feedback=copy.deepcopy(value['feedback']), provenance=copy.deepcopy(value['provenance']),
        main_points=[row(p,True) for p in d['beats']], audit=copy.deepcopy(value['audit']),
        subdivisions=None, main_to_subdivision_ratio='unknown_may_vary',
        meter='unknown', downbeat='unknown', notation_durations='unknown',
        usage='Optional approximate alignment only. Preserve performance timing and source events. '
              'No quantization, inferred bars, fixed tempo, extrapolation, or exact-point confirmation. '
              'MIDI ticks/tempo/quarter durations are encoding, not confirmed musical meter. '
              'Pulse continuity feedback is specific to this piece. Revalidate against sources before reuse.')
    # Handle the case where include_subdivisions and dense.
    if include_subdivisions and dense:
        # Snapshot result['subdivisions'] as a dict.
        result['subdivisions']=dict(status='candidate', document_sha256=digest(canonical(dense)),
            revision=dense.get('revision'), points=[row(p,False) for p in dense['beats']],
            historical_point_reviews=copy.deepcopy(dense.get('point_reviews')),
            relation_to_main='not_a_fixed_ratio_or_phase')
    return result


@contextmanager
def _checked_inputs(request, reference, editor_state):
    identity=request['source']
    # Keep capture on source scoped to this block.
    with source.capture(identity['kind'],identity['path'],editor_state=editor_state,lock=True) as snap:
        # Check request on m1.
        m1.check_request(request,snap)
        # Handle a missing reference.
        if reference is None:
            yield
        else:
            # Validate reference.
            validate_reference(reference); d=reference['candidate']
            if any(d['source'].get(k)!=snap['identity'].get(k) for k in ('kind','path')):
                raise ValueError('source_mismatch: rhythm reference and T1 source versions differ')
            # The outer capture already holds this project's writer reservation.
            # A second BEGIN IMMEDIATE would contend with our own SQLite lock.
            with br.snapshot(d['source_spec'],editor_state,
                             lock=d['source_spec']['kind']!='project') as (ref_snap,binding):
                # Reject this input when binding != d['source'].
                if binding != d['source']:
                    raise ValueError('stale_source: reference MIDI/project/audio changed; review again')
                # Reject this input when ref_snap['identity'] != snap['identity'].
                if ref_snap['identity'] != snap['identity']:
                    raise ValueError('source_mismatch: rhythm reference and T1 source versions differ')
                bounds=request['time_bounds']
                if any(abs(a-b)>1e-8 for a,b in zip(d['selection_seconds'],
                       [bounds['start_seconds'],bounds['end_seconds']])):
                    raise ValueError('selection_mismatch: reference must match T1 target interval')
                yield


def _bundle(request, reference, include_subdivisions):
    # Snapshot value as a dict.
    value=dict(schema=BUNDLE, t1_context=copy.deepcopy(request), optional_context={},
               generation_authorized=False, t1_request_unchanged=True)
    # Use the available reference.
    if reference is not None:
        value['optional_context']['rhythm_reference']=model_context(reference,include_subdivisions)
    # Use digest to compute value['bundle_id'].
    value['bundle_id']=digest(canonical(value))
    return value


def make_bundle(request, reference=None, *, include_subdivisions=False, editor_state=None):
    # Keep checked inputs scoped to this block.
    with _checked_inputs(request,reference,editor_state):
        return _bundle(request,reference,include_subdivisions)


# Validate bundle.
def validate_bundle(bundle, reference=None, *, editor_state=None):
    # Use get to compute context.
    context=bundle.get('optional_context',{}).get('rhythm_reference')
    # Reject this input when bool(context) != (reference is not None).
    if bool(context) != (reference is not None):
        raise ValueError('reference_required: supply the frozen reference used for this bundle')
    # Use make bundle to compute expected.
    expected=make_bundle(bundle['t1_context'],reference,
                         include_subdivisions=bool(context and context.get('subdivisions')),editor_state=editor_state)
    # Reject this input when canonical(expected) != canonical(bundle).
    if canonical(expected)!=canonical(bundle):
        raise ValueError('bundle_mismatch: optional context or base request was edited')
    return copy.deepcopy(bundle['t1_context'])


# Export bundle.
def export_bundle(request, path, reference=None, *, include_subdivisions=False, editor_state=None):
    # Keep both source MIDI/project and optional audio reserved until publication.
    with _checked_inputs(request,reference,editor_state):
        # Use bundle to compute value.
        value=_bundle(request,reference,include_subdivisions)
        # Keep open on Path(path) scoped to this block.
        with Path(path).open('xb') as stream:
            # Write on stream.
            stream.write(canonical(value))
    return value


def main():
    # Use argument parser on argparse to compute parser.
    parser=argparse.ArgumentParser(description=__doc__)
    # Add argument on parser.
    parser.add_argument('--request',required=True); parser.add_argument('--reference')
    # Add argument on parser.
    parser.add_argument('--out',required=True); parser.add_argument('--include-subdivisions',action='store_true')
    # Use parse args on parser to compute args.
    args=parser.parse_args()
    # Use strict json on m1 to compute request.
    request=m1.strict_json(Path(args.request).read_bytes())
    # Choose reference based on args.reference.
    reference=m1.strict_json(Path(args.reference).read_bytes()) if args.reference else None
    # Export bundle.
    export_bundle(request,args.out,reference,include_subdivisions=args.include_subdivisions)


# Handle the case where __name__ == '__main__'.
if __name__=='__main__':
    # Main.
    main()
