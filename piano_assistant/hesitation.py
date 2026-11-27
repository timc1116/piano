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
    # Index the selected entries as roles.
    roles = {row['note_id']: row['role'] for row in
             piece.get('annotations', {}).get('notes', [])}
    return sorted((note for note in piece['notes']
                   if roles.get(note['id']) == {
                       'value': 'melody', 'status': 'user_confirmed'}),
                  key=lambda note: (note['start'], note['id']))


def hesitation_proposals(piece, start=None, end=None):
    """Return bounded, explainable timing proposals without mutating ``piece``."""
    # Validate piece.
    validate_piece(piece)
    # Look up 'time_grid' on piece for grid data.
    grid_data = piece.get('time_grid')
    # Exit early when not grid_data or grid_data.get('status') != 'user_confirmed'.
    if not grid_data or grid_data.get('status') != 'user_confirmed':
        return dict(status='needs_confirmed_grid', proposals=[], limitations=[])
    # Look up 'meter_map' on grid data for meter.
    meter = grid_data.get('meter_map', [])
    if not meter or (meter[0]['numerator'], meter[0]['denominator']) != (6, 8):
        return dict(status='needs_confirmed_6_8', proposals=[], limitations=[])
    # Use time grid to compute clock.
    clock = TimeGrid(grid_data)
    # Collect the selected entries as melody.
    melody = [note for note in _confirmed_melody(piece)
              if note['start'] >= grid_data['origin_seconds']]
    # Exit early when len(melody) < 5.
    if len(melody) < 5:
        return dict(status='insufficient_confirmed_melody', proposals=[], limitations=[])
    # Choose lo based on start is None.
    lo = 0. if start is None else float(start)
    # Choose hi based on end is None.
    hi = piece['duration_seconds'] if end is None else float(end)
    # Collect the selected entries as beats.
    beats = [clock.seconds_to_beat(note['start']) for note in melody]
    # Collect the selected entries as intervals.
    intervals = [right-left for left, right in zip(beats, beats[1:])]
    # Combine the flags or values for forbidden.
    forbidden = protected_ids(piece) | locked_note_ids(piece)
    # Start an empty list for proposals.
    proposals = []

    # Process index from range(1, len(melody) - 1).
    for index in range(1, len(melody)-1):
        note = melody[index]
        # Skip this entry when not lo <= note['start'] < hi.
        if not lo <= note['start'] < hi:
            continue
        previous, following = intervals[index-1], intervals[index]
        # Phrase boundaries and long held arrivals are not hesitation targets.
        if min(previous, following) <= .08 or max(previous, following) > 1.5:
            continue
        # Combine the values for context.
        context = intervals[max(0, index-3):index-1] + intervals[index+1:index+3]
        # Skip this entry when len(context) < 2.
        if len(context) < 2:
            continue
        # Use median to compute reference.
        reference = median(context)
        current = beats[index]
        if abs(current-round(current/SUBDIVISION_QUARTERS)*SUBDIVISION_QUARTERS) <= .02:
            continue
        # Use abs to compute before balance.
        before_balance = abs(previous-following)
        best = None
        # Round the computed first.
        first = round((current-MAX_MOVE_QUARTERS)/SUBDIVISION_QUARTERS)
        # Round the computed last.
        last = round((current+MAX_MOVE_QUARTERS)/SUBDIVISION_QUARTERS)
        # Process step from range(first, last + 1).
        for step in range(first, last+1):
            # Scale the value for target.
            target = step*SUBDIVISION_QUARTERS
            movement = current-target  # positive means the performed onset was late
            if not MIN_MOVE_QUARTERS <= abs(movement) <= MAX_MOVE_QUARTERS:
                continue
            # Skip this entry when not beats[index - 1] + 0.08 < target < beats[index + 1] - 0.08.
            if not beats[index-1]+.08 < target < beats[index+1]-.08:
                continue
            left, right = target-beats[index-1], beats[index+1]-target
            # Use abs to compute after balance.
            after_balance = abs(left-right)
            # Subtract to find improvement.
            improvement = before_balance-after_balance
            late_shape = movement > 0 and previous > reference*1.2 and following < reference*.85
            # Skip this entry when not late_shape or improvement < MIN_BALANCE_IMPROVEMENT.
            if not late_shape or improvement < MIN_BALANCE_IMPROVEMENT:
                continue
            candidate = (improvement, -abs(movement), target, left, right)
            # Handle the case where best is None or candidate > best.
            if best is None or candidate > best:
                best = candidate
        # Handle a missing best.
        if best is None:
            continue
        improvement, _negative_move, target, left, right = best
        # Use beat to seconds on clock to compute target seconds.
        target_seconds = clock.beat_to_seconds(target)
        # Subtract to find delta.
        delta = target_seconds-note['start']
        # Collect the selected entries as group.
        group = [row for row in piece['notes']
                 if abs(row['start']-note['start']) <= ONSET_GROUP_SECONDS]
        if any(row['id'] in forbidden or row['start']+delta < 0
               or row['end']+delta > piece['duration_seconds'] for row in group):
            continue
        direction = 'late'
        # Collect this entry in proposals.
        proposals.append(dict(
            melody_note_id=note['id'], note_ids=[row['id'] for row in group],
            direction=direction, start_before=note['start'], start_after=target_seconds,
            shift_seconds=delta, beat_before=current, beat_after=target,
            previous_ioi_before=previous, following_ioi_before=following,
            previous_ioi_after=left, following_ioi_after=right,
            local_reference_ioi=reference, balance_improvement=improvement,
            reason='疑似晚到后赶拍；移回相邻6/8细分',
            status='candidate', confidence=None))

    # Sort on proposals.
    proposals.sort(key=lambda row: (-row['balance_improvement'], row['start_before']))
    # Do not stack two automatic repairs inside one eighth-note neighborhood.
    selected = []
    # Process row from proposals.
    for row in proposals:
        if any(abs(row['beat_before']-kept['beat_before']) < .5 for kept in selected):
            continue
        # Every cumulative draft must also remain safely exportable as MIDI.
        try:
            # Hesitation plan.
            hesitation_plan(piece, selected+[row])
        except ValueError:
            continue
        # Collect row in selected.
        selected.append(row)
        # Handle the case where len(selected) == MAX_PROPOSALS.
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
    # Validate piece.
    validate_piece(piece)
    # Look up 'time_grid' on piece for grid data.
    grid_data = piece.get('time_grid')
    # Exit early when not grid_data or grid_data.get('status') != 'user_confirmed'.
    if not grid_data or grid_data.get('status') != 'user_confirmed':
        return dict(status='needs_confirmed_grid', proposals=[], limitations=[])
    # Look up 'meter_map' on grid data for meter.
    meter = grid_data.get('meter_map', [])
    if not meter or (meter[0]['numerator'], meter[0]['denominator']) != (6, 8):
        return dict(status='needs_confirmed_6_8', proposals=[], limitations=[])
    # Exit early when len(grid_data['tempo_map']) != 1.
    if len(grid_data['tempo_map']) != 1:
        return dict(status='needs_one_uniform_tempo', proposals=[], limitations=[])
    # Use time grid to compute clock.
    clock = TimeGrid(grid_data)
    # Collect the selected entries as melody.
    melody = [note for note in _confirmed_melody(piece)
              if note['start'] >= grid_data['origin_seconds']]
    # Exit early when len(melody) < 2.
    if len(melody) < 2:
        return dict(status='insufficient_confirmed_melody', proposals=[], limitations=[])
    # Choose lo based on start is None.
    lo = 0. if start is None else float(start)
    # Choose hi based on end is None.
    hi = piece['duration_seconds'] if end is None else float(end)
    # Collect the selected entries as beats.
    beats = [clock.seconds_to_beat(note['start']) for note in melody]
    # Collect the selected entries as intervals.
    intervals = [right-left for left, right in zip(beats, beats[1:])]
    # Combine the flags or values for forbidden.
    forbidden = protected_ids(piece) | locked_note_ids(piece)
    # Assemble the tuple for proposals, claimed.
    proposals, claimed = [], set()
    onset_window = .05
    last_target = None

    # Process index, note from enumerate(melody).
    for index, note in enumerate(melody):
        # Subtract to find duration beats.
        duration_beats = clock.seconds_to_beat(note['end'])-beats[index]
        # Combine the values for adjacent.
        adjacent = ([intervals[index-1]] if index else []) + (
                    [intervals[index]] if index < len(intervals) else [])
        # Evaluate the condition for fast.
        fast = duration_beats <= .32 or (adjacent and min(adjacent) <= .35)
        # Choose resolution based on fast.
        resolution = .25 if fast else .5
        # Scale the value for target.
        target = round(beats[index]/resolution)*resolution
        # Two successive melody attacks must not collapse onto one grid node.
        # When nearest-node rounding ties them, advance the later attack to the
        # next permitted node instead.
        if last_target is not None and target <= last_target:
            # Scale the value for target.
            target = (int(last_target/resolution)+1)*resolution
        last_target = target
        # Skip this entry when not lo <= note['start'] < hi.
        if not lo <= note['start'] < hi:
            continue
        # Subtract to find movement.
        movement = target-beats[index]
        # Skip this entry when abs(movement) < 0.035.
        if abs(movement) < .035:
            continue
        # Use beat to seconds on clock to compute target seconds.
        target_seconds = clock.beat_to_seconds(target)
        # Subtract to find delta.
        delta = target_seconds-note['start']
        # Collect the selected entries as group.
        group = [row for row in piece['notes']
                 if abs(row['start']-note['start']) <= onset_window]
        # Deduplicate entries for group ids.
        group_ids = {row['id'] for row in group}
        # Skip this entry when group_ids & claimed.
        if group_ids & claimed:
            continue
        if any(row['id'] in forbidden or row['start']+delta < 0
               or row['end']+delta > piece['duration_seconds'] for row in group):
            continue
        # Snapshot proposal as a dict.
        proposal = dict(
            melody_note_id=note['id'], note_ids=[row['id'] for row in group],
            direction='late' if delta < 0 else 'early',
            start_before=note['start'], start_after=target_seconds,
            shift_seconds=delta, beat_before=beats[index], beat_after=target,
            resolution=('sixteenth' if fast else 'eighth'),
            reason=('统一6/8：移到最近%s音符节点' % ('十六分' if fast else '八分')),
            status='candidate', confidence=None)
        try:
            # Hesitation plan.
            hesitation_plan(piece, proposals+[proposal])
        except ValueError:
            continue
        # Collect proposal in proposals.
        proposals.append(proposal)
        # Merge these entries into claimed.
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


