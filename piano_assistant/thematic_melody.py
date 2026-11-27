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
# Snapshot parameters as a dict.
PARAMETERS=dict(seed=0,concepts=['sequence','unfold'],gate=.93,
                max_motive_notes=6,ending_interval_variants=[0,-1,1],
                revision_policy='reject a whole phrase; no individual snapping or retry sampling')


def rhythm(motive, phrase, concept):
    entry=phrase[phrase['relation']+'_entry'];apex=phrase['apex']
    # Collect the selected entries as gaps.
    gaps=[b['start']-a['start'] for a,b in zip(motive,motive[1:])]
    # Combine the values for weights.
    weights=gaps+[median(gaps)]
    # Full source idea remains intact. Development contracts the terminal
    # rhythm (sequence) or combines its middle durations (unfold).
    continuation=(weights[:-2]+[sum(weights[-2:])]) if concept=='sequence' else [weights[0],sum(weights[1:])]
    # Combine the values for all weights.
    all_weights=weights+continuation
    # Divide to calculate scale.
    scale=(apex-entry)/sum(all_weights)
    times=[entry]
    # Process w from all_weights.
    for w in all_weights:times.append(times[-1]+w*scale)
    times[-1]=apex
    # Collect phrase['release'] in times.
    times.append(phrase['release'])
    # Combine the values for roles.
    roles=['head']*len(weights)+['development']*len(continuation)+['apex','release']
    slots=[]
    # Process i, at, role from enumerate(zip(times, roles)).
    for i,(at,role) in enumerate(zip(times,roles)):
        # Choose stop based on i + 1 < len(times).
        stop=times[i+1] if i+1<len(times) else phrase['end']
        # Collect this entry in slots.
        slots.append(dict(start=at,end=at+(stop-at)*PARAMETERS['gate'],role=role))
    return slots


def head_options(motive,pool):
    # Collect the selected entries as intervals.
    intervals=[b['pitch']-a['pitch'] for a,b in zip(motive,motive[1:])]
    # The recognizable opening intervals are exact. Only the terminal interval
    # may contract/expand one semitone to make a new continuation possible.
    for first in pool:
        head=[first]
        # Process step from intervals[:-1].
        for step in intervals[:-1]:head.append(head[-1]+step)
        # Process change from PARAMETERS['ending_interval_variants'].
        for change in PARAMETERS['ending_interval_variants']:
            # Combine the values for ending.
            ending=intervals[-1]+change
            # Skip this entry when intervals[-1] * ending < 0.
            if intervals[-1]*ending<0:continue
            # Combine the values for result.
            result=head+[head[-1]+ending]
            # Handle the case where all((p in pool for p in result)).
            if all(p in pool for p in result):yield result


def continuations(head,motive,pool,concept,count):
    # Collect the selected entries as core.
    core=[b['pitch']-a['pitch'] for a,b in zip(motive,motive[1:])]
    # Handle the case where concept == 'sequence'.
    if concept=='sequence':
        # Retain the returning contour at a different level. This is linked to
        # the preceding cell by a step, not independently chosen fragments.
        for first in pool:
            # Skip this entry when not 0 < abs(first - head[-1]) <= 2 or first == head[0].
            if not 0<abs(first-head[-1])<=2 or first==head[0]:continue
            result=[first]
            # Process step from core[:count - 1].
            for step in core[:count-1]:result.append(result[-1]+step)
            # Handle the case where all((p in pool for p in result)).
            if all(p in pool for p in result):yield result
    else:
        # Dissolve the tail into a continuous contrary line: each next step
        # continues the source closing direction, rather than another turn.
        direction=1 if core[-1]>0 else -1
        paths=[[head[-1]]]
        for _ in range(count):
            # Collect the selected entries as paths.
            paths=[p+[q] for p in paths for q in pool if 0<(q-p[-1])*direction<=2]
        # Process p from paths.
        for p in paths:yield p[1:]


