"""Local score review, stored separately from the performance in Qt project copies."""
from copy import deepcopy
import json
import math
import os
from pathlib import Path

from . import beat_review
from .constraints import source_reference


# Read review.
def read_review(db):
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='qt_phrase'").fetchone():
        # Use fetchone to compute row.
        row = db.execute("SELECT document FROM qt_phrase WHERE id=1").fetchone()
        # Exit early when row.
        if row:
            return json.loads(row[0])


# Write review.
def write_review(db, review):
    # Use the available review.
    if review is not None:
        # Execute on db.
        db.execute("CREATE TABLE IF NOT EXISTS qt_phrase (id INTEGER PRIMARY KEY, document TEXT NOT NULL)")
        # Execute on db.
        db.execute("INSERT OR REPLACE INTO qt_phrase VALUES (1, ?)", (json.dumps(review, allow_nan=False),))


def blank(piece, beats, melody=(), uncertain=(), accents=()):
    return dict(beats=list(beats), start=0, end=len(beats)-1, bars=[], meter=3, unit=4,
                targets=list(melody), known=list(melody), uncertain=list(uncertain),
                voices={}, accepted=None, accents=list(accents), source=piece['piece_id'])


def v3_record():
    # Use path to compute path.
    path = Path(os.environ.get('PIANO_PHRASE_REVIEW',
                Path(__file__).with_name('rules') / 'unnamed_phrase_v3.json'))
    try:
        return json.loads(path.read_text('utf-8-sig'))
    except FileNotFoundError:
        return None


def begin_review(piece):
    # Use v3 record to compute record.
    record = v3_record()
    # Handle the case where record and source_reference(piece) == record['source'].
    if record and source_reference(piece) == record['source']:
        beats = record['beats']
        # Use blank to compute doc.
        doc = blank(piece, beats, record['melody'], record['uncertain'],
                    [beats[i] for i in record['accent_indices']])
        # Snapshot doc['original_beats'] as a list.
        doc['original_beats'] = list(beats)
        return doc
    # Use blank to compute doc.
    doc = blank(piece, [0., min(12.,piece['duration_seconds'])])
    # Index the selected entries as roles.
    roles = {entry['note_id']:entry['role']['value'] for entry in piece.get('annotations',{}).get('notes',[])
             if entry['role']['status'] == 'user_confirmed'}
    # Process n from piece['notes'].
    for n in piece['notes']:
        # Handle the case where roles.get(n['id']) in ('melody', 'inner').
        if roles.get(n['id']) in ('melody','inner'):
            # Collect n['id'] in doc['targets'].
            doc['targets'].append(n['id'])
            # Choose doc['voices'][n['id']] based on roles[n['id']] == 'melody'.
            doc['voices'][n['id']] = '旋律' if roles[n['id']] == 'melody' else '内声'
            doc.setdefault('voice_notes',{})[n['id']] = [n['pitch'],n['start'],n['end']]
    return doc


def section(doc):
    return doc['beats'][doc['start']:doc['end']+1]


def bounds(doc):
    # Exit early when 'range_seconds' in doc.
    if 'range_seconds' in doc:
        return list(doc['range_seconds'])
    return [doc['beats'][doc['start']], doc['beats'][doc['end']]]


def notes_in(piece, doc):
    # Use bounds to compute times.
    times = bounds(doc)
    return [n for n in piece['notes'] if n['start'] < times[-1] and n['end'] > times[0]]


def voice_current(doc, note):
    return (note['id'] in doc['voices'] and
            doc.get('voice_notes', {}).get(note['id']) == [note['pitch'], note['start'], note['end']])


