"""Bounded, competing harmonic evidence. Never edits the source performance."""

from bisect import bisect_right

from .rhythm import interval
from .time_grid import TimeGrid


PC_NAMES = ('C', 'C#', 'D', 'Eb', 'E', 'F', 'F#', 'G', 'Ab', 'A', 'Bb', 'B')
# Explicit vocabulary, not a classifier or exhaustive theory of harmony.
# Interval order defines the inversion index, including extensions.
TEMPLATES = (
    ('major', '', (0, 4, 7)), ('minor', 'm', (0, 3, 7)),
    ('diminished', 'dim', (0, 3, 6)), ('augmented', 'aug', (0, 4, 8)),
    ('sus2', 'sus2', (0, 2, 7)), ('sus4', 'sus4', (0, 5, 7)),
    ('major6', '6', (0, 4, 7, 9)), ('minor6', 'm6', (0, 3, 7, 9)),
    ('dominant7', '7', (0, 4, 7, 10)), ('major7', 'maj7', (0, 4, 7, 11)),
    ('minor7', 'm7', (0, 3, 7, 10)), ('minor_major7', 'mMaj7', (0, 3, 7, 11)),
    ('half_diminished7', 'm7b5', (0, 3, 6, 10)), ('diminished7', 'dim7', (0, 3, 6, 9)),
    ('add9', 'add9', (0, 4, 7, 2)), ('minor_add9', 'madd9', (0, 3, 7, 2)),
    ('dominant9', '9', (0, 4, 7, 10, 2)), ('major9', 'maj9', (0, 4, 7, 11, 2)),
    ('minor9', 'm9', (0, 3, 7, 10, 2)),
    ('dominant11', '11', (0, 4, 7, 10, 2, 5)),
    ('minor11', 'm11', (0, 3, 7, 10, 2, 5)),
    ('dominant13', '13', (0, 4, 7, 10, 2, 5, 9)),
)


def candidates(notes):
    """All complete templates with at most one extra pitch class; no ranking."""
    # Exit early when no notes.
    if not notes:
        return []
    # Deduplicate entries for pcs.
    pcs = {n['pitch'] % 12 for n in notes}
    # Take the smallest value for bass.
    bass = min(n['pitch'] for n in notes)
    result = []
    # Process root from range(12).
    for root in range(12):
        # Process quality, suffix, offsets from TEMPLATES.
        for quality, suffix, offsets in TEMPLATES:
            # Deduplicate entries for tones.
            tones = {(root + offset) % 12 for offset in offsets}
            # Subtract to find extras.
            extras = pcs - tones
            # Skip this entry when not tones <= pcs or len(extras) > 1.
            if not tones <= pcs or len(extras) > 1:
                continue
            # Use the remainder for bass interval.
            bass_interval = (bass - root) % 12
            # Choose inversion based on bass_interval in offsets.
            inversion = offsets.index(bass_interval) if bass_interval in offsets else None
            # Combine the values for symbol.
            symbol = PC_NAMES[root] + suffix
            # Handle the case where bass % 12 != root.
            if bass % 12 != root:
                # Accumulate symbol for this step.
                symbol += '/' + PC_NAMES[bass % 12]
            # Collect this entry in result.
            result.append({
                'symbol': symbol, 'root_pc': root, 'quality': quality,
                'chord_pitch_classes': sorted(tones), 'extra_pitch_classes': sorted(extras),
                'supporting_note_ids': sorted(n['id'] for n in notes if n['pitch'] % 12 in tones),
                'unexplained_note_ids': sorted(n['id'] for n in notes if n['pitch'] % 12 in extras),
                'fit': 'exact_pitch_classes' if not extras else 'one_extra_pitch_class',
                'bass_pitch': bass, 'bass_pc': bass % 12,
                'bass_basis': 'lowest_pitch_in_evidence_not_confirmed_voice',
                'inversion': inversion, 'nonchord_bass': inversion is None,
                'status': 'candidate', 'confidence': None,
            })
    return result


def _groups(notes):
    groups = []
    # Process note from notes.
    for note in notes:
        # Handle the case where not groups or note['start'] - groups[-1][0]['start'] > 0.08.
        if not groups or note['start'] - groups[-1][0]['start'] > 0.08:
            # Collect this entry in groups.
            groups.append([])
        # Collect note in groups[-1].
        groups[-1].append(note)
    return groups


