"""Reviewed phrase-plan string repair. No model, automatic emotion or motif claim."""
import base64
import copy
import itertools
import math
import uuid

from .climax import SCHEMA, checkpoint, number, validate_document
from .climax_midi import canonical, digest, read_midi


def validate_plan(plan, source, start=None, end=None):
    if plan.get('schema') != 'climax-string-plan-1':
        raise ValueError('Invalid string phrase plan')
    if plan.get('source_midi_sha256') != source['midi_sha256'] or plan.get('source_piece_sha256') != source['piece_sha256']:
        raise ValueError('Phrase plan belongs to a different piano version')
    review=plan.get('review',{})
    if not review.get('evidence') or not (review.get('status')=='user_confirmed' or
            (review.get('status')=='provisional_audition' and review.get('generation_authorized') is True)):
        raise ValueError('请先确认计划，或明确授权候选短段试听；不能自动把候选当作已确认')
    scope=plan['selection']
    a,b,lo,hi=(scope[k] for k in ('start','end','context_start','context_end'))
    if not all(number(v) for v in (a,b,lo,hi,plan['apex'])) or not 0<=lo<=a< b<=hi<=source['piece']['duration_seconds']:
        raise ValueError('Invalid phrase plan scope')
    if not a<=plan['apex']<=b or (start is not None and abs(a-start)>1e-6) or (end is not None and abs(b-end)>1e-6):
        raise ValueError('选区与已确认计划不同，请重新确认计划，不自动拉伸')
    harmony=plan['harmony']
    last=lo
    for h in harmony:
        if not all(number(h[k]) for k in ('start','end')) or abs(h['start']-last)>1e-6 or not h['start']<h['end']<=hi:
            raise ValueError('Harmony must cover context without gaps/overlaps')
        if (not h['pcs'] and h.get('status')!='unknown') or any(type(p) is not int or not 0<=p<=11 for p in h['pcs']):
            raise ValueError('Invalid harmonic pitch classes')
        last=h['end']
    if abs(last-hi)>1e-6:
        raise ValueError('Incomplete harmonic timeline')
    last=lo
    for p in plan['phrases']:
        if not all(number(p[k]) for k in ('start','end')) or not last<=p['start']<p['end']<=hi:
            raise ValueError('Phrase intervals overlap or escape context')
        last=p['end']
        if not p.get('role') or not p.get('entry_reason') or not p.get('exit_reason'):
            raise ValueError('Missing phrase purpose/entry/exit evidence')
        low,high=p['range']
        if type(low) is not int or type(high) is not int or not 55<=low<high<=84:
            raise ValueError('Invalid string register')
        if not p['stages']:
            raise ValueError('Phrase needs planned stages')
        last_stage=p['start']
        for s in p['stages']:
            if not all(number(s[k]) for k in ('start','end','target')) or abs(s['start']-last_stage)>1e-6 or not s['start']<s['end']<=p['end']:
                raise ValueError('Stages must partition phrase')
            if s['voices'] not in (1,2) or type(s['voices']) is not int or not low<=s['target']<=high:
                raise ValueError('Invalid planned voice count/target')
            if type(s['velocity']) is not int or not 22<=s['velocity']<=85:
                raise ValueError('Invalid phrase velocity')
            last_stage=s['end']
        if abs(last_stage-p['end'])>1e-6:
            raise ValueError('Stage coverage incomplete')
        points=p['expression']
        if len(points)<2 or points[0]['time']!=p['start'] or points[-1]['time']!=p['end']:
            raise ValueError('Expression must cover the phrase')
        prev=-1
        for point in points:
            if not number(point['time']) or not p['start']<=point['time']<=p['end'] or point['time']<=prev or type(point['value']) is not int or not 0<=point['value']<=127:
                raise ValueError('Invalid phrase expression anchor')
            prev=point['time']
    if not any(p['start']<=plan['apex']<p['end'] for p in plan['phrases']):
        raise ValueError('Apex must lie in a sounding phrase')
    if not any(s.get('label')=='apex' and abs(s['start']-plan['apex'])<1e-6
               for p in plan['phrases'] for s in p['stages']):
        raise ValueError('Apex must be an actual planned stage transition')
    guard=plan.get('release_guard_seconds',0.)
    if not number(guard) or not 0<=guard<=1:
        raise ValueError('Invalid measured release guard')
    for rest in plan['rests']:
        if not all(number(rest[k]) for k in ('start','end')) or not lo<=rest['start']<rest['end']<=hi:
            raise ValueError('Invalid planned rest')
        if any(overlap(rest['start'],rest['end'],p['start'],p['end'])>1e-7 for p in plan['phrases']):
            raise ValueError('Rest overlaps sounding phrase')
    ids={n['id'] for n in source['piece']['notes']}
    if not set(plan.get('melody_note_ids',[]))<=ids:
        raise ValueError('Invalid melody references')
    return plan


