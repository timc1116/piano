"""Local, conditional functional readings; no key confirmation or voice pairing."""

from copy import deepcopy

from .harmonic_windows import PC_NAMES


SCALES = {'major': (0, 2, 4, 5, 7, 9, 11), 'minor': (0, 2, 3, 5, 7, 8, 10)}
PARAMETERS = {'context_radius_windows': 4, 'max_adjacent_start_gap_seconds': 4.0,
              'min_context_windows': 4, 'min_distinct_pitch_classes': 5,
              'min_exact_chord_roots': 3, 'min_dominant_tonic_arrivals': 2,
              'min_scale_membership_fraction': 0.75}
MAJOR = {'major', 'major6', 'major7', 'add9', 'major9', 'dominant7',
         'dominant9', 'dominant11', 'dominant13'}
MINOR = {'minor', 'minor6', 'minor7', 'minor_major7', 'minor_add9', 'minor9', 'minor11'}
DOMINANTS = {'major', 'dominant7', 'dominant9', 'dominant11', 'dominant13'}


def scale(tonic, mode, minor_variants=False):
    offsets = set(SCALES[mode])
    if mode == 'minor' and minor_variants:
        offsets.add(11)  # Natural + harmonic minor support, not an eight-note scale.
    return {(tonic + x) % 12 for x in offsets}


def triads(tonic, mode):
    degrees = SCALES[mode]
    result = []
    for i, offset in enumerate(degrees):
        root = (tonic + offset) % 12
        pcs = {(tonic + degrees[(i + j) % 7]) % 12 for j in (0, 2, 4)}
        quality = ('major' if (root + 4) % 12 in pcs else 'minor')
        if (root + 7) % 12 not in pcs:
            quality = 'diminished'
        result.append((root, quality, i + 1))
    return result


def _exact(window):
    return [c for c in window['interpretations'][0]['candidates'] if c['fit'] == 'exact_pitch_classes']


def _context(windows, index):
    low = high = index
    radius = PARAMETERS['context_radius_windows']
    gap = PARAMETERS['max_adjacent_start_gap_seconds']
    while low > max(0, index - radius) and windows[low]['start'] - windows[low - 1]['start'] <= gap:
        low -= 1
    while high < min(len(windows) - 1, index + radius) and windows[high + 1]['start'] - windows[high]['start'] <= gap:
        high += 1
    return windows[low:high + 1]


def tonal_context(windows, notes):
    """Evaluate all 24 keys independently. The gate is a policy, not accuracy."""
    pcs_by_window = [{notes[n]['pitch'] % 12 for n in w['note_ids']} for w in windows]
    union = set().union(*pcs_by_window) if pcs_by_window else set()
    roots = {c['root_pc'] for w in windows for c in _exact(w)}
    failures = []
    if len(windows) < PARAMETERS['min_context_windows']:
        failures.append('too_few_windows')
    if len(union) < PARAMETERS['min_distinct_pitch_classes']:
        failures.append('too_few_pitch_classes')
    if len(roots) < PARAMETERS['min_exact_chord_roots']:
        failures.append('too_few_exact_chord_roots')
    evaluated, accepted = [], []
    for tonic in range(12):
        for mode in ('major', 'minor'):
            allowed = scale(tonic, mode, True)
            denominator = sum(len(pcs) for pcs in pcs_by_window)
            numerator = sum(len(pcs & allowed) for pcs in pcs_by_window)
            membership = numerator / denominator if denominator else 0.0
            arrivals = []
            for left, right in zip(windows, windows[1:]):
                dominant = [c for c in _exact(left) if c['root_pc'] == (tonic + 7) % 12
                            and c['quality'] in ('major', 'dominant7')]
                home = [c for c in _exact(right) if c['root_pc'] == tonic and c['quality'] == mode]
                if dominant and home:
                    arrivals.append({'from_window_id': left['id'], 'to_window_id': right['id'],
                                     'dominant_symbols': [c['symbol'] for c in dominant],
                                     'tonic_symbols': [c['symbol'] for c in home],
                                     'note_ids': sorted(set(left['note_ids'] + right['note_ids']))})
            reasons = list(failures)
            if membership < PARAMETERS['min_scale_membership_fraction']:
                reasons.append('insufficient_scale_membership')
            if len(arrivals) < PARAMETERS['min_dominant_tonic_arrivals']:
                reasons.append('insufficient_repeated_dominant_tonic_evidence')
            item = {'id': '%d_%s' % (tonic, mode), 'tonic_pc': tonic, 'mode': mode,
                    'name': PC_NAMES[tonic] + ' ' + mode, 'confidence': None,
                    'scale_membership_fraction': membership,
                    'scale_member_occurrences': numerator, 'pitch_class_occurrences': denominator,
                    'dominant_tonic_arrivals': arrivals, 'gate_failures': reasons}
            evaluated.append(item)
            if not reasons:
                accepted.append(item['id'])
    return {'status': 'unknown' if not accepted else 'multiple_candidates' if len(accepted) > 1 else 'supported_candidate',
            'selected_key': None, 'confirmed': False, 'accepted_key_ids': accepted,
            'context_window_ids': [w['id'] for w in windows],
            'context_note_ids': sorted({n for w in windows for n in w['note_ids']}),
            'basis': 'local_exact_onset_candidates_and_pitch_class_membership',
            'evaluated_keys': evaluated}


