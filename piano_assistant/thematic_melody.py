"""TM1 finite thematic composition experiment, no learned model or quality score.

Two bounded whole-phrase hypotheses preserve a complete motif head, develop its
returning gesture, and negotiate the same planned delayed arrival. No per-piece
branches, pitch answers, weighted melodic scoring, or automatic taste claims.
"""
import copy
import itertools
from statistics import median

from .climax import checkpoint, validate_document
from .climax_midi import canonical, digest
from .relationship_phrase import (validate_plan, stable, note_relation,
                                  ensemble_check, RelationshipPhraseGenerator)
from .climax_phrase import overlap

VERSION='thematic_constraint_TM1'
PARAMETERS=dict(seed=0,concepts=['sequence','unfold'],gate=.93,
                max_motive_notes=6,ending_interval_variants=[0,-1,1],
                revision_policy='reject a whole phrase; no individual snapping or retry sampling')


def rhythm(motive, phrase, concept):
    entry=phrase[phrase['relation']+'_entry'];apex=phrase['apex']
    gaps=[b['start']-a['start'] for a,b in zip(motive,motive[1:])]
    weights=gaps+[median(gaps)]
    # Full source idea remains intact. Development contracts the terminal
    # rhythm (sequence) or combines its middle durations (unfold).
    continuation=(weights[:-2]+[sum(weights[-2:])]) if concept=='sequence' else [weights[0],sum(weights[1:])]
    all_weights=weights+continuation
    scale=(apex-entry)/sum(all_weights)
    times=[entry]
    for w in all_weights:times.append(times[-1]+w*scale)
    times[-1]=apex
    times.append(phrase['release'])
    roles=['head']*len(weights)+['development']*len(continuation)+['apex','release']
    slots=[]
    for i,(at,role) in enumerate(zip(times,roles)):
        stop=times[i+1] if i+1<len(times) else phrase['end']
        slots.append(dict(start=at,end=at+(stop-at)*PARAMETERS['gate'],role=role))
    return slots


def head_options(motive,pool):
    intervals=[b['pitch']-a['pitch'] for a,b in zip(motive,motive[1:])]
    # The recognizable opening intervals are exact. Only the terminal interval
    # may contract/expand one semitone to make a new continuation possible.
    for first in pool:
        head=[first]
        for step in intervals[:-1]:head.append(head[-1]+step)
        for change in PARAMETERS['ending_interval_variants']:
            ending=intervals[-1]+change
            if intervals[-1]*ending<0:continue
            result=head+[head[-1]+ending]
            if all(p in pool for p in result):yield result


def continuations(head,motive,pool,concept,count):
    core=[b['pitch']-a['pitch'] for a,b in zip(motive,motive[1:])]
    if concept=='sequence':
        # Retain the returning contour at a different level. This is linked to
        # the preceding cell by a step, not independently chosen fragments.
        for first in pool:
            if not 0<abs(first-head[-1])<=2 or first==head[0]:continue
            result=[first]
            for step in core[:count-1]:result.append(result[-1]+step)
            if all(p in pool for p in result):yield result
    else:
        # Dissolve the tail into a continuous contrary line: each next step
        # continues the source closing direction, rather than another turn.
        direction=1 if core[-1]>0 else -1
        paths=[[head[-1]]]
        for _ in range(count):
            paths=[p+[q] for p in paths for q in pool if 0<(q-p[-1])*direction<=2]
        for p in paths:yield p[1:]


