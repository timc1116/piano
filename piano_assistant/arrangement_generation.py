"""Compile a frozen experimental phrase plan into the existing editable contract."""
import base64
import copy
import uuid

from .climax import SCHEMA,checkpoint,validate_document,number
from .climax_midi import canonical,digest,read_midi
from .arrangement_planner import VERSION,harmonic_relations


def validate_plan(plan,source,start=None,end=None):
    if plan.get('schema')!=VERSION or any(plan.get('source_'+k)!=source[k] for k in ('midi_sha256','piece_sha256')):
        raise ValueError('Experimental plan/source mismatch')
    if digest(canonical(plan['analysis']))!=plan['analysis_sha256']:
        raise ValueError('Experimental analysis changed after planning')
    scope=plan['selection'];a,b,lo,hi=(scope[k] for k in ('start','end','context_start','context_end'))
    if not all(number(t) for t in (a,b,lo,hi)) or not 0<=lo<=a<b<=hi<=source['piece']['duration_seconds']:
        raise ValueError('Invalid experimental scope')
    if (start is not None and abs(start-a)>1e-6) or (end is not None and abs(end-b)>1e-6):
        raise ValueError('Selection differs from experimental plan')
    last=a
    originals={n['id']:n for n in source['piece']['notes']}
    for phrase in plan['phrases']:
        notes=phrase['notes'];refs=[originals[k] for k in phrase['source_note_ids']]
        if len(notes)<3 or len(notes)!=len(refs):raise ValueError('Incomplete source motive')
        shift=phrase['transformation']['transpose_semitones'];scale=phrase['transformation']['time_scale']
        if not number(scale) or scale<=0 or type(shift) is not int:raise ValueError('Invalid whole-motive transform')
        for note,ref in zip(notes,refs):
            if not all(number(note[k]) for k in ('start','end')) or not last<=note['start']<note['end']<=b:
                raise ValueError('Countermelody overlaps or escapes selection')
            if note['pitch']!=ref['pitch']+shift or abs(note['start']-(phrase['start']+(ref['start']-refs[0]['start'])*scale))>1e-6:
                raise ValueError('Notes no longer implement the planned whole-motive transformation')
            last=note['end']
        if harmonic_relations(notes,plan['analysis']['harmony']) is None:raise ValueError('Unresolved whole-phrase harmony relation')
    if plan['expression_mode'] not in ('controlled_flat','source_velocity_phrase'):
        raise ValueError('Unsupported expression experiment')
    return plan


class MotifPlanGenerator:
    """Compile one frozen R1-style motif plan into the editable track contract.

    Every phrase is a whole-motive transform, not an independently retrained
    sequence: source pitch offsets receive one transpose and source timing
    offsets receive one positive scale.  The implementation validates identities,
    source fingerprints, scope, harmony evidence, and round-trippable document
    structure before preserving expression policy or attaching a baseline.
    """
    name='self_retrieval_countermelody_experiment_1'

    def generate(self,source,plan,*,cancel=None,progress=None,baseline=None):
        checkpoint(cancel,progress,'编译已冻结的整句动机计划…')
        validate_plan(plan,source)
        _,clock=read_midi(base64.b64decode(source['midi_base64']))
        channel=next((c for c in range(16) if c!=9 and c not in clock.used_channels),None)
        if channel is None:raise ValueError('No free MIDI channel')
        ident='climax-'+uuid.uuid4().hex
        track=dict(id=ident+'-violin',name='Experimental motive violin',role='countermelody',program=40,
            bank_msb=0,bank_lsb=0,channel=channel,is_drum=False,gain_db=-7.,pan=-.18,muted=False,
            range=[55,88],polyphony=1,articulation='sustained-gm',notes=[],controllers=[])
        originals={n['id']:n for n in source['piece']['notes']}
        for phrase in plan['phrases']:
            checkpoint(cancel)
            for n,ref in zip(phrase['notes'],phrase['source_note_ids']):
                note=copy.deepcopy(n);note['id']=track['id']+'-'+str(len(track['notes']))
                if plan['expression_mode']=='source_velocity_phrase':
                    note['velocity']=max(30,min(80,originals[ref]['velocity']))
                track['notes'].append(note)
            if plan['expression_mode']=='source_velocity_phrase':
                track['controllers'].extend([dict(time=phrase['start'],number=11,value=65),
                    dict(time=phrase['end'],number=11,value=45)])
        if plan['expression_mode']=='controlled_flat':track['controllers']=[dict(time=plan['selection']['context_start'],number=11,value=70)]
        doc=dict(schema=SCHEMA,id=ident,revision=0,parent_revision=None,source=copy.deepcopy(source),
            selection=copy.deepcopy(plan['selection']),generator=self.name,mood=dict(requested='auto',effective='auto',basis='unknown unless source-bound evidence; no density-to-emotion conversion'),
            tracks=[track],analysis=copy.deepcopy(plan['analysis']),plan=copy.deepcopy(plan['phrases']),
            phrase_plan=copy.deepcopy(plan),plan_sha256=digest(canonical(plan)),warnings=copy.deepcopy(plan['limitations']))
        if not track['notes']:doc['warnings'].append('未找到可靠的整句变形：本次保留钢琴，不强行添音。')
        if baseline:
            validate_document(baseline)
            if baseline['source']['midi_sha256']!=source['midi_sha256']:raise ValueError('Baseline/source mismatch')
            doc['baseline']=dict(id=baseline['id'],revision=baseline['revision'],sha256=digest(canonical(baseline)))
        checkpoint(cancel)
        return validate_document(doc)
