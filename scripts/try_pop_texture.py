"""R4 local preparation and explicitly authorized one-shot continuation of R3."""
import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import try_phrase_arrangement as trial
from piano_assistant.candidates import build_request, validate_request
from piano_assistant.model import read_json, write_json, sha256

ROOT = trial.ROOT
OUT = ROOT / 'work/arrangement-R4/cs327-pop-once'
SOURCE = ROOT / 'work/arrangement-R3/cs327-once/Experimental/piece.json'
INTENT = '''用户对上一版实际试听反馈：大致上可以抓住乐句感情了，但需要织体再丰富一点，可以参考流行钢琴伴奏。
本次输入就是上一版Experimental，保留其情绪方向，进一步发展23.09至28.79秒的伴奏织体。
保留旋律身份、主要低音到达、和声色彩与句尾呼吸。考虑流动分解和弦、低音与中声部交错、短动机的重复变化及句尾回应，选择适合材料的组织，不必全部使用。
在连贯乐句中实现可辨的伴奏组织和层次变化；仅延音、删音、改力度不能兑现本次丰富织体的要求。
允许删除并重写所选伴奏及新增起音，但不按数量验收，不均匀铺满琶音、不盲目加快、不盖住旋律。
根据原演奏节奏安排疏密，不套固定拍号或量化。流行伴奏仅为本次风格参考，不替换成教程的固定和弦。
独奏钢琴还需承担旋律，注意手的负担、跨度、跳跃与踏板浑浊，不照搬歌手伴奏双手音型。声部身份未经人工确认。
保持原R3九个锚点不变：n000095,n000099,n000101,n000105,n000109,n000110,n000113,n000117,n000121。
这些是已有原型的保留锚点，不声称人工确认旋律。禁止把已删除的n000100写成保留。
只生成一个Experimental方案，如不能满足边界则诚实返回unavailable，不用说明冒充已实现变化。'''
EXTRA = '''
For this continuation use exactly span {"start":23.09,"end":28.79}.
Include all nine anchor IDs named in user intent in anchor_note_ids, unchanged.
The context is the prior Experimental version, not the original recording transcription.
Honor the user's request for richer pop-influenced texture while keeping phrase emotion.
Do not invent a beat grid. Clearly describe the actual recurring attack/voice organization
and how it varies toward the phrase ending. Only claim preservation for IDs that survive.
'''


def prepare():
    if OUT.exists():
        raise ValueError('Frozen output already exists; do not overwrite')
    piece = read_json(SOURCE)
    request = build_request(piece, 18, INTENT, request_id='r4-cs327-pop-once')
    validate_request(piece, request)
    OUT.mkdir(parents=True)
    write_json(OUT / 'baseline.json', piece)
    write_json(OUT / 'request.json', request)
    (OUT / 'intent.txt').write_text(INTENT, encoding='utf-8')
    (OUT / 'instructions.txt').write_text(trial.PROMPT + EXTRA, encoding='utf-8')
    write_json(OUT / 'trial.json', dict(
        max_calls=1, source=str(SOURCE), source_sha256=sha256(SOURCE),
        authorization='Pending explicit authorization for this new frozen request',
        purpose='R3 follow-up with revised intent; development trial, not controlled A/B',
        planned_payload='Symbolic notes, evidence, protection and revised intent via existing proxy to application ChatGPT plan; no audio',
        baseline_sha256=sha256(OUT / 'baseline.json'),
        compiler_sha256=sha256(ROOT / 'piano_assistant/arrangement_plan.py'),
        request_sha256=sha256(OUT / 'request.json'),
        instructions_sha256=sha256(OUT / 'instructions.txt'),
        runner_sha256=sha256(Path(__file__)),
        shared_runner_sha256=sha256(ROOT / 'scripts/try_phrase_arrangement.py')))
    write_json(OUT / 'preflight.json', dict(
        state='prepared_not_sent', request_valid=True, note_count=len(piece['notes']),
        request_sha256=request['sha256'], source_unchanged=True,
        comparison_baseline='R3 Experimental', original_archive_untouched=True,
        model_calls=0, music_acceptance='not_generated'))
    print(OUT)


def run():
    frozen = read_json(OUT / 'trial.json')
    auth = read_json(OUT / 'authorization.json')
    if (auth.get('status') != 'explicitly_authorized'
            or auth.get('request_file_sha256') != frozen['request_sha256']
            or auth.get('max_calls') != 1):
        raise ValueError('Explicit authorization for this frozen request required')
    if (sha256(Path(__file__)) != frozen['runner_sha256']
            or sha256(ROOT / 'scripts/try_phrase_arrangement.py') != frozen['shared_runner_sha256']):
        raise ValueError('Frozen runner changed')
    trial.OUT, trial.SOURCE = OUT, SOURCE
    trial.run()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--run', action='store_true')
    args = parser.parse_args()
    run() if args.run else prepare()
