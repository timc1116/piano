"""Candidate-bound multi-part score from independently verified isolated stems."""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import xml.etree.ElementTree as ET

from . import duet_review as duet
from .windows_data import portable

SCHEMA = 'candidate-stems-v1'
SOLO_PREFIX = 'Standalone-Piano-'
PERCUSSION_CHANNEL = 10


def _key(track_id):
    return 'Track-' + sha256(track_id.encode('utf8')).hexdigest()[:24]


def _path(root, value):
    # Reject this input when not isinstance(value, str) or not value.strip().
    if not isinstance(value,str) or not value.strip():
        raise ValueError('分轨文件路径无效。')
    return str((root/value).resolve())


def candidate_identity(row):
    return row.get('songId') or ('local-wav:'+row['id'])


def bind_tracks(doc, row, root):
    if not (doc.get('candidate')==row['id'] and doc.get('song') and doc['song']==candidate_identity(row)):
        raise ValueError('分轨资料与当前候选不一致。')
    # Check file on duet.
    duet.check_file(row['path'], row['id'], 'Cover')
    # Evaluate the condition for pending.
    pending=doc.get('timing_pending') is True and doc.get('beats')==[] and doc.get('meter') is None
    clock=None
    # Handle the case where pending.
    if pending:
        beats,meter=[],None
    elif "clock" in doc:
        from .candidate_beat_review import validate_profile
        # Use validate profile to compute checked.
        checked=validate_profile(row,doc)
        beats,meter,clock=checked["beats"],checked["meter"],checked["clock"]
    else:
        # Use score beats on duet to compute beats.
        beats = duet.score_beats(doc['beats'])
        meter = doc['meter']
        if (type(meter) is not int or meter not in (2,3,4,5,6,7,8,9,10,11,12)
                or (len(beats)-1)%meter or beats[0]!=0 or abs(beats[-1]-row['duration'])>.15):
            raise ValueError('拍点、小节或时长与候选不一致。')
    if not isinstance(doc.get('title'),str) or not doc['title'].strip():
        raise ValueError('分轨资料缺少作品标题。')
    # Look up 'tracks' on doc for source.
    source = doc.get('tracks')
    # Reject this input when not isinstance(source, list) or not source or len(source) > 15.
    if not isinstance(source,list) or not source or len(source)>15:
        raise ValueError('分轨资料应包含 1–15 条分轨。')
    specs = {}
    # Process entry from source.
    for entry in source:
        # Assemble the tuple for track id, label.
        track_id, label = entry.get('id'),entry.get('label')
        if (not isinstance(track_id,str) or not track_id.strip() or track_id in specs
                or not isinstance(label,str) or not label.strip()):
            raise ValueError('分轨编号必须唯一，乐器名不能为空。')
        # Look up 'program' on entry for program.
        program = entry.get('program')
        # Look up 'kind' on entry for kind.
        kind = entry.get('kind','isolated')
        # Reject this input when kind not in ('isolated', 'combined', 'empty', 'missing').
        if kind not in ('isolated','combined','empty','missing'):
            raise ValueError('未知分轨类型。')
        if kind=='isolated' and (type(program) is not int or not 0<=program<128):
            raise ValueError('独立分轨需要明确的 MIDI 乐器编号。')
        # Snapshot spec as a dict.
        spec = dict(id=track_id,key=_key(track_id),label=label,kind=kind,program=program)
        # Handle the case where entry.get('review') in STATUS.
        if entry.get('review') in STATUS:
            spec['binding_issue']=entry['review']
        # Process path key, hash key from (('path', 'sha256'), ('midi', 'midi_sha256')).
        for path_key,hash_key in (('path','sha256'),('midi','midi_sha256')):
            # Handle the case where entry.get(path_key).
            if entry.get(path_key):
                # Use path to compute path.
                path = _path(root,entry[path_key])
                # Reject this input when not entry.get(hash_key).
                if not entry.get(hash_key):
                    raise ValueError('分轨或 MIDI 缺少校验指纹。')
                spec[path_key] = path
                spec[hash_key] = entry[hash_key]
                # Handle the case where Path(path).is_file() and kind == 'isolated'.
                if Path(path).is_file() and kind=='isolated':
                    try:
                        # Check file on duet.
                        duet.check_file(path,spec[hash_key],label)
                    except (ValueError, OSError):
                        spec['binding_issue']='unreadable'
        specs[track_id]=spec
    # Collect the selected entries as channels.
    channels=[c for c in range(1,17) if c!=PERCUSSION_CHANNEL]
    # Process ident, channel from zip(sorted(specs), channels).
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
    # Exit early when spec.get('binding_issue').
    if spec.get('binding_issue'):
        return spec['binding_issue']
    # Exit early when spec['kind'] != 'isolated'.
    if spec['kind']!='isolated':
        return spec['kind']
    # Exit early when not spec.get('path') or not Path(spec['path']).is_file().
    if not spec.get('path') or not Path(spec['path']).is_file():
        return 'missing'
    # Exit early when spec.get('midi').
    if spec.get('midi'):
        return '' if Path(spec['midi']).is_file() else 'missing'
    return '' if spec['program'] in (0,40) else 'unsupported'


