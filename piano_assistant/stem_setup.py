"""Prepare a verified local stem manifest without asking users to author JSON."""
from hashlib import sha256
import json
import math
import os
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import pretty_midi
import soundfile as sf

from .atomic_publish import publish_new_file
from . import candidate_score as score, duet_review as duet

AUDIO_TYPES = ('.wav','.wave')
MIDI_TYPES = ('.mid','.midi')
STATUS = {
    'ready': '可出谱', 'missing': '请选择可读取的 WAV',
    'empty': '没有声音，请更换分轨', 'combined': '合轨只试听，不出单乐器谱',
    'duration': '长度与候选不匹配，请换同版分轨',
    'midi_missing': '此乐器需要对应的 MIDI',
    'midi_invalid': 'MIDI 无音符、乐器不符或超出范围',
    'unreadable': '无法读取分轨，请检查文件',
    'same_mix': '这是候选混音，请选择独立分轨',
}


def digest(path):
    h=sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda:stream.read(1024*1024),b''):
            h.update(chunk)
    return h.hexdigest()


def grid_for(row, doc, project, external):
    if external:
        grid=json.loads(Path(external).read_text('utf8'))
        if not isinstance(grid,dict) or grid.get('candidate') != row['id']:
            raise ValueError('拍点文件不属于所选候选。')
        if grid.get('song') and grid['song'] != score.candidate_identity(row):
            raise ValueError('拍点文件不属于所选候选。')
        meter=grid.get('meter')
        if meter is None and doc and doc.get('candidate')==row['id']:
            meter=doc['meter']
        beats=grid.get('beats')
        fifths=grid.get('fifths',0)
    elif doc and doc.get("candidate")==row["id"] and doc.get("clock"):
        from .candidate_beat_review import validate_profile
        result=validate_profile(row,doc)
        return result["beats"],result["meter"],result["fifths"]
    elif doc and doc.get('candidate')==row['id']:
        profile=duet.full_score_profile(doc,project)
        beats,meter,fifths=profile['beats'],profile['meter'],profile.get('fifths',0)
    else:
        raise ValueError('没有已核对的全曲拍点，请选择此候选的拍点文件。')
    if not isinstance(beats,list):
        raise ValueError('拍点文件没有有效拍点。')
    beats=duet.score_beats(beats)
    if (type(meter) is not int or not 2<=meter<=12
            or beats[0]!=0 or (len(beats)-1)%meter or abs(beats[-1]-row['duration'])>.15
            or type(fifths) is not int or not -7<=fifths<=7):
        raise ValueError('拍点需从零开始、覆盖整小节，并与候选等长。')
    return beats,meter,fifths


def _review(row, duration):
    audio=Path(row.get('path',''))
    if audio.suffix.lower() not in AUDIO_TYPES or not audio.is_file():
        return 'missing',{}
    try:
        with sf.SoundFile(audio) as f:
            frames,rate=f.frames,f.samplerate
            if not frames or not any(np.any(block) for block in f.blocks(blocksize=65536)):
                return 'empty',{}
        assets={'path':str(audio.resolve()),'sha256':digest(audio)}
    except (ValueError,RuntimeError,OSError):
        return 'unreadable',{}
    if abs(frames/rate-duration)>.15:
        return 'duration',assets
    if row['kind']=='combined':
        return 'combined',assets
    midi=Path(row.get('midi',''))
    if midi.suffix.lower() not in MIDI_TYPES or not midi.is_file():
        return ('midi_missing' if row.get('midi') or row['program'] not in (0,40) else 'ready'),assets
    assets['midi']=str(midi.resolve())
    try:
        data=pretty_midi.PrettyMIDI(str(midi))
        voices=[i for i in data.instruments if i.notes]
        if (len(voices)!=1 or voices[0].is_drum or voices[0].program!=row['program']
                or data.get_end_time()>duration+.15):
            return 'midi_invalid',assets
        assets['midi_sha256']=digest(midi)
    except (ValueError,OSError,EOFError,RuntimeError):
        return 'midi_invalid',assets
    return 'ready',assets


