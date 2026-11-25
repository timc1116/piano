"""Candidate-bound multi-part score from independently verified isolated stems."""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import xml.etree.ElementTree as ET

from . import duet_review as duet

SCHEMA = 'candidate-stems-v1'
SOLO_PREFIX = 'Standalone-Piano-'
PERCUSSION_CHANNEL = 10


def _key(track_id):
    return 'Track-' + sha256(track_id.encode('utf8')).hexdigest()[:24]


def _path(root, value):
    if not isinstance(value,str) or not value.strip():
        raise ValueError('分轨文件路径无效。')
    return str((root/value).resolve())


def candidate_identity(row):
    return row.get('songId') or ('local-wav:'+row['id'])


def bind_tracks(doc, row, root):
    if not (doc.get('candidate')==row['id'] and doc.get('song') and doc['song']==candidate_identity(row)):
        raise ValueError('分轨资料与当前候选不一致。')
    duet.check_file(row['path'], row['id'], 'Cover')
    pending=doc.get('timing_pending') is True and doc.get('beats')==[] and doc.get('meter') is None
    clock=None
    if pending:
        beats,meter=[],None
    elif "clock" in doc:
        from .candidate_beat_review import validate_profile
        checked=validate_profile(row,doc)
        beats,meter,clock=checked["beats"],checked["meter"],checked["clock"]
    else:
        beats = duet.score_beats(doc['beats'])
        meter = doc['meter']
        if (type(meter) is not int or meter not in (2,3,4,5,6,7,8,9,10,11,12)
                or (len(beats)-1)%meter or beats[0]!=0 or abs(beats[-1]-row['duration'])>.15):
            raise ValueError('拍点、小节或时长与候选不一致。')
    if not isinstance(doc.get('title'),str) or not doc['title'].strip():
        raise ValueError('分轨资料缺少作品标题。')
    source = doc.get('tracks')
    if not isinstance(source,list) or not source or len(source)>15:
        raise ValueError('分轨资料应包含 1–15 条分轨。')
    specs = {}
    for entry in source:
        track_id, label = entry.get('id'),entry.get('label')
        if (not isinstance(track_id,str) or not track_id.strip() or track_id in specs
                or not isinstance(label,str) or not label.strip()):
            raise ValueError('分轨编号必须唯一，乐器名不能为空。')
        program = entry.get('program')
        kind = entry.get('kind','isolated')
        if kind not in ('isolated','combined','empty','missing'):
            raise ValueError('未知分轨类型。')
        if kind=='isolated' and (type(program) is not int or not 0<=program<128):
            raise ValueError('独立分轨需要明确的 MIDI 乐器编号。')
        spec = dict(id=track_id,key=_key(track_id),label=label,kind=kind,program=program)
        if entry.get('review') in STATUS:
            spec['binding_issue']=entry['review']
        for path_key,hash_key in (('path','sha256'),('midi','midi_sha256')):
            if entry.get(path_key):
                path = _path(root,entry[path_key])
                if not entry.get(hash_key):
                    raise ValueError('分轨或 MIDI 缺少校验指纹。')
                spec[path_key] = path
                spec[hash_key] = entry[hash_key]
                if Path(path).is_file() and kind=='isolated':
                    try:
                        duet.check_file(path,spec[hash_key],label)
                    except (ValueError, OSError):
                        spec['binding_issue']='unreadable'
        specs[track_id]=spec
    channels=[c for c in range(1,17) if c!=PERCUSSION_CHANNEL]
    for ident,channel in zip(sorted(specs),channels):
        specs[ident]['channel']=channel
    return dict(schema=SCHEMA,candidate=doc['candidate'],song=doc['song'],title=doc['title'],
                beats=beats,context=[0,beats[-1] if beats else row['duration']],meter=meter,fifths=doc.get('fifths',0),
                timing_pending=pending,tracks=specs,**({"clock":clock} if clock is not None else {}))