# Build the UI rows from rendered parts and their reported issues.
def score_rows(doc, pages, issues, *, duet_only=False):
    # Snapshot tracks as a list.
    tracks = list(doc['tracks'].values())
    # Index the selected entries as counts.
    counts = {t['label']:sum(o['label']==t['label'] for o in tracks) for t in tracks}
    rows=[dict(key='Ensemble',label='总谱',ready=True,status=issues.get('Ensemble','各分轨经 DuET 记谱，并对齐共同拍点。'))]
    # Process spec from tracks.
    for spec in tracks:
        label = spec['label']
        # Handle the case where counts[label] > 1.
        if counts[label]>1:
            # Accumulate label for this step.
            label += ' · ' + spec['id']
        # Use readiness to compute precheck.
        precheck = readiness(spec)
        # Evaluate the condition for issue.
        issue = precheck or issues.get(spec['key'],'')
        # Look up issue on status for status.
        status = STATUS.get(issue,'')
        # Handle the case where spec['program'] == 0.
        if spec['program']==0:
            # Merge these entries into rows.
            rows.extend(piano_rows(spec['key'],label,pages,issues))
            label += ' · DuET 对齐总谱'
            status = status or issues.get(spec['key'],issues.get(solo_key(spec['key']),''))
            # Handle the case where no status.
            if not status:
                status = 'DuET 钢琴声部，对齐共同拍点。'
        elif duet_only:
            label += ' · DuET'
            status = status or issues.get(spec['key'],'DuET 记谱；乐器保持原分轨设置。')
        # Collect this entry in rows.
        rows.append(dict(key=spec['key'],label=label,ready=not precheck,reason=precheck,status=status))
    return rows


def _events(doc, spec, folder):
    import pretty_midi
    # Assemble the tuple for left, right.
    left,right=doc['beats'][0],doc['beats'][-1]
    # Check file on duet.
    duet.check_file(spec['path'],spec['sha256'],spec['label'])
    # Prepare info for this step.
    info=duet.sf.info(spec['path'])
    # Exit early when not info.frames.
    if not info.frames:
        return [],[]
    # Reject this input when abs(info.duration - right) > 0.15.
    if abs(info.duration-right)>.15:
        raise ValueError('分轨时长与候选不一致。')
    # Handle the case where spec.get('midi').
    if spec.get('midi'):
        # Check file on duet.
        duet.check_file(spec['midi'],spec['midi_sha256'],spec['label']+' MIDI')
        # Use pretty midi on pretty midi to compute data.
        data=pretty_midi.PrettyMIDI(spec['midi'])
        # Collect the selected entries as tracks.
        tracks=[i for i in data.instruments if not i.is_drum and i.notes]
        # Exit early when no tracks.
        if not tracks:
            return [],[]
        # Reject this input when len(tracks) != 1 or tracks[0].program != spec['program'].
        if len(tracks)!=1 or tracks[0].program!=spec['program']:
            raise ValueError('识别结果不是单一指定乐器。')
        # Collect the selected entries as notes.
        notes=[(n.start,n.end,n.pitch,n.velocity) for n in tracks[0].notes]
        # Handle the case where spec['program'] == 0.
        if spec['program']==0:
            # Order the entries for sustain.
            sustain=sorted((c.time,c.value) for c in tracks[0].control_changes if c.number==64)
            return duet.piano_notation_events((notes,sustain),left,right)
        return duet.clipped(notes,left,right,.0),[]
    # Exit early when spec['program'] == 0.
    if spec['program']==0:
        return duet.piano_part(dict(doc,tracks={'piano':spec}),folder)
    # Exit early when spec['program'] == 40.
    if spec['program']==40:
        return duet.violin_part(dict(doc,tracks={'violin':spec}))
    return [],[]


