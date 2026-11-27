"""Project an engraved DuET piano part onto the candidate's shared clock."""
from bisect import bisect_left
from collections import Counter, defaultdict
from fractions import Fraction as F
from statistics import median
import xml.etree.ElementTree as ET

# Map written note letters to semitone offsets within an octave.
_STEPS = dict(zip('CDEFGAB', (0, 2, 4, 5, 7, 9, 11)))


# Read one DuET MusicXML part into quarter-note positions, attacks, and pedal events.
def read_score(path, *, part=None):
    # Read the XML document element before validating the score format.
    root = ET.parse(path).getroot()
    # Find the instrument parts declared in this score.
    parts = root.findall('part')
    # Reject document layouts that this part reader cannot interpret.
    if root.tag != 'score-partwise':
        raise ValueError('不是可验证的 DuET MusicXML。')
    # Use the sole instrument part if the caller did not select one.
    if part is None:
        # Reject this input when len(parts) != 1.
        if len(parts) != 1:
            raise ValueError('DuET 没有返回单一钢琴声部。')
        part = parts[0]
    divisions, meter, base = 1, F(4), F(0)
    pitched, pedals, ties = [], [], defaultdict(list)
    # Create grace ordinal buckets on first use.
    grace_ordinal = defaultdict(int)
    # Walk each measure in MusicXML document order, including cursor moves between voices.
    for measure in part.findall('measure'):
        # Reset the local cursor and longest voice for the new bar.
        cursor = peak = F(0)
        chord_at = None
        # Process item from measure.
        for item in measure:
            tag = item.tag
            # Handle the case where tag == 'attributes'.
            if tag == 'attributes':
                # Normalize divisions to an integer.
                divisions = int(item.findtext('divisions', str(divisions)))
                # Reject this input when divisions <= 0.
                if divisions <= 0:
                    raise ValueError('DuET MusicXML 计时单位无效。')
                # Look up 'time' on item for time.
                time = item.find('time')
                # Handle the case where time is not None and time.find('beats') is not None.
                if time is not None and time.find('beats') is not None:
                    # Express each meter component in quarter-note units and add the components.
                    meter = sum((F(4 * sum(map(int, beats.text.split('+'))), int(unit.text))
                                 for beats, unit in zip(time.findall('beats'),time.findall('beat-type'))), F(0))
            elif tag in ('backup','forward'):
                # Keep duration as an exact fraction.
                duration = F(int(item.findtext('duration')), divisions)
                # Accumulate cursor for this step.
                cursor += duration * (-1 if tag=='backup' else 1)
                # Reject this input when cursor < 0.
                if cursor < 0:
                    raise ValueError('DuET MusicXML 小节位置无效。')
                # Take the largest value for peak.
                peak = max(peak,cursor)
                chord_at=None
            elif tag == 'direction':
                # Place the pedal mark on the score timeline using its offset from the cursor.
                at=base+cursor+F(int(item.findtext('offset','0')),divisions)
                # Process pedal from item.findall('direction-type/pedal').
                for pedal in item.findall('direction-type/pedal'):
                    # Look up 'type' on pedal for kind.
                    kind=pedal.get('type')
                    # Handle the case where kind in ('stop', 'change').
                    if kind in ('stop','change'):
                        # Collect at, 0 in pedals.
                        pedals.append((at,0))
                    # Handle the case where kind in ('start', 'change').
                    if kind in ('start','change'):
                        # Collect at, 127 in pedals.
                        pedals.append((at,127))
            elif tag == 'note':
                is_grace=item.find('grace') is not None
                # Read the written span in fractions of a quarter note; grace notes can be zero-length.
                duration=F(int(item.findtext('duration','0')),divisions)
                chord=item.find('chord') is not None
                # Reject this input when chord and chord_at is None.
                if chord and chord_at is None:
                    raise ValueError('DuET MusicXML 和弦没有起音。')
                # Reuse the leading note onset for the rest of its chord.
                at=chord_at if chord else cursor
                # Handle the case where no chord.
                if not chord:
                    chord_at=cursor
                    # Advance the cursor once per chord, not once per notehead.
                    cursor+=duration
                # Take the largest value for peak.
                peak=max(peak,cursor,at+duration)
                # Look up 'pitch' on item for pitch.
                pitch=item.find('pitch')
                # Rests occupy time but do not produce a pitched attack.
                if pitch is None:
                    continue
                # Convert octave, note letter, and accidental to a MIDI pitch number.
                number=12*(int(pitch.findtext('octave'))+1)+_STEPS[pitch.findtext('step')]+int(pitch.findtext('alter','0'))
                # Normalize staff to an integer.
                staff=int(item.findtext('staff','1'))
                if staff not in (1,2) or not 21 <= number <= 108 or (duration<=0 and not is_grace):
                    raise ValueError('DuET 未返回有效的双谱表钢琴音。')
                on, end = base+at, base+at+duration
                # Read ties from both playback and engraving elements without counting them twice.
                flags={tie.get('type') for tie in item.findall('tie')+item.findall('notations/tied')}
                # Look up 'voice' on item for voice.
                voice=item.findtext('voice','1')
                # Handle the case where 'stop' in flags.
                if 'stop' in flags:
                    # A tie can cross a staff or move to another voice. Prefer an exact
                    # staff/voice match, then accept only a unique contiguous predecessor.
                    options=[n for n in ties[number] if n['end']==on]
                    # Collect the selected entries as exact.
                    exact=[n for n in options if (n['staff'],n['voice'])==(staff,voice)]
                    options=exact or options
                    # Reject this input when len(options) != 1.
                    if len(options)!=1:
                        raise ValueError('DuET 跨段连音无法唯一配对。')
                    note=options[0]
                    note['end']=end
                    # Handle the case where 'start' not in flags.
                    if 'start' not in flags:
                        # Remove on ties[number].
                        ties[number].remove(note)
                else:
                    rank=grace_ordinal[(on,staff)]
                    # Snapshot note as a dict.
                    note=dict(pitch=number,on=on,end=end,staff=staff,voice=voice,
                              grace=is_grace,rank=rank)
                    # Handle the case where is_grace.
                    if is_grace:
                        grace_ordinal[(on,staff)] += 1
                    # Collect note in pitched.
                    pitched.append(note)
                    # Handle the case where 'start' in flags.
                    if 'start' in flags:
                        # Collect note in ties[number].
                        ties[number].append(note)
        # Full bars in the DuET XML advance by meter; an implicit pickup or
        # implicit partial final bar advances by the actual longest voice.
        if measure.get('implicit')=='yes' or measure.get('number')=='0':
            length=peak
        else:
            # Take the largest value for length.
            length=max(peak,meter)
        # Reject this input when length <= 0.
        if length<=0:
            raise ValueError('DuET MusicXML 有无时长的小节。')
        base+=length
    # Reject this input when not pitched or any(ties.values()).
    if not pitched or any(ties.values()):
        raise ValueError('DuET 钢琴谱为空或连音不完整。')
    return pitched,pedals,base