def prepare(row, doc, project, settings, *, require_aligned=False):
    external=settings.get('grid')
    pending=bool(settings.get('allow_pending') is True and not external)
    try:
        beats,meter,fifths=grid_for(row,doc,project,external)
    except (OSError, ValueError, KeyError, TypeError):
        if not pending:
            raise
        beats,meter,fifths=[],None,0
    duration=beats[-1] if beats else row['duration']
    if require_aligned and settings.get('aligned') is not True:
        raise ValueError('请先确认分轨与候选从同一时间点开始。')
    tracks=settings.get('tracks')
    if not isinstance(tracks,list) or not 1<=len(tracks)<=15:
        raise ValueError('请添加 1–15 条分轨。')
    result,issues,seen=[],{},set()
    for track in tracks:
        ident,label,kind,program=(track.get(k) for k in ('id','label','kind','program'))
        if (not isinstance(ident,str) or not ident.strip() or ident in seen
                or not isinstance(label,str) or not label.strip() or kind not in ('isolated','combined')
                or type(program) is not int or not 0<=program<=127):
            raise ValueError('请填写分轨名并选择乐器。')
        seen.add(ident)
        state,assets=_review(track,duration)
        if assets.get('sha256')==row['id']:
            state,assets='same_mix',{}
        issues[ident]='音频已核对' if state=='ready' and not beats else STATUS[state]
        result.append(dict(id=ident,label=label.strip(),kind=kind,program=program,**assets,
                           **({'review':state} if state!='ready' else {})))
        if state=='midi_invalid':
            result[-1].pop('midi',None)
    title=doc['title'] if doc and doc.get('candidate')==row['id'] else row['label']
    return dict(schema=score.SCHEMA,candidate=row['id'],song=score.candidate_identity(row),
                title=title,meter=meter,beats=beats,fifths=fifths,tracks=result,
                timing_pending=not beats,**({"clock":doc["clock"]} if beats and not external and doc and doc.get("clock") else {})),issues


def audio_usable(track):
    return bool(track.get('path') and track.get('sha256') and
                track.get('review') not in ('duration','unreadable','missing','empty','same_mix'))


def verified_profile(profile):
    return sha256(json.dumps(profile,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode('utf8')).hexdigest()


def save(project, row, existing_doc, settings, target):
    target=Path(target).resolve()
    if target.suffix.lower()!='.piano' or target==project.resolve():
        raise ValueError('请选择新的 .piano 文件名。')
    manifest=target.with_suffix('.candidate-stems.json')
    if target.exists() or manifest.exists():
        raise FileExistsError('目标已存在，请换一个名称。')
    profile,issues=prepare(row,existing_doc,project,settings,require_aligned=True)
    if 'proof' in settings and settings['proof'] != verified_profile(profile):
        raise ValueError('分轨文件或拍点已变化，请重新检查。')
    if not any(audio_usable(item) if profile.get('timing_pending') else 'review' not in item for item in profile['tracks']):
        raise ValueError('没有可用分轨，先修正列表中的问题。')
    with TemporaryDirectory(dir=target.parent) as temp:
        staged=Path(temp)/'stems.json'
        staged.write_text(json.dumps(profile,ensure_ascii=False,indent=2),'utf8')
        publish_new_file(staged, manifest)
        try:
            return duet.bind(project,row,manifest,target=target),manifest,issues
        except Exception:
            manifest.unlink()
            raise


def audition_window(path, *, seconds=15.):
    """Return a short original-level range, preferring the first clearly active passage.

    No gain changes or instrument classification. A very quiet track is reported rather
    than silently treating silence as a playback-device problem.
    """
    with sf.SoundFile(path) as data:
        rate=data.samplerate
        duration=data.frames/rate
        if not 0<duration<=600 or not 8000<=rate<=192000 or not 1<=data.channels<=2:
            raise ValueError("unsupported track")
        level=10**(-52/20)
        width=max(1,round(rate*.25))
        active_at=None
        last=None
        run=0
        for i,block in enumerate(data.blocks(blocksize=width,dtype="float32",always_2d=True)):
            active=bool(np.sqrt(np.mean(block*block))>=level)
            run=run+1 if active else 0
            if active and last is None:
                last=i*width/rate
            if run>=2:
                active_at=(i-1)*width/rate
                break
        if active_at is None:
            active_at=last
        if active_at is None:
            return None
        start=0. if active_at<=1. else max(0.,active_at-.25)
        start=min(start,max(0.,duration-min(duration,seconds))) if active_at>duration-.5 else start
        return start,min(duration,start+seconds)