def compose(source,plan,concept,cancel=None):
    # Validate plan.
    validate_plan(plan,source)
    # Reject this input when concept not in PARAMETERS['concepts'].
    if concept not in PARAMETERS['concepts']:raise ValueError('Unknown finite concept')
    # Index the selected entries as by id.
    by_id={n['id']:n for n in source['piece']['notes']}
    # Collect the selected entries as motive.
    motive=[by_id[k] for k in plan['analysis']['motive_note_ids']]
    # Reject this input when len(motive) > PARAMETERS['max_motive_notes'].
    if len(motive)>PARAMETERS['max_motive_notes']:raise ValueError('TM1 requires a bounded identifiable motive')
    output=[];trace=[];mapping=[]
    # Process phrase from plan['phrases'].
    for phrase in plan['phrases']:
        # Checkpoint.
        checkpoint(cancel)
        # Skip this entry when phrase['relation'] == 'silence'.
        if phrase['relation']=='silence':continue
        # Use rhythm to compute slots.
        slots=rhythm(motive,phrase,concept);harmony=plan['analysis']['harmony']
        # Deduplicate entries for vocabulary.
        vocabulary={n['pitch']%12 for n in motive}
        # Process h from harmony.
        for h in harmony:
            if overlap(slots[0]['start'],phrase['end'],h['start'],h['end'])>0:vocabulary.update(h['pitch_classes'])
        low,high=plan['register'];pool=[p for p in range(low,high+1) if p%12 in vocabulary]
        # Snapshot counts as a dict.
        counts=dict(constructed=0,harmonic_rejection=0,ensemble_rejection=0)
        survivors=[];rejected=[]
        # Process head from head_options(motive, pool).
        for head in head_options(motive,pool):
            # Process each middle.
            for middle in continuations(head,motive,pool,concept,len(slots)-len(head)-2):
                # Process apex, release from itertools.product(pool, pool).
                for apex,release in itertools.product(pool,pool):
                    # Checkpoint.
                    checkpoint(cancel)
                    # Skip this entry when abs(apex - middle[-1]) > 7 or not 0 < abs(release - apex) <= 2.
                    if abs(apex-middle[-1])>7 or not 0<abs(release-apex)<=2:continue
                    # Handle the case where phrase['tension'] == 'delayed_resolution'.
                    if phrase['tension']=='delayed_resolution':
                        # Skip this entry when release >= apex or stable(apex, slots[-2], harmony).
                        if release>=apex or stable(apex,slots[-2],harmony):continue
                    elif not stable(apex,slots[-2],harmony):continue
                    # Skip this entry when not stable(release, slots[-1], harmony).
                    if not stable(release,slots[-1],harmony):continue
                    # The development/arrival must change the source tail;
                    # it cannot be a complete affine replay of the motif.
                    pitches=head+middle+[apex,release];counts['constructed']+=1
                    # Collect the selected entries as relations.
                    relations=[note_relation(pitches,slots,i,harmony,phrase['tension']) for i in range(len(pitches))]
                    # Handle the case where not all(relations).
                    if not all(relations):
                        counts['harmonic_rejection']+=1
                        # Collect this entry in rejected.
                        rejected.append(dict(pitches=pitches,failed_note_indices=[i for i,r in enumerate(relations) if r is None]))
                        continue
                    # Collect the selected entries as notes.
                    notes=[dict(pitch=p,start=s['start'],end=s['end'],velocity=60) for p,s in zip(pitches,slots)]
                    # Snapshot draft as a dict.
                    draft=dict(notes=notes,slots=slots,relations=relations)
                    # Use ensemble check to compute check.
                    check=ensemble_check(draft,source,plan,phrase)
                    # Handle the case where not check['accepted'].
                    if not check['accepted']:counts['ensemble_rejection']+=1;continue
                    # Collect this entry in survivors.
                    survivors.append(dict(pitches=pitches,draft=draft,check=check))
        # This is a reproducibility convention, NOT a musical quality ranking.
        # Stay nearest the source's opening register among admissible complete
        # ideas; do not favor high notes or infer affect from register.
        survivors.sort(key=lambda s:(abs(s['pitches'][0]-motive[0]['pitch']),s['pitches']))
        # Choose selected based on survivors.
        selected=survivors[0] if survivors else None
        # Collect this entry in trace.
        trace.append(dict(phrase_id=phrase['id'],concept=concept,counts=counts,
            survivors=[dict(pitches=s['pitches'],ensemble_check=s['check']) for s in survivors],
            selection='first by source-register proximity and pitch tuple; not aesthetic judgement',
            slots=slots,rejected_harmonic_drafts=rejected,
            status='candidate' if selected else 'rejected_whole_concept'))
        # Handle the case where selected.
        if selected:
            # Process each i, n, s, r.
            for i,(n,s,r) in enumerate(zip(selected['draft']['notes'],slots,selected['draft']['relations'])):
                # Collect this entry in mapping.
                mapping.append(dict(note_index=len(output),phrase_id=phrase['id'],operation=s['role'],
                    source_motive_note_ids=plan['analysis']['motive_note_ids'],harmonic_relation=r,
                    source_note_id=motive[i]['id'] if i<len(motive) else None,
                    derivation='exact head intervals with terminal adaptation' if i<len(motive) else
                               'linked thematic continuation' if s['role']=='development' else 'planned arrival and resolution'))
                # Collect n in output.
                output.append(n)
    return output,trace,mapping


# Generate.
def generate(source,plan,concept,baseline=None,cancel=None):
    # Use compose to compute notes, trace, mapping.
    notes,trace,mapping=compose(source,plan,concept,cancel)
    # Reuse the established immutable track/document contract only. Do not run
    # the RP1 composer to create a supposed TM1 result.
    empty=copy.deepcopy(plan)
    # Process p from empty['phrases'].
    for p in empty['phrases']:p['relation']='silence'
    # Use generate to compute doc.
    doc=RelationshipPhraseGenerator().generate(source,empty,cancel=cancel,baseline=baseline)
    # Combine the values for ident.
    ident='tm1-'+digest(canonical(dict(plan=plan,concept=concept)))[:20]
    # Read track from doc['tracks'][0].
    track=doc['tracks'][0];track.update(id=ident+'-violin',name='TM1 '+concept+' (unreviewed)',notes=notes)
    # Process i, n from enumerate(notes).
    for i,n in enumerate(notes):n['id']=track['id']+'-'+str(i);mapping[i]['note_id']=n['id']
    # Snapshot bound plan as a dict.
    bound_plan=dict(schema='thematic-melody-plan-1',relation_plan=copy.deepcopy(plan),concept=concept,
                    generator=VERSION,parameters=copy.deepcopy(PARAMETERS))
    # Merge these entries into doc.
    doc.update(id=ident,generator=VERSION,phrase_plan=bound_plan,plan=copy.deepcopy(plan['phrases']),
        plan_sha256=digest(canonical(plan)),parameters=copy.deepcopy(PARAMETERS),concept=concept,
        composition_trace=dict(attempts=trace,source_mapping=mapping,status='candidate' if notes else 'abstain'),
        warnings=['TM1 finite thematic constraints, no learned model or automatic aesthetic judgement.',
                  'Analysis remains provisional; complete phrase grammar is limited.',
                  'A selected admissible melody is not proof of emotion, complementarity or quality.'])
    # Checkpoint.
    checkpoint(cancel)
    return validate_document(doc)
