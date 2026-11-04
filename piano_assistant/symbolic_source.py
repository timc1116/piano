"""M1 source snapshots. No regeneration, quantization, or music inference.

Raw event addresses identify MIDI notes; piece IDs are mapped only after a
unique comparison. Ambiguous MIDI routing is rejected rather than guessed.
"""
import base64
import copy
import os
from contextlib import contextmanager
from fractions import Fraction
from pathlib import Path

from . import project_store
from .climax_midi import canonical, digest, read_midi, has_arrangement_manifest
from .model import validate_piece


class SourceError(ValueError):
    pass


def fail(code, detail):
    raise SourceError(code + ': ' + detail)


def integer(value, label, low, high):
    if type(value) is not int or not low <= value <= high:
        fail('invalid_value', label + ' must be an integer in %s..%s' % (low, high))
    return value


def events_of(midi):
    result = []
    for ti, track in enumerate(midi.tracks):
        tick = 0
        for index, msg in enumerate(track):
            tick += msg.time
            result.append(dict(track=ti, index=index, tick=tick, message=msg.dict()))
    return result


def inspect_midi(data):
    midi, clock = read_midi(data)
    if has_arrangement_manifest(midi):
        fail('source_mismatch', 'Use the original source MIDI, not an existing arrangement container')
    events = events_of(midi)
    tempo, meter, notes, routes, channel_tracks = {}, {}, [], {}, {}
    for ti, track in enumerate(midi.tracks):
        tick, active, programs = 0, {}, {}
        for index, msg in enumerate(track):
            integer(msg.time, 'delta tick', 0, 0x0fffffff)
            tick += msg.time
            if msg.type in ('set_tempo', 'time_signature'):
                if msg.type == 'time_signature' and msg.numerator <= 0:
                    fail('ambiguous_time', 'Time signature numerator must be positive')
                table = tempo if msg.type == 'set_tempo' else meter
                value = msg.tempo if msg.type == 'set_tempo' else (msg.numerator, msg.denominator)
                if tick in table and table[tick] != value:
                    fail('ambiguous_time', 'Conflicting %s at tick %s' % (msg.type, tick))
                table[tick] = value
            if not hasattr(msg, 'channel'):
                continue
            ch = msg.channel
            if ch in channel_tracks and channel_tracks[ch] != ti:
                fail('ambiguous_route', 'Channel shared across source tracks; explicit normalization required')
            channel_tracks[ch] = ti
            if ch == 9:
                fail('unsupported_source', 'Percussion source is outside this piano M1 adapter')
            if msg.type == 'program_change':
                if ch in programs and programs[ch] != msg.program:
                    fail('ambiguous_route', 'Program changes within a source channel are not supported')
                if any(k[0] == ch for k in active) and programs.get(ch, 0) != msg.program:
                    fail('ambiguous_route', 'Program changes during a note')
                if (ti, ch) in routes and routes[(ti, ch)]['program'] != msg.program:
                    fail('ambiguous_route', 'Program changes after source notes')
                programs[ch] = msg.program
            key = (ch, getattr(msg, 'note', None))
            if msg.type == 'note_on' and msg.velocity:
                if key in active:
                    fail('ambiguous_note', 'Overlapping same-pitch source note at track %s tick %s' % (ti, tick))
                active[key] = (tick, index, msg.velocity, programs.get(ch, 0))
            elif msg.type in ('note_on', 'note_off'):
                if key not in active:
                    fail('ambiguous_note', 'Unmatched source note-off at track %s tick %s' % (ti, tick))
                start, on_index, velocity, program = active.pop(key)
                if tick <= start:
                    fail('ambiguous_note', 'Zero-length source note')
                route = routes.setdefault((ti, ch), dict(track=ti, channel=ch, program=program,
                                                        piece_track=len(routes)))
                if route['program'] != program:
                    fail('ambiguous_route', 'Multiple instruments in a source channel')
                notes.append(dict(id='t%s-e%s' % (ti, on_index), track=ti, channel=ch,
                                  piece_track=route['piece_track'], program=program,
                                  pitch=msg.note, velocity=velocity, start_tick=start, end_tick=tick,
                                  start_seconds=clock.to_seconds(start), end_seconds=clock.to_seconds(tick),
                                  on_event=on_index, off_event=index))
        if active:
            fail('ambiguous_note', 'Unreleased source note')
    if not notes:
        fail('unsupported_source', 'Source has no unambiguous pitched notes')
    # Every raw tick must survive the seconds adapter used by climax_midi.
    for event in events:
        if clock.to_tick(clock.to_seconds(event['tick'])) != event['tick']:
            fail('time_resolution', 'Source tick cannot be represented by the existing seconds adapter')
    return dict(midi=midi, clock=clock, events=events, notes=notes, routes=routes,
                tempo_map=[dict(tick=t, seconds=clock.to_seconds(t), microseconds_per_quarter=v,
                                origin='source_midi' if t in tempo else 'midi_default')
                           for t, v in zip(clock.ticks, clock.tempi)],
                meter_map=[dict(tick=t, seconds=clock.to_seconds(t), numerator=v[0], denominator=v[1],
                                origin='source_midi') for t, v in sorted(meter.items())])


