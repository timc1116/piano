"""Read-only evidence for experimental arrangement; no emotion classifier.

Categorical affect evidence is explicitly source/region bound. Numerical MIDI
observations are not converted into emotional probabilities.
"""
import base64
import copy
from statistics import median

from .climax import checkpoint, context_selection, music_map, number
from .climax_midi import canonical, digest, read_midi
from .voice_candidates import estimate_voices, PARAMETERS as VOICE_PARAMETERS

VERSION='arrangement-evidence-1'


# Validate evidence.
def validate_evidence(evidence, source):
    """Accept only region-bounded evidence tied to the exact source MIDI.

    A categorical label is never promoted to an emotional probability here.
    Model candidates are recorded but excluded from profile aggregation; only
    user-reported or human-reviewed evidence can supply the source-region basis.
    """
    # Handle a missing evidence.
    if evidence is None:
        return dict(schema='arrangement-affect-1',source_midi_sha256=source['midi_sha256'],regions=[])
    if evidence.get('schema')!='arrangement-affect-1' or evidence.get('source_midi_sha256')!=source['midi_sha256']:
        raise ValueError('Affect evidence belongs to another source or has no supported schema')
    # Process r from evidence['regions'].
    for r in evidence['regions']:
        if not all(number(r[k]) for k in ('start','end')) or not 0<=r['start']<r['end']<=source['piece']['duration_seconds']:
            raise ValueError('Invalid affect evidence region')
        if r.get('authority') not in ('user_reported','human_reviewed','model_candidate') or not r.get('basis'):
            raise ValueError('Evidence needs provenance, not a naked emotional label')
        # Process dimension from ('valence', 'activation', 'tension').
        for dimension in ('valence','activation','tension'):
            # Look up dimension on r for labels.
            labels=r.get(dimension,[])
            if not isinstance(labels,list) or any(not isinstance(s,str) or not s for s in labels):
                raise ValueError('Affect dimensions must be independent categorical label lists')
    return copy.deepcopy(evidence)


def profile(evidence, a, b):
    """Union fully enclosing, non-model evidence labels for a requested span."""
    # Partial overlap does not justify attributing a label to a whole motive.
    regions=[r for r in evidence['regions'] if r['start']<=a and b<=r['end'] and r['authority']!='model_candidate']
    return {d:sorted({x for r in regions for x in r.get(d,[])}) for d in ('valence','activation','tension')}


def analyze(source, start, end, evidence=None, cancel=None, progress=None):
    """Build read-only arrangement evidence without emotional or MIDI verdicts.

    The result combines source fingerprints, a context-selection scope, retained
    activity measurements, continuity-fragment candidates, and optional affect
    labels.  Numerical measurements remain observations; a fragment is never
    relabeled as confirmed melody solely because it is continuous or resembles
    a prior phrase.
    """
    # Checkpoint.
    checkpoint(cancel,progress,'独立记录情绪证据、全曲活动度与局部和声候选…')
    # Use validate evidence to compute evidence.
    evidence=validate_evidence(evidence,source)
    piece=source['piece'];_,clock=read_midi(base64.b64decode(source['midi_base64']))
    # Use context selection to compute scope, .
    scope,_=context_selection(piece,clock,start,end)
    # Use music map to compute context.
    context=music_map(piece,scope,cancel)
    # Use estimate voices to compute voices.
    voices=estimate_voices(piece)
    # Index the selected entries as by id.
    by_id={n['id']:n for n in piece['notes']}
    motifs=[]
    # Process strand from voices['strands'].
    for strand in voices['strands']:
        # Checkpoint.
        checkpoint(cancel)
        # Collect the selected entries as notes.
        notes=[by_id[k] for k in strand['note_ids']]
        # Bounded source retrieval, not a fabricated melodic template. Longer
        # strands are divided into overlapping phrase-fragment candidates.
        for offset in range(max(0,len(notes)-2)):
            # Take the relevant slice of notes as fragment.
            fragment=notes[offset:offset+6]
            # Skip this entry when len(fragment) < 3 or len({n['pitch'] for n in fragment}) < 2.
            if len(fragment)<3 or len({n['pitch'] for n in fragment})<2:
                continue
            if any(b['start']<=a['start'] for a,b in zip(fragment,fragment[1:])):
                continue
            # Collect the selected entries as intervals.
            intervals=[b['pitch']-a['pitch'] for a,b in zip(fragment,fragment[1:])]
            # Skip this entry when max(map(abs, intervals)) > 12.
            if max(map(abs,intervals))>12:
                continue
            # Collect the selected entries as iois.
            iois=[b['start']-a['start'] for a,b in zip(fragment,fragment[1:])]
            # Collect this entry in motifs.
            motifs.append(dict(id=strand['id']+'-'+str(offset),note_ids=[n['id'] for n in fragment],
                start=fragment[0]['start'],end=fragment[-1]['end'],intervals=intervals,
                iois=iois,notes=copy.deepcopy(fragment),profile=profile(evidence,fragment[0]['start'],fragment[-1]['end']),
                role=strand['role'],confidence=None,status='continuity_fragment_not_confirmed_melody'))
    return dict(schema=VERSION,source_midi_sha256=source['midi_sha256'],source_piece_sha256=source['piece_sha256'],
        selection=scope,affect=evidence,target_profile=profile(evidence,start,end),
        inherited_emotion_result=context['emotion_result'],
        inherited_emotion_status='not_consumed_without_source_region_provenance; research classifier not integrated',
        energy=dict(status='observed_activity_not_emotion',whole_piece=context['expression']['global_equal_time_windows'],
            local=context['expression']['local_views'],confidence=None,
            velocity_sources=sorted({str(n.get('velocity_source','unknown')) for n in piece['notes']})),
        tension=dict(status='unknown_except_explicit_regional_evidence',confidence=None,
            labels=profile(evidence,start,end)['tension'],basis='harmonic compatibility candidates are not psychological tension'),
        audio=dict(status='original_audio_not_analyzed_by_this_adapter',recording_available=bool(source.get('recording')),
                   warning='No timbre, loudness, epicness or emotional conclusion is inferred from synthesized MIDI'),
        harmony=context['windows'],motifs=motifs,melody_status=context['melody_status'],
        phrase_gap_candidates=context['phrase_gap_candidates'],
        parameters=dict(voice_continuity=copy.deepcopy(VOICE_PARAMETERS),fragment_notes_max=6,fragment_notes_min=3),
        limitations=['Continuity fragments can be accompaniment; role ambiguity is retained.',
            'Existing harmonic windows remain heuristic and may miss pedal/ornament structure.',
            'Affect labels only filter source retrieval; they do not reliably infer or synthesize emotion.',
            'No meter, calibrated emotion confidence, or automatic structural climax is invented.'])
