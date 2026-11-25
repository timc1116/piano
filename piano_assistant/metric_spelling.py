"""Notation-only metric spelling over an exact integer tick interval."""
from bisect import bisect_right
from functools import lru_cache
from itertools import accumulate
import xml.etree.ElementTree as ET

from .musicxml_io import DIVISIONS,_NOTE_TYPES,_notation_value
from .local_score import lengths

STEP=15
VALUES=tuple(sorted({int(v) for q,_ in _NOTE_TYPES for v in
                    (q*DIVISIONS*(2-1/2**dots) for dots in range(4))
                    if v%STEP==0 and 0<v<=6*DIVISIONS},reverse=True))
NOTATION={v:_notation_value(v,'rhythm') for v in VALUES}
DEPTH={'eighth':1,'16th':2,'32nd':3,'64th':4,'128th':5,'256th':6}


def boundaries(layout, grouping=None):
    n,d=(layout['meter'][k] for k in ('numerator','denominator'))
    bar=layout['start_tick']; span=layout['duration']
    tick=DIVISIONS*4//d
    groups=grouping if (n,d)==(6,4) else None
    if d==8 and n%3==0:
        groups=(3,)*(n//3)
    if not groups:
        return (),tuple(range(bar+tick,bar+span,tick))
    origin=bar+span-n*tick if layout['implicit'] else bar
    cuts=tuple(x for x in (origin+i*tick for i in accumulate(groups)) if bar<x<bar+span)
    return cuts,cuts


@lru_cache(maxsize=8192)
def _spell_sustain(phase,duration,edges,starts_strong):
    """Find the least fragmented spelling without hiding offbeat syncopation."""
    steps=duration//STEP
    best=[None]*(steps+1)
    best[steps]=(0,0,0,())
    # A real weak entrance must reveal the first group it crosses. Once it
    # reaches that group it is held, so later groups need not all get heads.
    # Show conventional eighth/quarter syncopation with substantial
    # sound on both sides. An exact finer attack keeps its offset but does
    # not create a mandatory tiny tied head merely to expose a grouping.
    required=(edges[0] if edges and not starts_strong and
              phase%(DIVISIONS//2)==0 and
              edges[0]>=DIVISIONS//2 and duration-edges[0]>=DIVISIONS//2
              else None)
    anchor={0,*edges} if starts_strong else set(edges)
    for i in range(steps-1,-1,-1):
        at=i*STEP
        for value in VALUES:
            j=i+value//STEP
            if j>steps or best[j] is None:
                continue
            end=at+value
            if required is not None and at<required<end:
                continue
            dots=NOTATION[value][1]
            crossed=bisect_right(edges,end-1)-bisect_right(edges,at)
            if crossed and at in anchor and (value<DIVISIONS or dots>1):
                continue
            if crossed and at not in anchor and (required is not None or dots>1):
                continue
            tail=best[j]
            cost=(tail[0]+1,tail[1]+max(0,dots-1),
                  tail[2]+(0 if j==steps else (phase+end)%DIVISIONS),
                  (value,*tail[3]))
            if best[i] is None or cost[:3]<best[i][:3]:
                best[i]=cost
    return best[0][3] if best[0] else ()


@lru_cache(maxsize=8192)
def _spell(start,duration,rest):
    steps=duration//STEP
    best=[None]*(steps+1);best[steps]=(0,0,0,())
    for i in range(steps-1,-1,-1):
        here=start+i*STEP
        chosen=None
        for value in VALUES:
            j=i+value//STEP
            if j>steps or best[j] is None: continue
            _,dots=NOTATION[value]
            base=int(value/(2-1/2**dots))
            # Rest notation must not hide an off-beat entry with a long whole value.
            if rest and base>=2*DIVISIONS and here%DIVISIONS:
                continue
            outer=best[j]
            cost=(outer[0]+1,outer[1]+int(dots),
                  outer[2]+(0 if j==steps else here%STEP+(here+value)%DIVISIONS),
                  (value,*outer[3]))
            if chosen is None or cost[:3]<chosen[:3]:chosen=cost
        best[i]=chosen
    return best[0][3] if best[0] else tuple(lengths(duration))


def spell(start,end,layout,grouping=None,*,rest=False):
    if end<=start:return ()
    cuts,_=boundaries(layout,grouping)
    if not rest and cuts and (end-start)%STEP==0:
        edges=tuple(v-start for v in cuts if start<v<end)
        strong=start==layout['start_tick'] or start in cuts
        planned=_spell_sustain((start-layout['start_tick'])%DIVISIONS,end-start,edges,strong)
        if planned:
            return planned
    result=[]
    for cut in (*[t for t in cuts if start<t<end],end):
        if (cut-start)%STEP:
            result.extend(lengths(cut-start))
        else:
            result.extend(_spell((start-layout['start_tick'])%DIVISIONS,cut-start,rest))
        start=cut
    return tuple(result)


def add_beams(tree,layouts,grouping=None):
    """Add independent beams to each voice/staff within a notated group."""
    for m,layout in zip(tree.findall('part/measure'),layouts):
        _,cuts=boundaries(layout,grouping)
        start=layout['start_tick']
        cursor=start
        groups={}
        for node in m:
            if node.tag not in ('note','backup','forward'): continue
            d=int(node.findtext('duration','0'))
            if node.tag=='backup': cursor-=d; continue
            if node.find('chord') is not None: continue
            at=cursor;cursor+=d
            if node.tag!='note': continue
            key=(node.findtext('staff'),node.findtext('voice'))
            groups.setdefault(key,[]).append((node,at,d))
        for lane in groups.values():
            run=[]
            def flush():
                if len(run)<2:return
                for i,(note,depth) in enumerate(run):
                    idx=next((j for j,value in enumerate(note)
                              if value.tag in ('notations','lyric','play','listen')),len(note))
                    for k in range(1,depth+1):
                        prev=i>0 and run[i-1][1]>=k
                        nxt=i+1<len(run) and run[i+1][1]>=k
                        value=('continue' if prev and nxt else 'end' if prev else 'begin' if nxt
                               else 'forward hook' if i==0 else 'backward hook')
                        beam=ET.Element('beam',number=str(k));beam.text=value
                        note.insert(idx+k-1,beam)
            last=None
            for node,at,d in lane:
                depth=DEPTH.get(node.findtext('type'),0) if node.find('pitch') is not None else 0
                cell=bisect_right(cuts,at)
                if not depth or (at,cell)!=last:
                    flush();run=[]
                if depth:
                    run.append((node,depth));last=(at+d,cell)
                else:last=None
            flush()
