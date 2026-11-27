"""Lossless source tracks plus editable, identity-bearing added MIDI tracks."""
import base64
from bisect import bisect_right
import copy
import hashlib
import io
import json
import math
import os
from pathlib import Path
import tempfile
import uuid

import mido

PREFIX = 'PIANO_CLIMAX_V1:'
TRACK_PREFIX = 'CLIMAX_TRACK:'
PART_PREFIX = 'PIANO_CLIMAX_V1_PART:'
# Scale the value for manifest limit.
MANIFEST_LIMIT = 32*1024*1024
MANIFEST_CHUNK = 400000  # below mido's per-event 1MB input safety limit


def has_arrangement_manifest(midi):
    """Recognize both encodings, including damaged chunks for strict rejection."""
    return any(m.type == 'text' and m.text.startswith((PREFIX, PART_PREFIX))
               for track in midi.tracks for m in track)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def canonical(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, allow_nan=False).encode('utf8')


# Group the state and operations for midi clock.
class MidiClock:
    """Convert between source ticks and seconds under an observed tempo map.

    The source is allowed to change tempo and is rejected when it uses a
    non-synchronous MIDI format or multiple ports.  Conversion is piecewise:
    tempo events divide the timeline, and each segment uses only the tempo
    active at its start.  This object is a local conversion service, not a
    claim that MIDI ticks or bar positions describe human timing.
    """
    # Set up the midi clock state and dependencies.
    def __init__(self, midi):
        # Reject this input when midi.type == 2 or midi.ticks_per_beat <= 0.
        if midi.type == 2 or midi.ticks_per_beat <= 0:
            raise ValueError('Only synchronous PPQ MIDI (type 0/1) is supported')
        # Read resolution from midi.
        self.resolution = midi.ticks_per_beat
        events = {0: 500000}
        self.meters = []
        # Snapshot used channels as a set.
        self.used_channels = set()
        self.end_tick = 0
        # Process track from midi.tracks.
        for track in midi.tracks:
            tick = 0
            # Process msg from track.
            for msg in track:
                tick += msg.time
                # Handle the case where msg.type == 'set_tempo'.
                if msg.type == 'set_tempo':
                    # Reject this input when msg.tempo <= 0.
                    if msg.tempo <= 0:
                        raise ValueError('Invalid MIDI tempo')
                    events[tick] = msg.tempo
                # Handle the case where msg.type == 'time_signature'.
                if msg.type == 'time_signature':
                    # Collect tick, numerator, denominator in meters.
                    self.meters.append((tick, msg.numerator, msg.denominator))
                # Handle the case where hasattr(msg, 'channel').
                if hasattr(msg, 'channel'):
                    # Collect channel in used channels.
                    self.used_channels.add(msg.channel)
                # Reject this input when msg.type == 'midi_port' and msg.port != 0.
                if msg.type == 'midi_port' and msg.port != 0:
                    raise ValueError('Multi-port MIDI is not supported in the first preview backend')
            # Take the largest value for end tick.
            self.end_tick = max(self.end_tick, tick)
        # Order the entries for ticks.
        self.ticks = sorted(events)
        # Collect the selected entries as tempi.
        self.tempi = [events[t] for t in self.ticks]
        self.seconds = [0.]
        # Process i from range(1, len(self.ticks)).
        for i in range(1, len(self.ticks)):
            # Collect this entry in seconds.
            self.seconds.append(self.seconds[-1] + mido.tick2second(
                self.ticks[i]-self.ticks[i-1], self.resolution, self.tempi[i-1]))
        # Use to seconds to compute duration.
        self.duration = self.to_seconds(self.end_tick)

    def to_seconds(self, tick):
        """Map a tick to seconds using the tempo segment containing that tick."""
        # Take the largest value for i.
        i = max(0, bisect_right(self.ticks, tick)-1)
        return self.seconds[i] + mido.tick2second(tick-self.ticks[i], self.resolution, self.tempi[i])

    def to_tick(self, seconds):
        """Map seconds back to rounded PPQ ticks, still without quantizing music."""
        # Take the largest value for i.
        i = max(0, bisect_right(self.seconds, seconds)-1)
        return round(self.ticks[i] + mido.second2tick(seconds-self.seconds[i], self.resolution, self.tempi[i]))


# Read midi.
def read_midi(data):
    # Prepare midi for this step.
    midi = mido.MidiFile(file=io.BytesIO(data))
    return midi, MidiClock(midi)


def source_bytes(document):
    # Use b64decode on base64 to compute data.
    data = base64.b64decode(document['source']['midi_base64'], validate=True)
    # Reject this input when digest(data) != document['source']['midi_sha256'].
    if digest(data) != document['source']['midi_sha256']:
        raise ValueError('Original MIDI integrity failure')
    return data


