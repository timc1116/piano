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
# Scale the value for json limit.
JSON_LIMIT = 32 * 1024 * 1024


def fields(value, required, label):
    if not isinstance(value, dict) or set(value) != set(required.split()):
        # Fail.
        fail('invalid_fields', label + ' requires exactly: ' + required)


def strict_json(raw):
    # Handle the case where len(raw) > JSON_LIMIT.
    if len(raw) > JSON_LIMIT:
        # Fail.
        fail('invalid_json', 'JSON exceeds 32 MiB')
    def pairs(items):
        result = {}
        # Process key, value from items.
        for key, value in items:
            # Handle the case where key in result.
            if key in result:
                # Fail.
                fail('invalid_json', 'Duplicate key: ' + key)
            result[key] = value
        return result
    def constant(value):
        # Fail.
        fail('invalid_json', 'Non-finite value: ' + value)
    try:
        return json.loads(raw, object_pairs_hook=pairs, parse_constant=constant)
    except (UnicodeError, json.JSONDecodeError) as error:
        # Fail.
        fail('invalid_json', str(error))


# Validate config.
def validate_config(config, snapshot):
    # Fields.
    fields(config, 'schema selection target intent', 'config')
    # Handle the case where config['schema'] != CONFIG.
    if config['schema'] != CONFIG:
        # Fail.
        fail('invalid_schema', 'Expected ' + CONFIG)
    scope, target, intent = config['selection'], config['target'], config['intent']
    # Fields.
    fields(scope, 'start_tick end_tick context_start_tick context_end_tick', 'selection')
    clock = snapshot['info']['clock']
    # Process key, value from scope.items().
    for key, value in scope.items():
        # Integer.
        integer(value, key, 0, clock.end_tick)
    if not 0 <= scope['context_start_tick'] <= scope['start_tick'] < scope['end_tick'] <= scope['context_end_tick']:
        # Fail.
        fail('invalid_range', 'Require context_start <= start < end <= context_end')
    if clock.to_seconds(scope['end_tick']) > snapshot['piece']['duration_seconds'] + 1e-9:
        # Fail.
        fail('invalid_range', 'Selection exceeds saved piece duration')
    # Fields.
    fields(target, 'id name channel program bank_msb bank_lsb range polyphony', 'target')
    # Process key from ('id', 'name').
    for key in ('id', 'name'):
        if not isinstance(target[key], str) or not target[key].strip() or len(target[key]) > 128:
            # Fail.
            fail('invalid_target', key + ' must be nonempty text <=128 characters')
    # Integer.
    integer(target['channel'], 'channel', 0, 15)
    if target['channel'] == 9 or target['channel'] in clock.used_channels:
        # Fail.
        fail('channel_collision', 'Choose a free non-percussion MIDI channel (zero-based)')
    # Process key from ('program', 'bank_msb', 'bank_lsb').
    for key in ('program', 'bank_msb', 'bank_lsb'):
        # Integer.
        integer(target[key], key, 0, 127)
    if not isinstance(target['range'], list) or len(target['range']) != 2:
        # Fail.
        fail('invalid_range', 'Instrument range requires [lowest, highest]')
    low, high = target['range']
    # Integer.
    integer(low, 'lowest pitch', 0, 127)
    # Integer.
    integer(high, 'highest pitch', low, 127)
    # Integer.
    integer(target['polyphony'], 'polyphony', 1, 8)
    # Fields.
    fields(intent, 'input_role emotion climax_tick', 'intent')
    # Handle the case where intent['input_role'] not in ('A', 'B', 'unknown').
    if intent['input_role'] not in ('A', 'B', 'unknown'):
        # Fail.
        fail('invalid_intent', 'input_role is A, B or unknown')
    if intent['emotion'] is not None and not isinstance(intent['emotion'], str):
        # Fail.
        fail('invalid_intent', 'emotion is text or null')
    # Use the available intent['climax_tick'].
    if intent['climax_tick'] is not None:
        # Integer.
        integer(intent['climax_tick'], 'climax_tick', scope['start_tick'], scope['end_tick'])


