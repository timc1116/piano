"""Offline numbered notation for the already generated single melody score."""
from dataclasses import dataclass
from fractions import Fraction
from html import escape
from io import BytesIO
from pathlib import Path
import xml.etree.ElementTree as ET
import unicodedata
import json
from .meter_choices import ASYMMETRIC
from . import jianpu_readability as readability

KEYS = ('C', 'Db', 'D', 'Eb', 'E', 'F', 'F#', 'G', 'Ab', 'A', 'Bb', 'B')
FIFTHS = {'Cb':-7,'Gb':-6,'Db':-5,'Ab':-4,'Eb':-3,'Bb':-2,'F':-1,'C':0,
          'G':1,'D':2,'A':3,'E':4,'B':5,'F#':6,'C#':7}
LETTERS = 'CDEFGAB'
# Snapshot pc as a dict.
PC = dict(zip(LETTERS, (0,2,4,5,7,9,11)))
SHARP = 'FCGDAEB'
FLAT = 'BEADGCF'
# Index the selected entries as types.
TYPES = {k: Fraction(n, d) for k,n,d in (
    ('whole',4,1),('half',2,1),('quarter',1,1),('eighth',1,2),
    ('16th',1,4),('32nd',1,8),('64th',1,16),('128th',1,32))}
# Assemble the mapping for kinds.
KINDS = {'major':'','minor':'m','diminished':'dim','dominant':'7',
         'major-seventh':'maj7','minor-seventh':'m7','diminished-seventh':'dim7',
         'half-diminished':'m7♭5','augmented':'+','suspended-second':'sus2',
         'suspended-fourth':'sus4','major-sixth':'6','minor-sixth':'m6',
         'power':'5','other':''}

# Keep result fields together as one record.
@dataclass(frozen=True)
class Result:
    svg: bytes
    musicxml: bytes
    offset: int
    key: str
    suggestions: int
    staff_svg: bytes
    readable_svg: bytes=b''
    smoothed_gaps: int=0

# Group the state and operations for invalid score.
class InvalidScore(ValueError):
    """Malformed source rather than a well-formed unsupported score."""

# Load.
def _load(source):
    # Choose data based on isinstance(source, bytes).
    data = source if isinstance(source, bytes) else Path(source).read_bytes()
    # Reject this input when len(data) > 16000000.
    if len(data)>16_000_000:
        raise ValueError('Score file is too large')
    try:
        # Use fromstring on et to compute root.
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        raise InvalidScore('Invalid MusicXML') from exc
    # Reject this input when root.tag != 'score-partwise'.
    if root.tag != 'score-partwise':
        raise ValueError('Select a MusicXML melody part')
    if any(not t.findtext('beats') or not t.findtext('beat-type') for t in root.findall('.//attributes/time')):
        raise InvalidScore('Missing time signature fields')
    return root

def _supported_notation(node):
    # Exit early when node.tag == 'tied'.
    if node.tag == 'tied':
        return True
    if node.tag != 'other-notation' or node.attrib != {'type':'single'} or len(node) or len(node.text or '')>4096:
        return False
    try:
        # Use loads on json to compute m.
        m=json.loads(node.text or '')
    except ValueError:
        return False
    return (isinstance(m,dict) and set(m)=={'contract','note_id','role','velocity','voice_id'}
            and m['contract']=='musicxml-n1-b-1' and isinstance(m['note_id'],str) and bool(m['note_id'])
            and isinstance(m['role'],str) and type(m['velocity']) is int and 0<=m['velocity']<=127
            and type(m['voice_id']) is int and m['voice_id']>0)

def _pitch(node):
    # Look up 'step' on node for step.
    step = node.findtext('step')
    # Normalize alteration to an integer.
    alteration = int(node.findtext('alter', '0'))
    # Normalize octv to an integer.
    octv = int(node.findtext('octave', '4'))
    if step not in LETTERS or abs(alteration)>2 or not 0<=octv<=9:
        raise ValueError('Unsupported pitch')
    return step,alteration,octv

def _pc(p):
    return (PC[p[0]] + p[1]) % 12

def _midi(p):
    return (p[2]+1)*12+PC[p[0]]+p[1]

def _tonic(k):
    return k[0], (1 if k.endswith('#') else -1 if k.endswith('b') else 0), 4

def _spell(p):
    return p[0] + ('♯'*p[1] if p[1]>=0 else '♭'*(-p[1]))

def _signature(k):
    n=FIFTHS[k]
    return {s: ((1 if n>=0 else -1) if s in (SHARP if n>=0 else FLAT)[:abs(n)] else 0) for s in LETTERS}

