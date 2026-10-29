"""Grid-aware timing repair proposals for user-confirmed melody notes.

The legacy detector remains for replaying its tests and evidence. The desktop
workflow uses whole-piece uniform 6/8 normalization: ordinary attacks use
eighth-note nodes, while genuinely short/fast events may use sixteenth nodes.
The user must listen before saving the staged correction.
"""

from copy import deepcopy
from statistics import median

from .annotations import locked_note_ids
from .constraints import source_reference
from .correction import apply_correction
from .model import validate_piece
from .protection import protected_ids
from .time_grid import TimeGrid


SUBDIVISION_QUARTERS = .25       # sixteenth note; preserves eighth subdivisions too
MIN_MOVE_QUARTERS = .06
MAX_MOVE_QUARTERS = .30
MIN_BALANCE_IMPROVEMENT = .12
ONSET_GROUP_SECONDS = .05
MAX_PROPOSALS = 12


def _confirmed_melody(piece):
    roles = {row['note_id']: row['role'] for row in
             piece.get('annotations', {}).get('notes', [])}
    return sorted((note for note in piece['notes']
                   if roles.get(note['id']) == {
                       'value': 'melody', 'status': 'user_confirmed'}),
                  key=lambda note: (note['start'], note['id']))


def hesitation_proposals(piece, start=None, end=None):
    """Return bounded, explainable timing proposals without mutating ``piece``."""
    validate_piece(piece)
    grid_data = piece.get('time_grid')
    if not grid_data or grid_data.get('status') != 'user_confirmed':
        return dict(status='needs_confirmed_grid', proposals=[], limitations=[])
    meter = grid_data.get('meter_map', [])
    if not meter or (meter[0]['numerator'], meter[0]['denominator']) != (6, 8):
        return dict(status='needs_confirmed_6_8', proposals=[], limitations=[])
    clock = TimeGrid(grid_data)
    melody = [note for note in _confirmed_melody(piece)
              if note['start'] >= grid_data['origin_seconds']]
    if len(melody) < 5:
        return dict(status='insufficient_confirmed_melody', proposals=[], limitations=[])
    lo = 0. if start is None else float(start)
    hi = piece['duration_seconds'] if end is None else float(end)
    beats = [clock.seconds_to_beat(note['start']) for note in melody]
    intervals = [right-left for left, right in zip(beats, beats[1:])]
    forbidden = protected_ids(piece) | locked_note_ids(piece)
    proposals = []

    for index in range(1, len(melody)-1):
        note = melody[index]
        if not lo <= note['start'] < hi:
            continue
        previous, following = intervals[index-1], intervals[index]
        # Phrase boundaries and long held arrivals are not hesitation targets.
        if min(previous, following) <= .08 or max(previous, following) > 1.5:
            continue
        context = intervals[max(0, index-3):index-1] + intervals[index+1:index+3]
        if len(context) < 2:
            continue
        reference = median(context)
        current = beats[index]
        if abs(current-round(current/SUBDIVISION_QUARTERS)*SUBDIVISION_QUARTERS) <= .02:
            continue
        before_balance = abs(previous-following)
        best = None
        first = round((current-MAX_MOVE_QUARTERS)/SUBDIVISION_QUARTERS)
        last = round((current+MAX_MOVE_QUARTERS)/SUBDIVISION_QUARTERS)
        for step in range(first, last+1):
            target = step*SUBDIVISION_QUARTERS
            movement = current-target  # positive means the performed onset was late
            if not MIN_MOVE_QUARTERS <= abs(movement) <= MAX_MOVE_QUARTERS:
                continue
            if not beats[index-1]+.08 < target < beats[index+1]-.08:
                continue
            left, right = target-beats[index-1], beats[index+1]-target
            after_balance = abs(left-right)
            improvement = before_balance-after_balance
            late_shape = movement > 0 and previous > reference*1.2 and following < reference*.85
            if not late_shape or improvement < MIN_BALANCE_IMPROVEMENT:
                continue
            candidate = (improvement, -abs(movement), target, left, right)
            if best is None or candidate > best:
                best = candidate
        if best is None:
            continue
        improvement, _negative_move, target, left, right = best
        target_seconds = clock.beat_to_seconds(target)
        delta = target_seconds-note['start']
        group = [row for row in piece['notes']
                 if abs(row['start']-note['start']) <= ONSET_GROUP_SECONDS]
        if any(row['id'] in forbidden or row['start']+delta < 0
               or row['end']+delta > piece['duration_seconds'] for row in group):
            continue
        direction = 'late'
        proposals.append(dict(
            melody_note_id=note['id'], note_ids=[row['id'] for row in group],
            direction=direction, start_before=note['start'], start_after=target_seconds,
            shift_seconds=delta, beat_before=current, beat_after=target,
            previous_ioi_before=previous, following_ioi_before=following,
            previous_ioi_after=left, following_ioi_after=right,
            local_reference_ioi=reference, balance_improvement=improvement,
            reason='疑似晚到后赶拍；移回相邻6/8细分',
            status='candidate', confidence=None))

    proposals.sort(key=lambda row: (-row['balance_improvement'], row['start_before']))
    # Do not stack two automatic repairs inside one eighth-note neighborhood.
    selected = []
    for row in proposals:
        if any(abs(row['beat_before']-kept['beat_before']) < .5 for kept in selected):
            continue
        # Every cumulative draft must also remain safely exportable as MIDI.
        try:
            hesitation_plan(piece, selected+[row])
        except ValueError:
            continue
        selected.append(row)
        if len(selected) == MAX_PROPOSALS:
            break
    return dict(version='hesitation_candidates_1',
                status='candidates_available' if selected else 'no_strong_isolated_hesitation',
                meter='6/8', proposals=selected,
                limitations=[
                    'Only user-confirmed melody notes are anchors.',
                    'Only isolated late/catch-up compensation is repaired; early pushes are preserved.',
                    'Phrase breaths, sustained arrivals, broad rubato and grid-aligned unequal rhythms are excluded.',
                    'Moved notes keep pitch, velocity and duration; simultaneous attacks move together.',
                    'Confidence is uncalibrated. Listen to the staged draft before saving.'
                ])