def _reference(candidate):
    return {k: deepcopy(candidate[k]) for k in ('symbol', 'root_pc', 'quality', 'fit',
            'chord_pitch_classes', 'extra_pitch_classes', 'supporting_note_ids', 'unexplained_note_ids')}


def _family(candidate):
    return 'major' if candidate['quality'] in MAJOR else 'minor' if candidate['quality'] in MINOR else None


def _pc_evidence(source, target, left, right, notes, delta):
    return {'from_pc': source, 'to_pc': target, 'pitch_class_step': delta,
            'from_note_ids': [n for n in left['supporting_note_ids'] if notes[n]['pitch'] % 12 == source],
            'to_note_ids': [n for n in right['supporting_note_ids'] if notes[n]['pitch'] % 12 == target],
            'basis': 'pitch_class_presence_not_voice_motion'}


def readings(left, right_candidates, key, notes):
    tonic, mode = key['tonic_pc'], key['mode']
    allowed = scale(tonic, mode, True)
    pcs = set(left['chord_pitch_classes'])
    parallel = 'minor' if mode == 'major' else 'major'
    found = []

    def add(kind, **evidence):
        found.append({'kind': kind, 'key_id': key['id'], 'status': 'candidate', 'confidence': None,
                      'source_chord': _reference(left), **evidence})

    # Limited to complete triads/sevenths from the parallel natural mode.
    if left['quality'] in {'major', 'minor', 'diminished', 'major7', 'minor7', 'dominant7', 'half_diminished7'}:
        if not pcs <= allowed and pcs <= scale(tonic, parallel):
            add('borrowed_chord', parallel_mode=parallel,
                chromatic_pitch_classes=sorted(pcs - allowed))

    targets = {(root, quality): degree for root, quality, degree in triads(tonic, mode)
               if quality in ('major', 'minor') and root != tonic}
    # Harmonic-minor major V is also a legitimate tonicization target.
    if mode == 'minor':
        targets[((tonic + 7) % 12, 'major')] = 5
    for right in right_candidates:
        family = _family(right)
        target_root = right['root_pc']
        target_degree = targets.get((target_root, family))
        fifth_relation = (left['root_pc'] - target_root) % 12 == 7
        applied = (left['quality'] in DOMINANTS and fifth_relation and target_degree is not None)
        if applied:
            add('secondary_dominant', target_degree=target_degree,
                target_chord=_reference(right), relation='dominant_of_degree_%d' % target_degree)
        primary = target_root == tonic and family == mode
        if left['quality'] in DOMINANTS - {'major'} and fifth_relation and (applied or primary):
            third = (left['root_pc'] + 4) % 12
            seventh = (left['root_pc'] + 10) % 12
            target_third = (target_root + (4 if family == 'major' else 3)) % 12
            if {target_root, target_third} <= set(right['chord_pitch_classes']):
                add('tension_resolution', target_chord=_reference(right),
                    scope='secondary' if applied else 'primary',
                    pitch_class_evidence=[_pc_evidence(third, target_root, left, right, notes, 1),
                        _pc_evidence(seventh, target_third, left, right, notes,
                                     -((seventh - target_third) % 12))])
        connections = []
        for source in sorted(pcs - allowed):
            for delta in (-1, 1):
                target = (source + delta) % 12
                if target in allowed and target in right['chord_pitch_classes']:
                    connections.append(_pc_evidence(source, target, left, right, notes, delta))
        if connections:
            add('chromatic_connection', target_chord=_reference(right), pitch_class_evidence=connections)
    return found