# Combine independently validated parts into one MusicXML ensemble score.
def merge(trees, title):
    # Build the result shell without cloning the first score's entire part
    # only to discard that copy. Each input part is copied once below.
    first=trees[0].getroot()
    # Use element on et to compute root.
    root=ET.Element(first.tag, first.attrib)
    root.text,root.tail=first.text,first.tail
    # Merge these entries into root.
    root.extend(deepcopy(child) for child in first if child.tag!='part')
    # Use element tree on et to compute result.
    result=ET.ElementTree(root)
    # Combine the values for text.
    result.find('work/work-title').text=title+' · 合奏'
    # Rebuild the part list to reflect the instruments included in this export.
    listing=result.find('part-list')
    # Remove on listing.
    listing.remove(listing.find('score-part'))
    href='{http://www.w3.org/1999/xlink}href'
    # Process i, tree from enumerate(trees).
    for i,tree in enumerate(trees):
        # Use deepcopy to compute header.
        header=deepcopy(tree.find('part-list/score-part'))
        # Use deepcopy to compute part.
        part=deepcopy(tree.find('part'))
        # Record old and new note IDs for local references in this part.
        names={}
        # Process note from part.iter('note').
        for note in part.iter('note'):
            # Handle the case where note.get('id').
            if note.get('id'):
                # Look up 'id' on note for old.
                old=note.get('id')
                # Prefix the note ID with its part ID so it is unique across the full score.
                new=part.get('id')+'-'+old
                # Set on note.
                note.set('id',new)
                names[old]=new
        # Process node from part.iter().
        for node in part.iter():
            # Look up href on node for ref.
            ref=node.get(href,'')
            # Handle the case where ref.startswith('#') and ref[1:] in names.
            if ref.startswith('#') and ref[1:] in names:
                # Redirect local links to the renamed note in the copied part.
                node.set(href,'#'+names[ref[1:]])
        # Keep a single tempo lane from the first instrument in the shared score.
        if i:
            # Process measure from part.findall('measure').
            for measure in part.findall('measure'):
                # Process direction from measure.findall('direction').
                for direction in measure.findall('direction'):
                    # Handle the case where direction.find('sound[@tempo]') is not None.
                    if direction.find('sound[@tempo]') is not None:
                        # Remove on measure.
                        measure.remove(direction)
        # Collect header in listing.
        listing.append(header)
        # Collect part in root.
        root.append(part)
    return result


