"""Build an offline A/B preview of uniform 6/8 timing without saving the project."""

import hashlib
import json
from pathlib import Path
import subprocess
import sys
import wave


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from piano_assistant.correction import apply_correction
from piano_assistant.hesitation import (
    hesitation_plan, uniform_ensemble_timing_proposals)
from piano_assistant.midi_io import export_midi
from piano_assistant import project_store


SOURCE = ROOT / 'work/user-projects/大涌橋路-17-bb53c2c6.piano'
OUT = ROOT / 'work/melody-flow-C/uniform-6-8-pulse-relock-validation'


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def render(midi, wav):
    executable = (ROOT / 'work/emotion-feasibility/render-tools/fluidsynth/'
                  'fluidsynth-v2.6.1-win10-x64-cpp11/bin/fluidsynth.exe')
    font = ROOT / 'work/emotion-feasibility/render-tools/GeneralUser-GS.sf2'
    result = subprocess.run([
        str(executable), '-ni', '-F', str(wav), '-T', 'wav', '-O', 's16', '-r', '44100',
        '-g', '0.2', '-R', '0', '-C', '0', str(font), str(midi)],
        capture_output=True, text=True, timeout=60)
    if result.returncode:
        raise ValueError('FluidSynth render failed: ' + result.stderr[-500:])
    with wave.open(str(wav), 'rb') as stream:
        frames = stream.readframes(stream.getnframes())
        seconds = stream.getnframes()/stream.getframerate()
    if not frames or not any(frames):
        raise ValueError('Rendered WAV is empty')
    return {'seconds': seconds, 'bytes': wav.stat().st_size, 'sha256': sha256(wav)}


def clip(source, target, start=7.4, end=10.7):
    with wave.open(str(source), 'rb') as incoming:
        rate = incoming.getframerate()
        incoming.setpos(round(start*rate))
        frames = incoming.readframes(round((end-start)*rate))
        params = incoming.getparams()
    with wave.open(str(target), 'wb') as outgoing:
        outgoing.setparams(params)
        outgoing.writeframes(frames)
    return {'start': start, 'end': end, 'bytes': target.stat().st_size,
            'sha256': sha256(target)}


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    source_before = sha256(SOURCE)
    piece = project_store.read_version(SOURCE)
    result = uniform_ensemble_timing_proposals(
        piece, pulse_relock_ranges=[(47, 60)],
        melody_freeze_ranges=[(47, 60)])
    proposals = result['proposals']
    plan = hesitation_plan(piece, proposals)
    revised = apply_correction(piece, plan)
    renders = {}
    for name, value in [('Before', piece), ('After', revised)]:
        folder = OUT / name
        folder.mkdir(exist_ok=True)
        midi = folder / 'version.mid'
        wav = folder / 'audio.wav'
        export_midi(value, midi)
        project_store._verify_midi(value, midi)
        renders[name] = render(midi, wav)
        renders[name]['focus_8s'] = clip(
            wav, folder / 'focus-7.4-10.7.wav', 7.4, 10.7)
        renders[name]['focus_19s'] = clip(
            wav, folder / 'focus-18.2-22.3.wav', 18.2, 22.3)
        renders[name]['focus_48s'] = clip(
            wav, folder / 'focus-47.0-60.8.wav', 47.0, 60.8)
    cited = [row for row in proposals if 8 <= row['start_before'] <= 10.5]
    cited_hesitation = [row for row in proposals
                        if 18 <= row['start_before'] <= 22]
    verification = {
        'source_project_unchanged': sha256(SOURCE) == source_before,
        'source_version': piece['version_id'],
        'proposal_count': len(proposals),
        'operation_count': len(plan['operations']),
        'duplicate_target_count': len(proposals)-len({round(row['start_after'], 9)
                                                       for row in proposals}),
        'cited_region': cited,
        'hesitation_19_21_region': cited_hesitation,
        'pulse_relock_47_60': [row for row in proposals
                               if 47 <= row['start_before'] < 60],
        'melody_changes_47_60': [row for row in proposals
                                 if 47 <= row['start_before'] < 60
                                 and row['melody_note_id'] is not None],
        'accompaniment_offbeat_count': sum(
            row['resolution'] == 'sixteenth' and row['melody_note_id'] is None
            for row in proposals),
        'midi_roundtrip': True,
        'render': renders,
        'music_acceptance': 'pending_user_listening',
    }
    (OUT / 'verification.json').write_text(
        json.dumps(verification, ensure_ascii=False, indent=2), encoding='utf-8')
    lines = [
        '# 统一 6/8 时序 A/B', '',
        'Before 是当前工程头的离线渲染；After 把完整和弦/起音组按统一 6/8 节点修整。',
        '普通/持续事件使用八分音符节点，短促或快速事件允许十六分音符节点。',
        '同组和弦音落在同一时刻；未确认伴奏全部落八分正拍，不生成或保留反拍。',
        '48–60秒重新锁定连续八分音符脉冲；该段含旋律的起音组全部冻结，只改纯伴奏。',
        '音高、力度不变；源工程未保存任何修改。', '',
        f'共 {len(proposals)} 组起音候选，涉及 {len(plan["operations"])} 个音符。',
        '请重点比较 7.5–10.5 秒，再听全曲是否有被过度拉直的地方。', '',
        '- Before/focus-7.4-10.7.wav（点名区域）',
        '- After/focus-7.4-10.7.wav（点名区域）',
        '- Before/focus-18.2-22.3.wav（19–21秒hesitation）',
        '- After/focus-18.2-22.3.wav（19–21秒hesitation）',
        '- Before/focus-47.0-60.8.wav（48–60秒原状态）',
        '- After/focus-47.0-60.8.wav（八分脉冲重新锁定；旋律冻结）',
        '- Before/audio.wav（全曲）', '- After/audio.wav（全曲）', '',
        '点名区域：']
    lines.extend('- %.3fs → %.3fs（%+.0fms，%s节点）' % (
        row['start_before'], row['start_after'], row['shift_seconds']*1000,
        '八分' if row['resolution'] == 'eighth' else '十六分') for row in cited)
    (OUT / 'LISTENING.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    print(json.dumps(verification, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