def _partition(groups, span):
    # Start an empty list for windows.
    windows = []
    # Process group from groups.
    for group in groups:
        # Handle the case where no windows.
        if not windows:
            # Collect this entry in windows.
            windows.append([])
        current = windows[-1]
        # An explicit new block, long onset gap, or maximum onset span is a
        # boundary hypothesis. Do not infer boundaries from chord-name success.
        if current and (group[-1]['start'] - current[0]['start'] > span
                        or group[0]['start'] - current[-1]['start'] > 0.5
                        or len({n['pitch'] % 12 for n in group}) >= 3):
            # Collect this entry in windows.
            windows.append([])
        # Merge these entries into windows[-1].
        windows[-1].extend(group)
    return windows


def _pedal_releases(piece):
    tracks = {}
    # Process index, event from enumerate(piece.get('pedals', [])).
    for index, event in enumerate(piece.get('pedals', [])):
        # Append.
        tracks.setdefault(event.get('track', 0), []).append((event['time'], index, event['value']))
    # Process events from tracks.values().
    for events in tracks.values():
        # Sort on events.
        events.sort()
    # Index the selected entries as timelines.
    timelines = {track: ([e[0] for e in events], events) for track, events in tracks.items()}
    releases = {}
    # Process note from piece['notes'].
    for note in piece['notes']:
        end = note['end']
        # Look up note.get('track', 0) on timelines for times, events.
        times, events = timelines.get(note.get('track', 0), ([], []))
        # Subtract to find index.
        index = bisect_right(times, end) - 1
        # Handle the case where index >= 0 and events[index][2] >= 64.
        if index >= 0 and events[index][2] >= 64:
            # Use next to compute end.
            end = next((e[0] for e in events[index + 1:] if e[2] < 64), piece['duration_seconds'])
        # Take the largest value for releases[note['id']].
        releases[note['id']] = max(note['end'], end)
    return releases


def analyze_harmony(piece):
    # Order the entries for notes.
    notes = sorted(piece['notes'], key=lambda n: (n['start'], n['pitch'], n['id']))
    # Use groups to compute groups.
    groups = _groups(notes)
    # Use pedal releases to compute releases.
    releases = _pedal_releases(piece)
    # Choose clock based on 'time_grid' in piece.
    clock = TimeGrid(piece['time_grid']) if 'time_grid' in piece else None
    hypotheses = []
    # Process span from (0.6, 1.2).
    for span in (0.6, 1.2):
        windows = []
        # Use partition to compute partitions.
        partitions = _partition(groups, span)
        # Process index, selected from enumerate(partitions).
        for index, selected in enumerate(partitions):
            start = selected[0]['start']
            # Take the smallest value for end.
            end = min(max(n['end'] for n in selected), piece['duration_seconds'])
            # Handle the case where index + 1 < len(partitions).
            if index + 1 < len(partitions):
                # Take the smallest value for end.
                end = min(end, partitions[index + 1][0]['start'])
            # Collect the selected entries as held.
            held = [n for n in notes if n['start'] < start and n['end'] > start]
            # Collect the selected entries as pedal.
            pedal = [n for n in notes if n['start'] < start and n['end'] <= start < releases[n['id']]]
            views = []
            # Process each basis, evidence.
            for basis, evidence in (('onsets', selected), ('onsets_plus_held', selected + held),
                                    ('onsets_plus_held_plus_pedal', selected + held + pedal)):
                # Use candidates to compute found.
                found = candidates(evidence)
                # Collect this entry in views.
                views.append({'basis': basis, 'note_ids': sorted(n['id'] for n in evidence),
                              'status': 'candidate' if found else 'unknown', 'candidates': found})
            ambiguity = ['window_boundary_hypothesis', 'aggregate_bass_not_confirmed_voice']
            # Handle the case where held.
            if held:
                # Collect this entry in ambiguity.
                ambiguity.append('held_notes_may_be_previous_harmony_or_resonance')
            # Handle the case where pedal.
            if pedal:
                # Collect this entry in ambiguity.
                ambiguity.append('pedal_carry_is_possible_not_verified_sound')
            if any(c['unexplained_note_ids'] for view in views for c in view['candidates']):
                # Collect this entry in ambiguity.
                ambiguity.append('extra_notes_may_be_extensions_or_nonchord_tones')
            # Collect this entry in windows.
            windows.append({'id': 'h%d_%04d' % (round(span * 10), index), 'start': start, 'end': end,
                            'location': interval(clock, start, end),
                            'note_ids': sorted(n['id'] for n in selected),
                            'held_note_ids': sorted(n['id'] for n in held),
                            'pedal_note_ids': sorted(n['id'] for n in pedal),
                            'interpretations': views, 'ambiguity': ambiguity, 'status': 'candidate'})
        # Start an empty list for changes.
        changes = []
        # Process previous, current from zip(windows, windows[1:]).
        for previous, current in zip(windows, windows[1:]):
            # Root/quality equality deliberately ignores voicing and inversion.
            signatures = [set((c['root_pc'], c['quality']) for c in w['interpretations'][0]['candidates']
                              if c['fit'] == 'exact_pitch_classes') for w in (previous, current)]
            left, right = signatures
            # Choose relation based on not left or not right.
            relation = ('unknown' if not left or not right else 'same_candidate_set' if left == right
                        else 'overlapping_candidates' if left & right else 'change_candidate')
            # Collect this entry in changes.
            changes.append({'start': current['start'], 'previous_window_id': previous['id'],
                            'window_id': current['id'], 'relation': relation,
                            'basis': 'exact_onset_pitch_class_candidates_only',
                            'interval_since_previous_start_seconds': current['start'] - previous['start'],
                            'location': interval(clock, current['start'], current['start']),
                            'status': 'candidate', 'confidence': None})
        # Collect this entry in hypotheses.
        hypotheses.append({'id': 'span_%.1f' % span, 'max_onset_span_seconds': span,
                           'windows': windows, 'harmonic_rhythm_candidates': changes})
    return {'version': '1', 'status': 'candidate' if notes else 'unknown',
            'method': 'bounded_onset_windows_complete_pitch_class_templates',
            'parameters': {'onset_tolerance_seconds': 0.08, 'max_inter_onset_gap_seconds': 0.5,
                           'max_extra_pitch_classes': 1, 'pedal_threshold': 64},
            'hypotheses': hypotheses, 'selected_hypothesis': None,
            'limitations': [
                'Both seconds-window scales are uncalibrated hypotheses; neither is selected or a confirmed harmonic segmentation',
                'Complete templates only: missing chord tones, rootless voicings, altered chords and more than one extra pitch class may remain unknown',
                'No ranking or probability: all matches remain competitors; a listed extra note is not an error or proven nonchord tone',
                'Bass is the lowest pitch across evidence, possibly non-simultaneous; spelling is conventional, not inferred notation',
                'CC64 >=64 extends possible release to next same-track pedal-up; no decay, half-pedal, repedaling or acoustic validation; absent CC64 does not prove no pedal',
                'Harmonic rhythm uses adjacent exact onset candidate sets only; held/pedal alternatives and window scales can disagree; no functional harmony claim',
                'Source events, grid, labels, locks and constraints are unchanged; positions use only a confirmed grid',
            ]}