# Generate all requested parts on one clock and publish only valid score files.
def generate_parts(doc, folder, *, standalone_piano=False):
    # Reject this input when doc.get('timing_pending').
    if doc.get('timing_pending'):
        raise ValueError('分轨已保存，确认节拍后才能出谱。')
    # Mkdir on folder.
    folder.mkdir()
    parts=[]
    pages={}
    issues={}
    # Identify isolated instruments that must all pass before the DuET ensemble is available.
    required=[t['key'] for t in doc['tracks'].values() if t['kind']=='isolated']
    derived=[]
    # Process spec from doc['tracks'].values().
    for spec in doc['tracks'].values():
        key=spec['key']
        # Use readiness to compute issue.
        issue=readiness(spec)
        # Handle the case where no issue.
        if not issue:
            try:
                # Use events to compute notes, pedals.
                notes,pedals=_events(doc,spec,folder/(key+'-analysis'))
                # Handle the case where no notes.
                if not notes:
                    issue='no_notes'
            except (ValueError, OSError, RuntimeError):
                issue='unreadable'
        # Handle the case where issue.
        if issue:
            issues[key]=issue
            continue
        # Handle the case where standalone_piano.
        if standalone_piano:
            # Derive this part from DuET and use its aligned events rather than the legacy score.
            replacement = derive_duet_part(pages,issues,folder,doc,key,notes,pedals,program=spec['program'])
            # Handle a missing replacement.
            if replacement is None:
                continue
            notes,pedals=replacement
        labels=[spec['label']+' · '+spec['id']]
        # Handle the case where spec['program'] == 0.
        if spec['program']==0:
            labels=[labels[0]+' RH',labels[0]+' LH']
        try:
            # Engrave each verified part against the shared meter and beat grid.
            tree=duet.engrave(key,notes,pedals,doc,folder,spec=spec)
            # Handle the case where standalone_piano.
            if standalone_piano:
                # Check that engraving preserved the DuET attacks before publishing the part.
                check_aligned_attack_parity(tree,notes)
                tree.find('work/work-title').text += ' · DuET 对齐'
                # Collect key in derived.
                derived.append(key)
        except (ValueError, KeyError, OSError, RuntimeError, ET.ParseError) as exc:
            # Reject this input when no standalone piano.
            if not standalone_piano:
                raise
            issues[key]='DuET 对齐制谱失败，未回退旧谱。'
            # Write text.
            (folder/analysis_key(key,spec['program'])/'aligned-rejected.txt').write_text(str(exc),encoding='utf-8')
            continue
        # Collect key, tree, labels in parts.
        parts.append((key,tree,labels))
    if not standalone_piano or (required and set(required)<=set(derived)):
        # Combine the values for title.
        title=doc['title']+(' · DuET' if standalone_piano else '')
        # Collect 'Ensemble', ,  in parts.
        parts.append(('Ensemble',merge([p[1] for p in parts],title), [l for p in parts for l in p[2]]))
    elif standalone_piano:
        issues['Ensemble']='有分轨未通过 DuET 对齐，未发布缺轨或旧谱总谱。'
    # Keep validated XML independently of the optional native renderer.
    files = {}
    # Process key, tree, labels from parts.
    for key,tree,labels in parts:
        # Divide to calculate dest.
        dest=folder/key
        # Mkdir on dest.
        dest.mkdir()
        # Divide to calculate xml.
        xml=dest/(key+'.musicxml')
        # Indent on et.
        ET.indent(tree)
        # Write each MusicXML part before running optional preview or MIDI tools.
        tree.write(xml,encoding='utf-8',xml_declaration=True)
        # Parse the saved file once to catch invalid XML before exposing it for export.
        ET.parse(xml)
        files[key] = (xml, labels)
    # Merge these entries into pages.
    pages.update({key: [] for key in files})
    # Process key, xml, labels from files.items().
    for key, (xml, labels) in files.items():
        # Handle the case where standalone_piano.
        if standalone_piano:
            # Use render aligned preview on duet to compute pages[key].
            pages[key]=duet.render_aligned_preview(xml)
        else:
            try:
                # Use render musicxml on duet to compute pages[key].
                pages[key]=duet.render_musicxml(xml)
            except (OSError, ValueError, RuntimeError):
                continue
        # Portable previews and XML exports work without a host notation editor.
        if portable():
            continue
        midi = xml.with_suffix('.mid')
        try:
            # Run process on duet.
            duet.run_process([duet.MUSESCORE,'-o',midi,xml])
            # Label midi on duet.
            duet.label_midi(midi,key,len(doc['beats'])-2+duet.notation_tail(doc['clock']) if doc.get('clock') else len(doc['beats'])-1,labels=labels,meter_doc=doc)
        except (OSError, ValueError, RuntimeError) as exc:
            # Handle the case where standalone_piano.
            if standalone_piano:
                # Write text.
                (xml.parent/'aligned-midi-error.txt').write_text(str(exc),encoding='utf-8')
            # A partially generated or unlabelled MIDI must not appear available.
            midi.unlink(missing_ok=True)
    return pages,issues


