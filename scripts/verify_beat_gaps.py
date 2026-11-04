"""Retain MIDI end-to-end synthetic gap results with authored missing-beat truth."""
import argparse
import json
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import mido
from piano_assistant import beat_review as br
from piano_assistant.beat_gap_suggestions import suggest_gaps,inferred
from tests.test_beat_gap_suggestions import synthetic_cases


def write(path,data):path.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',required=True);args=p.parse_args()
    out=Path(args.out);out.mkdir(parents=True,exist_ok=False)
    report={}
    for name,(timeline,indices,truth) in synthetic_cases().items():
        midi=mido.MidiFile(ticks_per_beat=960);track=mido.MidiTrack();midi.tracks.append(track)
        track.append(mido.MetaMessage('set_tempo',tempo=600000))
        events=[]
        for i in indices:
            t=timeline[i]
            events.extend([(round(t*1600),mido.Message('note_on',note=60,velocity=75)),
                           (round((t+.06)*1600),mido.Message('note_off',note=60))])
        previous=0
        for tick,msg in sorted(events,key=lambda e:e[0]):
            track.append(msg.copy(time=tick-previous));previous=tick
        end=timeline[-1]+1
        track.append(mido.MetaMessage('end_of_track',time=round(end*1600)-previous))
        path=out/(name+'.mid');midi.save(path);before=br.digest(path.read_bytes())
        original=br.new_candidate(dict(kind='midi',path=str(path.resolve())),0,end-.001)
        suggestion=suggest_gaps(original)
        generated=[r['seconds'] for r in suggestion['beats'] if inferred(r)]
        errors=[abs(a-b) for a,b in zip(generated,truth)] if len(generated)==len(truth) else []
        assert len(generated)==len(truth),(name,generated,truth)
        assert all(x<.002 for x in errors),(name,errors)
        assert [r for r in suggestion['beats'] if not inferred(r)]==original['beats']
        saved=br.History(out/(name+'.sqlite')).append(suggestion,0)
        assert br.History(out/(name+'.sqlite')).read()==saved
        assert br.digest(path.read_bytes())==before
        write(out/(name+'-original.json'),original);write(out/(name+'-suggested.json'),saved)
        report[name]=dict(reference_missing_seconds=truth,suggested_seconds=generated,
            maximum_error_ms=max(errors)*1000 if errors else None,source_unchanged=True,save_reload_equal=True,
            original_points_preserved=True,confirmed=False,
            basis='Authored synthetic ideal-pulse timing, encoded as MIDI at arbitrary 100 BPM; not real-music accuracy',
            unknown_reasons=[e['reason'] for e in suggestion['gap_suggestions']['assessments'] if e['status']=='unknown'])
    write(out/'results.json',report)
    print(json.dumps(report,indent=2))


if __name__=='__main__':main()
