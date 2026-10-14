"""0.5-C actual CLI verification without audio inference or user sample parsing."""
import argparse
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from piano_assistant.model import new_piece, read_json, sha256, write_json


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', required=True)
    out = Path(parser.parse_args().out).resolve()
    out.mkdir(parents=True, exist_ok=False)
    checks = []

    def check(name, condition):
        checks.append({'name': name, 'passed': bool(condition)})
        write_json(out / 'checks.json', checks)
        assert condition, name

    def cli(name, source):
        run = subprocess.run([sys.executable, '-m', 'piano_assistant', 'analyze', str(source),
                              '--out', str(out / name)], cwd=ROOT, capture_output=True, timeout=120)
        (out / (name + '.stdout.log')).write_bytes(run.stdout)
        (out / (name + '.stderr.log')).write_bytes(run.stderr)
        check(name + ': CLI exit', run.returncode == 0)
        return read_json(out / name / 'analysis.json')

    seed = out / 'source.txt'
    seed.write_text('Synthetic voice motion, labels simulated for testing only.', encoding='utf-8')
    cases = {'motions': ([[48,72],[50,74],[51,73],[51,80],[51,80]], ['bass','melody']),
             'crossing': ([[60,72],[74,58]], ['melody','bass']),
             'multi_inner': ([[60,67],[62,69]], ['inner','inner']),
             'unknown': ([[60],[90]], None)}
    for name, (groups, roles) in cases.items():
        p = new_piece(seed, 'fixture', len(groups)*0.5)
        p['notes'] = [{'id':'%d_%d' % (i,j), 'pitch':pitch, 'start':i*0.5,
                       'end':i*0.5+0.4, 'velocity':80, 'velocity_source':'fixture'}
                      for i,g in enumerate(groups) for j,pitch in enumerate(g)]
        if roles:
            p['annotations'] = {'version':'1', 'notes':[
                {'note_id':n['id'], 'role':{'value':roles[int(n['id'].split('_')[1])], 'status':'user_confirmed'},
                 'hand':{'value':None,'status':'unknown'}, 'locked':True} for n in p['notes']]}
        source = out / (name+'.json')
        write_json(source,p)
        fingerprint = sha256(source)
        a = cli(name, source)
        check(name+': piece unchanged', read_json(out / name / 'piece.json') == p)
        check(name+': source hash unchanged', sha256(source) == fingerprint)
        v = a['voice_leading']
        h = v['hypotheses'][0]
        if name == 'motions':
            check('motions: hand-calculated sequence', [m['motion'] for m in h['motions']] ==
                  ['parallel_semitone','contrary','oblique','stationary'])
            check('motions: common semitone and leap', {'common_pitch','semitone','leap_semitones'} <=
                  {e['distance_kind'] for e in h['edges']})
        elif name == 'crossing':
            check('crossing: remains unknown', h['motions'][0]['crossing'] and h['motions'][0]['motion'] == 'unknown')
        elif name == 'multi_inner':
            check('multi inner: all alternatives retained', len(h['edges']) == 4 and all(e['status']=='ambiguous' for e in h['edges']) and not h['motions'])
        else:
            check('unknown: no forced pairs', v['status']=='unknown' and all(not h['edges'] for h in v['hypotheses']))
        check(name+': no confirmed selection', v['selected_hypothesis'] is None and v['confidence'] is None and not v['confirmed'])
        for file in ('report.md','critique_context.md'):
            check(name+': '+file, 'voice_leading' in (out / name / file).read_text(encoding='utf-8'))

    source = ROOT / 'work/0.4-C/trial-1/constrained/piece.json'
    before, fingerprint = read_json(source), sha256(source)
    midi_hash = sha256(source.with_name('revised.mid'))
    first = cli('protected',source)
    second = cli('reload',out / 'protected/piece.json')
    check('reload: full analysis identical',first == second)
    for name, a in (('protected',first),('reload',second)):
        check(name+': complete protected piece unchanged', read_json(out / name / 'piece.json') == before)
        check(name+': MIDI byte identical',sha256(out / name / 'revised.mid') == midi_hash)
        locations = {n['note_id']:n['location']['start'] for n in a['rhythm']['note_locations']}
        check(name+': edge positions use source note grid', all(
            e['location']['start'] == locations[e['from_note_id']] and e['location']['end'] == locations[e['to_note_id']]
            for h in a['voice_leading']['hypotheses'] for e in h['edges']))
    check('protected original hash unchanged',sha256(source)==fingerprint)
    summary = {'stage':'0.5-C','status':'passed','checks':checks,'output':str(out),'source':str(source),
               'source_sha256':fingerprint,'baseline_midi_sha256':midi_hash,
               'limits':['Synthetic examples and simulated labels only; real accuracy unverified',
                         'No audio inference, sample parsing, or actual user label confirmation']}
    write_json(out / 'verification.json',summary)
    print('Passed %d checks; %s' % (len(checks),out))


if __name__ == '__main__':
    main()
