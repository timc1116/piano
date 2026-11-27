"""Fixed source/split manifests and controlled local arrangement comparisons."""
import copy
import json
import math
import os
from pathlib import Path
import random
import tempfile

import numpy as np
import soundfile as sf

from .climax import RuleClimaxGenerator,bind_source,checkpoint
from .climax_midi import canonical,digest,atomic_create,export_bytes,import_arranged_midi,source_bytes,read_midi
from .climax_render import render_comparison,loudness
from .arrangement_analysis import analyze
from .arrangement_planner import plan
from .arrangement_generation import MotifPlanGenerator


# Validate manifest.
def validate_manifest(manifest,root):
    # Reject this input when manifest.get('schema') != 'arrangement-evaluation-1'.
    if manifest.get('schema')!='arrangement-evaluation-1':raise ValueError('Invalid evaluation manifest')
    groups={};hashes={};ids=set()
    # Process case from manifest['cases'].
    for case in manifest['cases']:
        # Reject this input when case['id'] in ids.
        if case['id'] in ids:raise ValueError('Duplicate evaluation identity')
        # Collect case['id'] in ids.
        ids.add(case['id'])
        # Reject this input when case['split'] not in ('development', 'holdout').
        if case['split'] not in ('development','holdout'):raise ValueError('Invalid split')
        # Look up 'parent_work_id' on case for group.
        group=case.get('parent_work_id',case['work_id'])
        # Reject this input when group in groups and groups[group] != case['split'].
        if group in groups and groups[group]!=case['split']:raise ValueError('Work family leaks across development/holdout')
        groups[group]=case['split']
        # Reject this input when case['split'] == 'holdout' and case.get('used_for_tuning').
        if case['split']=='holdout' and case.get('used_for_tuning'):raise ValueError('Exposed holdout must become development')
        if not case.get('permission') or not case.get('permission_evidence'):raise ValueError('Missing material permission evidence')
        # Process kind from ('midi', 'piece', 'recording').
        for kind in ('midi','piece','recording'):
            asset=case[kind];path=Path(root)/asset['path']
            # Reject this input when digest(path.read_bytes()) != asset['sha256'].
            if digest(path.read_bytes())!=asset['sha256']:raise ValueError('Frozen evaluation asset changed: '+kind)
        sha=case['midi']['sha256']
        # Reject this input when sha in hashes and hashes[sha] != case['split'].
        if sha in hashes and hashes[sha]!=case['split']:raise ValueError('Identical source leaks across splits')
        hashes[sha]=case['split']
    # Process path, sha from manifest['implementation'].items().
    for path,sha in manifest['implementation'].items():
        # Reject this input when digest((Path(root) / path).read_bytes()) != sha.
        if digest((Path(root)/path).read_bytes())!=sha:raise ValueError('Implementation changed after protocol freeze: '+path)
    return manifest


def controlled(doc,selection):
    """Composition isolation: same violin preset and flat expression, same mix.

    Preserve baseline note pitch/timing; this is not the old production audio.
    Only its first bowed track is in scope; no added bass/drums.
    """
    # Use deepcopy on copy to compute doc.
    doc=copy.deepcopy(doc);doc['selection']=copy.deepcopy(selection)
    doc['tracks']=doc['tracks'][:1]
    # Process track from doc['tracks'].
    for track in doc['tracks']:
        # Merge these entries into track.
        track.update(program=40,bank_msb=0,bank_lsb=0,gain_db=-7.,pan=-.18,muted=False,articulation='sustained-gm')
        # Process note from track['notes'].
        for note in track['notes']:note['velocity']=60
        track['controllers']=[dict(time=selection['context_start'],number=11,value=70)]
    doc['evaluation_override']='score-only comparison: first string track, GM40, velocity60, CC11=70, gain -7, pan -.18'
    return doc


# Verify midi.
def verify_midi(doc,path):
    # Atomic create.
    atomic_create(path,export_bytes(doc));back=import_arranged_midi(path)
    # Use read midi to compute raw, .
    raw,_=read_midi(source_bytes(doc));out,_=read_midi(path.read_bytes())
    if [[m.dict() for m in t] for t in raw.tracks]!=[[m.dict() for m in t] for t in out.tracks[:len(raw.tracks)]]:
        raise ValueError('Original MIDI messages changed')
    # Order the entries for expected.
    expected=sorted((n['pitch'],n['velocity'],n['start'],n['end']) for t in doc['tracks'] for n in t['notes'])
    # Order the entries for actual.
    actual=sorted((n['pitch'],n['velocity'],n['start'],n['end']) for t in back['tracks'] for n in t['notes'])
    if len(expected)!=len(actual) or any(a[:2]!=b[:2] or max(abs(a[2]-b[2]),abs(a[3]-b[3]))>.002 for a,b in zip(expected,actual)):
        raise ValueError('Generated MIDI roundtrip differs')
    return dict(original_tracks_equal=True,roundtrip_tolerance_seconds=.002)


