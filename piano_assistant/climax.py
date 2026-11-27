"""CPU-only climax arranger, replaceable generator and immutable edit revisions.

This is a conservative rule baseline, not a trained orchestration model.
"""
import base64
import copy
import math
import io
from pathlib import Path, PureWindowsPath
from statistics import median
import uuid

from .climax_midi import canonical, digest, read_midi, source_bytes, atomic_create
from .expression_evidence import expression_evidence
from .harmonic_windows import candidates, _pedal_releases
from .functional_harmony import tonal_context
from .model import validate_piece
from .time_grid import TimeGrid
from .voice_candidates import estimate_voices

SCHEMA = 'piano-climax-1'
MOODS = ('auto', 'warm', 'tender', 'driving')


# Group the state and operations for cancelled.
class Cancelled(Exception):
    pass


def checkpoint(cancel=None, progress=None, message=''):
    # Reject this input when cancel is not None and cancel.is_set().
    if cancel is not None and cancel.is_set():
        raise Cancelled('编配已取消；已有版本保持可用')
    # Handle the case where progress is not None and message.
    if progress is not None and message:
        # Progress.
        progress(message)


def number(value):
    return type(value) in (int, float) and math.isfinite(value)


def bind_source(piece, midi_bytes, project=None):
    # Validate piece.
    validate_piece(piece)
    # Use read midi to compute , clock.
    _, clock = read_midi(midi_bytes)
    import pretty_midi
    # Use pretty midi on pretty midi to compute parsed.
    parsed = pretty_midi.PrettyMIDI(io.BytesIO(midi_bytes))
    # Order the entries for actual.
    actual = sorted((n.pitch,n.velocity,n.start,n.end) for t in parsed.instruments if not t.is_drum for n in t.notes)
    # Order the entries for expected.
    expected = sorted((n['pitch'],n['velocity'],n['start'],n['end']) for n in piece['notes'])
    if len(actual)!=len(expected) or any(a[:2]!=b[:2] or max(abs(a[2]-b[2]),abs(a[3]-b[3]))>.002
                                       for a,b in zip(actual,expected)):
        raise ValueError('Analysis notes do not match the preserved source MIDI')
    return dict(piece=copy.deepcopy(piece), piece_sha256=digest(canonical(piece)),
                midi_base64=base64.b64encode(midi_bytes).decode('ascii'),
                midi_sha256=digest(midi_bytes), project=copy.deepcopy(project))


