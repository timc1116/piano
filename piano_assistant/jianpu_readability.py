"""Readable numbered-notation page layout and reversible display-only gaps."""
from collections import namedtuple
from fractions import Fraction

from . import meter_choices


CELL=34
PAGE=1000
START=106
OUTER_PAD=26
ROW_HEIGHT=126
TOP=153
Placed=namedtuple('Placed','row left width positions')


def place(timeline):
    """Give every printed/virtual symbol one full cell and wrap at a barline."""
    bars=[]
    page=PAGE
    for _,_,_,_,notes,harmonies in timeline:
        positions={n[0] for n in notes}
        positions.update(h[0] for h in harmonies)
        positions.update(t+i for t,d,*_ in notes if d>=2 and d.denominator==1 for i in range(1,int(d)))
        # Add a virtual opening cell if the first chord or note is delayed.
        positions.add(Fraction(0))
        positions=sorted(positions)
        measure_width=max(142,OUTER_PAD*2+CELL*max(0,len(positions)-1))
        page=max(page,START+measure_width+22)
        bars.append((measure_width,positions))
    plan=[]
    left,row,count=START,0,0
    for width,positions in bars:
        if count and (left+width>page-22 or count>=4):
            row+=1
            left,count=START,0
        plan.append(Placed(row,left,width,{t:left+OUTER_PAD+i*CELL for i,t in enumerate(positions)}))
        left+=width
        count+=1
    return page, (TOP+row*ROW_HEIGHT+72), plan


def bar_tempo_points(measure,div,last_qpm):
    position=Fraction(0)
    events=[]
    for element in measure:
        if element.tag in ('forward','backup'):
            delta=Fraction(int(element.findtext('duration')),div)
            position+=delta if element.tag=='forward' else -delta
        elif element.tag=='note' and element.find('chord') is None:
            position+=Fraction(int(element.findtext('duration')),div)
        elif element.tag=='direction' and element.find('sound[@tempo]') is not None:
            sound=element.find('sound')
            qpm=float(sound.get('tempo'))
            if qpm>0:
                events.append((position+Fraction(int(element.findtext('offset','0')),div),qpm))
    points=[(Fraction(-1),last_qpm)] + sorted(events,key=lambda p:p[0])
    return points,points[-1][1]


def _boundaries(measure,n,d,end,previous):
    try:
        choices=meter_choices.grouping_choices(n,d)
        label={'+'.join(map(str,g)):g for g in choices}
        group=next((label[z.text] for z in measure.findall('direction/direction-type/words') if z.text in label), previous if previous in choices else choices[0])
    except ValueError:
        return (),None
    durations=[Fraction(k*4,d) for k in group]
    left=Fraction(0)
    if measure.get('number')=='0':
        left=end-sum(durations)
    out=[]
    for k in durations:
        left+=k
        if 0<left<end:
            out.append(left)
    return tuple(out),group


def simplify(timeline,types):
    """Short in-phrase gaps only; never change source XML or an attack."""
    lengths={value*(1+Fraction(1,2)*min(1,dots)+Fraction(1,4)*max(0,dots-1)):(name,dots)
             for name,value in types.items() for dots in (0,1,2)}
    from .jianpu_score import _midi
    result=[]
    new_count=0
    qpm=None  # No sound tempo means insufficient evidence for a short gap.
    grouping=None
    previous_meter=None
    for original in timeline:
        measure,div,(n,d),end,notes,harmonies=original
        tempo_points,qpm=bar_tempo_points(measure,div,qpm)
        bounds,grouping=_boundaries(measure,n,d,end,grouping if previous_meter==(n,d) else None)
        previous_meter=n,d
        block=set(bounds)|{h[0] for h in harmonies}
        block.update(t for ((_,before),(t,after)) in zip(tempo_points,tempo_points[1:]) if t>=0 and before!=after)
        changes=[]
        for i in range(1,len(notes)-2):
            left,gap,right,after=notes[i-1:i+3]
            a,dur,p,_,_,ties,_=left
            at,silence,*_=gap
            if (not p or ties or gap[2] is not None or not right[2] or not after[2] or _midi(right[2])==_midi(p)
                    or right[5] or not 0<silence<=Fraction(1,4) or a+dur!=at
                    or right[0]!=at+silence or any(a<t<=right[0] for t in block)):
                continue
            tempo=next(bpm for t,bpm in reversed(tempo_points) if t<=at)
            if not tempo or float(silence)*60/tempo>.075:
                continue
            value=lengths.get(dur+silence)
            if not value:
                continue
            name,dots=value
            changes.append((i,(a,dur+silence,p,name,dots,ties,left[-1])))
        if changes:
            indices=dict(changes)
            notes=[indices.get(i+1,e) for i,e in enumerate(notes) if i not in indices]
            new_count+=len(changes)
        result.append((*original[:4],notes,harmonies))
    return result,new_count
def absorb_rests(timeline, types):
    """Extend only the display melody through rests after its first note.

    Preserve each existing attack and original tie. New tied segments carry
    a held note through full bars or lengths without a single written value.
    """
    spellings = {base * (2 - Fraction(1, 2 ** dots)): (name, dots)
                 for name, base in types.items() for dots in (2, 1, 0)}
    largest_first = sorted(spellings, reverse=True)
    bars = []
    active = None
    count = 0
    for bar in timeline:
        groups = []
        bars.append(groups)
        for event in bar[4]:
            t, d, pitch, kind, dots, ties, node = event
            if pitch is not None or active is None:
                group = [t, d, pitch, kind, dots, set(ties), node, False]
                groups.append(group)
                if pitch is not None:
                    active = group
                continue
            count += 1
            if groups and groups[-1] is active:
                if active[0] + active[1] != t:
                    raise ValueError('Noncontiguous numbered-notation rest')
                active[1] += d
                active[7] = True
            else:
                active[5].add('start')
                active = [t, d, active[2], kind, 0, {'stop'}, active[6], True]
                groups.append(active)
    edited = []
    for bar, groups in zip(timeline, bars):
        rendered = []
        for t,d,p,kind,dots,ties,node,modified in groups:
            if not modified:
                rendered.append((t,d,p,kind,dots,ties,node))
                continue
            remaining=d
            while remaining:
                step=next(k for k in largest_first if k<=remaining)
                typ,ndots=spellings[step]
                flags=set()
                if remaining!=d or 'stop' in ties: flags.add('stop')
                if remaining!=step or 'start' in ties: flags.add('start')
                rendered.append((t,step,p,typ,ndots,flags,node))
                t+=step
                remaining-=step
        edited.append((*bar[:4],rendered,bar[5]))
    return edited,count
