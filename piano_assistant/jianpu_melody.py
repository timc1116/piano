"""Extract a reversible melody draft from an already engraved MusicXML part."""
from collections import defaultdict
from copy import deepcopy
from fractions import Fraction
from statistics import median
import xml.etree.ElementTree as ET

from .jianpu_score import FIFTHS, TYPES, _load, _midi, _pitch, _signature
from .meter_choices import ASYMMETRIC


def _attack_chains(segments):
    pending, result = {}, []
    # Process a, z, p, mi, node from sorted(segments, key=lambda x: (x[0], x[2])).
    for a, z, p, mi, node in sorted(segments, key=lambda x: (x[0], x[2])):
        # Deduplicate entries for ties.
        ties = {t.get('type') for t in node.findall('tie') + node.findall('notations/tied')}
        # Exit early when not ties <= {'start', 'stop'}.
        if not ties <= {'start', 'stop'}:
            return []
        # Handle the case where 'stop' in ties.
        if 'stop' in ties:
            # Use pop on pending to compute chain.
            chain = pending.pop(p, None)
            # Exit early when chain is None or chain[-1][1] != a.
            if chain is None or chain[-1][1] != a:
                return []
            # Collect a, z, p, mi, node in chain.
            chain.append((a, z, p, mi, node))
        else:
            chain = [(a, z, p, mi, node)]
        # Handle the case where 'start' in ties.
        if 'start' in ties:
            # Exit early when p in pending.
            if p in pending:
                return []
            pending[p] = chain
        else:
            # Collect chain in result.
            result.append(chain)
    return [] if pending else result


def _dominant_line(chains):
    # Create groups buckets on first use.
    groups = defaultdict(list)
    # Process chain from chains.
    for chain in chains:
        # Collect chain in groups[chain[0][0]].
        groups[chain[0][0]].append(chain)
    # Order the entries for times.
    times = sorted(groups)
    previous, end, out = None, Fraction(-1), []
    # Process i, a from enumerate(times).
    for i, a in enumerate(times):
        # Skip this entry when a < end.
        if a < end:
            continue
        options = groups[a]
        # Collect the selected entries as future.
        future = [groups[t][0][0][2] for t in times[i+1:i+7] if len(groups[t]) == 1]
        # Choose center based on future.
        center = median(future) if future else previous
        def cost(c):
            pitch, duration = c[0][2], min(Fraction(2), c[-1][1]-a)
            return ((0.7*abs(previous-pitch) if previous is not None else 0)
                    + (0.5*abs(center-pitch) if center is not None else 0)
                    - 1.4*float(duration), -pitch)
        # Take the smallest value for choice.
        choice = min(options, key=cost)
        previous, end = choice[0][2], choice[-1][1]
        # Merge these entries into out.
        out.extend(choice)
    return out


def _rests(parent, remaining, divisions):
    # Order the entries for shapes.
    shapes = sorted(((duration*(1+Fraction(dot, 2)), name, dot)
                     for name, duration in TYPES.items() for dot in (0,1)), reverse=True)
    # Keep processing while remaining.
    while remaining:
        # Collect the selected entries as options.
        options = [(d,name,dot) for d,name,dot in shapes if d <= remaining and (d*divisions).denominator == 1]
        # Reject this input when no options.
        if not options:
            raise ValueError('Melody draft could not retain the original rhythmic subdivisions')
        d, name, dot = options[0]
        # Use sub element on et to compute note.
        note = ET.SubElement(parent, 'note')
        # Sub element on et.
        ET.SubElement(note, 'rest')
        # Normalize text to text.
        ET.SubElement(note, 'duration').text = str(int(d*divisions))
        ET.SubElement(note, 'voice').text = '1'
        ET.SubElement(note, 'type').text = name
        # Handle the case where dot.
        if dot:
            # Sub element on et.
            ET.SubElement(note, 'dot')
        remaining -= d