# Validate document.
def validate_document(doc):
    # Reject this input when not isinstance(doc, dict) or doc.get('schema') != SCHEMA.
    if not isinstance(doc, dict) or doc.get('schema') != SCHEMA:
        raise ValueError('Invalid climax document')
    # Imported manifests are untrusted, and these values become a filename.
    ident = doc.get('id')
    if (not isinstance(ident, str) or not ident or ident in ('.', '..')
            or ident.endswith((' ', '.')) or PureWindowsPath(ident).is_reserved()
            or any(ord(c) < 32 or c in '/\\:<>"|?*' for c in ident)):
        raise ValueError('Unsafe document ID; use a plain filename component')
    # Reject this input when type(doc.get('revision')) is not int or doc['revision'] < 0.
    if type(doc.get('revision')) is not int or doc['revision'] < 0:
        raise ValueError('Invalid document revision; expected a non-negative integer')
    source = doc['source']
    # Reject this input when digest(canonical(source['piece'])) != source['piece_sha256'].
    if digest(canonical(source['piece'])) != source['piece_sha256']:
        raise ValueError('Original piano analysis changed')
    # Validate piece.
    validate_piece(source['piece'])
    # Use read midi to compute , clock.
    _, clock = read_midi(source_bytes(doc))
    duration = source['piece']['duration_seconds']
    scope = doc['selection']
    if not all(number(scope[k]) for k in ('start', 'end', 'context_start', 'context_end')):
        raise ValueError('Invalid climax selection')
    if not 0 <= scope['context_start'] <= scope['start'] < scope['end'] <= scope['context_end'] <= duration+.001:
        raise ValueError('Climax selection outside source')
    target_ticks = None
    if 'm1' in doc or doc.get('generator', '').startswith('symbolic_m1_import_'):
        # Older M1 documents stored the exact tick-converted selection in seconds.
        # Recover those ticks for compatibility; new documents also persist them.
        target_ticks = dict(start_tick=clock.to_tick(scope['start']), end_tick=clock.to_tick(scope['end']))
        # Look up 'target_range' on doc.get('m1', {}) for stored.
        stored = doc.get('m1', {}).get('target_range', target_ticks)
        if (not isinstance(stored, dict) or set(stored) != set(target_ticks)
                or any(type(v) is not int for v in stored.values()) or stored != target_ticks
                or not 0 <= target_ticks['start_tick'] < target_ticks['end_tick'] <= clock.end_tick):
            raise ValueError('Invalid M1 target tick range')
    ids, channels, note_ids = set(), set(clock.used_channels), set()
    # Process track from doc['tracks'].
    for track in doc['tracks']:
        if not isinstance(track['id'], str) or not track['id'] or track['id'] in ids:
            raise ValueError('Invalid stable track identity')
        # Collect track['id'] in ids.
        ids.add(track['id'])
        ch = track['channel']
        # Reject this input when type(ch) is not int or not 0 <= ch <= 15 or ch in channels.
        if type(ch) is not int or not 0 <= ch <= 15 or ch in channels:
            raise ValueError('MIDI channel collision')
        # Collect ch in channels.
        channels.add(ch)
        if type(track['is_drum']) is not bool or track['is_drum'] != (ch == 9):
            raise ValueError('Incorrect drum routing')
        # Process key from ('program', 'bank_msb', 'bank_lsb').
        for key in ('program', 'bank_msb', 'bank_lsb'):
            # Reject this input when type(track[key]) is not int or not 0 <= track[key] <= 127.
            if type(track[key]) is not int or not 0 <= track[key] <= 127:
                raise ValueError('Invalid instrument route')
        # Reject this input when type(track['muted']) is not bool.
        if type(track['muted']) is not bool:
            raise ValueError('Invalid mute state')
        # Reject this input when not number(track['gain_db']) or not -40 <= track['gain_db'] <= 0.
        if not number(track['gain_db']) or not -40 <= track['gain_db'] <= 0:
            raise ValueError('Track gain must be -40..0 dB')
        # Reject this input when not number(track['pan']) or not -1 <= track['pan'] <= 1.
        if not number(track['pan']) or not -1 <= track['pan'] <= 1:
            raise ValueError('Invalid pan')
        ends = {}
        poly = []
        # Read low, high from track['range'].
        low, high = track['range']
        if type(low) is not int or type(high) is not int or not 0 <= low <= high <= 127:
            raise ValueError('Invalid instrument range')
        if type(track['polyphony']) is not int or not 1 <= track['polyphony'] <= 8:
            raise ValueError('Invalid instrument polyphony')
        # Process note from sorted(track['notes'], key=lambda n: n['start']).
        for note in sorted(track['notes'], key=lambda n: n['start']):
            # Reject this input when not isinstance(note['id'], str) or note['id'] in note_ids.
            if not isinstance(note['id'], str) or note['id'] in note_ids:
                raise ValueError('Duplicate note identity')
            # Collect note['id'] in note ids.
            note_ids.add(note['id'])
            if type(note['pitch']) is not int or not low <= note['pitch'] <= high:
                raise ValueError('Note outside instrument range')
            if type(note['velocity']) is not int or not 1 <= note['velocity'] <= 127:
                raise ValueError('Invalid note velocity')
            a, b = note['start'], note['end']
            if not all(number(t) for t in (a, b)) or not scope['context_start']-.000001 <= a < b <= scope['context_end']+.001:
                raise ValueError('Added note outside context range')
            ta, tb = clock.to_tick(a), clock.to_tick(b)
            if target_ticks is not None and not target_ticks['start_tick'] <= ta < tb <= target_ticks['end_tick']:
                raise ValueError('Added note outside M1 target tick range')
            # Reject this input when tb <= ta or ta < ends.get(note['pitch'], -1).
            if tb <= ta or ta < ends.get(note['pitch'], -1):
                raise ValueError('Unsafe overlapping/zero-length MIDI note')
            ends[note['pitch']] = tb
            # Merge these entries into poly.
            poly.extend(((ta, 1), (tb, -1)))
        voices = 0
        # Process , delta from sorted(poly).
        for _, delta in sorted(poly):
            voices += delta
            # Reject this input when voices > track['polyphony'].
            if voices > track['polyphony']:
                raise ValueError('Instrument polyphony exceeded')
        last_cc = {}
        # Process cc from sorted(track['controllers'], key=lambda c: c['time']).
        for cc in sorted(track['controllers'], key=lambda c: c['time']):
            # GM CC11 is enabled only for sustained bowed/wind profiles.
            allowed = (11,) if track['articulation'] == 'sustained-gm' else ()
            if cc['number'] not in allowed or type(cc['value']) is not int or not 0 <= cc['value'] <= 127:
                raise ValueError('Unsupported instrument controller')
            if not number(cc['time']) or not 0 <= cc['time'] <= duration+.001:
                raise ValueError('Controller time outside source')
            # Reject this input when cc['time'] <= last_cc.get(cc['number'], -1).
            if cc['time'] <= last_cc.get(cc['number'], -1):
                raise ValueError('Ambiguous controller ordering')
            last_cc[cc['number']] = cc['time']
    return doc