# Move.
def _move(p, source, target, shift):
    step = LETTERS[(LETTERS.index(p[0])+LETTERS.index(target[0])-LETTERS.index(source[0]))%7]
    # Combine the values for m.
    m = _midi(p)+shift
    # Subtract to find alt.
    alt = (m-PC[step]+6)%12-6
    # Reject this input when abs(alt) > 2 or not 0 <= m <= 127.
    if abs(alt)>2 or not 0<=m<=127:
        raise ValueError('Transposition exceeds supported pitch spelling or range')
    return step, alt, ((m-PC[step]-alt)//12)-1

# Set pitch.
def _set_pitch(node,p,tags=('step','alter','octave')):
    step,alt,octv=tags
    node.find(step).text=p[0]
    # Look up alt on node for a.
    a=node.find(alt)
    # Handle the case where not p[1].
    if not p[1]:
        # Use the available a.
        if a is not None:
            # Remove on node.
            node.remove(a)
    else:
        # Handle a missing a.
        if a is None:
            # Use element on et to compute a.
            a=ET.Element(alt)
            # Insert on node.
            node.insert(list(node).index(node.find(step))+1,a)
        # Normalize text to text.
        a.text=str(p[1])
    # Handle the case where octv.
    if octv:
        # Normalize text to text.
        node.find(octv).text=str(p[2])

def _harmony(h):
    # Look up 'kind' on h for kind.
    kind=h.find('kind')
    if (kind is None or kind.text not in KINDS or set(x.tag for x in h)-
            {'root','kind','bass','inversion','offset','staff','degree'}):
        raise ValueError('Unsupported chord notation')
    # Look up 'root' on h for root.
    root=h.find('root')
    # Handle a missing root.
    if root is None:
        raise ValueError('Chord lacks explicit root')
    def h_pitch(node,prefix):
        p=(node.findtext(prefix+'-step'),int(node.findtext(prefix+'-alter','0')),4)
        # Reject this input when p[0] not in LETTERS or abs(p[1]) > 2.
        if p[0] not in LETTERS or abs(p[1])>2:
            raise ValueError('Unsupported chord spelling')
        return p
    # Look up 'bass' on h for bass.
    bass=h.find('bass')
    text=kind.get('text') or KINDS[kind.text]
    # Preserve text labels, but do not silently discard an added interval.
    for degree in h.findall('degree'):
        if [degree.findtext(k) for k in ('degree-value','degree-alter','degree-type')]==['6','0','add'] and kind.text=='diminished':
            text='dim(add6)'
        else:
            raise ValueError('Unsupported chord interval')
    # Reject this input when kind.text == 'other' and (not text).
    if kind.text=='other' and not text:
        raise ValueError('Chord has no displayed quality')
    if bass is None and h.find('inversion') is not None and int(h.findtext('inversion'))!=0:
        raise ValueError('Chord inversion lacks an explicit bass')
    return h_pitch(root,'root'),text,(h_pitch(bass,'bass') if bass is not None else None)

def _timeline(part, melody):
    out=[]
    div=0
    meter=None
    fifths=None
    pending=None
    voice=None
    # Process mi, m from enumerate(part.findall('measure')).
    for mi,m in enumerate(part.findall('measure')):
        # Use fraction to compute pos.
        pos=Fraction()
        chord_at=pos
        events=[]
        harmonies=[]
        # Process x from m.
        for x in m:
            tag=x.tag
            # Handle the case where tag == 'attributes'.
            if tag=='attributes':
                # Normalize n to an integer.
                n=int(x.findtext('divisions',str(div)))
                # Reject this input when n <= 0.
                if n<=0:
                    raise ValueError('Missing score divisions')
                div=n
                # Look up 'key/fifths' on x for n.
                n=x.findtext('key/fifths')
                # Use the available n.
                if n is not None:
                    # Normalize n to an integer.
                    n=int(n)
                    # Reject this input when fifths is not None and n != fifths.
                    if fifths is not None and n!=fifths:
                        raise ValueError('Key changes are not supported in numbered notation yet')
                    fifths=n
                if melody and (int(x.findtext('staves','1'))!=1 or x.find('transpose') is not None
                               or x.find('key/key-step') is not None or
                               any((c.findtext('sign'),c.findtext('line'))!=('G','2')
                                   or c.find('clef-octave-change') is not None for c in x.findall('clef'))):
                    raise ValueError('Select a single concert-pitch melody')
                # Look up 'time' on x for t.
                t=x.find('time')
                # Use the available t.
                if t is not None:
                    meter=(int(t.findtext('beats')),int(t.findtext('beat-type')))
                    # Reject this input when meter[0] <= 0 or meter[1] not in (2, 4, 8, 16).
                    if meter[0]<=0 or meter[1] not in (2,4,8,16):
                        raise ValueError('Unsupported time signature')
            elif tag in ('backup','forward'):
                # Reject this input when no div.
                if not div:
                    raise ValueError('Missing score divisions')
                # Use fraction to compute d.
                d=Fraction(int(x.findtext('duration')),div)
                # Accumulate pos for this step.
                pos+=d if tag=='forward' else -d
                # Reject this input when pos < 0.
                if pos<0:
                    raise ValueError('Invalid score timing')
            elif tag=='note':
                # Reject this input when no div.
                if not div:
                    raise ValueError('Missing score divisions')
                # Use fraction to compute d.
                d=Fraction(int(x.findtext('duration','0')),div)
                # Reject this input when d <= 0.
                if d<=0:
                    raise ValueError('Grace or nonpositive duration is unsupported')
                rest=x.find('rest') is not None
                # Choose p based on rest.
                p=None if rest else _pitch(x.find('pitch') if x.find('pitch') is not None else ET.Element('pitch'))
                is_chord=x.find('chord') is not None
                # Choose start based on is_chord.
                start=chord_at if is_chord else pos
                # Handle the case where melody.
                if melody:
                    # Look up 'voice' on x for v.
                    v=x.findtext('voice','1')
                    # Choose voice based on voice is None.
                    voice=v if voice is None else voice
                    # Reject this input when is_chord or v != voice or x.findtext('staff', '1') != '1'.
                    if is_chord or v!=voice or x.findtext('staff','1')!='1':
                        raise ValueError('Numbered notation requires a monophonic melody')
                    if (set(y.tag for y in x)-{'duration','pitch','rest','tie','voice','type','dot','staff','beam','stem','accidental','notations','instrument','lyric'} or
                            x.find('lyric') is not None or
                            any(not _supported_notation(y) for y in x.findall('notations/*'))):
                        raise ValueError('Unsupported melody notation')
                    # Look up 'type' on x for typ.
                    typ=x.findtext('type')
                    # Count items for dots.
                    dots=len(x.findall('dot'))
                    if typ not in TYPES or dots>2 or d!=TYPES[typ]*(2-Fraction(1,2**dots)):
                        raise ValueError('Unsupported written duration')
                    # Combine the flags or values for ties.
                    ties={y.get('type') for y in x.findall('tie')} | {y.get('type') for y in x.findall('notations/tied')}
                    # Reject this input when not ties <= {'start', 'stop'} or (rest and ties).
                    if not ties<={'start','stop'} or (rest and ties):
                        raise ValueError('Unsupported tie')
                    if ('stop' in ties)!=(pending is not None) or (pending is not None and p!=pending):
                        raise ValueError('Invalid tie chain')
                    # Choose pending based on 'start' in ties.
                    pending=p if 'start' in ties else None
                else:
                    typ=None;dots=0;ties=set()
                # Collect start, d, p, typ, dots, ties, x in events.
                events.append((start,d,p,typ,dots,ties,x))
                # Handle the case where no is chord.
                if not is_chord:
                    chord_at=pos
                    pos+=d
            elif tag=='harmony' and melody:
                # Reject this input when no div.
                if not div:
                    raise ValueError('Missing score divisions')
                # Collect , *_harmony(x), x in harmonies.
                harmonies.append((pos+Fraction(int(x.findtext('offset','0')),div), *_harmony(x),x))
            elif melody and tag not in ('print','direction','barline'):
                raise ValueError('Unsupported MusicXML element '+tag)
            elif melody and tag=='direction':
                # Choose metric names based on meter and meter[1] == 8.
                metric_names={'+'.join(map(str,groups)) for groups in ASYMMETRIC.get(meter[0],())} if meter and meter[1]==8 else set()
                # Look up 'direction-type/words' on x for status words.
                status_words=x.find('direction-type/words')
                status=(status_words.text if status_words is not None and x.get('id','').startswith('piano-harmony-status-')
                        and status_words.text in ('?','N.C.') else None)
                if any(y.tag not in ('metronome','words') or
                       (y.tag=='words' and y.get('print-object')!='no'
                        and not (y.text=='\u2060' and x.find('sound[@tempo]') is not None)
                        and y.text not in metric_names and not (status and y is status_words))
                       for y in x.findall('direction-type/*')):
                    raise ValueError('Unsupported visible direction')
                # Handle the case where status.
                if status:
                    # Collect , None, status, None, x in harmonies.
                    harmonies.append((pos+Fraction(int(x.findtext('offset','0')),div),None,status,None,x))
            elif melody and tag=='barline':
                # Reject this input when any((y.tag not in ('repeat', 'bar-style') for y in x)).
                if any(y.tag not in ('repeat','bar-style') for y in x):
                    raise ValueError('Unsupported barline ending')
        # Reject this input when not meter or not div or (not events).
        if not meter or not div or not events:
            raise ValueError('No timed notes in the selected part')
        # Take the largest value for end.
        end=max(e[0]+e[1] for e in events)
        # Handle the case where melody.
        if melody:
            # Use fraction to compute expected.
            expected=Fraction()
            # Process event from events.
            for event in events:
                # Reject this input when event[0] != expected.
                if event[0]!=expected:
                    raise ValueError('Overlapping notes or missing rests in selected melody')
                expected+=event[1]
            if end>Fraction(meter[0]*4,meter[1]) or not all(0<=x[0]<end for x in harmonies):
                raise ValueError('Invalid duration or harmony position')
        # Collect m, div, meter, end, events, harmonies in out.
        out.append((m,div,meter,end,events,harmonies))
    # Use the available pending.
    if pending is not None:
        raise ValueError('Unclosed tie')
    # Reject this input when no out.
    if not out:
        raise ValueError('No measures in the selected part')
    return out,fifths

def _suggest(timeline,source,accompaniment):
    from .jianpu_harmony import analyze,BarEvidence
    def file_arg(value):
        return BytesIO(value) if isinstance(value,bytes) else value
    # Use analyze to compute suggestions.
    suggestions=analyze(file_arg(source),file_arg(accompaniment))
    # Handle the case where no suggestions.
    if not suggestions:
        # Collect the selected entries as suggestions.
        suggestions=[BarEvidence(i,Fraction(0),'uncertain') for i in range(len(timeline))]
    # Deduplicate entries for authored.
    authored={i for i,(_,_,_,_,_,chords) in enumerate(timeline) if chords}
    indices={}
    count=0
    # Process row from suggestions.
    for row in suggestions:
        m,div,_,_,_,chords=timeline[row.measure_index]
        # Skip this entry when row.measure_index in authored.
        if row.measure_index in authored:
            continue
        # Handle the case where row.chord.
        if row.chord:
            try:
                # Use as musicxml on chord to compute h.
                h=row.chord.as_musicxml(div)
            except ValueError:
                continue
            # Set on h.
            h.set('color','#35674F')
            # Collect offset, *_harmony(h), h in chords.
            chords.append((row.offset,*_harmony(h),h))
            count+=1
        else:
            # Choose label based on row.state == 'no-accompaniment'.
            label='N.C.' if row.state=='no-accompaniment' else '?'
            # Use element on et to compute h.
            h=ET.Element('direction',placement='above',id=f'piano-harmony-status-{row.measure_index+1}')
            # Use sub element on et to compute words.
            words=ET.SubElement(ET.SubElement(h,'direction-type'),'words',color='#66756D')
            words.text=label
            # Handle the case where row.offset.
            if row.offset:
                # Scale the value for offset.
                offset=row.offset*div
                # Skip this entry when offset.denominator != 1.
                if offset.denominator!=1:
                    continue
                # Normalize text to text.
                ET.SubElement(h,'offset').text=str(offset.numerator)
            # Collect offset, None, label, None, h in chords.
            chords.append((row.offset,None,label,None,h))
        # Look up row.measure_index on indices for before.
        before=indices.get(row.measure_index,0)
        # Keep processing while before < len(m) and m[before].tag in ('print', 'attributes').
        while before<len(m) and m[before].tag in ('print','attributes'):
            before+=1
        # Insert on m.
        m.insert(before,h)
        # Combine the values for indices[row.measure_index].
        indices[row.measure_index]=before+1
    return count

def _svg(timeline,key,shift,suggestions,anchor,staff=False,draft=False,language=None,smoothed=0):
    w=1000
    # Handle the case where staff.
    if staff:
        # Combine the values for height.
        height=95+((len(timeline)+3)//4)*120
        row=lambda i:i//4
        y=lambda i:128+row(i)*120
        bar=lambda i:116+i%4*217
        size=lambda i:217
    else:
        # Use place on readability to compute w, height, plan.
        w,height,plan=readability.place(timeline)
        row=lambda i:plan[i].row
        label_lanes={}
        widths={}
        def chord_label(r,q,b):
            return (_spell(r)+q+('/'+_spell(b) if b else '')) if r else q
        # Process i, *_, harmonies from enumerate(timeline).
        for i,(*_,harmonies) in enumerate(timeline):
            # Use setdefault on widths to compute lanes.
            lanes=widths.setdefault(row(i),[])
            # Process t, r, q, b,  from sorted(harmonies, key=lambda h: h[0]).
            for t,r,q,b,_ in sorted(harmonies,key=lambda h:h[0]):
                X=plan[i].positions[t]
                # Scale the value for half.
                half=5.8*len(chord_label(r,q,b))
                # Use next to compute lane.
                lane=next((l for l,right in enumerate(lanes) if X-half>=right),len(lanes))
                # Handle the case where lane == len(lanes).
                if lane==len(lanes): lanes.append(0)
                # Combine the values for lanes[lane].
                lanes[lane]=X+half+4
                # Append.
                label_lanes.setdefault((i,t),[]).append(lane)
        extra=0
        baselines={}
        # Process system from sorted(widths).
        for system in sorted(widths):
            # Accumulate extra for this step.
            extra+=20*max(0,len(widths[system])-2)
            # Combine the values for baselines[system].
            baselines[system]=readability.TOP+system*readability.ROW_HEIGHT+extra
        height+=extra
        y=lambda i:baselines[row(i)]
        bar=lambda i:plan[i].left
        size=lambda i:plan[i].width
    groups=[]
    def text(x,y,s,size=21,fill='#23352B',font=None):
        # Choose attrs based on font.
        attrs=f' font-family="{font}"' if font else ''
        # Collect this entry in groups.
        groups.append(f'<text x="{x:.2f}" y="{y:.2f}" font-size="{size}" text-anchor="middle" fill="{fill}"{attrs}>{escape(str(s))}</text>')
    def line(x,y,X,Y,width=1.15):
        # Collect this entry in groups.
        groups.append(f'<path d="M{x:.2f} {y:.2f} L{X:.2f} {Y:.2f}" fill="none" stroke="#23352B" stroke-width="{width}"/>')
    def dot(x,y):
        # Collect this entry in groups.
        groups.append(f'<circle cx="{x:.2f}" cy="{y:.2f}" r="1.6" fill="#23352B"/>')
    def curve(x,Y,X):
        # Collect this entry in groups.
        groups.append(f'<path d="M{x:.2f} {Y:.2f} Q{(x+X)/2:.2f} {Y-13:.2f} {X:.2f} {Y:.2f}" fill="none" stroke="#23352B" stroke-width="1.15"/>')
    def pos(i,t,end):
        return bar(i)+22+float(t/end)*192 if staff else plan[i].positions[t]
    captions = {
        'en': ('Melody draft', 'Suggested harmony', 'st'),
        'zh_CN': ('主旋律草稿', '和弦建议', '半音'),
        'zh_TW': ('主旋律草稿', '和弦建議', '半音'),
    }
    # Look up language on captions for draft label, harmony label, units.
    draft_label, harmony_label, units = captions.get(
        language, ('Melody draft / 主旋律草稿', 'Suggested harmony / 和弦建议', 'st')
    )
    # Text.
    text(w/2,34,f'1 = {_spell(_tonic(key))} · {shift:+d} {units}',29)
    caption='  ·  '.join(label for show,label in ((draft,draft_label),(suggestions,harmony_label)) if show)
    # Test for at least one match for show status.
    show_status=any(not r for *_,harmonies in timeline for _,r,_,_,_ in harmonies)
    legends={'en':'? Unclear • N.C. No accompaniment',
             'zh_CN':'? 和弦待确认 · N.C. 无伴奏',
             'zh_TW':'? 和弦待確認 · N.C. 無伴奏'}
    # Handle the case where show_status.
    if show_status:
        caption='  ·  '.join(t for t in (caption,legends.get(language,legends['zh_CN'])) if t)
    # Handle the case where smoothed.
    if smoothed:
        labels={'en':'Simplified numbered notation', 'zh_TW':'易讀簡譜・休止併入前音', 'zh_CN':'易读简谱・休止并入前音'}
        # Choose caption based on caption.
        caption='  ·  '.join((labels.get(language,labels['zh_CN']),caption)) if caption else labels.get(language,labels['zh_CN'])
    # Handle the case where caption.
    if caption:
        # Text.
        text(w/2,59,caption,15,'#35674F')
    # Use signature to compute sig.
    sig=_signature(key)
    previous=None
    # Process i, m, div, meter, end, notes, harmonies from enumerate(timeline).
    for i,(m,div,meter,end,notes,harmonies) in enumerate(timeline):
        # Use bar to compute l.
        L=bar(i); Y=y(i)
        leading=i==0 or row(i-1)!=row(i)
        closing=i+1==len(timeline) or row(i+1)!=row(i)
        # Handle the case where no staff.
        if not staff:
            # Collect this entry in groups.
            groups.append(f'<g data-y="{Y}" data-measure="{escape(m.get("number",str(i+1)))}" data-row="{row(i)}" data-left="{L}" data-width="{size(i)}">')
        # Choose meter groups based on meter[1] == 8.
        meter_groups={'+'.join(map(str,g)) for g in ASYMMETRIC.get(meter[0],())} if meter[1]==8 else set()
        # Handle the case where i == 0.
        if i==0:
            # Use next to compute group.
            group=next((z.text for z in m.findall('direction/direction-type/words') if z.text in meter_groups),None)
            # Handle the case where group.
            if group:
                # Text.
                text(w/2,80,f'{meter[0]}/{meter[1]} · {group}',15,'#35674F')
        # Handle the case where staff.
        if staff:
            # Handle the case where i % 4 == 0.
            if i%4==0:
                # Choose glyph based on FIFTHS[key] >= 0.
                glyph='♯' if FIFTHS[key]>=0 else '♭'
                # Choose slots based on FIFTHS[key] >= 0.
                slots=([-13,.5,-17.5,-4,9.5,-8,5.5] if FIFTHS[key]>=0 else [5,-8,9.5,-4,14,.5,18.5])
                # Process yy from range(-18, 19, 9).
                for yy in range(-18,19,9):
                    # Line.
                    line(L-103,Y+yy,L,Y+yy,.9)
                # Text.
                text(L-92,Y+17,'𝄞',42,font='Segoe UI Symbol')
                # Process j, dy from enumerate(slots[:abs(FIFTHS[key])]).
                for j,dy in enumerate(slots[:abs(FIFTHS[key])]):
                    # Text.
                    text(L-76+j*8,Y+dy,glyph,12,font='Segoe UI Symbol')
            # Process yy from range(-18, 19, 9).
            for yy in range(-18,19,9):
                # Line.
                line(L,Y+yy,L+217,Y+yy,.9)
        # Line.
        line(L,Y-20,L,Y+20)
        # Handle the case where closing.
        if closing:
            # Line.
            line(L+size(i),Y-20,L+size(i),Y+20)
        # Text.
        text(L+10,Y-(25 if staff else max(77,37+20*len(widths[row(i)]))),m.get('number',str(i+1)),12,'#526B5B')
        # Handle the case where leading or meter != timeline[i - 1][2].
        if leading or meter!=timeline[i-1][2]:
            # Text.
            text(L-20,Y-4,meter[0],16);line(L-28,Y,L-12,Y);text(L-20,Y+16,meter[1],16)
        # Process mark from m.findall('barline/repeat').
        for mark in m.findall('barline/repeat'):
            # Look up 'direction' on mark for direction.
            direction=mark.get('direction')
            if direction not in ('forward','backward') or mark.get('times') not in (None,'2'):
                raise ValueError('Unsupported repeat')
            # Choose x based on direction == 'forward'.
            x=L+5 if direction=='forward' else L+size(i)+1
            # Line.
            line(x,Y-20,x,Y+20);dot(x+(5 if direction=='forward' else -5),Y-5);dot(x+(5 if direction=='forward' else -5),Y+5)
        # Process t, r, q, b,  from sorted(harmonies, key=lambda h: h[0]).
        for t,r,q,b,_ in sorted(harmonies,key=lambda h:h[0]):
            # Choose label based on r.
            label=(_spell(r)+q+('/'+_spell(b) if b else '')) if r else q
            # Use pos to compute x.
            X=pos(i,t,end)
            # Choose lane based on staff.
            lane=0 if staff else label_lanes[(i,t)].pop(0)
            # Handle the case where no staff.
            if not staff:
                # Collect this entry in groups.
                groups.append(f'<g data-chord-t="{t}" data-x="{X}" data-chord-lane="{lane}">')
            # Text.
            text(X,Y-40-lane*20,label,18 if r else 15,'#35674F' if r else '#66756D')
            # Handle the case where no staff.
            if not staff: groups.append('</g>')
        # Process t, d, p, typ, dots, ties, node from notes.
        for t,d,p,typ,dots,ties,node in notes:
            # Use pos to compute x.
            X=pos(i,t,end)
            # Handle the case where no staff.
            if not staff:
                # Collect this entry in groups.
                groups.append(f'<g data-note-t="{t}" data-duration="{d}" data-x="{X}" data-pitch="{_midi(p) if p else "rest"}">')
            # Subtract to find tie y.
            tie_y=Y-25
            # Handle the case where staff and p.
            if staff and p:
                octave,letter=p[2],LETTERS.index(p[0])
                # Subtract to find z.
                z=Y+18-4.5*((octave-4)*7+letter-2)
                # Look up 'accidental' on node for acc.
                acc=node.findtext('accidental')
                # Handle the case where acc.
                if acc:
                    # Text.
                    text(X-13,z+4,{'flat-flat':'♭♭','flat':'♭','natural':'♮','sharp':'♯','double-sharp':'𝄪'}.get(acc,acc),12,font='Segoe UI Symbol')
                # Process ld from range(1, 8).
                for ld in range(1,8):
                    # Handle the case where z >= Y + 18 + ld * 9.
                    if z>=Y+18+ld*9:
                        # Line.
                        line(X-8,Y+18+ld*9,X+8,Y+18+ld*9)
                    # Handle the case where z <= Y - 18 - ld * 9.
                    if z<=Y-18-ld*9:
                        # Line.
                        line(X-8,Y-18-ld*9,X+8,Y-18-ld*9)
                # Choose fill based on typ in ('half', 'whole').
                fill='none' if typ in ('half','whole') else '#23352B'
                # Collect this entry in groups.
                groups.append(f'<ellipse cx="{X:.2f}" cy="{z:.2f}" rx="5.3" ry="3.35" transform="rotate(-15 {X:.2f} {z:.2f})" fill="{fill}" stroke="#23352B" stroke-width="1.15"/>')
                # Choose s based on z <= Y.
                s=1 if z<=Y else -1
                # Subtract to find stem.
                stem=X-4.8*s
                # Combine the values for stem end.
                stem_end=z+s*26
                # Handle the case where typ != 'whole'.
                if typ!='whole':
                    # Line.
                    line(stem,z,stem,stem_end)
                # Process each f.
                for f in range({'eighth':1,'16th':2,'32nd':3,'64th':4,'128th':5}.get(typ,0)):
                    # Subtract to find yy.
                    yy=stem_end-f*s*5.5
                    # Collect this entry in groups.
                    groups.append(f'<path d="M{stem:.2f} {yy:.2f} q 2 {-s*5} 7 {-s*9} t 1 {-s*8} q 1 {s*7} -5 {s*10} Z" fill="#23352B"/>')
                # Process k from range(dots).
                for k in range(dots):
                    # Dot.
                    dot(X+9+k*4,z-1)
                # Subtract to find tie y.
                tie_y=z-7
            elif staff:
                # Use get to compute name.
                name={'16th':'SIXTEENTH','32nd':'THIRTY-SECOND','64th':'SIXTY-FOURTH',
                      '128th':'ONE HUNDRED TWENTY-EIGHTH'}.get(typ,typ.upper())
                # Text.
                text(X,Y+9,unicodedata.lookup('MUSICAL SYMBOL '+name+' REST'),29,font='Segoe UI Symbol')
                # Process k from range(dots).
                for k in range(dots):
                    # Dot.
                    dot(X+10+k*4,Y)
            elif p:
                # Use the remainder for degree.
                degree=(LETTERS.index(p[0])-LETTERS.index(key[0]))%7
                # Subtract to find alter.
                alter=p[1]-sig[p[0]]
                # Divide into whole units for octave.
                octave=(_midi(p)-anchor)//12
                # Reject this input when abs(octave) > 4.
                if abs(octave)>4:
                    raise ValueError('Unsupported octave')
                # Handle the case where alter.
                if alter:
                    # Text.
                    text(X-10,Y-1,('♯'*alter if alter>0 else '♭'*(-alter)),12)
                # Text.
                text(X,Y+6,degree+1)
                # Process k from range(abs(octave)).
                for k in range(abs(octave)):
                    # Dot.
                    dot(X,Y+24+k*4 if octave<0 else Y-16-k*4)
            else:
                # Text.
                text(X,Y+6,0)
            # Handle the case where no staff.
            if not staff:
                # Process each k.
                for k in range({'eighth':1,'16th':2,'32nd':3,'64th':4,'128th':5}.get(typ,0)):
                    # Line.
                    line(X-6,Y+9+3*k,X+6,Y+9+3*k)
                # Handle the case where d >= 2 and d.denominator == 1.
                if d>=2 and d.denominator==1:
                    # Process k from range(1, int(d)).
                    for k in range(1,int(d)):
                        # Use pos to compute dash.
                        dash=pos(i,t+k,end)
                        # Line.
                        line(dash-7,Y,dash+7,Y)
                else:
                    # Process k from range(dots).
                    for k in range(dots):
                        # Dot.
                        dot(X+10+k*4,Y+2)
            # Handle the case where 'stop' in ties.
            if 'stop' in ties:
                I,px,py=previous
                # Handle the case where row(I) == row(i).
                if row(I)==row(i):
                    # Curve.
                    curve(px+5,py,X-5)
                else:
                    # Curve.
                    curve(px+5,py,bar(I)+size(I)-2)
                    # Curve.
                    curve(L+12,tie_y,X-5)
                previous=None
            # Handle the case where 'start' in ties.
            if 'start' in ties:
                previous=(i,X,tie_y)
            # Handle the case where no staff.
            if not staff: groups.append('</g>')
        # Handle the case where no staff.
        if not staff: groups.append('</g>')
    # Use join on '' to compute body.
    body=''.join(groups)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{height}" viewBox="0 0 {w} {height}">'
            f'<rect width="100%" height="100%" fill="#fffcf4"/><g font-family="Segoe UI, Microsoft YaHei UI, sans-serif">{body}</g></svg>').encode('utf8')

# Build.
def build(source,target=None,accompaniment=None,*,draft=False,language=None,make_readable=False):
    """Transform a single existing MusicXML melody. Never write source files.

    Original audio/MIDI playback does not follow this score-only operation.
    """
    # Use load to compute root.
    root=_load(source)
    # Look up 'part' on root for parts.
    parts=root.findall('part')
    # Reject this input when len(parts) != 1.
    if len(parts)!=1:
        raise ValueError('Select an independent melody part, not the full score')
    # Historical native exports used an undeclared MusicXML print-object on
    # their invisible tempo marker. Keep the marker and sound timing, omit
    # only that invalid attribute in the new derived file.
    for direction in parts[0].findall('.//direction'):
        # Handle the case where direction.find('sound[@tempo]') is not None.
        if direction.find('sound[@tempo]') is not None:
            # Process words from direction.findall('direction-type/words').
            for words in direction.findall('direction-type/words'):
                # Handle the case where words.text == '\u2060' and words.get('print-object') == 'no'.
                if words.text=='\u2060' and words.get('print-object')=='no':
                    del words.attrib['print-object']
    # Use timeline to compute timeline, n.
    timeline,n=_timeline(parts[0],True)
    # Use next to compute src.
    src=next((k for k,v in FIFTHS.items() if n==v),None)
    # Handle a missing src.
    if src is None:
        raise ValueError('The selected score has no supported key signature')
    # Choose k based on target in (None, '').
    k=src if target in (None,'') else target
    # Reject this input when k not in FIFTHS.
    if k not in FIFTHS:
        raise ValueError('Unsupported target key')
    # Subtract to find shift.
    shift=(_pc(_tonic(k))-_pc(_tonic(src))+6)%12-6
    suggestions=0
    # Use suggest to compute suggestions.
    suggestions=_suggest(timeline,source,accompaniment)
    # Handle the case where k != src.
    if k!=src:
        # Process ns from parts[0].findall('.//key/fifths').
        for ns in parts[0].findall('.//key/fifths'):
            # Normalize text to text.
            ns.text=str(FIFTHS[k])
        # Numeric notation maps against the signature; standard staff needs
        # its per-bar accidental carry rebuilt at the new pitches.
        for m,_,_,_,notes,hs in timeline:
            active={}
            # Process j, t, d, p, typ, dots, ties, x from enumerate(notes).
            for j,(t,d,p,typ,dots,ties,x) in enumerate(notes):
                # Handle the case where p.
                if p:
                    # Use move to compute new.
                    new=_move(p,src,k,shift)
                    # Set pitch.
                    _set_pitch(x.find('pitch'),new)
                    # Look up 'accidental' on x for acc.
                    acc=x.find('accidental')
                    # Use the available acc.
                    if acc is not None:
                        # Remove on x.
                        x.remove(acc)
                    note_identity=(new[0],new[2])
                    # Look up note_identity on active for prev.
                    prev=active.get(note_identity,_signature(k)[new[0]])
                    # Handle the case where prev != new[1] and 'stop' not in ties.
                    if prev!=new[1] and 'stop' not in ties:
                        # Use element on et to compute acc.
                        acc=ET.Element('accidental')
                        acc.text={-2:'flat-flat',-1:'flat',0:'natural',1:'sharp',2:'double-sharp'}[new[1]]
                        # Use next to compute insert.
                        insert=next((i for i,child in enumerate(x) if child.tag in ('stem','staff','beam','notations','lyric')),len(x))
                        # Insert on x.
                        x.insert(insert,acc)
                    # Handle the case where 'stop' not in ties.
                    if 'stop' not in ties:
                        # Read active[note_identity] from new[1].
                        active[note_identity]=new[1]
                    notes[j]=(t,d,new,typ,dots,ties,x)
            # Process j, t, r, q, b, h from enumerate(hs).
            for j,(t,r,q,b,h) in enumerate(hs):
                # Handle a missing r.
                if r is None:
                    continue
                # Use move to compute r.
                R=_move(r,src,k,shift)
                # Choose b based on b.
                B=_move(b,src,k,shift) if b else None
                # Set pitch.
                _set_pitch(h.find('root'),R,('root-step','root-alter',None))
                # Handle the case where B.
                if B:
                    # Set pitch.
                    _set_pitch(h.find('bass'),B,('bass-step','bass-alter',None))
                hs[j]=(t,R,q,B,h)
    # Combine the values for anchor.
    anchor=_midi(_tonic(src))+shift
    readable_svg=b''
    smoothed=0
    # Handle the case where make_readable.
    if make_readable:
        # Use absorb rests on readability to compute quiet, smoothed.
        quiet,smoothed=readability.absorb_rests(timeline,TYPES)
        # Handle the case where smoothed.
        if smoothed:
            # Use svg to compute readable svg.
            readable_svg=_svg(quiet,k,shift,suggestions,anchor,draft=draft,language=language,smoothed=smoothed)
    return Result(svg=_svg(timeline,k,shift,suggestions,anchor,draft=draft,language=language),
                  musicxml=ET.tostring(root,encoding='utf-8',xml_declaration=True),
                  offset=shift,key=k,suggestions=suggestions,staff_svg=_svg(timeline,k,shift,suggestions,anchor,staff=True,draft=draft,language=language),
                  readable_svg=readable_svg,smoothed_gaps=smoothed)
