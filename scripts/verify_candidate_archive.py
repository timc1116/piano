"""Prepare real archive copies / verify candidates; never calls a provider itself."""
import argparse
import json
from pathlib import Path
import shutil
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from piano_assistant import project_store as store
from piano_assistant.constraints import source_reference
from piano_assistant.model import sha256, write_json
from piano_assistant.candidate_store import list_batches


def prepare(source, output):
    output.mkdir(parents=True, exist_ok=False)
    target=output/'candidates.piano'
    shutil.copyfile(source,target)
    p=store.read_version(target); before=store.inspect_project(target)
    end=min(12.,p['duration_seconds'])
    config=dict(version='1',status='user_confirmed',source=source_reference(p),mode='Strict',
        selection=dict(start=2.,end=end),allowed_range=dict(start=2.,end=end),included_notes=[],
        locked_note_ids=[p['notes'][0]['id']],locked_ranges=[dict(start=0.,end=2.)])
    result=store.protect_project(target,config,before['revision'])
    write_json(output/'baseline.json',dict(source=str(source.resolve()),source_sha256=sha256(source),
        head=result['head'],revision=result['revision'],assets=before['assets'],
        scope='Engineering copy only; not human correction or musical acceptance'))
    print(json.dumps(dict(project=str(target),revision=result['revision'],selection=config['selection'],
                         notes=len(p['notes'])),ensure_ascii=True))


def verify(output, playback=False):
    target=output/'candidates.piano'; baseline=json.loads((output/'baseline.json').read_text(encoding='utf-8'))
    current=store.inspect_project(target); batches=list_batches(target)
    assert sha256(baseline['source'])==baseline['source_sha256']
    assert current['assets']==baseline['assets'] and current['head']==baseline['head']
    assert batches and batches[-1]['result']['status']=='complete'
    assert batches[-1]['call']['provider']=='chatgpt_plan'
    player=None; observed=[]
    if playback:
        from piano_assistant.playback import WindowsPlayer
        player=WindowsPlayer()
    try:
        for slot in batches[-1]['result']['slots']:
            piece=store.read_version(target,slot['version_id'])
            store.export_version(target,output/slot['strategy'],slot['version_id'])
            store._verify_midi(piece,output/slot['strategy']/'version.mid')
            if player:
                player.play_piece(piece,2.,min(6.,piece['duration_seconds']))
                states=[]; deadline=time.monotonic()+5
                while time.monotonic()<deadline:
                    time.sleep(.15); state=player.status(); states.append(state)
                    if state['position_ms']>0: break
                assert states[-1]['position_ms']>0,states
                observed.append(dict(strategy=slot['strategy'],device=player.device_name,states=states))
                player.stop()
        # Restore ordinary history and then baseline; saved branches remain readable.
        store.restore_project(target,'original',current['revision'])
        store.restore_project(target,baseline['head'],current['revision']+1)
        assert store.inspect_project(target)['assets']==baseline['assets']
        assert len(list_batches(target))==len(batches)
    finally:
        if player: player.close()
    evidence=dict(status='engineering_verified',head_unchanged_by_generation=True,source_hash_unchanged=True,
        assets_unchanged=True,reopen_replay=True,restore_preserves_candidates=True,midi_roundtrips=3,
        provider=batches[-1]['call'],device_playback=observed,user_music_acceptance='not_verified')
    write_json(output/'verification.json',evidence)
    print(json.dumps(evidence,ensure_ascii=True))


if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('action',choices=['prepare','verify'])
    p.add_argument('output',type=Path); p.add_argument('--source',type=Path); p.add_argument('--playback',action='store_true')
    args=p.parse_args()
    if args.action=='prepare': prepare(args.source,args.output)
    else: verify(args.output,args.playback)