def solo_key(source):
    return SOLO_PREFIX + source


def is_standalone(key):
    return key.startswith(SOLO_PREFIX)


def piano_rows(source,label,pages,issues):
    # Use solo key to compute key.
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

    # Use analysis key to compute key.
    key=analysis_key(source,program)
    # Use resolve on folder / key to compute dest.
    dest=(folder/key).resolve()
    # Mkdir on dest.
    dest.mkdir()
    # Divide to calculate path.
    path=dest/(key+'.musicxml')
    # Snapshot analysis as a dict.
    analysis=dict(schema_version='1.0',piece_id=doc['candidate'],version_id='isolated-guide',source_key=source,
                  duration_seconds=doc['beats'][-1]-doc['beats'][0],
                  notes=[dict(n,program=0,track=0,origin='audio_transcription') for n in notes],
                  pedals=[dict(p,track=0) for p in pedals])
    try:
        # Use write duet draft to compute notice.
        notice=write_duet_draft(analysis,path)
        # Give the exported score its real source, not a generic "performance" or provider name.
        tree=ET.parse(path)
        # Look up 'work/work-title' on tree for title.
        title=tree.find('work/work-title')
        # Use the available title.
        if title is not None:
            # Combine the values for text.
            title.text=doc['title']+' · 独立钢琴谱 · DuET'
            # Write on tree.
            tree.write(path,encoding='utf-8',xml_declaration=True)
        # Handle the case where program == 0.
        if program==0:
            # Use render preview to compute rendered.
            rendered=_render_preview(path,notice,True)
    except duet_notation.GENERATION_ERRORS as exc:
        issues[source]='此分轨 DuET 不可用，未发布旧谱。'
        # Write text.
        (dest/'duet-rejected.txt').write_text(str(exc),encoding='utf-8')
        return None
    # Handle the case where program == 0.
    if program==0:
        # Combine the values for issues[key].
        issues[key]=notice+'独立奏谱保留 DuET 原生小节。'
        pages[key]=rendered
    try:
        # Use project on duet alignment to compute aligned, aligned pedal, quality.
        aligned, aligned_pedal, quality=duet_alignment.project(path,notes,analysis['duration_seconds'])
    except duet_notation.GENERATION_ERRORS as exc:
        issues[source]='DuET 对齐质检未通过，未回退旧谱。'
        # Write text.
        (dest/'aligned-rejected.txt').write_text(str(exc),encoding='utf-8')
        return None
    # Merge these entries into quality.
    quality.update(instrument_program=program)
    # Write text.
    (dest/'aligned-quality.json').write_text(json.dumps(quality,indent=2),encoding='utf-8')
    # Handle the case where program != 0.
    if program!=0:
        # The guide's model pitches/timing survive; its piano instrumentation,
        # hand split and CC64 have no meaning for the real non-piano track.
        aligned=[dict(n,duet_staff=1) for n in aligned]
        aligned_pedal=[]
    issues[source]='DuET 记谱投影到共同拍点，保留此分轨乐器。'
    return aligned,aligned_pedal


# Compare engraved pitch/onset counts to the aligned attacks expected from DuET.
def check_aligned_attack_parity(tree, notes):
    from collections import Counter
    from .duet_alignment import _STEPS
    # Use counter to compute actual.
    actual=Counter()
    # Process node from tree.findall('.//part/measure/note[pitch]').
    for node in tree.findall('.//part/measure/note[pitch]'):
        # Skip this entry when any((t.get('type') == 'stop' for t in node.findall('tie'))).
        if any(t.get('type')=='stop' for t in node.findall('tie')):
            continue
        # Look up 'pitch' on node for pitch.
        pitch=node.find('pitch')
        # Combine the values for p.
        p=12*(int(pitch.findtext('octave'))+1)+_STEPS[pitch.findtext('step')]+int(pitch.findtext('alter','0'))
        actual[p,int(node.findtext('staff','1'))]+=1
    if actual != Counter((n['pitch'],n['duet_staff']) for n in notes):
        raise ValueError('共享网格未保留 DuET 全部起音和谱表。')
