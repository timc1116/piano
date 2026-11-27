"""Compact, range-aware symbolic evidence; never grants editing permission."""
from copy import deepcopy
from collections import Counter
import json
from .expression_evidence import expression_evidence


def _sample(rows, limit):
    """Spread any truncation over the whole interval, including both endpoints."""
    # Count items for count.
    count = len(rows)
    # Choose selected based on count <= limit.
    selected = rows if count <= limit else [rows[round(i*(count-1)/(limit-1))] for i in range(limit)]
    return {'items': selected, 'total': count, 'omitted': count-len(selected),
            'sampling': 'all' if count <= limit else 'uniform chronological indices, not ranked'}


def composition_evidence(piece, analysis):
    return compact_evidence(_composition_evidence_v1(piece, analysis))


def compact_evidence(evidence):
    """Lossless wire encoding of v1 evidence; never migrate archived requests.

    Pools use exact content (including fit, order and uncertainty), not chord
    names or fragment IDs. Different readings must not be merged by identity.
    """
    # Reject this input when evidence.get('version') != 'arrangement_summary_1'.
    if evidence.get('version') != 'arrangement_summary_1':
        raise ValueError('Expected arrangement_summary_1')
    # Use deepcopy to compute result.
    result = deepcopy(evidence)
    candidates, candidate_index = [], {}
    fragments, fragment_index = [], {}

    def intern(value, rows, index):
        # Use dumps on json to compute key.
        key = json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False)
        # Handle the case where key not in index.
        if key not in index:
            # Count items for index[key].
            index[key] = len(rows)
            # Collect value in rows.
            rows.append(value)
        return index[key]

    # Process hypothesis from result['harmony'].
    for hypothesis in result['harmony']:
        # Process window from hypothesis['windows']['items'].
        for window in hypothesis['windows']['items']:
            # Process view from window['views'].
            for view in window['views']:
                # Collect the selected entries as view['candidate_refs'].
                view['candidate_refs'] = [intern(c, candidates, candidate_index)
                                          for c in view.pop('candidates')]
    # Process relation from result['arrangement']['motif_relationships']['items'].
    for relation in result['arrangement']['motif_relationships']['items']:
        # Process endpoint from ('from', 'to').
        for endpoint in ('from', 'to'):
            # Use intern to compute relation[endpoint + '_ref'].
            relation[endpoint + '_ref'] = intern(relation.pop(endpoint), fragments, fragment_index)
    result['version'] = 'arrangement_summary_2'
    result['reference_tables'] = {
        'semantics': 'Zero-based references into these tables; preserve every occurrence and order. '
                     'Shared entries are exact duplicates, not ranked or confirmed interpretations. '
                     'No additional sampling or evidence omission.',
        'chord_candidates': candidates, 'motif_fragments': fragments,
    }
    return result


def expand_evidence(evidence):
    """Restore v1 content for local coverage verification, not archive validation."""
    # Reject this input when evidence.get('version') != 'arrangement_summary_2'.
    if evidence.get('version') != 'arrangement_summary_2':
        raise ValueError('Expected arrangement_summary_2')
    # Use deepcopy to compute result.
    result = deepcopy(evidence)
    # Use pop on result to compute tables.
    tables = result.pop('reference_tables')
    # Process hypothesis from result['harmony'].
    for hypothesis in result['harmony']:
        # Process window from hypothesis['windows']['items'].
        for window in hypothesis['windows']['items']:
            # Process view from window['views'].
            for view in window['views']:
                # Collect the selected entries as view['candidates'].
                view['candidates'] = [deepcopy(tables['chord_candidates'][i])
                                      for i in view.pop('candidate_refs')]
    # Process relation from result['arrangement']['motif_relationships']['items'].
    for relation in result['arrangement']['motif_relationships']['items']:
        # Process endpoint from ('from', 'to').
        for endpoint in ('from', 'to'):
            # Use deepcopy to compute relation[endpoint].
            relation[endpoint] = deepcopy(tables['motif_fragments'][relation.pop(endpoint + '_ref')])
    result['version'] = 'arrangement_summary_1'
    return result


