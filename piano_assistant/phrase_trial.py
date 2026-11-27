"""Offline musical proposals bound to an optional local listening profile."""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import json
import sqlite3
import subprocess
import tempfile
import wave

from . import candidate_store, project_store as store
from .candidate_adoption import regeneration_intent
from .candidates import STRATEGIES, evaluate_response
from .constraints import source_reference
from .local_notation import v3_record, pending_v3_voices, begin_review
from .playback import write_audition_midi
from .workspace_model import publish_archive, snapshot

LABELS = ('保守', '平衡', '探索')
SOURCE = '本轮助手按真实音符提出的离线方案'


def trial_profile():
    # Divide to calculate path.
    path = Path(__file__).resolve().parents[1] / '.piano-local' / 'phrase-trial.json'
    try:
        return json.loads(path.read_text('utf8'))
    except FileNotFoundError:
        raise ValueError('未配置本地乐句试听方案。') from None


# Verify music.
def verify_music(base, result, feedback=False):
    """Check the actual sounding delta independently of the proposal text."""
    # Use trial profile to compute profile.
    profile = trial_profile()
    # Read pool from profile['pool'].
    pool = profile['pool']
    # Index the selected entries as before.
    before = {n['id']:n for n in base['notes']}
    # Index the selected entries as after.
    after = {n['id']:n for n in result['notes']}
    # Subtract to find removed.
    removed = before.keys() - after.keys()
    if removed != ({profile['delete']['note_id']} if feedback else set()) or after.keys() - before.keys():
        raise ValueError('选段音符增删超出本轮权限')
    # Process each key.
    for key in ('pedals','tempo','meter','time_grid','protection','constraints'):
        # Reject this input when result.get(key) != base.get(key).
        if result.get(key) != base.get(key):
            raise ValueError('全局演奏或保护条件有变化')
    # Process ident, n from after.items().
    for ident, n in after.items():
        old = before[ident]
        # Skip this entry when n == old.
        if n == old:
            continue
        if (ident not in pool or old['pitch'] != pool[ident] or n['pitch'] == old['pitch']
                or any(n.get(k) != old.get(k) for k in ('start','end','track','program','velocity'))
                or not 0 <= n['start'] < n['end'] <= profile['end'] or not 21 <= n['pitch'] <= 108):
            raise ValueError('超出已核低声部或音高修改权限')
        # These are single bass/inner attacks. Check simultaneous lower-hand
        # reach and the separation from the sounding upper line at each attack.
        sounding = [v for v in after.values() if v['start'] < n['end'] and v['end'] > n['start']]
        # Collect the selected entries as lower.
        lower = [v['pitch'] for v in sounding if v['pitch'] <= 59]
        # Reject this input when n['pitch'] > 59 or max(lower) - min(lower) > 12.
        if n['pitch'] > 59 or max(lower)-min(lower) > 12:
            raise ValueError('音区交叉或同时按键超出八度')
    # Validate midi export on store.
    store.validate_midi_export(result)


def batch(path, base, revision, intent, options, feedback=False):
    # Use prepare request on candidate store to compute req.
    req = candidate_store.prepare_request(path, intent, revision)
    slots = []
    # Process strategy, ops from zip(STRATEGIES, options).
    for strategy, ops in zip(STRATEGIES, options):
        # Choose reason based on ops.
        reason = ' '.join(op['reason'] for op in ops) if ops else '本次反馈只需一个针对所选版本的变化。'
        # Collect this entry in slots.
        slots.append(dict(strategy=strategy, status='proposed' if ops else 'unavailable', reason=reason,
                          groups=[dict(id='inner', reason=reason, operations=ops)] if ops else []))
    # Snapshot response as a dict.
    response = dict(version='1', source=req['source'], request_sha256=req['sha256'], candidates=slots)
    # Use evaluate response to compute checked, pieces.
    checked, pieces = evaluate_response(base, req, response)
    # Reject this input when len(pieces) != sum((bool(ops) for ops in options)).
    if len(pieces) != sum(bool(ops) for ops in options):
        raise ValueError(str(checked['slots']))
    # Process piece from pieces.values().
    for piece in pieces.values():
        # Verify music.
        verify_music(base, piece, feedback)
    # Snapshot call as a dict.
    call = dict(provider='manual_offline', model=SOURCE, requested_model='offline', usage={},
                elapsed_seconds=0, state='completed')
    # Save batch on candidate store.
    candidate_store.save_batch(path, req, response, call, revision)
    return list(pieces.values())


