"""Source-bound editorial counter-melody plans, not a learned composition model.

The score is an input, including motive provenance, dialogue and resolutions.
This intentionally does not pretend a single-piece composition is an automatic
melody separator or a general-purpose orchestration algorithm.
"""
import base64
import copy
import uuid

from .climax import SCHEMA, checkpoint, number, validate_document
from .climax_midi import canonical, digest, read_midi
from .climax_phrase import _expression_events, overlap

PLAN_SCHEMA = 'climax-countermelody-plan-1'


# Validate plan.
def validate_plan(plan, source, start=None, end=None):
    # Reject this input when plan.get('schema') != PLAN_SCHEMA.
    if plan.get('schema') != PLAN_SCHEMA:
        raise ValueError('Invalid counter-melody plan')
    if any(plan.get('source_'+k) != source[k] for k in ('midi_sha256', 'piece_sha256')):
        raise ValueError('Counter-melody plan belongs to a different piano version')
    # Look up 'review' on plan for review.
    review = plan.get('review', {})
    if review.get('status') != 'provisional_audition' or review.get('generation_authorized') is not True or not review.get('evidence'):
        raise ValueError('An explicitly authorized provisional audition is required')
    scope = plan['selection']
    a,b,lo,hi = (scope[k] for k in ('start','end','context_start','context_end'))
    if not all(number(v) for v in (a,b,lo,hi,plan['apex'])) or not 0 <= lo <= a < b <= hi <= source['piece']['duration_seconds']:
        raise ValueError('Invalid counter-melody scope')
    if not a <= plan['apex'] <= b or (start is not None and abs(start-a)>1e-6) or (end is not None and abs(end-b)>1e-6):
        raise ValueError('Selection differs from the source-bound plan; no automatic stretching')
    # Index the selected entries as originals.
    originals = {n['id']: n for n in source['piece']['notes']}
    # Index the selected entries as motives.
    motives = {m['id']: m for m in plan['motives']}
    # Reject this input when not motives or len(motives) != len(plan['motives']).
    if not motives or len(motives) != len(plan['motives']):
        raise ValueError('Missing or duplicate motive identity')
    # Process m from motives.values().
    for m in motives.values():
        refs = m['source_notes']
        if len(refs)<3 or not m.get('interpretation') or not m.get('uncertainty'):
            raise ValueError('Motive needs a musical explanation and uncertainty')
        # Process ref from refs.
        for ref in refs:
            # Look up ref['id'] on originals for original.
            original = originals.get(ref['id'])
            if original is None or original['pitch']!=ref['pitch'] or abs(original['start']-ref['start'])>1e-6:
                raise ValueError('Motive provenance does not match the source')
    harmony = plan['harmony']
    last = lo
    # Process h from harmony.
    for h in harmony:
        if not all(number(h[k]) for k in ('start','end')) or abs(h['start']-last)>1e-6 or not h['start']<h['end']<=hi:
            raise ValueError('Harmony must cover the context')
        # Reject this input when any((type(p) is not int or not 0 <= p < 12 for p in h['pcs'])).
        if any(type(p) is not int or not 0<=p<12 for p in h['pcs']):
            raise ValueError('Invalid harmonic pitch classes')
        last=h['end']
    # Reject this input when abs(last - hi) > 1e-06.
    if abs(last-hi)>1e-6:
        raise ValueError('Incomplete harmony context')
    events=[]
    last=lo
    # Process phrase from plan['phrases'].
    for phrase in plan['phrases']:
        if not all(number(phrase[k]) for k in ('start','end')) or not last<=phrase['start']<phrase['end']<=hi:
            raise ValueError('Invalid phrase boundary')
        last=phrase['end']
        if not all(phrase.get(k) for k in ('role','piano_role','entry_reason','exit_reason','contour','transformation')):
            raise ValueError('Missing phrase/dialogue plan')
        # Reject this input when phrase['motive_id'] not in motives.
        if phrase['motive_id'] not in motives:
            raise ValueError('Unknown motive')
        previous=phrase['start']
        # Process event from phrase['events'].
        for event in phrase['events']:
            if not all(number(event[k]) for k in ('start','end')) or not previous<=event['start']<event['end']<=phrase['end']:
                raise ValueError('Monophonic score overlaps or escapes phrase')
            if type(event['pitch']) is not int or not 67<=event['pitch']<=88 or type(event['velocity']) is not int or not 25<=event['velocity']<=85:
                raise ValueError('Invalid violin pitch/velocity')
            # Reject this input when not event.get('reason') or not event.get('timing_basis').
            if not event.get('reason') or not event.get('timing_basis'):
                raise ValueError('Every event needs a musical and timing reason')
            previous=event['end']
            # Collect event in events.
            events.append(event)
        points=phrase['expression']
        if len(points)<2 or points[0]['time']!=phrase['start'] or points[-1]['time']!=phrase['end']:
            raise ValueError('Expression must cover phrase')
        previous=-1
        # Process pt from points.
        for pt in points:
            if not number(pt['time']) or not phrase['start']<=pt['time']<=phrase['end'] or pt['time']<=previous or type(pt['value']) is not int or not 0<=pt['value']<=127:
                raise ValueError('Invalid expression anchor')
            previous=pt['time']
    # Index the selected entries as by id.
    by_id={e['id']: e for e in events}
    # Reject this input when not events or len(by_id) != len(events).
    if not events or len(by_id)!=len(events):
        raise ValueError('Missing or duplicate score identity')
    if not any(abs(e['start']-plan['apex'])<1e-6 and e.get('function')=='apex' for e in events):
        raise ValueError('Apex must be an actual score event')
    # Process i, e from enumerate(events).
    for i,e in enumerate(events):
        # Reject this input when i and abs(e['pitch'] - events[i - 1]['pitch']) > 7.
        if i and abs(e['pitch']-events[i-1]['pitch'])>7:
            raise ValueError('Unplanned large melodic leap')
        # Inspect the entire written duration, not only the attack. Non-chord
        # tones are legal, but must carry an explicit, verifiable resolution.
        dissonant=[h for h in harmony if overlap(e['start'],e['end'],h['start'],h['end']) and e['pitch']%12 not in h['pcs']]
        # Reject this input when any((not h['pcs'] for h in dissonant)).
        if any(not h['pcs'] for h in dissonant):
            raise ValueError('Do not invent notes in unknown harmony')
        # Handle the case where dissonant.
        if dissonant:
            # Look up 'resolution' on e for resolution.
            resolution=e.get('resolution',{})
            # Handle the case where resolution.get('type') == 'anticipation'.
            if resolution.get('type')=='anticipation':
                # Look up 'time' on resolution for t.
                t=resolution.get('time')
                if not number(t) or not e['start']<t<e['end'] or not any(h['start']<=t<h['end'] and e['pitch']%12 in h['pcs'] for h in harmony):
                    raise ValueError('Anticipation must resolve into its actual harmony while held')
            elif resolution.get('type') in ('neighbor','passing'):
                # Look up resolution.get('target') on by id for target.
                target=by_id.get(resolution.get('target'))
                if target is None or i+1>=len(events) or target is not events[i+1] or not 0<abs(target['pitch']-e['pitch'])<=2 or target['start']-e['end']>.25:
                    raise ValueError('Non-chord tone needs the next stepwise resolution')
                if not any(h['start']<=target['start']<h['end'] and target['pitch']%12 in h['pcs'] for h in harmony) and target.get('resolution',{}).get('type')!='anticipation':
                    raise ValueError('Resolution target is not stable or a documented anticipation')
                # Reject this input when not i or abs(events[i - 1]['pitch'] - e['pitch']) > 2.
                if not i or abs(events[i-1]['pitch']-e['pitch'])>2:
                    raise ValueError('Neighbor/passing tone lacks stepwise preparation')
                if resolution['type']=='neighbor' and events[i-1]['pitch']!=target['pitch']:
                    raise ValueError('Neighbor must return to its prepared pitch')
            else:
                raise ValueError('Unexplained sustained non-chord tone')
    # Process rest from plan['rests'].
    for rest in plan['rests']:
        if not all(number(rest[k]) for k in ('start','end')) or not lo<=rest['start']<rest['end']<=hi or not rest.get('reason'):
            raise ValueError('Invalid breath/rest')
        if any(overlap(rest['start'],rest['end'],e['start'],e['end']) for e in events):
            raise ValueError('Rest overlaps a written note')
    return plan


