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
PARAMETERS = dict(beam=96, max_leap=7, gate=.93, seed=0,
                  revisions=['develop', 'liquidate', 'breathe'])


def validate_plan(plan, source, start=None, end=None):
    if plan.get('schema') != SCHEMA:
        raise ValueError('Not an RP1 relationship plan')
    for key in ('midi_sha256', 'piece_sha256'):
        if plan.get('source_'+key) != source[key]:
            raise ValueError('Relationship plan/source mismatch')
    if digest(canonical(source['piece'])) != source['piece_sha256']:
        raise ValueError('Source analysis changed')
    a = plan['analysis']
    if plan['analysis_sha256'] != digest(canonical(a)):
        raise ValueError('Analysis changed after relationship planning')
    if not a.get('review', {}).get('basis'):
        raise ValueError('Analysis needs review provenance')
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
    for h in cells:
        if not all(number(h[k]) for k in ('start', 'end')) or h['start'] < last-1e-6 or h['end'] <= h['start']:
            raise ValueError('Overlapping/unordered harmonic analysis')
        if not h['pitch_classes'] or any(type(p) is not int or not 0 <= p < 12 for p in h['pitch_classes']):
            raise ValueError('Unknown/invalid harmonic content')
        last = h['end']
    last_end = scope['start']
    for phrase in plan['phrases']:
        if 'notes' in phrase or 'pitches' in phrase:
            raise ValueError('A relation plan must not contain a violin answer')
        if phrase['relation'] not in ('extend', 'answer', 'silence'):
            raise ValueError('Unsupported relation')
        if phrase['tension'] not in ('delayed_resolution', 'settled'):
            raise ValueError('Unsupported tension treatment')
        if phrase['direction'] not in ('arch', 'descending'):
            raise ValueError('Unsupported phrase direction')
        times = [phrase[k] for k in ('extend_entry', 'answer_entry', 'apex', 'release', 'end')]
        if not all(number(t) for t in times) or not last_end <= times[0] < times[1] < times[2] < times[3] < times[4] <= scope['end']:
            raise ValueError('Invalid relation anchors')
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
    iois = [b['start']-a['start'] for a, b in zip(motive, motive[1:])]
    weights = iois[:3] if phrase['relation'] == 'answer' else iois[-3:]
    head_end = entry+(apex-entry)*.52
    head = [entry]
    for w in weights[:-1]:
        head.append(head[-1]+w/sum(weights)*(head_end-entry))
    # Neither relation is a uniform transform of a complete source fragment.
    development = head_end+(apex-head_end)*.30
    if revision == 'breathe':
        head = head[:2]
        development = head_end+(apex-head_end)*.55
    middle = [development]
    if revision == 'develop':
        middle.append(development+(apex-development)*iois[-1]/(iois[-1]+iois[0]))
    times = head+middle+[apex, release]
    # A short tail return after release; liquidate removes this flourish entirely.
    if revision == 'develop':
        times.append(release+(end-release)*.40)
    roles = ['head']*len(head)+['development']*len(middle)+['apex','release']
    if len(times)>len(roles): roles.append('cadence')
    slots=[]
    for i,(t,role) in enumerate(zip(times,roles)):
        next_t=times[i+1] if i+1<len(times) else end
        finish=t+(next_t-t)*PARAMETERS['gate']
        if i==len(head)-1: finish=min(finish,head_end)
        slots.append(dict(start=t,end=finish,role=role,source_note_id=motive[min(i,len(motive)-1)]['id']))
    return slots


def stable(pitch, slot, harmony):
    cells=[h for h in harmony if overlap(slot['start'],slot['end'],h['start'],h['end'])>1e-7]
    covered=sum(overlap(slot['start'],slot['end'],h['start'],h['end']) for h in cells)
    return bool(cells) and covered >= slot['end']-slot['start']-1e-6 and all(pitch%12 in h['pitch_classes'] for h in cells)


