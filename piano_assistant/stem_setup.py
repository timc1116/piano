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
    # Use sha256 to compute h.
    h=sha256()
    # Keep open on path scoped to this block.
    with path.open('rb') as stream:
        # Process chunk from iter(lambda : stream.read(1024 * 1024), b'').
        for chunk in iter(lambda:stream.read(1024*1024),b''):
            # Merge these entries into h.
            h.update(chunk)
    return h.hexdigest()


def grid_for(row, doc, project, external):
    # Handle the case where external.
    if external:
        # Use loads on json to compute grid.
        grid=json.loads(Path(external).read_text('utf8'))
        # Reject this input when not isinstance(grid, dict) or grid.get('candidate') != row['id'].
        if not isinstance(grid,dict) or grid.get('candidate') != row['id']:
            raise ValueError('拍点文件不属于所选候选。')
        if grid.get('song') and grid['song'] != score.candidate_identity(row):
            raise ValueError('拍点文件不属于所选候选。')
        # Look up 'meter' on grid for meter.
        meter=grid.get('meter')
        # Handle the case where meter is None and doc and (doc.get('candidate') == row['id']).
        if meter is None and doc and doc.get('candidate')==row['id']:
            meter=doc['meter']
        # Look up 'beats' on grid for beats.
        beats=grid.get('beats')
        # Look up 'fifths' on grid for fifths.
        fifths=grid.get('fifths',0)
    elif doc and doc.get("candidate")==row["id"] and doc.get("clock"):
        from .candidate_beat_review import validate_profile
        # Use validate profile to compute result.
        result=validate_profile(row,doc)
        return result["beats"],result["meter"],result["fifths"]
    elif doc and doc.get('candidate')==row['id']:
        # Use full score profile on duet to compute profile.
        profile=duet.full_score_profile(doc,project)
        beats,meter,fifths=profile['beats'],profile['meter'],profile.get('fifths',0)
    else:
        raise ValueError('没有已核对的全曲拍点，请选择此候选的拍点文件。')
    # Reject this input when not isinstance(beats, list).
    if not isinstance(beats,list):
        raise ValueError('拍点文件没有有效拍点。')
    # Use score beats on duet to compute beats.
    beats=duet.score_beats(beats)
    if (type(meter) is not int or not 2<=meter<=12
            or beats[0]!=0 or (len(beats)-1)%meter or abs(beats[-1]-row['duration'])>.15
            or type(fifths) is not int or not -7<=fifths<=7):
        raise ValueError('拍点需从零开始、覆盖整小节，并与候选等长。')
    return beats,meter,fifths


def _review(row, duration):
    # Use path to compute audio.
    audio=Path(row.get('path',''))
    # Exit early when audio.suffix.lower() not in AUDIO_TYPES or not audio.is_file().
    if audio.suffix.lower() not in AUDIO_TYPES or not audio.is_file():
        return 'missing',{}
    try:
        # Keep sound file on sf scoped to this block.
        with sf.SoundFile(audio) as f:
            frames,rate=f.frames,f.samplerate
            if not frames or not any(np.any(block) for block in f.blocks(blocksize=65536)):
                return 'empty',{}
        assets={'path':str(audio.resolve()),'sha256':digest(audio)}
    except (ValueError,RuntimeError,OSError):
        return 'unreadable',{}
    # Exit early when abs(frames / rate - duration) > 0.15.
    if abs(frames/rate-duration)>.15:
        return 'duration',assets
    # Exit early when row['kind'] == 'combined'.
    if row['kind']=='combined':
        return 'combined',assets
    # Use path to compute midi.
    midi=Path(row.get('midi',''))
    # Exit early when midi.suffix.lower() not in MIDI_TYPES or not midi.is_file().
    if midi.suffix.lower() not in MIDI_TYPES or not midi.is_file():
        return ('midi_missing' if row.get('midi') or row['program'] not in (0,40) else 'ready'),assets
    # Normalize assets['midi'] to text.
    assets['midi']=str(midi.resolve())
    try:
        # Use pretty midi on pretty midi to compute data.
        data=pretty_midi.PrettyMIDI(str(midi))
        # Collect the selected entries as voices.
        voices=[i for i in data.instruments if i.notes]
        if (len(voices)!=1 or voices[0].is_drum or voices[0].program!=row['program']
                or data.get_end_time()>duration+.15):
            return 'midi_invalid',assets
        # Use digest to compute assets['midi_sha256'].
        assets['midi_sha256']=digest(midi)
    except (ValueError,OSError,EOFError,RuntimeError):
        return 'midi_invalid',assets
    return 'ready',assets


