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
    path = Path(__file__).resolve().parents[1] / '.piano-local' / 'phrase-trial.json'
    try:
        return json.loads(path.read_text('utf8'))
    except FileNotFoundError:
        raise ValueError('未配置本地乐句试听方案。') from None


def verify_music(base, result, feedback=False):
    """Check the actual sounding delta independently of the proposal text."""
    profile = trial_profile()
    pool = profile['pool']
    before = {n['id']:n for n in base['notes']}
    after = {n['id']:n for n in result['notes']}
    removed = before.keys() - after.keys()
    if removed != ({profile['delete']['note_id']} if feedback else set()) or after.keys() - before.keys():
        raise ValueError('选段音符增删超出本轮权限')
    for key in ('pedals','tempo','meter','time_grid','protection','constraints'):
        if result.get(key) != base.get(key):
            raise ValueError('全局演奏或保护条件有变化')
    for ident, n in after.items():
        old = before[ident]
        if n == old:
            continue
        if (ident not in pool or old['pitch'] != pool[ident] or n['pitch'] == old['pitch']
                or any(n.get(k) != old.get(k) for k in ('start','end','track','program','velocity'))
                or not 0 <= n['start'] < n['end'] <= profile['end'] or not 21 <= n['pitch'] <= 108):
            raise ValueError('超出已核低声部或音高修改权限')
        # These are single bass/inner attacks. Check simultaneous lower-hand
        # reach and the separation from the sounding upper line at each attack.
        sounding = [v for v in after.values() if v['start'] < n['end'] and v['end'] > n['start']]
        lower = [v['pitch'] for v in sounding if v['pitch'] <= 59]
        if n['pitch'] > 59 or max(lower)-min(lower) > 12:
            raise ValueError('音区交叉或同时按键超出八度')
    store.validate_midi_export(result)


def batch(path, base, revision, intent, options, feedback=False):
    req = candidate_store.prepare_request(path, intent, revision)
    slots = []
    for strategy, ops in zip(STRATEGIES, options):
        reason = ' '.join(op['reason'] for op in ops) if ops else '本次反馈只需一个针对所选版本的变化。'
        slots.append(dict(strategy=strategy, status='proposed' if ops else 'unavailable', reason=reason,
                          groups=[dict(id='inner', reason=reason, operations=ops)] if ops else []))
    response = dict(version='1', source=req['source'], request_sha256=req['sha256'], candidates=slots)
    checked, pieces = evaluate_response(base, req, response)
    if len(pieces) != sum(bool(ops) for ops in options):
        raise ValueError(str(checked['slots']))
    for piece in pieces.values():
        verify_music(base, piece, feedback)
    call = dict(provider='manual_offline', model=SOURCE, requested_model='offline', usage={},
                elapsed_seconds=0, state='completed')
    candidate_store.save_batch(path, req, response, call, revision)
    return list(pieces.values())


def wave_bytes(piece, folder):
    midi, out = folder/'clip.mid', folder/'clip.wav'
    from .climax_render import resolve_tools
    end = trial_profile()['end']
    write_audition_midi(piece, 0., end, midi)
    exe, font = resolve_tools()
    subprocess.run([str(exe), '-ni','-F',str(out),'-O','s16','-r','44100','-g','0.4',
                    '-R','0','-C','0',str(font),str(midi)],
                   check=True, capture_output=True, timeout=90, creationflags=subprocess.CREATE_NO_WINDOW)
    with wave.open(str(out),'rb') as stream:
        params = stream.getparams()
        frames = stream.readframes(round(end*params.framerate))
    import io
    buf = io.BytesIO()
    with wave.open(buf,'wb') as stream:
        stream.setparams(params)
        stream.writeframes(frames)
    return buf.getvalue()


