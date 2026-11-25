"""Local score review, stored separately from the performance in Qt project copies."""
from copy import deepcopy
import json
import math
import os
from pathlib import Path

from . import beat_review
from .constraints import source_reference


def read_review(db):
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='qt_phrase'").fetchone():
        row = db.execute("SELECT document FROM qt_phrase WHERE id=1").fetchone()
        if row:
            return json.loads(row[0])


def write_review(db, review):
    if review is not None:
        db.execute("CREATE TABLE IF NOT EXISTS qt_phrase (id INTEGER PRIMARY KEY, document TEXT NOT NULL)")
        db.execute("INSERT OR REPLACE INTO qt_phrase VALUES (1, ?)", (json.dumps(review, allow_nan=False),))


def blank(piece, beats, melody=(), uncertain=(), accents=()):
    return dict(beats=list(beats), start=0, end=len(beats)-1, bars=[], meter=3, unit=4,
                targets=list(melody), known=list(melody), uncertain=list(uncertain),
                voices={}, accepted=None, accents=list(accents), source=piece['piece_id'])


def v3_record():
    path = Path(os.environ.get('PIANO_PHRASE_REVIEW',
                Path(__file__).with_name('rules') / 'unnamed_phrase_v3.json'))
    try:
        return json.loads(path.read_text('utf-8-sig'))
    except FileNotFoundError:
        return None


def begin_review(piece):
    record = v3_record()
    if record and source_reference(piece) == record['source']:
        beats = record['beats']
        doc = blank(piece, beats, record['melody'], record['uncertain'],
                    [beats[i] for i in record['accent_indices']])
        doc['original_beats'] = list(beats)
        return doc
    doc = blank(piece, [0., min(12.,piece['duration_seconds'])])
    roles = {entry['note_id']:entry['role']['value'] for entry in piece.get('annotations',{}).get('notes',[])
             if entry['role']['status'] == 'user_confirmed'}
    for n in piece['notes']:
        if roles.get(n['id']) in ('melody','inner'):
            doc['targets'].append(n['id'])
            doc['voices'][n['id']] = '旋律' if roles[n['id']] == 'melody' else '内声'
            doc.setdefault('voice_notes',{})[n['id']] = [n['pitch'],n['start'],n['end']]
    return doc


def section(doc):
    return doc['beats'][doc['start']:doc['end']+1]


def bounds(doc):
    if 'range_seconds' in doc:
        return list(doc['range_seconds'])
    return [doc['beats'][doc['start']], doc['beats'][doc['end']]]


def notes_in(piece, doc):
    times = bounds(doc)
    return [n for n in piece['notes'] if n['start'] < times[-1] and n['end'] > times[0]]


def voice_current(doc, note):
    return (note['id'] in doc['voices'] and
            doc.get('voice_notes', {}).get(note['id']) == [note['pitch'], note['start'], note['end']])


def pending_v3_voices(piece, doc):
    record = v3_record()
    if not record:
        raise ValueError('未配置本地听审记录，请使用手动声部确认。')
    current = source_reference(piece)
    for field, label in [('piece_id','作品 ID'), ('version_id','音符版本'), ('sha256','音符版本 SHA-256')]:
        if current[field] != record['source'][field]:
            raise ValueError(f'{label}与 V3 听审记录不符，请使用手动声部确认。')
    if doc['source'] != current['piece_id']:
        raise ValueError('局部记录的作品 ID 与当前作品不符。')

    melody = set(record['melody'])
    if len(record['melody']) != 23 or len(melody) != 23:
        raise ValueError('V3 来源记录缺少完整的 23 个旋律音。')
    for field, label in [('known','已核旋律记录'), ('targets','出谱目标')]:
        ids = doc.get(field, [])
        if len(ids) != 23 or set(ids) != melody:
            raise ValueError(f'{label}与 V3 的 23 音不一致，请核对出谱音或手动确认。')
    uncertain = melody.intersection(doc['uncertain']) | melody.intersection(record['uncertain'])
    if uncertain:
        raise ValueError('已核旋律与待判音重叠，请先核对 ' + '、'.join(sorted(uncertain)))
    notes = {n['id']: n for n in notes_in(piece,doc)}
    if not melody.issubset(notes):
        raise ValueError('当前乐句范围未包含全部 23 个出谱音。')

    pending = []
    snapshots = doc.get('voice_notes', {})
    for ident in record['melody']:
        if ident in doc['voices'] and doc['voices'][ident] != '旋律':
            raise ValueError(f"{ident} 已指定为「{doc['voices'][ident]}」，请保留或手动调整此声部。")
        note = notes[ident]
        if ident in snapshots and snapshots[ident] != [note['pitch'], note['start'], note['end']]:
            raise ValueError(f'{ident} 现有声部记录的音高或起止时间不符，请手动核对。')
        if not voice_current(doc,note):
            pending.append(ident)
    return pending


