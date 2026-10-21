"""Exercise the real Tk worker and GS loop on a new copy of an authorized archive."""
import argparse
import json
from pathlib import Path
import shutil
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from piano_assistant import project_store as store
from piano_assistant.candidate_store import list_batches
from piano_assistant.model import sha256, write_json
from piano_assistant.playback import WindowsPlayer
from piano_assistant.review_ui import ReviewWindow, create_root


class ObservedPlayer(WindowsPlayer):
    def __init__(self):
        super().__init__()
        self.starts = []
    def play_piece(self, piece, start, end):
        super().play_piece(piece, start, end)
        self.starts.append(dict(kind='midi', version=piece['version_id'], start=start, end=end))
    def play_recording(self, path, start, end):
        super().play_recording(path, start, end)
        self.starts.append(dict(kind='recording', start=start, end=end))


def run(source, output, generate, proxy):
    source_hash = sha256(source)
    before = store.inspect_project(source)
    output.mkdir(parents=True, exist_ok=False)
    target = output/'candidates.piano'
    shutil.copyfile(source, target)
    root=create_root(); window=ReviewWindow(root, target, player_factory=ObservedPlayer)
    evidence=dict(source=str(source.resolve()), source_sha256=source_hash, observations=[],
                  user_music_acceptance='not_verified')
    try:
        root.update()
        if generate:
            window.proxy.set(proxy or '')
            window.intent.set('保留动机和节奏，在已保存范围和锁内给出三个少量改动的钢琴方向')
            window.start_generation(output=output/'call-1')
            deadline=time.monotonic()+390
            while window.generation is not None:
                root.update()
                if time.monotonic()>deadline:
                    window.cancel_generation()
                    raise RuntimeError('UI generation exceeded verification deadline')
                time.sleep(.03)
            evidence['generation_ui_status']=window.generation_status.get()
        batches=list_batches(target)
        batch=batches[-1]
        assert batch['result']['status']=='complete', window.generation_status.get()
        assert batch['call']['provider']=='chatgpt_plan'
        evidence['call']=batch['call']
        candidate=batch['result']['slots'][0]['version_id']
        window.version.set(candidate); window.select_version()
        window.start.set('2'); window.end.set('4'); window.loop_enabled.set(True)
        for label, start in [('A',lambda:window.play_comparison(0)),
                             ('B',lambda:window.play_comparison(1)),
                             ('recording',window.play_recording)]:
            count=len(window.player.starts)
            start()
            states=[]; deadline=time.monotonic()+12
            while len(window.player.starts)<count+2 and time.monotonic()<deadline:
                root.update(); states.append(window.player.status()); time.sleep(.05)
            assert len(window.player.starts)>=count+2, (label, states)
            assert any(s['mode']=='playing' and s['position_ms']>0 for s in states)
            starts=window.player.starts[count:]
            assert starts[0]==starts[1]
            window.stop(); root.update()
            evidence['observations'].append(dict(label=label, starts=starts, states=states))
        for slot in batch['result']['slots']:
            piece=store.read_version(target, slot['version_id'])
            store.export_version(target, output/slot['strategy'], slot['version_id'])
            store._verify_midi(piece, output/slot['strategy']/'version.mid')
        after=store.inspect_project(target)
        assert after['assets']==before['assets'] and after['head']==before['head']
        assert sha256(source)==source_hash
        evidence.update(status='engineering_verified', revision=after['revision'],
            head_unchanged=True, assets_unchanged=True, source_unchanged=True, midi_roundtrips=3)
    finally:
        if window.generation:
            window.cancel_generation()
            while window.generation:
                root.update(); time.sleep(.05)
        window.close()
    reopened=store.inspect_project(target)
    assert reopened==after
    evidence['reopen_replay']=True
    write_json(output/'verification.json', evidence)
    print(json.dumps(evidence,ensure_ascii=True))


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('source',type=Path)
    parser.add_argument('output',type=Path)
    parser.add_argument('--generate',action='store_true')
    parser.add_argument('--proxy')
    args=parser.parse_args()
    run(args.source,args.output,args.generate,args.proxy)