def add_audio(path, pieces):
    with tempfile.TemporaryDirectory() as folder, sqlite3.connect(path) as db:
        db.execute('CREATE TABLE IF NOT EXISTS qt_phrase_trials (id TEXT PRIMARY KEY, label TEXT, reason TEXT, sha TEXT, wav BLOB)')
        for label, piece, reason in pieces:
            wav = wave_bytes(piece, Path(folder))
            db.execute('INSERT INTO qt_phrase_trials VALUES (?,?,?,?,?)',
                       (piece['version_id'], label, reason, sha256(wav).hexdigest(), wav))


def prepare(path):
    base = store.read_version(path)
    profile = trial_profile()
    interval = dict(start=0., end=profile['end'])
    rec = v3_record()
    pending_v3_voices(base, begin_review(base))
    notes = {n['id']:n for n in base['notes']}
    if any(notes[i]['pitch'] != pitch or i in rec['melody']+rec['uncertain'] for i,pitch in profile['pool'].items()):
        raise ValueError('低声部材料与诊断不符')
    # All IDs outside the small verified pool (including uncertain roles) stay locked.
    plan = dict(version='1', status='user_confirmed', source=source_reference(base), mode='Strict',
                selection=interval, allowed_range=interval, included_notes=[], locked_ranges=[],
                locked_note_ids=sorted(notes.keys()-profile['pool'].keys()))
    rev = store.inspect_project(path)['revision']
    protected = store.protect_project(path, plan, rev)
    base = store.read_version(path)
    pieces = batch(path, base, protected['revision'], profile['why']+' 三拍意图，按秒工作，保留原时序。', profile['options'])
    rows = [('基准', base, profile['why'])]
    for label,p in zip(LABELS,pieces):
        rows.append((label,p,p['candidate']['plan']['slot']['reason']))
    add_audio(path, rows)


def read_trials(db, folder, versions):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='qt_phrase_trials'").fetchone():
        return []
    result = []
    for index,(ident,label,reason,digest,wav) in enumerate(db.execute('SELECT * FROM qt_phrase_trials ORDER BY rowid')):
        if sha256(wav).hexdigest() != digest:
            raise ValueError('试听音频校验失败')
        target = Path(folder)/f'compare-{index}.wav'
        target.write_bytes(wav)
        piece = versions[ident]['piece']
        ids = [op['note_id'] for group in piece.get('candidate',{}).get('plan',{}).get('slot',{}).get('groups',[])
               for op in group['operations']]
        result.append(dict(id=ident,label=label,reason=reason,path=str(target),targets='、'.join(ids)))
    return result


def revise(path, selected, baseline):
    base = store.read_version(path)
    if base['version_id'] != baseline:
        raise ValueError('当前版本已偏离试听基准')
    chosen = store.read_version(path, selected)
    rev = store.inspect_project(path)['revision']
    profile = trial_profile()
    interval = dict(start=0., end=profile['end'])
    feedback = store.save_candidate_feedback(path, selected,'needs_changes', profile['feedback'], interval, rev)
    intent = regeneration_intent(chosen, feedback['feedback'])
    slot = chosen['candidate']['plan']['slot']
    ops = deepcopy(slot['groups'][0]['operations'])
    if any(op['op'] != 'update' for op in ops):
        raise ValueError('此候选已经依据测试反馈修改')
    ops.append(profile['delete'])
    options = [ops if s==slot['strategy'] else [] for s in STRATEGIES]
    piece, = batch(path,base,feedback['revision'],intent,options,True)
    label = LABELS[STRATEGIES.index(slot['strategy'])]+'·测试疏版'
    add_audio(path, [(label,piece,piece['candidate']['plan']['slot']['reason'])])


def publish(source, target, operation, grid_source=None):
    """Work on a private snapshot and exclusively publish only a complete archive."""
    target = Path(target)
    if target.suffix.lower() != '.piano' or target.exists():
        raise ValueError('请另选尚不存在的 .piano 文件')
    with tempfile.TemporaryDirectory(dir=target.parent) as folder:
        work = Path(folder)/'trial.piano'
        snapshot(source, work)
        operation(work)
        store.inspect_project(work)
        publish_archive(work, target, grid_source)
    return target
