"""Reproducible ten-case M1 course evidence. Synthetic fixtures only."""
import argparse
import copy
import json
from pathlib import Path
import sys
from threading import Event
from unittest.mock import patch
import wave

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import mido
from piano_assistant import symbolic_m1 as m1, symbolic_source as src, climax_midi as cm
from piano_assistant import project_store as store
from piano_assistant.climax import Cancelled, edit_document
from piano_assistant.constraints import source_reference
from piano_assistant.model import new_piece


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False)+'\n', encoding='utf8')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', required=True)
    args = parser.parse_args()
    root = Path(args.out).resolve()
    root.mkdir(parents=True, exist_ok=False)
    records = []
    def run(ident, purpose, operation, expected, fn):
        inputs = {
            'T1-F01': 'mock-source.mid', 'T1-F02': 'mock-source.mid + config.json',
            'T1-F03': 'request/context.json + mock-proposal.json', 'T1-F04': 'result/arranged.mid',
            'T1-F05': 'mock-proposal.json with invalid pitch/range/velocity',
            'T1-F06': 'mock-proposal.json with wrong source hash',
            'T1-F07': 'mock-project.piano + project-request/context.json + correction fixture',
            'T1-F08': 'mock-project.piano + unknown/dirty editor probes',
            'T1-F09': 'request/context.json + mock-proposal.json + injected failure/cancellation',
            'T1-F10': 'result/arranged.mid + synthetic manifest padding'}
        record = dict(id=ident, purpose=purpose, input=inputs[ident]+'; synthetic only',
                      operation=operation, expected=expected, evidence_path=str(root/'test-records.json'))
        try:
            record.update(actual=fn(), status='passed')
        except Exception as error:
            record.update(actual=type(error).__name__+': '+str(error), status='failed')
        records.append(record)
        write_json(root/'test-records.json', dict(kind='mock_engineering_not_music', tests=records))

    def reject(call):
        try:
            call()
        except (ValueError, OSError, Cancelled) as error:
            return type(error).__name__+': '+str(error)
        raise AssertionError('Expected rejection did not occur')

    midi = mido.MidiFile(type=1, ticks_per_beat=480)
    midi.tracks = [mido.MidiTrack([
        mido.MetaMessage('set_tempo', tempo=480000),
        mido.MetaMessage('time_signature', numerator=3, denominator=4),
        mido.MetaMessage('set_tempo', tempo=600000, time=480),
        mido.MetaMessage('set_tempo', tempo=300000, time=480),
        mido.MetaMessage('time_signature', numerator=6, denominator=8),
        mido.MetaMessage('end_of_track', time=1440)]), mido.MidiTrack([
        mido.Message('program_change', channel=2, program=0),
        mido.Message('control_change', channel=2, control=64, value=127),
        mido.Message('note_on', channel=2, note=60, velocity=70, time=120),
        mido.Message('pitchwheel', channel=2, pitch=200, time=240),
        mido.Message('control_change', channel=2, control=11, value=85, time=120),
        mido.Message('note_off', channel=2, note=60, velocity=20, time=620),
        mido.Message('note_on', channel=2, note=64, velocity=80, time=340),
        mido.Message('note_off', channel=2, note=64, time=240),
        mido.Message('control_change', channel=2, control=64, value=0, time=240),
        mido.MetaMessage('end_of_track', time=480)])]
    source = root/'mock-source.mid'
    midi.save(source)
    cfg = dict(schema=m1.CONFIG, selection=dict(start_tick=0, end_tick=1920, context_start_tick=0, context_end_tick=2400),
               target=dict(id='mock-violin', name='Mock violin', channel=1, program=40, bank_msb=0,
                           bank_lsb=0, range=[55, 96], polyphony=1),
               intent=dict(input_role='B', emotion=None, climax_tick=None))
    write_json(root/'config.json', cfg)
    req = m1.export_request('midi', source, cfg, root/'request')
    prop = dict(schema=m1.PROPOSAL, request_id=req['request_id'], source=req['source'], track=cfg['target'], notes=[
        dict(id='mock-1', pitch=61, start_tick=240, end_tick=1101, velocity=65),
        dict(id='mock-2', pitch=68, start_tick=1200, end_tick=1800, velocity=75)])
    write_json(root/'mock-proposal.json', prop)
    raw = (root/'mock-proposal.json').read_bytes()

    def times():
        info = src.inspect_midi(source.read_bytes())
        clock = info['clock']
        assert abs(clock.to_seconds(960)-1.08) < 1e-12
        assert all(clock.to_tick(clock.to_seconds(t)) == t for t in range(2401))
        assert len(info['meter_map']) == 2
        return dict(exact_tick_roundtrips=2401, tempo_changes=3, meter_changes=2, tick_960_seconds=1.08)
    run('T1-F01', 'Variable tempo/meter and pickup timing', 'Map ticks 0..2400 to seconds and back', '2401 exact roundtrips', times)

    def context():
        assert req['notes'][0]['start_tick'] == 120 and req['evidence']['melody'] is None
        assert req['source']['midi_sha256'] == cm.digest(source.read_bytes())
        return dict(schema=req['schema'], request_id=req['request_id'], bar_inference=False,
                    artifact='request/context.json')
    run('T1-F02', 'Readable context and uncertainty', 'Export and inspect request', 'Exact source and event IDs; unknown roles not invented', context)

    def append():
        result = m1.import_proposal(req, raw, root/'result', provenance='mock')
        assert result['added_music_tracks'] == 1
        return dict(result, artifact='result/verification.json')
    run('T1-F03', 'Source preservation and one added track', 'Compile, export, read back; compare every source event', 'One music track plus metadata; source unchanged', append)

    def edit():
        doc = cm.import_arranged_midi(root/'result'/'arranged.mid')
        edited = edit_document(doc, 'mock-violin', note_id='mock-1', changes={'velocity':31})
        path = root/'edited.mid'
        path.write_bytes(cm.export_bytes(edited))
        with src.capture('midi', source) as snap:
            result = m1.verify_roundtrip(snap, edited, path)
        assert cm.import_arranged_midi(path)['tracks'][0]['notes'][0]['velocity'] == 31
        return dict(result, artifact='edited.mid')
    run('T1-F04', 'Independent note editing', 'Edit new-note velocity; re-export/read', 'Original source unchanged; edit retained', edit)

    def invalid():
        errors = {}
        for field, value in [('pitch',128), ('end_tick',1921), ('velocity',0)]:
            bad = copy.deepcopy(prop)
            bad['notes'][0][field] = value
            errors[field] = reject(lambda: m1.import_proposal(req, cm.canonical(bad), root/('invalid-'+field), provenance='mock'))
            assert not (root/('invalid-'+field)).exists()
        return errors
    run('T1-F05', 'Invalid pitch, time range and velocity', 'Import three invalid proposals', 'All rejected, no published directory', invalid)

    def wrong_source():
        bad = copy.deepcopy(prop)
        bad['source']['midi_sha256'] = '0'*64
        message = reject(lambda: m1.import_proposal(req, cm.canonical(bad), root/'wrong-source', provenance='mock'))
        assert not (root/'wrong-source').exists()
        return message
    run('T1-F06', 'Wrong source binding', 'Import proposal with altered source hash', 'source_mismatch and no output', wrong_source)

    # Saved-project fixture has no asserted encoding tempo map. This avoids
    # pretending that the legacy fixed-tempo correction exporter preserves one.
    audio = root/'mock-silence.wav'
    with wave.open(str(audio), 'wb') as stream:
        stream.setparams((1, 2, 8000, 0, 'NONE', 'not compressed'))
        stream.writeframes(b'\0\0'*16000)
    with src.capture('midi', source) as snap:
        piece = new_piece(audio, dict(name='mock-fixture'), snap['piece']['duration_seconds'])
        piece['notes'], piece['pedals'], piece['meter'] = snap['piece']['notes'], snap['piece']['pedals'], snap['piece']['meter']
    piece_path = root/'mock-piece.json'
    write_json(piece_path, piece)
    project = root/'mock-project.piano'
    ah = cm.digest(audio.read_bytes())
    store.create_project(project, audio, audio, piece_path, source,
                         dict(recording_sha256=ah, input_sha256=ah, start_seconds=0, end_seconds=piece['duration_seconds']))
    def observer():
        with store._connection(project) as db:
            state, _, versions, _ = store._load(db)
            return dict(has_draft=False, head=state[1], revision=state[2], piece_sha256=cm.digest(cm.canonical(versions[state[1]]['piece'])))
    project_req = m1.export_request('project', project, cfg, root/'project-request', editor_state=observer)

    def stale():
        current = store.read_version(project)
        change = dict(version='1', kind='transcription_correction', source=source_reference(current), operations=[
            dict(op='update', note_id=current['notes'][0]['id'], set={'pitch':62}, reason='mock test only')])
        store.correct_project(project, change, 0)
        p = dict(prop, request_id=project_req['request_id'], source=project_req['source'])
        message = reject(lambda: m1.import_proposal(project_req, cm.canonical(p), root/'stale', provenance='mock', editor_state=observer))
        assert 'stale_source' in message and not (root/'stale').exists()
        return dict(error=message, current_revision=1, requested_revision=0)
    run('T1-F07', 'Current saved project version', 'Correct mock project after request; import old proposal', 'Old head/revision rejected', stale)

    def draft():
        unknown = reject(lambda: m1.export_request('project', project, cfg, root/'unknown-draft'))
        dirty = observer()
        dirty['has_draft'] = True
        unsaved = reject(lambda: m1.export_request('project', project, cfg, root/'dirty-draft', editor_state=lambda: dirty))
        assert not (root/'unknown-draft').exists() and not (root/'dirty-draft').exists()
        return dict(unknown=unknown, dirty=unsaved)
    run('T1-F08', 'Unknown and unsaved editor state', 'Try no state probe and dirty probe', 'Both rejected without saving/discarding', draft)

    def atomic():
        with patch.object(m1, '_write', side_effect=OSError('mock disk full')):
            error = reject(lambda: m1.import_proposal(req, raw, root/'write-failure', provenance='mock'))
        cancel = Event()
        cancel.set()
        cancelled = reject(lambda: m1.import_proposal(req, raw, root/'cancelled', provenance='mock', cancel=cancel))
        assert not (root/'write-failure').exists() and not (root/'cancelled').exists()
        assert not list(root.glob('.m1-pending-*'))
        return dict(write_error=error, cancellation=cancelled, partial_publication=False)
    run('T1-F09', 'Failure/cancellation atomicity', 'Inject disk error and cancel', 'No apparent successful output or pending directories', atomic)

    def chunks():
        doc = cm.import_arranged_midi(root/'result'/'arranged.mid')
        doc['warnings'].append('mock manifest padding '*20000)
        path = root/'chunked.mid'
        path.write_bytes(cm.export_bytes(doc))
        encoded, _ = cm.read_midi(path.read_bytes())
        parts = [m for m in encoded.tracks[-1] if m.type == 'text']
        assert len(parts) > 1 and cm.has_arrangement_manifest(encoded)
        assert cm.source_bytes(cm.import_arranged_midi(path)) == source.read_bytes()
        encoded.tracks[-1] = mido.MidiTrack(list(reversed(parts)))
        shuffled = root/'chunked-reversed.mid'
        encoded.save(shuffled)
        assert cm.source_bytes(cm.import_arranged_midi(shuffled)) == source.read_bytes()
        del encoded.tracks[-1][0]
        bad = root/'chunked-missing.mid'
        encoded.save(bad)
        rejected = reject(lambda: cm.import_arranged_midi(bad))
        return dict(chunks=len(parts), ordered_and_reversed='passed', missing_chunk=rejected,
                    gui='see test_symbolic_m1_ui.py and full-tests.xml; no audio played')
    run('T1-F10', 'Chunk metadata compatibility', 'Actual 400000-character chunk threshold, reverse, remove chunk', 'Valid chunks roundtrip; missing chunk rejected', chunks)
    report = dict(kind='mock_engineering_not_music', passed=sum(t['status']=='passed' for t in records),
                  failed=sum(t['status']=='failed' for t in records), tests=records,
                  source_sha256=cm.digest(source.read_bytes()), musical_acceptance=None)
    write_json(root/'test-records.json', report)
    print(json.dumps(dict(passed=report['passed'], failed=report['failed'], evidence=str(root/'test-records.json'))))
    return 1 if report['failed'] else 0


if __name__ == '__main__':
    raise SystemExit(main())
