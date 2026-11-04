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
    br.validate(document)
    rows = document['beats']; start, end = document['selection_seconds']
    intervals = [b['seconds']-a['seconds'] for a, b in zip(rows, rows[1:])]
    median = statistics.median(intervals) if intervals else None
    uncertain = []
    def add(a, b, reason):
        if b > a:
            uncertain.append(dict(source_seconds=[a,b], player_seconds=[a-start,b-start], reason=reason,
                                  status='unresolved_exact_timing_not_intended_stop'))
    if rows:
        add(start, rows[0]['seconds'], 'selection_start_to_first_candidate_not_extrapolated')
        for a, b in zip(rows, rows[1:]):
            if b['break_before']:
                add(a['seconds'], b['seconds'], 'inherited_algorithm_break_not_proof_of_pause')
            delta = b['seconds']-a['seconds']
            if median and not .8*median <= delta <= 1.25*median:
                add(a['seconds'], b['seconds'], 'interval_outside_0.8_to_1.25_median_display_heuristic')
        add(rows[-1]['seconds'], end, 'last_candidate_to_selection_end_not_extrapolated')
    else:
        add(start,end,'no_candidates')
    return dict(selection_source_seconds=[start,end], candidate_count=len(rows),
                duplicate_times=False, click_windows_overlap=any(x < .035 for x in intervals),
                interval_median_seconds=median, interval_seconds=intervals,
                uncertain_intervals=uncertain,
                coverage='full_selection_document_not_exhaustive_pulse_coverage',
                exact_timing_accuracy=None)


def make_reference(document, feedback, provenance):
    """Caller supplies explicit user feedback; never upgrades beat-review status."""
    br.validate(document)
    if document['status'] != 'candidate':
        raise ValueError('This adapter records approximate candidate listening only')
    if feedback.get('status') != STATUS or feedback.get('precise_point_confirmation') is not False:
        raise ValueError('Approximate listening feedback required')
    if feedback.get('selection_source_seconds') != document['selection_seconds']:
        raise ValueError('Feedback selection mismatch')
    ids = {r['id'] for r in document['beats']}
    segments = feedback['segments']
    covered = [i for s in segments for i in s['point_ids']]
    if set(covered) != ids or len(covered) != len(ids):
        raise ValueError('Feedback segments must cover each snapshot point exactly once')
    value = dict(schema=REFERENCE, revision=1, status=STATUS,
                 candidate=copy.deepcopy(document), candidate_sha256=digest(canonical(document)),
                 feedback=copy.deepcopy(feedback), provenance=copy.deepcopy(provenance), audit=audit(document),
                 meter='unknown', downbeat='unknown', notation_durations='unknown',
                 whole_grid_confirmed=False, full_piece_scope=False)
    value['reference_id'] = digest(canonical(value))
    return value


def validate_reference(value):
    if value.get('schema') != REFERENCE:
        raise ValueError('Unknown rhythm reference schema')
    expected = make_reference(value['candidate'],value['feedback'],value['provenance'])
    if canonical(expected) != canonical(value):
        raise ValueError('reference_mismatch: edited snapshot or feedback; create a new reviewed reference')
    return value


def model_context(value, include_subdivisions=False):
    """Pure projection. Freshness is enforced by bundle creation/validation."""
    validate_reference(value)
    d=value['candidate']; start,end=d['selection_seconds']
    segment_by_id = {i:s['id'] for s in value['feedback']['segments'] for i in s['point_ids']}
    def row(point, main):
        return dict(point=copy.deepcopy(point), source_seconds=point['seconds'],
                    player_seconds=point['seconds']-start, point_sha256=digest(canonical(point)),
                    listening_status=STATUS if main else 'possible_subdivision_reference_not_main_confirmation',
                    feedback_segment=segment_by_id.get(point['id']) if main else None,
                    precise_point_confirmation=False)
    dense=d.get('pulse_layers',{}).get('dense_document')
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
    if include_subdivisions and dense:
        result['subdivisions']=dict(status='candidate', document_sha256=digest(canonical(dense)),
            revision=dense.get('revision'), points=[row(p,False) for p in dense['beats']],
            historical_point_reviews=copy.deepcopy(dense.get('point_reviews')),
            relation_to_main='not_a_fixed_ratio_or_phase')
    return result


@contextmanager
def _checked_inputs(request, reference, editor_state):
    identity=request['source']
    with source.capture(identity['kind'],identity['path'],editor_state=editor_state,lock=True) as snap:
        m1.check_request(request,snap)
        if reference is None:
            yield
        else:
            validate_reference(reference); d=reference['candidate']
            if any(d['source'].get(k)!=snap['identity'].get(k) for k in ('kind','path')):
                raise ValueError('source_mismatch: rhythm reference and T1 source versions differ')
            # The outer capture already holds this project's writer reservation.
            # A second BEGIN IMMEDIATE would contend with our own SQLite lock.
            with br.snapshot(d['source_spec'],editor_state,
                             lock=d['source_spec']['kind']!='project') as (ref_snap,binding):
                if binding != d['source']:
                    raise ValueError('stale_source: reference MIDI/project/audio changed; review again')
                if ref_snap['identity'] != snap['identity']:
                    raise ValueError('source_mismatch: rhythm reference and T1 source versions differ')
                bounds=request['time_bounds']
                if any(abs(a-b)>1e-8 for a,b in zip(d['selection_seconds'],
                       [bounds['start_seconds'],bounds['end_seconds']])):
                    raise ValueError('selection_mismatch: reference must match T1 target interval')
                yield


def _bundle(request, reference, include_subdivisions):
    value=dict(schema=BUNDLE, t1_context=copy.deepcopy(request), optional_context={},
               generation_authorized=False, t1_request_unchanged=True)
    if reference is not None:
        value['optional_context']['rhythm_reference']=model_context(reference,include_subdivisions)
    value['bundle_id']=digest(canonical(value))
    return value


def make_bundle(request, reference=None, *, include_subdivisions=False, editor_state=None):
    with _checked_inputs(request,reference,editor_state):
        return _bundle(request,reference,include_subdivisions)


def validate_bundle(bundle, reference=None, *, editor_state=None):
    context=bundle.get('optional_context',{}).get('rhythm_reference')
    if bool(context) != (reference is not None):
        raise ValueError('reference_required: supply the frozen reference used for this bundle')
    expected=make_bundle(bundle['t1_context'],reference,
                         include_subdivisions=bool(context and context.get('subdivisions')),editor_state=editor_state)
    if canonical(expected)!=canonical(bundle):
        raise ValueError('bundle_mismatch: optional context or base request was edited')
    return copy.deepcopy(bundle['t1_context'])


def export_bundle(request, path, reference=None, *, include_subdivisions=False, editor_state=None):
    # Keep both source MIDI/project and optional audio reserved until publication.
    with _checked_inputs(request,reference,editor_state):
        value=_bundle(request,reference,include_subdivisions)
        with Path(path).open('xb') as stream:
            stream.write(canonical(value))
    return value


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--request',required=True); parser.add_argument('--reference')
    parser.add_argument('--out',required=True); parser.add_argument('--include-subdivisions',action='store_true')
    args=parser.parse_args()
    request=m1.strict_json(Path(args.request).read_bytes())
    reference=m1.strict_json(Path(args.reference).read_bytes()) if args.reference else None
    export_bundle(request,args.out,reference,include_subdivisions=args.include_subdivisions)


if __name__=='__main__':
    main()
