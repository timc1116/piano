"""Whole-fragment self-retrieval experiment, deliberately not per-note snapping.

Only complete affine transformations of source fragments are considered. No
random pitch sampling, key-specific recipes or piece IDs/timestamps occur here.
Costs expose collision evidence, not an aesthetic success score.
"""
import copy
from statistics import median

from .climax import checkpoint
from .climax_midi import canonical,digest
from .climax_phrase import overlap

VERSION='self-retrieval-plan-1'
# Snapshot parameters as a dict.
PARAMETERS=dict(range=[55,88],max_phrases=2,scales=[1.,1.5,2.],transpose_min=-12,transpose_max=12,
                bow_gate=.90,beam_size=12,seed=0)


def affect_distance(target, candidate):
    """No valence-to-register or activation-to-valence conversion."""
    conflicts=missing=0
    # Process dimension from ('valence', 'activation', 'tension').
    for dimension in ('valence','activation','tension'):
        # Snapshot wanted as a set.
        wanted=set(target.get(dimension,[]));given=set(candidate.get(dimension,[]))
        # Handle the case where wanted and given and (not wanted.intersection(given)).
        if wanted and given and not wanted.intersection(given):conflicts+=1
        elif wanted and not given:missing+=1
    return conflicts,missing


def harmonic_relations(notes,harmony):
    """Validate complete sustained spans, allowing prepared stepwise figures.

    This is a compatibility gate against *candidate* harmony, not proof of a
    correct harmonic analysis. Unknown cells reject rather than invent context.
    """
    # Start an empty list for relations.
    relations=[]
    # Process i, n from enumerate(notes).
    for i,n in enumerate(notes):
        # Collect the selected entries as cells.
        cells=[h for h in harmony if overlap(n['start'],n['end'],h['start'],h['end'])>1e-8]
        # Exit early when not cells or any((not h['pitch_classes'] for h in cells)).
        if not cells or any(not h['pitch_classes'] for h in cells):return None
        # Collect the selected entries as outside.
        outside=[h for h in cells if n['pitch']%12 not in h['pitch_classes']]
        # Handle the case where no outside.
        if not outside:
            # Collect 'candidate_chord_support' in relations.
            relations.append('candidate_chord_support');continue
        # Prepared anticipation, held until the next harmony accepts the pitch.
        if len(cells)>1 and all(n['pitch']%12 in h['pitch_classes'] for h in cells[1:]) and i and abs(notes[i-1]['pitch']-n['pitch'])<=2:
            # Collect 'prepared_anticipation' in relations.
            relations.append('prepared_anticipation');continue
        # Exit early when not 0 < i < len(notes) - 1.
        if not 0<i<len(notes)-1:return None
        prev,nxt=notes[i-1],notes[i+1]
        # Subtract to find left.
        left=n['pitch']-prev['pitch'];right=nxt['pitch']-n['pitch']
        # Use next to compute stable.
        stable=next((h for h in harmony if h['start']<=nxt['start']<h['end']),None)
        # Exit early when not stable or nxt['pitch'] % 12 not in stable['pitch_classes'].
        if not stable or nxt['pitch']%12 not in stable['pitch_classes']:return None
        if 0<abs(left)<=2 and 0<abs(right)<=2 and (prev['pitch']==nxt['pitch'] or left*right>0):
            # Collect this entry in relations.
            relations.append('prepared_neighbor' if prev['pitch']==nxt['pitch'] else 'prepared_passing')
        else:return None
    return relations