def _interpolator(anchors, span):
    # Collect the selected entries as beats.
    beats=[b for b,_ in anchors]
    # Collect the selected entries as times.
    times=[t for _,t in anchors]
    # Reject this input when len(beats) < 2.
    if len(beats)<2:
        raise ValueError('DuET 钢琴谱缺少可靠的共同时间锚点。')
    duration=span
    def value(q):
        # Binary-search for the adjacent time anchors and use the closest segment at either edge.
        j=max(1,min(len(beats)-1,bisect_left(beats,q)))
        # Take the relevant slice of beats as a, b.
        a,b=beats[j-1:j+1]
        x,y=times[j-1:j+1]
        # Interpolate within the selected segment and clip the result to the recording span.
        return min(duration,max(0.,x+float((q-a)/(b-a))*(y-x)))
    return value


def project(xml, performance, duration):
    # Use read score to compute symbolic, pedals, .
    symbolic,pedals,_=read_score(xml)
    written, recorded = defaultdict(list), defaultdict(list)
    # Index written attacks by MIDI pitch, retaining their original score index.
    for order,n in enumerate(symbolic):
        # Collect order, n in written[n['pitch']].
        written[n['pitch']].append((order,n))
    # Index the performance attacks by pitch for chronological matching.
    for n in performance:
        # Collect n in recorded[n['pitch']].
        recorded[n['pitch']].append(n)
    # Process values from written.values().
    for values in written.values():
        # Order notes in score time and keep grace-note ordering stable within a chord.
        values.sort(key=lambda i:(i[1]['on'],not i[1]['grace'],i[1]['rank'],i[0]))
    # Process values from recorded.values().
    for values in recorded.values():
        # Order repeated recorded pitches by actual onset.
        values.sort(key=lambda n:n['start'])
    # Start an empty mapping for paired.
    paired={}
    # Create groups buckets on first use.
    groups=defaultdict(list)
    # Process pitch, values from written.items().
    for pitch,values in written.items():
        observed=recorded[pitch]
        # Unambiguous across the entire take only when the same pitch occurs
        # the same number of times, at which point chronological identity holds.
        if len(values)==len(observed):
            # Pair the kth written occurrence with the kth recorded occurrence of this pitch.
            for (i,n),raw in zip(values,observed):
                paired[i]=raw
                # Handle the case where not n['grace'].
                if not n['grace']:
                    # Use regular attacks as clock evidence; ornaments do not anchor the tempo.
                    groups[n['on']].append(raw['start'])
    # Median chord anchors with monotonic rejection of displaced/reordered
    # notes. A bounded lookback discards isolated reversals, not whole phrases.
    anchors=[]
    # Process q, times from sorted(groups.items()).
    for q,times in sorted(groups.items()):
        # Use the median onset of matched chord notes to reduce the impact of one late note.
        middle=median(times)
        # Discard an anchor that would make the shared clock move backward.
        if anchors and middle<=anchors[-1][1]:
            continue
        # Keep tiny written gaps from defining an unstable interpolation segment.
        if anchors and float(q-anchors[-1][0])<.125:
            continue
        # Collect q, middle in anchors.
        anchors.append((q,middle))
    # Use interpolator to compute f.
    f=_interpolator(anchors,duration)
    # Measure mapped onset discrepancies against the matched performance attacks.
    residuals=sorted(abs(f(n['on'])-paired[i]['start']) for i,n in enumerate(symbolic)
                     if i in paired and not n['grace'])
    if len(residuals) < .65*len(symbolic) or residuals[int(.95*(len(residuals)-1))] > .45:
        raise ValueError('DuET 与候选键盘起音偏差过大，不能安全拼入总谱。')
    # Use actual model score time/duration under the monotone tempo warp.
    # No note is restored from the input; even mismatched same-pitch counts
    # retain only attacks actually present in the final model MusicXML.
    events=[]
    # Process i, n from enumerate(symbolic).
    for i,n in enumerate(symbolic):
        start,end=f(n['on']),f(n['end'])
        # Handle the case where n['grace'].
        if n['grace']:
            # Shared-grid engraver has no grace glyph API; make this exact
            # score attack a disclosed short anticipation before the anchor.
            end=max(.012,start-.018*n['rank'])
            # Take the largest value for start.
            start=max(0.,end-.022)
        elif end<=start:
            # Take the smallest value for end.
            end=min(duration,start+.012)
        # Reject this input when not 0 <= start < end <= duration.
        if not 0<=start<end<=duration:
            raise ValueError('DuET 音符超出共同时间轴。')
        # Collect this entry in events.
        events.append(dict(id='duet-'+str(i),pitch=n['pitch'],start=start,end=end,
                           velocity=paired[i]['velocity'] if i in paired else 75, duet_staff=n['staff']))
    # Map pedal changes through the same clock as the notes.
    pedal_events=[dict(time=f(q),value=v) for q,v in pedals]
    # Keep alignment coverage and residuals for diagnosis, not as audio accuracy scores.
    quality=dict(input_count=len(performance),score_count=len(events),anchors=len(anchors),
                 anchored_attacks=len(residuals),p95_anchor_error_seconds=residuals[int(.95*(len(residuals)-1))],
                 grace_mapped_as_short=sum(n['grace'] for n in symbolic),
                 model_staff_counts=dict(Counter(n['staff'] for n in symbolic)))
    return events,pedal_events,quality
