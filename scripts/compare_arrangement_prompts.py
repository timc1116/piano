"""Bounded real E-case experiment. Explicit generate subcommand makes ONE call.

Both variants use identical enhanced context; only instructions differ (apart from
request identity/prompt provenance). Never ranks aesthetics or adopts candidates.
"""
import argparse
from collections import Counter
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from piano_assistant import project_store as store
from piano_assistant.model import read_json, write_json, sha256
from piano_assistant.candidates import build_request, digest, parse_response, INSTRUCTIONS
from piano_assistant.candidate_store import save_batch, list_batches

INTENT = ('编配试听E：保留原有和声与旋律，改善3.52–10.46秒伴奏的组织和呼吸。'
          '不要重新配和声；这次保留全部已有音符的音高和数量，不增删音符。'
          '可以有目的地调整伴奏起音、结束和力度，探索不同节奏、留白与分解方式，'
          '不移动音符到原和声段以外，不把同一和弦的音挪进下一和弦。'
          '保留疑似旋律的音高、起止和力度；角色不确定时保守处理，说明依据。'
          '原有织体若更合适可明确建议保留，不为凑三版强改；难度接近原版。'
          '所有修改仍受保存的范围与锁约束，未听过原音，不宣称更好听。')


def prepare(out, source):
    out.mkdir(parents=True, exist_ok=False)
    state = store.inspect_project(source)
    write_json(out/'baseline.json', {'source':str(source.resolve()), 'source_sha256':sha256(source),
                                    'state':state, 'intent':INTENT,
                                    'case':'E: real existing broken accompaniment, NOT block-chord case A'})
    for variant in ('old', 'new'):
        folder = out/variant
        folder.mkdir()
        shutil.copyfile(source, folder/'candidates.piano')
    shutil.copyfile(ROOT/'work/v0.6-arrangement-intelligence/instructions-before.txt', out/'old-instructions.txt')
    (out/'new-instructions.txt').write_text(INSTRUCTIONS, encoding='utf-8')


def generate(out, variant, proxy):
    from piano_assistant import candidate_provider
    base = read_json(out/'baseline.json')
    project = out/variant/'candidates.piano'
    folder = out/variant/'call'
    folder.mkdir(exist_ok=False)  # Refuse repeat calls or overwriting failed evidence.
    state = store.inspect_project(project)
    assert state['head']==base['state']['head'] and state['revision']==base['state']['revision']
    piece = store.read_version(project)
    request = build_request(piece, state['revision'], base['intent'])
    request['evidence']['prompt_revision'] = 'phrase_harmony_1_control' if variant=='old' else 'arrangement_judgment_1'
    request['sha256'] = digest({k:v for k,v in request.items() if k!='sha256'})
    instructions = (out/(variant+'-instructions.txt')).read_text(encoding='utf-8')
    write_json(folder/'request.json',request)
    (folder/'instructions.txt').write_text(instructions,encoding='utf-8')
    write_json(folder/'status.json',{'state':'running','variant':variant})
    # Experiment-local override; no production source or global machine setting changes.
    candidate_provider.INSTRUCTIONS = instructions
    try:
        text, call = candidate_provider.ChatGPTProvider(proxy=proxy).generate(request)
        (folder/'response.txt').write_text(text,encoding='utf-8')
        write_json(folder/'call.json',call)
        result = save_batch(project,request,parse_response(text),call,state['revision'])
        write_json(folder/'status.json',result)
        print(variant,result['status'],call['usage'])
    except BaseException as exc:
        write_json(folder/'status.json',{'state':'failed','error':str(exc)})
        raise


def verify(out):
    base=read_json(out/'baseline.json')
    assert sha256(base['source'])==base['source_sha256']
    report={'case':base['case'],'source_hash_unchanged':True,'variants':{},
            'music_acceptance':'pending_user_listening','harmonic_timing_assessment':'requires_event_and_listening_review'}
    requests=[]
    for variant in ('old','new'):
        folder=out/variant; project=folder/'candidates.piano'
        request=read_json(folder/'call/request.json')
        requests.append({k:v for k,v in request.items() if k not in ('request_id','sha256','evidence')})
        requests[-1]['evidence']={k:v for k,v in request['evidence'].items() if k!='prompt_revision'}
        state=store.inspect_project(project)
        assert state['head']==base['state']['head'] and state['assets']==base['state']['assets']
        batch=list_batches(project)[-1]
        before=store.read_version(project)
        old={n['id']:n for n in before['notes']}
        store.export_version(project,folder/'baseline-midi')
        store._verify_midi(before,folder/'baseline-midi/version.mid')
        entries=[]
        for slot in batch['result']['slots']:
            entry=dict(slot)
            if slot['status']=='validated':
                after=store.read_version(project,slot['version_id'])
                new={n['id']:n for n in after['notes']}
                counts=Counter(k for ident in old.keys() & new.keys() for k in ('pitch','start','end','velocity') if old[ident][k]!=new[ident][k])
                entry['event_audit']={'changed_fields':dict(counts),'added':len(new.keys()-old.keys()),
                                      'deleted':len(old.keys()-new.keys()),
                                      'exact_pitch_inventory_preserved':old.keys()==new.keys() and all(old[k]['pitch']==new[k]['pitch'] for k in old),
                                      'not_a_harmony_or_aesthetic_verdict':True}
                store.export_version(project,folder/slot['strategy'],slot['version_id'])
                store._verify_midi(after,folder/slot['strategy']/'version.mid')
                entry['groups']=after['candidate']['plan']['slot']['groups']
            entries.append(entry)
        report['variants'][variant]={'call':batch['call'],'engineering_status':batch['result']['status'],
                                    'head_assets_unchanged':True,'reopen_replay':True,'slots':entries}
    assert requests[0]==requests[1], 'Controlled request content differs'
    report['matched_inputs_except_prompt_provenance_and_request_identity']=True
    write_json(out/'verification.json',report)
    print('Both variants reopened; source/head/assets and exported MIDIs verified. Listening pending.')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=('prepare','generate','verify'))
    parser.add_argument('--out',type=Path,required=True)
    parser.add_argument('--source',type=Path)
    parser.add_argument('--variant',choices=('old','new'))
    parser.add_argument('--proxy')
    args=parser.parse_args()
    if args.action=='prepare':
        if args.source is None: parser.error('--source required')
        prepare(args.out,args.source)
    elif args.action=='generate':
        if args.variant is None: parser.error('--variant required')
        generate(args.out,args.variant,args.proxy)
    else: verify(args.out)