def overlap(a,b,c,d):
    return max(0.,min(b,d)-max(a,c))


def _voicing_cost(voicing, cell, notes, melody_ids):
    a,b,stage=cell['start'],cell['end'],cell['stage']
    duration=b-a
    cost=sum(abs(p-(stage['target']+(i-(len(voicing)-1)/2)*7))*.32 for i,p in enumerate(voicing))
    for p in voicing:
        for n in notes:
            weight=overlap(a,b,n['start'],n['end'])/duration
            if not weight:
                continue
            distance=abs(p-n['pitch'])
            # Confirmed melody first; otherwise simultaneous sustained piano is
            # collision evidence, not a declaration that its highest note is melody.
            if n['id'] in melody_ids:
                cost+=weight*(16 if distance<=2 else 4 if distance<=5 else 0)
            else:
                cost+=weight*(5 if distance<=1 else 0)*(n['velocity']/80)
            if p<62 and n['pitch']<62 and distance<5:
                cost+=weight*3
    return cost*duration


def _transition(left,right):
    shared=set(left)&set(right)
    moving_left=[p for p in left if p not in shared]
    moving_right=[p for p in right if p not in shared]
    if moving_left and moving_right:
        travel=min(sum(abs(a-b) for a,b in zip(moving_left,perm)) for perm in itertools.permutations(moving_right))
        if any(min(abs(p-q) for q in left)>7 for p in moving_right):
            return math.inf
    else:
        travel=0
    return travel*1.5+len(moving_right)*3+len(moving_left)*2-len(shared)*2


def _phrase_path(phrase, harmony, notes, melody_ids, cancel):
    boundaries={phrase['start'],phrase['end']}
    boundaries.update(h[k] for h in harmony for k in ('start','end') if phrase['start']<h[k]<phrase['end'])
    boundaries.update(s[k] for s in phrase['stages'] for k in ('start','end'))
    cells=[]
    times=sorted(boundaries)
    for a,b in zip(times,times[1:]):
        stage=next(s for s in phrase['stages'] if s['start']<=a<s['end'])
        h=next(h for h in harmony if h['start']<=a<h['end'])
        pool=[p for p in range(phrase['range'][0],phrase['range'][1]+1) if p%12 in h['pcs']]
        options=[v for v in itertools.combinations(pool,stage['voices']) if len(v)==1 or 5<=v[-1]-v[0]<=12]
        if not options:
            raise ValueError('计划音域内没有合适的和声配置，请调整计划')
        cells.append(dict(start=a,end=b,stage=stage,options=options,harmony=h['label']))
    # Whole-phrase dynamic program, not greedy per-window hopping.
    scores,paths={},{}
    for cell in cells:
        checkpoint(cancel)
        next_scores,next_paths={},{}
        for option in cell['options']:
            local=_voicing_cost(option,cell,notes,melody_ids)
            if not scores:
                next_scores[option],next_paths[option]=local,[option]
            else:
                previous=min(scores,key=lambda v:scores[v]+_transition(v,option))
                value=scores[previous]+_transition(previous,option)+local
                if math.isfinite(value):
                    next_scores[option],next_paths[option]=value,paths[previous]+[option]
        if not next_scores:
            raise ValueError('乐句无法在平稳连接约束内实现；请调整音域或休止')
        scores,paths=next_scores,next_paths
    best=min(scores,key=lambda v:(scores[v],v))
    return cells,paths[best]


def _expression_events(phrase):
    # Encode integer CC crossings of the planned phrase envelope, not a
    # periodic LFO or an arbitrary fixed-interval crescendo.
    result=[]
    for left,right in zip(phrase['expression'],phrase['expression'][1:]):
        steps=max(1,abs(right['value']-left['value']))
        for i in range(steps):
            fraction=i/steps
            t=left['time']+(right['time']-left['time'])*fraction
            value=round(left['value']+(right['value']-left['value'])*fraction)
            if not result or value!=result[-1]['value']:
                result.append(dict(time=t,number=11,value=value))
    result.append(dict(time=phrase['end'],number=11,value=phrase['expression'][-1]['value']))
    return result