def pending_v3_voices(piece, doc):
    # Use v3 record to compute record.
    record = v3_record()
    # Reject this input when no record.
    if not record:
        raise ValueError('未配置本地听审记录，请使用手动声部确认。')
    # Use source reference to compute current.
    current = source_reference(piece)
    # Process each field, label.
    for field, label in [('piece_id','作品 ID'), ('version_id','音符版本'), ('sha256','音符版本 SHA-256')]:
        # Reject this input when current[field] != record['source'][field].
        if current[field] != record['source'][field]:
            raise ValueError(f'{label}与 V3 听审记录不符，请使用手动声部确认。')
    # Reject this input when doc['source'] != current['piece_id'].
    if doc['source'] != current['piece_id']:
        raise ValueError('局部记录的作品 ID 与当前作品不符。')

    # Snapshot melody as a set.
    melody = set(record['melody'])
    # Reject this input when len(record['melody']) != 23 or len(melody) != 23.
    if len(record['melody']) != 23 or len(melody) != 23:
        raise ValueError('V3 来源记录缺少完整的 23 个旋律音。')
    for field, label in [('known','已核旋律记录'), ('targets','出谱目标')]:
        # Look up field on doc for ids.
        ids = doc.get(field, [])
        # Reject this input when len(ids) != 23 or set(ids) != melody.
        if len(ids) != 23 or set(ids) != melody:
            raise ValueError(f'{label}与 V3 的 23 音不一致，请核对出谱音或手动确认。')
    # Combine the flags or values for uncertain.
    uncertain = melody.intersection(doc['uncertain']) | melody.intersection(record['uncertain'])
    # Reject this input when uncertain.
    if uncertain:
        raise ValueError('已核旋律与待判音重叠，请先核对 ' + '、'.join(sorted(uncertain)))
    # Index the selected entries as notes.
    notes = {n['id']: n for n in notes_in(piece,doc)}
    # Reject this input when not melody.issubset(notes).
    if not melody.issubset(notes):
        raise ValueError('当前乐句范围未包含全部 23 个出谱音。')

    pending = []
    # Look up 'voice_notes' on doc for snapshots.
    snapshots = doc.get('voice_notes', {})
    # Process ident from record['melody'].
    for ident in record['melody']:
        if ident in doc['voices'] and doc['voices'][ident] != '旋律':
            raise ValueError(f"{ident} 已指定为「{doc['voices'][ident]}」，请保留或手动调整此声部。")
        note = notes[ident]
        if ident in snapshots and snapshots[ident] != [note['pitch'], note['start'], note['end']]:
            raise ValueError(f'{ident} 现有声部记录的音高或起止时间不符，请手动核对。')
        # Handle the case where not voice_current(doc, note).
        if not voice_current(doc,note):
            # Collect ident in pending.
            pending.append(ident)
    return pending


def review_requirements(piece, doc, require_acceptance=True):
    # Exit early when doc['source'] != piece['piece_id'].
    if doc['source'] != piece['piece_id']:
        return {'source': '局部记录与工程来源不符，请打开对应的工程副本。'}
    # Use section to compute times.
    times = section(doc)
    # Use bounds to compute start, end.
    start, end = bounds(doc)
    # Collect the selected entries as targets.
    targets = [n for n in notes_in(piece, doc) if n['id'] in doc['targets']]
    missing = {}
    # Order the entries for bars.
    bars = sorted(b-doc['start'] for b in doc['bars'] if doc['start'] <= b < doc['end'])
    # Handle the case where no bars.
    if not bars:
        missing['first'] = '请在拍点图上点选第一拍，再点「设为第一拍并拟排小节线」。'
    elif bars[0] >= doc['meter'] or bars != list(range(bars[0], len(times)-1, doc['meter'])):
        missing['bars'] = '按所选拍号核对每条小节线，点选拍线后可切换此处小节线，也可增删拍点。'
    # Handle the case where no targets.
    if not targets:
        missing['targets'] = '显示全部音，在音符图上点选或框选出谱音，再指定声部。'
    # Handle the case where any((n['start'] < start or n['end'] > end for n in targets)).
    if any(n['start'] < start or n['end'] > end for n in targets):
        missing['range'] = '范围切过出谱音，请点选拍线并调整段首或段末。'
    # Collect the selected entries as absent.
    absent = [n['id'] for n in targets if not voice_current(doc,n) or n['id'] in doc['uncertain']]
    # Handle the case where absent.
    if absent:
        # Combine the values for missing['voices'].
        missing['voices'] = f'声部待核 {len(absent)} 音。' + (
            '点「采用已核旋律（23 音）」，或在音符图中手动指定声部。' if doc.get('known')
            else '请在音符图中点选或框选出谱音，再指定声部。')
    # Handle the case where require_acceptance and doc['accepted'] != piece['version_id'].
    if require_acceptance and doc['accepted'] != piece['version_id']:
        missing['confirm'] = '请核对当前范围、声部、拍号、拍点及拟排的小节线，再点「确认并看谱」确认当前版本。'
    return missing