def evaluate_case(case,root,output,cancel=None,progress=None):
    """Run one frozen-source controlled comparison and publish a verification package.

    The baseline and candidate receive the same piano source, fixed instrument
    preset, selection, calibration, loudness target, and safety gain.  Composition
    notes and an expression-only MIDI arm are checked separately; only listening
    by a human supplies the final music verdict.  Published files and the report
    describe which comparisons are mechanically controlled and which remain unknown.
    """
    # Use path to compute root.
    root=Path(root);output=Path(output)
    # Reject this input when output.exists().
    if output.exists():raise FileExistsError(output)
    # Use loads on json to compute piece.
    piece=json.loads((root/case['piece']['path']).read_text('utf8'))
    # Use bind source to compute source.
    source=bind_source(piece,(root/case['midi']['path']).read_bytes())
    # Snapshot source['recording'] as a dict.
    source['recording']=dict(path=str(root/case['recording']['path']),sha256=case['recording']['sha256'],offset=0.)
    # Use analyze to compute a.
    a=analyze(source,*case['selection'],evidence=case.get('affect'),cancel=cancel,progress=progress)
    # Use plan to compute p.
    p=plan(source,a,cancel,progress)
    # Keep temporary directory on tempfile scoped to this block.
    with tempfile.TemporaryDirectory(prefix='.arrange-eval-',dir=output.parent) as tmp:
        # Use path to compute folder.
        folder=Path(tmp)
        # Publish actual inputs before compilation, not post-hoc interpretation.
        atomic_create(folder/'analysis.json',canonical(a));atomic_create(folder/'plan.json',canonical(p))
        # Use generate on MotifPlanGenerator() to compute new.
        new=MotifPlanGenerator().generate(source,p,cancel=cancel,progress=progress)
        # Handle the case where case.get('baseline_document').
        if case.get('baseline_document'):
            # Use read bytes to compute snapshot.
            snapshot=(root/case['baseline_document']['path']).read_bytes()
            # Reject this input when digest(snapshot) != case['baseline_document']['sha256'].
            if digest(snapshot)!=case['baseline_document']['sha256']:raise ValueError('Baseline changed')
            # Use loads on json to compute old.
            old=json.loads(snapshot)
            # Reject this input when old['source']['midi_sha256'] != source['midi_sha256'].
            if old['source']['midi_sha256']!=source['midi_sha256']:raise ValueError('Baseline source mismatch')
            # Use exactly the same piano source/recording metadata in both arms.
            old['source']=copy.deepcopy(source)
        else:old=RuleClimaxGenerator().generate(source,*case['selection'],cancel=cancel)
        # Atomic create.
        atomic_create(folder/'baseline-original.climax.json',canonical(old))
        # Use controlled to compute old.
        old=controlled(old,p['selection']);new=controlled(new,p['selection'])
        # Process name, doc from [('old', old), ('new', new)].
        for name,doc in [('old',old),('new',new)]:
            # Atomic create.
            atomic_create(folder/(name+'.climax.json'),canonical(doc))
            # Verify midi.
            verify_midi(doc,folder/(name+'.mid'))
        # Snapshot kwargs as a dict.
        kwargs=dict(base_audio=source['recording']['path'],fixed_calibration_db=23.,cancel=cancel,progress=progress)
        # Use render comparison to compute old audio.
        old_audio=render_comparison(old,folder/'old-render',**kwargs)
        # Use render comparison to compute new audio.
        new_audio=render_comparison(new,folder/'new-render',**kwargs)
        # Process each key.
        for key in ('synth_sha256','soundfont_sha256','frames','source_midi_sha256'):
            # Reject this input when old_audio['report'][key] != new_audio['report'][key].
            if old_audio['report'][key]!=new_audio['report'][key]:raise ValueError('Comparison conditions differ')
        # Assemble the mapping for paths.
        paths={'original':old_audio['before'],'old':old_audio['after'],'new':new_audio['after']}
        # Index the selected entries as levels.
        levels={k:loudness(v,cancel) for k,v in paths.items()}
        # Take the smallest value for target.
        target=min([-20.]+[v['input_i'] for v in levels.values()])
        # Take the smallest value for safety.
        safety=min([0.]+[-2.-v['input_tp']-target+v['input_i'] for v in levels.values()])
        gains={}
        # Process name, path from paths.items().
        for name,path in paths.items():
            # Checkpoint.
            checkpoint(cancel)
            # Use read on sf to compute audio, rate.
            audio,rate=sf.read(path,always_2d=True);gains[name]=target+safety-levels[name]['input_i']
            # Write on sf.
            sf.write(folder/(name+'.wav'),audio*10**(gains[name]/20),rate,subtype='PCM_24')
        # Use read on sf to compute solo, rate.
        solo,rate=sf.read(folder/'new-render/stems'/(new['tracks'][0]['id']+'.wav'),always_2d=True)
        # Adjust solo for this step.
        solo*=10**(gains['new']/20)
        # Write on sf.
        sf.write(folder/'new-solo.wav',solo,rate,subtype='PCM_24')
        # Fixed note score, expression-only arm. Pitch/onset/offset are checked
        # explicitly; MIDI bytes differ because velocity/controllers change.
        expressive_plan=copy.deepcopy(p);expressive_plan['expression_mode']='source_velocity_phrase'
        # Use generate on MotifPlanGenerator() to compute expressive.
        expressive=MotifPlanGenerator().generate(source,expressive_plan,cancel=cancel)
        score=lambda d:[(n['pitch'],n['start'],n['end']) for t in d['tracks'] for n in t['notes']]
        # Reject this input when score(expressive) != score(new).
        if score(expressive)!=score(new):raise ValueError('Expression experiment changed composition')
        # Atomic create.
        atomic_create(folder/'expression-only-plan.json',canonical(expressive_plan))
        # Verify midi.
        verify_midi(expressive,folder/'expression-only.mid')
        # Use render comparison to compute expression audio.
        expression_audio=render_comparison(expressive,folder/'expression-render',**kwargs)
        # Atomic create.
        atomic_create(folder/'expression-only.wav',Path(expression_audio['after']).read_bytes())
        # Index the selected entries as measured.
        measured={k:loudness(folder/(k+'.wav'),cancel) for k in paths}
        peaks={}
        # Process name from (*paths, 'new-solo', 'expression-only').
        for name in (*paths,'new-solo','expression-only'):
            # Use read on sf to compute audio, sr.
            audio,sr=sf.read(folder/(name+'.wav'),always_2d=True)
            if sr!=44100 or not np.isfinite(audio).all() or np.max(np.abs(audio))>=1:raise ValueError('Invalid/clipped audio')
            # Normalize peaks[name] to a floating-point value.
            peaks[name]=float(np.max(np.abs(audio)))
        # Snapshot report as a dict.
        report=dict(case_id=case['id'],status=p['status'],music_verdict='pending_human_listening',
            composition_version=new['generator'],baseline_version=old['generator'],
            affect_consumption=p['affect_consumption'],notes_new=len(new['tracks'][0]['notes']),
            phrases=len(p['phrases']),candidates=p['candidates_considered'],
            source_midi_sha256=source['midi_sha256'],plan_sha256=digest(canonical(p)),
            original_tracks_equal=True,roundtrip_tolerance_seconds=.002,
            note_score_identical_in_expression_test=True,
            audio=dict(loudness_method='integrated LUFS; no RMS normalization between arms',levels=measured,peaks=peaks,
                solo_policy='exact level in new mix, not independently normalized',
                expression_comparison='same pitch/onset/offset, different velocity/CC11 only',
                synth_sha256=new_audio['report']['synth_sha256'],soundfont_sha256=new_audio['report']['soundfont_sha256']),
            limits=p['limitations'])
        # Atomic create.
        atomic_create(folder/'verification.json',canonical(report))
        # Checkpoint.
        checkpoint(cancel)
        # Rename on os.
        os.rename(folder,output)
    return report


def blind_order(case_ids,seed):
    """Create deterministic per-case display shuffles for human listening review."""
    # Use random on random to compute rng.
    rng=random.Random(seed);result={}
    # Process ident from sorted(case_ids).
    for ident in sorted(case_ids):
        order=['original','old','new'];rng.shuffle(order);result[ident]=order
    return result
