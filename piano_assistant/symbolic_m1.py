"""Isolated, offline M1 request/proposal compiler. Never composes notes."""
import argparse
import copy
import json
import os
from pathlib import Path
import shutil
import tempfile
import uuid

from .climax import SCHEMA, checkpoint, validate_document
from .climax_midi import (canonical, digest, export_bytes, import_arranged_midi,
                          read_midi, source_bytes)
from .symbolic_source import (capture, events_of, fail, integer, quarter,
                              source_document)

REQUEST = 'piano-m1-context-1'
PROPOSAL = 'piano-m1-proposal-1'
CONFIG = 'piano-m1-config-1'
JSON_LIMIT = 32 * 1024 * 1024


def fields(value, required, label):
    if not isinstance(value, dict) or set(value) != set(required.split()):
        fail('invalid_fields', label + ' requires exactly: ' + required)


def strict_json(raw):
    if len(raw) > JSON_LIMIT:
        fail('invalid_json', 'JSON exceeds 32 MiB')
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                fail('invalid_json', 'Duplicate key: ' + key)
            result[key] = value
        return result
    def constant(value):
        fail('invalid_json', 'Non-finite value: ' + value)
    try:
        return json.loads(raw, object_pairs_hook=pairs, parse_constant=constant)
    except (UnicodeError, json.JSONDecodeError) as error:
        fail('invalid_json', str(error))


def validate_config(config, snapshot):
    fields(config, 'schema selection target intent', 'config')
    if config['schema'] != CONFIG:
        fail('invalid_schema', 'Expected ' + CONFIG)
    scope, target, intent = config['selection'], config['target'], config['intent']
    fields(scope, 'start_tick end_tick context_start_tick context_end_tick', 'selection')
    clock = snapshot['info']['clock']
    for key, value in scope.items():
        integer(value, key, 0, clock.end_tick)
    if not 0 <= scope['context_start_tick'] <= scope['start_tick'] < scope['end_tick'] <= scope['context_end_tick']:
        fail('invalid_range', 'Require context_start <= start < end <= context_end')
    if clock.to_seconds(scope['end_tick']) > snapshot['piece']['duration_seconds'] + 1e-9:
        fail('invalid_range', 'Selection exceeds saved piece duration')
    fields(target, 'id name channel program bank_msb bank_lsb range polyphony', 'target')
    for key in ('id', 'name'):
        if not isinstance(target[key], str) or not target[key].strip() or len(target[key]) > 128:
            fail('invalid_target', key + ' must be nonempty text <=128 characters')
    integer(target['channel'], 'channel', 0, 15)
    if target['channel'] == 9 or target['channel'] in clock.used_channels:
        fail('channel_collision', 'Choose a free non-percussion MIDI channel (zero-based)')
    for key in ('program', 'bank_msb', 'bank_lsb'):
        integer(target[key], key, 0, 127)
    if not isinstance(target['range'], list) or len(target['range']) != 2:
        fail('invalid_range', 'Instrument range requires [lowest, highest]')
    low, high = target['range']
    integer(low, 'lowest pitch', 0, 127)
    integer(high, 'highest pitch', low, 127)
    integer(target['polyphony'], 'polyphony', 1, 8)
    fields(intent, 'input_role emotion climax_tick', 'intent')
    if intent['input_role'] not in ('A', 'B', 'unknown'):
        fail('invalid_intent', 'input_role is A, B or unknown')
    if intent['emotion'] is not None and not isinstance(intent['emotion'], str):
        fail('invalid_intent', 'emotion is text or null')
    if intent['climax_tick'] is not None:
        integer(intent['climax_tick'], 'climax_tick', scope['start_tick'], scope['end_tick'])


