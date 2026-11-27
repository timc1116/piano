"""Isolated finite TM1 audition; never changes the default generator."""
import argparse
import copy
import html
import json
import tempfile
from pathlib import Path

import numpy as np
import soundfile as sf

from .climax import checkpoint, validate_document
from .climax_midi import atomic_create, canonical, digest
from .climax_render import render_comparison, loudness, publish_directory
from .arrangement_evaluation import controlled, verify_midi
from .relationship_phrase import RelationshipPhraseGenerator, validate_plan
from .thematic_melody import generate, VERSION, PARAMETERS


def review_analysis(source, plan, review):
    """Source-bound, explicitly provisional analyst annotation; no target notes."""
    # Validate plan.
    validate_plan(plan, source)
    # Reject this input when review['source_midi_sha256'] != source['midi_sha256'].
    if review['source_midi_sha256'] != source['midi_sha256']:
        raise ValueError('Review belongs to another source')
    # Index the selected entries as notes.
    notes={n['id']:n for n in source['piece']['notes']}
    # Use deepcopy on copy to compute result.
    result=copy.deepcopy(plan)
    spans=[]
    # Process region from review['regions'].
    for region in review['regions']:
        start=notes[region['from_note']]['start'];end=notes[region['until_note']]['start']
        # Snapshot pcs as a set.
        pcs=set(region['pitch_classes'])
        # Deduplicate entries for evidence.
        evidence={notes[k]['pitch']%12 for k in region['evidence_note_ids']}
        # Reject this input when end <= start or not pcs or (not pcs <= evidence).
        if end<=start or not pcs or not pcs<=evidence:
            raise ValueError('Unsupported review region')
        # Reject this input when any((start < b and end > a for (a, b, _) in spans)).
        if any(start < b and end > a for a,b,_ in spans):raise ValueError('Overlapping review')
        # Collect start, end, region in spans.
        spans.append((start,end,region))
    harmony=[]
    # Process cell from plan['analysis']['harmony'].
    for cell in plan['analysis']['harmony']:
        # Order the entries for cuts.
        cuts=sorted({cell['start'],cell['end']}|{x for a,b,_ in spans for x in (a,b) if cell['start']<x<cell['end']})
        # Process a, b from zip(cuts, cuts[1:]).
        for a,b in zip(cuts,cuts[1:]):
            # Use deepcopy on copy to compute new.
            new=copy.deepcopy(cell);new.update(start=a,end=b)
            # Process lo, hi, region from spans.
            for lo,hi,region in spans:
                # Handle the case where lo <= a and b <= hi.
                if lo<=a and b<=hi:
                    # Merge these entries into new.
                    new.update(pitch_classes=region['pitch_classes'],symbol=region['symbol'],
                               review_status=review['status'],evidence_note_ids=region['evidence_note_ids'])
            # Collect new in harmony.
            harmony.append(new)
    result['analysis']['harmony']=harmony
    # Snapshot result['analysis']['review'] as a dict.
    result['analysis']['review']=dict(status=review['status'],basis=review['basis'])
    # Use digest to compute result['analysis_sha256'].
    result['analysis_sha256']=digest(canonical(result['analysis']))
    # Validate plan.
    validate_plan(result,source)
    return result