STATUS = {'combined':'合轨，待校对','empty':'空轨，待校对','missing':'缺少分轨，待校对',
          'no_notes':'未识别到音符，待校对','unsupported':'缺少可用的识别结果，待校对',
          'unreadable':'分轨不可用，待校对','duration':'分轨时长不匹配，待校对',
          'same_mix':'候选混音不能作为独立分轨','midi_missing':'缺少对应 MIDI，待校对','midi_invalid':'MIDI 不匹配，待校对'}


def readiness(spec):
    if spec.get('binding_issue'):
        return spec['binding_issue']
    if spec['kind']!='isolated':
        return spec['kind']
    if not spec.get('path') or not Path(spec['path']).is_file():
        return 'missing'
    if spec.get('midi'):
        return '' if Path(spec['midi']).is_file() else 'missing'
    return '' if spec['program'] in (0,40) else 'unsupported'


def score_rows(doc, pages, issues, *, duet_only=False):
    tracks = list(doc['tracks'].values())
    counts = {t['label']:sum(o['label']==t['label'] for o in tracks) for t in tracks}
    rows=[dict(key='Ensemble',label='总谱',ready=True,status=issues.get('Ensemble','各分轨经 DuET 记谱，并对齐共同拍点。'))]
    for spec in tracks:
        label = spec['label']
        if counts[label]>1:
            label += ' · ' + spec['id']
        precheck = readiness(spec)
        issue = precheck or issues.get(spec['key'],'')
        status = STATUS.get(issue,'')
        if spec['program']==0:
            rows.extend(piano_rows(spec['key'],label,pages,issues))
            label += ' · DuET 对齐总谱'
            status = status or issues.get(spec['key'],issues.get(solo_key(spec['key']),''))
            if not status:
                status = 'DuET 钢琴声部，对齐共同拍点。'
        elif duet_only:
            label += ' · DuET'
            status = status or issues.get(spec['key'],'DuET 记谱；乐器保持原分轨设置。')
        rows.append(dict(key=spec['key'],label=label,ready=not precheck,reason=precheck,status=status))
    return rows


def _events(doc, spec, folder):
    import pretty_midi
    left,right=doc['beats'][0],doc['beats'][-1]
    duet.check_file(spec['path'],spec['sha256'],spec['label'])
    info=duet.sf.info(spec['path'])
    if not info.frames:
        return [],[]
    if abs(info.duration-right)>.15:
        raise ValueError('分轨时长与候选不一致。')
    if spec.get('midi'):
        duet.check_file(spec['midi'],spec['midi_sha256'],spec['label']+' MIDI')
        data=pretty_midi.PrettyMIDI(spec['midi'])
        tracks=[i for i in data.instruments if not i.is_drum and i.notes]
        if not tracks:
            return [],[]
        if len(tracks)!=1 or tracks[0].program!=spec['program']:
            raise ValueError('识别结果不是单一指定乐器。')
        notes=[(n.start,n.end,n.pitch,n.velocity) for n in tracks[0].notes]
        if spec['program']==0:
            sustain=sorted((c.time,c.value) for c in tracks[0].control_changes if c.number==64)
            return duet.piano_notation_events((notes,sustain),left,right)
        return duet.clipped(notes,left,right,.0),[]
    if spec['program']==0:
        return duet.piano_part(dict(doc,tracks={'piano':spec}),folder)
    if spec['program']==40:
        return duet.violin_part(dict(doc,tracks={'violin':spec}))
    return [],[]


