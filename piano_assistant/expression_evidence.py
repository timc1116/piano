"""Observed pacing and register, never inferred emotion or permission.

80ms attack clustering describes approximate simultaneity, not beats. Equal-time
windows describe development without inventing phrases. Register views are not hands.
"""
from statistics import median


def pacing(notes, start, end):
    attacks = sorted(n['start'] for n in notes if start <= n['start'] < end)
    groups = []
    for time in attacks:
        if not groups or time - groups[-1] > .08:
            groups.append(time)
    intervals = [b-a for a,b in zip(groups, groups[1:])]
    return {
        'note_attacks': len(attacks), 'attack_groups': len(groups),
        'group_interval_seconds': {'min': min(intervals), 'median': median(intervals),
                                   'max': max(intervals)} if intervals else None,
        'basis': '80ms anchored attack groups; seconds, not beats',
    }


def _views(piece):
    notes = piece.get('notes', [])
    yield 'all_notes', notes
    if notes:
        split = median(n['pitch'] for n in notes)
        yield 'lower_register_proxy', [n for n in notes if n['pitch'] < split]
        yield 'upper_register_proxy', [n for n in notes if n['pitch'] >= split]
    confirmed = {r['note_id'] for r in piece.get('annotations', {}).get('notes', [])
                 if r['role']['status'] == 'user_confirmed' and r['role']['value'] == 'melody'}
    if confirmed:
        yield 'user_labelled_melody_notes', [n for n in notes if n['id'] in confirmed]


def expression_evidence(piece, start, end):
    notes = piece.get('notes', [])
    duration = piece.get('duration_seconds', max((n['end'] for n in notes), default=0.))
    timeline = []
    for index in range(8):
        a,b = duration*index/8, duration*(index+1)/8
        timeline.append({'start': a, 'end': b, 'observed_pacing': pacing(notes,a,b)})
    return {
        'version': 'expression_observations_1',
        'emotional_interpretation': 'not established; use current user intent and disclose inference',
        'tempo_status': piece.get('tempo', {}).get('status', 'unknown'),
        'phrase_status': 'these windows do not establish phrases or emotional arcs',
        'pitch_split': median(n['pitch'] for n in notes) if notes else None,
        'local_views': {name:pacing(rows,start,end) for name,rows in _views(piece)},
        'global_equal_time_windows': timeline,
        'limitations': [
            'Register proxies can mix melody and accompaniment; they are not voice or hand assignments.',
            'User-labelled melody view may cover only some melody notes.',
            'Attack intervals are performed pacing, not BPM, note values, mood or taste.',
            'A gap between attacks can contain held or pedalled sound and can carry expression.',
            'Changing pacing may be intentional; no numerical threshold establishes musical failure.'
        ],
    }


def compare_expression(before, after):
    """Post-generation factual review. Does not rank, accept, or reject candidates.

    Each edited area is compared to the SAME baseline register split. Neighbour
    windows provide context, not phrase claims. The caller retains source binding.
    """
    old = {n['id']:n for n in before['notes']}
    new = {n['id']:n for n in after['notes']}
    fields = ('pitch','start','end','velocity')
    changed = sorted(k for k in old.keys() & new.keys()
                     if any(old[k][f] != new[k][f] for f in fields))
    added, deleted = sorted(new.keys()-old.keys()), sorted(old.keys()-new.keys())
    times = sorted([new[k]['start'] for k in added] + [old[k]['start'] for k in deleted]
                   + [time for k in changed for time in (old[k]['start'],new[k]['start'])])
    # Merge overlapping context spans; do not pretend each edit is a phrase.
    windows = []
    duration = max(before['duration_seconds'], after['duration_seconds'])
    for time in times:
        a,b = max(0.,time-2), min(duration,time+2)
        if windows and a <= windows[-1][1]:
            windows[-1][1] = max(windows[-1][1],b)
        else:
            windows.append([a,b])
    split = median(n['pitch'] for n in before['notes']) if before['notes'] else None
    rows = []
    for a,b in windows:
        views = {}
        for name, predicate in [('all_notes',lambda n:True),
                                ('lower_register_proxy',lambda n:split is not None and n['pitch']<split),
                                ('upper_register_proxy',lambda n:split is not None and n['pitch']>=split)]:
            views[name] = {'before':pacing([n for n in old.values() if predicate(n)],a,b),
                           'after':pacing([n for n in new.values() if predicate(n)],a,b)}
        rows.append({'start':a,'end':b,'views':views})
    return {'version':'expression_comparison_1', 'added_ids':added, 'deleted_ids':deleted,
            'changed_ids':changed, 'baseline_pitch_split':split,'local_comparisons':rows,
            'musical_verdict':'requires listening; these observations do not establish improvement',
            'limitations':['2-second context margins are not phrase boundaries.',
                           '80ms grouping can merge fast ornaments or split rolled attacks.',
                           'No audio listening, hand inference, or calibrated emotion score.']}
