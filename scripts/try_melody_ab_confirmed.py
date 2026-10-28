"""One-shot MF-C request after the user confirmed the melody note by note.

This wrapper deliberately reuses the previously verified one-shot transport,
validation and rendering path while freezing a new revision and preserving only
the annotations that belong to the minimal symbolic context.  It never sends
audio and never retries.
"""
import argparse
import copy
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from piano_assistant import project_store as store
from piano_assistant.constraints import source_reference
from piano_assistant.model import read_json, sha256, validate_piece, write_json
from piano_assistant.protection import protect
import scripts.try_melody_ab as base


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'work/user-projects/大涌橋路-17-bb53c2c6.piano'
OUT = ROOT / 'work/melody-flow-C/dayongqiaolu-confirmed-once'
EXPECTED_HEAD = 'annotation-16d1c6de67a3'
EXPECTED_REVISION = 21
EXPECTED_SOURCE_SHA256 = 'cf37d5a8716cdc6adab3e23adff4374f5f9b6575097bca14619fe48c0bb04540'
USER_TEXT = '我记得我标记了很多啊？怎么只有八个？ 不过我允许'
INTENT = '''这是用户逐音确认旋律后的单次真实旋律流畅性A/B。只检查4.8至10.2秒，并保留3.8至11.2秒作为只读进出上下文。
用户已在整首确认93个旋律音；本窗口内8个确认旋律音必须作为权威旋律线使用。用户说明实际演奏没有明确区分低音与内声部，所以其他音符角色保持unknown，禁止自动补标、禁止把最高音或最低音当作角色依据。
先审查确认旋律的连接、呼吸、局部到达以及它与同时声部的配合。没有确认节拍网格；禁止机械量化，禁止把长间隔、半音、跳进、rubato、重叠或留白直接判错。
如能在证据和权限内提出有依据的最小改进，可协调确认旋律与同时未知声部的起音、时值、音高、力度或疏密；保留原演奏感、动机身份、和声色彩及相邻到达，难度接近原版。
每个方案须说明具体音符ID和秒数、保留内容、未知声部限制、实际改动及预期听感。若仍无法合理判断，应诚实返回unavailable或保留原版，不为凑齐三版而修改。'''


def derived_baseline():
    source = store.read_version(SOURCE)
    result = copy.deepcopy(source)
    result['notes'] = [copy.deepcopy(n) for n in source['notes']
                       if n['start'] < base.CONTEXT['end'] and n['end'] > base.CONTEXT['start']]
    note_ids = {n['id'] for n in result['notes']}
    result['pedals'] = [copy.deepcopy(e) for e in source.get('pedals', [])
                        if base.CONTEXT['start'] <= e['time'] <= base.CONTEXT['end']]
    result['annotations'] = dict(version='1', notes=[
        copy.deepcopy(row) for row in source.get('annotations', {}).get('notes', [])
        if row['note_id'] in note_ids])
    result['version_id'] = 'mf-c-dayongqiaolu-confirmed-window'
    result['parent_version'] = source['version_id']
    for key in ('protection', 'review_marks', 'listening_review', 'candidate', 'constraints'):
        result.pop(key, None)
    validate_piece(result)
    plan = dict(version='1', status='user_confirmed', source=source_reference(result),
                mode='Strict', selection=copy.deepcopy(base.EDIT),
                allowed_range=copy.deepcopy(base.EDIT), included_notes=[],
                locked_note_ids=[], locked_ranges=[])
    protected = protect(result, plan)
    confirmed = [row for row in protected['annotations']['notes']
                 if row['role'] == {'status': 'user_confirmed', 'value': 'melody'}]
    if len(protected['notes']) != 33 or len(confirmed) != 8:
        raise ValueError('Unexpected context or confirmed-melody count')
    return protected


def configure():
    base.__file__ = __file__
    base.SOURCE = SOURCE
    base.OUT = OUT
    base.EXPECTED_HEAD = EXPECTED_HEAD
    base.EXPECTED_REVISION = EXPECTED_REVISION
    base.EXPECTED_SOURCE_SHA256 = EXPECTED_SOURCE_SHA256
    base.INTENT = INTENT
    base._derived_baseline = derived_baseline


def prepare():
    configure()
    base.prepare()
    authorization = read_json(OUT / 'authorization.json')
    authorization.update(user_text=USER_TEXT, scope=(
        'Existing 大涌橋路 revision 21; 3.8-11.2s derived symbolic MIDI events, '
        'eight user-confirmed melody labels, analysis evidence, range locks and '
        'creative intent only; Strict edits 4.8-10.2s; no original audio; one OpenAI call'))
    write_json(OUT / 'authorization.json', authorization)
    freeze = read_json(OUT / 'freeze.json')
    freeze.update(total_confirmed_melody_notes=93, transmitted_confirmed_melody_notes=8,
                  role_status='confirmed_melody', diagnosis_status='cues_available')
    write_json(OUT / 'freeze.json', freeze)


def run():
    configure()
    base.run()
    evaluation = read_json(OUT / 'evaluation.json')
    count = sum(slot.get('status') == 'validated' for slot in evaluation.get('slots', []))
    listening = [
        '# MF-C 用户确认旋律后的最小片段 A/B', '',
        '范围：3.8–11.2秒上下文；仅4.8–10.2秒允许修改。',
        '原始音频未发送；模型只收到33个派生MIDI音符、其中8个用户确认旋律标记、分析、范围锁和创作要求。',
        '低音与内声部仍为未知；候选是听验提案，不是审美结论。', ''
    ]
    if count:
        listening.extend(['请先听 Original/audio.wav，再盲听各候选的 audio.wav，记录乐句、呼吸、配合及偏好。', ''])
        for folder in sorted(p for p in OUT.iterdir() if p.is_dir()):
            if (folder / 'audio.wav').exists():
                listening.append(f'- {folder.name}: `{folder.name}/audio.wav`')
    else:
        listening.extend(['本次没有通过验证的候选，因此没有可执行的A/B；只保留Original作为参考。', '',
                          '- Original: `Original/audio.wav`'])
    (OUT / 'LISTENING.md').write_text('\n'.join(listening) + '\n', encoding='utf-8')
    status = read_json(OUT / 'status.json')
    status['music_acceptance'] = 'pending_user_listening' if count else 'not_applicable_no_candidates'
    status['retry_allowed'] = False
    write_json(OUT / 'status.json', status)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--run', action='store_true')
    args = parser.parse_args()
    run() if args.run else prepare()