def note_relation(seq, slots, i, harmony, tension):
    p=seq[i]
    coverage=sum(overlap(slots[i]['start'],slots[i]['end'],h['start'],h['end']) for h in harmony)
    if coverage < slots[i]['end']-slots[i]['start']-1e-6:return None
    if stable(p,slots[i],harmony):
        return 'stable_across_span'
    if i==0 or i+1>=len(seq): return None
    prev,nxt=seq[i-1],seq[i+1]
    if not stable(nxt,slots[i+1],harmony): return None
    left,right=p-prev,nxt-p
    if slots[i]['role']=='apex' and tension=='delayed_resolution':
        if not -2<=right<0:return None
        if prev==p and stable(prev,slots[i-1],harmony):return 'suspension_resolved'
        if prev==nxt and 0<abs(left)<=2:return 'neighbor_resolved'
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
    for h in harmony:
        if overlap(slots[0]['start'],phrase['end'],h['start'],h['end'])>0:
            vocabulary.update(h['pitch_classes'])
    pool=[p for p in range(low,high+1) if p%12 in vocabulary]
    source_intervals=[b['pitch']-a['pitch'] for a,b in zip(motive,motive[1:])]
    intervals=source_intervals if phrase['relation']=='answer' else source_intervals[-2:]
    center=(low+high)/2
    # Arch is bounded within one planned tessitura, not an obligatory octave lift.
    desired=[]
    for s in slots:
        if phrase['direction']=='descending':
            y=center+2-4*(s['start']-slots[0]['start'])/(phrase['end']-slots[0]['start'])
        elif s['start']<=phrase['apex']:
            y=center-2+4*(s['start']-slots[0]['start'])/(phrase['apex']-slots[0]['start'])
        else:
            y=center+2-5*(s['start']-phrase['apex'])/(phrase['end']-phrase['apex'])
        desired.append(y)
    beam=[(0.,[])]
    for i,slot in enumerate(slots):
        checkpoint(cancel)
        expanded=[]
        for cost,seq in beam:
            for p in pool:
                leap=p-seq[-1] if seq else 0
                if seq and abs(leap)>PARAMETERS['max_leap']: continue
                if i and slot['role']=='head':
                    delta=intervals[(i-1)%len(intervals)]
                    if (delta>0 and leap<=0) or (delta<0 and leap>=0) or (delta==0 and leap!=0):continue
                if slot['role'] in ('release','cadence') and not stable(p,slot,harmony):continue
                if slot['role']=='apex' and phrase['tension']=='delayed_resolution' and stable(p,slot,harmony):continue
                new=seq+[p]
                if i and note_relation(new,slots,i-1,harmony,phrase['tension']) is None:continue
                c=cost+abs(p-desired[i])*.55+max(0,abs(leap)-2)*.7
                if seq and leap==0:c+=1.3
                if i and slot['role']=='head':c+=abs(leap-intervals[(i-1)%len(intervals)])*1.6
                expanded.append((c,new))
        # Diverse final two pitches keep pending resolutions from being pruned
        # by many nearly identical prefixes with the same harmonic obligation.
        expanded.sort(key=lambda x:(x[0],x[1]))
        counts={};by_opening={}
        for candidate in expanded:
            key=(candidate[1][0],*candidate[1][-2:])
            if counts.get(key,0)>=2:continue
            counts[key]=counts.get(key,0)+1
            by_opening.setdefault(candidate[1][0],[]).append(candidate)
        # An opening has consequences for ensemble balance even after paths
        # share their last two pitches. Retain opening diversity, rather than
        # pruning all later-compatible phrases before the ensemble pass.
        beam=[]
        for rank in range(PARAMETERS['beam']):
            layer=sorted((v[rank] for v in by_opening.values() if len(v)>rank),key=lambda x:(x[0],x[1]))
            beam.extend(layer[:PARAMETERS['beam']-len(beam)])
            if not layer or len(beam)>=PARAMETERS['beam']:break
        if not beam:return []
    results=[]
    for cost,seq in beam:
        if len(set(seq))<3:continue
        relations=[note_relation(seq,slots,i,harmony,phrase['tension']) for i in range(len(seq))]
        if all(relations):
            notes=[dict(pitch=p,start=s['start'],end=s['end'],velocity=60) for p,s in zip(seq,slots)]
            results.append(dict(notes=notes,cost=cost,relations=relations,slots=copy.deepcopy(slots)))
    return sorted(results,key=lambda d:(d['cost'],[n['pitch'] for n in d['notes']]))


def ensemble_check(draft, source, plan, phrase):
    """Risk screening, not an aesthetic score. Intended arrival may converge."""
    ids=set(plan['analysis']['foreground_note_ids'])
    foreground=[n for n in source['piece']['notes'] if n['id'] in ids]
    notes=draft['notes'];conflicts=[];parallel=0;intentional=[]
    for i,n in enumerate(notes):
        for p in foreground:
            shared=overlap(n['start'],n['end'],p['start'],p['end'])
            if shared>0 and abs(n['pitch']-p['pitch']) in (1,2):
                if draft['slots'][i]['role']=='apex' and draft['relations'][i] in ('appoggiatura_resolved','suspension_resolved','neighbor_resolved'):
                    intentional.append(dict(note_index=i,piano_note_id=p['id'],seconds=shared,kind='planned_resolved_tension_not_audition_approval'))
                    continue
                conflicts.append(dict(note_index=i,piano_note_id=p['id'],seconds=shared,kind='foreground_close_sustain'))
            if shared>0 and n['pitch']==p['pitch']:
                if draft['slots'][i]['role'] in ('apex','release'):
                    intentional.append(dict(note_index=i,piano_note_id=p['id'],seconds=shared,kind='arrival_unison'))
                else:parallel+=shared
    sounding=sum(n['end']-n['start'] for n in notes)
    bad=sum(c['seconds'] for c in conflicts)
    # Explicit veto budget, not a melody selection objective. Never reward
    # progressively higher registers. Reject/rewrite the whole rhythmic draft.
    accepted=bad<=sounding*.18 and parallel<=sounding*.35
    return dict(accepted=accepted,conflicts=conflicts,intentional_relations=intentional,unison_seconds=parallel,
                sounding_seconds=sounding,close_sustain_seconds=bad,
                intended_convergence_roles=['apex','release'],
                limitation='foreground uncertainty and musical judgement remain; thresholds are safety screens only')


