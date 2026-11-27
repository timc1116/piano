"""Windows local audition: one explicit software piano device for every version.

Temporary excerpts never replace archive MIDI. Boundary notes are retriggered,
not an attempt to reconstruct the acoustic history of a sustain pedal.
"""

from copy import deepcopy
import ctypes
from ctypes import wintypes
import math
import shutil
from pathlib import Path
import subprocess
import tempfile
import uuid

from .midi_io import export_midi, validate_midi_export


def excerpt(piece, start, end):
    # Validate midi export.
    validate_midi_export(piece)
    if any(type(t) not in (int, float) or not math.isfinite(t) for t in (start, end)) or not 0 <= start < end <= piece['duration_seconds']:
        raise ValueError('Playback range must be within the piece')
    # Index the selected entries as result.
    result = {k: deepcopy(v) for k, v in piece.items() if k in
              ('schema_version', 'piece_id', 'version_id', 'parent_version', 'source', 'engine',
               'warnings', 'preferences')}
    # Merge these entries into result.
    result.update(duration_seconds=end-start, notes=[], pedals=[],
                  tempo={'status': 'unknown', 'bpm': None}, meter={'status': 'unknown', 'value': None})
    # Process note from piece['notes'].
    for note in piece['notes']:
        # Handle the case where note['start'] < end and note['end'] > start.
        if note['start'] < end and note['end'] > start:
            # Collect this entry in result['notes'].
            result['notes'].append(dict(note, start=max(0, note['start']-start),
                                        end=min(end, note['end'])-start, program=0))
    # Carry CC64 at the left boundary on each track, then retain real changes.
    previous = {}
    # Process each event.
    for event in sorted(piece.get('pedals', []), key=lambda p: p['time']):
        # Handle the case where event['time'] < start.
        if event['time'] < start:
            previous[event.get('track', 0)] = event['value']
        elif event['time'] < end:
            # Collect this entry in result['pedals'].
            result['pedals'].append(dict(event, time=event['time']-start))
    # Combine the values for result['pedals'].
    result['pedals'] = [dict(time=0., track=t, value=v) for t, v in previous.items()] + result['pedals']
    # No notes in a track means no sound in this freshly started excerpt. Omit
    # its inaudible controllers; pretty_midi does not read controller-only tracks.
    sounding_tracks = {n.get('track', 0) for n in result['notes']}
    # Collect the selected entries as result['pedals'].
    result['pedals'] = [p for p in result['pedals'] if p.get('track', 0) in sounding_tracks]
    # Export/import numbers only the tracks present in this excerpt. Keep note
    # tracks first, matching export_midi's insertion order, then pedal-only tracks.
    tracks = list(dict.fromkeys(e.get('track', 0) for e in result['notes'] + result['pedals']))
    # Process event from result['notes'] + result['pedals'].
    for event in result['notes'] + result['pedals']:
        # Use index on tracks to compute event['track'].
        event['track'] = tracks.index(event.get('track', 0))
    # A boundary cut can produce a sub-tick note; reject rather than discard it.
    validate_midi_export(result)
    return result


# Write audition midi.
def write_audition_midi(piece, start, end, path):
    import mido
    # Use excerpt to compute value.
    value = excerpt(piece, start, end)
    # Export midi.
    export_midi(value, path)
    # Prepare midi for this step.
    midi = mido.MidiFile(str(path))
    # Retain trailing silence so audio and MIDI use the same time interval.
    ticks = round((end-start) * midi.ticks_per_beat * 2)
    track = midi.tracks[0]
    # Total the values for total.
    total = sum(message.time for message in track)
    # Handle the case where ticks > total.
    if ticks > total:
        # Accumulate time for this step.
        track[-1].time += ticks-total
    # Save on midi.
    midi.save(str(path))
    from .project_store import _verify_midi
    # Verify midi.
    _verify_midi(value, path)
    return value


# Decode recording.
def decode_recording(source, output):
    import imageio_ffmpeg
    # Run on subprocess.
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), '-nostdin', '-v', 'error', '-n',
                    '-i', str(source), '-vn', '-c:a', 'pcm_s16le', str(output)],
                   check=True, capture_output=True, timeout=120)


# Group the state and operations for mcierror.
class MCIError(RuntimeError):
    # Set up the mcierror state and dependencies.
    def __init__(self,code,message):
        self.code=code
        # Init on super().
        super().__init__('Playback error %d: %s' % (code,message))


