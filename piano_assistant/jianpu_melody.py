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
    for a, z, p, mi, node in sorted(segments, key=lambda x: (x[0], x[2])):
        ties = {t.get('type') for t in node.findall('tie') + node.findall('notations/tied')}
        if not ties <= {'start', 'stop'}:
            return []
        if 'stop' in ties:
            chain = pending.pop(p, None)
            if chain is None or chain[-1][1] != a:
                return []
            chain.append((a, z, p, mi, node))
        else:
            chain = [(a, z, p, mi, node)]
        if 'start' in ties:
            if p in pending:
                return []
            pending[p] = chain
        else:
            result.append(chain)
    return [] if pending else result


def _dominant_line(chains):
    groups = defaultdict(list)
    for chain in chains:
        groups[chain[0][0]].append(chain)
    times = sorted(groups)
    previous, end, out = None, Fraction(-1), []
    for i, a in enumerate(times):
        if a < end:
            continue
        options = groups[a]
        future = [groups[t][0][0][2] for t in times[i+1:i+7] if len(groups[t]) == 1]
        center = median(future) if future else previous
        def cost(c):
            pitch, duration = c[0][2], min(Fraction(2), c[-1][1]-a)
            return ((0.7*abs(previous-pitch) if previous is not None else 0)
                    + (0.5*abs(center-pitch) if center is not None else 0)
                    - 1.4*float(duration), -pitch)
        choice = min(options, key=cost)
        previous, end = choice[0][2], choice[-1][1]
        out.extend(choice)
    return out


def _rests(parent, remaining, divisions):
    shapes = sorted(((duration*(1+Fraction(dot, 2)), name, dot)
                     for name, duration in TYPES.items() for dot in (0,1)), reverse=True)
    while remaining:
        options = [(d,name,dot) for d,name,dot in shapes if d <= remaining and (d*divisions).denominator == 1]
        if not options:
            raise ValueError('Melody draft could not retain the original rhythmic subdivisions')
        d, name, dot = options[0]
        note = ET.SubElement(parent, 'note')
        ET.SubElement(note, 'rest')
        ET.SubElement(note, 'duration').text = str(int(d*divisions))
        ET.SubElement(note, 'voice').text = '1'
        ET.SubElement(note, 'type').text = name
        if dot:
            ET.SubElement(note, 'dot')
        remaining -= d


