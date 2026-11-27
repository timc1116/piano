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
# Use namedtuple to compute placed.
Placed=namedtuple('Placed','row left width positions')


def place(timeline):
    """Give every printed/virtual symbol one full cell and wrap at a barline."""
    bars=[]
    page=PAGE
    # Process , , , , notes, harmonies from timeline.
    for _,_,_,_,notes,harmonies in timeline:
        # Deduplicate entries for positions.
        positions={n[0] for n in notes}
        # Merge these entries into positions.
        positions.update(h[0] for h in harmonies)
        # Merge these entries into positions.
        positions.update(t+i for t,d,*_ in notes if d>=2 and d.denominator==1 for i in range(1,int(d)))
        # Add a virtual opening cell if the first chord or note is delayed.
        positions.add(Fraction(0))
        # Order the entries for positions.
        positions=sorted(positions)
        # Take the largest value for measure width.
        measure_width=max(142,OUTER_PAD*2+CELL*max(0,len(positions)-1))
        # Take the largest value for page.
        page=max(page,START+measure_width+22)
        # Collect measure width, positions in bars.
        bars.append((measure_width,positions))
    plan=[]
    left,row,count=START,0,0
    # Process width, positions from bars.
    for width,positions in bars:
        # Handle the case where count and (left + width > page - 22 or count >= 4).
        if count and (left+width>page-22 or count>=4):
            row+=1
            left,count=START,0
        # Collect this entry in plan.
        plan.append(Placed(row,left,width,{t:left+OUTER_PAD+i*CELL for i,t in enumerate(positions)}))
        left+=width
        count+=1
    return page, (TOP+row*ROW_HEIGHT+72), plan


def bar_tempo_points(measure,div,last_qpm):
    # Use fraction to compute position.
    position=Fraction(0)
    events=[]
    # Process element from measure.
    for element in measure:
        # Handle the case where element.tag in ('forward', 'backup').
        if element.tag in ('forward','backup'):
            # Use fraction to compute delta.
            delta=Fraction(int(element.findtext('duration')),div)
            # Accumulate position for this step.
            position+=delta if element.tag=='forward' else -delta
        elif element.tag=='note' and element.find('chord') is None:
            # Accumulate position for this step.
            position+=Fraction(int(element.findtext('duration')),div)
        elif element.tag=='direction' and element.find('sound[@tempo]') is not None:
            # Look up 'sound' on element for sound.
            sound=element.find('sound')
            # Normalize qpm to a floating-point value.
            qpm=float(sound.get('tempo'))
            # Handle the case where qpm > 0.
            if qpm>0:
                # Collect , qpm in events.
                events.append((position+Fraction(int(element.findtext('offset','0')),div),qpm))
    # Combine the values for points.
    points=[(Fraction(-1),last_qpm)] + sorted(events,key=lambda p:p[0])
    return points,points[-1][1]


def _boundaries(measure,n,d,end,previous):
    try:
        # Use grouping choices on meter choices to compute choices.
        choices=meter_choices.grouping_choices(n,d)
        # Index the selected entries as label.
        label={'+'.join(map(str,g)):g for g in choices}
        # Use next to compute group.
        group=next((label[z.text] for z in measure.findall('direction/direction-type/words') if z.text in label), previous if previous in choices else choices[0])
    except ValueError:
        return (),None
    # Collect the selected entries as durations.
    durations=[Fraction(k*4,d) for k in group]
    # Use fraction to compute left.
    left=Fraction(0)
    # Handle the case where measure.get('number') == '0'.
    if measure.get('number')=='0':
        # Subtract to find left.
        left=end-sum(durations)
    out=[]
    # Process k from durations.
    for k in durations:
        left+=k
        # Handle the case where 0 < left < end.
        if 0<left<end:
            # Collect left in out.
            out.append(left)
    return tuple(out),group


