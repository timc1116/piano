"""RP1: bounded whole-phrase composition, not a learned model.

Input contains source references and intentions, never a target violin score.
Rhythmic drafts precede pitch search; failed ensemble drafts are rewritten whole.
No piece names, absolute musical timestamps, emotional label recipes or keys.
"""
import base64
import copy
from statistics import median

from .climax import checkpoint, validate_document, number
from .climax_midi import canonical, digest, read_midi
from .climax_phrase import overlap

SCHEMA = 'relationship-phrase-plan-1'
VERSION = 'relationship_phrase_search_RP1_1'
# Snapshot parameters as a dict.
PARAMETERS = dict(beam=96, max_leap=7, gate=.93, seed=0,
                  revisions=['develop', 'liquidate', 'breathe'])


# Validate plan.
def validate_plan(plan, source, start=None, end=None):
    # Reject this input when plan.get('schema') != SCHEMA.
    if plan.get('schema') != SCHEMA:
        raise ValueError('Not an RP1 relationship plan')
    # Process key from ('midi_sha256', 'piece_sha256').
    for key in ('midi_sha256', 'piece_sha256'):
        # Reject this input when plan.get('source_' + key) != source[key].
        if plan.get('source_'+key) != source[key]:
            raise ValueError('Relationship plan/source mismatch')
    # Reject this input when digest(canonical(source['piece'])) != source['piece_sha256'].
    if digest(canonical(source['piece'])) != source['piece_sha256']:
        raise ValueError('Source analysis changed')
    a = plan['analysis']
    # Reject this input when plan['analysis_sha256'] != digest(canonical(a)).
    if plan['analysis_sha256'] != digest(canonical(a)):
        raise ValueError('Analysis changed after relationship planning')
    # Reject this input when not a.get('review', {}).get('basis').
    if not a.get('review', {}).get('basis'):
        raise ValueError('Analysis needs review provenance')
    # Index the selected entries as by id.
    by_id = {n['id']: n for n in source['piece']['notes']}
    ids = a['motive_note_ids']
    if not 3 <= len(ids) <= 8 or any(k not in by_id for k in ids+a['foreground_note_ids']):
        raise ValueError('Invalid source motive/foreground references')
    if any(by_id[y]['start'] <= by_id[x]['start'] for x, y in zip(ids, ids[1:])):
        raise ValueError('Motive must have ordered performed attacks')
    scope = plan['selection']
    if not all(number(scope[k]) for k in ('start', 'end', 'context_start', 'context_end')):
        raise ValueError('Invalid selection')
    if not 0 <= scope['context_start'] <= scope['start'] < scope['end'] <= scope['context_end'] <= source['piece']['duration_seconds']:
        raise ValueError('Selection outside source')
    if (start is not None and start != scope['start']) or (end is not None and end != scope['end']):
        raise ValueError('Selection differs from relationship plan')
    low, high = plan['register']
    if not (type(low) is int and type(high) is int and 55 <= low < high <= 88):
        raise ValueError('Invalid violin register')
    cells = a['harmony']
    last = 0.
    # Process h from cells.
    for h in cells:
        if not all(number(h[k]) for k in ('start', 'end')) or h['start'] < last-1e-6 or h['end'] <= h['start']:
            raise ValueError('Overlapping/unordered harmonic analysis')
        if not h['pitch_classes'] or any(type(p) is not int or not 0 <= p < 12 for p in h['pitch_classes']):
            raise ValueError('Unknown/invalid harmonic content')
        last = h['end']
    last_end = scope['start']
    # Process phrase from plan['phrases'].
    for phrase in plan['phrases']:
        # Reject this input when 'notes' in phrase or 'pitches' in phrase.
        if 'notes' in phrase or 'pitches' in phrase:
            raise ValueError('A relation plan must not contain a violin answer')
        # Reject this input when phrase['relation'] not in ('extend', 'answer', 'silence').
        if phrase['relation'] not in ('extend', 'answer', 'silence'):
            raise ValueError('Unsupported relation')
        # Reject this input when phrase['tension'] not in ('delayed_resolution', 'settled').
        if phrase['tension'] not in ('delayed_resolution', 'settled'):
            raise ValueError('Unsupported tension treatment')
        # Reject this input when phrase['direction'] not in ('arch', 'descending').
        if phrase['direction'] not in ('arch', 'descending'):
            raise ValueError('Unsupported phrase direction')
        # Collect the selected entries as times.
        times = [phrase[k] for k in ('extend_entry', 'answer_entry', 'apex', 'release', 'end')]
        if not all(number(t) for t in times) or not last_end <= times[0] < times[1] < times[2] < times[3] < times[4] <= scope['end']:
            raise ValueError('Invalid relation anchors')
        # Reject this input when not phrase.get('basis').
        if not phrase.get('basis'):
            raise ValueError('Relationship needs musical basis')
        last_end = phrase['end']
    return plan


