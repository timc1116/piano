"""R6 existing authorized pop-song development trial; one call, isolated output."""
import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import try_phrase_arrangement as trial
from piano_assistant.candidates import build_request, validate_request
from piano_assistant.model import read_json, write_json, sha256

ROOT = trial.ROOT
OUT = ROOT / 'work/arrangement-R6/pugongying-once'
SOURCE = ROOT / 'work/emotion-feasibility/cases/pugongying/original/piece.json'
INTENT = '''用户希望使用流行曲测试，上一快节奏古典片段的差异听不出来。
本次使用已提供的《蒲公英的约定》钢琴录音转录，保留完整上下文与既有2–12秒修改权限。
在权限内选择一段连贯乐句，保留可辨认的旋律、和声色彩、主要落点和抒情呼吸，发展伴奏组织。
参考流行钢琴中低音与中声部交错、分解和弦、短回应及句尾疏密，选择适合原材料的一种发展方向。
希望听得出有目的的织体变化；仅改力度、延长支撑或降低八度不能单独兑现这个要求。
允许在现有权限内删除并重写所选伴奏及新增起音，不以音数验收，不均匀填满、不加快成快歌。
不要假定最高音全是旋律，保留可识别的动机并说明声部判断不确定性。录音转录可能有错漏。
注意手跨度、跳跃、重叠和踏板浑浊；保持所有硬锁及范围外音符。不能形成合适方案时返回unavailable。'''


def prepare():
    if OUT.exists():
        raise ValueError('Trial already exists; do not overwrite')
    piece = read_json(SOURCE)
    request = build_request(piece, 0, INTENT, request_id='r6-pugongying-once')
    validate_request(piece, request)
    OUT.mkdir(parents=True)
    write_json(OUT / 'baseline.json', piece)
    write_json(OUT / 'request.json', request)
    (OUT / 'instructions.txt').write_text(trial.PROMPT, encoding='utf-8')
    (OUT / 'intent.txt').write_text(INTENT, encoding='utf-8')
    write_json(OUT / 'authorization.json', dict(
        scope='Existing Pugongying symbolic data, same application ChatGPT plan and proxy, no audio',
        basis='2026-10-17 explicit continuing authorization; reaffirmed 2026-10-18; 2026-10-22 continue with pop songs',
        max_calls=1, adoption=False, request_file_sha256=sha256(OUT / 'request.json')))
    write_json(OUT / 'trial.json', dict(
        max_calls=1, source=str(SOURCE), source_sha256=sha256(SOURCE),
        baseline_sha256=sha256(OUT / 'baseline.json'),
        request_sha256=sha256(OUT / 'request.json'),
        instructions_sha256=sha256(OUT / 'instructions.txt'),
        compiler_sha256=sha256(ROOT / 'piano_assistant/arrangement_plan.py'),
        runner_sha256=sha256(Path(__file__)),
        shared_runner_sha256=sha256(Path(trial.__file__)),
        authorization_sha256=sha256(OUT / 'authorization.json'),
        evaluation='Existing pop-song development material; not independent holdout or controlled A/B'))
    write_json(OUT / 'preflight.json', dict(state='prepared_not_sent', request_valid=True,
        notes=len(piece['notes']), protection=piece['protection'], model_calls=0,
        source_unchanged=sha256(SOURCE)==sha256(OUT / 'baseline.json')))
    print(OUT)


def run():
    frozen = read_json(OUT / 'trial.json')
    for path, key in [(Path(__file__), 'runner_sha256'),
                      (Path(trial.__file__), 'shared_runner_sha256'),
                      (OUT / 'authorization.json', 'authorization_sha256')]:
        if sha256(path) != frozen[key]:
            raise ValueError('Frozen runner or authorization changed')
    trial.OUT, trial.SOURCE = OUT, SOURCE
    trial.run()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--run', action='store_true')
    run() if parser.parse_args().run else prepare()