def context_selection(piece, clock, start, end):
    duration = piece['duration_seconds']
    if not all(number(t) for t in (start, end)) or not 0 <= start < end <= duration:
        raise ValueError('请先在时间轴选择有效的高潮起止范围')
    # Reject this input when end - start < 1.
    if end-start < 1:
        raise ValueError('高潮范围至少需要一秒')
    # Confirmed grid is preferred. MIDI-encoding-only tempo is never treated as a beat estimate.
    grid = piece.get('time_grid')
    pulse = None
    # Handle the case where grid and grid.get('status') == 'user_confirmed'.
    if grid and grid.get('status') == 'user_confirmed':
        # Use time grid to compute g.
        g = TimeGrid(grid)
        # Handle the case where start >= g.seconds[0].
        if start >= g.seconds[0]:
            a, b = g.seconds_to_beat(start), g.seconds_to_beat(end)
            # Collect the selected entries as pulse.
            pulse = [g.beat_to_seconds(i) for i in range(max(0, math.floor(a)-8), math.ceil(b)+9)]
            left, right = g.beat_to_seconds(max(0, a-8)), g.beat_to_seconds(b+8)
            basis = 'user_confirmed_grid; 8 quarter-note context'
    if pulse is None and piece.get('meter', {}).get('status') == 'source_midi' and clock.meters:
        start_tick, end_tick = clock.to_tick(start), clock.to_tick(end)
        # Use next to compute meter.
        meter = next((m for m in reversed(sorted(clock.meters)) if m[0] <= start_tick), clock.meters[0])
        # Divide to calculate bar.
        bar = clock.resolution * meter[1] * 4/meter[2]
        left, right = clock.to_seconds(max(0, start_tick-2*bar)), clock.to_seconds(end_tick+2*bar)
        # Divide to calculate step.
        step = clock.resolution * 4/meter[2]
        # Collect the selected entries as pulse.
        pulse = [clock.to_seconds(round(i*step)) for i in range(max(0, math.floor(start_tick/step)-2*meter[1]),
                  math.ceil(end_tick/step)+2*meter[1]+1)]
        basis = 'source_midi_meter_and_tempo; two bars at selection-start meter'
    # Handle a missing pulse.
    if pulse is None:
        left, right, basis = start-5, end+5, 'unknown_meter; five-second context, no drum pulse'
    return dict(start=float(start), end=float(end), context_start=max(0., left),
                context_end=min(duration, right), timing_basis=basis), pulse


