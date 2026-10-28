"""Cautious, grid-aware timing repair proposals for confirmed melody notes.

This is deliberately not a whole-piece quantizer. It only proposes an
isolated late/early onset when the following interval compensates in the
    opposite direction and moving to a nearby 6/8 subdivision materially restores
local balance. The user must listen before saving the staged correction.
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


def hesitation_plan(piece, proposals):
    """Build and independently validate one atomic correction plan."""
    notes = {note['id']: note for note in piece['notes']}
    updates = {}
    for proposal in proposals:
        delta = proposal['shift_seconds']
        for ident in proposal['note_ids']:
            note = notes[ident]
            values = dict(start=note['start']+delta, end=note['end']+delta)
            if ident in updates and updates[ident] != values:
                raise ValueError('Overlapping hesitation proposals disagree')
            updates[ident] = values
    if not updates:
        raise ValueError('No hesitation timing changes to stage')
    plan = dict(version='1', kind='transcription_correction', source=source_reference(piece),
                operations=[dict(op='update', note_id=ident, set=values,
                                 reason='6/8 hesitation候选：保持音高、力度和时值，仅平移起音组')
                            for ident, values in sorted(updates.items())])
    # Exercise the same protection, transition and model validation as saving.
    updated = apply_correction(piece, deepcopy(plan))
    from .midi_io import validate_midi_export
    validate_midi_export(updated)
    return plan
