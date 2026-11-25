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
PC = dict(zip(LETTERS, (0,2,4,5,7,9,11)))
SHARP = 'FCGDAEB'
FLAT = 'BEADGCF'
TYPES = {k: Fraction(n, d) for k,n,d in (
    ('whole',4,1),('half',2,1),('quarter',1,1),('eighth',1,2),
    ('16th',1,4),('32nd',1,8),('64th',1,16),('128th',1,32))}
KINDS = {'major':'','minor':'m','diminished':'dim','dominant':'7',
         'major-seventh':'maj7','minor-seventh':'m7','diminished-seventh':'dim7',
         'half-diminished':'m7♭5','augmented':'+','suspended-second':'sus2',
         'suspended-fourth':'sus4','major-sixth':'6','minor-sixth':'m6',
         'power':'5','other':''}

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

class InvalidScore(ValueError):
    """Malformed source rather than a well-formed unsupported score."""

def _load(source):
    data = source if isinstance(source, bytes) else Path(source).read_bytes()
    if len(data)>16_000_000:
        raise ValueError('Score file is too large')
    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        raise InvalidScore('Invalid MusicXML') from exc
    if root.tag != 'score-partwise':
        raise ValueError('Select a MusicXML melody part')
    if any(not t.findtext('beats') or not t.findtext('beat-type') for t in root.findall('.//attributes/time')):
        raise InvalidScore('Missing time signature fields')
    return root

def _supported_notation(node):
    if node.tag == 'tied':
        return True
    if node.tag != 'other-notation' or node.attrib != {'type':'single'} or len(node) or len(node.text or '')>4096:
        return False
    try:
        m=json.loads(node.text or '')
    except ValueError:
        return False
    return (isinstance(m,dict) and set(m)=={'contract','note_id','role','velocity','voice_id'}
            and m['contract']=='musicxml-n1-b-1' and isinstance(m['note_id'],str) and bool(m['note_id'])
            and isinstance(m['role'],str) and type(m['velocity']) is int and 0<=m['velocity']<=127
            and type(m['voice_id']) is int and m['voice_id']>0)

def _pitch(node):
    step = node.findtext('step')
    alteration = int(node.findtext('alter', '0'))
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

