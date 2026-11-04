"""Create an offline candidate/audition bundle; no confirmations or music writes."""
import argparse
import csv
import html
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np
import soundfile as sf
from piano_assistant import beat_review as br
from piano_assistant.audio import decode_audio


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--midi', required=True)
    parser.add_argument('--start', required=True, type=float)
    parser.add_argument('--end', required=True, type=float)
    parser.add_argument('--audio')
    parser.add_argument('--audio-offset', type=float, help='Explicit recording = MIDI seconds + offset; not acoustically verified')
    parser.add_argument('--out', required=True)
    parser.add_argument('--synth', help='Existing FluidSynth executable; never installed/downloaded')
    parser.add_argument('--soundfont', help='Existing authorized soundfont')
    args = parser.parse_args()
    spec = dict(kind='midi', path=str(Path(args.midi).resolve()))
    if args.audio:
        if args.audio_offset is None:
            parser.error('--audio requires an explicit --audio-offset, even if zero')
        spec.update(audio=str(Path(args.audio).resolve()), audio_offset_seconds=args.audio_offset)
    paths = [Path(spec['path'])] + ([Path(spec['audio'])] if args.audio else [])
    hashes = {str(p): br.digest(p.read_bytes()) for p in paths}
    document = br.new_candidate(spec, args.start, args.end)
    out = Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=False)
    saved = br.History(out/'review.sqlite').append(document, 0)
    write(out/'candidate.json', saved)
    write(out/'optional-model-context.candidate.json', br.model_context(saved, include_candidates=True))
    with (out/'beats.csv').open('w', encoding='utf-8-sig', newline='') as stream:
        writer = csv.writer(stream)
        writer.writerow(['id', 'source_midi_seconds', 'player_seconds', 'downbeat', 'meter', 'confidence', 'break_before'])
        for row in saved['beats']:
            writer.writerow([row['id'], row['seconds'], row['seconds']-args.start, 'unknown', 'unknown', 'low', row['break_before']])
    audio_files = []
    if args.audio:
        decode_audio(args.audio, out/'decoded-recording.wav')
        samples, sr = sf.read(str(out/'decoded-recording.wav'), dtype='float32')
        start = round((args.start+args.audio_offset)*sr)
        count = round((args.end-args.start)*sr)
        original = samples[start:start+count]
        if len(original) != count:
            raise ValueError('Declared audio mapping exceeds audio duration')
        sf.write(str(out/'A-recording.wav'), original, sr, subtype='PCM_24')
        mixed = br.render_clicks(samples, sr, saved, args.audio_offset)
        sf.write(str(out/'B-recording-candidate-clicks.wav'), mixed, sr, subtype='PCM_24')
        audio_files.extend([('A-recording.wav', 'A 原录音（登记偏移，未声学验证）'),
                            ('B-recording-candidate-clicks.wav', 'B 原录音 + 低可信度候选点击（所有首拍未知）')])
    if args.synth or args.soundfont:
        if not args.synth or not args.soundfont or not Path(args.synth).is_file() or not Path(args.soundfont).is_file():
            raise ValueError('Both existing synth and soundfont files are required')
        command = [str(Path(args.synth).resolve()), '-ni', '-F', str(out/'midi-full.wav'),
                   '-r', '22050', '-g', '0.6', str(Path(args.soundfont).resolve()), spec['path']]
        result = subprocess.run(command, capture_output=True, text=True, timeout=120)
        (out/'render.log').write_text(result.stdout+'\n'+result.stderr, encoding='utf-8')
        result.check_returncode()
        samples, sr = sf.read(str(out/'midi-full.wav'), dtype='float32', always_2d=True)
        samples = np.mean(samples, axis=1)
        start, count = round(args.start*sr), round((args.end-args.start)*sr)
        clip = samples[start:start+count]
        if len(clip) != count:
            raise ValueError('Rendered MIDI shorter than selection')
        sf.write(str(out/'C-saved-midi.wav'), clip, sr, subtype='PCM_24')
        clicks = br.render_clicks(samples, sr, saved)
        sf.write(str(out/'D-midi-candidate-clicks.wav'), clicks, sr, subtype='PCM_24')
        audio_files.extend([('C-saved-midi.wav', 'C 已选 MIDI 原演奏时序（现有 GeneralUser 钢琴）'),
                            ('D-midi-candidate-clicks.wav', 'D MIDI + 同一候选点击')])
        write(out/'render-provenance.json', dict(command=command, soundfont_sha256=br.digest(Path(args.soundfont).read_bytes()),
            synth_sha256=br.digest(Path(args.synth).read_bytes()), input_midi_sha256=hashes[spec['path']],
            note_changes=0, render_full_midi_before_crop=True))
    br.require_fresh(saved)
    assert hashes == {str(p): br.digest(p.read_bytes()) for p in paths}
    checks = []
    for name, label in audio_files:
        y, sr = sf.read(str(out/name))
        checks.append(dict(file=name, sample_rate=sr, frames=len(y), duration=len(y)/sr,
                           peak=float(np.max(np.abs(y))), finite=bool(np.isfinite(y).all()),
                           sha256=br.digest((out/name).read_bytes())))
    write(out/'verification.json', dict(status='engineering_complete_user_listening_pending',
        sources_before=hashes, sources_after={str(p): br.digest(p.read_bytes()) for p in paths},
        source_files_unchanged=True, audio=checks, candidate_count=len(saved['beats']),
        manual_reference=None, real_music_accuracy=None, confirmed=False,
        alignment=saved['source']['alignment_status'], source_method=br.METHOD,
        installation=False, downloads=False, cloud_music_upload=False, violin_generation=False))
    tracks = ''.join('<h3>%s</h3><audio controls preload="metadata" src="%s"></audio>' % (html.escape(label), name) for name, label in audio_files)
    lines = ''.join('<tr><td>%d</td><td>%.6f</td><td>%.6f</td><td>%s</td></tr>' %
                    (i+1, r['seconds'], r['seconds']-args.start, '前方断开/未知' if r['break_before'] else '低可信度连续候选')
                    for i, r in enumerate(saved['beats']))
    marks = ''.join('<line x1="%.2f" x2="%.2f" y1="10" y2="90" stroke="#426ec0"/>' %
                    ((r['seconds']-args.start)/(args.end-args.start)*1000, (r['seconds']-args.start)/(args.end-args.start)*1000) for r in saved['beats'])
    (out/'LISTEN.html').write_text('''<!doctype html><html lang="zh"><meta charset="utf-8"><title>未确认拍点听审</title>
<style>body{font:17px system-ui;max-width:1000px;margin:32px auto;background:#f7f6f2;color:#222}audio{width:100%%}td,th{padding:6px 20px;border-bottom:1px solid #ccc}code{overflow-wrap:anywhere}svg{width:100%%}</style>
<h1>拍点候选 · 等待你的听审</h1><p>原曲 %.5f–%.5f 秒；播放器 0 秒 = 原曲 %.5f 秒。共 %d 个低可信度候选；拍号、首拍和小节线全部未知。</p>
<p>候选仅来自 MIDI 起音。录音按登记偏移单独播放，二者尚未声学对齐验证。点击可能是细分或切分音；没有人工答案，不报告识别准确率。</p>
%s<svg viewBox="0 0 1000 100" role="img" aria-label="候选拍点时间线">%s</svg>
<p>蓝线仅表示候选时刻，未确认每线是一拍。修改请启动现有 Tk 拍点编辑窗口；本页为生成时的静态听审快照，编辑后请在窗口内试听。</p>
<p>从项目根目录运行：<br><code>.venv/Scripts/python.exe -m piano_assistant.beat_review_ui --archive "%s"</code></p>
<p>双击添加、单击选择后拖动、删除、设置首拍和拍号、撤销/重做；“我已听审”才确认。“取消”不保存未提交修改。历史版本保留，恢复后须重新确认。</p>
<table><tr><th>序号</th><th>原曲秒</th><th>播放器秒</th><th>状态</th></tr>%s</table>
<p>未调用音乐生成模型，未生成小提琴；未改写 MIDI 或录音。请反馈拍点位置、脉冲层级、首拍与拍号；允许无法判断。</p></html>''' %
        (args.start, args.end, args.start, len(saved['beats']), tracks, marks, html.escape(str(out/'review.sqlite')), lines), encoding='utf-8')
    print(json.dumps(dict(output=str(out), candidates=len(saved['beats']), confirmed=False), ensure_ascii=False))


if __name__ == '__main__':
    main()
