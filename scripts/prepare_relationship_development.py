"""Prepare RP1 inputs, never violin answers; existing authorized development only.

The explicit optional spec is an analyst's input interpretation, not a special
case inside the generator. Unreviewed proposals stay labeled unreviewed.
"""
import argparse
import copy
import json
from pathlib import Path
from statistics import median
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from piano_assistant.climax_midi import canonical,digest,atomic_create
from piano_assistant.relationship_phrase import validate_plan


def prepare(case_folder,output,spec_path=None):
    case_folder=Path(case_folder);output=Path(output)
    baseline=json.loads((case_folder/'baseline-original.climax.json').read_text('utf8'))
    evidence=json.loads((case_folder/'analysis.json').read_text('utf8'))
    source=baseline['source'];scope=evidence['selection'];by_id={n['id']:n for n in source['piece']['notes']}
    if spec_path:
        spec=json.loads(Path(spec_path).read_text('utf8'))
        if spec['source_midi_sha256']!=source['midi_sha256']:raise ValueError('Spec belongs to another input')
        refs=spec['motive_note_ids'];foreground=spec['foreground_note_ids'];phrases=spec['phrases']
        register=spec['register'];review=spec['review'];intent=spec['expressive_intent']
    else:
        eligible=[m for m in evidence['motifs'] if m['end']<=scope['start'] and len(m['notes'])>=4]
        if not eligible:raise ValueError('No preceding motive proposal: analyst needs to identify a source phrase')
        # Recency and complete source fragment, not highest-note melody guessing.
        chosen=max(eligible,key=lambda m:(m['end'],len(m['notes'])))
        refs=chosen['note_ids'];foreground=refs
        h=[x for x in evidence['harmony'] if scope['start']<=x['start']<scope['end']]
        if len(h)<5:raise ValueError('Insufficient phrase anchor proposals')
        entry,answer,apex,release,end=[x['start'] for x in h[:5]]
        center=max(62,min(78,round(median(by_id[k]['pitch'] for k in refs))))
        register=[max(55,center-5),min(88,center+7)]
        phrases=[dict(id='development-phrase',relation='extend',extend_entry=entry,answer_entry=answer,
            apex=apex,release=release,end=end,direction='arch',tension='delayed_resolution',
            basis='Unreviewed harmonic-span anchors; a capability probe, not confirmed phrase/climax analysis')]
        review=dict(status='machine_candidate_not_reviewed',basis='Existing AE1 symbolic candidates; no listening or author confirmation')
        intent=dict(valence='unknown',energy='unknown',tension='experimental delayed resolution, not an inferred source emotion')
    analysis=dict(motive_note_ids=refs,foreground_note_ids=foreground,
        harmony=[{k:copy.deepcopy(h[k]) for k in ('start','end','pitch_classes','status','confidence','evidence_note_ids')} for h in evidence['harmony']],
        review=review,expressive_intent=intent,
        limitations=['Candidate harmony is not confirmed; no automatic style or emotional correctness claimed.',
                    'Foreground note-off durations come from transcription and may be wrong.'])
    plan=dict(schema='relationship-phrase-plan-1',source_midi_sha256=source['midi_sha256'],
        source_piece_sha256=source['piece_sha256'],analysis=analysis,analysis_sha256=digest(canonical(analysis)),
        selection=copy.deepcopy(scope),register=register,phrases=phrases,
        preview_calibration_db=23.,seed=0,split='development',
        permission='Existing user-authorized private local evaluation; not redistribution',
        permission_evidence='docs/iterations/v0.6-cross-work-value-F3-B.md')
    validate_plan(plan,source)
    output.mkdir(parents=True,exist_ok=False)
    atomic_create(output/'relationship-plan.json',canonical(plan))
    atomic_create(output/'baseline.climax.json',canonical(baseline))
    return plan


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--case',required=True)
    parser.add_argument('--out',required=True);parser.add_argument('--spec')
    args=parser.parse_args();prepare(args.case,args.out,args.spec)