def wave_bytes(piece, folder):
    midi, out = folder/'clip.mid', folder/'clip.wav'
    from .climax_render import resolve_tools
    end = trial_profile()['end']
    # Write audition midi.
    write_audition_midi(piece, 0., end, midi)
    # Use resolve tools to compute exe, font.
    exe, font = resolve_tools()
    # Run on subprocess.
    subprocess.run([str(exe), '-ni','-F',str(out),'-O','s16','-r','44100','-g','0.4',
                    '-R','0','-C','0',str(font),str(midi)],
                   check=True, capture_output=True, timeout=90, creationflags=subprocess.CREATE_NO_WINDOW)
    # Keep open on wave scoped to this block.
    with wave.open(str(out),'rb') as stream:
        # Use getparams on stream to compute params.
        params = stream.getparams()
        # Use readframes on stream to compute frames.
        frames = stream.readframes(round(end*params.framerate))
    import io
    # Use bytes io on io to compute buf.
    buf = io.BytesIO()
    # Keep open on wave scoped to this block.
    with wave.open(buf,'wb') as stream:
        # Setparams on stream.
        stream.setparams(params)
        # Writeframes on stream.
        stream.writeframes(frames)
    return buf.getvalue()


def add_audio(path, pieces):
    # Keep temporary directory on tempfile scoped to this block.
    with tempfile.TemporaryDirectory() as folder, sqlite3.connect(path) as db:
        # Execute on db.
        db.execute('CREATE TABLE IF NOT EXISTS qt_phrase_trials (id TEXT PRIMARY KEY, label TEXT, reason TEXT, sha TEXT, wav BLOB)')
        # Process label, piece, reason from pieces.
        for label, piece, reason in pieces:
            # Use wave bytes to compute wav.
            wav = wave_bytes(piece, Path(folder))
            # Execute on db.
            db.execute('INSERT INTO qt_phrase_trials VALUES (?,?,?,?,?)',
                       (piece['version_id'], label, reason, sha256(wav).hexdigest(), wav))


# Prepare.
def prepare(path):
    # Use read version on store to compute base.
    base = store.read_version(path)
    # Use trial profile to compute profile.
    profile = trial_profile()
    # Snapshot interval as a dict.
    interval = dict(start=0., end=profile['end'])
    # Use v3 record to compute rec.
    rec = v3_record()
    # Pending v3 voices.
    pending_v3_voices(base, begin_review(base))
    # Index the selected entries as notes.
    notes = {n['id']:n for n in base['notes']}
    if any(notes[i]['pitch'] != pitch or i in rec['melody']+rec['uncertain'] for i,pitch in profile['pool'].items()):
        raise ValueError('低声部材料与诊断不符')
    # All IDs outside the small verified pool (including uncertain roles) stay locked.
    plan = dict(version='1', status='user_confirmed', source=source_reference(base), mode='Strict',
                selection=interval, allowed_range=interval, included_notes=[], locked_ranges=[],
                locked_note_ids=sorted(notes.keys()-profile['pool'].keys()))
    rev = store.inspect_project(path)['revision']
    # Use protect project on store to compute protected.
    protected = store.protect_project(path, plan, rev)
    # Use read version on store to compute base.
    base = store.read_version(path)
    # Use batch to compute pieces.
    pieces = batch(path, base, protected['revision'], profile['why']+' 三拍意图，按秒工作，保留原时序。', profile['options'])
    rows = [('基准', base, profile['why'])]
    # Process label, p from zip(LABELS, pieces).
    for label,p in zip(LABELS,pieces):
        # Collect this entry in rows.
        rows.append((label,p,p['candidate']['plan']['slot']['reason']))
    # Add audio.
    add_audio(path, rows)