def raw_pedals(info):
    pedals = []
    for event in info['events']:
        msg = event['message']
        if msg['type'] == 'control_change' and msg['control'] == 64:
            route = info['routes'].get((event['track'], msg['channel']))
            if route is None:
                fail('ambiguous_route', 'Pedal on a channel without a mapped source instrument')
            pedals.append(dict(track=route['piece_track'], value=msg['value'],
                               time=info['clock'].to_seconds(event['tick'])))
    return pedals


def standalone_piece(data, path, info):
    """Derive the existing piece schema directly; retain raw data separately."""
    fingerprint = digest(data)
    return dict(schema_version='1.0', piece_id=fingerprint[:16], version_id='original', parent_version=None,
                source=dict(path=str(path), sha256=fingerprint), engine=dict(name='m1-raw-midi'),
                duration_seconds=info['clock'].duration,
                notes=[dict(id=n['id'], pitch=n['pitch'], velocity=n['velocity'],
                            start=n['start_seconds'], end=n['end_seconds'], track=n['piece_track'],
                            program=n['program'], origin='source_midi') for n in info['notes']],
                pedals=raw_pedals(info), tempo=dict(status='midi_encoding_only', bpm=None,
                source_map=[dict(time=t['seconds'], bpm=60000000/t['microseconds_per_quarter'])
                            for t in info['tempo_map']]),
                meter=dict(status='source_midi' if info['meter_map'] else 'unknown',
                           value=[dict(time=t['seconds'], numerator=t['numerator'], denominator=t['denominator'])
                                  for t in info['meter_map']] or None), warnings=[])


def check_piece(piece, info):
    validate_piece(piece)
    # Half the largest MIDI tick, capped at the archive's 1ms tolerance.
    tolerance = min(.001, max(info['clock'].tempi)/info['clock'].resolution/2000000) + 1e-9
    remaining = list(info['notes'])
    mapped = []
    for note in piece['notes']:
        candidates = [n for n in remaining if
                      (n['piece_track'], n['program'], n['pitch'], n['velocity']) ==
                      (note.get('track', 0), note.get('program', 0), note['pitch'], note['velocity']) and
                      abs(n['start_seconds']-note['start']) <= tolerance and
                      abs(n['end_seconds']-note['end']) <= tolerance]
        if len(candidates) != 1:
            fail('source_mismatch', 'Note %s has %s MIDI matches; save/verify the current version; do not use an older MIDI' %
                 (note['id'], len(candidates)))
        raw = candidates[0]
        remaining.remove(raw)
        mapped.append(dict(raw, piece_note_id=note['id']))
    if remaining:
        fail('source_mismatch', 'MIDI has notes absent from the current piece')
    expected = sorted(piece.get('pedals', []), key=lambda p: (p.get('track', 0), p['time'], p['value']))
    actual = sorted(raw_pedals(info), key=lambda p: (p['track'], p['time'], p['value']))
    if len(expected) != len(actual) or any(
            (a.get('track', 0), a['value']) != (b['track'], b['value']) or abs(a['time']-b['time']) > tolerance
            for a, b in zip(expected, actual)):
        fail('source_mismatch', 'Current piece pedal events differ from MIDI')
    source_map = piece.get('tempo', {}).get('source_map')
    if source_map is not None:
        actual = info['tempo_map']
        if len(source_map) != len(actual) or any(abs(a['time']-b['seconds']) > tolerance or
                abs(a['bpm']-60000000/b['microseconds_per_quarter']) > 1e-6
                for a, b in zip(source_map, actual)):
            fail('source_mismatch', 'Piece source tempo map differs from saved MIDI; verify/reconcile the saved version explicitly')
    expected_meter = piece.get('meter', {}).get('value') or []
    actual_meter = info['meter_map']
    if len(expected_meter) != len(actual_meter) or any(
            (a['numerator'], a['denominator']) != (b['numerator'], b['denominator']) or
            abs(a['time']-b['seconds']) > tolerance for a, b in zip(expected_meter, actual_meter)):
        fail('source_mismatch', 'Current piece meter differs from MIDI')
    return mapped, dict(time_tolerance_seconds=tolerance, notes='unique_event_mapping', pedals='matched',
                        tempo='matched' if source_map is not None else 'piece_has_no_encoding_map_raw_midi_authoritative',
                        meter='matched', unrepresented_events='preserved_in_raw_midi',
                        musical_grid='separate_from_midi_encoding')