def compose(source,plan,concept,cancel=None):
    validate_plan(plan,source)
    if concept not in PARAMETERS['concepts']:raise ValueError('Unknown finite concept')
    by_id={n['id']:n for n in source['piece']['notes']}
    motive=[by_id[k] for k in plan['analysis']['motive_note_ids']]
    if len(motive)>PARAMETERS['max_motive_notes']:raise ValueError('TM1 requires a bounded identifiable motive')
    output=[];trace=[];mapping=[]
    for phrase in plan['phrases']:
        checkpoint(cancel)
        if phrase['relation']=='silence':continue
        slots=rhythm(motive,phrase,concept);harmony=plan['analysis']['harmony']
        vocabulary={n['pitch']%12 for n in motive}
        for h in harmony:
            if overlap(slots[0]['start'],phrase['end'],h['start'],h['end'])>0:vocabulary.update(h['pitch_classes'])
        low,high=plan['register'];pool=[p for p in range(low,high+1) if p%12 in vocabulary]
        counts=dict(constructed=0,harmonic_rejection=0,ensemble_rejection=0)
        survivors=[];rejected=[]
        for head in head_options(motive,pool):
            for middle in continuations(head,motive,pool,concept,len(slots)-len(head)-2):
                for apex,release in itertools.product(pool,pool):
                    checkpoint(cancel)
                    if abs(apex-middle[-1])>7 or not 0<abs(release-apex)<=2:continue
                    if phrase['tension']=='delayed_resolution':
                        if release>=apex or stable(apex,slots[-2],harmony):continue
                    elif not stable(apex,slots[-2],harmony):continue
                    if not stable(release,slots[-1],harmony):continue
                    # The development/arrival must change the source tail;
                    # it cannot be a complete affine replay of the motif.
                    pitches=head+middle+[apex,release];counts['constructed']+=1
                    relations=[note_relation(pitches,slots,i,harmony,phrase['tension']) for i in range(len(pitches))]
                    if not all(relations):
                        counts['harmonic_rejection']+=1
                        rejected.append(dict(pitches=pitches,failed_note_indices=[i for i,r in enumerate(relations) if r is None]))
                        continue
                    notes=[dict(pitch=p,start=s['start'],end=s['end'],velocity=60) for p,s in zip(pitches,slots)]
                    draft=dict(notes=notes,slots=slots,relations=relations)
                    check=ensemble_check(draft,source,plan,phrase)
                    if not check['accepted']:counts['ensemble_rejection']+=1;continue
                    survivors.append(dict(pitches=pitches,draft=draft,check=check))
        # This is a reproducibility convention, NOT a musical quality ranking.
        # Stay nearest the source's opening register among admissible complete
        # ideas; do not favor high notes or infer affect from register.
        survivors.sort(key=lambda s:(abs(s['pitches'][0]-motive[0]['pitch']),s['pitches']))
        selected=survivors[0] if survivors else None
        trace.append(dict(phrase_id=phrase['id'],concept=concept,counts=counts,
            survivors=[dict(pitches=s['pitches'],ensemble_check=s['check']) for s in survivors],
            selection='first by source-register proximity and pitch tuple; not aesthetic judgement',
            slots=slots,rejected_harmonic_drafts=rejected,
            status='candidate' if selected else 'rejected_whole_concept'))
        if selected:
            for i,(n,s,r) in enumerate(zip(selected['draft']['notes'],slots,selected['draft']['relations'])):
                mapping.append(dict(note_index=len(output),phrase_id=phrase['id'],operation=s['role'],
                    source_motive_note_ids=plan['analysis']['motive_note_ids'],harmonic_relation=r,
                    source_note_id=motive[i]['id'] if i<len(motive) else None,
                    derivation='exact head intervals with terminal adaptation' if i<len(motive) else
                               'linked thematic continuation' if s['role']=='development' else 'planned arrival and resolution'))
                output.append(n)
    return output,trace,mapping


def generate(source,plan,concept,baseline=None,cancel=None):
    notes,trace,mapping=compose(source,plan,concept,cancel)
    # Reuse the established immutable track/document contract only. Do not run
    # the RP1 composer to create a supposed TM1 result.
    empty=copy.deepcopy(plan)
    for p in empty['phrases']:p['relation']='silence'
    doc=RelationshipPhraseGenerator().generate(source,empty,cancel=cancel,baseline=baseline)
    ident='tm1-'+digest(canonical(dict(plan=plan,concept=concept)))[:20]
    track=doc['tracks'][0];track.update(id=ident+'-violin',name='TM1 '+concept+' (unreviewed)',notes=notes)
    for i,n in enumerate(notes):n['id']=track['id']+'-'+str(i);mapping[i]['note_id']=n['id']
    bound_plan=dict(schema='thematic-melody-plan-1',relation_plan=copy.deepcopy(plan),concept=concept,
                    generator=VERSION,parameters=copy.deepcopy(PARAMETERS))
    doc.update(id=ident,generator=VERSION,phrase_plan=bound_plan,plan=copy.deepcopy(plan['phrases']),
        plan_sha256=digest(canonical(plan)),parameters=copy.deepcopy(PARAMETERS),concept=concept,
        composition_trace=dict(attempts=trace,source_mapping=mapping,status='candidate' if notes else 'abstain'),
        warnings=['TM1 finite thematic constraints, no learned model or automatic aesthetic judgement.',
                  'Analysis remains provisional; complete phrase grammar is limited.',
                  'A selected admissible melody is not proof of emotion, complementarity or quality.'])
    checkpoint(cancel)
    return validate_document(doc)