def issue(piece, doc, require_acceptance=True):
    return describe_requirements(review_requirements(piece, doc, require_acceptance))


def describe_requirements(missing):
    return '待确认：' + ' '.join(missing.values()) if missing else ''


# Update.
def update(piece, current, action, value):
    # Handle the case where action == 'adopt_v3'.
    if action == 'adopt_v3':
        # Prepare pending for this step.
        pending = pending_v3_voices(piece, current)
        # Exit early when no pending.
        if not pending:
            return current
        action, value = 'voice', [pending, '旋律']
    # Use deepcopy to compute doc.
    doc = deepcopy(current)
    beats = doc['beats']
    # Handle the case where action in ('first', 'bar', 'start', 'end', 'remove', 'move').
    if action in ('first', 'bar', 'start', 'end', 'remove', 'move'):
        # Choose idx based on action == 'move'.
        idx = value[0] if action == 'move' else value
        # Reject this input when type(idx) != int or not 0 <= idx < len(beats).
        if type(idx) != int or not 0 <= idx < len(beats):
            raise ValueError('请先点选拍点。')
    # Handle the case where action == 'confirm'.
    if action == 'confirm':
        # Use issue to compute problem.
        problem = issue(piece, doc, False)
        # Reject this input when problem.
        if problem:
            raise ValueError(problem)
        doc['accepted'] = piece['version_id']
        return doc
    doc['accepted'] = None
    # Handle the case where action == 'first'.
    if action == 'first':
        # Keyboard excerpts can open with a full bar of unaccented lead-in.
        limit = doc['start'] + doc['meter'] + int('origin_label' in doc and bool(piece.get('keyboard_draft')))
        # Reject this input when not doc['start'] <= idx < min(limit, doc['end']).
        if not doc['start'] <= idx < min(limit, doc['end']):
            raise ValueError('第一条小节线应在段首或弱起之后，请先调整乐句范围。')
        # Snapshot doc['bars'] as a list.
        doc['bars'] = list(range(idx, doc['end'], doc['meter']))
    elif action == 'bar':
        # Snapshot bars as a set.
        bars = set(doc['bars'])
        # Symmetric difference update on bars.
        bars.symmetric_difference_update([idx])
        # Order the entries for doc['bars'].
        doc['bars'] = sorted(bars)
    elif action in ('start', 'end'):
        # Use bounds to compute limits.
        limits = bounds(doc)
        limits[0 if action == 'start' else 1] = beats[idx]
        doc[action] = idx
        # Reject this input when doc['end'] <= doc['start'] or limits[0] >= limits[1].
        if doc['end'] <= doc['start'] or limits[0] >= limits[1]:
            raise ValueError('段末须晚于段首。')
        # Handle the case where 'range_seconds' in doc.
        if 'range_seconds' in doc:
            doc['range_seconds'] = limits
    elif action in ('meter', 'unit'):
        # Choose choices based on action == 'meter'.
        choices = (2, 3, 4, 6) if action == 'meter' else (4, 8)
        # Reject this input when value not in choices.
        if value not in choices:
            raise ValueError('不支持的拍号。')
        doc[action] = value
        doc['bars'] = []
    elif action in ('move', 'insert'):
        # Normalize t to a floating-point value.
        t = float(value[1] if action == 'move' else value)
        # Reject this input when not math.isfinite(t) or not 0 <= t <= piece['duration_seconds'].
        if not math.isfinite(t) or not 0 <= t <= piece['duration_seconds']:
            raise ValueError('拍点超出工程时间。')
        # Handle the case where action == 'move'.
        if action == 'move':
            # Handle the case where idx in (doc['start'], doc['end']).
            if idx in (doc['start'],doc['end']):
                # Use bounds to compute doc['range_seconds'].
                doc['range_seconds'] = bounds(doc)
            # Look up 'current_accents' on doc for accents.
            accents = doc.get('current_accents', doc['accents'])
            # Handle the case where beats[idx] in accents.
            if beats[idx] in accents:
                # Collect the selected entries as doc['current_accents'].
                doc['current_accents'] = [t if a == beats[idx] else a for a in accents]
            beats[idx] = t
        else:
            from bisect import bisect_left
            # Use bisect left to compute idx.
            idx = bisect_left(beats, t)
            # Insert on beats.
            beats.insert(idx, t)
            # Process key from ('start', 'end').
            for key in ('start', 'end'):
                # Accumulate doc[key] for this step.
                doc[key] += int(doc[key] >= idx)
            # Collect the selected entries as doc['bars'].
            doc['bars'] = [b + int(b >= idx) for b in doc['bars']]
        # Reject this input when any((b - a < 0.025 - 1e-12 for (a, b) in zip(beats, beats[1:]))).
        if any(b-a < .025-1e-12 for a,b in zip(beats, beats[1:])):
            raise ValueError('相邻拍点至少间隔 25 毫秒，且不可交换顺序。')
    elif action == 'remove':
        # Reject this input when idx in (doc['start'], doc['end']).
        if idx in (doc['start'], doc['end']):
            raise ValueError('请先移开乐句边界，再删除该拍。')
        # Pop on beats.
        beats.pop(idx)
        # Collect the selected entries as doc['bars'].
        doc['bars'] = [b-int(b > idx) for b in doc['bars'] if b != idx]
        # Process key from ('start', 'end').
        for key in ('start','end'):
            # Adjust doc[key] for this step.
            doc[key] -= int(doc[key] > idx)
    elif action == 'voice':
        ids, role = value
        # Index the selected entries as allowed.
        allowed = {n['id']:n for n in notes_in(piece, doc)}
        if not ids or not set(ids) <= allowed.keys() or role not in ('旋律', '内声', '待判', '移出谱面'):
            raise ValueError('请在当前乐句中框选或点选音符。')
        targets, uncertain = set(doc['targets']), set(doc['uncertain'])
        # Process ident from ids.
        for ident in ids:
            if role in ('旋律','内声'):
                # Collect ident in targets.
                targets.add(ident)
                # Discard on uncertain.
                uncertain.discard(ident)
                doc['voices'][ident] = role
                n = allowed[ident]
                doc.setdefault('voice_notes', {})[ident] = [n['pitch'], n['start'], n['end']]
            else:
                # Pop on doc['voices'].
                doc['voices'].pop(ident, None)
                # Pop.
                doc.get('voice_notes', {}).pop(ident, None)
                if role == '待判':
                    # Collect ident in uncertain.
                    uncertain.add(ident)
                else:
                    # Discard on targets.
                    targets.discard(ident)
                    # Discard on uncertain.
                    uncertain.discard(ident)
        # Merge these entries into doc.
        doc.update(targets=sorted(targets), uncertain=sorted(uncertain))
    else:
        raise ValueError('未知的局部操作。')
    return doc