def rhythm_draft(motive, phrase, revision):
    """Retain source head proportions, then fragment/reorder its tail.

    The head and tail have separate spans. The release is a structural anchor,
    not another harmonic-window boundary. A planned caesura follows the head.
    """
    entry = phrase[phrase['relation']+'_entry']
    apex, release, end = (phrase[k] for k in ('apex', 'release', 'end'))
    # Collect the selected entries as iois.
    iois = [b['start']-a['start'] for a, b in zip(motive, motive[1:])]
    # Choose weights based on phrase['relation'] == 'answer'.
    weights = iois[:3] if phrase['relation'] == 'answer' else iois[-3:]
    # Combine the values for head end.
    head_end = entry+(apex-entry)*.52
    head = [entry]
    # Process w from weights[:-1].
    for w in weights[:-1]:
        # Collect this entry in head.
        head.append(head[-1]+w/sum(weights)*(head_end-entry))
    # Neither relation is a uniform transform of a complete source fragment.
    development = head_end+(apex-head_end)*.30
    # Handle the case where revision == 'breathe'.
    if revision == 'breathe':
        head = head[:2]
        # Combine the values for development.
        development = head_end+(apex-head_end)*.55
    middle = [development]
    # Handle the case where revision == 'develop'.
    if revision == 'develop':
        # Collect this entry in middle.
        middle.append(development+(apex-development)*iois[-1]/(iois[-1]+iois[0]))
    # Combine the values for times.
    times = head+middle+[apex, release]
    # A short tail return after release; liquidate removes this flourish entirely.
    if revision == 'develop':
        # Collect this entry in times.
        times.append(release+(end-release)*.40)
    # Combine the values for roles.
    roles = ['head']*len(head)+['development']*len(middle)+['apex','release']
    # Handle the case where len(times) > len(roles).
    if len(times)>len(roles): roles.append('cadence')
    slots=[]
    # Process i, t, role from enumerate(zip(times, roles)).
    for i,(t,role) in enumerate(zip(times,roles)):
        # Choose next t based on i + 1 < len(times).
        next_t=times[i+1] if i+1<len(times) else end
        # Combine the values for finish.
        finish=t+(next_t-t)*PARAMETERS['gate']
        # Handle the case where i == len(head) - 1.
        if i==len(head)-1: finish=min(finish,head_end)
        # Collect this entry in slots.
        slots.append(dict(start=t,end=finish,role=role,source_note_id=motive[min(i,len(motive)-1)]['id']))
    return slots


def stable(pitch, slot, harmony):
    # Collect the selected entries as cells.
    cells=[h for h in harmony if overlap(slot['start'],slot['end'],h['start'],h['end'])>1e-7]
    # Total the values for covered.
    covered=sum(overlap(slot['start'],slot['end'],h['start'],h['end']) for h in cells)
    return bool(cells) and covered >= slot['end']-slot['start']-1e-6 and all(pitch%12 in h['pitch_classes'] for h in cells)