# Read trials.
def read_trials(db, folder, versions):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='qt_phrase_trials'").fetchone():
        return []
    result = []
    # Process each index, ident, label, reason, digest, wav.
    for index,(ident,label,reason,digest,wav) in enumerate(db.execute('SELECT * FROM qt_phrase_trials ORDER BY rowid')):
        # Reject this input when sha256(wav).hexdigest() != digest.
        if sha256(wav).hexdigest() != digest:
            raise ValueError('试听音频校验失败')
        # Divide to calculate target.
        target = Path(folder)/f'compare-{index}.wav'
        # Write bytes on target.
        target.write_bytes(wav)
        piece = versions[ident]['piece']
        # Collect the selected entries as ids.
        ids = [op['note_id'] for group in piece.get('candidate',{}).get('plan',{}).get('slot',{}).get('groups',[])
               for op in group['operations']]
        # Collect this entry in result.
        result.append(dict(id=ident,label=label,reason=reason,path=str(target),targets='、'.join(ids)))
    return result


def revise(path, selected, baseline):
    # Use read version on store to compute base.
    base = store.read_version(path)
    # Reject this input when base['version_id'] != baseline.
    if base['version_id'] != baseline:
        raise ValueError('当前版本已偏离试听基准')
    # Use read version on store to compute chosen.
    chosen = store.read_version(path, selected)
    # Read rev from store.inspect_project(path)['revision'].
    rev = store.inspect_project(path)['revision']
    # Use trial profile to compute profile.
    profile = trial_profile()
    # Snapshot interval as a dict.
    interval = dict(start=0., end=profile['end'])
    # Use save candidate feedback on store to compute feedback.
    feedback = store.save_candidate_feedback(path, selected,'needs_changes', profile['feedback'], interval, rev)
    # Use regeneration intent to compute intent.
    intent = regeneration_intent(chosen, feedback['feedback'])
    slot = chosen['candidate']['plan']['slot']
    # Use deepcopy to compute ops.
    ops = deepcopy(slot['groups'][0]['operations'])
    # Reject this input when any((op['op'] != 'update' for op in ops)).
    if any(op['op'] != 'update' for op in ops):
        raise ValueError('此候选已经依据测试反馈修改')
    # Collect profile['delete'] in ops.
    ops.append(profile['delete'])
    # Collect the selected entries as options.
    options = [ops if s==slot['strategy'] else [] for s in STRATEGIES]
    # Use batch to compute piece.
    piece, = batch(path,base,feedback['revision'],intent,options,True)
    # Combine the values for label.
    label = LABELS[STRATEGIES.index(slot['strategy'])]+'·测试疏版'
    # Add audio.
    add_audio(path, [(label,piece,piece['candidate']['plan']['slot']['reason'])])


# Publish.
def publish(source, target, operation, grid_source=None):
    """Work on a private snapshot and exclusively publish only a complete archive."""
    # Use path to compute target.
    target = Path(target)
    # Reject this input when target.suffix.lower() != '.piano' or target.exists().
    if target.suffix.lower() != '.piano' or target.exists():
        raise ValueError('请另选尚不存在的 .piano 文件')
    # Keep temporary directory on tempfile scoped to this block.
    with tempfile.TemporaryDirectory(dir=target.parent) as folder:
        # Divide to calculate work.
        work = Path(folder)/'trial.piano'
        # Snapshot.
        snapshot(source, work)
        # Operation.
        operation(work)
        # Inspect project on store.
        store.inspect_project(work)
        # Publish archive.
        publish_archive(work, target, grid_source)
    return target