def atomic_create(path, data, *, windows_rename=False):
    """Publish complete new files only; never replace an existing user artifact."""
    # Use path to compute path.
    path = Path(path)
    # Mkdir on parent.
    path.parent.mkdir(parents=True, exist_ok=True)
    # Use mkstemp on tempfile to compute fd, temp.
    fd, temp = tempfile.mkstemp(prefix='.climax-', dir=path.parent)
    try:
        # Keep fdopen on os scoped to this block.
        with os.fdopen(fd, 'wb') as stream:
            # Write on stream.
            stream.write(data)
            # Flush on stream.
            stream.flush()
            # Fsync on os.
            os.fsync(stream.fileno())
        # Handle the case where windows_rename and os.name == 'nt'.
        if windows_rename and os.name == 'nt':
            # Windows rename refuses an existing target. Same-directory publication
            # remains atomic without requiring filesystem hard-link support.
            os.rename(temp, path)
        else:
            # Link on os.
            os.link(temp, path)
    finally:
        # Unlink on Path(temp).
        Path(temp).unlink(missing_ok=True)


# Append track.
def append_track(midi, clock, track, *, muted=False):
    # Use midi track on mido to compute result.
    result = mido.MidiTrack()
    # Collect this entry in result.
    result.append(mido.MetaMessage('track_name', name=TRACK_PREFIX + track['id']))
    ch = track['channel']
    # Process number, value from ((0, track['bank_msb']), (32, track['bank_lsb'])).
    for number, value in ((0, track['bank_msb']), (32, track['bank_lsb'])):
        # Collect this entry in result.
        result.append(mido.Message('control_change', channel=ch, control=number, value=value))
    # Collect this entry in result.
    result.append(mido.Message('program_change', channel=ch, program=track['program']))
    # Mix automation is separate from compositional velocity, which survives reimport.
    volume = 0 if muted else min(127, round(100 * 10 ** (track['gain_db']/20)))
    # Collect this entry in result.
    result.append(mido.Message('control_change', channel=ch, control=7, value=volume))
    # Collect this entry in result.
    result.append(mido.Message('control_change', channel=ch, control=10,
                               value=round((track['pan']+1)*63.5)))
    # Start an empty list for events.
    events = []
    # Process note from track['notes'].
    for note in track['notes']:
        a, b = clock.to_tick(note['start']), clock.to_tick(note['end'])
        # Reject this input when b <= a.
        if b <= a:
            raise ValueError('Added note is shorter than the source MIDI tick resolution')
        # Collect a, 2,  in events.
        events.append((a, 2, mido.Message('note_on', channel=ch, note=note['pitch'], velocity=note['velocity'])))
        # Collect b, 0,  in events.
        events.append((b, 0, mido.Message('note_off', channel=ch, note=note['pitch'], velocity=0)))
    # Process event from track['controllers'].
    for event in track['controllers']:
        # Collect clock.to_tick(event['time']), 1,  in events.
        events.append((clock.to_tick(event['time']), 1, mido.Message('control_change', channel=ch,
                       control=event['number'], value=event['value'])))
    last = 0
    # Process each tick, priority, msg.
    for tick, priority, msg in sorted(events, key=lambda event: (event[0], event[1])):
        # Collect msg.copy(time=tick - last) in result.
        result.append(msg.copy(time=tick-last))
        last = tick
    # Release controller states at the timeline end, even for empty/muted tracks.
    end = max(last, clock.end_tick)
    # Collect this entry in result.
    result.append(mido.Message('control_change', channel=ch, control=64, value=0, time=end-last))
    # Collect this entry in result.
    result.append(mido.MetaMessage('end_of_track'))
    # Collect result in tracks.
    midi.tracks.append(result)