def note_relation(seq, slots, i, harmony, tension):
    p=seq[i]
    # Total the values for coverage.
    coverage=sum(overlap(slots[i]['start'],slots[i]['end'],h['start'],h['end']) for h in harmony)
    # Exit early when coverage < slots[i]['end'] - slots[i]['start'] - 1e-06.
    if coverage < slots[i]['end']-slots[i]['start']-1e-6:return None
    # Exit early when stable(p, slots[i], harmony).
    if stable(p,slots[i],harmony):
        return 'stable_across_span'
    # Exit early when i == 0 or i + 1 >= len(seq).
    if i==0 or i+1>=len(seq): return None
    # Assemble the tuple for prev, nxt.
    prev,nxt=seq[i-1],seq[i+1]
    # Exit early when not stable(nxt, slots[i + 1], harmony).
    if not stable(nxt,slots[i+1],harmony): return None
    left,right=p-prev,nxt-p
    # Handle the case where slots[i]['role'] == 'apex' and tension == 'delayed_resolution'.
    if slots[i]['role']=='apex' and tension=='delayed_resolution':
        # Exit early when not -2 <= right < 0.
        if not -2<=right<0:return None
        # Exit early when prev == p and stable(prev, slots[i - 1], harmony).
        if prev==p and stable(prev,slots[i-1],harmony):return 'suspension_resolved'
        # Exit early when prev == nxt and 0 < abs(left) <= 2.
        if prev==nxt and 0<abs(left)<=2:return 'neighbor_resolved'
        # Exit early when 0 < abs(left) <= 7.
        if 0<abs(left)<=7:return 'appoggiatura_resolved'
        return None
    if 0<abs(left)<=2 and 0<abs(right)<=2 and (prev==nxt or left*right>0):
        return 'neighbor_resolved' if prev==nxt else 'passing_resolved'
    return None


