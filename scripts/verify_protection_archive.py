"""Exercise protection on copies of existing real archives; no inference/review."""
import argparse
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from piano_assistant import project_store as store
from piano_assistant.constraints import source_reference
from piano_assistant.model import read_json, sha256, write_json
from piano_assistant.revision import apply_edits


def run(output):
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    report = dict(status='running', inference='not_rerun', human_corrections='not_performed', samples=[])
    try:
        for sample in ('pugongying', 'cs327'):
            source = ROOT/'work/v0.6-stage3A/real-archives'/sample/'reopened.piano'
            before_hash = sha256(source)
            project = output/(sample+'.piano')
            shutil.copyfile(source, project)
            initial = store.inspect_project(project)
            p = store.read_version(project)
            n = p['notes'][0]
            proposal = dict(version='1',status='user_confirmed',source=source_reference(p),mode='Strict',
                            selection=dict(start=0,end=p['duration_seconds']),
                            allowed_range=dict(start=0,end=p['duration_seconds']),
                            included_notes=[],locked_note_ids=[n['id']],
                            locked_ranges=[dict(start=n['start'],end=n['end'])])
            protected = store.protect_project(project,proposal,initial['revision'])
            current = store.read_version(project)
            correction = dict(version='1',kind='transcription_correction',source=source_reference(current),
                              operations=[dict(op='update',note_id=n['id'],
                                               set=dict(velocity=n['velocity']+(1 if n['velocity']<127 else -1)),
                                               reason='Rejected mechanical diagnostic only')])
            snapshot = project.read_bytes()
            try:
                store.correct_project(project,correction,protected['revision'])
            except ValueError as exc:
                assert 'locked' in str(exc)
            else:
                raise AssertionError('Locked edit accepted')
            assert project.read_bytes()==snapshot
            folder=output/sample
            store.export_version(project,folder)
            store._verify_midi(current,folder/'version.mid')
            store.restore_project(project,'original',protected['revision'])
            store.restore_project(project,protected['head'],protected['revision']+1)
            restored=store.read_version(project)
            final=store.inspect_project(project)
            checks=dict(source_archive_unchanged=sha256(source)==before_hash,
                        assets_unchanged=initial['assets']==final['assets'],
                        protection_survives_reopen_restore=restored==current,
                        original_notes_unchanged=current['notes']==p['notes'],
                        pedal_tempo_unchanged=all(current[k]==p[k] for k in ('pedals','tempo','meter')),
                        initial_version_unchanged=initial['versions'][0]==final['versions'][0],
                        protection_midi_bytes_equal=sha256(folder/'version.mid')==initial['versions'][0]['midi_hash'],
                        rejected_edit_atomic=True, not_marked_reviewed=final['review_status']=='not_verified')
            assert all(checks.values()), checks
            write_json(output/(sample+'-status.json'),final)
            report['samples'].append(dict(sample=sample,source_sha256=before_hash,checks=checks))
        base=read_json(ROOT/'examples/midi_reference/piece.json')
        for name in ('A','B','C'):
            result=apply_edits(base,read_json(ROOT/('examples/plan_'+name+'.json')))
            assert result['notes']!=base['notes']
        report.update(status='passed', rebound_examples=3)
    except Exception as exc:
        report.update(status='failed',error=str(exc))
        raise
    finally:
        write_json(output/'verification.json',report)
    print(report['status'],sum(len(s['checks']) for s in report['samples']),'archive checks; 3 examples')


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--out',required=True)
    run(parser.parse_args().out)