class RelationshipPhraseGenerator:
    name=VERSION

    def generate(self, source, plan, *, cancel=None, progress=None, baseline=None):
        validate_plan(plan,source)
        checkpoint(cancel,progress,'RP1：先写节奏骨架，再搜索整句与解决；合奏不合适则重写…')
        by_id={n['id']:n for n in source['piece']['notes']}
        motive=[by_id[k] for k in plan['analysis']['motive_note_ids']]
        accepted=[];audit=[];mapping=[]
        for phrase in plan['phrases']:
            if phrase['relation']=='silence':continue
            chosen=None
            for revision in PARAMETERS['revisions']:
                slots=rhythm_draft(motive,phrase,revision)
                drafts=search_phrase(motive,slots,phrase,plan,cancel)
                attempt=dict(phrase_id=phrase['id'],revision=revision,slots=slots,candidates=len(drafts),checks=[])
                # Revise the entire candidate, never edit one offending pitch.
                for draft in drafts:
                    checkpoint(cancel)
                    check=ensemble_check(draft,source,plan,phrase)
                    attempt['checks'].append(dict(pitches=[n['pitch'] for n in draft['notes']],**check))
                    if check['accepted']:
                        chosen=draft;break
                audit.append(attempt)
                if chosen:break
            if chosen:
                for n,s,relation in zip(chosen['notes'],chosen['slots'],chosen['relations']):
                    if accepted and s['role']=='cadence' and mapping[-1]['phrase_id']==phrase['id'] and accepted[-1]['pitch']==n['pitch']:
                        combined=dict(start=accepted[-1]['start'],end=n['end'])
                        if stable(n['pitch'],combined,plan['analysis']['harmony']):
                            accepted[-1]['end']=n['end']
                            mapping[-1]['tied_cadence_source_note_id']=s['source_note_id']
                            continue
                    mapping.append(dict(note_index=len(accepted),phrase_id=phrase['id'],source_note_id=s['source_note_id'],
                        operation=s['role'],harmonic_relation=relation,relation=phrase['relation'],revision=revision))
                    accepted.append(n)
        _,clock=read_midi(base64.b64decode(source['midi_base64']))
        channel=next((c for c in range(16) if c!=9 and c not in clock.used_channels),None)
        if channel is None:raise ValueError('No free MIDI channel')
        ident='rp1-'+digest(canonical(plan))[:20]
        track=dict(id=ident+'-violin',name='RP1 generated violin (experimental)',role='countermelody',program=40,
            bank_msb=0,bank_lsb=0,channel=channel,is_drum=False,gain_db=-7.,pan=-.18,muted=False,
            range=copy.deepcopy(plan['register']),polyphony=1,articulation='sustained-gm',notes=accepted,
            controllers=[dict(time=plan['selection']['context_start'],number=11,value=70)])
        for i,n in enumerate(accepted):n['id']=track['id']+'-'+str(i);mapping[i]['note_id']=n['id']
        warnings=['RP1 symbolic phrase search, not learned AI. Music quality awaits listening.',
                  'Affect is an editorial intent, not an inferred or guaranteed emotional result.',
                  'Analysis review status: '+plan['analysis']['review']['status']]
        if not accepted:warnings.append('No whole phrase survived; piano preserved, violin omitted.')
        doc=dict(schema='piano-climax-1',id=ident,revision=0,parent_revision=None,source=copy.deepcopy(source),
            selection=copy.deepcopy(plan['selection']),generator=VERSION,tracks=[track],
            mood=dict(requested='relation_plan',effective='unvalidated',basis='explicit musical intent; no label-to-register recipe'),
            analysis=copy.deepcopy(plan['analysis']),plan=copy.deepcopy(plan['phrases']),phrase_plan=copy.deepcopy(plan),
            plan_sha256=digest(canonical(plan)),parameters=copy.deepcopy(PARAMETERS),warnings=warnings,
            composition_trace=dict(attempts=audit,source_mapping=mapping,status='candidate' if accepted else 'abstain'))
        if baseline:
            validate_document(baseline)
            if baseline['source']['midi_sha256']!=source['midi_sha256']:raise ValueError('Baseline source mismatch')
            doc['baseline']=dict(id=baseline['id'],revision=baseline['revision'],sha256=digest(canonical(baseline)))
        checkpoint(cancel)
        return validate_document(doc)