def _composition_evidence_v1(piece, analysis):
    allowed = piece['protection']['allowed_range']
    start, end = max(0., allowed['start']-2.), min(piece['duration_seconds'], allowed['end']+2.)

    def nearby(row):
        return row['start'] < end and row['end'] > start

    def compact_span(row):
        return {k: deepcopy(row[k]) for k in ('id', 'start', 'end', 'note_ids', 'status', 'basis', 'strand_id',
                                            'reasons', 'role', 'confirmed', 'confidence') if k in row}

    windows = []
    # Process hypothesis from analysis['harmony']['hypotheses'].
    for hypothesis in analysis['harmony']['hypotheses']:
        rows = []
        # Process window from hypothesis['windows'].
        for window in hypothesis['windows']:
            # Skip this entry when not nearby(window).
            if not nearby(window):
                continue
            # Use compact span to compute row.
            row = compact_span(window)
            # Read row['held_note_ids'] from window['held_note_ids'].
            row['held_note_ids'] = window['held_note_ids']
            row['pedal_note_ids'] = window['pedal_note_ids']
            # Collect the selected entries as row['views'].
            row['views'] = [{
                'basis': view['basis'], 'status': view['status'],
                # Keep every competing interpretation, without repeated note arrays.
                'candidates': [{k: c[k] for k in ('symbol', 'chord_pitch_classes', 'extra_pitch_classes', 'fit')}
                               for c in view['candidates']]
            } for view in window['interpretations']]
            # Collect row in rows.
            rows.append(row)
        # Collect this entry in windows.
        windows.append({'id': hypothesis['id'], 'windows': _sample(rows, 48)})

    # Collect the selected entries as groups.
    groups = [compact_span(row) for row in analysis['segments'] if nearby(row)]
    structure = analysis['melodic_structure']['structure']
    # Collect the selected entries as phrases.
    phrases = [compact_span(row) for row in structure['phrase_candidates'] if nearby(row)]
    # Collect the selected entries as strands.
    strands = [compact_span(row) for row in analysis['melodic_structure']['strands'] if nearby(row)]
    return {
        'version': 'arrangement_summary_1', 'read_only_context_range': {'start': start, 'end': end},
        'permission_notice': 'Context outside allowed_range is read-only; context is not an editing grant.',
        'onset_groups': _sample(groups, 96), 'harmony': windows,
        'phrase_candidates': _sample(phrases, 32), 'continuity_strands': _sample(strands, 48),
        'global_key_candidates': deepcopy(analysis['key']),
        'arrangement': arrangement_evidence(piece, analysis, start, end),
        'expression': expression_evidence(piece, start, end),
        'limitations': [
            'All original notes, durations and protection remain in context; this summary may be sampled.',
            '80ms onset groups and 0.6/1.2s harmonic windows are not confirmed beats, chords or phrases.',
            'Strands are continuity hypotheses, not confirmed melody/bass/hand; use annotations if confirmed.',
            'Key profiles and all chord interpretations are unranked hypotheses, not musical instructions.',
            'Held/pedal tones may belong to a previous harmony; no acoustic listening or decay model.',
            'A missing phrase candidate does not mean no phrase. Infer cautiously from the complete notes.'
        ]
    }