def review_requirements(piece, doc, require_acceptance=True):
    if doc['source'] != piece['piece_id']:
        return {'source': '局部记录与工程来源不符，请打开对应的工程副本。'}
    times = section(doc)
    start, end = bounds(doc)
    targets = [n for n in notes_in(piece, doc) if n['id'] in doc['targets']]
    missing = {}
    bars = sorted(b-doc['start'] for b in doc['bars'] if doc['start'] <= b < doc['end'])
    if not bars:
        missing['first'] = '请在拍点图上点选第一拍，再点「设为第一拍并拟排小节线」。'
    elif bars[0] >= doc['meter'] or bars != list(range(bars[0], len(times)-1, doc['meter'])):
        missing['bars'] = '按所选拍号核对每条小节线，点选拍线后可切换此处小节线，也可增删拍点。'
    if not targets:
        missing['targets'] = '显示全部音，在音符图上点选或框选出谱音，再指定声部。'
    if any(n['start'] < start or n['end'] > end for n in targets):
        missing['range'] = '范围切过出谱音，请点选拍线并调整段首或段末。'
    absent = [n['id'] for n in targets if not voice_current(doc,n) or n['id'] in doc['uncertain']]
    if absent:
        missing['voices'] = f'声部待核 {len(absent)} 音。' + (
            '点「采用已核旋律（23 音）」，或在音符图中手动指定声部。' if doc.get('known')
            else '请在音符图中点选或框选出谱音，再指定声部。')
    if require_acceptance and doc['accepted'] != piece['version_id']:
        missing['confirm'] = '请核对当前范围、声部、拍号、拍点及拟排的小节线，再点「确认并看谱」确认当前版本。'
    return missing


def issue(piece, doc, require_acceptance=True):
    return describe_requirements(review_requirements(piece, doc, require_acceptance))


def describe_requirements(missing):
    return '待确认：' + ' '.join(missing.values()) if missing else ''