def make_request(snapshot, config):
    validate_config(config, snapshot)
    info, scope = snapshot['info'], config['selection']
    clock = info['clock']
    lo, hi = scope['context_start_tick'], scope['context_end_tick']
    notes = []
    for note in snapshot['notes']:
        if note['start_tick'] < hi and note['end_tick'] > lo:
            value = dict(note)
            value['pitch_name'] = ('C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B')[note['pitch'] % 12] + str(note['pitch']//12-1)
            value['start_quarters'] = quarter(note['start_tick'], clock.resolution)
            value['duration_quarters'] = quarter(note['end_tick']-note['start_tick'], clock.resolution)
            notes.append(value)
    controls = ('control_change', 'program_change', 'pitchwheel', 'aftertouch', 'polytouch', 'sysex')
    piece = snapshot['piece']
    payload = dict(schema=REQUEST, operation='M1', source=copy.deepcopy(snapshot['identity']),
                   config=copy.deepcopy(config), ppq=clock.resolution,
                   source_track_count=len(info['midi'].tracks), source_end_tick=clock.end_tick,
                   tempo_map=info['tempo_map'], meter_map=info['meter_map'], notes=notes,
                   events=[e for e in info['events'] if lo <= e['tick'] <= hi],
                   control_history_before_context=[e for e in info['events'] if e['tick'] < lo and e['message']['type'] in controls],
                   time_bounds={key.replace('_tick', '_seconds'): clock.to_seconds(value) for key, value in scope.items()},
                   comparison=snapshot['comparison'],
                   evidence=dict(annotations=copy.deepcopy(piece.get('annotations')), time_grid=copy.deepcopy(piece.get('time_grid')),
                                 melody=None, harmony=None, phrases=None,
                                 basis='saved_annotations_only_no_new_inference'),
                   uncertainty=['Encoding quarter units are not confirmed musical beats or bars.',
                                'No bar numbers inferred; unknown pickup, roles, harmony and emotion stay unknown.',
                                'Source transcription accuracy and musical quality have not been evaluated.'],
                   constraints=dict(source_events='frozen', added_music_tracks=1, metadata_tracks=1,
                                    notes='integer_absolute_ticks_only', controller_proposals='unsupported_in_v1'))
    payload['request_id'] = digest(canonical(payload))
    return payload


def check_request(request, snapshot):
    if not isinstance(request, dict) or request.get('schema') != REQUEST:
        fail('invalid_schema', 'Expected ' + REQUEST)
    if canonical(request.get('source')) != canonical(snapshot['identity']):
        fail('stale_source', 'Source hash/head/revision changed; export a new request for the current saved version')
    rebuilt = make_request(snapshot, request.get('config'))
    if canonical(request) != canonical(rebuilt):
        fail('request_mismatch', 'Request context or request_id changed; re-export instead of editing it')


def compile_proposal(snapshot, request, proposal, *, provenance):
    check_request(request, snapshot)
    if provenance not in ('mock', 'manual', 'model'):
        fail('invalid_provenance', 'Operator must declare mock, manual or model')
    fields(proposal, 'schema request_id source track notes', 'proposal')
    if proposal['schema'] != PROPOSAL:
        fail('invalid_schema', 'Expected ' + PROPOSAL)
    if proposal['request_id'] != request['request_id'] or canonical(proposal['source']) != canonical(request['source']):
        fail('source_mismatch', 'Proposal does not belong to this request/source version')
    if canonical(proposal['track']) != canonical(request['config']['target']):
        fail('target_mismatch', 'Only the exact requested track and instrument are allowed')
    if not isinstance(proposal['notes'], list) or not 1 <= len(proposal['notes']) <= 4096:
        fail('invalid_notes', 'Expected 1..4096 explicit proposed notes')
    scope, target, clock = request['config']['selection'], proposal['track'], snapshot['info']['clock']
    ids, notes = set(), []
    for note in proposal['notes']:
        fields(note, 'id pitch start_tick end_tick velocity', 'note')
        if not isinstance(note['id'], str) or not note['id'] or len(note['id']) > 128 or note['id'] in ids:
            fail('invalid_note_id', 'Note IDs must be unique nonempty strings <=128 characters')
        ids.add(note['id'])
        integer(note['pitch'], 'pitch', *target['range'])
        integer(note['velocity'], 'velocity', 1, 127)
        a = integer(note['start_tick'], 'start_tick', scope['start_tick'], scope['end_tick'])
        b = integer(note['end_tick'], 'end_tick', scope['start_tick'], scope['end_tick'])
        if b <= a:
            fail('invalid_duration', 'Each note requires end_tick > start_tick')
        if clock.to_tick(clock.to_seconds(a)) != a or clock.to_tick(clock.to_seconds(b)) != b:
            fail('time_resolution', 'Proposed ticks cannot survive the existing MIDI adapter')
        notes.append(dict(id=note['id'], pitch=note['pitch'], velocity=note['velocity'],
                          start=clock.to_seconds(a), end=clock.to_seconds(b)))
    track = dict(copy.deepcopy(target), notes=notes, controllers=[], is_drum=False,
                 role={'A': 'main_melody', 'B': 'complementary_melody', 'unknown': 'unspecified'}[request['config']['intent']['input_role']],
                 gain_db=0., pan=0., muted=False, articulation='sustained-gm')
    # Restrict edits too: document context == target interval, while the request
    # retains wider reading context. This prevents the old editor expanding M1.
    a, b = clock.to_seconds(scope['start_tick']), clock.to_seconds(scope['end_tick'])
    doc = dict(schema=SCHEMA, id='m1-'+uuid.uuid4().hex, revision=0, parent_revision=None,
               source=source_document(snapshot), selection=dict(start=a, end=b, context_start=a, context_end=b,
               timing_basis='source_midi_absolute_ticks'), tracks=[track], generator='symbolic_m1_import_'+provenance,
               mood=dict(requested='auto', effective='unknown', basis='M1 intent stored; no inferred emotion'),
               analysis={}, plan=[], warnings=['Engineering proposal; not musical acceptance. Provenance: '+provenance],
               m1=dict(schema=PROPOSAL, request_id=request['request_id'], source=request['source'],
                       target_range=dict(start_tick=scope['start_tick'], end_tick=scope['end_tick']),
                       provenance=provenance, intent=request['config']['intent'], proposal=copy.deepcopy(proposal)))
    return validate_document(doc)


def verify_roundtrip(snapshot, document, path):
    raw = Path(path).read_bytes()
    midi, clock = read_midi(raw)
    original = snapshot['info']['midi']
    count = len(original.tracks)
    if midi.ticks_per_beat != original.ticks_per_beat or len(midi.tracks) != count + 2:
        fail('roundtrip_failure', 'Expected original PPQ, one music track and one metadata track')
    if [[m.dict() for m in t] for t in midi.tracks[:count]] != [[m.dict() for m in t] for t in original.tracks]:
        fail('roundtrip_failure', 'Source messages or order changed')
    restored = import_arranged_midi(path)
    if source_bytes(restored) != snapshot['raw'] or restored['source'] != document['source']:
        fail('roundtrip_failure', 'Embedded original source changed')
    before, after = document['tracks'][0], restored['tracks'][0]
    def signatures(track):
        return sorted((n['id'], n['pitch'], n['velocity'], clock.to_tick(n['start']), clock.to_tick(n['end']))
                      for n in track['notes'])
    if signatures(before) != signatures(after) or any(before[k] != after[k] for k in ('id', 'program', 'channel')):
        fail('roundtrip_failure', 'Added notes, timing, IDs or routing changed')
    return dict(status='passed', source_sha256=digest(snapshot['raw']), output_sha256=digest(raw),
                source_events=len(events_of(original)), source_tracks=count, added_music_tracks=1, metadata_tracks=1,
                added_notes=len(after['notes']), source_event_comparison='all_messages_order_delta_and_absolute_ticks',
                note_comparison='id_pitch_velocity_exact_ticks', musical_acceptance=None)


def _write(path, data):
    with Path(path).open('xb') as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())