def harmony_markdown(result):
    lines = ['## 和声窗口与竞争解释', '',
             '两种秒级窗口均为候选，不自动选择。斜线低音是证据集合最低音，不等于已确认低音声部；琶音中的音可能并未同时发声。',
             '持续音与踏板可能属于前一和声；未解释音可能是扩展音、非和弦音或转录问题，不据此自动删改。完整证据与全部候选见 analysis.json 的 harmony。', '']
    # Process hypothesis from result['hypotheses'].
    for hypothesis in result['hypotheses']:
        # Accumulate lines for this step.
        lines += ['### 起音跨度上限 %.1f 秒' % hypothesis['max_onset_span_seconds'], '',
                  '| 窗口 / 秒 | 证据 | 候选（最多展示12个） |', '| --- | --- | --- |']
        # Process window from hypothesis['windows'].
        for window in hypothesis['windows']:
            # Process view from window['interpretations'].
            for view in window['interpretations']:
                # Collect the selected entries as labels.
                labels = [c['symbol'] + (' [另含: %s]' % ','.join(c['unexplained_note_ids'])
                                        if c['unexplained_note_ids'] else '') for c in view['candidates']]
                shown = '; '.join(labels[:12]) or '未知（词汇/证据不足）'
                # Handle the case where len(labels) > 12.
                if len(labels) > 12:
                    # Accumulate shown for this step.
                    shown += '；另%d个见JSON（此处顺序不表示优先级）' % (len(labels) - 12)
                # Collect this entry in lines.
                lines.append('| %s / %.3f–%.3f | %s: %s | %s |' % (
                    window['id'], window['start'], window['end'], view['basis'], ','.join(view['note_ids']), shown))
        lines += ['', '和声节奏仅比较相邻窗口的新起音完整音级候选，变化时间尚未确认：']
        # Accumulate lines for this step.
        lines += ['- %.3f 秒：%s → %s，%s，起点间隔 %.3f 秒。' % (
            c['start'], c['previous_window_id'], c['window_id'], c['relation'],
            c['interval_since_previous_start_seconds']) for c in hypothesis['harmonic_rhythm_candidates']]
        # Handle the case where not hypothesis['harmonic_rhythm_candidates'].
        if not hypothesis['harmonic_rhythm_candidates']:
            lines.append('- 没有足够的相邻窗口。')
        # Collect '' in lines.
        lines.append('')
    # Accumulate lines for this step.
    lines += ['- ' + text for text in result['limitations']]
    return '\n'.join(lines)