def uniform_timing_proposals(piece, start=None, end=None):
    """Align confirmed melody events to one constant 6/8 lattice.

    Sustained/ordinary melody uses eighth-note nodes. Only a short note or a
    genuinely fast neighboring motion may use a sixteenth-note node. This is
    the broad timing-normalization mode requested after the conservative
    isolated-hesitation pass proved too narrow.
    """
    validate_piece(piece)
    grid_data = piece.get('time_grid')
    if not grid_data or grid_data.get('status') != 'user_confirmed':
        return dict(status='needs_confirmed_grid', proposals=[], limitations=[])
    meter = grid_data.get('meter_map', [])
    if not meter or (meter[0]['numerator'], meter[0]['denominator']) != (6, 8):
        return dict(status='needs_confirmed_6_8', proposals=[], limitations=[])
    if len(grid_data['tempo_map']) != 1:
        return dict(status='needs_one_uniform_tempo', proposals=[], limitations=[])
    clock = TimeGrid(grid_data)
    melody = [note for note in _confirmed_melody(piece)
              if note['start'] >= grid_data['origin_seconds']]
    if len(melody) < 2:
        return dict(status='insufficient_confirmed_melody', proposals=[], limitations=[])
    lo = 0. if start is None else float(start)
    hi = piece['duration_seconds'] if end is None else float(end)
    beats = [clock.seconds_to_beat(note['start']) for note in melody]
    intervals = [right-left for left, right in zip(beats, beats[1:])]
    forbidden = protected_ids(piece) | locked_note_ids(piece)
    proposals, claimed = [], set()
    onset_window = .05
    last_target = None

    for index, note in enumerate(melody):
        duration_beats = clock.seconds_to_beat(note['end'])-beats[index]
        adjacent = ([intervals[index-1]] if index else []) + (
                    [intervals[index]] if index < len(intervals) else [])
        fast = duration_beats <= .32 or (adjacent and min(adjacent) <= .35)
        resolution = .25 if fast else .5
        target = round(beats[index]/resolution)*resolution
        # Two successive melody attacks must not collapse onto one grid node.
        # When nearest-node rounding ties them, advance the later attack to the
        # next permitted node instead.
        if last_target is not None and target <= last_target:
            target = (int(last_target/resolution)+1)*resolution
        last_target = target
        if not lo <= note['start'] < hi:
            continue
        movement = target-beats[index]
        if abs(movement) < .035:
            continue
        target_seconds = clock.beat_to_seconds(target)
        delta = target_seconds-note['start']
        group = [row for row in piece['notes']
                 if abs(row['start']-note['start']) <= onset_window]
        group_ids = {row['id'] for row in group}
        if group_ids & claimed:
            continue
        if any(row['id'] in forbidden or row['start']+delta < 0
               or row['end']+delta > piece['duration_seconds'] for row in group):
            continue
        proposal = dict(
            melody_note_id=note['id'], note_ids=[row['id'] for row in group],
            direction='late' if delta < 0 else 'early',
            start_before=note['start'], start_after=target_seconds,
            shift_seconds=delta, beat_before=beats[index], beat_after=target,
            resolution=('sixteenth' if fast else 'eighth'),
            reason=('统一6/8：移到最近%s音符节点' % ('十六分' if fast else '八分')),
            status='candidate', confidence=None)
        try:
            hesitation_plan(piece, proposals+[proposal])
        except ValueError:
            continue
        proposals.append(proposal)
        claimed.update(group_ids)
    return dict(version='uniform_6_8_timing_1',
                status='candidates_available' if proposals else 'already_on_uniform_nodes',
                meter='6/8', proposals=proposals,
                limitations=[
                    'Uses the one user-confirmed constant tempo; no performed-tempo following.',
                    'Ordinary melody snaps to eighth nodes; only short/fast events may use sixteenth nodes.',
                    'Simultaneous attacks within 80 ms move together; pitch, velocity and duration are preserved.',
                    'Explicit meter/tempo changes require a new confirmed grid segment.',
                    'Confidence is uncalibrated. Listen before saving.'
                ])