def plan(source,analysis,cancel=None,progress=None):
    if analysis['source_midi_sha256']!=source['midi_sha256'] or analysis['source_piece_sha256']!=source['piece_sha256']:
        raise ValueError('Analysis/source mismatch')
    # Checkpoint.
    checkpoint(cancel,progress,'按源动机整句检索回应位置；不逐窗吸附音高…')
    scope=analysis['selection'];start,end=scope['start'],scope['end']
    # Read piano from source['piece']['notes'].
    piano=source['piece']['notes'];harm=analysis['harmony']
    # Collect the selected entries as selected.
    selected=[n for n in piano if start<=n['start']<end]
    # Collect the selected entries as local iois.
    local_iois=[h['end']-h['start'] for h in harm if start<=h['start']<end]
    # These are observed harmonic-span candidates, not bars or true phrases.
    anchors=sorted({h['start'] for h in harm if start<=h['start']<end})
    # Choose breath based on local_iois.
    breath=median(local_iois)/4 if local_iois else (end-start)/8
    candidates=[];rejected=dict(affect_conflict=0,range=0,harmony=0)
    # Process motive from analysis['motifs'].
    for motive in analysis['motifs']:
        # Checkpoint.
        checkpoint(cancel)
        # Use affect distance to compute conflict, missing.
        conflict,missing=affect_distance(analysis['target_profile'],motive['profile'])
        # Handle the case where conflict.
        if conflict:
            rejected['affect_conflict']+=1;continue
        raw=motive['notes'];span=raw[-1]['start']-raw[0]['start']+median(motive['iois'])
        # Skip this entry when span <= 0.
        if span<=0:continue
        # Process at from anchors.
        for at in anchors:
            # Answer an already-heard call. No synchronous melodic doubling.
            if at<motive['end']+breath:continue
            # Process scale from PARAMETERS['scales'].
            for scale in PARAMETERS['scales']:
                # Scale the value for duration.
                duration=span*scale
                # Skip this entry when at + duration > end or duration < (end - start) / 8.
                if at+duration>end or duration<(end-start)/8:continue
                # Process each shift.
                for shift in range(PARAMETERS['transpose_min'],PARAMETERS['transpose_max']+1):
                    if any(not PARAMETERS['range'][0]<=n['pitch']+shift<=PARAMETERS['range'][1] for n in raw):
                        rejected['range']+=1;continue
                    notes=[]
                    # Process i, n from enumerate(raw).
                    for i,n in enumerate(raw):
                        # Combine the values for a.
                        a=at+(n['start']-raw[0]['start'])*scale
                        # Choose interval based on i + 1 < len(raw).
                        interval=(raw[i+1]['start']-n['start']) if i+1<len(raw) else median(motive['iois'])
                        # Collect this entry in notes.
                        notes.append(dict(pitch=n['pitch']+shift,start=a,end=a+interval*scale*PARAMETERS['bow_gate'],velocity=60))
                    # Use harmonic relations to compute relations.
                    relations=harmonic_relations(notes,harm)
                    # Handle a missing relations.
                    if relations is None:
                        rejected['harmony']+=1;continue
                    # Total the values for occupied.
                    occupied=sum(overlap(n['start'],n['end'],p['start'],p['end']) for n in notes for p in piano if abs(n['pitch']-p['pitch'])<=2)
                    # Divide to calculate simultaneous.
                    simultaneous=sum(any(abs(n['start']-p['start'])<=.08 for p in selected) for n in notes)/len(notes)
                    # Choose deviation based on selected.
                    deviation=abs(median(n['pitch'] for n in notes)-median(n['pitch'] for n in selected)) if selected else 0
                    # Lexicographic: incompatible affect excluded; missing
                    # affect evidence cannot beat a documented matching source.
                    score=(missing,occupied/duration,simultaneous,deviation,abs(shift),abs(scale-1))
                    # Collect this entry in candidates.
                    candidates.append(dict(motive_id=motive['id'],source_note_ids=motive['note_ids'],
                        start=at,end=notes[-1]['end'],notes=notes,score=list(score),relations=relations,
                        transformation=dict(transpose_semitones=shift,time_scale=scale,source_intervals=motive['intervals']),
                        affect_source=motive['profile'],role='delayed_source_motive_response',
                        piano_role='source call precedes reply; simultaneous piano remains primary',
                        entry_basis='performed harmonic anchor after complete source call',
                        exit_basis='complete retrieved contour, then breath; no forced brighter climax',
                        uncertainty='unconfirmed melody and candidate harmony; aesthetic judgement unavailable'))
    # Select a short global sequence, not one independently composed cell per
    # harmonic window. Both phrases, when present, share the same source motive.
    candidates.sort(key=lambda c:(c['score'],c['start'],c['motive_id'],c['transformation']['transpose_semitones']))
    best=[]
    # Process first from candidates[:PARAMETERS['beam_size']].
    for first in candidates[:PARAMETERS['beam_size']]:
        # Collect the selected entries as following.
        following=[c for c in candidates if c['motive_id']==first['motive_id'] and c['start']>=first['end']+breath]
        # Combine the values for sequence.
        sequence=[first]+(following[:1] if following else [])
        # Assemble the tuple for key.
        key=(sum(c['score'][0] for c in sequence),-len(sequence),sum(c['score'][1] for c in sequence))
        # Handle the case where not best or key < best[0].
        if not best or key<best[0]:best=(key,sequence)
    # Choose phrases based on best.
    phrases=copy.deepcopy(best[1]) if best else []
    # Process i, p from enumerate(phrases).
    for i,p in enumerate(phrases):p['id']='reply-'+str(i)
    return dict(schema=VERSION,source_midi_sha256=source['midi_sha256'],source_piece_sha256=source['piece_sha256'],
        selection=copy.deepcopy(scope),analysis_sha256=digest(canonical(analysis)),analysis=copy.deepcopy(analysis),
        review=dict(status='provisional_audition',generation_authorized=True,evidence='explicit experimental automatic arrangement request; no musical approval'),
        parameters=copy.deepcopy(PARAMETERS),phrases=phrases,
        status='candidate' if phrases else 'abstain',rejections=rejected,candidates_considered=len(candidates),
        affect_consumption=dict(target=analysis['target_profile'],policy='reject known regional affect conflicts; prefer evidenced match; unknown is not happy or sad'),
        development=dict(status='source_contour_preserved_not_emotionally_validated',
            apex=None,reason='No reliable structural apex supplied; do not equate highest pitch/activity with emotional summit',
            energy='source IOI ratios retained or augmented, not inferred emotion',
            tension='prepared neighbor/passing/anticipation allowed; no mandatory upward summit'),
        expression_mode='controlled_flat',preview_calibration_db=23.,
        limitations=['Experimental self-retrieval is not a learned model or a validated emotional composer.',
            'May retrieve accompaniment fragments; may abstain if harmonic candidates are inconsistent.',
            'Only affine whole-fragment transformations; no learned long-range development or style model.',
            'Known affect changes retrieval eligibility, not a promise that output expresses that emotion.'])
