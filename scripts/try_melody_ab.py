"""MF-C one-shot real melody-flow A/B, frozen from a minimal symbolic window.

The source project is read-only. Preparation writes a derived 33-note baseline,
request, authorization record and hashes. ``--run`` creates an exclusive attempt
marker before the single authorized ChatGPT-plan call; it never retries.
"""
import argparse
import copy
import hashlib
from pathlib import Path
import subprocess
import sys
import wave

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from piano_assistant import project_store as store
from piano_assistant.candidate_provider import ChatGPTProvider
from piano_assistant.candidates import build_request, evaluate_response, parse_response, validate_request
from piano_assistant.constraints import source_reference
from piano_assistant.midi_io import export_midi
from piano_assistant.model import read_json, sha256, validate_piece, write_json
from piano_assistant.protection import protect


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'work/user-projects/大涌橋路-17-bb53c2c6.piano'
OUT = ROOT / 'work/melody-flow-C/dayongqiaolu-once'
CONTEXT = {'start': 3.8, 'end': 11.2}
EDIT = {'start': 4.8, 'end': 10.2}
EXPECTED_HEAD = 'correction-0160fd01fee13bae'
EXPECTED_REVISION = 10
EXPECTED_SOURCE_SHA256 = 'e910b5a3ade11476a036806ce5179cfe31cce573af78e8118810ca9938cd37d6'
INTENT = '''这是一次获用户明确授权的真实旋律流畅性A/B，只检查4.8至10.2秒，并保留3.8至11.2秒作为只读进出上下文。
用户已在约4.98至9.69秒手工调整过若干起音、时值和对应低/中声部，因此该片段是实际关注范围；这些校正只说明关注位置，不确认哪条声部是旋律。
先审查可辨认的动机、局部到达和各声部配合。现有证据明确显示旋律角色仍歧义、没有确认节拍网格，禁止把最高音自动当旋律，禁止机械量化，禁止把长间隔、半音、rubato或留白直接判错。
如能在证据和权限内提出有依据的最小改进，可协调旋律候选与同时声部的起音、时值、音高、力度或疏密；保留原演奏感、动机身份、和声色彩及相邻到达，难度接近原版。
每个方案须说明具体音符ID和秒数、保留内容、角色不确定性、实际改动及预期听感。若无法在角色歧义下合理判断，应诚实返回unavailable或保留原版，不为凑齐三版而修改。'''


def _source_state():
    info = store.inspect_project(SOURCE)
    if info['head'] != EXPECTED_HEAD or info['revision'] != EXPECTED_REVISION:
        raise ValueError('Source project head/revision changed')
    if info['source']['sha256'] != EXPECTED_SOURCE_SHA256:
        raise ValueError('Source project musical fingerprint changed')
    return info


def _derived_baseline():
    source = store.read_version(SOURCE)
    baseline = copy.deepcopy(source)
    baseline['notes'] = [copy.deepcopy(n) for n in source['notes']
                         if n['start'] < CONTEXT['end'] and n['end'] > CONTEXT['start']]
    baseline['pedals'] = [copy.deepcopy(e) for e in source.get('pedals', [])
                          if CONTEXT['start'] <= e['time'] <= CONTEXT['end']]
    baseline['version_id'] = 'mf-c-dayongqiaolu-window'
    baseline['parent_version'] = source['version_id']
    for key in ('protection', 'review_marks', 'listening_review', 'candidate',
                'annotations', 'constraints'):
        baseline.pop(key, None)
    validate_piece(baseline)
    plan = dict(version='1', status='user_confirmed', source=source_reference(baseline),
                mode='Strict', selection=copy.deepcopy(EDIT), allowed_range=copy.deepcopy(EDIT),
                included_notes=[], locked_note_ids=[], locked_ranges=[])
    return protect(baseline, plan)


