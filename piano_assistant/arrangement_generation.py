"""Compile a frozen experimental phrase plan into the existing editable contract."""
import base64
import copy
import uuid

from .climax import SCHEMA,checkpoint,validate_document,number
from .climax_midi import canonical,digest,read_midi
from .arrangement_planner import VERSION,harmonic_relations


# Validate plan.
def validate_plan(plan,source,start=None,end=None):
    if plan.get('schema')!=VERSION or any(plan.get('source_'+k)!=source[k] for k in ('midi_sha256','piece_sha256')):
        raise ValueError('Experimental plan/source mismatch')
    # Reject this input when digest(canonical(plan['analysis'])) != plan['analysis_sha256'].
    if digest(canonical(plan['analysis']))!=plan['analysis_sha256']:
        raise ValueError('Experimental analysis changed after planning')
    scope=plan['selection'];a,b,lo,hi=(scope[k] for k in ('start','end','context_start','context_end'))
    if not all(number(t) for t in (a,b,lo,hi)) or not 0<=lo<=a<b<=hi<=source['piece']['duration_seconds']:
        raise ValueError('Invalid experimental scope')
    if (start is not None and abs(start-a)>1e-6) or (end is not None and abs(end-b)>1e-6):
        raise ValueError('Selection differs from experimental plan')
    last=a
    # Index the selected entries as originals.
    originals={n['id']:n for n in source['piece']['notes']}
    # Process phrase from plan['phrases'].
    for phrase in plan['phrases']:
        notes=phrase['notes'];refs=[originals[k] for k in phrase['source_note_ids']]
        # Reject this input when len(notes) < 3 or len(notes) != len(refs).
        if len(notes)<3 or len(notes)!=len(refs):raise ValueError('Incomplete source motive')
        shift=phrase['transformation']['transpose_semitones'];scale=phrase['transformation']['time_scale']
        # Reject this input when not number(scale) or scale <= 0 or type(shift) is not int.
        if not number(scale) or scale<=0 or type(shift) is not int:raise ValueError('Invalid whole-motive transform')
        # Process note, ref from zip(notes, refs).
        for note,ref in zip(notes,refs):
            if not all(number(note[k]) for k in ('start','end')) or not last<=note['start']<note['end']<=b:
                raise ValueError('Countermelody overlaps or escapes selection')
            if note['pitch']!=ref['pitch']+shift or abs(note['start']-(phrase['start']+(ref['start']-refs[0]['start'])*scale))>1e-6:
                raise ValueError('Notes no longer implement the planned whole-motive transformation')
            last=note['end']
        # Reject this input when harmonic_relations(notes, plan['analysis']['harmony']) is None.
        if harmonic_relations(notes,plan['analysis']['harmony']) is None:raise ValueError('Unresolved whole-phrase harmony relation')
    if plan['expression_mode'] not in ('controlled_flat','source_velocity_phrase'):
        raise ValueError('Unsupported expression experiment')
    return plan


# Group the state and operations for motif plan generator.
class MotifPlanGenerator:
    """Compile one frozen R1-style motif plan into the editable track contract.

    Every phrase is a whole-motive transform, not an independently retrained
    sequence: source pitch offsets receive one transpose and source timing
    offsets receive one positive scale.  The implementation validates identities,
    source fingerprints, scope, harmony evidence, and round-trippable document
    structure before preserving expression policy or attaching a baseline.
    """
    name='self_retrieval_countermelody_experiment_1'

    # Generate.
    def generate(self,source,plan,*,cancel=None,progress=None,baseline=None):
        # Checkpoint.
        checkpoint(cancel,progress,'编译已冻结的整句动机计划…')
        # Validate plan.
        validate_plan(plan,source)
        # Use read midi to compute , clock.
        _,clock=read_midi(base64.b64decode(source['midi_base64']))
        # Use next to compute channel.
        channel=next((c for c in range(16) if c!=9 and c not in clock.used_channels),None)
        # Handle a missing channel.
        if channel is None:raise ValueError('No free MIDI channel')
        # Combine the values for ident.
        ident='climax-'+uuid.uuid4().hex
        # Snapshot track as a dict.
        track=dict(id=ident+'-violin',name='Experimental motive violin',role='countermelody',program=40,
            bank_msb=0,bank_lsb=0,channel=channel,is_drum=False,gain_db=-7.,pan=-.18,muted=False,
            range=[55,88],polyphony=1,articulation='sustained-gm',notes=[],controllers=[])
        # Index the selected entries as originals.
        originals={n['id']:n for n in source['piece']['notes']}
        # Process phrase from plan['phrases'].
        for phrase in plan['phrases']:
            # Checkpoint.
            checkpoint(cancel)
            # Process n, ref from zip(phrase['notes'], phrase['source_note_ids']).
            for n,ref in zip(phrase['notes'],phrase['source_note_ids']):
                # Use deepcopy on copy to compute note.
                note=copy.deepcopy(n);note['id']=track['id']+'-'+str(len(track['notes']))
                # Handle the case where plan['expression_mode'] == 'source_velocity_phrase'.
                if plan['expression_mode']=='source_velocity_phrase':
                    # Take the largest value for note['velocity'].
                    note['velocity']=max(30,min(80,originals[ref]['velocity']))
                # Collect note in track['notes'].
                track['notes'].append(note)
            # Handle the case where plan['expression_mode'] == 'source_velocity_phrase'.
            if plan['expression_mode']=='source_velocity_phrase':
                # Merge these entries into track['controllers'].
                track['controllers'].extend([dict(time=phrase['start'],number=11,value=65),
                    dict(time=phrase['end'],number=11,value=45)])
        # Handle the case where plan['expression_mode'] == 'controlled_flat'.
        if plan['expression_mode']=='controlled_flat':track['controllers']=[dict(time=plan['selection']['context_start'],number=11,value=70)]
        # Snapshot doc as a dict.
        doc=dict(schema=SCHEMA,id=ident,revision=0,parent_revision=None,source=copy.deepcopy(source),
            selection=copy.deepcopy(plan['selection']),generator=self.name,mood=dict(requested='auto',effective='auto',basis='unknown unless source-bound evidence; no density-to-emotion conversion'),
            tracks=[track],analysis=copy.deepcopy(plan['analysis']),plan=copy.deepcopy(plan['phrases']),
            phrase_plan=copy.deepcopy(plan),plan_sha256=digest(canonical(plan)),warnings=copy.deepcopy(plan['limitations']))
        # Handle the case where not track['notes'].
        if not track['notes']:doc['warnings'].append('未找到可靠的整句变形：本次保留钢琴，不强行添音。')
        # Handle the case where baseline.
        if baseline:
            # Validate document.
            validate_document(baseline)
            # Reject this input when baseline['source']['midi_sha256'] != source['midi_sha256'].
            if baseline['source']['midi_sha256']!=source['midi_sha256']:raise ValueError('Baseline/source mismatch')
            # Snapshot doc['baseline'] as a dict.
            doc['baseline']=dict(id=baseline['id'],revision=baseline['revision'],sha256=digest(canonical(baseline)))
        # Checkpoint.
        checkpoint(cancel)
        return validate_document(doc)