# Group the state and operations for windows player.
class WindowsPlayer:
    # Set up the windows player state and dependencies.
    def __init__(self):
        import os
        # Reject this input when os.name != 'nt'.
        if os.name != 'nt':
            raise RuntimeError('The local audition player currently requires Windows')
        # Use win dll on ctypes to compute api.
        self.api = ctypes.WinDLL('winmm')
        self.api.mciSendStringW.argtypes = [wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.UINT, wintypes.HWND]
        self.api.mciSendStringW.restype = wintypes.DWORD
        self.api.mciGetErrorStringW.argtypes = [wintypes.DWORD, wintypes.LPWSTR, wintypes.UINT]
        # Combine the values for alias.
        self.alias = 'piano_' + uuid.uuid4().hex
        self.opened = False
        self.recording_temp = None
        self.midi_sequence = None
        # Use piano device to compute device id, device name.
        self.device_id, self.device_name = self._piano_device()
        # Use temporary directory on tempfile to compute folder.
        self.folder = tempfile.TemporaryDirectory(prefix='piano-audition-')

    def _piano_device(self):
        # Group the state and operations for caps.
        class Caps(ctypes.Structure):
            _fields_ = [('manufacturer', wintypes.WORD), ('product', wintypes.WORD),
                        ('version', wintypes.DWORD), ('name', wintypes.WCHAR * 32),
                        ('technology', wintypes.WORD), ('voices', wintypes.WORD),
                        ('notes', wintypes.WORD), ('channels', wintypes.WORD), ('support', wintypes.DWORD)]
        # Process ident from range(self.api.midiOutGetNumDevs()).
        for ident in range(self.api.midiOutGetNumDevs()):
            # Use caps to compute caps.
            caps = Caps()
            if not self.api.midiOutGetDevCapsW(ident, ctypes.byref(caps), ctypes.sizeof(caps)):
                # Exit early when caps.name == 'Microsoft GS Wavetable Synth'.
                if caps.name == 'Microsoft GS Wavetable Synth':
                    return ident, caps.name
        raise RuntimeError('Microsoft GS Wavetable Synth is unavailable; piano playback cannot start')

    def command(self, command):
        # Use create unicode buffer on ctypes to compute buffer.
        buffer = ctypes.create_unicode_buffer(1024)
        # Use mci send string w on api to compute code.
        code = self.api.mciSendStringW(command, buffer, len(buffer), None)
        # Handle the case where code.
        if code:
            # Use create unicode buffer on ctypes to compute error.
            error = ctypes.create_unicode_buffer(512)
            # Mci get error string w on api.
            self.api.mciGetErrorStringW(code, error, len(error))
            raise MCIError(code,error.value)
        return buffer.value

    # Stop.
    def stop(self):
        # Use the available midi sequence.
        if self.midi_sequence is not None:
            # Stop on midi sequence.
            self.midi_sequence.stop()
            self.midi_sequence = None
        # Handle the case where self.opened.
        if self.opened:
            # Command.
            self.command('close ' + self.alias)
            self.opened = False
        # Use the available recording temp.
        if self.recording_temp is not None:
            # Cleanup on recording temp.
            self.recording_temp.cleanup()
            self.recording_temp=None

    # Open.
    def _open(self, path, kind):
        # Stop.
        self.stop()
        # Normalize path to text.
        path = str(Path(path).resolve())
        # Reject this input when '"' in path.
        if '"' in path:
            raise ValueError('Invalid playback filename')
        try:
            # Command.
            self.command('open "%s" type %s alias %s' % (path, kind, self.alias))
            self.opened = True
            # Command.
            self.command('set %s time format milliseconds' % self.alias)
            # Handle the case where kind == 'sequencer'.
            if kind == 'sequencer':
                # Command.
                self.command('set %s port %d' % (self.alias, self.device_id))
        except Exception:
            # Stop.
            self.stop()
            raise

    # Play piece.
    def play_piece(self, piece, start, end):
        # Stop.
        self.stop()
        # Divide to calculate path.
        path = Path(self.folder.name) / 'audition.mid'
        # Write audition midi.
        write_audition_midi(piece, start, end, path)
        from .midi_output import MidiSequence
        # Use midi sequence to compute midi sequence.
        self.midi_sequence = MidiSequence(path, self.device_id)

    # Play recording.
    def play_recording(self, wav, start, end):
        if not all(math.isfinite(t) for t in (start, end)) or not 0 <= start < end:
            raise ValueError('Invalid recording playback range')
        try:
            # Open.
            self._open(wav, 'waveaudio')
        except MCIError as exc:
            # waveaudio on some Windows devices rejects long cache filenames (304).
            # Use an unchanged bounded local copy; no audio settings are modified.
            source=Path(wav)
            if exc.code!=304 or not source.is_file() or source.suffix.lower()!=".wav" or source.stat().st_size>512*1024*1024:
                raise
            # Use temporary directory on tempfile to compute scratch.
            scratch=tempfile.TemporaryDirectory(prefix=".piano-audio-",dir=Path.home())
            # Divide to calculate local.
            local=Path(scratch.name)/"a.wav"
            try:
                # Copyfile on shutil.
                shutil.copyfile(source,local)
                # Open.
                self._open(local,'waveaudio')
            except Exception:
                # Cleanup on scratch.
                scratch.cleanup()
                raise
            self.recording_temp=scratch
        try:
            # Normalize duration to an integer.
            duration = int(self.command('status %s length' % self.alias))
            # Reject this input when round(end * 1000) > duration + 1.
            if round(end*1000) > duration + 1:
                raise ValueError('Recording is shorter than the declared audio binding')
            # Command.
            self.command('play %s from %d to %d' % (self.alias, round(start*1000), min(duration, round(end*1000))))
        except Exception:
            # Stop.
            self.stop()
            raise

    def status(self):
        # Use the available midi sequence.
        if self.midi_sequence is not None:
            return self.midi_sequence.status()
        # Exit early when not self.opened.
        if not self.opened:
            return {'mode': 'stopped', 'position_ms': 0}
        return {'mode': self.command('status %s mode' % self.alias),
                'position_ms': int(self.command('status %s position' % self.alias))}

    # Close.
    def close(self):
        try:
            # Stop.
            self.stop()
        finally:
            # Cleanup on folder.
            self.folder.cleanup()