# Group the state and operations for countermelody generator.
class CountermelodyGenerator:
    name='source_motive_editorial_countermelody_v1'

    # Generate.
    def generate(self, source, plan, *, cancel=None, progress=None, baseline=None):
        # Checkpoint.
        checkpoint(cancel,progress,'校验动机来源、钢琴对话与非和弦音解决…')
        # Validate plan.
        validate_plan(plan,source)
        # Use read midi to compute , clock.
        _,clock=read_midi(base64.b64decode(source['midi_base64']))
        # Use next to compute channel.
        channel=next((c for c in range(16) if c!=9 and c not in clock.used_channels),None)
        # Handle a missing channel.
        if channel is None:
            raise ValueError('No free MIDI channel')
        # Combine the values for ident.
        ident='climax-'+uuid.uuid4().hex
        # Snapshot track as a dict.
        track=dict(id=ident+'-violin',name='Motive violin',role='countermelody',program=40,
                   bank_msb=0,bank_lsb=0,channel=channel,is_drum=False,gain_db=-7.,pan=-.18,
                   muted=False,range=[67,88],polyphony=1,articulation='sustained-gm',notes=[],controllers=[])
        # Snapshot doc as a dict.
        doc=dict(schema=SCHEMA,id=ident,revision=0,parent_revision=None,source=copy.deepcopy(source),
                 selection=copy.deepcopy(plan['selection']),generator=self.name,
                 mood=dict(requested='tender',effective='tender',basis=plan['intent']),
                 phrase_plan=copy.deepcopy(plan),plan_sha256=digest(canonical(plan)),
                 analysis=dict(review=copy.deepcopy(plan['review']),timing=copy.deepcopy(plan['timing']),
                               harmony=copy.deepcopy(plan['harmony']),motives=copy.deepcopy(plan['motives'])),
                 tracks=[track],plan=copy.deepcopy(plan['phrases']),warnings=[
                     '单曲人工设计的动机/对话乐谱，规则编译；没有模型推理或自动情绪识别。',
                     '旋律与和声均为待试听解释；GM小提琴不是实录，不声称真实连奏、动态层或弓法。'])
        # Handle the case where baseline.
        if baseline:
            # Validate document.
            validate_document(baseline)
            # Reject this input when baseline['source']['midi_sha256'] != source['midi_sha256'].
            if baseline['source']['midi_sha256']!=source['midi_sha256']:
                raise ValueError('Baseline/source mismatch')
            # Snapshot doc['baseline'] as a dict.
            doc['baseline']=dict(id=baseline['id'],revision=baseline['revision'],sha256=digest(canonical(baseline)))
        # Process phrase from plan['phrases'].
        for phrase in plan['phrases']:
            # Checkpoint.
            checkpoint(cancel,progress,'按已写乐句生成小提琴：'+phrase['id'])
            # Process event from phrase['events'].
            for event in phrase['events']:
                # Collect this entry in track['notes'].
                track['notes'].append(dict(id=track['id']+'-'+event['id'],**{k:event[k] for k in ('pitch','start','end','velocity')}))
            # Merge these entries into track['controllers'].
            track['controllers'].extend(_expression_events(phrase))
        # Checkpoint.
        checkpoint(cancel,progress,'检查单声部、原钢琴保真与时间边界…')
        return validate_document(doc)


def plan_backend(plan):
    """Keep the old support-plan path; never silently reinterpret its score."""
    # Handle the case where plan.get('schema') == 'relationship-phrase-plan-1'.
    if plan.get('schema')=='relationship-phrase-plan-1':
        from .relationship_phrase import RelationshipPhraseGenerator,validate_plan as relation_validator
        return RelationshipPhraseGenerator,relation_validator
    # Handle the case where plan.get('schema') == 'self-retrieval-plan-1'.
    if plan.get('schema')=='self-retrieval-plan-1':
        from .arrangement_generation import MotifPlanGenerator,validate_plan as experimental_validator
        return MotifPlanGenerator,experimental_validator
    # Exit early when plan.get('schema') == PLAN_SCHEMA.
    if plan.get('schema')==PLAN_SCHEMA:
        return CountermelodyGenerator,validate_plan
    from .climax_phrase import PhraseStringGenerator,validate_plan as support_validator
    # Exit early when plan.get('schema') == 'climax-string-plan-1'.
    if plan.get('schema')=='climax-string-plan-1':
        return PhraseStringGenerator,support_validator
    raise ValueError('Unsupported phrase plan schema')
