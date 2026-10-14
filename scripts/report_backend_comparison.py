"""Render a saved comparison; never rerun inference or infer real-audio accuracy."""
import argparse
import json
from pathlib import Path


def render(data):
    jobs = data['jobs']
    lines = ['# 0.2-C 后端统一对比', '', '运行状态：' + data['state'], '',
             '合成夹具使用加法谐波音色，不是真实钢琴。起音容差 50 ms、音高容差 50 cents；一对一匹配。',
             '音符结束和踏板没有可比较的真实标注，指标留空。真实录音没有参考 MIDI，不报告准确率。', '',
             '耗时为每项独立 CLI 进程的墙钟时间，包括加载模型、解码、推理、分析和导出。不是纯模型计时；未控制系统后台负载。', '',
             '| 样本 | 后端 | 状态 | 音符数 | 起音精确率 | 起音召回率 | 起音 F1 | 秒 |',
             '| --- | --- | --- | ---: | ---: | ---: | ---: | ---: |']
    for job in jobs:
        score = job.get('metrics') or {}
        values = [f"{score[key]:.3f}" if key in score else '—' for key in ('onset_precision', 'onset_recall', 'onset_f1')]
        lines.append('| ' + ' | '.join([job['case'], job['backend'], job['status'], str(job.get('notes', '—')),
                                       *values, str(job['wall_seconds'])]) + ' |')
    lines += ['', '以下均值是十类夹具等权宏平均，不能外推到真实钢琴或手机录音。', '']
    for backend in ('basic-pitch', 'transkun'):
        subset = [j for j in jobs if j['backend'] == backend and j.get('metrics') and j['status'] == 'passed']
        if len(subset) == 10:
            value = sum(j['metrics']['onset_f1'] for j in subset) / 10
            lines.append(f'- {backend}：10/10 合成任务成功，宏平均 onset F1 {value:.4f}。')
        else:
            lines.append(f'- {backend}：已完成 {len(subset)}/10 合成指标；不报告完整均值。')
    lines += ['', '| 真实样本后端 | 音符数 | CC64 事件数 | 准确率 |', '| --- | ---: | ---: | --- |']
    for job in jobs:
        if not job['reference_available']:
            lines.append(f"| {job['backend']} | {job.get('notes', '—')} | {job.get('pedal_events', '—')} | 无参考，未评估 |")
    lines += ['', '真实样本的音符数、踏板事件数属于模型输出观察，并非正确率。Basic Pitch 不支持踏板，不能把其空输出当成漏检统计。',
              '真实音频来自此前留存的 Pistachio 前 15 秒，仅本地非商业测试；许可记录见 docs/VALIDATION.md，不分发音频或派生作品。',
              '默认后端尚未调整；选型与质量提示属于 0.2-D。原始证据、来源 hash、引擎版本/参数和失败原因见 comparison.json。', '']
    return '\n'.join(lines)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('directory')
    args = parser.parse_args()
    root = Path(args.directory)
    data = json.loads((root / 'comparison.json').read_text(encoding='utf-8'))
    (root / 'report.md').write_text(render(data), encoding='utf-8')


if __name__ == '__main__':
    main()
