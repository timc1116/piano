"""Reviewed audio reference metrics. Model agreement is never ground truth."""
import argparse
import math
from pathlib import Path
import sys
import numpy as np
import mir_eval

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from piano_assistant.model import read_json, write_json, sha256, validate_piece

PROTOCOL = {'version': 'v06-reference-1', 'onset_tolerance_seconds': .05,
            'pitch_tolerance_cents': 50, 'offset_ratio': .2, 'offset_min_seconds': .05,
            'matching': 'mir_eval maximum one-to-one matching, inclusive thresholds',
            'mir_eval_version': mir_eval.__version__,
            'acceptance_thresholds': {
                'frozen_protocol': 'docs/v0.6/REAL_RECORDING_ACCEPTANCE_F2B.md',
                'per_recording_precision_recall_f1_min': .75,
                'macro_precision_recall_f1_min': .80,
                'matched_onset_median_seconds_max': .025,
                'windows_with_zero_to_two_corrections_min': '8_of_9',
                'windows_per_recording_with_zero_to_two_corrections_min': 2,
                'requires_user_usable_confirmation': True}}


def score(reference, estimate):
    validate_piece(estimate)
    if (reference.get('status') != 'reviewed' or not reference.get('reviewer', '').strip()
            or reference.get('coverage') != 'all_notes_in_window'
            or reference.get('unresolved_count') != 0):
        raise ValueError('A complete, reviewed reference with no unresolved notes is required')
    if reference['clip_sha256'] != estimate['source']['sha256']:
        raise ValueError('Reference and estimate refer to different audio clips')
    start, end = reference['window_seconds']
    if not all(type(x) in (int, float) and math.isfinite(x) for x in (start,end)) or not 0 <= start < end <= estimate['duration_seconds']:
        raise ValueError('Invalid evaluation window')
    ref = reference['notes']
    ids = set()
    for n in ref:
        if not isinstance(n.get('id'),str) or n['id'] in ids:
            raise ValueError('Reference note IDs must be unique')
        ids.add(n['id'])
        if type(n['pitch']) is not int or not 0 <= n['pitch'] <= 127:
            raise ValueError('Invalid reference pitch')
        if not all(type(n[t]) in (int,float) and math.isfinite(n[t]) for t in ('start','end')) or not start <= n['start'] < end or not n['start'] < n['end'] <= estimate['duration_seconds'] + .001:
            raise ValueError('Invalid reference time; onset must be inside the window')
    est = [n for n in estimate['notes'] if start <= n['start'] < end]
    def arrays(notes):
        return np.array([[n['start'],n['end']] for n in notes],float).reshape(-1,2), np.array([440 * 2 ** ((n['pitch']-69)/12) for n in notes])
    a,p = arrays(ref)
    b,q = arrays(est)
    def match(offset):
        if not ref or not est:
            return []
        return mir_eval.transcription.match_notes(a,p,b,q,onset_tolerance=.05,pitch_tolerance=50,
                                                  offset_ratio=offset,offset_min_tolerance=.05)
    pairs = match(None)
    def prf(pairs):
        precision = len(pairs)/len(est) if est else 0.
        recall = len(pairs)/len(ref) if ref else 0.
        return {'precision':precision,'recall':recall,'f1':2*precision*recall/(precision+recall) if precision+recall else 0.,'matched':len(pairs)}
    def errors(field):
        values = [abs(ref[i][field]-est[j][field]) for i,j in pairs]
        return {'count':len(values),'median_seconds':float(np.median(values)) if values else None,
                'p95_seconds':float(np.percentile(values,95)) if values else None,
                'max_seconds':max(values) if values else None}
    missing = [i for i in range(len(ref)) if i not in {i for i,j in pairs}]
    extra = [j for j in range(len(est)) if j not in {j for i,j in pairs}]
    residual = mir_eval.transcription.match_note_onsets(a[missing],b[extra],onset_tolerance=.05) if missing and extra else []
    semantics = estimate.get('engine',{}).get('capabilities',{}).get('offset_semantics')
    offset_comparable = reference.get('offsets_reviewed') is True and reference.get('offset_semantics') == semantics and semantics is not None
    return {'protocol':PROTOCOL, 'window_seconds':[start,end], 'reference_notes':len(ref),'estimated_notes':len(est),
            'onset':prf(pairs),'missed_or_wrong_pitch_reference_ids':[ref[i]['id'] for i in missing],
            'extra_or_wrong_pitch_estimate_ids':[est[j]['id'] for j in extra],
            'possible_pitch_substitutions':[{'reference_id':ref[missing[i]]['id'],'estimate_id':est[extra[j]]['id']} for i,j in residual],
            'substitution_caveat':'Residual onset pairing is diagnostic only; chords may be ambiguous. Human review required.',
            'onset_absolute_error_matched_only':errors('start'),
            'offset':prf(match(.2)) if offset_comparable else None,
            'offset_absolute_error_on_onset_matches':errors('end') if offset_comparable else None,
            'offset_status':'measured_same_reviewed_semantics' if offset_comparable else 'not_comparable_or_not_reviewed',
            'correction_work':reference.get('correction_work'),
            'acceptance':'pending_stage_aggregate_and_user_confirmation'}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--reference',required=True,type=Path)
    parser.add_argument('--estimate',required=True,type=Path)
    parser.add_argument('--out',required=True,type=Path)
    args = parser.parse_args()
    if args.out.exists():
        raise ValueError('Preserve previous metrics; use a new output path')
    result = score(read_json(args.reference),read_json(args.estimate))
    result['reference_sha256'], result['estimate_sha256'] = sha256(args.reference),sha256(args.estimate)
    write_json(args.out,result)


if __name__ == '__main__':
    main()
