"""Notation-only metric spelling over an exact integer tick interval."""
from bisect import bisect_right
from functools import lru_cache
from itertools import accumulate
import xml.etree.ElementTree as ET

from .musicxml_io import DIVISIONS,_NOTE_TYPES,_notation_value
from .local_score import lengths

STEP=15
# Snapshot values as a tuple.
VALUES=tuple(sorted({int(v) for q,_ in _NOTE_TYPES for v in
                    (q*DIVISIONS*(2-1/2**dots) for dots in range(4))
                    if v%STEP==0 and 0<v<=6*DIVISIONS},reverse=True))
# Index the selected entries as notation.
NOTATION={v:_notation_value(v,'rhythm') for v in VALUES}
DEPTH={'eighth':1,'16th':2,'32nd':3,'64th':4,'128th':5,'256th':6}


def boundaries(layout, grouping=None):
    n,d=(layout['meter'][k] for k in ('numerator','denominator'))
    bar=layout['start_tick']; span=layout['duration']
    # Divide into whole units for tick.
    tick=DIVISIONS*4//d
    # Choose groups based on (n, d) == (6, 4).
    groups=grouping if (n,d)==(6,4) else None
    # Handle the case where d == 8 and n % 3 == 0.
    if d==8 and n%3==0:
        # Scale the value for groups.
        groups=(3,)*(n//3)
    # Exit early when no groups.
    if not groups:
        return (),tuple(range(bar+tick,bar+span,tick))
    # Choose origin based on layout['implicit'].
    origin=bar+span-n*tick if layout['implicit'] else bar
    # Snapshot cuts as a tuple.
    cuts=tuple(x for x in (origin+i*tick for i in accumulate(groups)) if bar<x<bar+span)
    return cuts,cuts


@lru_cache(maxsize=8192)
def _spell_sustain(phase,duration,edges,starts_strong):
    """Find the least fragmented spelling without hiding offbeat syncopation."""
    # Work in discrete notation ticks, not floating-point seconds.
    steps=duration//STEP
    # Store the best spelling for each remaining suffix of the sustain.
    best=[None]*(steps+1)
    # The empty suffix needs no heads, dots or cuts.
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
    # Choose anchor based on starts_strong.
    anchor={0,*edges} if starts_strong else set(edges)
    # Solve backward so the best continuation is known when trying a note value.
    for i in range(steps-1,-1,-1):
        # Scale the value for at.
        at=i*STEP
        # Try each conventional duration as the head of the remaining sustain.
        for value in VALUES:
            # Combine the values for j.
            j=i+value//STEP
            # Skip this entry when j > steps or best[j] is None.
            if j>steps or best[j] is None:
                continue
            # Combine the values for end.
            end=at+value
            # Do not cover the required syncopation boundary with a single head.
            if required is not None and at<required<end:
                continue
            dots=NOTATION[value][1]
            # Count only boundaries strictly inside the proposed duration.
            crossed=bisect_right(edges,end-1)-bisect_right(edges,at)
            # Skip this entry when crossed and at in anchor and (value < DIVISIONS or dots > 1).
            if crossed and at in anchor and (value<DIVISIONS or dots>1):
                continue
            if crossed and at not in anchor and (required is not None or dots>1):
                continue
            # Combine the proposed head with the best spelling already found for its tail.
            tail=best[j]
            # Prefer fewer heads first, then fewer extra dots, then cleaner cut positions.
            cost=(tail[0]+1,tail[1]+max(0,dots-1),
                  tail[2]+(0 if j==steps else (phase+end)%DIVISIONS),
                  (value,*tail[3]))
            # Replace the suffix solution only when the new spelling improves the cost.
            if best[i] is None or cost[:3]<best[i][:3]:
                best[i]=cost
    return best[0][3] if best[0] else ()


@lru_cache(maxsize=8192)
def _spell(start,duration,rest):
    # Divide into whole units for steps.
    steps=duration//STEP
    # Scale the value for best.
    best=[None]*(steps+1);best[steps]=(0,0,0,())
    # Process i from range(steps - 1, -1, -1).
    for i in range(steps-1,-1,-1):
        # Combine the values for here.
        here=start+i*STEP
        chosen=None
        # Process value from VALUES.
        for value in VALUES:
            # Combine the values for j.
            j=i+value//STEP
            # Skip this entry when j > steps or best[j] is None.
            if j>steps or best[j] is None: continue
            _,dots=NOTATION[value]
            # Normalize base to an integer.
            base=int(value/(2-1/2**dots))
            # Rest notation must not hide an off-beat entry with a long whole value.
            if rest and base>=2*DIVISIONS and here%DIVISIONS:
                continue
            outer=best[j]
            cost=(outer[0]+1,outer[1]+int(dots),
                  outer[2]+(0 if j==steps else here%STEP+(here+value)%DIVISIONS),
                  (value,*outer[3]))
            # Handle the case where chosen is None or cost[:3] < chosen[:3].
            if chosen is None or cost[:3]<chosen[:3]:chosen=cost
        best[i]=chosen
    return best[0][3] if best[0] else tuple(lengths(duration))


def spell(start,end,layout,grouping=None,*,rest=False):
    # Exit early when end <= start.
    if end<=start:return ()
    # Use boundaries to compute cuts, .
    cuts,_=boundaries(layout,grouping)
    # Handle the case where not rest and cuts and ((end - start) % STEP == 0).
    if not rest and cuts and (end-start)%STEP==0:
        # Snapshot edges as a tuple.
        edges=tuple(v-start for v in cuts if start<v<end)
        # Evaluate the condition for strong.
        strong=start==layout['start_tick'] or start in cuts
        # Use spell sustain to compute planned.
        planned=_spell_sustain((start-layout['start_tick'])%DIVISIONS,end-start,edges,strong)
        # Exit early when planned.
        if planned:
            return planned
    # Start an empty list for result.
    result=[]
    # Process cut from (*[t for t in cuts if start < t < end], end).
    for cut in (*[t for t in cuts if start<t<end],end):
        # Handle the case where (cut - start) % STEP.
        if (cut-start)%STEP:
            # Merge these entries into result.
            result.extend(lengths(cut-start))
        else:
            # Merge these entries into result.
            result.extend(_spell((start-layout['start_tick'])%DIVISIONS,cut-start,rest))
        start=cut
    return tuple(result)


def add_beams(tree,layouts,grouping=None):
    """Add independent beams to each voice/staff within a notated group."""
    # Process m, layout from zip(tree.findall('part/measure'), layouts).
    for m,layout in zip(tree.findall('part/measure'),layouts):
        # Use boundaries to compute , cuts.
        _,cuts=boundaries(layout,grouping)
        start=layout['start_tick']
        cursor=start
        groups={}
        # Process node from m.
        for node in m:
            # Skip this entry when node.tag not in ('note', 'backup', 'forward').
            if node.tag not in ('note','backup','forward'): continue
            # Normalize d to an integer.
            d=int(node.findtext('duration','0'))
            # Handle the case where node.tag == 'backup'.
            if node.tag=='backup': cursor-=d; continue
            # Use the available node.find('chord').
            if node.find('chord') is not None: continue
            at=cursor;cursor+=d
            # Skip this entry when node.tag != 'note'.
            if node.tag!='note': continue
            # Assemble the tuple for key.
            key=(node.findtext('staff'),node.findtext('voice'))
            # Collect node, at, d in groups.setdefault(key, []).
            groups.setdefault(key,[]).append((node,at,d))
        # Process lane from groups.values().
        for lane in groups.values():
            run=[]
            def flush():
                # Exit early when len(run) < 2.
                if len(run)<2:return
                # Process i, note, depth from enumerate(run).
                for i,(note,depth) in enumerate(run):
                    # Use next to compute idx.
                    idx=next((j for j,value in enumerate(note)
                              if value.tag in ('notations','lyric','play','listen')),len(note))
                    # Process k from range(1, depth + 1).
                    for k in range(1,depth+1):
                        prev=i>0 and run[i-1][1]>=k
                        nxt=i+1<len(run) and run[i+1][1]>=k
                        # Choose value based on prev and nxt.
                        value=('continue' if prev and nxt else 'end' if prev else 'begin' if nxt
                               else 'forward hook' if i==0 else 'backward hook')
                        # Use element on et to compute beam.
                        beam=ET.Element('beam',number=str(k));beam.text=value
                        # Insert on note.
                        note.insert(idx+k-1,beam)
            last=None
            # Process node, at, d from lane.
            for node,at,d in lane:
                # Choose depth based on node.find('pitch') is not None.
                depth=DEPTH.get(node.findtext('type'),0) if node.find('pitch') is not None else 0
                # Use bisect right to compute cell.
                cell=bisect_right(cuts,at)
                # Handle the case where not depth or (at, cell) != last.
                if not depth or (at,cell)!=last:
                    # Flush.
                    flush();run=[]
                # Handle the case where depth.
                if depth:
                    # Collect node, depth in run.
                    run.append((node,depth));last=(at+d,cell)
                else:last=None
            # Flush.
            flush()