class PhraseStringGenerator:
    name='reviewed_phrase_strings_v2'

    def generate(self, source, plan, *, cancel=None, progress=None, baseline=None):
        checkpoint(cancel,progress,'校验已授权的候选/确认乐句计划…')
        validate_plan(plan,source)
        _,clock=read_midi(base64.b64decode(source['midi_base64']))
        channel=next((c for c in range(16) if c!=9 and c not in clock.used_channels),None)
        if channel is None:
            raise ValueError('No free MIDI channel')
        ident='climax-'+uuid.uuid4().hex
        track=dict(id=ident+'-strings',name='Phrase strings',role='harmonic_support',program=48,
                   bank_msb=0,bank_lsb=0,channel=channel,is_drum=False,gain_db=-7.,pan=-.18,
                   muted=False,range=[55,84],polyphony=2,articulation='sustained-gm',notes=[],controllers=[])
        # Freeze the actual plan before solving. No post-hoc phase labels.
        doc=dict(schema=SCHEMA,id=ident,revision=0,parent_revision=None,source=copy.deepcopy(source),
                 selection=copy.deepcopy(plan['selection']),generator=self.name,
                 mood=dict(requested='warm',effective='warm',basis=plan['intent']),
                 phrase_plan=copy.deepcopy(plan),plan_sha256=digest(canonical(plan)),
                 analysis=dict(review=copy.deepcopy(plan['review']),confidence=None,
                               timing=copy.deepcopy(plan['timing']),harmony=copy.deepcopy(plan['harmony'])),
                 tracks=[track],plan=copy.deepcopy(plan['phrases']),warnings=[
                     '已授权乐句计划+全乐句规则优化；没有模型推理，音乐听验仍待完成。',
                     '没有副旋律/动机发展/真实连奏或新音源；只用同一GM弦乐预置。'])
        if baseline:
            validate_document(baseline)
            if baseline['source']['midi_sha256']!=source['midi_sha256']:
                raise ValueError('Baseline/source mismatch')
            doc['baseline']=dict(id=baseline['id'],revision=baseline['revision'],sha256=digest(canonical(baseline)))
        traces=[]
        for phrase in plan['phrases']:
            checkpoint(cancel,progress,'保留共同音并求解整句连接…')
            cells,path=_phrase_path(phrase,plan['harmony'],source['piece']['notes'],set(plan.get('melody_note_ids',[])),cancel)
            active={}
            for cell,voicing in zip(cells,path):
                a,b=cell['start'],cell['end']
                for pitch in list(active):
                    if pitch not in voicing:
                        del active[pitch]
                for pitch in voicing:
                    if pitch in active:
                        active[pitch]['end']=b  # tie: keep sounding, no note-on
                    else:
                        note=dict(id=track['id']+'-n'+str(len(track['notes'])),pitch=pitch,start=a,end=b,
                                  velocity=cell['stage']['velocity'])
                        track['notes'].append(note)
                        active[pitch]=note
                traces.append(dict(phrase=phrase['id'],start=a,end=b,pitches=list(voicing),harmony=cell['harmony']))
            track['controllers'].extend(_expression_events(phrase))
        # Retained common tones stay one note; changed/ending notes release early
        # according to the measured preset tail, not a fixed onset delay.
        guard=plan.get('release_guard_seconds',0.)
        for n in track['notes']:
            if n['end']-n['start']<=guard+.15:
                raise ValueError('Planned note too short for the measured release guard')
            n['end']-=guard
        # Check sounding notes plus the measured -20dB release horizon. Very
        # quiet tails below that horizon are disclosed, not called silence.
        for n in track['notes']:
            for h in plan['harmony']:
                if overlap(n['start'],n['end']+guard,h['start'],h['end'])>1e-7 and n['pitch']%12 not in h['pcs']:
                    raise ValueError('Sustained note escapes reviewed harmonic support')
        doc['generation_trace']=traces
        checkpoint(cancel,progress,'检查原钢琴、持续和声、休止及MIDI边界…')
        return validate_document(doc)