def make_request(snapshot, config):
    # Validate config.
    validate_config(config, snapshot)
    info, scope = snapshot['info'], config['selection']
    clock = info['clock']
    lo, hi = scope['context_start_tick'], scope['context_end_tick']
    notes = []
    # Process note from snapshot['notes'].
    for note in snapshot['notes']:
        # Handle the case where note['start_tick'] < hi and note['end_tick'] > lo.
        if note['start_tick'] < hi and note['end_tick'] > lo:
            # Snapshot value as a dict.
            value = dict(note)
            # Combine the values for value['pitch_name'].
            value['pitch_name'] = ('C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B')[note['pitch'] % 12] + str(note['pitch']//12-1)
            # Use quarter to compute value['start_quarters'].
            value['start_quarters'] = quarter(note['start_tick'], clock.resolution)
            # Use quarter to compute value['duration_quarters'].
            value['duration_quarters'] = quarter(note['end_tick']-note['start_tick'], clock.resolution)
            # Collect value in notes.
            notes.append(value)
    controls = ('control_change', 'program_change', 'pitchwheel', 'aftertouch', 'polytouch', 'sysex')
    piece = snapshot['piece']
    # Snapshot payload as a dict.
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
    # Use digest to compute payload['request_id'].
    payload['request_id'] = digest(canonical(payload))
    return payload


# Check request.
def check_request(request, snapshot):
    if not isinstance(request, dict) or request.get('schema') != REQUEST:
        # Fail.
        fail('invalid_schema', 'Expected ' + REQUEST)
    if canonical(request.get('source')) != canonical(snapshot['identity']):
        # Fail.
        fail('stale_source', 'Source hash/head/revision changed; export a new request for the current saved version')
    # Use make request to compute rebuilt.
    rebuilt = make_request(snapshot, request.get('config'))
    # Handle the case where canonical(request) != canonical(rebuilt).
    if canonical(request) != canonical(rebuilt):
        # Fail.
        fail('request_mismatch', 'Request context or request_id changed; re-export instead of editing it')


def compile_proposal(snapshot, request, proposal, *, provenance):
    # Check request.
    check_request(request, snapshot)
    # Handle the case where provenance not in ('mock', 'manual', 'model').
    if provenance not in ('mock', 'manual', 'model'):
        # Fail.
        fail('invalid_provenance', 'Operator must declare mock, manual or model')
    # Fields.
    fields(proposal, 'schema request_id source track notes', 'proposal')
    # Handle the case where proposal['schema'] != PROPOSAL.
    if proposal['schema'] != PROPOSAL:
        # Fail.
        fail('invalid_schema', 'Expected ' + PROPOSAL)
    if proposal['request_id'] != request['request_id'] or canonical(proposal['source']) != canonical(request['source']):
        # Fail.
        fail('source_mismatch', 'Proposal does not belong to this request/source version')
    if canonical(proposal['track']) != canonical(request['config']['target']):
        # Fail.
        fail('target_mismatch', 'Only the exact requested track and instrument are allowed')
    if not isinstance(proposal['notes'], list) or not 1 <= len(proposal['notes']) <= 4096:
        # Fail.
        fail('invalid_notes', 'Expected 1..4096 explicit proposed notes')
    scope, target, clock = request['config']['selection'], proposal['track'], snapshot['info']['clock']
    ids, notes = set(), []
    # Process note from proposal['notes'].
    for note in proposal['notes']:
        # Fields.
        fields(note, 'id pitch start_tick end_tick velocity', 'note')
        if not isinstance(note['id'], str) or not note['id'] or len(note['id']) > 128 or note['id'] in ids:
            # Fail.
            fail('invalid_note_id', 'Note IDs must be unique nonempty strings <=128 characters')
        # Collect note['id'] in ids.
        ids.add(note['id'])
        # Integer.
        integer(note['pitch'], 'pitch', *target['range'])
        # Integer.
        integer(note['velocity'], 'velocity', 1, 127)
        # Use integer to compute a.
        a = integer(note['start_tick'], 'start_tick', scope['start_tick'], scope['end_tick'])
        # Use integer to compute b.
        b = integer(note['end_tick'], 'end_tick', scope['start_tick'], scope['end_tick'])
        # Handle the case where b <= a.
        if b <= a:
            # Fail.
            fail('invalid_duration', 'Each note requires end_tick > start_tick')
        if clock.to_tick(clock.to_seconds(a)) != a or clock.to_tick(clock.to_seconds(b)) != b:
            # Fail.
            fail('time_resolution', 'Proposed ticks cannot survive the existing MIDI adapter')
        # Collect this entry in notes.
        notes.append(dict(id=note['id'], pitch=note['pitch'], velocity=note['velocity'],
                          start=clock.to_seconds(a), end=clock.to_seconds(b)))
    # Snapshot track as a dict.
    track = dict(copy.deepcopy(target), notes=notes, controllers=[], is_drum=False,
                 role={'A': 'main_melody', 'B': 'complementary_melody', 'unknown': 'unspecified'}[request['config']['intent']['input_role']],
                 gain_db=0., pan=0., muted=False, articulation='sustained-gm')
    # Restrict edits too: document context == target interval, while the request
    # retains wider reading context. This prevents the old editor expanding M1.
    a, b = clock.to_seconds(scope['start_tick']), clock.to_seconds(scope['end_tick'])
    # Snapshot doc as a dict.
    doc = dict(schema=SCHEMA, id='m1-'+uuid.uuid4().hex, revision=0, parent_revision=None,
               source=source_document(snapshot), selection=dict(start=a, end=b, context_start=a, context_end=b,
               timing_basis='source_midi_absolute_ticks'), tracks=[track], generator='symbolic_m1_import_'+provenance,
               mood=dict(requested='auto', effective='unknown', basis='M1 intent stored; no inferred emotion'),
               analysis={}, plan=[], warnings=['Engineering proposal; not musical acceptance. Provenance: '+provenance],
               m1=dict(schema=PROPOSAL, request_id=request['request_id'], source=request['source'],
                       target_range=dict(start_tick=scope['start_tick'], end_tick=scope['end_tick']),
                       provenance=provenance, intent=request['config']['intent'], proposal=copy.deepcopy(proposal)))
    return validate_document(doc)


# Verify roundtrip.
def verify_roundtrip(snapshot, document, path):
    # Use read bytes on Path(path) to compute raw.
    raw = Path(path).read_bytes()
    # Use read midi to compute midi, clock.
    midi, clock = read_midi(raw)
    original = snapshot['info']['midi']
    # Count items for count.
    count = len(original.tracks)
    if midi.ticks_per_beat != original.ticks_per_beat or len(midi.tracks) != count + 2:
        # Fail.
        fail('roundtrip_failure', 'Expected original PPQ, one music track and one metadata track')
    if [[m.dict() for m in t] for t in midi.tracks[:count]] != [[m.dict() for m in t] for t in original.tracks]:
        # Fail.
        fail('roundtrip_failure', 'Source messages or order changed')
    # Use import arranged midi to compute restored.
    restored = import_arranged_midi(path)
    if source_bytes(restored) != snapshot['raw'] or restored['source'] != document['source']:
        # Fail.
        fail('roundtrip_failure', 'Embedded original source changed')
    before, after = document['tracks'][0], restored['tracks'][0]
    def signatures(track):
        return sorted((n['id'], n['pitch'], n['velocity'], clock.to_tick(n['start']), clock.to_tick(n['end']))
                      for n in track['notes'])
    if signatures(before) != signatures(after) or any(before[k] != after[k] for k in ('id', 'program', 'channel')):
        # Fail.
        fail('roundtrip_failure', 'Added notes, timing, IDs or routing changed')
    return dict(status='passed', source_sha256=digest(snapshot['raw']), output_sha256=digest(raw),
                source_events=len(events_of(original)), source_tracks=count, added_music_tracks=1, metadata_tracks=1,
                added_notes=len(after['notes']), source_event_comparison='all_messages_order_delta_and_absolute_ticks',
                note_comparison='id_pitch_velocity_exact_ticks', musical_acceptance=None)


# Write.
def _write(path, data):
    # Keep open on Path(path) scoped to this block.
    with Path(path).open('xb') as stream:
        # Write on stream.
        stream.write(data)
        # Flush on stream.
        stream.flush()
        # Fsync on os.
        os.fsync(stream.fileno())


# Publish.
def _publish(stage, output):
    # Reject this input when output.exists().
    if output.exists():
        raise FileExistsError('Output exists; choose a new directory: ' + str(output))
    # On the supported Windows platform rename never replaces an existing dir.
    os.rename(stage, output)


def _fresh(snapshot, editor_state):
    # Read identity from snapshot['identity'].
    identity = snapshot['identity']
    # Keep capture scoped to this block.
    with capture(identity['kind'], identity['path'], editor_state=editor_state) as current:
        # Handle the case where current['identity'] != identity.
        if current['identity'] != identity:
            # Fail.
            fail('stale_source', 'Source changed before publication; export a new request')


# Export request.
def export_request(kind, source, config, output, *, editor_state=None, cancel=None):
    # Use resolve on Path(output) to compute output.
    output = Path(output).resolve()
    # Reject this input when output.exists().
    if output.exists():
        raise FileExistsError(str(output))
    # Mkdir on parent.
    output.parent.mkdir(parents=True, exist_ok=True)
    # Use path to compute stage.
    stage = Path(tempfile.mkdtemp(prefix='.m1-pending-', dir=output.parent))
    try:
        # Keep capture scoped to this block.
        with capture(kind, source, editor_state=editor_state, lock=True) as snapshot:
            # Use make request to compute request.
            request = make_request(snapshot, config)
            # Write.
            _write(stage/'context.json', canonical(request))
            # Snapshot template as a dict.
            template = dict(schema=PROPOSAL, request_id=request['request_id'], source=request['source'],
                            track=config['target'], notes=[])
            # Write.
            _write(stage/'proposal-template.json', canonical(template))
            # Write.
            _write(stage/'PROMPT.txt', (
                'M1 only. Read context.json. Preserve every source event. Produce exactly one JSON proposal using '
                'proposal-template.json, with actual note objects {id,pitch,start_tick,end_tick,velocity}. '
                'Use absolute integer ticks; do not output seconds, inferred bars or changes to source tracks. '
                'Respect the exact target, range, polyphony and intent. A means main melody over accompaniment; '
                'B means complementary melody with an existing melody. Unknown facts remain unknown. '
                'Do not invent source IDs. No model has been called by this tool.\n').encode('utf8'))
            # Checkpoint.
            checkpoint(cancel)
            # Fresh.
            _fresh(snapshot, editor_state)
            # Publish.
            _publish(stage, output)
        return request
    finally:
        # Handle the case where stage.exists().
        if stage.exists():
            # Rmtree on shutil.
            shutil.rmtree(stage)


# Import proposal.
def import_proposal(request, raw_proposal, output, *, provenance, editor_state=None, cancel=None):
    """Compile and verify in a private directory; publish the whole bundle last."""
    # Use strict json to compute proposal.
    proposal = strict_json(raw_proposal)
    # Use resolve on Path(output) to compute output.
    output = Path(output).resolve()
    # Reject this input when output.exists().
    if output.exists():
        raise FileExistsError(str(output))
    # Look up 'source' on request for source.
    source = request.get('source', {})
    # Mkdir on parent.
    output.parent.mkdir(parents=True, exist_ok=True)
    # Use path to compute stage.
    stage = Path(tempfile.mkdtemp(prefix='.m1-pending-', dir=output.parent))
    try:
        # Keep capture scoped to this block.
        with capture(source.get('kind'), source.get('path', ''), editor_state=editor_state, lock=True) as snapshot:
            # Checkpoint.
            checkpoint(cancel)
            # Use compile proposal to compute doc.
            doc = compile_proposal(snapshot, request, proposal, provenance=provenance)
            # Write.
            _write(stage/'proposal-original.json', raw_proposal)
            # Write.
            _write(stage/'context.json', canonical(request))
            # Write.
            _write(stage/'arrangement.climax.json', canonical(doc))
            # Write.
            _write(stage/'arranged.mid', export_bytes(doc))
            # Use verify roundtrip to compute report.
            report = verify_roundtrip(snapshot, doc, stage/'arranged.mid')
            # Merge these entries into report.
            report.update(provenance=provenance, request_id=request['request_id'], comparison=snapshot['comparison'])
            # Write.
            _write(stage/'verification.json', canonical(report))
            # Checkpoint.
            checkpoint(cancel)
            # Fresh.
            _fresh(snapshot, editor_state)
            # Publish.
            _publish(stage, output)
        return report
    finally:
        # Handle the case where stage.exists().
        if stage.exists():
            # Rmtree on shutil.
            shutil.rmtree(stage)


def main(argv=None):
    # Use argument parser on argparse to compute parser.
    parser = argparse.ArgumentParser(description=__doc__)
    # Use add subparsers on parser to compute sub.
    sub = parser.add_subparsers(dest='command', required=True)
    # Use add parser on sub to compute export.
    export = sub.add_parser('export')
    # Use add mutually exclusive group on export to compute group.
    group = export.add_mutually_exclusive_group(required=True)
    # Add argument on group.
    group.add_argument('--midi')
    # Add argument on group.
    group.add_argument('--project')
    # Add argument on export.
    export.add_argument('--config', required=True)
    # Use add parser on sub to compute importer.
    importer = sub.add_parser('import')
    # Add argument on importer.
    importer.add_argument('--request', required=True)
    # Add argument on importer.
    importer.add_argument('--proposal', required=True)
    # Add argument on importer.
    importer.add_argument('--provenance', choices=('mock', 'manual', 'model'), required=True)
    # Process command from (export, importer).
    for command in (export, importer):
        # Add argument on command.
        command.add_argument('--out', required=True)
        # Add argument on command.
        command.add_argument('--editor-closed', action='store_true', help='Explicit operator declaration; not automatic draft detection')
        # Add argument on command.
        command.add_argument('--saved-head')
        # Add argument on command.
        command.add_argument('--saved-revision', type=int)
        # Add argument on command.
        command.add_argument('--saved-piece-sha256')
    # Use parse args on parser to compute args.
    args = parser.parse_args(argv)
    editor_state = None
    # Handle the case where args.editor_closed.
    if args.editor_closed:
        if None in (args.saved_head, args.saved_revision, args.saved_piece_sha256):
            # Error on parser.
            parser.error('Closed editor requires --saved-head, --saved-revision and --saved-piece-sha256')
        editor_state = lambda: dict(has_draft=False, head=args.saved_head, revision=args.saved_revision,
                                    piece_sha256=args.saved_piece_sha256, basis='operator_declared_editor_closed')
    try:
        # Handle the case where args.command == 'export'.
        if args.command == 'export':
            # Use export request to compute result.
            result = export_request('project' if args.project else 'midi', args.project or args.midi,
                                    strict_json(Path(args.config).read_bytes()), args.out, editor_state=editor_state)
            print(json.dumps(dict(status='exported', request_id=result['request_id'], output=str(Path(args.out).resolve()))))
        else:
            # Use import proposal to compute result.
            result = import_proposal(strict_json(Path(args.request).read_bytes()), Path(args.proposal).read_bytes(),
                                     args.out, provenance=args.provenance, editor_state=editor_state)
            print(json.dumps(result))
    except (ValueError, OSError, KeyError, TypeError) as error:
        # Exit on parser.
        parser.exit(2, str(error)+'\n')


# Handle the case where __name__ == '__main__'.
if __name__ == '__main__':
    # Main.
    main()