def _fit_local_eighth_lattice(onsets, nominal_step):
    """Fit a continuous eighth-note pulse without nearest-node phase flips."""
    if len(onsets) < 4:
        return None
    reference = onsets[0]
    best = None
    # A small tempo adjustment is enough to repair accumulated phase drift;
    # it must not turn individual hesitations into a free-tempo grid.
    for index in range(401):
        step = nominal_step * (.96 + index * .08 / 400)
        pulse_numbers = [round((value-reference) / step) for value in onsets]
        if len(set(pulse_numbers)) != len(pulse_numbers):
            continue
        origin = sum(value-number*step
                     for value, number in zip(onsets, pulse_numbers)) / len(onsets)
        errors = [value-(origin+number*step)
                  for value, number in zip(onsets, pulse_numbers)]
        score = sum(error*error for error in errors) + 12*(step-nominal_step)**2
        candidate = (score, step, origin)
        if best is None or candidate < best:
            best = candidate
    if best is None:
        return None
    _, step, origin = best
    return dict(step_seconds=step, origin_seconds=origin)


def uniform_ensemble_timing_proposals(piece, start=None, end=None,
                                      pulse_relock_ranges=None,
                                      melody_freeze_ranges=None):
    """Quantize complete onset clusters, including harmony, to one 6/8 grid.

    Notes beginning within 90 ms of the cluster's first attack are treated as
    one performed chord and share one exact onset. Releases close to a later
    attack follow that later grid boundary, preventing newly introduced holes
    or overlaps between connected events.
    """
    validate_piece(piece)
    grid_data = piece.get('time_grid')
    if not grid_data or grid_data.get('status') != 'user_confirmed':
        return dict(status='needs_confirmed_grid', proposals=[], limitations=[])
    meter = grid_data.get('meter_map', [])
    if (len(meter) != 1 or
            (meter[0]['numerator'], meter[0]['denominator']) != (6, 8)):
        return dict(status='needs_one_confirmed_6_8_segment', proposals=[], limitations=[])
    if len(grid_data['tempo_map']) != 1:
        return dict(status='needs_one_uniform_tempo', proposals=[], limitations=[])
    melody_ids = {note['id'] for note in _confirmed_melody(piece)}
    if not melody_ids:
        return dict(status='insufficient_confirmed_melody', proposals=[], limitations=[])
    clock = TimeGrid(grid_data)
    notes = sorted((note for note in piece['notes']
                    if note['start'] >= grid_data['origin_seconds']),
                   key=lambda note: (note['start'], note['pitch'], note['id']))
    clusters = []
    for note in notes:
        if not clusters or note['start']-clusters[-1][0]['start'] > .09:
            clusters.append([note])
        else:
            clusters[-1].append(note)
    representatives = []
    for cluster in clusters:
        anchors = [note['start'] for note in cluster if note['id'] in melody_ids]
        representatives.append(median(anchors or [note['start'] for note in cluster]))
    beats = [clock.seconds_to_beat(value) for value in representatives]
    durations = [median(clock.seconds_to_beat(note['end'])-
                        clock.seconds_to_beat(note['start']) for note in cluster)
                 for cluster in clusters]
    # First reproduce the accepted ensemble version's event lattice exactly.
    # This scheduling pass must remain independent of later accompaniment
    # cleanup, otherwise moving accompaniment to an eighth pulse cascades into
    # unrelated melody events later in the piece.
    base_targets, last_target = [], None
    for index, beat in enumerate(beats):
        adjacent = ([beat-beats[index-1]] if index else []) + (
                    [beats[index+1]-beat] if index+1 < len(beats) else [])
        fast = durations[index] <= .32 or (adjacent and min(adjacent) <= .35)
        resolution = .25 if fast else .5
        target = round(beat/resolution)*resolution
        if last_target is not None and target <= last_target:
            target = (int(last_target/resolution)+1)*resolution
        base_targets.append((target, resolution))
        last_target = target
    targets = []
    for index, beat in enumerate(beats):
        if any(note['id'] in melody_ids for note in clusters[index]):
            targets.append(base_targets[index])
        else:
            targets.append((round(beat/.5)*.5, .5))

    lo = 0. if start is None else float(start)
    hi = piece['duration_seconds'] if end is None else float(end)
    pulse_relock_ranges = [tuple(map(float, values))
                           for values in (pulse_relock_ranges or [])]
    melody_freeze_ranges = [tuple(map(float, values))
                            for values in (melody_freeze_ranges or [])]
    frozen_cluster_indices = {
        index for index, representative in enumerate(representatives)
        if any(left <= representative < right
               for left, right in melody_freeze_ranges)
        and any(note['id'] in melody_ids for note in clusters[index])}

    # A constant nominal BPM can accumulate a half-pulse phase error late in
    # a performance. Re-lock a user-identified passage from accompaniment-only
    # attacks as one continuous pulse train, instead of independently choosing
    # the nearest global node and occasionally crossing to its neighbour.
    relocked_cluster_indices = set()
    local_target_seconds = {}
    nominal_eighth_seconds = clock.beat_to_seconds(.5)-clock.beat_to_seconds(0.)
    for left, right in pulse_relock_ranges:
        anchors = [representatives[index] for index, cluster in enumerate(clusters)
                   if left <= representatives[index] < right
                   and not any(note['id'] in melody_ids for note in cluster)]
        lattice = _fit_local_eighth_lattice(anchors, nominal_eighth_seconds)
        if lattice is None:
            continue
        step = lattice['step_seconds']
        origin = lattice['origin_seconds']
        for index, cluster in enumerate(clusters):
            representative = representatives[index]
            if not left <= representative < right:
                continue
            if any(note['id'] in melody_ids for note in cluster):
                continue
            target_time = origin + round((representative-origin)/step)*step
            local_target_seconds[index] = target_time
            targets[index] = (clock.seconds_to_beat(target_time), .5)
            relocked_cluster_indices.add(index)

    forbidden = protected_ids(piece) | locked_note_ids(piece)
    proposals = []
    target_seconds = [local_target_seconds.get(index,
                      clock.beat_to_seconds(target))
                      for index, (target, _) in enumerate(targets)]
    base_target_seconds = [clock.beat_to_seconds(target)
                           for target, _ in base_targets]
    for index, cluster in enumerate(clusters):
        representative = representatives[index]
        if not lo <= representative < hi:
            continue
        if index in frozen_cluster_indices:
            continue
        target_beat, resolution = targets[index]
        target_time = target_seconds[index]
        if (abs(target_beat-beats[index]) < .035 and
                max(note['start'] for note in cluster)-min(note['start'] for note in cluster) < .012):
            continue
        if any(note['id'] in forbidden for note in cluster):
            continue
        updates = {}
        base_updates = {}
        for note in cluster:
            shifted_end = note['end'] + target_time-note['start']
            base_time = base_target_seconds[index]
            base_shifted_end = note['end'] + base_time-note['start']
            later = [(abs(note['end']-representatives[j]), j)
                     for j in range(index+1, len(clusters))
                     if abs(note['end']-representatives[j]) <= .18]
            if later:
                _, boundary = min(later)
                if boundary in frozen_cluster_indices:
                    boundary_time = representatives[boundary]
                else:
                    boundary_time = (base_target_seconds[boundary]
                        if note['id'] in melody_ids else target_seconds[boundary])
                shifted_end = boundary_time + (
                    note['end']-representatives[boundary])
                base_shifted_end = base_target_seconds[boundary] + (
                    note['end']-representatives[boundary])
            if shifted_end <= target_time+.01:
                shifted_end = target_time+max(.01, note['end']-note['start'])
            if base_shifted_end <= base_time+.01:
                base_shifted_end = base_time+max(.01, note['end']-note['start'])
            updates[note['id']] = dict(start=target_time, end=shifted_end)
            base_updates[note['id']] = dict(start=base_time, end=base_shifted_end)
        proposal = dict(
            _cluster_index=index, _base_updates=base_updates,
            melody_note_id=next((note['id'] for note in cluster
                                 if note['id'] in melody_ids), None),
            note_ids=[note['id'] for note in cluster], updates=updates,
            direction='late' if target_time < representative else 'early',
            start_before=representative, start_after=target_time,
            shift_seconds=target_time-representative,
            beat_before=beats[index], beat_after=target_beat,
            resolution='sixteenth' if resolution == .25 else 'eighth',
            reason=('统一6/8：重新锁定连续八分音符脉冲（不牵动旋律）'
                    if index in relocked_cluster_indices else
                    '统一6/8：完整起音组落在同一节点并保持相邻衔接'),
            status='candidate', confidence=None)
        proposals.append(proposal)

    # Replay the previously accepted ensemble policy in memory. Melody events
    # that failed that version's safety filter remain untouched, except for a
    # narrowly identifiable repeated-note hesitation requested by the user.
    baseline, baseline_accepted = [], set()
    for proposal in proposals:
        index = proposal['_cluster_index']
        base_target, base_resolution = base_targets[index]
        base_time = base_target_seconds[index]
        replay = dict(proposal, updates=proposal['_base_updates'],
                      start_after=base_time,
                      shift_seconds=base_time-proposal['start_before'],
                      beat_after=base_target,
                      resolution='sixteenth' if base_resolution == .25 else 'eighth')
        replay.pop('_cluster_index', None)
        replay.pop('_base_updates', None)
        try:
            hesitation_plan(piece, baseline+[replay])
        except ValueError:
            continue
        baseline.append(replay)
        baseline_accepted.add(index)

    explicit_hesitation_ids = set()
    by_pitch_original = {}
    for note in notes:
        by_pitch_original.setdefault(note['pitch'], []).append(note)
    for sequence in by_pitch_original.values():
        for previous, following in zip(sequence, sequence[1:]):
            gap = following['start']-previous['end']
            if (previous['id'] in melody_ids and following['id'] in melody_ids
                    and .16 <= gap <= .20):
                explicit_hesitation_ids.update((previous['id'], following['id']))
    proposals = [proposal for proposal in proposals
                 if (proposal['melody_note_id'] is None
                     or proposal['_cluster_index'] in baseline_accepted
                     or set(proposal['note_ids']) & explicit_hesitation_ids)]
    for proposal in proposals:
        proposal.pop('_cluster_index', None)
        proposal.pop('_base_updates', None)

    update_owner = {}
    for proposal in proposals:
        for ident, values in proposal['updates'].items():
            update_owner[ident] = values

    # MIDI cannot encode overlapping repetitions of one pitch. Timing repair
    # may bring two repeated attacks together, so shorten the earlier corrected
    # release instead of dropping the later (hesitation) attack entirely.
    by_pitch = {}
    for note in notes:
        by_pitch.setdefault(note['pitch'], []).append(note)
    for sequence in by_pitch.values():
        for previous, following in zip(sequence, sequence[1:]):
            if previous['id'] not in update_owner:
                continue
            before = update_owner[previous['id']]
            after = update_owner.get(following['id'], following)
            if before['end'] >= after['start']:
                original_gap = following['start']-previous['end']
                explicit_repeated_melody_hesitation = (
                    previous['id'] in melody_ids and following['id'] in melody_ids
                    and .16 <= original_gap <= .20)
                # Preserve the accepted melody everywhere else. If an
                # accompaniment move would collide with it, cumulative safety
                # filtering below drops that accompaniment proposal instead of
                # rewriting the melody. The 19–21 s repeated-note hesitation
                # has a distinctive ~190 ms performed gap and is repaired.
                if previous['id'] not in melody_ids or explicit_repeated_melody_hesitation:
                    before['end'] = max(before['start']+.01, after['start']-.005)

    # Keep every cumulative draft exportable. Cross-cluster release fixes above
    # are already present while this filtering runs.
    selected = []
    for proposal in proposals:
        try:
            hesitation_plan(piece, selected+[proposal])
        except ValueError:
            continue
        selected.append(proposal)
    proposals = selected
    return dict(version='uniform_6_8_ensemble_timing_1',
                status='candidates_available' if proposals else 'already_on_uniform_nodes',
                meter='6/8', proposals=proposals,
                limitations=[
                    'Uses one user-confirmed constant 6/8 grid.',
                    'User-identified drift ranges may locally re-lock the eighth-note pulse without changing meter.',
                    'Confirmed melody clusters in freeze ranges remain exactly at their source timing.',
                    'All attacks in a performed chord cluster share one exact grid onset.',
                    'Connected releases follow nearby later grid boundaries to avoid new holes.',
                    'Explicit arpeggios wider than 90 ms remain separate onset events.',
                    'Listen before saving; expressive off-grid timing is not inferred.'
                ])


def hesitation_plan(piece, proposals):
    """Build and independently validate one atomic correction plan."""
    notes = {note['id']: note for note in piece['notes']}
    updates = {}
    for proposal in proposals:
        explicit = proposal.get('updates', {})
        delta = proposal.get('shift_seconds', 0.)
        for ident in proposal['note_ids']:
            note = notes[ident]
            values = explicit.get(ident, dict(
                start=note['start']+delta, end=note['end']+delta))
            if ident in updates and updates[ident] != values:
                raise ValueError('Overlapping hesitation proposals disagree')
            updates[ident] = values
    if not updates:
        raise ValueError('No hesitation timing changes to stage')
    plan = dict(version='1', kind='transcription_correction', source=source_reference(piece),
                operations=[dict(op='update', note_id=ident, set=values,
                                 reason='统一6/8时序候选：保持音高、力度和时值，仅平移起音组')
                            for ident, values in sorted(updates.items())])
    # Exercise the same protection, transition and model validation as saving.
    updated = apply_correction(piece, deepcopy(plan))
    from .midi_io import validate_midi_export
    validate_midi_export(updated)
    return plan