def simplify(timeline,types):
    """Short in-phrase gaps only; never change source XML or an attack."""
    # Index the selected entries as lengths.
    lengths={value*(1+Fraction(1,2)*min(1,dots)+Fraction(1,4)*max(0,dots-1)):(name,dots)
             for name,value in types.items() for dots in (0,1,2)}
    from .jianpu_score import _midi
    result=[]
    new_count=0
    qpm=None  # No sound tempo means insufficient evidence for a short gap.
    grouping=None
    previous_meter=None
    # Process original from timeline.
    for original in timeline:
        measure,div,(n,d),end,notes,harmonies=original
        # Use bar tempo points to compute tempo points, qpm.
        tempo_points,qpm=bar_tempo_points(measure,div,qpm)
        # Use boundaries to compute bounds, grouping.
        bounds,grouping=_boundaries(measure,n,d,end,grouping if previous_meter==(n,d) else None)
        previous_meter=n,d
        # Combine the flags or values for block.
        block=set(bounds)|{h[0] for h in harmonies}
        # Merge these entries into block.
        block.update(t for ((_,before),(t,after)) in zip(tempo_points,tempo_points[1:]) if t>=0 and before!=after)
        # Start an empty list for changes.
        changes=[]
        # Process i from range(1, len(notes) - 2).
        for i in range(1,len(notes)-2):
            left,gap,right,after=notes[i-1:i+3]
            a,dur,p,_,_,ties,_=left
            at,silence,*_=gap
            if (not p or ties or gap[2] is not None or not right[2] or not after[2] or _midi(right[2])==_midi(p)
                    or right[5] or not 0<silence<=Fraction(1,4) or a+dur!=at
                    or right[0]!=at+silence or any(a<t<=right[0] for t in block)):
                continue
            # Use next to compute tempo.
            tempo=next(bpm for t,bpm in reversed(tempo_points) if t<=at)
            # Skip this entry when not tempo or float(silence) * 60 / tempo > 0.075.
            if not tempo or float(silence)*60/tempo>.075:
                continue
            # Look up dur + silence on lengths for value.
            value=lengths.get(dur+silence)
            # Skip this entry when no value.
            if not value:
                continue
            name,dots=value
            # Collect this entry in changes.
            changes.append((i,(a,dur+silence,p,name,dots,ties,left[-1])))
        # Handle the case where changes.
        if changes:
            # Snapshot indices as a dict.
            indices=dict(changes)
            # Collect the selected entries as notes.
            notes=[indices.get(i+1,e) for i,e in enumerate(notes) if i not in indices]
            # Accumulate new count for this step.
            new_count+=len(changes)
        # Collect *original[:4], notes, harmonies in result.
        result.append((*original[:4],notes,harmonies))
    return result,new_count
def absorb_rests(timeline, types):
    """Extend only the display melody through rests after its first note.

    Preserve each existing attack and original tie. New tied segments carry
    a held note through full bars or lengths without a single written value.
    """
    # Index the selected entries as spellings.
    spellings = {base * (2 - Fraction(1, 2 ** dots)): (name, dots)
                 for name, base in types.items() for dots in (2, 1, 0)}
    # Order the entries for largest first.
    largest_first = sorted(spellings, reverse=True)
    bars = []
    active = None
    count = 0
    # Process bar from timeline.
    for bar in timeline:
        groups = []
        # Collect groups in bars.
        bars.append(groups)
        # Process event from bar[4].
        for event in bar[4]:
            t, d, pitch, kind, dots, ties, node = event
            # Handle the case where pitch is not None or active is None.
            if pitch is not None or active is None:
                group = [t, d, pitch, kind, dots, set(ties), node, False]
                # Collect group in groups.
                groups.append(group)
                # Use the available pitch.
                if pitch is not None:
                    active = group
                continue
            count += 1
            # Handle the case where groups and groups[-1] is active.
            if groups and groups[-1] is active:
                # Reject this input when active[0] + active[1] != t.
                if active[0] + active[1] != t:
                    raise ValueError('Noncontiguous numbered-notation rest')
                active[1] += d
                active[7] = True
            else:
                # Collect 'start' in active[5].
                active[5].add('start')
                active = [t, d, active[2], kind, 0, {'stop'}, active[6], True]
                # Collect active in groups.
                groups.append(active)
    edited = []
    # Process bar, groups from zip(timeline, bars).
    for bar, groups in zip(timeline, bars):
        rendered = []
        # Process t, d, p, kind, dots, ties, node, modified from groups.
        for t,d,p,kind,dots,ties,node,modified in groups:
            # Handle the case where no modified.
            if not modified:
                # Collect t, d, p, kind, dots, ties, node in rendered.
                rendered.append((t,d,p,kind,dots,ties,node))
                continue
            remaining=d
            # Keep processing while remaining.
            while remaining:
                # Use next to compute step.
                step=next(k for k in largest_first if k<=remaining)
                typ,ndots=spellings[step]
                # Snapshot flags as a set.
                flags=set()
                # Handle the case where remaining != d or 'stop' in ties.
                if remaining!=d or 'stop' in ties: flags.add('stop')
                # Handle the case where remaining != step or 'start' in ties.
                if remaining!=step or 'start' in ties: flags.add('start')
                # Collect t, step, p, typ, ndots, flags, node in rendered.
                rendered.append((t,step,p,typ,ndots,flags,node))
                t+=step
                remaining-=step
        # Collect *bar[:4], rendered, bar[5] in edited.
        edited.append((*bar[:4],rendered,bar[5]))
    return edited,count
