"""Create three offline, bolder melody-flow listening variants.

No provider, credentials or network access.  The saved strict protection range
and candidate validator remain authoritative; the source project is read-only.
"""
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from piano_assistant.candidates import apply_candidate
from piano_assistant.constraints import source_reference
from piano_assistant.midi_io import export_midi
from piano_assistant.model import read_json, sha256, write_json
from piano_assistant.revision import compare
from piano_assistant import project_store as store
from scripts.try_melody_ab import _render


ROOT = Path(__file__).resolve().parents[1]
SOURCE_PROJECT = ROOT / 'work/user-projects/大涌橋路-17-bb53c2c6.piano'
BASELINE = ROOT / 'work/melody-flow-C/dayongqiaolu-confirmed-once/baseline.json'
OUT = ROOT / 'work/melody-flow-C/bold-local-variants'


def operation(op, note_id, reason, values=None):
    row = dict(op=op, note_id=note_id, reason=reason)
    if values is not None:
        row['set'] = values
    return row


def slot(strategy, reason, operations):
    return dict(strategy=strategy, status='proposed', reason=reason,
                groups=[dict(id='bold-melody-bridge', reason=reason, operations=operations)])


def main():
    if OUT.exists():
        raise FileExistsError(OUT)
    baseline = read_json(BASELINE)
    source_hash = sha256(SOURCE_PROJECT)
    request_sha = hashlib.sha256(json.dumps({
        'kind': 'offline_bold_melody_variants_1',
        'source': source_reference(baseline),
        'user_feedback': '这些修改都没有变得更流畅 请大胆一点',
        'design': 'B-A-G bridge; G-B-A pickup; combined bridge'
    }, sort_keys=True, ensure_ascii=False).encode('utf-8')).hexdigest()

    bridge_a = [
        operation('update', 'n000013', 'Shorten B4 to make room for a stepwise A4 bridge.',
                  dict(end=5.88)),
        operation('add', 'local-bold-a4', 'Connect the confirmed B4 to G4 through A4.',
                  dict(pitch=69, start=5.98, end=6.43, velocity=60)),
    ]
    pickup_b = [
        operation('add', 'local-bold-b4', 'Recall B4 as a chord-tone pickup from G4 into A4.',
                  dict(pitch=71, start=7.62, end=7.96, velocity=57)),
    ]
    designs = [
        ('Stepwise', slot('Conservative',
            '明显改写B4到G4的连接：缩短原B4并插入A4，形成B–A–G下行。', bridge_a)),
        ('Pickup', slot('Balanced',
            '在G4到A4之间加入呼应前文的B4和弦音，形成G–B–A的主动连接。', pickup_b)),
        ('FullBridge', slot('Experimental',
            '同时采用B–A–G下行与G–B–A回接，形成更连续、更有方向的完整旋律桥。',
            bridge_a + pickup_b)),
    ]

    OUT.mkdir(parents=True)
    versions = [('Original', baseline)]
    summaries = []
    for name, candidate_slot in designs:
        plan = dict(version='1', kind='creative_candidate', source=source_reference(baseline),
                    request_sha256=request_sha, slot=candidate_slot)
        candidate = apply_candidate(baseline, plan)
        versions.append((name, candidate))
        summaries.append(dict(name=name, reason=candidate_slot['reason'],
                              comparison=compare(baseline, candidate)))

    rendered = {}
    for name, piece in versions:
        folder = OUT / name
        folder.mkdir()
        write_json(folder / 'piece.json', piece)
        export_midi(piece, folder / 'version.mid')
        store._verify_midi(piece, folder / 'version.mid')
        rendered[name] = _render(folder / 'version.mid', folder / 'audio.wav')

    write_json(OUT / 'evaluation.json', dict(
        status='validated_offline_listening_proposals', model_calls=0,
        source_project_unchanged=sha256(SOURCE_PROJECT) == source_hash,
        request_sha256=request_sha, candidates=summaries, render=rendered,
        music_acceptance='pending_user_listening'))
    (OUT / 'LISTENING.md').write_text(
        '# MF-C 大胆旋律连接：本地试听\n\n'
        '没有模型调用，原工程未改。先盲听，再看差异。\n\n'
        '- Original：原版 B–G–A–G\n'
        '- Stepwise：B–A–G，下行级进桥\n'
        '- Pickup：G–B–A，回忆前文B音的上行回接\n'
        '- FullBridge：同时采用两种连接\n', encoding='utf-8')
    print(OUT)


if __name__ == '__main__':
    main()