def update(piece, current, action, value):
    if action == 'adopt_v3':
        pending = pending_v3_voices(piece, current)
        if not pending:
            return current
        action, value = 'voice', [pending, '旋律']
    doc = deepcopy(current)
    beats = doc['beats']
    if action in ('first', 'bar', 'start', 'end', 'remove', 'move'):
        idx = value[0] if action == 'move' else value
        if type(idx) != int or not 0 <= idx < len(beats):
            raise ValueError('请先点选拍点。')
    if action == 'confirm':
        problem = issue(piece, doc, False)
        if problem:
            raise ValueError(problem)
        doc['accepted'] = piece['version_id']
        return doc
    doc['accepted'] = None
    if action == 'first':
        # Keyboard excerpts can open with a full bar of unaccented lead-in.
        limit = doc['start'] + doc['meter'] + int('origin_label' in doc and bool(piece.get('keyboard_draft')))
        if not doc['start'] <= idx < min(limit, doc['end']):
            raise ValueError('第一条小节线应在段首或弱起之后，请先调整乐句范围。')
        doc['bars'] = list(range(idx, doc['end'], doc['meter']))
    elif action == 'bar':
        bars = set(doc['bars'])
        bars.symmetric_difference_update([idx])
        doc['bars'] = sorted(bars)
    elif action in ('start', 'end'):
        limits = bounds(doc)
        limits[0 if action == 'start' else 1] = beats[idx]
        doc[action] = idx
        if doc['end'] <= doc['start'] or limits[0] >= limits[1]:
            raise ValueError('段末须晚于段首。')
        if 'range_seconds' in doc:
            doc['range_seconds'] = limits
    elif action in ('meter', 'unit'):
        choices = (2, 3, 4, 6) if action == 'meter' else (4, 8)
        if value not in choices:
            raise ValueError('不支持的拍号。')
        doc[action] = value
        doc['bars'] = []
    elif action in ('move', 'insert'):
        t = float(value[1] if action == 'move' else value)
        if not math.isfinite(t) or not 0 <= t <= piece['duration_seconds']:
            raise ValueError('拍点超出工程时间。')
        if action == 'move':
            if idx in (doc['start'],doc['end']):
                doc['range_seconds'] = bounds(doc)
            accents = doc.get('current_accents', doc['accents'])
            if beats[idx] in accents:
                doc['current_accents'] = [t if a == beats[idx] else a for a in accents]
            beats[idx] = t
        else:
            from bisect import bisect_left
            idx = bisect_left(beats, t)
            beats.insert(idx, t)
            for key in ('start', 'end'):
                doc[key] += int(doc[key] >= idx)
            doc['bars'] = [b + int(b >= idx) for b in doc['bars']]
        if any(b-a < .025-1e-12 for a,b in zip(beats, beats[1:])):
            raise ValueError('相邻拍点至少间隔 25 毫秒，且不可交换顺序。')
    elif action == 'remove':
        if idx in (doc['start'], doc['end']):
            raise ValueError('请先移开乐句边界，再删除该拍。')
        beats.pop(idx)
        doc['bars'] = [b-int(b > idx) for b in doc['bars'] if b != idx]
        for key in ('start','end'):
            doc[key] -= int(doc[key] > idx)
    elif action == 'voice':
        ids, role = value
        allowed = {n['id']:n for n in notes_in(piece, doc)}
        if not ids or not set(ids) <= allowed.keys() or role not in ('旋律', '内声', '待判', '移出谱面'):
            raise ValueError('请在当前乐句中框选或点选音符。')
        targets, uncertain = set(doc['targets']), set(doc['uncertain'])
        for ident in ids:
            if role in ('旋律','内声'):
                targets.add(ident)
                uncertain.discard(ident)
                doc['voices'][ident] = role
                n = allowed[ident]
                doc.setdefault('voice_notes', {})[ident] = [n['pitch'], n['start'], n['end']]
            else:
                doc['voices'].pop(ident, None)
                doc.get('voice_notes', {}).pop(ident, None)
                if role == '待判':
                    uncertain.add(ident)
                else:
                    targets.discard(ident)
                    uncertain.discard(ident)
        doc.update(targets=sorted(targets), uncertain=sorted(uncertain))
    else:
        raise ValueError('未知的局部操作。')
    return doc


def click_audio(wav, binding, doc, output, original=False):
    import soundfile as sf
    start, end = bounds(doc)
    with sf.SoundFile(str(wav)) as source:
        rate = source.samplerate
        source.seek(round((binding['start_seconds'] + start)*rate))
        samples = source.read(round((end-start)*rate), always_2d=True).mean(axis=1)
    times = doc['original_beats'] if original else doc['beats']
    accents = set(doc['accents'] if original else doc.get('current_accents',doc['accents']))
    if not original and doc['bars']:
        accents = {times[i] for i in doc['bars']}
    rows = [dict(id=str(i), seconds=t-start, downbeat=t in accents,
                 meter=None, pulse_unit='unknown', break_before=False)
            for i,t in enumerate(times) if start <= t < end]
    clip = beat_review.render_clicks(samples, rate, dict(schema=beat_review.SCHEMA, status='candidate',
             selection_seconds=[0.,end-start], beats=rows))
    sf.write(str(output), clip, rate)
    return len(clip)/rate