def extract(source):
    """Keep intact attacks/tie chains from one stable upper voice; no new notes."""
    # Use load to compute root.
    root = _load(source)
    # Look up 'part' on root for parts.
    parts = root.findall('part')
    # Reject this input when len(parts) != 1.
    if len(parts)!=1:
        raise ValueError('Choose one accompaniment part as the melody draft source')
    part=parts[0]
    by_voice, measures, clock = defaultdict(list), [], Fraction()
    divisions, meter = 0, None
    # Snapshot metric names as a set.
    metric_names=set()
    # Process index, m from enumerate(part.findall('measure')).
    for index, m in enumerate(part.findall('measure')):
        # Use fraction to compute pos.
        pos = prior = last = Fraction()
        tempo, bars = [], []
        # Process node from m.
        for node in m:
            # Handle the case where node.tag == 'attributes'.
            if node.tag == 'attributes':
                # Normalize divisions to an integer.
                divisions = int(node.findtext('divisions', str(divisions)))
                # Use the available node.find('time').
                if node.find('time') is not None:
                    # Normalize n to an integer.
                    n=int(node.findtext('time/beats'))
                    # Normalize den to an integer.
                    den=int(node.findtext('time/beat-type'))
                    # Use fraction to compute meter.
                    meter = Fraction(4*n,den)
                    # Choose metric names based on den == 8.
                    metric_names={'+'.join(map(str,g)) for g in ASYMMETRIC.get(n,())} if den==8 else set()
                # Use the available node.find('transpose').
                if node.find('transpose') is not None:
                    raise ValueError('Draft extraction requires concert pitch')
            elif node.tag in ('backup', 'forward', 'note'):
                # Reject this input when divisions <= 0.
                if divisions <= 0:
                    raise ValueError('Invalid divisions')
                # Use fraction to compute d.
                d = Fraction(int(node.findtext('duration','0')), divisions)
                # Reject this input when d <= 0.
                if d <= 0:
                    raise ValueError('Invalid score duration')
                # Handle the case where node.tag != 'note'.
                if node.tag != 'note':
                    # Accumulate pos for this step.
                    pos += -d if node.tag=='backup' else d
                    # Reject this input when pos < 0.
                    if pos < 0:
                        raise ValueError('Invalid score cursor')
                    continue
                is_chord = node.find('chord') is not None
                # Choose start based on is_chord.
                start = prior if is_chord else pos
                # Look up 'pitch' on node for p.
                p = node.find('pitch')
                # Use the available p.
                if p is not None:
                    # Assemble the tuple for lane.
                    lane = (node.findtext('staff','1'),node.findtext('voice','1'))
                    # Collect this entry in by_voice[lane].
                    by_voice[lane].append((clock+start,clock+start+d,_midi(_pitch(p)),index,node))
                # Take the largest value for last.
                last = max(last,start+d)
                # Handle the case where no is chord.
                if not is_chord:
                    prior, pos = pos, pos+d
            elif node.tag == 'direction' and (node.find('sound[@tempo]') is not None or
                                              node.findtext('direction-type/words') in metric_names):
                # Use fraction to compute offset.
                offset = Fraction(int(node.findtext('offset','0')), divisions)
                # Collect pos + offset, node in tempo.
                tempo.append((pos+offset,node))
            elif node.tag == 'barline':
                # Collect node in bars.
                bars.append(node)
        # Reject this input when divisions <= 0 or meter is None or (not 0 < last <= meter).
        if divisions<=0 or meter is None or not (0<last<=meter):
            raise ValueError('Invalid measure duration')
        # Collect clock, last, divisions, tempo, bars, m in measures.
        measures.append((clock,last,divisions,tempo,bars,m))
        clock += last
    options=[]
    # Process staff, voice, events from by_voice.items().
    for (staff,voice), events in by_voice.items():
        # Skip this entry when staff != '1'.
        if staff!='1':
            continue
        # Use attack chains to compute chains.
        chains=_attack_chains(events)
        # Handle the case where chains.
        if chains:
            # Use dominant line to compute line.
            line=_dominant_line(chains)
            # Total the values for coverage.
            coverage=sum((row[1]-row[0] for row in line),Fraction())
            # Collect this entry in options.
            options.append((coverage,len(line),median(e[2] for e in line),voice,line))
    # Reject this input when no options.
    if not options:
        raise ValueError('No stable upper melody voice')
    picked=max(options,key=lambda x:x[:3])[4]
    # Reject this input when len(picked) < 2.
    if len(picked)<2:
        raise ValueError('No sustained upper melody line')
    # Create per bar buckets on first use.
    per_bar=defaultdict(list)
    # Process row from picked.
    for row in picked:
        # Collect row in per_bar[row[3]].
        per_bar[row[3]].append(row)
    # Use signature to compute signature.
    signature=_signature('C')
    # Process index, start, length, div, tempo, bars, m from enumerate(measures).
    for index,(start,length,div,tempo,bars,m) in enumerate(measures):
        # Look up 'attributes' on m for attrs.
        attrs=m.find('attributes')
        # Use the available attrs.
        if attrs is not None:
            # Use deepcopy to compute attrs.
            attrs=deepcopy(attrs)
            # Process child from list(attrs).
            for child in list(attrs):
                # Handle the case where child.tag not in ('divisions', 'key', 'time').
                if child.tag not in ('divisions','key','time'):
                    # Remove on attrs.
                    attrs.remove(child)
            # Look up 'key/fifths' on attrs for key.
            key=attrs.findtext('key/fifths')
            # Use the available key.
            if key is not None:
                # Use next to compute name.
                name=next((k for k,v in FIFTHS.items() if v==int(key)),None)
                # Handle a missing name.
                if name is None:
                    raise ValueError('Unsupported key signature')
                # Use signature to compute signature.
                signature=_signature(name)
            # Use sub element on et to compute clef.
            clef=ET.SubElement(attrs,'clef')
            ET.SubElement(clef,'sign').text='G'
            ET.SubElement(clef,'line').text='2'
        m[:]=[]
        # Use the available attrs.
        if attrs is not None:
            # Collect attrs in m.
            m.append(attrs)
        # Process at, node from tempo.
        for at,node in tempo:
            # Reject this input when not 0 <= at <= length or (at * div).denominator != 1.
            if not (0<=at<=length) or (at*div).denominator!=1:
                raise ValueError('Invalid tempo position')
            # Use deepcopy to compute direction.
            direction=deepcopy(node)
            # Process child from list(direction).
            for child in list(direction):
                # Handle the case where child.tag not in ('direction-type', 'sound').
                if child.tag not in ('direction-type','sound'):
                    # Remove on direction.
                    direction.remove(child)
            # Handle the case where at.
            if at:
                # Use element on et to compute offset.
                offset=ET.Element('offset',{'sound':'yes'}); offset.text=str(int(at*div))
                # Use next to compute offset index.
                offset_index=next((i for i,c in enumerate(direction) if c.tag=='sound'),len(direction))
                # Insert on direction.
                direction.insert(offset_index,offset)
            # Collect direction in m.
            m.append(direction)
        pos=start
        accidentals={}
        # Process a, z, p, , node from per_bar[index].
        for a,z,p,_,node in per_bar[index]:
            # Reject this input when not pos <= a < z <= start + length.
            if not (pos<=a<z<=start+length):
                raise ValueError('Invalid melody draft span')
            # Rests.
            _rests(m,a-pos,div)
            # Use deepcopy to compute note.
            note=deepcopy(node)
            # Process child from list(note).
            for child in list(note):
                # Handle the case where child.tag in ('chord', 'stem', 'beam', 'staff', 'accidental').
                if child.tag in ('chord','stem','beam','staff','accidental'):
                    # Remove on note.
                    note.remove(child)
            # Look up 'voice' on note for voice.
            voice=note.find('voice')
            # Use the available voice.
            if voice is not None:
                voice.text='1'
            # Use pitch to compute letter, alter, octave.
            letter, alter, octave = _pitch(note.find('pitch'))
            position=(letter,octave)
            if not any(t.get('type')=='stop' for t in note.findall('tie')+note.findall('notations/tied')):
                # Handle the case where accidentals.get(position, signature[letter]) != alter.
                if accidentals.get(position, signature[letter])!=alter:
                    # Use element on et to compute acc.
                    acc=ET.Element('accidental')
                    acc.text={-2:'flat-flat',-1:'flat',0:'natural',1:'sharp',2:'double-sharp'}[alter]
                    # Use next to compute insert.
                    insert=next((k for k,c in enumerate(note) if c.tag in ('notations','lyric')),len(note))
                    # Insert on note.
                    note.insert(insert,acc)
                accidentals[position]=alter
            # Collect note in m.
            m.append(note)
            pos=z
        # Rests.
        _rests(m,start+length-pos,div)
        # Merge these entries into m.
        m.extend(bars)
    return ET.tostring(root,encoding='utf-8',xml_declaration=True)
