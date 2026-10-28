"""R5: one previously authorized Debussy holdout, using phrase target events."""
import argparse
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import try_phrase_arrangement as trial
from piano_assistant.model import read_json, write_json, sha256
from piano_assistant.candidates import build_request, validate_request
from piano_assistant.protection import protect
from piano_assistant.constraints import source_reference

ROOT = trial.ROOT
OUT = ROOT / 'work/arrangement-R5/debussy-once'
OLD = ROOT / 'work/emotion-feasibility/holdout/evaluation-v4'
SOURCE = ROOT / 'work/emotion-feasibility/holdout/prepared/holdout-3/piece.json'
# Same event contract and compiler as R3/R4; no Cs327-specific span, IDs, or pop recipe.
PROMPT = trial.PROMPT.replace('This is a single Experimental development trial, not three candidates.',
    'This is a single Experimental held-out evaluation, not three candidates.').replace(
    'The intent requests substantial accompaniment development; isolated pitch changes,\nsmall ornaments or uniform delays alone do not fulfill that request.',
    'Follow the actual user intent: substantial accompaniment development is optional when justified.\nRetain effective writing; isolated pitch changes or ornaments must not be described as substantial redesign.')

def prepare():
    plan = read_json(OLD / 'plan.json')['records'][2]
    assert sha256(SOURCE) == plan['piece_sha256']
    assert sha256(OLD / 'holdout-3/intent.txt') == plan['intent_sha256']
    assert not (OLD / 'holdout-3/generation').exists(), 'Holdout already reserved or used'
    auth = read_json(OLD / 'authorization.json')
    assert auth['audio_upload'] is False and 'one generation per work' in auth['scope']
    p = read_json(SOURCE)
    p = protect(p, dict(version='1', status='user_confirmed', source=source_reference(p), mode='Free',
        selection=dict(start=0,end=45), allowed_range=dict(start=0,end=45), included_notes=[],
        locked_note_ids=[], locked_ranges=[]))
    intent = (OLD / 'holdout-3/intent.txt').read_text('utf-8')
    request = build_request(p, 0, intent, request_id='r5-debussy-once')
    validate_request(p, request)
    OUT.mkdir(parents=True, exist_ok=False)
    write_json(OUT / 'baseline.json', p)
    write_json(OUT / 'request.json', request)
    (OUT / 'instructions.txt').write_text(PROMPT, encoding='utf-8')
    (OUT / 'intent.txt').write_text(intent, encoding='utf-8')
    write_json(OUT / 'authorization.json', dict(prior_authorization=str(OLD/'authorization.json'),
        prior_authorization_sha256=sha256(OLD/'authorization.json'), user_continuation='2026-10-22: 继续',
        scope='Previously authorized third public first-45-second excerpt, one generation; no audio; same app account/proxy',
        max_calls=1, request_file_sha256=sha256(OUT/'request.json'), adoption=False))
    write_json(OUT / 'trial.json', dict(max_calls=1, source=str(SOURCE), source_sha256=sha256(SOURCE),
        baseline_sha256=sha256(OUT/'baseline.json'), request_sha256=sha256(OUT/'request.json'),
        instructions_sha256=sha256(OUT/'instructions.txt'),
        compiler_sha256=sha256(ROOT/'piano_assistant/arrangement_plan.py'),
        runner_sha256=sha256(Path(__file__)), shared_runner_sha256=sha256(Path(trial.__file__)),
        authorization_sha256=sha256(OUT/'authorization.json'),
        evaluation='First generation for held-out work using R3/R4 event compiler. Not an A/B against old v4.',
        prompt_change='Remove forced substantial-development assumption; retain original held-out intent; no pop instruction'))
    write_json(OUT/'preflight.json', dict(request_valid=True, note_count=len(p['notes']),
        source_unchanged=True, model_calls=0, music_acceptance='not_generated'))
    print('Prepared: ' + str(OUT))

def run():
    frozen = read_json(OUT/'trial.json')
    for path,key in [(Path(__file__),'runner_sha256'),(Path(trial.__file__),'shared_runner_sha256'),
                     (OUT/'authorization.json','authorization_sha256')]:
        assert sha256(path)==frozen[key], 'Frozen runner or authorization changed'
    auth=read_json(OUT/'authorization.json')
    assert sha256(Path(auth['prior_authorization']))==auth['prior_authorization_sha256']
    assert auth['request_file_sha256']==sha256(OUT/'request.json') and auth['max_calls']==1
    assert not (OUT/'attempted.txt').exists(), 'No retries'
    # Reserve the old runner path too: it uses exclusive mkdir, so cannot later consume a second call.
    reserved=OLD/'holdout-3/generation'
    reserved.mkdir(exist_ok=False)
    write_json(reserved/'status.json', dict(state='reserved_for_R5', output=str(OUT),
        reason='Single unused authorization moved to phrase-target evaluation; old v4 runner must not run'))
    trial.OUT,trial.SOURCE=OUT,SOURCE
    trial.run()
    write_json(reserved/'status.json', dict(state='consumed_by_R5', output=str(OUT),
        result=read_json(OUT/'status.json'), retry_allowed=False))

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--run',action='store_true')
    run() if parser.parse_args().run else prepare()