def prepare():
    if OUT.exists():
        raise ValueError('Frozen MF-C output already exists; do not overwrite')
    info = _source_state()
    source_file_sha256 = sha256(SOURCE)
    baseline = _derived_baseline()
    if len(baseline['notes']) != 33:
        raise ValueError('Unexpected minimal-window note count')
    request = build_request(baseline, EXPECTED_REVISION, INTENT,
                            request_id='mf-c-dayongqiaolu-once')
    validate_request(baseline, request)
    payload = __import__('json').dumps(request, ensure_ascii=False, sort_keys=True)
    if '.m4a' in payload.lower() or 'audio_binding' in payload or 'recording_sha256' in payload:
        raise ValueError('Request unexpectedly contains raw-audio metadata')

    OUT.mkdir(parents=True)
    write_json(OUT / 'baseline.json', baseline)
    write_json(OUT / 'request.json', request)
    (OUT / 'intent.txt').write_text(INTENT, encoding='utf-8')
    export_midi(baseline, OUT / 'original.mid')
    store._verify_midi(baseline, OUT / 'original.mid')
    write_json(OUT / 'authorization.json', dict(
        status='explicitly_authorized', user_text='允许', max_calls=1,
        scope=('Existing 大涌橋路 project; derived symbolic MIDI notes, analysis evidence, '
               'range locks and creative intent only; no original audio; one OpenAI call'),
        context_range=CONTEXT, editable_range=EDIT,
        request_file_sha256=sha256(OUT / 'request.json')))
    write_json(OUT / 'freeze.json', dict(
        source_project=str(SOURCE), source_project_file_sha256=source_file_sha256,
        source_head=info['head'], source_revision=info['revision'],
        source_reference=info['source'], context_range=CONTEXT, editable_range=EDIT,
        source_note_count=400, transmitted_note_count=len(baseline['notes']),
        editable_note_count=sum(EDIT['start'] <= n['start'] < n['end'] <= EDIT['end']
                                for n in baseline['notes']),
        baseline_sha256=sha256(OUT / 'baseline.json'),
        request_file_sha256=sha256(OUT / 'request.json'),
        original_midi_sha256=sha256(OUT / 'original.mid'),
        runner_sha256=sha256(Path(__file__)), max_calls=1,
        payload='symbolic request only; no audio bytes or audio path',
        role_status=request['evidence']['melody_roles']['status'],
        diagnosis_status=request['evidence']['melody_diagnosis']['status'],
        state='frozen_not_sent'))
    write_json(OUT / 'status.json', dict(
        state='prepared_not_sent', model_calls=0, request_sha256=request['sha256'],
        source_project_untouched=sha256(SOURCE) == source_file_sha256,
        music_acceptance='not_generated'))
    print(OUT)


def _render(midi, wav):
    executable = (ROOT / 'work/emotion-feasibility/render-tools/fluidsynth/'
                  'fluidsynth-v2.6.1-win10-x64-cpp11/bin/fluidsynth.exe')
    font = ROOT / 'work/emotion-feasibility/render-tools/GeneralUser-GS.sf2'
    result = subprocess.run([
        str(executable), '-ni', '-F', str(wav), '-T', 'wav', '-O', 's16', '-r', '44100',
        '-g', '0.2', '-R', '0', '-C', '0', str(font), str(midi)],
        capture_output=True, text=True, timeout=45)
    if result.returncode:
        raise ValueError('FluidSynth render failed')
    with wave.open(str(wav), 'rb') as stream:
        frames = stream.readframes(stream.getnframes())
        seconds = stream.getnframes() / stream.getframerate()
    if not frames or not any(frames):
        raise ValueError('Rendered WAV is empty')
    return dict(seconds=seconds, bytes=wav.stat().st_size, sha256=sha256(wav))