def _publish(stage, output):
    if output.exists():
        raise FileExistsError('Output exists; choose a new directory: ' + str(output))
    # On the supported Windows platform rename never replaces an existing dir.
    os.rename(stage, output)


def _fresh(snapshot, editor_state):
    identity = snapshot['identity']
    with capture(identity['kind'], identity['path'], editor_state=editor_state) as current:
        if current['identity'] != identity:
            fail('stale_source', 'Source changed before publication; export a new request')


def export_request(kind, source, config, output, *, editor_state=None, cancel=None):
    output = Path(output).resolve()
    if output.exists():
        raise FileExistsError(str(output))
    output.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix='.m1-pending-', dir=output.parent))
    try:
        with capture(kind, source, editor_state=editor_state, lock=True) as snapshot:
            request = make_request(snapshot, config)
            _write(stage/'context.json', canonical(request))
            template = dict(schema=PROPOSAL, request_id=request['request_id'], source=request['source'],
                            track=config['target'], notes=[])
            _write(stage/'proposal-template.json', canonical(template))
            _write(stage/'PROMPT.txt', (
                'M1 only. Read context.json. Preserve every source event. Produce exactly one JSON proposal using '
                'proposal-template.json, with actual note objects {id,pitch,start_tick,end_tick,velocity}. '
                'Use absolute integer ticks; do not output seconds, inferred bars or changes to source tracks. '
                'Respect the exact target, range, polyphony and intent. A means main melody over accompaniment; '
                'B means complementary melody with an existing melody. Unknown facts remain unknown. '
                'Do not invent source IDs. No model has been called by this tool.\n').encode('utf8'))
            checkpoint(cancel)
            _fresh(snapshot, editor_state)
            _publish(stage, output)
        return request
    finally:
        if stage.exists():
            shutil.rmtree(stage)