def search_phrase(motive, slots, phrase, plan, cancel=None):
    """Beam search over complete trajectories, with one-note lookahead resolution.

    Pitch search is bounded by the planned register, never expanded to escape
    piano collisions. Motive head interval direction is an actual constraint.
    """
    harmony=plan['analysis']['harmony'];low,high=plan['register']
    # Do not invent unsupported chromatic colors merely because a semitone can
    # resolve. Vocabulary comes from this phrase's harmonic/source evidence.
    vocabulary={n['pitch']%12 for n in motive}
    # Process h from harmony.
    for h in harmony:
        if overlap(slots[0]['start'],phrase['end'],h['start'],h['end'])>0:
            # Merge these entries into vocabulary.
            vocabulary.update(h['pitch_classes'])
    # Collect the selected entries as pool.
    pool=[p for p in range(low,high+1) if p%12 in vocabulary]
    # Collect the selected entries as source intervals.
    source_intervals=[b['pitch']-a['pitch'] for a,b in zip(motive,motive[1:])]
    # Choose intervals based on phrase['relation'] == 'answer'.
    intervals=source_intervals if phrase['relation']=='answer' else source_intervals[-2:]
    # Divide to calculate center.
    center=(low+high)/2
    # Arch is bounded within one planned tessitura, not an obligatory octave lift.
    desired=[]
    # Process s from slots.
    for s in slots:
        # Handle the case where phrase['direction'] == 'descending'.
        if phrase['direction']=='descending':
            # Subtract to find y.
            y=center+2-4*(s['start']-slots[0]['start'])/(phrase['end']-slots[0]['start'])
        elif s['start']<=phrase['apex']:
            # Combine the values for y.
            y=center-2+4*(s['start']-slots[0]['start'])/(phrase['apex']-slots[0]['start'])
        else:
            # Subtract to find y.
            y=center+2-5*(s['start']-phrase['apex'])/(phrase['end']-phrase['apex'])
        # Collect y in desired.
        desired.append(y)
    beam=[(0.,[])]
    # Process i, slot from enumerate(slots).
    for i,slot in enumerate(slots):
        # Checkpoint.
        checkpoint(cancel)
        expanded=[]
        # Process cost, seq from beam.
        for cost,seq in beam:
            # Process p from pool.
            for p in pool:
                # Choose leap based on seq.
                leap=p-seq[-1] if seq else 0
                # Skip this entry when seq and abs(leap) > PARAMETERS['max_leap'].
                if seq and abs(leap)>PARAMETERS['max_leap']: continue
                # Handle the case where i and slot['role'] == 'head'.
                if i and slot['role']=='head':
                    delta=intervals[(i-1)%len(intervals)]
                    if (delta>0 and leap<=0) or (delta<0 and leap>=0) or (delta==0 and leap!=0):continue
                if slot['role'] in ('release','cadence') and not stable(p,slot,harmony):continue
                if slot['role']=='apex' and phrase['tension']=='delayed_resolution' and stable(p,slot,harmony):continue
                # Combine the values for new.
                new=seq+[p]
                if i and note_relation(new,slots,i-1,harmony,phrase['tension']) is None:continue
                # Combine the values for c.
                c=cost+abs(p-desired[i])*.55+max(0,abs(leap)-2)*.7
                # Handle the case where seq and leap == 0.
                if seq and leap==0:c+=1.3
                # Handle the case where i and slot['role'] == 'head'.
                if i and slot['role']=='head':c+=abs(leap-intervals[(i-1)%len(intervals)])*1.6
                # Collect c, new in expanded.
                expanded.append((c,new))
        # Diverse final two pitches keep pending resolutions from being pruned
        # by many nearly identical prefixes with the same harmonic obligation.
        expanded.sort(key=lambda x:(x[0],x[1]))
        counts={};by_opening={}
        # Process candidate from expanded.
        for candidate in expanded:
            key=(candidate[1][0],*candidate[1][-2:])
            # Skip this entry when counts.get(key, 0) >= 2.
            if counts.get(key,0)>=2:continue
            # Combine the values for counts[key].
            counts[key]=counts.get(key,0)+1
            # Append.
            by_opening.setdefault(candidate[1][0],[]).append(candidate)
        # An opening has consequences for ensemble balance even after paths
        # share their last two pitches. Retain opening diversity, rather than
        # pruning all later-compatible phrases before the ensemble pass.
        beam=[]
        # Process rank from range(PARAMETERS['beam']).
        for rank in range(PARAMETERS['beam']):
            # Order the entries for layer.
            layer=sorted((v[rank] for v in by_opening.values() if len(v)>rank),key=lambda x:(x[0],x[1]))
            # Merge these entries into beam.
            beam.extend(layer[:PARAMETERS['beam']-len(beam)])
            # Handle the case where not layer or len(beam) >= PARAMETERS['beam'].
            if not layer or len(beam)>=PARAMETERS['beam']:break
        # Exit early when no beam.
        if not beam:return []
    # Start an empty list for results.
    results=[]
    # Process cost, seq from beam.
    for cost,seq in beam:
        # Skip this entry when len(set(seq)) < 3.
        if len(set(seq))<3:continue
        # Collect the selected entries as relations.
        relations=[note_relation(seq,slots,i,harmony,phrase['tension']) for i in range(len(seq))]
        # Handle the case where all(relations).
        if all(relations):
            # Collect the selected entries as notes.
            notes=[dict(pitch=p,start=s['start'],end=s['end'],velocity=60) for p,s in zip(seq,slots)]
            # Collect this entry in results.
            results.append(dict(notes=notes,cost=cost,relations=relations,slots=copy.deepcopy(slots)))
    return sorted(results,key=lambda d:(d['cost'],[n['pitch'] for n in d['notes']]))