def analyze_functional_harmony(piece, harmony):
    notes = {n['id']: n for n in piece['notes']}
    hypotheses = []
    for hypothesis in harmony['hypotheses']:
        windows = hypothesis['windows']
        results = []
        for index, window in enumerate(windows):
            tonality = tonal_context(_context(windows, index), notes)
            keys = [k for k in tonality['evaluated_keys'] if k['id'] in tonality['accepted_key_ids']]
            following = windows[index + 1] if index + 1 < len(windows) else None
            if following and following['start'] - window['start'] > PARAMETERS['max_adjacent_start_gap_seconds']:
                following = None
            views = []
            for view_index, view in enumerate(window['interpretations']):
                right = following['interpretations'][view_index]['candidates'] if following else []
                items = [item for key in keys for candidate in view['candidates']
                         for item in readings(candidate, right, key, notes)]
                views.append({'basis': view['basis'], 'candidate_count': len(view['candidates']),
                              'status': 'candidate' if items else 'unknown', 'readings': items,
                              'reason_if_empty': None if items else 'tonality_gate_failed' if not keys else 'no_supported_rule_match'})
            results.append({'window_id': window['id'], 'start': window['start'], 'end': window['end'],
                            'location': deepcopy(window['location']), 'tonality': tonality,
                            'next_window_id': following['id'] if following else None, 'interpretations': views})
        hypotheses.append({'harmony_hypothesis_id': hypothesis['id'], 'windows': results})
    return {'version': '1', 'status': 'candidate' if any(w['tonality']['accepted_key_ids']
            for h in hypotheses for w in h['windows']) else 'unknown',
            'parameters': dict(PARAMETERS), 'selected_hypothesis': None, 'hypotheses': hypotheses,
            'limitations': [
                'Local gates are uncalibrated eligibility rules, not key accuracy or user confirmation; music21 key correlation is not used',
                'Up to nine onset windows per context; two exact V-I/i arrivals required; modes, sparse or incomplete harmony often remain unknown',
                'Each key is evaluated independently; multiple passing keys remain conditional alternatives, not diagnosed modulation or polytonality',
                'Tonality uses onsets only; held/pedal readings remain conditional on that context and may disagree',
                'Secondary dominants require a matching immediately following major/minor target; deceptive, delayed and rootless resolutions may be omitted',
                'Borrowing is restricted to parallel natural-mode triads/sevenths; minor support includes natural and harmonic forms, not melodic minor',
                'Semitone and tension-resolution evidence is pitch-class presence across windows, not paired voices, actual motion, a cadence or audible resolution',
                'All chord competitors and extra notes remain; no ranking, probability, automatic edits or confirmed functional interpretation',
            ]}


def functional_markdown(result):
    lines = ['## 功能和声候选', '',
             '局部调性通过未校准门槛后才列解释；通过不等于确认，相关系数不作为正确率。所有调性/和弦解释并列保留。',
             '半音连接及张力解决仅说明前后音级存在，不证明同一声部实际移动或听感已解决。完整证据见 functional_harmony。', '']
    for hypothesis in result['hypotheses']:
        lines += ['### ' + hypothesis['harmony_hypothesis_id'], '',
                  '| 窗口 / 秒 | 局部调性状态 | 证据视图 / 解释（最多12条） |', '| --- | --- | --- |']
        for window in hypothesis['windows']:
            tonal = window['tonality']
            names = [k['name'] for k in tonal['evaluated_keys'] if k['id'] in tonal['accepted_key_ids']]
            for view in window['interpretations']:
                labels = ['%s: %s %s%s' % (item['key_id'], item['source_chord']['symbol'], item['kind'],
                          ' → ' + item['target_chord']['symbol'] if 'target_chord' in item else '') for item in view['readings']]
                shown = '; '.join(labels[:12]) or view['reason_if_empty']
                if len(labels) > 12:
                    shown += '；另%d条见JSON（未排名）' % (len(labels) - 12)
                lines.append('| %s / %.3f | %s: %s | %s / %s |' % (window['window_id'], window['start'],
                    tonal['status'], ', '.join(names) or '未知', view['basis'], shown))
        lines.append('')
    lines += ['- ' + text for text in result['limitations']]
    return '\n'.join(lines)