# Export bytes.
def export_bytes(document, *, metadata=True, audible=True, only_track=None, base_only=False):
    from .climax import validate_document
    # Validate document.
    validate_document(document)
    # Use read midi to compute midi, clock.
    midi, clock = read_midi(source_bytes(document))
    midi.type = 1
    # Use the available only track.
    if only_track is not None:
        # Keep the tempo/meter map for a stem; source audio events are absent.
        meta = mido.MidiTrack()
        events = []
        # Process source from midi.tracks.
        for source in midi.tracks:
            tick = 0
            # Process msg from source.
            for msg in source:
                tick += msg.time
                # Handle the case where msg.type in ('set_tempo', 'time_signature', 'key_signature').
                if msg.type in ('set_tempo', 'time_signature', 'key_signature'):
                    # Collect tick, msg in events.
                    events.append((tick, msg))
        last = 0
        # Process tick, msg from sorted(events, key=lambda pair: pair[0]).
        for tick, msg in sorted(events, key=lambda pair: pair[0]):
            # Collect msg.copy(time=tick - last) in meta.
            meta.append(msg.copy(time=tick-last))
            last = tick
        # Collect this entry in meta.
        meta.append(mido.MetaMessage('end_of_track', time=max(0, clock.end_tick-last)))
        midi.tracks = [meta]
    # Handle the case where no base only.
    if not base_only:
        # Process track from document['tracks'].
        for track in document['tracks']:
            # Handle the case where only_track is None or track['id'] == only_track.
            if only_track is None or track['id'] == only_track:
                # Append track.
                append_track(midi, clock, track, muted=audible and track['muted'])
    # Handle the case where metadata.
    if metadata:
        # Use deepcopy on copy to compute manifest.
        manifest = copy.deepcopy(document)
        # JSON metadata preserves note IDs, plan, source bytes, mix and provenance.
        encoded = base64.b64encode(canonical(manifest)).decode('ascii')
        # Reject this input when len(encoded) > MANIFEST_LIMIT.
        if len(encoded)>MANIFEST_LIMIT:
            raise ValueError('Climax editing manifest exceeds size limit')
        # Handle the case where len(encoded) <= MANIFEST_CHUNK.
        if len(encoded)<=MANIFEST_CHUNK:
            messages=[mido.MetaMessage('text',text=PREFIX+encoded)]
        else:
            # Collect the selected entries as chunks.
            chunks=[encoded[i:i+MANIFEST_CHUNK] for i in range(0,len(encoded),MANIFEST_CHUNK)]
            # Use digest to compute checksum.
            checksum=digest(encoded.encode('ascii'))
            # Collect the selected entries as messages.
            messages=[mido.MetaMessage('text',text=PART_PREFIX+f'{i}:{len(chunks)}:{checksum}:'+chunk)
                      for i,chunk in enumerate(chunks)]
        # Collect mido.MidiTrack(messages) in tracks.
        midi.tracks.append(mido.MidiTrack(messages))
    # Use bytes io on io to compute output.
    output = io.BytesIO()
    # Save on midi.
    midi.save(file=output)
    return output.getvalue()