def ensemble_check(draft, source, plan, phrase):
    """Risk screening, not an aesthetic score. Intended arrival may converge."""
    # Snapshot ids as a set.
    ids=set(plan['analysis']['foreground_note_ids'])
    # Collect the selected entries as foreground.
    foreground=[n for n in source['piece']['notes'] if n['id'] in ids]
    notes=draft['notes'];conflicts=[];parallel=0;intentional=[]
    # Process i, n from enumerate(notes).
    for i,n in enumerate(notes):
        # Process p from foreground.
        for p in foreground:
            # Use overlap to compute shared.
            shared=overlap(n['start'],n['end'],p['start'],p['end'])
            # Handle the case where shared > 0 and abs(n['pitch'] - p['pitch']) in (1, 2).
            if shared>0 and abs(n['pitch']-p['pitch']) in (1,2):
                if draft['slots'][i]['role']=='apex' and draft['relations'][i] in ('appoggiatura_resolved','suspension_resolved','neighbor_resolved'):
                    # Collect this entry in intentional.
                    intentional.append(dict(note_index=i,piano_note_id=p['id'],seconds=shared,kind='planned_resolved_tension_not_audition_approval'))
                    continue
                # Collect this entry in conflicts.
                conflicts.append(dict(note_index=i,piano_note_id=p['id'],seconds=shared,kind='foreground_close_sustain'))
            # Handle the case where shared > 0 and n['pitch'] == p['pitch'].
            if shared>0 and n['pitch']==p['pitch']:
                # Handle the case where draft['slots'][i]['role'] in ('apex', 'release').
                if draft['slots'][i]['role'] in ('apex','release'):
                    # Collect this entry in intentional.
                    intentional.append(dict(note_index=i,piano_note_id=p['id'],seconds=shared,kind='arrival_unison'))
                else:parallel+=shared
    # Total the values for sounding.
    sounding=sum(n['end']-n['start'] for n in notes)
    # Total the values for bad.
    bad=sum(c['seconds'] for c in conflicts)
    # Explicit veto budget, not a melody selection objective. Never reward
    # progressively higher registers. Reject/rewrite the whole rhythmic draft.
    accepted=bad<=sounding*.18 and parallel<=sounding*.35
    return dict(accepted=accepted,conflicts=conflicts,intentional_relations=intentional,unison_seconds=parallel,
                sounding_seconds=sounding,close_sustain_seconds=bad,
                intended_convergence_roles=['apex','release'],
                limitation='foreground uncertainty and musical judgement remain; thresholds are safety screens only')


