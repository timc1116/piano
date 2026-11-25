"""Project an engraved DuET piano part onto the candidate's shared clock."""
from bisect import bisect_left
from collections import Counter, defaultdict
from fractions import Fraction as F
from statistics import median
import xml.etree.ElementTree as ET

_STEPS = dict(zip('CDEFGAB', (0, 2, 4, 5, 7, 9, 11)))


def read_score(path, *, part=None):
    root = ET.parse(path).getroot()
    parts = root.findall('part')
    if root.tag != 'score-partwise':
        raise ValueError('不是可验证的 DuET MusicXML。')
    if part is None:
        if len(parts) != 1:
            raise ValueError('DuET 没有返回单一钢琴声部。')
        part = parts[0]
    divisions, meter, base = 1, F(4), F(0)
    pitched, pedals, ties = [], [], defaultdict(list)
    grace_ordinal = defaultdict(int)
    for measure in part.findall('measure'):
        cursor = peak = F(0)
        chord_at = None
        for item in measure:
            tag = item.tag
            if tag == 'attributes':
                divisions = int(item.findtext('divisions', str(divisions)))
                if divisions <= 0:
                    raise ValueError('DuET MusicXML 计时单位无效。')
                time = item.find('time')
                if time is not None and time.find('beats') is not None:
                    meter = sum((F(4 * sum(map(int, beats.text.split('+'))), int(unit.text))
                                 for beats, unit in zip(time.findall('beats'),time.findall('beat-type'))), F(0))
            elif tag in ('backup','forward'):
                duration = F(int(item.findtext('duration')), divisions)
                cursor += duration * (-1 if tag=='backup' else 1)
                if cursor < 0:
                    raise ValueError('DuET MusicXML 小节位置无效。')
                peak = max(peak,cursor)
                chord_at=None
            elif tag == 'direction':
                at=base+cursor+F(int(item.findtext('offset','0')),divisions)
                for pedal in item.findall('direction-type/pedal'):
                    kind=pedal.get('type')
                    if kind in ('stop','change'):
                        pedals.append((at,0))
                    if kind in ('start','change'):
                        pedals.append((at,127))
            elif tag == 'note':
                is_grace=item.find('grace') is not None
                duration=F(int(item.findtext('duration','0')),divisions)
                chord=item.find('chord') is not None
                if chord and chord_at is None:
                    raise ValueError('DuET MusicXML 和弦没有起音。')
                at=chord_at if chord else cursor
                if not chord:
                    chord_at=cursor
                    cursor+=duration
                peak=max(peak,cursor,at+duration)
                pitch=item.find('pitch')
                if pitch is None:
                    continue
                number=12*(int(pitch.findtext('octave'))+1)+_STEPS[pitch.findtext('step')]+int(pitch.findtext('alter','0'))
                staff=int(item.findtext('staff','1'))
                if staff not in (1,2) or not 21 <= number <= 108 or (duration<=0 and not is_grace):
                    raise ValueError('DuET 未返回有效的双谱表钢琴音。')
                on, end = base+at, base+at+duration
                flags={tie.get('type') for tie in item.findall('tie')+item.findall('notations/tied')}
                voice=item.findtext('voice','1')
                if 'stop' in flags:
                    # A tie can cross a staff or move to another voice. Prefer an exact
                    # staff/voice match, then accept only a unique contiguous predecessor.
                    options=[n for n in ties[number] if n['end']==on]
                    exact=[n for n in options if (n['staff'],n['voice'])==(staff,voice)]
                    options=exact or options
                    if len(options)!=1:
                        raise ValueError('DuET 跨段连音无法唯一配对。')
                    note=options[0]
                    note['end']=end
                    if 'start' not in flags:
                        ties[number].remove(note)
                else:
                    rank=grace_ordinal[(on,staff)]
                    note=dict(pitch=number,on=on,end=end,staff=staff,voice=voice,
                              grace=is_grace,rank=rank)
                    if is_grace:
                        grace_ordinal[(on,staff)] += 1
                    pitched.append(note)
                    if 'start' in flags:
                        ties[number].append(note)
        # Full bars in the DuET XML advance by meter; an implicit pickup or
        # implicit partial final bar advances by the actual longest voice.
        if measure.get('implicit')=='yes' or measure.get('number')=='0':
            length=peak
        else:
            length=max(peak,meter)
        if length<=0:
            raise ValueError('DuET MusicXML 有无时长的小节。')
        base+=length
    if not pitched or any(ties.values()):
        raise ValueError('DuET 钢琴谱为空或连音不完整。')
    return pitched,pedals,base