# Import arranged midi.
def import_arranged_midi(path):
    """Reconcile editable generated MIDI events with our embedded source manifest.

    Foreign MIDI without this manifest remains importable as a new piano source,
    but cannot claim its old stable identities or source preservation.
    """
    # Use read midi to compute midi, clock.
    midi, clock = read_midi(Path(path).read_bytes())
    # Collect the selected entries as manifests.
    manifests = [msg.text[len(PREFIX):] for track in midi.tracks for msg in track
                 if msg.type == 'text' and msg.text.startswith(PREFIX)]
    # Collect the selected entries as parts.
    parts=[msg.text[len(PART_PREFIX):] for track in midi.tracks for msg in track
           if msg.type=='text' and msg.text.startswith(PART_PREFIX)]
    # Handle the case where parts.
    if parts:
        # Reject this input when manifests or sum(map(len, parts)) > MANIFEST_LIMIT + 20000.
        if manifests or sum(map(len,parts))>MANIFEST_LIMIT+20000:
            raise ValueError('Mixed or oversized climax manifest')
        # Collect the selected entries as decoded.
        decoded=[p.split(':',3) for p in parts]
        # Reject this input when any((len(p) != 4 for p in decoded)).
        if any(len(p)!=4 for p in decoded):raise ValueError('Malformed climax manifest chunk')
        try:
            # Collect the selected entries as indices.
            indices=[int(p[0]) for p in decoded];counts={int(p[1]) for p in decoded}
        except ValueError as error:
            raise ValueError('Invalid climax chunk index') from error
        # Deduplicate entries for checksums.
        checksums={p[2] for p in decoded}
        if counts!={len(parts)} or len(checksums)!=1 or sorted(indices)!=list(range(len(parts))):
            raise ValueError('Missing or duplicate climax manifest chunk')
        # Use join on '' to compute encoded.
        encoded=''.join(p[3] for _,p in sorted(zip(indices,decoded)))
        # Reject this input when digest(encoded.encode('ascii')) != next(iter(checksums)).
        if digest(encoded.encode('ascii'))!=next(iter(checksums)):
            raise ValueError('Climax manifest chunk checksum mismatch')
        manifests=[encoded]
    # Reject this input when len(manifests) != 1 or len(manifests[0]) > MANIFEST_LIMIT.
    if len(manifests) != 1 or len(manifests[0]) > MANIFEST_LIMIT:
        raise ValueError('Missing or invalid climax editing manifest')
    # Use loads on json to compute doc.
    doc = json.loads(base64.b64decode(manifests[0], validate=True))
    # Use read midi to compute original, .
    original, _ = read_midi(source_bytes(doc))
    # Reject this input when midi.ticks_per_beat != original.ticks_per_beat.
    if midi.ticks_per_beat != original.ticks_per_beat:
        raise ValueError('Source MIDI resolution changed')
    # Compare messages including tempo, pedal, pitch bend and note timing.
    count = len(original.tracks)
    if [[m.dict() for m in t] for t in midi.tracks[:count]] != [[m.dict() for m in t] for t in original.tracks]:
        raise ValueError('Original piano tracks changed; import as a new source instead')
    # Start an empty mapping for found.
    found = {}
    # Process track from midi.tracks[count:].
    for track in midi.tracks[count:]:
        if any(m.is_meta and m.type not in ('track_name','text','end_of_track') for m in track):
            raise ValueError('Added tracks must not override source tempo, meter or routing metadata')
        # Collect the selected entries as names.
        names = [m.name[len(TRACK_PREFIX):] for m in track
                 if m.type == 'track_name' and m.name.startswith(TRACK_PREFIX)]
        # Handle the case where no names.
        if not names:
            # Reject this input when any((not m.is_meta for m in track)).
            if any(not m.is_meta for m in track):
                raise ValueError('Unidentified added MIDI track')
            continue
        # Reject this input when len(names) != 1 or names[0] in found.
        if len(names) != 1 or names[0] in found:
            raise ValueError('Duplicate added track identity')
        found[names[0]] = track
    # Reject this input when set(found) != {t['id'] for t in doc['tracks']}.
    if set(found) != {t['id'] for t in doc['tracks']}:
        raise ValueError('Added track identities changed')
    # Process track from doc['tracks'].
    for track in doc['tracks']:
        tick, active, notes, cc = 0, {}, [], []
        # Process msg from found[track['id']].
        for msg in found[track['id']]:
            tick += msg.time
            # Reject this input when hasattr(msg, 'channel') and msg.channel != track['channel'].
            if hasattr(msg, 'channel') and msg.channel != track['channel']:
                raise ValueError('Added track routing changed')
            # Reject this input when msg.type == 'program_change' and msg.program != track['program'].
            if msg.type == 'program_change' and msg.program != track['program']:
                raise ValueError('Added instrument program changed')
            # Skip this entry when msg.type == 'program_change'.
            if msg.type == 'program_change':
                continue
            # Handle the case where msg.type == 'note_on' and msg.velocity.
            if msg.type == 'note_on' and msg.velocity:
                # Reject this input when msg.note in active.
                if msg.note in active:
                    raise ValueError('Overlapping same-pitch note')
                active[msg.note] = (tick, msg.velocity)
            elif msg.type in ('note_on', 'note_off'):
                # Reject this input when msg.note not in active.
                if msg.note not in active:
                    raise ValueError('Unmatched added note-off')
                # Use pop on active to compute start, vel.
                start, vel = active.pop(msg.note)
                # Collect this entry in notes.
                notes.append(dict(pitch=msg.note, start=clock.to_seconds(start),
                                  end=clock.to_seconds(tick), velocity=vel))
            elif msg.type == 'control_change':
                # Handle the case where msg.control in (0, 32).
                if msg.control in (0, 32):
                    if msg.value != track['bank_msb' if msg.control == 0 else 'bank_lsb']:
                        raise ValueError('Added bank changed')
                elif msg.control == 7:
                    track['muted'] = msg.value == 0
                    # Take the smallest value for expected.
                    expected = min(127, round(100*10**(track['gain_db']/20)))
                    # Handle the case where msg.value and msg.value != expected.
                    if msg.value and msg.value != expected:
                        # Take the smallest value for track['gain_db'].
                        track['gain_db'] = min(0., max(-40., 20*math.log10(msg.value/100)))
                elif msg.control == 10:
                    # Handle the case where msg.value != round((track['pan'] + 1) * 63.5).
                    if msg.value != round((track['pan']+1)*63.5):
                        # Subtract to find track['pan'].
                        track['pan'] = msg.value/63.5-1
                elif msg.control != 64 or msg.value != 0:
                    # Collect this entry in cc.
                    cc.append(dict(number=msg.control, value=msg.value, time=clock.to_seconds(tick)))
            elif not msg.is_meta:
                raise ValueError('Unsupported added-track event: ' + msg.type)
        # Reject this input when active.
        if active:
            raise ValueError('Unreleased added note')
        # Match exact tick/pitch events to keep IDs even after track reordering.
        old = {(clock.to_tick(n['start']), n['pitch'], clock.to_tick(n['end']), n['velocity']): n['id']
               for n in track['notes']}
        # Process i, note from enumerate(notes).
        for i, note in enumerate(notes):
            key = (clock.to_tick(note['start']), note['pitch'], clock.to_tick(note['end']), note['velocity'])
            # Look up key on old for note['id'].
            note['id'] = old.get(key, track['id']+'-import-'+uuid.uuid4().hex)
        track['notes'], track['controllers'] = notes, cc
    from .climax import validate_document
    # Validate document.
    validate_document(doc)
    return doc
