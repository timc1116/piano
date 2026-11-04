"""Synthetic end-to-end MIDI tests with authored timing references, no model."""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import mido
from piano_assistant import beat_review as br
from tests.test_beat_review import cases


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', required=True)
    args = parser.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=False)
    result = {}
    for name, (onsets, truth) in cases().items():
        if not onsets:
            result[name] = dict(status='unknown', beats=[], basis='no onsets; no MIDI inference')
            assert br.propose([], 0, 15)['inference']['status'] == 'unknown'
            continue
        midi = mido.MidiFile(ticks_per_beat=960)
        track = mido.MidiTrack()
        midi.tracks.append(track)
        # Arbitrary 100 BPM MIDI encoding, unrelated to the performed pulses.
        track.append(mido.MetaMessage('set_tempo', tempo=600000))
        events = []
        for t in onsets:
            events.extend([(round(t*1600), mido.Message('note_on', note=60, velocity=75)),
                           (round((t+.06)*1600), mido.Message('note_off', note=60))])
        previous = 0
        for tick, msg in sorted(events, key=lambda x: x[0]):
            track.append(msg.copy(time=tick-previous))
            previous = tick
        track.append(mido.MetaMessage('end_of_track', time=24000-previous))
        path = out/(name+'.mid')
        midi.save(path)
        before = br.digest(path.read_bytes())
        d = br.new_candidate(dict(kind='midi', path=str(path.resolve())), 0, 15)
        head = br.History(out/(name+'.sqlite')).append(d, 0)
        detected = [r['seconds'] for r in d['beats']]
        distances = [min(abs(t-r) for r in truth) for t in detected] if truth else []
        covered = [min(abs(t-r) for r in detected) for t in truth] if detected else []
        result[name] = dict(status=d['inference']['status'], reference=truth, detected=detected,
            reference_basis='authored ideal pulse seconds before MIDI encoding; no acoustic onset extraction',
            candidate_to_reference_max_error_ms=max(distances)*1000 if distances else None,
            reference_coverage_70ms=sum(x<=.07 for x in covered)/len(truth) if truth else None,
            candidate_fraction_70ms=sum(x<=.07 for x in distances)/len(distances) if distances else None,
            source_unchanged=br.digest(path.read_bytes())==before,
            save_reload_equal=br.History(out/(name+'.sqlite')).read()==head,
            downbeats_known=any(r['downbeat'] is not None for r in d['beats']),
            meter_known=any(r['meter'] for r in d['beats']))
        assert result[name]['source_unchanged'] and result[name]['save_reload_equal']
        assert not result[name]['downbeats_known'] and not result[name]['meter_known']
        if name in ('constant', 'accelerando', 'ritardando', 'pause', 'ambiguous_downbeat'):
            assert result[name]['reference_coverage_70ms']==1 and result[name]['candidate_to_reference_max_error_ms']<.4
    (out/'results.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({name: {k: v[k] for k in ('status', 'candidate_to_reference_max_error_ms', 'reference_coverage_70ms') if k in v}
                      for name, v in result.items()}, indent=2))


if __name__ == '__main__':
    main()