def run():
    frozen = read_json(OUT / 'freeze.json')
    authorization = read_json(OUT / 'authorization.json')
    checks = ((SOURCE, 'source_project_file_sha256'),
              (OUT / 'baseline.json', 'baseline_sha256'),
              (OUT / 'request.json', 'request_file_sha256'),
              (OUT / 'original.mid', 'original_midi_sha256'),
              (Path(__file__), 'runner_sha256'))
    for path, key in checks:
        if sha256(path) != frozen[key]:
            raise ValueError('Frozen input changed: ' + str(path))
    if (authorization.get('status') != 'explicitly_authorized'
            or authorization.get('max_calls') != 1
            or authorization.get('request_file_sha256') != frozen['request_file_sha256']):
        raise ValueError('Exact one-shot authorization missing')
    _source_state()
    with (OUT / 'attempted.txt').open('x', encoding='utf-8') as marker:
        marker.write('The single authorized OpenAI call started. Never retry this frozen request.\n')

    baseline = read_json(OUT / 'baseline.json')
    request = read_json(OUT / 'request.json')
    try:
        text, call = ChatGPTProvider(proxy='http://127.0.0.1:7890').generate(request)
        (OUT / 'response.txt').write_text(text, encoding='utf-8')
        write_json(OUT / 'call.json', call)
        response = parse_response(text)
        write_json(OUT / 'response.json', response)
        result, pieces = evaluate_response(baseline, request, response)
        write_json(OUT / 'evaluation.json', result)

        render = {}
        versions = [('Original', baseline)]
        by_id = {slot.get('version_id'): slot['strategy'] for slot in result['slots']
                 if slot.get('version_id')}
        versions.extend((by_id[ident], piece) for ident, piece in pieces.items())
        for name, piece in versions:
            folder = OUT / name
            folder.mkdir()
            write_json(folder / 'piece.json', piece)
            export_midi(piece, folder / 'version.mid')
            store._verify_midi(piece, folder / 'version.mid')
            render[name] = _render(folder / 'version.mid', folder / 'audio.wav')

        listening = ['# MF-C 大涌橋路最小片段 A/B', '',
            '范围：3.8–11.2 秒上下文；仅 4.8–10.2 秒允许修改。',
            '原始音频未发送；模型只收到33个派生MIDI音符、分析、范围锁和创作要求。',
            '旋律角色仍为 ambiguous；候选是听验提案，不是审美结论。', '',
            '请先听 Original/audio.wav，再盲听各已验证候选的 audio.wav，记录：',
            '1. 乐句是否更自然；2. 有意呼吸是否被破坏；3. 旋律与其他声部是否更协调；4. 更喜欢原版还是候选。', '']
        for name, _ in versions:
            listening.append(f'- {name}: `{name}/audio.wav`')
        (OUT / 'LISTENING.md').write_text('\n'.join(listening) + '\n', encoding='utf-8')
        source_unchanged = sha256(SOURCE) == frozen['source_project_file_sha256']
        write_json(OUT / 'verification.json', dict(
            source_project_unchanged=source_unchanged, source_head_unchanged=True,
            original_preserved=True, transmitted_note_count=len(baseline['notes']),
            raw_audio_transmitted=False, midi_roundtrip=True, render=render,
            result_status=result['status'], validated_candidates=len(pieces),
            role_status=request['evidence']['melody_roles']['status'],
            diagnosis_status=request['evidence']['melody_diagnosis']['status'],
            human_listening='pending'))
        write_json(OUT / 'status.json', dict(
            state='complete', result_status=result['status'], validated_candidates=len(pieces),
            source_project_unchanged=source_unchanged, retry_allowed=False,
            music_acceptance='pending_user_listening'))
    except BaseException as error:
        write_json(OUT / 'status.json', dict(
            state='failed', error=str(error), retry_allowed=False,
            source_project_unchanged=sha256(SOURCE) == frozen['source_project_file_sha256']))
        raise


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--run', action='store_true')
    arguments = parser.parse_args()
    run() if arguments.run else prepare()
