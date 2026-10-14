"""Actual 0.5-D CLI checks; synthetic fixtures and saved protected reference only."""
import argparse
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from piano_assistant.model import new_piece, read_json, write_json, sha256
from piano_assistant.midi_io import export_midi


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--out',required=True)
    out = Path(parser.parse_args().out).resolve()
    out.mkdir(parents=True,exist_ok=False)
    checks = []

    def check(name,value):
        checks.append({'name':name,'passed':bool(value)})
        write_json(out/'checks.json',checks)
        assert value,name

    def cli(name,source):
        run = subprocess.run([sys.executable,'-m','piano_assistant','analyze',str(source),'--out',str(out/name)],
                             cwd=ROOT,capture_output=True,timeout=120)
        (out/(name+'.stdout.log')).write_bytes(run.stdout)
        (out/(name+'.stderr.log')).write_bytes(run.stderr)
        check(name+': CLI exit',run.returncode == 0)
        return read_json(out/name/'analysis.json')

    seed = out/'source.txt'
    seed.write_text('Synthetic melodic relationships; not user audio.',encoding='utf-8')
    cases = {
        'repeat':([60,62,61]*2,[0,.5,1,1.5,2,2.5],[.3]*6,'exact_repeat'),
        'transposed':([60,62,61,65,67,66],[0,.5,1,1.5,2,2.5],[.3]*6,'transposed'),
        'rhythm_changed':([60,62,61]*2,[0,.5,1,1.5,2,2.8],[.3]*6,'rhythm_changed'),
        'scaled':([60,62,61]*2,[0,.5,1,1.5,2.5,3.5],[.3]*3+[.6]*3,'rhythm_changed'),
        'tempo_grid':([60,62,61]*2,[0,.5,1,1.5,2.5,3.5],[.3]*3+[.6]*3,'exact_repeat'),
        'sequence':([60,62,61,62,64,63,64,66,65],[i*.5 for i in range(9)],[.3]*9,'transposed'),
        'unknown':([60,62,61,63,62,64],[0,0,.5,.5,1,1],[.3]*6,None),
        'syncopation':([60,62,61],[.25,.75,1.25],[.4]*3,None),
        'sections':([60,62,61]*2,[0,.5,1,4,4.5,5],[.3]*6,'exact_repeat'),
    }
    for name,(pitches,starts,durations,kind) in cases.items():
        p = new_piece(seed,'fixture',max(s+d for s,d in zip(starts,durations)))
        p['notes'] = [{'id':'n%d'%i,'pitch':pitch,'start':s,'end':s+d,'velocity':80,'velocity_source':'fixture'}
                      for i,(pitch,s,d) in enumerate(zip(pitches,starts,durations))]
        if name in ('tempo_grid','syncopation'):
            p['time_grid'] = {'version':'1','status':'user_confirmed','origin_seconds':0,
                             'tempo_map':[{'beat':0,'bpm':120}],
                             'meter_map':[{'bar':1,'numerator':4,'denominator':4}],'pickup_quarters':0}
            if name == 'tempo_grid':
                p['time_grid']['tempo_map'].append({'beat':3,'bpm':60})
        source = out/(name+'.json')
        write_json(source,p)
        fingerprint = sha256(source)
        baseline = out/(name+'.baseline.mid')
        export_midi(p,baseline)
        a = cli(name,source)
        r = a['melodic_structure']
        check(name+': source unchanged',sha256(source)==fingerprint)
        check(name+': complete piece unchanged',read_json(out/name/'piece.json')==p)
        check(name+': MIDI unchanged',sha256(out/name/'transcription.mid')==sha256(baseline))
        check(name+': no forced identity or form',not r['confirmed'] and r['confidence'] is None and r['structure']['form_label'] is None)
        if kind:
            fragments = {f['id']:f for f in r['fragments']}
            pairs = [v for v in r['relationships'] if fragments[v['from_fragment_id']]['note_ids']==['n0','n1','n2']
                     and fragments[v['to_fragment_id']]['note_ids']==['n3','n4','n5']]
            check(name+': hand-calculated relationship',len(pairs)==1 and pairs[0]['kind']==kind)
            if name == 'scaled':
                check('scaled: factor two',pairs[0]['rhythm_relation']=='uniform_scale' and pairs[0]['rhythm_scale']==2)
            if name == 'tempo_grid':
                check('tempo grid: musical time features',pairs[0]['rhythm_basis']=='quarter_beats')
        if name == 'sequence':
            check('sequence: equal two-semitone steps',len(r['sequence_candidates'])==1 and r['sequence_candidates'][0]['shift_semitones']==2)
        if name == 'unknown':
            check('ambiguous: no forced fragments',r['status']=='unknown' and not r['fragments'])
        if name == 'syncopation':
            check('syncopation: three held offbeats',[s['crossed_pulse']['beat'] for s in r['syncopation']['checks']]==[1,2,3])
        if name == 'sections':
            check('sections: gap boundary',[(s['start'],s['end']) for s in r['structure']['section_boundaries']]==[(1.3,4)])
        for f in ('report.md','critique_context.md'):
            check(name+': '+f,'melodic_structure' in (out/name/f).read_text(encoding='utf-8'))

    source = ROOT/'work/0.4-C/trial-1/constrained/piece.json'
    before,fingerprint = read_json(source),sha256(source)
    baseline = sha256(source.with_name('revised.mid'))
    first = cli('protected',source)
    second = cli('reload',out/'protected/piece.json')
    check('reload: full analysis identical',first==second)
    for name,a in (('protected',first),('reload',second)):
        check(name+': complete protected piece unchanged',read_json(out/name/'piece.json')==before)
        check(name+': MIDI byte identical',sha256(out/name/'revised.mid')==baseline)
        note_map = {n['id']:n for n in before['notes']}
        locations = {r['note_id']:r['location'] for r in a['rhythm']['note_locations']}
        check(name+': fragment original coordinates',all(f['location']['start']==locations[f['note_ids'][0]]['start'] and
              f['end']==max(note_map[k]['end'] for k in f['note_ids']) for f in a['melodic_structure']['fragments']))
    check('protected original source hash unchanged',sha256(source)==fingerprint)
    summary = {'stage':'0.5-D','status':'passed','checks':checks,'output':str(out),'source':str(source),
               'source_sha256':fingerprint,'baseline_midi_sha256':baseline,
               'limitations':['Synthetic cases and simulated grid only; real accuracy unverified',
                              'No inference, installations, user music parsing, or actual user confirmation']}
    write_json(out/'verification.json',summary)
    print('Passed %d checks; %s'%(len(checks),out))


if __name__ == '__main__':
    main()