def music_map(piece, selection, cancel=None):
    lo, hi = selection['context_start'], selection['context_end']
    # Collect the selected entries as notes.
    notes = [n for n in piece['notes'] if n['start'] < hi and n['end'] > lo]
    # Reject this input when no notes.
    if not notes:
        raise ValueError('所选范围没有可分析的钢琴音符')
    # Work with performed onsets. Group bass attacks / chord attacks as harmonic anchors.
    groups = []
    # Process n from sorted(notes, key=lambda n: n['start']).
    for n in sorted(notes, key=lambda n: n['start']):
        # Handle the case where not groups or n['start'] - groups[-1][0]['start'] > 0.08.
        if not groups or n['start']-groups[-1][0]['start'] > .08:
            # Collect this entry in groups.
            groups.append([])
        # Collect n in groups[-1].
        groups[-1].append(n)
    # Take the smallest value for bass split.
    bass_split = min(57, sorted(n['pitch'] for n in notes)[len(notes)//3])
    anchors = [max(lo, groups[0][0]['start'])]
    # Process group from groups[1:].
    for group in groups[1:]:
        # Read t from group[0]['start'].
        t = group[0]['start']
        # Skip this entry when t <= lo or t >= hi.
        if t <= lo or t >= hi:
            continue
        strong = any(n['pitch'] <= bass_split for n in group) or len(group) >= 3
        # Handle the case where t - anchors[-1] >= 0.75 and (strong or t - anchors[-1] >= 2.4).
        if t-anchors[-1] >= .75 and (strong or t-anchors[-1] >= 2.4):
            # Collect t in anchors.
            anchors.append(t)
    # Collect hi in anchors.
    anchors.append(hi)
    windows = []
    # Use pedal releases to compute pedal ends.
    pedal_ends = _pedal_releases(piece)
    # Process a, b from zip(anchors, anchors[1:]).
    for a, b in zip(anchors, anchors[1:]):
        # Checkpoint.
        checkpoint(cancel)
        # Skip this entry when b - a < 0.18.
        if b-a < .18:
            continue
        # Collect the selected entries as evidence.
        evidence = [n for n in notes if n['start'] < b and n['end'] > a]
        # Keep pedal sustain as a competing interpretation; attacks drive generation.
        sustained = [n for n in piece['notes'] if n['start'] < b and pedal_ends[n['id']] > a]
        # Use candidates to compute options.
        options = candidates(evidence)
        # Handle the case where len({n['pitch'] % 12 for n in evidence}) > 5.
        if len({n['pitch'] % 12 for n in evidence}) > 5:
            # Collect the selected entries as attack.
            attack = [n for n in evidence if a-.08 <= n['start'] <= a+.5]
            # Use candidates to compute options.
            options = candidates(attack)
            # Handle the case where len(attack) >= 2.
            if len(attack) >= 2:
                evidence = attack
        weights = {}
        # Process n from evidence.
        for n in evidence:
            # Use the remainder for pc.
            pc = n['pitch'] % 12
            # Combine the values for weights[pc].
            weights[pc] = weights.get(pc, 0) + max(.05, min(b, n['end'])-max(a, n['start']))*n['velocity']
        # Order the entries for ranked.
        ranked = sorted(weights, key=lambda pc: (-weights[pc], pc))
        # Sort on options.
        options.sort(key=lambda c: (-len(c['supporting_note_ids']), len(c['extra_pitch_classes']), len(c['chord_pitch_classes'])))
        # Choose pcs based on options.
        pcs = options[0]['chord_pitch_classes'] if options else ranked[:2]
        # Collect this entry in windows.
        windows.append(dict(start=a, end=b, pitch_classes=pcs, alternatives=options[:3], confidence=None,
                            pedal_alternatives=candidates(sustained)[:6],
                            pedal_note_ids=[n['id'] for n in sustained],
                            bass_candidate=min((n['pitch'] for n in evidence), default=None),
                            status='candidate' if options else 'observed_tones_only',
                            evidence_note_ids=[n['id'] for n in evidence],
                            density=sum(a <= n['start'] < b for n in notes)/(b-a),
                            low_density=sum(a <= n['start'] < b and n['pitch'] < 55 for n in notes)/(b-a)))
    # Voice estimator validates annotation/constraint references; use the full source then crop strands.
    voices = estimate_voices(piece)
    # Collect the selected entries as strands.
    strands = [s for s in voices['strands'] if s['status'] == 'candidate' and s['start'] < hi and s['end'] > lo]
    # Deduplicate entries for confirmed.
    confirmed = {r['note_id'] for r in piece.get('annotations', {}).get('notes', [])
                 if r['role']['status'] == 'user_confirmed' and r['role']['value'] == 'melody'}
    melody_ids = confirmed or set(next((s['note_ids'] for s in strands if s['role']['value'] == 'melody'), []))
    # Prepare tonal for this step.
    tonal = tonal_context([dict(id='climax-w'+str(i), start=w['start'], end=w['end'],
                               note_ids=w['evidence_note_ids'],
                               interpretations=[dict(candidates=w['alternatives'])])
                          for i,w in enumerate(windows)], {n['id']:n for n in piece['notes']})
    # Assemble the tuple for phrases, sounding end.
    phrases, sounding_end = [], lo
    # Process n from sorted(notes, key=lambda n: n['start']).
    for n in sorted(notes, key=lambda n:n['start']):
        # Handle the case where n['start'] - sounding_end > 0.7.
        if n['start']-sounding_end > .7:
            # Collect this entry in phrases.
            phrases.append(dict(start=sounding_end, end=n['start'], status='gap_candidate'))
        # Take the largest value for sounding end.
        sounding_end = max(sounding_end, pedal_ends[n['id']])
    # Order the entries for melody.
    melody = sorted((n for n in notes if n['id'] in melody_ids), key=lambda n:n['start'])
    return dict(windows=windows, melody_ids=sorted(melody_ids), melody_confidence=None,
                melody_status='user_confirmed' if confirmed else 'candidate' if melody_ids else 'unknown',
                density=len(notes)/(hi-lo), low_density=sum(n['pitch'] < 55 for n in notes)/(hi-lo),
                phrase_gap_candidates=phrases,
                melody_motion_candidates=[dict(from_note_id=a['id'], to_note_id=b['id'],
                    semitones=b['pitch']-a['pitch']) for a,b in zip(melody,melody[1:])],
                expression=expression_evidence(piece, lo, hi),
                emotion_result=copy.deepcopy(piece.get('emotion', piece.get('emotion_analysis'))),
                key_status=tonal['status'], tonal_context=tonal,
                pedal_events_in_context=sum(lo <= p['time'] <= hi for p in piece.get('pedals', [])))


# Group the state and operations for rule climax generator.
class RuleClimaxGenerator:
    name = 'context_role_rules_v1'

    # Generate.
    def generate(self, source, start, end, mood='auto', cancel=None, progress=None):
        # Reject this input when mood not in MOODS.
        if mood not in MOODS:
            raise ValueError('Unknown emotional intent')
        # Checkpoint.
        checkpoint(cancel, progress, '分析原钢琴、上下文及演奏时间…')
        piece = source['piece']
        # Use read midi to compute , clock.
        _, clock = read_midi(base64.b64decode(source['midi_base64']))
        # Use context selection to compute selection, pulses.
        selection, pulses = context_selection(piece, clock, start, end)
        # Use music map to compute context.
        context = music_map(piece, selection, cancel)
        # Handle the case where mood == 'auto'.
        if mood == 'auto':
            # Choose effective based on context['density'] < 7.
            effective = 'warm' if context['density'] < 7 else 'tender'
            reason = '保守默认：密集钢琴采用更轻的持续支撑；密度不等于情绪识别'
        else:
            effective, reason = mood, '用户明确选择的编配意图'
        # Combine the values for ident.
        ident = 'climax-'+uuid.uuid4().hex
        # Snapshot doc as a dict.
        doc = dict(schema=SCHEMA, id=ident, revision=0, parent_revision=None, source=copy.deepcopy(source),
                   selection=selection, generator=self.name, mood=dict(requested=mood, effective=effective, basis=reason),
                   analysis=context, tracks=[], plan=[], warnings=[
                       '规则基线；情感/和弦/声部候选未经音乐听验。',
                       '未知拍号时采用原演奏起音锚点，不量化原钢琴，不生成固定鼓循环。'])
        # Collect the selected entries as channels.
        channels = [c for c in range(16) if c != 9 and c not in clock.used_channels]
        # Reject this input when no channels.
        if not channels:
            raise ValueError('No free MIDI channels for added instruments')
        lo, hi = selection['context_start'], selection['context_end']

        # Track.
        def track(role, name, program, low, high, poly=1, articulation='sustained-gm', drum=False):
            # Handle the case where drum.
            if drum:
                # Exit early when 9 in clock.used_channels.
                if 9 in clock.used_channels:
                    return None
                channel = 9
            else:
                # Exit early when no channels.
                if not channels:
                    return None
                # Use pop on channels to compute channel.
                channel = channels.pop(0)
            # Snapshot value as a dict.
            value = dict(id=ident+'-'+role, name=name, role=role, program=program, bank_msb=0, bank_lsb=0,
                         channel=channel, is_drum=drum, gain_db=-7., pan=-.18 if not doc['tracks'] else .18,
                         muted=False, range=[low, high], polyphony=poly, articulation=articulation, notes=[], controllers=[])
            # Collect value in doc['tracks'].
            doc['tracks'].append(value)
            return value

        def energy(t):
            # Exit early when t < start.
            if t < start:
                return .18+.3*(t-lo)/max(.01,start-lo)
            # Exit early when t <= end.
            if t <= end:
                return .5+.5*math.sin(math.pi*.5*(t-start)/max(.01,end-start))
            return max(.1, 1-(t-end)/max(.01,hi-end))

        def add(t, pitch, a, b, velocity):
            # Exit early when t is None or b - a < 0.08.
            if t is None or b-a < .08:
                return
            a, b = max(lo,a), min(hi,b)
            # Collect this entry in t['notes'].
            t['notes'].append(dict(id=t['id']+'-n'+str(len(t['notes'])), pitch=int(pitch),
                                   start=round(a,6), end=round(b,6), velocity=max(22,min(91,round(velocity)))))

        # Use track to compute support.
        support = track('harmonic_support', 'Viola' if effective == 'tender' else 'Warm strings',
                        41 if effective == 'tender' else 48, 55, 79, 1 if context['density'] > 7 else 2)
        previous = [62, 69]
        # Process i, window from enumerate(context['windows']).
        for i, window in enumerate(context['windows']):
            # Checkpoint.
            checkpoint(cancel)
            a, b, pcs = window['start'], window['end'], window['pitch_classes']
            # Skip this entry when not pcs or b - a < 0.3.
            if not pcs or b-a < .3:
                continue
            # No full-length wall of sound: thin entrance, phrase rests, taper exit.
            if (a < start and i % 2) or (a > end and i % 2):
                continue
            # Collect the selected entries as sounding.
            sounding = [n for n in piece['notes'] if n['start'] < b and n['end'] > a]
            # Collect the selected entries as melody.
            melody = [n['pitch'] for n in sounding if n['id'] in context['melody_ids']]
            # Take the smallest value for target.
            target = min(73, (min(melody)-5) if melody else 66)
            # Collect the selected entries as pool.
            pool = [p for p in range(55,80) if p%12 in pcs]
            chosen = []
            voices = 1 if window['status'] == 'observed_tones_only' or window['density'] > 7 else support['polyphony']
            # Process v from range(voices).
            for v in range(voices):
                # Collect the selected entries as valid.
                valid = [p for p in pool if all(abs(p-q) >= 5 for q in chosen)]
                # Handle the case where no valid.
                if not valid:
                    break
                # Take the smallest value for pitch.
                pitch = min(valid, key=lambda p: abs(p-previous[v])*.8 + abs(p-(target+v*7))*.45 +
                            sum(abs(p-n['pitch']) <= 1 for n in sounding)*2)
                # Bowed phrase motion: skip unsupported leaps rather than teleport.
                if abs(pitch-previous[v]) > 12:
                    continue
                # Collect pitch in chosen.
                chosen.append(pitch)
                previous[v] = pitch
                # Add.
                add(support,pitch,a+.04,b-min(.16,(b-a)*.12),38+24*energy(a)-v*4)
        # Handle the case where support['notes'].
        if support['notes']:
            # Order the entries for positions.
            positions = sorted(set([lo, start, (start+end)/2, end, hi]+
                                   [lo+i*.25 for i in range(1,math.ceil((hi-lo)/.25))]))
            # Collect the selected entries as support['controllers'].
            support['controllers'] = [dict(number=11, value=round(45+42*energy(t)),time=t) for t in positions]
        # Only fill low-register absence, never double an already busy left hand.
        if context['low_density'] < .65 and effective != 'tender':
            # Use track to compute bass.
            bass = track('bass_support','Acoustic bass',32,36,55,articulation='plucked-gm')
            last = 43
            # Process i, w from enumerate(context['windows']).
            for i,w in enumerate(context['windows']):
                if w['start'] < start or w['start'] >= end or w['low_density'] > .4 or i%2:
                    continue
                # Handle the case where w['alternatives'].
                if w['alternatives']:
                    # Read root from w['alternatives'][0]['root_pc'].
                    root = w['alternatives'][0]['root_pc']
                    # Take the smallest value for pitch.
                    pitch=min([p for p in range(36,56) if p%12 == root],key=lambda p:abs(p-last))
                    # Add.
                    add(bass,pitch,w['start'],min(w['end']-.1,w['start']+1.4),45+15*energy(w['start']))
                    last=pitch
        # Short responses are possible only with a labelled/anchored melody.
        melody = sorted([n for n in piece['notes'] if n['id'] in context['melody_ids'] and n['start'] < hi and n['end'] > lo],
                        key=lambda n:n['start'])
        # Collect the selected entries as gaps.
        gaps = [(a,b) for a,b in zip(melody,melody[1:]) if b['start']-a['end'] >= .8 and a['end'] >= start]
        # Handle the case where gaps and len(doc['tracks']) < 3.
        if gaps and len(doc['tracks']) < 3:
            # Use track to compute response.
            response = track('motif_response','Clarinet',71,55,86)
            # Process a, b from gaps[:4].
            for a,b in gaps[:4]:
                prior = [n for n in melody if n['start'] <= a['start']][-3:]
                # Skip this entry when len(prior) < 2.
                if len(prior)<2:
                    continue
                # Use next to compute w.
                w=next((w for w in context['windows'] if w['start']<=a['end']<w['end']),None)
                # Skip this entry when not w or not w['pitch_classes'].
                if not w or not w['pitch_classes']:
                    continue
                # Take the smallest value for duration.
                duration=min(1.5,b['start']-a['end']-.2)
                # Take the largest value for base.
                base=max(60,min(78,a['pitch']-5))
                # Process k, n from enumerate(prior[-2:]).
                for k,n in enumerate(prior[-2:]):
                    # Combine the values for target.
                    target=base+(n['pitch']-prior[-1]['pitch'])
                    # Take the smallest value for pitch.
                    pitch=min([p for p in range(55,87) if p%12 in w['pitch_classes']],key=lambda p:abs(p-target))
                    # Combine the values for at.
                    at=a['end']+.1+k*duration/2
                    # Add.
                    add(response,pitch,at,at+duration*.34,44+10*energy(at))
        # Sparse guitar pulse for uncluttered, metrically anchored warm contexts.
        if pulses and context['density'] < 5 and len(doc['tracks']) < 3 and effective == 'warm':
            # Use track to compute guitar.
            guitar = track('rhythmic_support','Nylon guitar',24,48,76,articulation='plucked-gm')
            # Process i, at from enumerate(pulses).
            for i,at in enumerate(pulses):
                # Skip this entry when not start <= at < end or i % 2.
                if not start <= at < end or i%2:
                    continue
                # Use next to compute w.
                w=next((w for w in context['windows'] if w['start']<=at<w['end']),None)
                # Skip this entry when not w or not w['pitch_classes'] or w['density'] > 6.
                if not w or not w['pitch_classes'] or w['density'] > 6:
                    continue
                # Collect the selected entries as pool.
                pool=[p for p in range(55,73) if p%12 in w['pitch_classes']]
                # Add.
                add(guitar,pool[(i//2)%len(pool)],at,min(at+.45,w['end']-.05),42+12*energy(at))
        if effective == 'driving' and pulses and context['density'] < 10 and len(doc['tracks']) < 3:
            # Use track to compute drums.
            drums = track('pulse','Light percussion',0,36,81,4,'drum-gm',True)
            # Process i, at from enumerate(pulses).
            for i,at in enumerate(pulses):
                # Handle the case where start <= at < end and i % 2 == 0.
                if start <= at < end and i%2 == 0:
                    # Add.
                    add(drums,42 if i%4 else 37,at,min(at+.09,hi),32+19*energy(at))
        # Collect the selected entries as doc['tracks'].
        doc['tracks'] = [t for t in doc['tracks'] if t['notes']]
        # Reject this input when not doc['tracks'].
        if not doc['tracks']:
            raise ValueError('音乐依据不足，未产生可靠的新声部；可调整高潮范围或确认旋律/拍点')
        # Process t from doc['tracks'].
        for t in doc['tracks']:
            # Collect this entry in doc['plan'].
            doc['plan'].append(dict(track_id=t['id'], role=t['role'], instrument=t['name'], range=t['range'],
                enter=min(n['start'] for n in t['notes']), exit=max(n['end'] for n in t['notes']),
                phases=['稀疏进入','音区与力度逐步展开','高潮支撑','留白退出'],
                strategy='observed harmony + nearest voice leading' if t['role']=='harmonic_support' else
                         'labelled motif fragment in melody gaps' if t['role']=='motif_response' else
                         'sparse local pulse / bass-gap support', note_count=len(t['notes'])))
        # Checkpoint.
        checkpoint(cancel, progress, '检查原钢琴保护、音域、通道和声部边界…')
        # Validate document.
        validate_document(doc)
        # Checkpoint.
        checkpoint(cancel)
        return doc


def edit_document(doc, track_id, *, note_id=None, changes=None, delete=False, add=None):
    # Use deepcopy on copy to compute result.
    result=copy.deepcopy(doc)
    # Use next to compute track.
    track=next(t for t in result['tracks'] if t['id']==track_id)
    # Use the available add.
    if add is not None:
        # Collect this entry in track['notes'].
        track['notes'].append(dict(add,id=track_id+'-edit-'+uuid.uuid4().hex))
    elif note_id is not None:
        # Use next to compute note.
        note=next(n for n in track['notes'] if n['id']==note_id)
        # Handle the case where delete.
        if delete:
            # Remove on track['notes'].
            track['notes'].remove(note)
        else:
            # Reject this input when set(changes or {}) - {'pitch', 'start', 'end', 'velocity'}.
            if set(changes or {}) - {'pitch','start','end','velocity'}:
                raise ValueError('Only note performance fields are editable')
            # Merge these entries into note.
            note.update(changes or {})
    else:
        # Reject this input when set(changes or {}) - {'muted', 'gain_db', 'pan'}.
        if set(changes or {}) - {'muted','gain_db','pan'}:
            raise ValueError('Only mix fields are editable')
        # Merge these entries into track.
        track.update(changes or {})
    result['parent_revision']=doc['revision']
    # Combine the values for result['revision'].
    result['revision']=doc['revision']+1
    result['edited']=True
    return validate_document(result)


# Save revision.
def save_revision(doc, folder):
    # Validate document.
    validate_document(doc)
    # Use resolve on Path(folder) to compute folder.
    folder = Path(folder).resolve()
    # Divide to calculate path.
    path = folder/(doc['id']+'-r'+str(doc['revision'])+'-'+uuid.uuid4().hex[:8]+'.climax.json')
    # Reject this input when path.resolve().parent != folder.
    if path.resolve().parent != folder:
        raise ValueError('Unsafe document save path outside versions directory')
    # Atomic create.
    atomic_create(path,canonical(doc))
    return path


# Track piece.
def track_piece(doc, track_id):
    # Use next to compute track.
    track=next(t for t in doc['tracks'] if t['id']==track_id)
    # Snapshot piece as a dict.
    piece=dict(schema_version='1.0', piece_id=track_id, version_id=str(doc['revision']),
               duration_seconds=doc['source']['piece']['duration_seconds'],
               notes=copy.deepcopy(track['notes']), pedals=[])
    return piece