def merge(trees, title):
    # Build the result shell without cloning the first score's entire part
    # only to discard that copy. Each input part is copied once below.
    first=trees[0].getroot()
    root=ET.Element(first.tag, first.attrib)
    root.text,root.tail=first.text,first.tail
    root.extend(deepcopy(child) for child in first if child.tag!='part')
    result=ET.ElementTree(root)
    result.find('work/work-title').text=title+' · 合奏'
    listing=result.find('part-list')
    listing.remove(listing.find('score-part'))
    href='{http://www.w3.org/1999/xlink}href'
    for i,tree in enumerate(trees):
        header=deepcopy(tree.find('part-list/score-part'))
        part=deepcopy(tree.find('part'))
        names={}
        for note in part.iter('note'):
            if note.get('id'):
                old=note.get('id')
                new=part.get('id')+'-'+old
                note.set('id',new)
                names[old]=new
        for node in part.iter():
            ref=node.get(href,'')
            if ref.startswith('#') and ref[1:] in names:
                node.set(href,'#'+names[ref[1:]])
        if i:
            for measure in part.findall('measure'):
                for direction in measure.findall('direction'):
                    if direction.find('sound[@tempo]') is not None:
                        measure.remove(direction)
        listing.append(header)
        root.append(part)
    return result


def generate_parts(doc, folder, *, standalone_piano=False):
    if doc.get('timing_pending'):
        raise ValueError('分轨已保存，确认节拍后才能出谱。')
    folder.mkdir()
    parts=[]
    pages={}
    issues={}
    required=[t['key'] for t in doc['tracks'].values() if t['kind']=='isolated']
    derived=[]
    for spec in doc['tracks'].values():
        key=spec['key']
        issue=readiness(spec)
        if not issue:
            try:
                notes,pedals=_events(doc,spec,folder/(key+'-analysis'))
                if not notes:
                    issue='no_notes'
            except (ValueError, OSError, RuntimeError):
                issue='unreadable'
        if issue:
            issues[key]=issue
            continue
        if standalone_piano:
            replacement = derive_duet_part(pages,issues,folder,doc,key,notes,pedals,program=spec['program'])
            if replacement is None:
                continue
            notes,pedals=replacement
        labels=[spec['label']+' · '+spec['id']]
        if spec['program']==0:
            labels=[labels[0]+' RH',labels[0]+' LH']
        try:
            tree=duet.engrave(key,notes,pedals,doc,folder,spec=spec)
            if standalone_piano:
                check_aligned_attack_parity(tree,notes)
                tree.find('work/work-title').text += ' · DuET 对齐'
                derived.append(key)
        except (ValueError, KeyError, OSError, RuntimeError, ET.ParseError) as exc:
            if not standalone_piano:
                raise
            issues[key]='DuET 对齐制谱失败，未回退旧谱。'
            (folder/analysis_key(key,spec['program'])/'aligned-rejected.txt').write_text(str(exc),encoding='utf-8')
            continue
        parts.append((key,tree,labels))
    if not standalone_piano or (required and set(required)<=set(derived)):
        title=doc['title']+(' · DuET' if standalone_piano else '')
        parts.append(('Ensemble',merge([p[1] for p in parts],title), [l for p in parts for l in p[2]]))
    elif standalone_piano:
        issues['Ensemble']='有分轨未通过 DuET 对齐，未发布缺轨或旧谱总谱。'
    # Keep validated XML independently of the optional native renderer.
    files = {}
    for key,tree,labels in parts:
        dest=folder/key
        dest.mkdir()
        xml=dest/(key+'.musicxml')
        ET.indent(tree)
        tree.write(xml,encoding='utf-8',xml_declaration=True)
        ET.parse(xml)
        files[key] = (xml, labels)
    pages.update({key: [] for key in files})
    for key, (xml, labels) in files.items():
        if standalone_piano:
            pages[key]=duet.render_aligned_preview(xml)
        else:
            try:
                pages[key]=duet.render_musicxml(xml)
            except (OSError, ValueError, RuntimeError):
                continue
        midi = xml.with_suffix('.mid')
        try:
            duet.run_process([duet.MUSESCORE,'-o',midi,xml])
            duet.label_midi(midi,key,len(doc['beats'])-2+duet.notation_tail(doc['clock']) if doc.get('clock') else len(doc['beats'])-1,labels=labels,meter_doc=doc)
        except (OSError, ValueError, RuntimeError) as exc:
            if standalone_piano:
                (xml.parent/'aligned-midi-error.txt').write_text(str(exc),encoding='utf-8')
            # A partially generated or unlabelled MIDI must not appear available.
            midi.unlink(missing_ok=True)
    return pages,issues


