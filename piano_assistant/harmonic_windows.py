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
    if not notes:
        return []
    pcs = {n['pitch'] % 12 for n in notes}
    bass = min(n['pitch'] for n in notes)
    result = []
    for root in range(12):
        for quality, suffix, offsets in TEMPLATES:
            tones = {(root + offset) % 12 for offset in offsets}
            extras = pcs - tones
            if not tones <= pcs or len(extras) > 1:
                continue
            bass_interval = (bass - root) % 12
            inversion = offsets.index(bass_interval) if bass_interval in offsets else None
            symbol = PC_NAMES[root] + suffix
            if bass % 12 != root:
                symbol += '/' + PC_NAMES[bass % 12]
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
    for note in notes:
        if not groups or note['start'] - groups[-1][0]['start'] > 0.08:
            groups.append([])
        groups[-1].append(note)
    return groups


def _partition(groups, span):
    windows = []
    for group in groups:
        if not windows:
            windows.append([])
        current = windows[-1]
        # An explicit new block, long onset gap, or maximum onset span is a
        # boundary hypothesis. Do not infer boundaries from chord-name success.
        if current and (group[-1]['start'] - current[0]['start'] > span
                        or group[0]['start'] - current[-1]['start'] > 0.5
                        or len({n['pitch'] % 12 for n in group}) >= 3):
            windows.append([])
        windows[-1].extend(group)
    return windows


def _pedal_releases(piece):
    tracks = {}
    for index, event in enumerate(piece.get('pedals', [])):
        tracks.setdefault(event.get('track', 0), []).append((event['time'], index, event['value']))
    for events in tracks.values():
        events.sort()
    timelines = {track: ([e[0] for e in events], events) for track, events in tracks.items()}
    releases = {}
    for note in piece['notes']:
        end = note['end']
        times, events = timelines.get(note.get('track', 0), ([], []))
        index = bisect_right(times, end) - 1
        if index >= 0 and events[index][2] >= 64:
            end = next((e[0] for e in events[index + 1:] if e[2] < 64), piece['duration_seconds'])
        releases[note['id']] = max(note['end'], end)
    return releases


def analyze_harmony(piece):
    notes = sorted(piece['notes'], key=lambda n: (n['start'], n['pitch'], n['id']))
    groups = _groups(notes)
    releases = _pedal_releases(piece)
    clock = TimeGrid(piece['time_grid']) if 'time_grid' in piece else None
    hypotheses = []
    for span in (0.6, 1.2):
        windows = []
        partitions = _partition(groups, span)
        for index, selected in enumerate(partitions):
            start = selected[0]['start']
            end = min(max(n['end'] for n in selected), piece['duration_seconds'])
            if index + 1 < len(partitions):
                end = min(end, partitions[index + 1][0]['start'])
            held = [n for n in notes if n['start'] < start and n['end'] > start]
            pedal = [n for n in notes if n['start'] < start and n['end'] <= start < releases[n['id']]]
            views = []
            for basis, evidence in (('onsets', selected), ('onsets_plus_held', selected + held),
                                    ('onsets_plus_held_plus_pedal', selected + held + pedal)):
                found = candidates(evidence)
                views.append({'basis': basis, 'note_ids': sorted(n['id'] for n in evidence),
                              'status': 'candidate' if found else 'unknown', 'candidates': found})
            ambiguity = ['window_boundary_hypothesis', 'aggregate_bass_not_confirmed_voice']
            if held:
                ambiguity.append('held_notes_may_be_previous_harmony_or_resonance')
            if pedal:
                ambiguity.append('pedal_carry_is_possible_not_verified_sound')
            if any(c['unexplained_note_ids'] for view in views for c in view['candidates']):
                ambiguity.append('extra_notes_may_be_extensions_or_nonchord_tones')
            windows.append({'id': 'h%d_%04d' % (round(span * 10), index), 'start': start, 'end': end,
                            'location': interval(clock, start, end),
                            'note_ids': sorted(n['id'] for n in selected),
                            'held_note_ids': sorted(n['id'] for n in held),
                            'pedal_note_ids': sorted(n['id'] for n in pedal),
                            'interpretations': views, 'ambiguity': ambiguity, 'status': 'candidate'})
        changes = []
        for previous, current in zip(windows, windows[1:]):
            # Root/quality equality deliberately ignores voicing and inversion.
            signatures = [set((c['root_pc'], c['quality']) for c in w['interpretations'][0]['candidates']
                              if c['fit'] == 'exact_pitch_classes') for w in (previous, current)]
            left, right = signatures
            relation = ('unknown' if not left or not right else 'same_candidate_set' if left == right
                        else 'overlapping_candidates' if left & right else 'change_candidate')
            changes.append({'start': current['start'], 'previous_window_id': previous['id'],
                            'window_id': current['id'], 'relation': relation,
                            'basis': 'exact_onset_pitch_class_candidates_only',
                            'interval_since_previous_start_seconds': current['start'] - previous['start'],
                            'location': interval(clock, current['start'], current['start']),
                            'status': 'candidate', 'confidence': None})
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
    for hypothesis in result['hypotheses']:
        lines += ['### 起音跨度上限 %.1f 秒' % hypothesis['max_onset_span_seconds'], '',
                  '| 窗口 / 秒 | 证据 | 候选（最多展示12个） |', '| --- | --- | --- |']
        for window in hypothesis['windows']:
            for view in window['interpretations']:
                labels = [c['symbol'] + (' [另含: %s]' % ','.join(c['unexplained_note_ids'])
                                        if c['unexplained_note_ids'] else '') for c in view['candidates']]
                shown = '; '.join(labels[:12]) or '未知（词汇/证据不足）'
                if len(labels) > 12:
                    shown += '；另%d个见JSON（此处顺序不表示优先级）' % (len(labels) - 12)
                lines.append('| %s / %.3f–%.3f | %s: %s | %s |' % (
                    window['id'], window['start'], window['end'], view['basis'], ','.join(view['note_ids']), shown))
        lines += ['', '和声节奏仅比较相邻窗口的新起音完整音级候选，变化时间尚未确认：']
        lines += ['- %.3f 秒：%s → %s，%s，起点间隔 %.3f 秒。' % (
            c['start'], c['previous_window_id'], c['window_id'], c['relation'],
            c['interval_since_previous_start_seconds']) for c in hypothesis['harmonic_rhythm_candidates']]
        if not hypothesis['harmonic_rhythm_candidates']:
            lines.append('- 没有足够的相邻窗口。')
        lines.append('')
    lines += ['- ' + text for text in result['limitations']]
    return '\n'.join(lines)
