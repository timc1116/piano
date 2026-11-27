"""Observed pacing and register, never inferred emotion or permission.

80ms attack clustering describes approximate simultaneity, not beats. Equal-time
windows describe development without inventing phrases. Register views are not hands.
"""
from statistics import median


def pacing(notes, start, end):
    # Order the entries for attacks.
    attacks = sorted(n['start'] for n in notes if start <= n['start'] < end)
    groups = []
    # Process time from attacks.
    for time in attacks:
        # Handle the case where not groups or time - groups[-1] > 0.08.
        if not groups or time - groups[-1] > .08:
            # Collect time in groups.
            groups.append(time)
    # Collect the selected entries as intervals.
    intervals = [b-a for a,b in zip(groups, groups[1:])]
    return {
        'note_attacks': len(attacks), 'attack_groups': len(groups),
        'group_interval_seconds': {'min': min(intervals), 'median': median(intervals),
                                   'max': max(intervals)} if intervals else None,
        'basis': '80ms anchored attack groups; seconds, not beats',
    }


def _views(piece):
    # Look up 'notes' on piece for notes.
    notes = piece.get('notes', [])
    yield 'all_notes', notes
    # Handle the case where notes.
    if notes:
        # Use median to compute split.
        split = median(n['pitch'] for n in notes)
        yield 'lower_register_proxy', [n for n in notes if n['pitch'] < split]
        yield 'upper_register_proxy', [n for n in notes if n['pitch'] >= split]
    # Deduplicate entries for confirmed.
    confirmed = {r['note_id'] for r in piece.get('annotations', {}).get('notes', [])
                 if r['role']['status'] == 'user_confirmed' and r['role']['value'] == 'melody'}
    # Handle the case where confirmed.
    if confirmed:
        yield 'user_labelled_melody_notes', [n for n in notes if n['id'] in confirmed]


def expression_evidence(piece, start, end):
    # Look up 'notes' on piece for notes.
    notes = piece.get('notes', [])
    # Look up 'duration_seconds' on piece for duration.
    duration = piece.get('duration_seconds', max((n['end'] for n in notes), default=0.))
    # Start an empty list for timeline.
    timeline = []
    # Process index from range(8).
    for index in range(8):
        a,b = duration*index/8, duration*(index+1)/8
        # Collect this entry in timeline.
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


# Compare expression.
def compare_expression(before, after):
    """Post-generation factual review. Does not rank, accept, or reject candidates.

    Each edited area is compared to the SAME baseline register split. Neighbour
    windows provide context, not phrase claims. The caller retains source binding.
    """
    # Index the selected entries as old.
    old = {n['id']:n for n in before['notes']}
    # Index the selected entries as new.
    new = {n['id']:n for n in after['notes']}
    fields = ('pitch','start','end','velocity')
    # Order the entries for changed.
    changed = sorted(k for k in old.keys() & new.keys()
                     if any(old[k][f] != new[k][f] for f in fields))
    added, deleted = sorted(new.keys()-old.keys()), sorted(old.keys()-new.keys())
    # Order the entries for times.
    times = sorted([new[k]['start'] for k in added] + [old[k]['start'] for k in deleted]
                   + [time for k in changed for time in (old[k]['start'],new[k]['start'])])
    # Merge overlapping context spans; do not pretend each edit is a phrase.
    windows = []
    # Take the largest value for duration.
    duration = max(before['duration_seconds'], after['duration_seconds'])
    # Process time from times.
    for time in times:
        a,b = max(0.,time-2), min(duration,time+2)
        # Handle the case where windows and a <= windows[-1][1].
        if windows and a <= windows[-1][1]:
            # Take the largest value for windows[-1][1].
            windows[-1][1] = max(windows[-1][1],b)
        else:
            # Collect a, b in windows.
            windows.append([a,b])
    # Choose split based on before['notes'].
    split = median(n['pitch'] for n in before['notes']) if before['notes'] else None
    rows = []
    # Process a, b from windows.
    for a,b in windows:
        views = {}
        # Process each name, predicate.
        for name, predicate in [('all_notes',lambda n:True),
                                ('lower_register_proxy',lambda n:split is not None and n['pitch']<split),
                                ('upper_register_proxy',lambda n:split is not None and n['pitch']>=split)]:
            views[name] = {'before':pacing([n for n in old.values() if predicate(n)],a,b),
                           'after':pacing([n for n in new.values() if predicate(n)],a,b)}
        # Collect this entry in rows.
        rows.append({'start':a,'end':b,'views':views})
    return {'version':'expression_comparison_1', 'added_ids':added, 'deleted_ids':deleted,
            'changed_ids':changed, 'baseline_pitch_split':split,'local_comparisons':rows,
            'musical_verdict':'requires listening; these observations do not establish improvement',
            'limitations':['2-second context margins are not phrase boundaries.',
                           '80ms grouping can merge fast ornaments or split rolled attacks.',
                           'No audio listening, hand inference, or calibrated emotion score.']}