def solo_key(source):
    return SOLO_PREFIX + source


def is_standalone(key):
    return key.startswith(SOLO_PREFIX)


def piano_rows(source,label,pages,issues):
    key=solo_key(source)
    return ([dict(key=key,label=label+' · DuET 独立谱',ready=True,status=issues.get(key,''))]
            if key in pages else [])


def analysis_key(source,program):
    return solo_key(source) if program==0 else 'DuET-guide-'+source


def derive_duet_part(pages, issues, folder, doc, source, notes, pedals, *, program):
    """Apply DuET separately to the isolated stem's note events using a piano-format guide."""
    import json
    from . import duet_alignment, duet_notation
    from .workspace_score import _render_preview, write_duet_draft

    key=analysis_key(source,program)
    dest=(folder/key).resolve()
    dest.mkdir()
    path=dest/(key+'.musicxml')
    analysis=dict(schema_version='1.0',piece_id=doc['candidate'],version_id='isolated-guide',source_key=source,
                  duration_seconds=doc['beats'][-1]-doc['beats'][0],
                  notes=[dict(n,program=0,track=0,origin='audio_transcription') for n in notes],
                  pedals=[dict(p,track=0) for p in pedals])
    try:
        notice=write_duet_draft(analysis,path)
        # Give the exported score its real source, not a generic "performance" or provider name.
        tree=ET.parse(path)
        title=tree.find('work/work-title')
        if title is not None:
            title.text=doc['title']+' · 独立钢琴谱 · DuET'
            tree.write(path,encoding='utf-8',xml_declaration=True)
        if program==0:
            rendered=_render_preview(path,notice,True)
    except duet_notation.GENERATION_ERRORS as exc:
        issues[source]='此分轨 DuET 不可用，未发布旧谱。'
        (dest/'duet-rejected.txt').write_text(str(exc),encoding='utf-8')
        return None
    if program==0:
        issues[key]=notice+'独立奏谱保留 DuET 原生小节。'
        pages[key]=rendered
    try:
        aligned, aligned_pedal, quality=duet_alignment.project(path,notes,analysis['duration_seconds'])
    except duet_notation.GENERATION_ERRORS as exc:
        issues[source]='DuET 对齐质检未通过，未回退旧谱。'
        (dest/'aligned-rejected.txt').write_text(str(exc),encoding='utf-8')
        return None
    quality.update(instrument_program=program)
    (dest/'aligned-quality.json').write_text(json.dumps(quality,indent=2),encoding='utf-8')
    if program!=0:
        # The guide's model pitches/timing survive; its piano instrumentation,
        # hand split and CC64 have no meaning for the real non-piano track.
        aligned=[dict(n,duet_staff=1) for n in aligned]
        aligned_pedal=[]
    issues[source]='DuET 记谱投影到共同拍点，保留此分轨乐器。'
    return aligned,aligned_pedal


def check_aligned_attack_parity(tree, notes):
    from collections import Counter
    from .duet_alignment import _STEPS
    actual=Counter()
    for node in tree.findall('.//part/measure/note[pitch]'):
        if any(t.get('type')=='stop' for t in node.findall('tie')):
            continue
        pitch=node.find('pitch')
        p=12*(int(pitch.findtext('octave'))+1)+_STEPS[pitch.findtext('step')]+int(pitch.findtext('alter','0'))
        actual[p,int(node.findtext('staff','1'))]+=1
    if actual != Counter((n['pitch'],n['duet_staff']) for n in notes):
        raise ValueError('共享网格未保留 DuET 全部起音和谱表。')