def _move(p, source, target, shift):
    step = LETTERS[(LETTERS.index(p[0])+LETTERS.index(target[0])-LETTERS.index(source[0]))%7]
    m = _midi(p)+shift
    alt = (m-PC[step]+6)%12-6
    if abs(alt)>2 or not 0<=m<=127:
        raise ValueError('Transposition exceeds supported pitch spelling or range')
    return step, alt, ((m-PC[step]-alt)//12)-1

def _set_pitch(node,p,tags=('step','alter','octave')):
    step,alt,octv=tags
    node.find(step).text=p[0]
    a=node.find(alt)
    if not p[1]:
        if a is not None:
            node.remove(a)
    else:
        if a is None:
            a=ET.Element(alt)
            node.insert(list(node).index(node.find(step))+1,a)
        a.text=str(p[1])
    if octv:
        node.find(octv).text=str(p[2])

def _harmony(h):
    kind=h.find('kind')
    if (kind is None or kind.text not in KINDS or set(x.tag for x in h)-
            {'root','kind','bass','inversion','offset','staff','degree'}):
        raise ValueError('Unsupported chord notation')
    root=h.find('root')
    if root is None:
        raise ValueError('Chord lacks explicit root')
    def h_pitch(node,prefix):
        p=(node.findtext(prefix+'-step'),int(node.findtext(prefix+'-alter','0')),4)
        if p[0] not in LETTERS or abs(p[1])>2:
            raise ValueError('Unsupported chord spelling')
        return p
    bass=h.find('bass')
    text=kind.get('text') or KINDS[kind.text]
    # Preserve text labels, but do not silently discard an added interval.
    for degree in h.findall('degree'):
        if [degree.findtext(k) for k in ('degree-value','degree-alter','degree-type')]==['6','0','add'] and kind.text=='diminished':
            text='dim(add6)'
        else:
            raise ValueError('Unsupported chord interval')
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
    for mi,m in enumerate(part.findall('measure')):
        pos=Fraction()
        chord_at=pos
        events=[]
        harmonies=[]
        for x in m:
            tag=x.tag
            if tag=='attributes':
                n=int(x.findtext('divisions',str(div)))
                if n<=0:
                    raise ValueError('Missing score divisions')
                div=n
                n=x.findtext('key/fifths')
                if n is not None:
                    n=int(n)
                    if fifths is not None and n!=fifths:
                        raise ValueError('Key changes are not supported in numbered notation yet')
                    fifths=n
                if melody and (int(x.findtext('staves','1'))!=1 or x.find('transpose') is not None
                               or x.find('key/key-step') is not None or
                               any((c.findtext('sign'),c.findtext('line'))!=('G','2')
                                   or c.find('clef-octave-change') is not None for c in x.findall('clef'))):
                    raise ValueError('Select a single concert-pitch melody')
                t=x.find('time')
                if t is not None:
                    meter=(int(t.findtext('beats')),int(t.findtext('beat-type')))
                    if meter[0]<=0 or meter[1] not in (2,4,8,16):
                        raise ValueError('Unsupported time signature')
            elif tag in ('backup','forward'):
                if not div:
                    raise ValueError('Missing score divisions')
                d=Fraction(int(x.findtext('duration')),div)
                pos+=d if tag=='forward' else -d
                if pos<0:
                    raise ValueError('Invalid score timing')
            elif tag=='note':
                if not div:
                    raise ValueError('Missing score divisions')
                d=Fraction(int(x.findtext('duration','0')),div)
                if d<=0:
                    raise ValueError('Grace or nonpositive duration is unsupported')
                rest=x.find('rest') is not None
                p=None if rest else _pitch(x.find('pitch') if x.find('pitch') is not None else ET.Element('pitch'))
                is_chord=x.find('chord') is not None
                start=chord_at if is_chord else pos
                if melody:
                    v=x.findtext('voice','1')
                    voice=v if voice is None else voice
                    if is_chord or v!=voice or x.findtext('staff','1')!='1':
                        raise ValueError('Numbered notation requires a monophonic melody')
                    if (set(y.tag for y in x)-{'duration','pitch','rest','tie','voice','type','dot','staff','beam','stem','accidental','notations','instrument','lyric'} or
                            x.find('lyric') is not None or
                            any(not _supported_notation(y) for y in x.findall('notations/*'))):
                        raise ValueError('Unsupported melody notation')
                    typ=x.findtext('type')
                    dots=len(x.findall('dot'))
                    if typ not in TYPES or dots>2 or d!=TYPES[typ]*(2-Fraction(1,2**dots)):
                        raise ValueError('Unsupported written duration')
                    ties={y.get('type') for y in x.findall('tie')} | {y.get('type') for y in x.findall('notations/tied')}
                    if not ties<={'start','stop'} or (rest and ties):
                        raise ValueError('Unsupported tie')
                    if ('stop' in ties)!=(pending is not None) or (pending is not None and p!=pending):
                        raise ValueError('Invalid tie chain')
                    pending=p if 'start' in ties else None
                else:
                    typ=None;dots=0;ties=set()
                events.append((start,d,p,typ,dots,ties,x))
                if not is_chord:
                    chord_at=pos
                    pos+=d
            elif tag=='harmony' and melody:
                if not div:
                    raise ValueError('Missing score divisions')
                harmonies.append((pos+Fraction(int(x.findtext('offset','0')),div), *_harmony(x),x))
            elif melody and tag not in ('print','direction','barline'):
                raise ValueError('Unsupported MusicXML element '+tag)
            elif melody and tag=='direction':
                metric_names={'+'.join(map(str,groups)) for groups in ASYMMETRIC.get(meter[0],())} if meter and meter[1]==8 else set()
                status_words=x.find('direction-type/words')
                status=(status_words.text if status_words is not None and x.get('id','').startswith('piano-harmony-status-')
                        and status_words.text in ('?','N.C.') else None)
                if any(y.tag not in ('metronome','words') or
                       (y.tag=='words' and y.get('print-object')!='no'
                        and not (y.text=='\u2060' and x.find('sound[@tempo]') is not None)
                        and y.text not in metric_names and not (status and y is status_words))
                       for y in x.findall('direction-type/*')):
                    raise ValueError('Unsupported visible direction')
                if status:
                    harmonies.append((pos+Fraction(int(x.findtext('offset','0')),div),None,status,None,x))
            elif melody and tag=='barline':
                if any(y.tag not in ('repeat','bar-style') for y in x):
                    raise ValueError('Unsupported barline ending')
        if not meter or not div or not events:
            raise ValueError('No timed notes in the selected part')
        end=max(e[0]+e[1] for e in events)
        if melody:
            expected=Fraction()
            for event in events:
                if event[0]!=expected:
                    raise ValueError('Overlapping notes or missing rests in selected melody')
                expected+=event[1]
            if end>Fraction(meter[0]*4,meter[1]) or not all(0<=x[0]<end for x in harmonies):
                raise ValueError('Invalid duration or harmony position')
        out.append((m,div,meter,end,events,harmonies))
    if pending is not None:
        raise ValueError('Unclosed tie')
    if not out:
        raise ValueError('No measures in the selected part')
    return out,fifths

def _suggest(timeline,source,accompaniment):
    from .jianpu_harmony import analyze,BarEvidence
    def file_arg(value):
        return BytesIO(value) if isinstance(value,bytes) else value
    suggestions=analyze(file_arg(source),file_arg(accompaniment))
    if not suggestions:
        suggestions=[BarEvidence(i,Fraction(0),'uncertain') for i in range(len(timeline))]
    authored={i for i,(_,_,_,_,_,chords) in enumerate(timeline) if chords}
    indices={}
    count=0
    for row in suggestions:
        m,div,_,_,_,chords=timeline[row.measure_index]
        if row.measure_index in authored:
            continue
        if row.chord:
            try:
                h=row.chord.as_musicxml(div)
            except ValueError:
                continue
            h.set('color','#35674F')
            chords.append((row.offset,*_harmony(h),h))
            count+=1
        else:
            label='N.C.' if row.state=='no-accompaniment' else '?'
            h=ET.Element('direction',placement='above',id=f'piano-harmony-status-{row.measure_index+1}')
            words=ET.SubElement(ET.SubElement(h,'direction-type'),'words',color='#66756D')
            words.text=label
            if row.offset:
                offset=row.offset*div
                if offset.denominator!=1:
                    continue
                ET.SubElement(h,'offset').text=str(offset.numerator)
            chords.append((row.offset,None,label,None,h))
        before=indices.get(row.measure_index,0)
        while before<len(m) and m[before].tag in ('print','attributes'):
            before+=1
        m.insert(before,h)
        indices[row.measure_index]=before+1
    return count

def _svg(timeline,key,shift,suggestions,anchor,staff=False,draft=False,language=None,smoothed=0):
    w=1000
    if staff:
        height=95+((len(timeline)+3)//4)*120
        row=lambda i:i//4
        y=lambda i:128+row(i)*120
        bar=lambda i:116+i%4*217
        size=lambda i:217
    else:
        w,height,plan=readability.place(timeline)
        row=lambda i:plan[i].row
        label_lanes={}
        widths={}
        def chord_label(r,q,b):
            return (_spell(r)+q+('/'+_spell(b) if b else '')) if r else q
        for i,(*_,harmonies) in enumerate(timeline):
            lanes=widths.setdefault(row(i),[])
            for t,r,q,b,_ in sorted(harmonies,key=lambda h:h[0]):
                X=plan[i].positions[t]
                half=5.8*len(chord_label(r,q,b))
                lane=next((l for l,right in enumerate(lanes) if X-half>=right),len(lanes))
                if lane==len(lanes): lanes.append(0)
                lanes[lane]=X+half+4
                label_lanes.setdefault((i,t),[]).append(lane)
        extra=0
        baselines={}
        for system in sorted(widths):
            extra+=20*max(0,len(widths[system])-2)
            baselines[system]=readability.TOP+system*readability.ROW_HEIGHT+extra
        height+=extra
        y=lambda i:baselines[row(i)]
        bar=lambda i:plan[i].left
        size=lambda i:plan[i].width
    groups=[]
    def text(x,y,s,size=21,fill='#23352B',font=None):
        attrs=f' font-family="{font}"' if font else ''
        groups.append(f'<text x="{x:.2f}" y="{y:.2f}" font-size="{size}" text-anchor="middle" fill="{fill}"{attrs}>{escape(str(s))}</text>')
    def line(x,y,X,Y,width=1.15):
        groups.append(f'<path d="M{x:.2f} {y:.2f} L{X:.2f} {Y:.2f}" fill="none" stroke="#23352B" stroke-width="{width}"/>')
    def dot(x,y):
        groups.append(f'<circle cx="{x:.2f}" cy="{y:.2f}" r="1.6" fill="#23352B"/>')
    def curve(x,Y,X):
        groups.append(f'<path d="M{x:.2f} {Y:.2f} Q{(x+X)/2:.2f} {Y-13:.2f} {X:.2f} {Y:.2f}" fill="none" stroke="#23352B" stroke-width="1.15"/>')
    def pos(i,t,end):
        return bar(i)+22+float(t/end)*192 if staff else plan[i].positions[t]
    captions = {
        'en': ('Melody draft', 'Suggested harmony', 'st'),
        'zh_CN': ('主旋律草稿', '和弦建议', '半音'),
        'zh_TW': ('主旋律草稿', '和弦建議', '半音'),
    }
    draft_label, harmony_label, units = captions.get(
        language, ('Melody draft / 主旋律草稿', 'Suggested harmony / 和弦建议', 'st')
    )
    text(w/2,34,f'1 = {_spell(_tonic(key))} · {shift:+d} {units}',29)
    caption='  ·  '.join(label for show,label in ((draft,draft_label),(suggestions,harmony_label)) if show)
    show_status=any(not r for *_,harmonies in timeline for _,r,_,_,_ in harmonies)
    legends={'en':'? Unclear • N.C. No accompaniment',
             'zh_CN':'? 和弦待确认 · N.C. 无伴奏',
             'zh_TW':'? 和弦待確認 · N.C. 無伴奏'}
    if show_status:
        caption='  ·  '.join(t for t in (caption,legends.get(language,legends['zh_CN'])) if t)
    if smoothed:
        labels={'en':'Simplified numbered notation', 'zh_TW':'易讀簡譜・休止併入前音', 'zh_CN':'易读简谱・休止并入前音'}
        caption='  ·  '.join((labels.get(language,labels['zh_CN']),caption)) if caption else labels.get(language,labels['zh_CN'])
    if caption:
        text(w/2,59,caption,15,'#35674F')
    sig=_signature(key)
    previous=None
    for i,(m,div,meter,end,notes,harmonies) in enumerate(timeline):
        L=bar(i); Y=y(i)
        leading=i==0 or row(i-1)!=row(i)
        closing=i+1==len(timeline) or row(i+1)!=row(i)
        if not staff:
            groups.append(f'<g data-y="{Y}" data-measure="{escape(m.get("number",str(i+1)))}" data-row="{row(i)}" data-left="{L}" data-width="{size(i)}">')
        meter_groups={'+'.join(map(str,g)) for g in ASYMMETRIC.get(meter[0],())} if meter[1]==8 else set()
        if i==0:
            group=next((z.text for z in m.findall('direction/direction-type/words') if z.text in meter_groups),None)
            if group:
                text(w/2,80,f'{meter[0]}/{meter[1]} · {group}',15,'#35674F')
        if staff:
            if i%4==0:
                glyph='♯' if FIFTHS[key]>=0 else '♭'
                slots=([-13,.5,-17.5,-4,9.5,-8,5.5] if FIFTHS[key]>=0 else [5,-8,9.5,-4,14,.5,18.5])
                for yy in range(-18,19,9):
                    line(L-103,Y+yy,L,Y+yy,.9)
                text(L-92,Y+17,'𝄞',42,font='Segoe UI Symbol')
                for j,dy in enumerate(slots[:abs(FIFTHS[key])]):
                    text(L-76+j*8,Y+dy,glyph,12,font='Segoe UI Symbol')
            for yy in range(-18,19,9):
                line(L,Y+yy,L+217,Y+yy,.9)
        line(L,Y-20,L,Y+20)
        if closing:
            line(L+size(i),Y-20,L+size(i),Y+20)
        text(L+10,Y-(25 if staff else max(77,37+20*len(widths[row(i)]))),m.get('number',str(i+1)),12,'#526B5B')
        if leading or meter!=timeline[i-1][2]:
            text(L-20,Y-4,meter[0],16);line(L-28,Y,L-12,Y);text(L-20,Y+16,meter[1],16)
        for mark in m.findall('barline/repeat'):
            direction=mark.get('direction')
            if direction not in ('forward','backward') or mark.get('times') not in (None,'2'):
                raise ValueError('Unsupported repeat')
            x=L+5 if direction=='forward' else L+size(i)+1
            line(x,Y-20,x,Y+20);dot(x+(5 if direction=='forward' else -5),Y-5);dot(x+(5 if direction=='forward' else -5),Y+5)
        for t,r,q,b,_ in sorted(harmonies,key=lambda h:h[0]):
            label=(_spell(r)+q+('/'+_spell(b) if b else '')) if r else q
            X=pos(i,t,end)
            lane=0 if staff else label_lanes[(i,t)].pop(0)
            if not staff:
                groups.append(f'<g data-chord-t="{t}" data-x="{X}" data-chord-lane="{lane}">')
            text(X,Y-40-lane*20,label,18 if r else 15,'#35674F' if r else '#66756D')
            if not staff: groups.append('</g>')
        for t,d,p,typ,dots,ties,node in notes:
            X=pos(i,t,end)
            if not staff:
                groups.append(f'<g data-note-t="{t}" data-duration="{d}" data-x="{X}" data-pitch="{_midi(p) if p else "rest"}">')
            tie_y=Y-25
            if staff and p:
                octave,letter=p[2],LETTERS.index(p[0])
                z=Y+18-4.5*((octave-4)*7+letter-2)
                acc=node.findtext('accidental')
                if acc:
                    text(X-13,z+4,{'flat-flat':'♭♭','flat':'♭','natural':'♮','sharp':'♯','double-sharp':'𝄪'}.get(acc,acc),12,font='Segoe UI Symbol')
                for ld in range(1,8):
                    if z>=Y+18+ld*9:
                        line(X-8,Y+18+ld*9,X+8,Y+18+ld*9)
                    if z<=Y-18-ld*9:
                        line(X-8,Y-18-ld*9,X+8,Y-18-ld*9)
                fill='none' if typ in ('half','whole') else '#23352B'
                groups.append(f'<ellipse cx="{X:.2f}" cy="{z:.2f}" rx="5.3" ry="3.35" transform="rotate(-15 {X:.2f} {z:.2f})" fill="{fill}" stroke="#23352B" stroke-width="1.15"/>')
                s=1 if z<=Y else -1
                stem=X-4.8*s
                stem_end=z+s*26
                if typ!='whole':
                    line(stem,z,stem,stem_end)
                for f in range({'eighth':1,'16th':2,'32nd':3,'64th':4,'128th':5}.get(typ,0)):
                    yy=stem_end-f*s*5.5
                    groups.append(f'<path d="M{stem:.2f} {yy:.2f} q 2 {-s*5} 7 {-s*9} t 1 {-s*8} q 1 {s*7} -5 {s*10} Z" fill="#23352B"/>')
                for k in range(dots):
                    dot(X+9+k*4,z-1)
                tie_y=z-7
            elif staff:
                name={'16th':'SIXTEENTH','32nd':'THIRTY-SECOND','64th':'SIXTY-FOURTH',
                      '128th':'ONE HUNDRED TWENTY-EIGHTH'}.get(typ,typ.upper())
                text(X,Y+9,unicodedata.lookup('MUSICAL SYMBOL '+name+' REST'),29,font='Segoe UI Symbol')
                for k in range(dots):
                    dot(X+10+k*4,Y)
            elif p:
                degree=(LETTERS.index(p[0])-LETTERS.index(key[0]))%7
                alter=p[1]-sig[p[0]]
                octave=(_midi(p)-anchor)//12
                if abs(octave)>4:
                    raise ValueError('Unsupported octave')
                if alter:
                    text(X-10,Y-1,('♯'*alter if alter>0 else '♭'*(-alter)),12)
                text(X,Y+6,degree+1)
                for k in range(abs(octave)):
                    dot(X,Y+24+k*4 if octave<0 else Y-16-k*4)
            else:
                text(X,Y+6,0)
            if not staff:
                for k in range({'eighth':1,'16th':2,'32nd':3,'64th':4,'128th':5}.get(typ,0)):
                    line(X-6,Y+9+3*k,X+6,Y+9+3*k)
                if d>=2 and d.denominator==1:
                    for k in range(1,int(d)):
                        dash=pos(i,t+k,end)
                        line(dash-7,Y,dash+7,Y)
                else:
                    for k in range(dots):
                        dot(X+10+k*4,Y+2)
            if 'stop' in ties:
                I,px,py=previous
                if row(I)==row(i):
                    curve(px+5,py,X-5)
                else:
                    curve(px+5,py,bar(I)+size(I)-2)
                    curve(L+12,tie_y,X-5)
                previous=None
            if 'start' in ties:
                previous=(i,X,tie_y)
            if not staff: groups.append('</g>')
        if not staff: groups.append('</g>')
    body=''.join(groups)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{height}" viewBox="0 0 {w} {height}">'
            f'<rect width="100%" height="100%" fill="#fffcf4"/><g font-family="Segoe UI, Microsoft YaHei UI, sans-serif">{body}</g></svg>').encode('utf8')

def build(source,target=None,accompaniment=None,*,draft=False,language=None,make_readable=False):
    """Transform a single existing MusicXML melody. Never write source files.

    Original audio/MIDI playback does not follow this score-only operation.
    """
    root=_load(source)
    parts=root.findall('part')
    if len(parts)!=1:
        raise ValueError('Select an independent melody part, not the full score')
    # Historical native exports used an undeclared MusicXML print-object on
    # their invisible tempo marker. Keep the marker and sound timing, omit
    # only that invalid attribute in the new derived file.
    for direction in parts[0].findall('.//direction'):
        if direction.find('sound[@tempo]') is not None:
            for words in direction.findall('direction-type/words'):
                if words.text=='\u2060' and words.get('print-object')=='no':
                    del words.attrib['print-object']
    timeline,n=_timeline(parts[0],True)
    src=next((k for k,v in FIFTHS.items() if n==v),None)
    if src is None:
        raise ValueError('The selected score has no supported key signature')
    k=src if target in (None,'') else target
    if k not in FIFTHS:
        raise ValueError('Unsupported target key')
    shift=(_pc(_tonic(k))-_pc(_tonic(src))+6)%12-6
    suggestions=0
    suggestions=_suggest(timeline,source,accompaniment)
    if k!=src:
        for ns in parts[0].findall('.//key/fifths'):
            ns.text=str(FIFTHS[k])
        # Numeric notation maps against the signature; standard staff needs
        # its per-bar accidental carry rebuilt at the new pitches.
        for m,_,_,_,notes,hs in timeline:
            active={}
            for j,(t,d,p,typ,dots,ties,x) in enumerate(notes):
                if p:
                    new=_move(p,src,k,shift)
                    _set_pitch(x.find('pitch'),new)
                    acc=x.find('accidental')
                    if acc is not None:
                        x.remove(acc)
                    note_identity=(new[0],new[2])
                    prev=active.get(note_identity,_signature(k)[new[0]])
                    if prev!=new[1] and 'stop' not in ties:
                        acc=ET.Element('accidental')
                        acc.text={-2:'flat-flat',-1:'flat',0:'natural',1:'sharp',2:'double-sharp'}[new[1]]
                        insert=next((i for i,child in enumerate(x) if child.tag in ('stem','staff','beam','notations','lyric')),len(x))
                        x.insert(insert,acc)
                    if 'stop' not in ties:
                        active[note_identity]=new[1]
                    notes[j]=(t,d,new,typ,dots,ties,x)
            for j,(t,r,q,b,h) in enumerate(hs):
                if r is None:
                    continue
                R=_move(r,src,k,shift)
                B=_move(b,src,k,shift) if b else None
                _set_pitch(h.find('root'),R,('root-step','root-alter',None))
                if B:
                    _set_pitch(h.find('bass'),B,('bass-step','bass-alter',None))
                hs[j]=(t,R,q,B,h)
    anchor=_midi(_tonic(src))+shift
    readable_svg=b''
    smoothed=0
    if make_readable:
        quiet,smoothed=readability.absorb_rests(timeline,TYPES)
        if smoothed:
            readable_svg=_svg(quiet,k,shift,suggestions,anchor,draft=draft,language=language,smoothed=smoothed)
    return Result(svg=_svg(timeline,k,shift,suggestions,anchor,draft=draft,language=language),
                  musicxml=ET.tostring(root,encoding='utf-8',xml_declaration=True),
                  offset=shift,key=k,suggestions=suggestions,staff_svg=_svg(timeline,k,shift,suggestions,anchor,staff=True,draft=draft,language=language),
                  readable_svg=readable_svg,smoothed_gaps=smoothed)