def _snapshot(data, piece, identity):
    info = inspect_midi(data)
    piece = standalone_piece(data, identity['path'], info) if piece is None else copy.deepcopy(piece)
    mapped, comparison = check_piece(piece, info)
    identity = dict(identity, midi_sha256=digest(data), piece_sha256=digest(canonical(piece)))
    return dict(identity=identity, raw=data, piece=piece, info=info, notes=mapped, comparison=comparison)


def _check_editor(editor_state, state, piece):
    if editor_state is None:
        fail('draft_state_unknown', 'Provide a live editor-state probe or explicitly confirm the editor is closed and the saved head/revision')
    observed = editor_state()
    if not isinstance(observed, dict) or observed.get('has_draft') is not False:
        fail('unsaved_draft', 'Save or discard drafts yourself, then retry; unknown state is not clean')
    if (observed.get('head'), observed.get('revision'), observed.get('piece_sha256')) != (
            state[1], state[2], digest(canonical(piece))):
        fail('stale_source', 'Editor/saved head, revision or piece differs; refresh and export a new request')
    return observed.get('basis', 'caller_supplied_live_probe')


def editor_probe(window):
    """Read on the Tk owner thread; never save/discard a draft or refresh a view."""
    def read():
        return dict(has_draft=window.has_draft(), head=window.session.head, revision=window.session.revision,
                    piece_sha256=digest(canonical(window.session.piece)), basis='live_ReviewWindow')
    return read


@contextmanager
def _midi_reader(path, lock):
    if lock and os.name == 'nt':
        import ctypes
        from ctypes import wintypes
        import msvcrt
        create = ctypes.WinDLL('kernel32', use_last_error=True).CreateFileW
        create.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                           wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
        create.restype = wintypes.HANDLE
        # While publishing, allow readers but exclude writers and replacement.
        handle = create(str(path), 0x80000000, 1, None, 3, 128, None)
        if handle == ctypes.c_void_p(-1).value:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            fd = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
        except Exception:
            ctypes.WinDLL('kernel32').CloseHandle(wintypes.HANDLE(handle))
            raise
        with os.fdopen(fd, 'rb') as stream:
            yield stream
    else:
        with path.open('rb') as stream:
            yield stream


@contextmanager
def capture(kind, path, *, editor_state=None, lock=False):
    """Project readers use one snapshot; publication reserves the SQLite writer.

    No database writes occur. A CLI cannot observe another process's unsaved
    drafts: its explicit closed-editor declaration is recorded as such.
    """
    path = Path(path).resolve()
    if kind == 'project':
        with project_store._connection(path, write=lock) as db:
            state, _, versions, _ = project_store._load(db)
            value = versions[state[1]]
            basis = _check_editor(editor_state, state, value['piece'])
            snap = _snapshot(value['midi'], value['piece'], dict(kind=kind, path=str(path),
                             head=state[1], revision=state[2], version_id=value['piece']['version_id']))
            snap['comparison']['editor_state_basis'] = basis
            yield snap
    elif kind == 'midi':
        with _midi_reader(path, lock) as stream:
            data = stream.read()
            snap = _snapshot(data, None, dict(kind=kind, path=str(path)))
            if path.read_bytes() != data:
                fail('stale_source', 'Source MIDI changed during capture; export a new request')
            yield snap
    else:
        fail('invalid_source', 'Source kind must be project or midi')


def source_document(snapshot):
    return dict(piece=copy.deepcopy(snapshot['piece']), piece_sha256=snapshot['identity']['piece_sha256'],
                midi_base64=base64.b64encode(snapshot['raw']).decode('ascii'),
                midi_sha256=snapshot['identity']['midi_sha256'], project=copy.deepcopy(snapshot['identity']))


def quarter(tick, ppq):
    value = Fraction(tick, ppq)
    return dict(numerator=value.numerator, denominator=value.denominator)