def arrangement_evidence(piece, analysis, start, end):
    """Descriptive evidence, not texture labels, confirmed form, or taste scores.

    Kept in versioned evidence rather than request.context: historical context is
    compared exactly during archive replay and must retain its original shape.
    """
    # Look up 'notes' on piece for notes.
    notes = piece.get('notes', [])
    # Look up 'rhythm' on analysis for rhythm.
    rhythm = analysis.get('rhythm', {})
    # Look up 'melodic_structure' on analysis for melodic.
    melodic = analysis.get('melodic_structure', {})
    # Look up 'structure' on melodic for structure.
    structure = melodic.get('structure', {})

    def nearby(row):
        return row['start'] < end and row['end'] > start

    # Select.
    def select(row, keys):
        return {key: deepcopy(row[key]) for key in keys if key in row}

    def density(row):
        # Use select to compute result.
        result = select(row, ('start', 'end', 'note_onset_count', 'distinct_onset_count',
                              'notes_per_second', 'distinct_onsets_per_second'))
        # Collect the selected entries as attacks.
        attacks = [n for n in notes if row['start'] <= n['start'] < row['end']]
        # Choose result['attack_pitch_range'] based on attacks.
        result['attack_pitch_range'] = [min(n['pitch'] for n in attacks), max(n['pitch'] for n in attacks)] if attacks else None
        # Choose result['attack_velocity_range'] based on attacks.
        result['attack_velocity_range'] = [min(n['velocity'] for n in attacks), max(n['velocity'] for n in attacks)] if attacks else None
        return result

    span_keys = ('start', 'end', 'note_ids', 'status', 'basis', 'label', 'strand_id')
    # Look up 'section_candidates' on structure for sections.
    sections = structure.get('section_candidates', [])
    # Look up 'density_windows' on rhythm for windows.
    windows = rhythm.get('density_windows', [])
    # Index the selected entries as fragments.
    fragments = {r['id']: r for r in melodic.get('fragments', [])}
    relationships = []
    # Process relation from melodic.get('relationships', []).
    for relation in melodic.get('relationships', []):
        a, b = (fragments.get(relation[key]) for key in ('from_fragment_id', 'to_fragment_id'))
        # Skip this entry when a is None or b is None or (not (nearby(a) or nearby(b))).
        if a is None or b is None or not (nearby(a) or nearby(b)):
            continue
        # Use select to compute row.
        row = select(relation, ('id', 'kind', 'shift_semitones', 'rhythm_relation', 'rhythm_scale',
                                'rhythm_basis', 'same_candidate_strand', 'status', 'confirmed', 'confidence'))
        # Combine the values for keys.
        keys = span_keys + ('id', 'intervals_semitones', 'contour', 'ioi', 'durations', 'rhythm_basis')
        # Use select to compute row['from'].
        row['from'] = select(a, keys)
        # Use select to compute row['to'].
        row['to'] = select(b, keys)
        # Collect row in relationships.
        relationships.append(row)
    # Sort on relationships.
    relationships.sort(key=lambda row: (row['from']['start'], row['to']['start']))
    # Use counter to compute sources.
    sources = Counter(n.get('velocity_source') or 'unknown' for n in notes)
    return {
        'version': 'arrangement_evidence_1',
        'local_density_register': _sample([density(r) for r in windows if nearby(r)], 32),
        'global_density_register': _sample([density(r) for r in windows], 24),
        'local_note_gaps': _sample([select(r, ('start', 'end', 'duration_seconds', 'kind'))
                                   for r in rhythm.get('rest_candidates', []) if nearby(r)], 32),
        'global_section_candidates': _sample([select(r, span_keys) for r in sections], 16),
        'motif_relationships': _sample(relationships, 24),
        'pattern_search_coverage': deepcopy(melodic.get('coverage', {})),
        'syncopation_status': melodic.get('syncopation', {}).get('status', 'unknown'),
        'performance_evidence': {
            'velocity_sources': dict(sorted(sources.items())),
            'note_confidence_unknown': sum(n.get('confidence') is None for n in notes),
            'has_confirmed_time_grid': piece.get('time_grid') is not None,
            'saved_preferences': select(piece.get('preferences', {}), ('style', 'preserve_original_idea')),
        },
        'limitations': [
            'Counts and register describe all note attacks, not separated melody or left hand.',
            'Exact distinct onsets include expressive offsets; counts are not groove or complexity scores.',
            'Note gaps do not prove audible silence; held/pedalled sound may persist.',
            'Velocity sources may be estimates or unknown, not measured emotional intensity.',
            'Pattern matches and gap-based sections are hypotheses, not confirmed identity or form.',
            'Global context and related fragments outside permission are read-only.',
            'No texture, mood, climax, style or quality label is automatically confirmed.',
            'Current user intent overrides saved stylistic preferences; neutral is not a genre.'
        ]
    }