# Group the state and operations for relationship phrase generator.
class RelationshipPhraseGenerator:
    name=VERSION

    # Generate.
    def generate(self, source, plan, *, cancel=None, progress=None, baseline=None):
        # Validate plan.
        validate_plan(plan,source)
        # Checkpoint.
        checkpoint(cancel,progress,'RP1：先写节奏骨架，再搜索整句与解决；合奏不合适则重写…')
        # Index the selected entries as by id.
        by_id={n['id']:n for n in source['piece']['notes']}
        # Collect the selected entries as motive.
        motive=[by_id[k] for k in plan['analysis']['motive_note_ids']]
        accepted=[];audit=[];mapping=[]
        # Process phrase from plan['phrases'].
        for phrase in plan['phrases']:
            # Skip this entry when phrase['relation'] == 'silence'.
            if phrase['relation']=='silence':continue
            chosen=None
            # Process revision from PARAMETERS['revisions'].
            for revision in PARAMETERS['revisions']:
                # Use rhythm draft to compute slots.
                slots=rhythm_draft(motive,phrase,revision)
                # Use search phrase to compute drafts.
                drafts=search_phrase(motive,slots,phrase,plan,cancel)
                # Snapshot attempt as a dict.
                attempt=dict(phrase_id=phrase['id'],revision=revision,slots=slots,candidates=len(drafts),checks=[])
                # Revise the entire candidate, never edit one offending pitch.
                for draft in drafts:
                    # Checkpoint.
                    checkpoint(cancel)
                    # Use ensemble check to compute check.
                    check=ensemble_check(draft,source,plan,phrase)
                    # Collect this entry in attempt['checks'].
                    attempt['checks'].append(dict(pitches=[n['pitch'] for n in draft['notes']],**check))
                    # Handle the case where check['accepted'].
                    if check['accepted']:
                        chosen=draft;break
                # Collect attempt in audit.
                audit.append(attempt)
                # Handle the case where chosen.
                if chosen:break
            # Handle the case where chosen.
            if chosen:
                # Process each n, s, relation.
                for n,s,relation in zip(chosen['notes'],chosen['slots'],chosen['relations']):
                    if accepted and s['role']=='cadence' and mapping[-1]['phrase_id']==phrase['id'] and accepted[-1]['pitch']==n['pitch']:
                        # Snapshot combined as a dict.
                        combined=dict(start=accepted[-1]['start'],end=n['end'])
                        # Handle the case where stable(n['pitch'], combined, plan['analysis']['harmony']).
                        if stable(n['pitch'],combined,plan['analysis']['harmony']):
                            accepted[-1]['end']=n['end']
                            mapping[-1]['tied_cadence_source_note_id']=s['source_note_id']
                            continue
                    # Collect this entry in mapping.
                    mapping.append(dict(note_index=len(accepted),phrase_id=phrase['id'],source_note_id=s['source_note_id'],
                        operation=s['role'],harmonic_relation=relation,relation=phrase['relation'],revision=revision))
                    # Collect n in accepted.
                    accepted.append(n)
        # Use read midi to compute , clock.
        _,clock=read_midi(base64.b64decode(source['midi_base64']))
        # Use next to compute channel.
        channel=next((c for c in range(16) if c!=9 and c not in clock.used_channels),None)
        # Handle a missing channel.
        if channel is None:raise ValueError('No free MIDI channel')
        # Combine the values for ident.
        ident='rp1-'+digest(canonical(plan))[:20]
        # Snapshot track as a dict.
        track=dict(id=ident+'-violin',name='RP1 generated violin (experimental)',role='countermelody',program=40,
            bank_msb=0,bank_lsb=0,channel=channel,is_drum=False,gain_db=-7.,pan=-.18,muted=False,
            range=copy.deepcopy(plan['register']),polyphony=1,articulation='sustained-gm',notes=accepted,
            controllers=[dict(time=plan['selection']['context_start'],number=11,value=70)])
        # Process i, n from enumerate(accepted).
        for i,n in enumerate(accepted):n['id']=track['id']+'-'+str(i);mapping[i]['note_id']=n['id']
        warnings=['RP1 symbolic phrase search, not learned AI. Music quality awaits listening.',
                  'Affect is an editorial intent, not an inferred or guaranteed emotional result.',
                  'Analysis review status: '+plan['analysis']['review']['status']]
        # Handle the case where no accepted.
        if not accepted:warnings.append('No whole phrase survived; piano preserved, violin omitted.')
        # Snapshot doc as a dict.
        doc=dict(schema='piano-climax-1',id=ident,revision=0,parent_revision=None,source=copy.deepcopy(source),
            selection=copy.deepcopy(plan['selection']),generator=VERSION,tracks=[track],
            mood=dict(requested='relation_plan',effective='unvalidated',basis='explicit musical intent; no label-to-register recipe'),
            analysis=copy.deepcopy(plan['analysis']),plan=copy.deepcopy(plan['phrases']),phrase_plan=copy.deepcopy(plan),
            plan_sha256=digest(canonical(plan)),parameters=copy.deepcopy(PARAMETERS),warnings=warnings,
            composition_trace=dict(attempts=audit,source_mapping=mapping,status='candidate' if accepted else 'abstain'))
        # Handle the case where baseline.
        if baseline:
            # Validate document.
            validate_document(baseline)
            # Reject this input when baseline['source']['midi_sha256'] != source['midi_sha256'].
            if baseline['source']['midi_sha256']!=source['midi_sha256']:raise ValueError('Baseline source mismatch')
            # Snapshot doc['baseline'] as a dict.
            doc['baseline']=dict(id=baseline['id'],revision=baseline['revision'],sha256=digest(canonical(baseline)))
        # Checkpoint.
        checkpoint(cancel)
        return validate_document(doc)