def import_proposal(request, raw_proposal, output, *, provenance, editor_state=None, cancel=None):
    """Compile and verify in a private directory; publish the whole bundle last."""
    proposal = strict_json(raw_proposal)
    output = Path(output).resolve()
    if output.exists():
        raise FileExistsError(str(output))
    source = request.get('source', {})
    output.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix='.m1-pending-', dir=output.parent))
    try:
        with capture(source.get('kind'), source.get('path', ''), editor_state=editor_state, lock=True) as snapshot:
            checkpoint(cancel)
            doc = compile_proposal(snapshot, request, proposal, provenance=provenance)
            _write(stage/'proposal-original.json', raw_proposal)
            _write(stage/'context.json', canonical(request))
            _write(stage/'arrangement.climax.json', canonical(doc))
            _write(stage/'arranged.mid', export_bytes(doc))
            report = verify_roundtrip(snapshot, doc, stage/'arranged.mid')
            report.update(provenance=provenance, request_id=request['request_id'], comparison=snapshot['comparison'])
            _write(stage/'verification.json', canonical(report))
            checkpoint(cancel)
            _fresh(snapshot, editor_state)
            _publish(stage, output)
        return report
    finally:
        if stage.exists():
            shutil.rmtree(stage)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    export = sub.add_parser('export')
    group = export.add_mutually_exclusive_group(required=True)
    group.add_argument('--midi')
    group.add_argument('--project')
    export.add_argument('--config', required=True)
    importer = sub.add_parser('import')
    importer.add_argument('--request', required=True)
    importer.add_argument('--proposal', required=True)
    importer.add_argument('--provenance', choices=('mock', 'manual', 'model'), required=True)
    for command in (export, importer):
        command.add_argument('--out', required=True)
        command.add_argument('--editor-closed', action='store_true', help='Explicit operator declaration; not automatic draft detection')
        command.add_argument('--saved-head')
        command.add_argument('--saved-revision', type=int)
        command.add_argument('--saved-piece-sha256')
    args = parser.parse_args(argv)
    editor_state = None
    if args.editor_closed:
        if None in (args.saved_head, args.saved_revision, args.saved_piece_sha256):
            parser.error('Closed editor requires --saved-head, --saved-revision and --saved-piece-sha256')
        editor_state = lambda: dict(has_draft=False, head=args.saved_head, revision=args.saved_revision,
                                    piece_sha256=args.saved_piece_sha256, basis='operator_declared_editor_closed')
    try:
        if args.command == 'export':
            result = export_request('project' if args.project else 'midi', args.project or args.midi,
                                    strict_json(Path(args.config).read_bytes()), args.out, editor_state=editor_state)
            print(json.dumps(dict(status='exported', request_id=result['request_id'], output=str(Path(args.out).resolve()))))
        else:
            result = import_proposal(strict_json(Path(args.request).read_bytes()), Path(args.proposal).read_bytes(),
                                     args.out, provenance=args.provenance, editor_state=editor_state)
            print(json.dumps(result))
    except (ValueError, OSError, KeyError, TypeError) as error:
        parser.exit(2, str(error)+'\n')


if __name__ == '__main__':
    main()