def click_audio(wav, binding, doc, output, original=False):
    import soundfile as sf
    # Use bounds to compute start, end.
    start, end = bounds(doc)
    # Keep sound file on sf scoped to this block.
    with sf.SoundFile(str(wav)) as source:
        # Read rate from source.
        rate = source.samplerate
        # Seek on source.
        source.seek(round((binding['start_seconds'] + start)*rate))
        # Use mean to compute samples.
        samples = source.read(round((end-start)*rate), always_2d=True).mean(axis=1)
    # Choose times based on original.
    times = doc['original_beats'] if original else doc['beats']
    # Snapshot accents as a set.
    accents = set(doc['accents'] if original else doc.get('current_accents',doc['accents']))
    # Handle the case where not original and doc['bars'].
    if not original and doc['bars']:
        # Deduplicate entries for accents.
        accents = {times[i] for i in doc['bars']}
    # Collect the selected entries as rows.
    rows = [dict(id=str(i), seconds=t-start, downbeat=t in accents,
                 meter=None, pulse_unit='unknown', break_before=False)
            for i,t in enumerate(times) if start <= t < end]
    # Use render clicks on beat review to compute clip.
    clip = beat_review.render_clicks(samples, rate, dict(schema=beat_review.SCHEMA, status='candidate',
             selection_seconds=[0.,end-start], beats=rows))
    # Write on sf.
    sf.write(str(output), clip, rate)
    return len(clip)/rate