# Prepare.
def prepare(row, doc, project, settings, *, require_aligned=False):
    # Look up 'grid' on settings for external.
    external=settings.get('grid')
    # Normalize pending to a boolean.
    pending=bool(settings.get('allow_pending') is True and not external)
    try:
        # Use grid for to compute beats, meter, fifths.
        beats,meter,fifths=grid_for(row,doc,project,external)
    except (OSError, ValueError, KeyError, TypeError):
        # Reject this input when no pending.
        if not pending:
            raise
        beats,meter,fifths=[],None,0
    # Choose duration based on beats.
    duration=beats[-1] if beats else row['duration']
    # Reject this input when require_aligned and settings.get('aligned') is not True.
    if require_aligned and settings.get('aligned') is not True:
        raise ValueError('请先确认分轨与候选从同一时间点开始。')
    # Look up 'tracks' on settings for tracks.
    tracks=settings.get('tracks')
    # Reject this input when not isinstance(tracks, list) or not 1 <= len(tracks) <= 15.
    if not isinstance(tracks,list) or not 1<=len(tracks)<=15:
        raise ValueError('请添加 1–15 条分轨。')
    result,issues,seen=[],{},set()
    # Process track from tracks.
    for track in tracks:
        ident,label,kind,program=(track.get(k) for k in ('id','label','kind','program'))
        if (not isinstance(ident,str) or not ident.strip() or ident in seen
                or not isinstance(label,str) or not label.strip() or kind not in ('isolated','combined')
                or type(program) is not int or not 0<=program<=127):
            raise ValueError('请填写分轨名并选择乐器。')
        # Collect ident in seen.
        seen.add(ident)
        # Use review to compute state, assets.
        state,assets=_review(track,duration)
        # Handle the case where assets.get('sha256') == row['id'].
        if assets.get('sha256')==row['id']:
            state,assets='same_mix',{}
        # Choose issues[ident] based on state == 'ready' and (not beats).
        issues[ident]='音频已核对' if state=='ready' and not beats else STATUS[state]
        # Collect this entry in result.
        result.append(dict(id=ident,label=label.strip(),kind=kind,program=program,**assets,
                           **({'review':state} if state!='ready' else {})))
        # Handle the case where state == 'midi_invalid'.
        if state=='midi_invalid':
            # Pop on result[-1].
            result[-1].pop('midi',None)
    # Choose title based on doc and doc.get('candidate') == row['id'].
    title=doc['title'] if doc and doc.get('candidate')==row['id'] else row['label']
    return dict(schema=score.SCHEMA,candidate=row['id'],song=score.candidate_identity(row),
                title=title,meter=meter,beats=beats,fifths=fifths,tracks=result,
                timing_pending=not beats,**({"clock":doc["clock"]} if beats and not external and doc and doc.get("clock") else {})),issues


def audio_usable(track):
    return bool(track.get('path') and track.get('sha256') and
                track.get('review') not in ('duration','unreadable','missing','empty','same_mix'))


def verified_profile(profile):
    return sha256(json.dumps(profile,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode('utf8')).hexdigest()


# Save.
def save(project, row, existing_doc, settings, target):
    # Use resolve on Path(target) to compute target.
    target=Path(target).resolve()
    # Reject this input when target.suffix.lower() != '.piano' or target == project.resolve().
    if target.suffix.lower()!='.piano' or target==project.resolve():
        raise ValueError('请选择新的 .piano 文件名。')
    # Use with suffix on target to compute manifest.
    manifest=target.with_suffix('.candidate-stems.json')
    # Reject this input when target.exists() or manifest.exists().
    if target.exists() or manifest.exists():
        raise FileExistsError('目标已存在，请换一个名称。')
    # Use prepare to compute profile, issues.
    profile,issues=prepare(row,existing_doc,project,settings,require_aligned=True)
    if 'proof' in settings and settings['proof'] != verified_profile(profile):
        raise ValueError('分轨文件或拍点已变化，请重新检查。')
    if not any(audio_usable(item) if profile.get('timing_pending') else 'review' not in item for item in profile['tracks']):
        raise ValueError('没有可用分轨，先修正列表中的问题。')
    # Keep temporary directory scoped to this block.
    with TemporaryDirectory(dir=target.parent) as temp:
        # Divide to calculate staged.
        staged=Path(temp)/'stems.json'
        # Write text on staged.
        staged.write_text(json.dumps(profile,ensure_ascii=False,indent=2),'utf8')
        # Publish new file.
        publish_new_file(staged, manifest)
        try:
            return duet.bind(project,row,manifest,target=target),manifest,issues
        except Exception:
            # Unlink on manifest.
            manifest.unlink()
            raise


def audition_window(path, *, seconds=15.):
    """Return a short original-level range, preferring the first clearly active passage.

    No gain changes or instrument classification. A very quiet track is reported rather
    than silently treating silence as a playback-device problem.
    """
    # Keep sound file on sf scoped to this block.
    with sf.SoundFile(path) as data:
        # Read rate from data.
        rate=data.samplerate
        # Divide to calculate duration.
        duration=data.frames/rate
        if not 0<duration<=600 or not 8000<=rate<=192000 or not 1<=data.channels<=2:
            raise ValueError("unsupported track")
        # Compute level.
        level=10**(-52/20)
        # Take the largest value for width.
        width=max(1,round(rate*.25))
        active_at=None
        last=None
        run=0
        # Process each i, block.
        for i,block in enumerate(data.blocks(blocksize=width,dtype="float32",always_2d=True)):
            # Normalize active to a boolean.
            active=bool(np.sqrt(np.mean(block*block))>=level)
            # Choose run based on active.
            run=run+1 if active else 0
            # Handle the case where active and last is None.
            if active and last is None:
                # Divide to calculate last.
                last=i*width/rate
            # Handle the case where run >= 2.
            if run>=2:
                # Divide to calculate active at.
                active_at=(i-1)*width/rate
                break
        # Handle a missing active at.
        if active_at is None:
            active_at=last
        # Handle a missing active at.
        if active_at is None:
            return None
        # Choose start based on active_at <= 1.0.
        start=0. if active_at<=1. else max(0.,active_at-.25)
        # Choose start based on active_at > duration - 0.5.
        start=min(start,max(0.,duration-min(duration,seconds))) if active_at>duration-.5 else start
        return start,min(duration,start+seconds)
