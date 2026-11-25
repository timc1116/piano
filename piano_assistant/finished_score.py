"""Immutable finished-output envelopes and non-destructive notation proposals."""
import copy
import json
import uuid
from pathlib import Path

from .climax import canonical, digest, validate_document
from .climax_midi import atomic_create
from .time_grid import TimeGrid
from .ensemble_score import score_tree

ORIGINS = {'native_model_midi', 'model_note_json', 'audio_transcription', 'manual_correction', 'preserved_performance'}


def asset(path):
    path = Path(path).resolve()
    return {'path': str(path), 'sha256': digest(path.read_bytes())}


def validate(value):
    if value.get('schema') != 'piano-finished-1':
        raise ValueError('不是成品版本文件')
    doc = validate_document(value['document'])
    if digest(canonical(doc)) != value['document_sha256']:
        raise ValueError('成品音符校验失败')
    if value['mode'] != 'verified_additive' or not value['source_membership_evidence']:
        raise ValueError('当前仅支持已核验源琴属于成品的结构化编配；整曲重编尚未支持，不拼入旧琴')
    identities = {'source-piano'} | {t['id'] for t in doc['tracks']}
    if set(value['parts']) != identities:
        raise ValueError('成品音轨来源不完整')
    for part in value['parts'].values():
        if part['origin'] not in ORIGINS or not part['evidence']:
            raise ValueError('缺少音轨来源证据')
    for item in value['assets'].values():
        if digest(Path(item['path']).read_bytes()) != item['sha256']:
            raise ValueError('成品素材缺失或校验失败：' + item['path'])
    return value


def create(document, *, assets, parts, model, evidence, label):
    doc = copy.deepcopy(document)
    value = dict(schema='piano-finished-1', output_id=uuid.uuid4().hex, revision=0,
                 label=label, mode='verified_additive', source_membership_evidence=evidence,
                 model=copy.deepcopy(model), assets=copy.deepcopy(assets), parts=copy.deepcopy(parts),
                 document=doc, document_sha256=digest(canonical(doc)),
                 audio_document_sha256=digest(canonical(doc)), selected_as_final=False,
                 timeline=None, notation=None, parent=None)
    return validate(value)


def revise(value, document):
    if value['mode']=='verified_additive' and document['source']!=value['document']['source']:
        raise ValueError('钢琴来源发生变化，不能标记为原琴不变的 verified_additive；需独立钢琴和声版本')
    result = copy.deepcopy(value)
    result.update(document=copy.deepcopy(document), document_sha256=digest(canonical(document)),
                  revision=value['revision']+1, parent=[value['output_id'], value['revision']],
                  notation=None, timeline=None, selected_as_final=False)
    old_tracks = {t['id']:t for t in value['document']['tracks']}
    for track in document['tracks']:
        if track != old_tracks.get(track['id']):
            part = result['parts'][track['id']]
            part['previous_origin'] = part.get('previous_origin', part['origin'])
            part['origin'] = 'manual_correction'
    return validate(result)


def save(value, folder):
    validate(value)
    # Content-addressed immutable files; never replace earlier selections or snapshots.
    path = Path(folder)/(digest(canonical(value))+'.finished.json')
    if not path.exists():
        atomic_create(path, canonical(value))
    elif path.read_bytes() != canonical(value):
        raise ValueError('成品版本文件冲突')
    return path


def proposal(value, grid, hands, subdivisions=4):
    """Explicit confirmed output grid only; no inheritance from source performance."""
    validate(value)
    if subdivisions not in (1, 2, 4, 8):
        raise ValueError('仅支持每四分拍1/2/4/8格；三连音未支持')
    clock = TimeGrid(grid)
    if not grid['meter_map']:
        raise ValueError('请确认成品拍号')
    doc = copy.deepcopy(value['document'])
    piece = doc['source']['piece']
    if set(hands) != {n['id'] for n in piece['notes']} or any(h not in ('left','right') for h in hands.values()):
        raise ValueError('请逐音确认成品钢琴左右手，不继承原曲标签')
    piece['time_grid'] = copy.deepcopy(grid)
    piece['annotations'] = {'version':'1','notes': [dict(note_id=n['id'], locked=False,
        role=dict(value=None,status='unknown'),
        hand=dict(value=hands[n['id']], status='user_confirmed')) for n in piece['notes']]}
    rows, issues = [], []
    for ident, notes in [('source-piano', piece['notes'])]+[(t['id'], t['notes']) for t in doc['tracks']]:
        for n in notes:
            row = dict(part=ident, note_id=n['id'], pitch=n['pitch'], original=[n['start'],n['end']])
            try:
                candidate = [clock.beat_to_seconds(round(clock.seconds_to_beat(t)*subdivisions)/subdivisions)
                             for t in row['original']]
                row.update(candidate=candidate, displacement_ms=[(b-a)*1000 for a,b in zip(row['original'],candidate)])
                if candidate[1] <= candidate[0]:
                    issues.append(ident+'/'+n['id']+': 量化后零时值；不自动延长')
                n['start'], n['end'] = candidate
            except ValueError as exc:
                issues.append(ident+'/'+n['id']+': '+str(exc))
            rows.append(row)
    doc['source']['piece_sha256'] = digest(canonical(piece))
    # Projection is for score only. Original source MIDI and all CC remain untouched.
    try:
        score_tree(doc)
    except ValueError as exc:
        issues.append(str(exc))
    return dict(output_id=value['output_id'], revision=value['revision'],
                document_sha256=value['document_sha256'], grid=copy.deepcopy(grid), rows=rows,
                issues=issues, document=doc, policy='notation-only; performance MIDI and audio unchanged')


def confirm(value, preview):
    if (preview['output_id'],preview['revision'],preview['document_sha256']) != (
            value['output_id'],value['revision'],value['document_sha256']):
        raise ValueError('量化预览已过期，请重新预览')
    if preview['issues']:
        raise ValueError('存在无法表达或冲突的音符，不能确认谱面')
    score_tree(preview['document'])
    result = copy.deepcopy(value)
    result['notation'] = copy.deepcopy(preview)
    result['timeline'] = copy.deepcopy(preview['grid'])
    return result
