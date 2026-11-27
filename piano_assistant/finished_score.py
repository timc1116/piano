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
    # Use resolve on Path(path) to compute path.
    path = Path(path).resolve()
    return {'path': str(path), 'sha256': digest(path.read_bytes())}


# Validate.
def validate(value):
    # Reject this input when value.get('schema') != 'piano-finished-1'.
    if value.get('schema') != 'piano-finished-1':
        raise ValueError('不是成品版本文件')
    # Use validate document to compute doc.
    doc = validate_document(value['document'])
    # Reject this input when digest(canonical(doc)) != value['document_sha256'].
    if digest(canonical(doc)) != value['document_sha256']:
        raise ValueError('成品音符校验失败')
    if value['mode'] != 'verified_additive' or not value['source_membership_evidence']:
        raise ValueError('当前仅支持已核验源琴属于成品的结构化编配；整曲重编尚未支持，不拼入旧琴')
    # Combine the flags or values for identities.
    identities = {'source-piano'} | {t['id'] for t in doc['tracks']}
    # Reject this input when set(value['parts']) != identities.
    if set(value['parts']) != identities:
        raise ValueError('成品音轨来源不完整')
    # Process part from value['parts'].values().
    for part in value['parts'].values():
        # Reject this input when part['origin'] not in ORIGINS or not part['evidence'].
        if part['origin'] not in ORIGINS or not part['evidence']:
            raise ValueError('缺少音轨来源证据')
    # Process item from value['assets'].values().
    for item in value['assets'].values():
        # Reject this input when digest(Path(item['path']).read_bytes()) != item['sha256'].
        if digest(Path(item['path']).read_bytes()) != item['sha256']:
            raise ValueError('成品素材缺失或校验失败：' + item['path'])
    return value


# Create.
def create(document, *, assets, parts, model, evidence, label):
    # Use deepcopy on copy to compute doc.
    doc = copy.deepcopy(document)
    # Snapshot value as a dict.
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
    # Use deepcopy on copy to compute result.
    result = copy.deepcopy(value)
    # Merge these entries into result.
    result.update(document=copy.deepcopy(document), document_sha256=digest(canonical(document)),
                  revision=value['revision']+1, parent=[value['output_id'], value['revision']],
                  notation=None, timeline=None, selected_as_final=False)
    # Index the selected entries as old tracks.
    old_tracks = {t['id']:t for t in value['document']['tracks']}
    # Process track from document['tracks'].
    for track in document['tracks']:
        # Handle the case where track != old_tracks.get(track['id']).
        if track != old_tracks.get(track['id']):
            part = result['parts'][track['id']]
            # Look up 'previous_origin' on part for part['previous_origin'].
            part['previous_origin'] = part.get('previous_origin', part['origin'])
            part['origin'] = 'manual_correction'
    return validate(result)


# Save.
def save(value, folder):
    # Validate.
    validate(value)
    # Content-addressed immutable files; never replace earlier selections or snapshots.
    path = Path(folder)/(digest(canonical(value))+'.finished.json')
    # Handle the case where not path.exists().
    if not path.exists():
        # Atomic create.
        atomic_create(path, canonical(value))
    elif path.read_bytes() != canonical(value):
        raise ValueError('成品版本文件冲突')
    return path


def proposal(value, grid, hands, subdivisions=4):
    """Explicit confirmed output grid only; no inheritance from source performance."""
    # Validate.
    validate(value)
    # Reject this input when subdivisions not in (1, 2, 4, 8).
    if subdivisions not in (1, 2, 4, 8):
        raise ValueError('仅支持每四分拍1/2/4/8格；三连音未支持')
    # Use time grid to compute clock.
    clock = TimeGrid(grid)
    # Reject this input when not grid['meter_map'].
    if not grid['meter_map']:
        raise ValueError('请确认成品拍号')
    # Use deepcopy on copy to compute doc.
    doc = copy.deepcopy(value['document'])
    piece = doc['source']['piece']
    if set(hands) != {n['id'] for n in piece['notes']} or any(h not in ('left','right') for h in hands.values()):
        raise ValueError('请逐音确认成品钢琴左右手，不继承原曲标签')
    # Use deepcopy on copy to compute piece['time_grid'].
    piece['time_grid'] = copy.deepcopy(grid)
    # Assemble the mapping for piece['annotations'].
    piece['annotations'] = {'version':'1','notes': [dict(note_id=n['id'], locked=False,
        role=dict(value=None,status='unknown'),
        hand=dict(value=hands[n['id']], status='user_confirmed')) for n in piece['notes']]}
    rows, issues = [], []
    # Process each ident, notes.
    for ident, notes in [('source-piano', piece['notes'])]+[(t['id'], t['notes']) for t in doc['tracks']]:
        # Process n from notes.
        for n in notes:
            # Snapshot row as a dict.
            row = dict(part=ident, note_id=n['id'], pitch=n['pitch'], original=[n['start'],n['end']])
            try:
                # Collect the selected entries as candidate.
                candidate = [clock.beat_to_seconds(round(clock.seconds_to_beat(t)*subdivisions)/subdivisions)
                             for t in row['original']]
                # Merge these entries into row.
                row.update(candidate=candidate, displacement_ms=[(b-a)*1000 for a,b in zip(row['original'],candidate)])
                # Handle the case where candidate[1] <= candidate[0].
                if candidate[1] <= candidate[0]:
                    # Collect this entry in issues.
                    issues.append(ident+'/'+n['id']+': 量化后零时值；不自动延长')
                n['start'], n['end'] = candidate
            except ValueError as exc:
                # Collect this entry in issues.
                issues.append(ident+'/'+n['id']+': '+str(exc))
            # Collect row in rows.
            rows.append(row)
    # Use digest to compute doc['source']['piece_sha256'].
    doc['source']['piece_sha256'] = digest(canonical(piece))
    # Projection is for score only. Original source MIDI and all CC remain untouched.
    try:
        # Score tree.
        score_tree(doc)
    except ValueError as exc:
        # Collect str(exc) in issues.
        issues.append(str(exc))
    return dict(output_id=value['output_id'], revision=value['revision'],
                document_sha256=value['document_sha256'], grid=copy.deepcopy(grid), rows=rows,
                issues=issues, document=doc, policy='notation-only; performance MIDI and audio unchanged')


def confirm(value, preview):
    if (preview['output_id'],preview['revision'],preview['document_sha256']) != (
            value['output_id'],value['revision'],value['document_sha256']):
        raise ValueError('量化预览已过期，请重新预览')
    # Reject this input when preview['issues'].
    if preview['issues']:
        raise ValueError('存在无法表达或冲突的音符，不能确认谱面')
    # Score tree.
    score_tree(preview['document'])
    # Use deepcopy on copy to compute result.
    result = copy.deepcopy(value)
    # Use deepcopy on copy to compute result['notation'].
    result['notation'] = copy.deepcopy(preview)
    # Use deepcopy on copy to compute result['timeline'].
    result['timeline'] = copy.deepcopy(preview['grid'])
    return result