# Run.
def run(baseline_path, plan_path, review_path, output, *, render=True, cancel=None, progress=None):
    # Use path to compute output.
    output=Path(output)
    # Reject this input when output.exists().
    if output.exists():raise FileExistsError(output)
    # Index the selected entries as inputs.
    inputs={name:Path(path).read_bytes() for name,path in [('baseline',baseline_path),('plan',plan_path),('review',review_path)]}
    # Use loads on json to compute baseline.
    baseline=json.loads(inputs['baseline']);validate_document(baseline)
    source=baseline['source'];plan=review_analysis(source,json.loads(inputs['plan']),json.loads(inputs['review']))
    # Mkdir on parent.
    output.parent.mkdir(parents=True,exist_ok=True)
    # Keep temporary directory on tempfile scoped to this block.
    with tempfile.TemporaryDirectory(prefix='.tm1-',dir=output.parent) as tmp:
        # Use path to compute folder.
        folder=Path(tmp)
        # Process name, data from inputs.items().
        for name,data in inputs.items():atomic_create(folder/(name+'-original.json'),data)
        # Atomic create.
        atomic_create(folder/'input-source.json',canonical(source))
        # Atomic create.
        atomic_create(folder/'pregeneration-plan.json',canonical(plan))
        docs={'B-old-RP1.1':controlled(baseline,plan['selection'])}
        # Process concept from PARAMETERS['concepts'].
        for concept in PARAMETERS['concepts']:
            # Checkpoint.
            checkpoint(cancel,progress,'生成有限整句构想 '+concept)
            # Use generate to compute docs['TM1-' + concept].
            docs['TM1-'+concept]=generate(source,plan,concept,baseline,cancel)
        # Same generator, only analysis corrected: keep separate from composition.
        docs['H-analysis-only-RP1.1']=RelationshipPhraseGenerator().generate(source,plan,baseline=baseline,cancel=cancel)
        checks={}
        # Process name, doc from docs.items().
        for name,doc in docs.items():
            # Atomic create.
            atomic_create(folder/(name+'.climax.json'),canonical(doc))
            # Use verify midi to compute checks[name].
            checks[name]=verify_midi(doc,folder/(name+'.mid'))
        # Collect the selected entries as viable.
        viable=[name for name in ('TM1-sequence','TM1-unfold') if docs[name]['tracks'][0]['notes']]
        # Snapshot report as a dict.
        report=dict(generator=VERSION,parameters=PARAMETERS,baseline_generator=baseline['generator'],
            selection='fixed sequence then unfold order, feasibility only; no listening judgement',
            selected=viable[0] if viable else None,viable=viable,roundtrip=checks,
            source_unchanged=all(d['source']==source for d in docs.values()),
            inputs_sha256={k:digest(v) for k,v in inputs.items()},
            implementation_sha256={p.name:digest(p.read_bytes()) for p in [Path(__file__),Path(__file__).with_name('thematic_melody.py'),Path(__file__).with_name('relationship_phrase.py')]},
            music_verdict='not listened; not validated',rendered=False,
            analysis_status=plan['analysis']['review']['status'])
        # Handle the case where render.
        if render:
            # Look up 'recording' on source for recording.
            recording=source.get('recording')
            # Reject this input when no recording.
            if not recording:raise ValueError('Original recording unavailable')
            # Use path to compute audio path.
            audio_path=Path(recording['path'])
            # Reject this input when digest(audio_path.read_bytes()) != recording['sha256'].
            if digest(audio_path.read_bytes())!=recording['sha256']:raise ValueError('Recording changed')
            arms={'B-old-RP1.1':docs['B-old-RP1.1'],
                  'H-analysis-only-RP1.1':docs['H-analysis-only-RP1.1']}
            # Handle the case where viable.
            if viable:arms['C-TM1']=docs[viable[0]]
            # Handle the case where len(viable) > 1.
            if len(viable)>1:arms['E-TM1-alternate']=docs[viable[1]]
            # Start an empty mapping for renders.
            renders={}
            # Process name, doc from arms.items().
            for name,doc in arms.items():
                # Checkpoint.
                checkpoint(cancel,progress,'固定条件渲染 '+name)
                # Use render comparison to compute renders[name].
                renders[name]=render_comparison(doc,folder/(name+'-render'),base_audio=str(audio_path),
                    audio_offset=recording.get('offset',0.),fixed_calibration_db=23.,cancel=cancel,progress=progress)
            # Process each key.
            for key in ('synth_sha256','soundfont_sha256','frames','source_midi_sha256'):
                # Reject this input when len({r['report'][key] for r in renders.values()}) != 1.
                if len({r['report'][key] for r in renders.values()})!=1:raise ValueError('Unmatched render conditions')
            paths={'A-piano':renders['B-old-RP1.1']['before'],**{k:v['after'] for k,v in renders.items()}}
            # Index the selected entries as levels.
            levels={k:loudness(v,cancel) for k,v in paths.items()}
            # Take the smallest value for target.
            target=min([-20.]+[v['input_i'] for v in levels.values()])
            # Take the smallest value for safety.
            safety=min([0.]+[-2-v['input_tp']-target+v['input_i'] for v in levels.values()])
            gains={}
            # Process name, path from paths.items().
            for name,path in paths.items():
                # Use read on sf to compute pcm, rate.
                pcm,rate=sf.read(path,always_2d=True)
                # Subtract to find gains[name].
                gains[name]=target+safety-levels[name]['input_i']
                # Write on sf.
                sf.write(folder/(name+'.wav'),pcm*10**(gains[name]/20),rate,subtype='PCM_24')
            # Process each name, solo.
            for name,solo in [('C-TM1','D-TM1-solo'),('E-TM1-alternate','F-alternate-solo'),
                              ('H-analysis-only-RP1.1','J-analysis-only-solo')]:
                # Skip this entry when name not in arms.
                if name not in arms:continue
                # Divide to calculate stem.
                stem=folder/(name+'-render')/'stems'/(arms[name]['tracks'][0]['id']+'.wav')
                # Use read on sf to compute pcm, rate.
                pcm,rate=sf.read(stem,always_2d=True)
                # Write on sf.
                sf.write(folder/(solo+'.wav'),pcm*10**(gains[name]/20),rate,subtype='PCM_24')
            # Start an empty mapping for peaks.
            peaks={}
            # Process path from folder.glob('*.wav').
            for path in folder.glob('*.wav'):
                # Use read on sf to compute pcm, rate.
                pcm,rate=sf.read(path,always_2d=True)
                # Normalize peak to a floating-point value.
                peak=float(np.max(np.abs(pcm)))
                # Reject this input when rate != 44100 or not np.isfinite(pcm).all() or peak >= 1.
                if rate!=44100 or not np.isfinite(pcm).all() or peak>=1:raise ValueError('Invalid/clipped audio')
                peaks[path.name]=peak
            # Merge these entries into report.
            report.update(rendered=True,audio=dict(method='integrated LUFS, not RMS; solo at in-mix level',
                levels={k:loudness(folder/(k+'.wav'),cancel) for k in paths},peaks=peaks,
                synth_sha256=renders['B-old-RP1.1']['report']['synth_sha256'],soundfont_sha256=renders['B-old-RP1.1']['report']['soundfont_sha256'],
                fixed_expression='GM40; velocity60; CC11=70; dry; calibration23dB, track gain -7dB'),
                audio_generators={k:dict(generator=d['generator'],concept=d.get('concept')) for k,d in arms.items()})
            page='<meta charset="utf-8"><title>TM1 melody audition</title><h1>TM1 有限构想试听，未验证改善</h1><p>实际文件；不是默认生成器。A/B/C/H/E 合奏匹配 LUFS；独奏保持合奏内电平。允许选择无改善或不加小提琴更好。H 只修分析、不改旧生成器。两条新构想未按听感筛选。</p>'
            # Handle the case where no viable.
            if not viable:page+='<p>TM1 两种构想均被和声检查拒绝，没有可交付的新旋律。C/D 不存在；H/J 是旧 RP1.1 加候选分析修正，不能当作 TM1 成果。拒绝不等于经过听感判定。</p>'
            # Process each name.
            for name in ['A-piano','B-old-RP1.1','C-TM1','D-TM1-solo','E-TM1-alternate','F-alternate-solo','H-analysis-only-RP1.1','J-analysis-only-solo']:
                # Handle the case where (folder / (name + '.wav')).exists().
                if (folder/(name+'.wav')).exists():page+='<h2>'+html.escape(name)+'</h2><audio controls preload="none" src="'+name+'.wav"></audio>'
            # Atomic create.
            atomic_create(folder/'LISTEN.html',page.encode('utf8'))
        # Atomic create.
        atomic_create(folder/'verification.json',canonical(report))
        # Process each name, path.
        for name,path in [('baseline',baseline_path),('plan',plan_path),('review',review_path)]:
            # Reject this input when Path(path).read_bytes() != inputs[name].
            if Path(path).read_bytes()!=inputs[name]:raise ValueError('Input changed during experiment')
        # Checkpoint.
        checkpoint(cancel)
        # Publish directory.
        publish_directory(folder,output,cancel)
    return report


# Handle the case where __name__ == '__main__'.
if __name__=='__main__':
    # Use argument parser on argparse to compute parser.
    parser=argparse.ArgumentParser(description=__doc__)
    # Process key from ('baseline', 'plan', 'review', 'out').
    for key in ('baseline','plan','review','out'):parser.add_argument('--'+key,required=True)
    # Add argument on parser.
    parser.add_argument('--no-render',action='store_true');args=parser.parse_args()
    # Use run to compute result.
    result=run(args.baseline,args.plan,args.review,args.out,render=not args.no_render,progress=print)
    print(json.dumps(result,ensure_ascii=False))