# Fit local eighth lattice.
def _fit_local_eighth_lattice(onsets, nominal_step):
    """Fit a continuous eighth-note pulse without nearest-node phase flips."""
    # Exit early when len(onsets) < 4.
    if len(onsets) < 4:
        return None
    reference = onsets[0]
    best = None
    # A small tempo adjustment is enough to repair accumulated phase drift;
    # it must not turn individual hesitations into a free-tempo grid.
    for index in range(401):
        # Scale the value for step.
        step = nominal_step * (.96 + index * .08 / 400)
        # Collect the selected entries as pulse numbers.
        pulse_numbers = [round((value-reference) / step) for value in onsets]
        # Skip this entry when len(set(pulse_numbers)) != len(pulse_numbers).
        if len(set(pulse_numbers)) != len(pulse_numbers):
            continue
        # Divide to calculate origin.
        origin = sum(value-number*step
                     for value, number in zip(onsets, pulse_numbers)) / len(onsets)
        # Collect the selected entries as errors.
        errors = [value-(origin+number*step)
                  for value, number in zip(onsets, pulse_numbers)]
        # Combine the values for score.
        score = sum(error*error for error in errors) + 12*(step-nominal_step)**2
        candidate = (score, step, origin)
        # Handle the case where best is None or candidate < best.
        if best is None or candidate < best:
            best = candidate
    # Handle a missing best.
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
    # Validate piece.
    validate_piece(piece)
    # Look up 'time_grid' on piece for grid data.
    grid_data = piece.get('time_grid')
    # Exit early when not grid_data or grid_data.get('status') != 'user_confirmed'.
    if not grid_data or grid_data.get('status') != 'user_confirmed':
        return dict(status='needs_confirmed_grid', proposals=[], limitations=[])
    # Look up 'meter_map' on grid data for meter.
    meter = grid_data.get('meter_map', [])
    if (len(meter) != 1 or
            (meter[0]['numerator'], meter[0]['denominator']) != (6, 8)):
        return dict(status='needs_one_confirmed_6_8_segment', proposals=[], limitations=[])
    # Exit early when len(grid_data['tempo_map']) != 1.
    if len(grid_data['tempo_map']) != 1:
        return dict(status='needs_one_uniform_tempo', proposals=[], limitations=[])
    # Deduplicate entries for melody ids.
    melody_ids = {note['id'] for note in _confirmed_melody(piece)}
    # Exit early when no melody ids.
    if not melody_ids:
        return dict(status='insufficient_confirmed_melody', proposals=[], limitations=[])
    # Use time grid to compute clock.
    clock = TimeGrid(grid_data)
    # Order the entries for notes.
    notes = sorted((note for note in piece['notes']
                    if note['start'] >= grid_data['origin_seconds']),
                   key=lambda note: (note['start'], note['pitch'], note['id']))
    # Start an empty list for clusters.
    clusters = []
    # Process note from notes.
    for note in notes:
        # Handle the case where not clusters or note['start'] - clusters[-1][0]['start'] > 0.09.
        if not clusters or note['start']-clusters[-1][0]['start'] > .09:
            # Collect note in clusters.
            clusters.append([note])
        else:
            # Collect note in clusters[-1].
            clusters[-1].append(note)
    representatives = []
    # Process cluster from clusters.
    for cluster in clusters:
        # Collect the selected entries as anchors.
        anchors = [note['start'] for note in cluster if note['id'] in melody_ids]
        # Collect this entry in representatives.
        representatives.append(median(anchors or [note['start'] for note in cluster]))
    # Collect the selected entries as beats.
    beats = [clock.seconds_to_beat(value) for value in representatives]
    # Collect the selected entries as durations.
    durations = [median(clock.seconds_to_beat(note['end'])-
                        clock.seconds_to_beat(note['start']) for note in cluster)
                 for cluster in clusters]
    # First reproduce the accepted ensemble version's event lattice exactly.
    # This scheduling pass must remain independent of later accompaniment
    # cleanup, otherwise moving accompaniment to an eighth pulse cascades into
    # unrelated melody events later in the piece.
    base_targets, last_target = [], None
    # Process index, beat from enumerate(beats).
    for index, beat in enumerate(beats):
        # Combine the values for adjacent.
        adjacent = ([beat-beats[index-1]] if index else []) + (
                    [beats[index+1]-beat] if index+1 < len(beats) else [])
        # Evaluate the condition for fast.
        fast = durations[index] <= .32 or (adjacent and min(adjacent) <= .35)
        # Choose resolution based on fast.
        resolution = .25 if fast else .5
        # Scale the value for target.
        target = round(beat/resolution)*resolution
        # Handle the case where last_target is not None and target <= last_target.
        if last_target is not None and target <= last_target:
            # Scale the value for target.
            target = (int(last_target/resolution)+1)*resolution
        # Collect target, resolution in base targets.
        base_targets.append((target, resolution))
        last_target = target
    targets = []
    # Process index, beat from enumerate(beats).
    for index, beat in enumerate(beats):
        # Handle the case where any((note['id'] in melody_ids for note in clusters[index])).
        if any(note['id'] in melody_ids for note in clusters[index]):
            # Collect base_targets[index] in targets.
            targets.append(base_targets[index])
        else:
            # Collect round(beat / 0.5) * 0.5, 0.5 in targets.
            targets.append((round(beat/.5)*.5, .5))

    # Choose lo based on start is None.
    lo = 0. if start is None else float(start)
    # Choose hi based on end is None.
    hi = piece['duration_seconds'] if end is None else float(end)
    # Collect the selected entries as pulse relock ranges.
    pulse_relock_ranges = [tuple(map(float, values))
                           for values in (pulse_relock_ranges or [])]
    # Collect the selected entries as melody freeze ranges.
    melody_freeze_ranges = [tuple(map(float, values))
                            for values in (melody_freeze_ranges or [])]
    # Deduplicate entries for frozen cluster indices.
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
    # Subtract to find nominal eighth seconds.
    nominal_eighth_seconds = clock.beat_to_seconds(.5)-clock.beat_to_seconds(0.)
    # Process left, right from pulse_relock_ranges.
    for left, right in pulse_relock_ranges:
        # Collect the selected entries as anchors.
        anchors = [representatives[index] for index, cluster in enumerate(clusters)
                   if left <= representatives[index] < right
                   and not any(note['id'] in melody_ids for note in cluster)]
        # Use fit local eighth lattice to compute lattice.
        lattice = _fit_local_eighth_lattice(anchors, nominal_eighth_seconds)
        # Handle a missing lattice.
        if lattice is None:
            continue
        step = lattice['step_seconds']
        origin = lattice['origin_seconds']
        # Process index, cluster from enumerate(clusters).
        for index, cluster in enumerate(clusters):
            # Read representative from representatives[index].
            representative = representatives[index]
            # Skip this entry when not left <= representative < right.
            if not left <= representative < right:
                continue
            # Skip this entry when any((note['id'] in melody_ids for note in cluster)).
            if any(note['id'] in melody_ids for note in cluster):
                continue
            # Combine the values for target time.
            target_time = origin + round((representative-origin)/step)*step
            local_target_seconds[index] = target_time
            targets[index] = (clock.seconds_to_beat(target_time), .5)
            # Collect index in relocked cluster indices.
            relocked_cluster_indices.add(index)

    # Combine the flags or values for forbidden.
    forbidden = protected_ids(piece) | locked_note_ids(piece)
    proposals = []
    # Collect the selected entries as target seconds.
    target_seconds = [local_target_seconds.get(index,
                      clock.beat_to_seconds(target))
                      for index, (target, _) in enumerate(targets)]
    # Collect the selected entries as base target seconds.
    base_target_seconds = [clock.beat_to_seconds(target)
                           for target, _ in base_targets]
    # Process index, cluster from enumerate(clusters).
    for index, cluster in enumerate(clusters):
        # Read representative from representatives[index].
        representative = representatives[index]
        # Skip this entry when not lo <= representative < hi.
        if not lo <= representative < hi:
            continue
        # Skip this entry when index in frozen_cluster_indices.
        if index in frozen_cluster_indices:
            continue
        target_beat, resolution = targets[index]
        # Read target time from target_seconds[index].
        target_time = target_seconds[index]
        if (abs(target_beat-beats[index]) < .035 and
                max(note['start'] for note in cluster)-min(note['start'] for note in cluster) < .012):
            continue
        # Skip this entry when any((note['id'] in forbidden for note in cluster)).
        if any(note['id'] in forbidden for note in cluster):
            continue
        updates = {}
        base_updates = {}
        # Process note from cluster.
        for note in cluster:
            # Subtract to find shifted end.
            shifted_end = note['end'] + target_time-note['start']
            base_time = base_target_seconds[index]
            # Subtract to find base shifted end.
            base_shifted_end = note['end'] + base_time-note['start']
            # Collect the selected entries as later.
            later = [(abs(note['end']-representatives[j]), j)
                     for j in range(index+1, len(clusters))
                     if abs(note['end']-representatives[j]) <= .18]
            # Handle the case where later.
            if later:
                # Take the smallest value for , boundary.
                _, boundary = min(later)
                # Handle the case where boundary in frozen_cluster_indices.
                if boundary in frozen_cluster_indices:
                    boundary_time = representatives[boundary]
                else:
                    # Choose boundary time based on note['id'] in melody_ids.
                    boundary_time = (base_target_seconds[boundary]
                        if note['id'] in melody_ids else target_seconds[boundary])
                # Combine the values for shifted end.
                shifted_end = boundary_time + (
                    note['end']-representatives[boundary])
                # Combine the values for base shifted end.
                base_shifted_end = base_target_seconds[boundary] + (
                    note['end']-representatives[boundary])
            # Handle the case where shifted_end <= target_time + 0.01.
            if shifted_end <= target_time+.01:
                # Combine the values for shifted end.
                shifted_end = target_time+max(.01, note['end']-note['start'])
            # Handle the case where base_shifted_end <= base_time + 0.01.
            if base_shifted_end <= base_time+.01:
                # Combine the values for base shifted end.
                base_shifted_end = base_time+max(.01, note['end']-note['start'])
            # Snapshot updates[note['id']] as a dict.
            updates[note['id']] = dict(start=target_time, end=shifted_end)
            # Snapshot base_updates[note['id']] as a dict.
            base_updates[note['id']] = dict(start=base_time, end=base_shifted_end)
        # Snapshot proposal as a dict.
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
        # Collect proposal in proposals.
        proposals.append(proposal)

    # Replay the previously accepted ensemble policy in memory. Melody events
    # that failed that version's safety filter remain untouched, except for a
    # narrowly identifiable repeated-note hesitation requested by the user.
    baseline, baseline_accepted = [], set()
    # Process proposal from proposals.
    for proposal in proposals:
        # Read index from proposal['_cluster_index'].
        index = proposal['_cluster_index']
        base_target, base_resolution = base_targets[index]
        # Read base time from base_target_seconds[index].
        base_time = base_target_seconds[index]
        # Snapshot replay as a dict.
        replay = dict(proposal, updates=proposal['_base_updates'],
                      start_after=base_time,
                      shift_seconds=base_time-proposal['start_before'],
                      beat_after=base_target,
                      resolution='sixteenth' if base_resolution == .25 else 'eighth')
        # Pop on replay.
        replay.pop('_cluster_index', None)
        # Pop on replay.
        replay.pop('_base_updates', None)
        try:
            # Hesitation plan.
            hesitation_plan(piece, baseline+[replay])
        except ValueError:
            continue
        # Collect replay in baseline.
        baseline.append(replay)
        # Collect index in baseline accepted.
        baseline_accepted.add(index)

    # Snapshot explicit hesitation ids as a set.
    explicit_hesitation_ids = set()
    by_pitch_original = {}
    # Process note from notes.
    for note in notes:
        # Append.
        by_pitch_original.setdefault(note['pitch'], []).append(note)
    # Process sequence from by_pitch_original.values().
    for sequence in by_pitch_original.values():
        # Process previous, following from zip(sequence, sequence[1:]).
        for previous, following in zip(sequence, sequence[1:]):
            # Subtract to find gap.
            gap = following['start']-previous['end']
            if (previous['id'] in melody_ids and following['id'] in melody_ids
                    and .16 <= gap <= .20):
                # Merge these entries into explicit hesitation ids.
                explicit_hesitation_ids.update((previous['id'], following['id']))
    # Collect the selected entries as proposals.
    proposals = [proposal for proposal in proposals
                 if (proposal['melody_note_id'] is None
                     or proposal['_cluster_index'] in baseline_accepted
                     or set(proposal['note_ids']) & explicit_hesitation_ids)]
    # Process proposal from proposals.
    for proposal in proposals:
        # Pop on proposal.
        proposal.pop('_cluster_index', None)
        # Pop on proposal.
        proposal.pop('_base_updates', None)

    update_owner = {}
    # Process proposal from proposals.
    for proposal in proposals:
        # Process ident, values from proposal['updates'].items().
        for ident, values in proposal['updates'].items():
            update_owner[ident] = values

    # MIDI cannot encode overlapping repetitions of one pitch. Timing repair
    # may bring two repeated attacks together, so shorten the earlier corrected
    # release instead of dropping the later (hesitation) attack entirely.
    by_pitch = {}
    # Process note from notes.
    for note in notes:
        # Append.
        by_pitch.setdefault(note['pitch'], []).append(note)
    # Process sequence from by_pitch.values().
    for sequence in by_pitch.values():
        # Process previous, following from zip(sequence, sequence[1:]).
        for previous, following in zip(sequence, sequence[1:]):
            # Skip this entry when previous['id'] not in update_owner.
            if previous['id'] not in update_owner:
                continue
            before = update_owner[previous['id']]
            # Look up following['id'] on update owner for after.
            after = update_owner.get(following['id'], following)
            # Handle the case where before['end'] >= after['start'].
            if before['end'] >= after['start']:
                # Subtract to find original gap.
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
                    # Take the largest value for before['end'].
                    before['end'] = max(before['start']+.01, after['start']-.005)

    # Keep every cumulative draft exportable. Cross-cluster release fixes above
    # are already present while this filtering runs.
    selected = []
    # Process proposal from proposals.
    for proposal in proposals:
        try:
            # Hesitation plan.
            hesitation_plan(piece, selected+[proposal])
        except ValueError:
            continue
        # Collect proposal in selected.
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
    # Index the selected entries as notes.
    notes = {note['id']: note for note in piece['notes']}
    updates = {}
    # Process proposal from proposals.
    for proposal in proposals:
        # Look up 'updates' on proposal for explicit.
        explicit = proposal.get('updates', {})
        # Look up 'shift_seconds' on proposal for delta.
        delta = proposal.get('shift_seconds', 0.)
        # Process ident from proposal['note_ids'].
        for ident in proposal['note_ids']:
            note = notes[ident]
            # Look up ident on explicit for values.
            values = explicit.get(ident, dict(
                start=note['start']+delta, end=note['end']+delta))
            # Reject this input when ident in updates and updates[ident] != values.
            if ident in updates and updates[ident] != values:
                raise ValueError('Overlapping hesitation proposals disagree')
            updates[ident] = values
    # Reject this input when no updates.
    if not updates:
        raise ValueError('No hesitation timing changes to stage')
    # Snapshot plan as a dict.
    plan = dict(version='1', kind='transcription_correction', source=source_reference(piece),
                operations=[dict(op='update', note_id=ident, set=values,
                                 reason='统一6/8时序候选：保持音高、力度和时值，仅平移起音组')
                            for ident, values in sorted(updates.items())])
    # Exercise the same protection, transition and model validation as saving.
    updated = apply_correction(piece, deepcopy(plan))
    from .midi_io import validate_midi_export
    # Validate midi export.
    validate_midi_export(updated)
    return plan