def extract(source):
    """Keep intact attacks/tie chains from one stable upper voice; no new notes."""
    root = _load(source)
    parts = root.findall('part')
    if len(parts)!=1:
        raise ValueError('Choose one accompaniment part as the melody draft source')
    part=parts[0]
    by_voice, measures, clock = defaultdict(list), [], Fraction()
    divisions, meter = 0, None
    metric_names=set()
    for index, m in enumerate(part.findall('measure')):
        pos = prior = last = Fraction()
        tempo, bars = [], []
        for node in m:
            if node.tag == 'attributes':
                divisions = int(node.findtext('divisions', str(divisions)))
                if node.find('time') is not None:
                    n=int(node.findtext('time/beats'))
                    den=int(node.findtext('time/beat-type'))
                    meter = Fraction(4*n,den)
                    metric_names={'+'.join(map(str,g)) for g in ASYMMETRIC.get(n,())} if den==8 else set()
                if node.find('transpose') is not None:
                    raise ValueError('Draft extraction requires concert pitch')
            elif node.tag in ('backup', 'forward', 'note'):
                if divisions <= 0:
                    raise ValueError('Invalid divisions')
                d = Fraction(int(node.findtext('duration','0')), divisions)
                if d <= 0:
                    raise ValueError('Invalid score duration')
                if node.tag != 'note':
                    pos += -d if node.tag=='backup' else d
                    if pos < 0:
                        raise ValueError('Invalid score cursor')
                    continue
                is_chord = node.find('chord') is not None
                start = prior if is_chord else pos
                p = node.find('pitch')
                if p is not None:
                    lane = (node.findtext('staff','1'),node.findtext('voice','1'))
                    by_voice[lane].append((clock+start,clock+start+d,_midi(_pitch(p)),index,node))
                last = max(last,start+d)
                if not is_chord:
                    prior, pos = pos, pos+d
            elif node.tag == 'direction' and (node.find('sound[@tempo]') is not None or
                                              node.findtext('direction-type/words') in metric_names):
                offset = Fraction(int(node.findtext('offset','0')), divisions)
                tempo.append((pos+offset,node))
            elif node.tag == 'barline':
                bars.append(node)
        if divisions<=0 or meter is None or not (0<last<=meter):
            raise ValueError('Invalid measure duration')
        measures.append((clock,last,divisions,tempo,bars,m))
        clock += last
    options=[]
    for (staff,voice), events in by_voice.items():
        if staff!='1':
            continue
        chains=_attack_chains(events)
        if chains:
            line=_dominant_line(chains)
            coverage=sum((row[1]-row[0] for row in line),Fraction())
            options.append((coverage,len(line),median(e[2] for e in line),voice,line))
    if not options:
        raise ValueError('No stable upper melody voice')
    picked=max(options,key=lambda x:x[:3])[4]
    if len(picked)<2:
        raise ValueError('No sustained upper melody line')
    per_bar=defaultdict(list)
    for row in picked:
        per_bar[row[3]].append(row)
    signature=_signature('C')
    for index,(start,length,div,tempo,bars,m) in enumerate(measures):
        attrs=m.find('attributes')
        if attrs is not None:
            attrs=deepcopy(attrs)
            for child in list(attrs):
                if child.tag not in ('divisions','key','time'):
                    attrs.remove(child)
            key=attrs.findtext('key/fifths')
            if key is not None:
                name=next((k for k,v in FIFTHS.items() if v==int(key)),None)
                if name is None:
                    raise ValueError('Unsupported key signature')
                signature=_signature(name)
            clef=ET.SubElement(attrs,'clef')
            ET.SubElement(clef,'sign').text='G'
            ET.SubElement(clef,'line').text='2'
        m[:]=[]
        if attrs is not None:
            m.append(attrs)
        for at,node in tempo:
            if not (0<=at<=length) or (at*div).denominator!=1:
                raise ValueError('Invalid tempo position')
            direction=deepcopy(node)
            for child in list(direction):
                if child.tag not in ('direction-type','sound'):
                    direction.remove(child)
            if at:
                offset=ET.Element('offset',{'sound':'yes'}); offset.text=str(int(at*div))
                offset_index=next((i for i,c in enumerate(direction) if c.tag=='sound'),len(direction))
                direction.insert(offset_index,offset)
            m.append(direction)
        pos=start
        accidentals={}
        for a,z,p,_,node in per_bar[index]:
            if not (pos<=a<z<=start+length):
                raise ValueError('Invalid melody draft span')
            _rests(m,a-pos,div)
            note=deepcopy(node)
            for child in list(note):
                if child.tag in ('chord','stem','beam','staff','accidental'):
                    note.remove(child)
            voice=note.find('voice')
            if voice is not None:
                voice.text='1'
            letter, alter, octave = _pitch(note.find('pitch'))
            position=(letter,octave)
            if not any(t.get('type')=='stop' for t in note.findall('tie')+note.findall('notations/tied')):
                if accidentals.get(position, signature[letter])!=alter:
                    acc=ET.Element('accidental')
                    acc.text={-2:'flat-flat',-1:'flat',0:'natural',1:'sharp',2:'double-sharp'}[alter]
                    insert=next((k for k,c in enumerate(note) if c.tag in ('notations','lyric')),len(note))
                    note.insert(insert,acc)
                accidentals[position]=alter
            m.append(note)
            pos=z
        _rests(m,start+length-pos,div)
        m.extend(bars)
    return ET.tostring(root,encoding='utf-8',xml_declaration=True)