def _interpolator(anchors, span):
    beats=[b for b,_ in anchors]
    times=[t for _,t in anchors]
    if len(beats)<2:
        raise ValueError('DuET 钢琴谱缺少可靠的共同时间锚点。')
    duration=span
    def value(q):
        j=max(1,min(len(beats)-1,bisect_left(beats,q)))
        a,b=beats[j-1:j+1]
        x,y=times[j-1:j+1]
        return min(duration,max(0.,x+float((q-a)/(b-a))*(y-x)))
    return value


def project(xml, performance, duration):
    symbolic,pedals,_=read_score(xml)
    written, recorded = defaultdict(list), defaultdict(list)
    for order,n in enumerate(symbolic):
        written[n['pitch']].append((order,n))
    for n in performance:
        recorded[n['pitch']].append(n)
    for values in written.values():
        values.sort(key=lambda i:(i[1]['on'],not i[1]['grace'],i[1]['rank'],i[0]))
    for values in recorded.values():
        values.sort(key=lambda n:n['start'])
    paired={}
    groups=defaultdict(list)
    for pitch,values in written.items():
        observed=recorded[pitch]
        # Unambiguous across the entire take only when the same pitch occurs
        # the same number of times, at which point chronological identity holds.
        if len(values)==len(observed):
            for (i,n),raw in zip(values,observed):
                paired[i]=raw
                if not n['grace']:
                    groups[n['on']].append(raw['start'])
    # Median chord anchors with monotonic rejection of displaced/reordered
    # notes. A bounded lookback discards isolated reversals, not whole phrases.
    anchors=[]
    for q,times in sorted(groups.items()):
        middle=median(times)
        if anchors and middle<=anchors[-1][1]:
            continue
        if anchors and float(q-anchors[-1][0])<.125:
            continue
        anchors.append((q,middle))
    f=_interpolator(anchors,duration)
    residuals=sorted(abs(f(n['on'])-paired[i]['start']) for i,n in enumerate(symbolic)
                     if i in paired and not n['grace'])
    if len(residuals) < .65*len(symbolic) or residuals[int(.95*(len(residuals)-1))] > .45:
        raise ValueError('DuET 与候选键盘起音偏差过大，不能安全拼入总谱。')
    # Use actual model score time/duration under the monotone tempo warp.
    # No note is restored from the input; even mismatched same-pitch counts
    # retain only attacks actually present in the final model MusicXML.
    events=[]
    for i,n in enumerate(symbolic):
        start,end=f(n['on']),f(n['end'])
        if n['grace']:
            # Shared-grid engraver has no grace glyph API; make this exact
            # score attack a disclosed short anticipation before the anchor.
            end=max(.012,start-.018*n['rank'])
            start=max(0.,end-.022)
        elif end<=start:
            end=min(duration,start+.012)
        if not 0<=start<end<=duration:
            raise ValueError('DuET 音符超出共同时间轴。')
        events.append(dict(id='duet-'+str(i),pitch=n['pitch'],start=start,end=end,
                           velocity=paired[i]['velocity'] if i in paired else 75, duet_staff=n['staff']))
    pedal_events=[dict(time=f(q),value=v) for q,v in pedals]
    quality=dict(input_count=len(performance),score_count=len(events),anchors=len(anchors),
                 anchored_attacks=len(residuals),p95_anchor_error_seconds=residuals[int(.95*(len(residuals)-1))],
                 grace_mapped_as_short=sum(n['grace'] for n in symbolic),
                 model_staff_counts=dict(Counter(n['staff'] for n in symbolic)))
    return events,pedal_events,quality
