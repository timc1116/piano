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
    validate_midi_export(piece)
    if any(type(t) not in (int, float) or not math.isfinite(t) for t in (start, end)) or not 0 <= start < end <= piece['duration_seconds']:
        raise ValueError('Playback range must be within the piece')
    result = {k: deepcopy(v) for k, v in piece.items() if k in
              ('schema_version', 'piece_id', 'version_id', 'parent_version', 'source', 'engine',
               'warnings', 'preferences')}
    result.update(duration_seconds=end-start, notes=[], pedals=[],
                  tempo={'status': 'unknown', 'bpm': None}, meter={'status': 'unknown', 'value': None})
    for note in piece['notes']:
        if note['start'] < end and note['end'] > start:
            result['notes'].append(dict(note, start=max(0, note['start']-start),
                                        end=min(end, note['end'])-start, program=0))
    # Carry CC64 at the left boundary on each track, then retain real changes.
    previous = {}
    for event in sorted(piece.get('pedals', []), key=lambda p: p['time']):
        if event['time'] < start:
            previous[event.get('track', 0)] = event['value']
        elif event['time'] < end:
            result['pedals'].append(dict(event, time=event['time']-start))
    result['pedals'] = [dict(time=0., track=t, value=v) for t, v in previous.items()] + result['pedals']
    # No notes in a track means no sound in this freshly started excerpt. Omit
    # its inaudible controllers; pretty_midi does not read controller-only tracks.
    sounding_tracks = {n.get('track', 0) for n in result['notes']}
    result['pedals'] = [p for p in result['pedals'] if p.get('track', 0) in sounding_tracks]
    # Export/import numbers only the tracks present in this excerpt. Keep note
    # tracks first, matching export_midi's insertion order, then pedal-only tracks.
    tracks = list(dict.fromkeys(e.get('track', 0) for e in result['notes'] + result['pedals']))
    for event in result['notes'] + result['pedals']:
        event['track'] = tracks.index(event.get('track', 0))
    # A boundary cut can produce a sub-tick note; reject rather than discard it.
    validate_midi_export(result)
    return result


def write_audition_midi(piece, start, end, path):
    import mido
    value = excerpt(piece, start, end)
    export_midi(value, path)
    midi = mido.MidiFile(str(path))
    # Retain trailing silence so audio and MIDI use the same time interval.
    ticks = round((end-start) * midi.ticks_per_beat * 2)
    track = midi.tracks[0]
    total = sum(message.time for message in track)
    if ticks > total:
        track[-1].time += ticks-total
    midi.save(str(path))
    from .project_store import _verify_midi
    _verify_midi(value, path)
    return value


def decode_recording(source, output):
    import imageio_ffmpeg
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), '-nostdin', '-v', 'error', '-n',
                    '-i', str(source), '-vn', '-c:a', 'pcm_s16le', str(output)],
                   check=True, capture_output=True, timeout=120)


class MCIError(RuntimeError):
    def __init__(self,code,message):
        self.code=code
        super().__init__('Playback error %d: %s' % (code,message))


class WindowsPlayer:
    def __init__(self):
        import os
        if os.name != 'nt':
            raise RuntimeError('The local audition player currently requires Windows')
        self.api = ctypes.WinDLL('winmm')
        self.api.mciSendStringW.argtypes = [wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.UINT, wintypes.HWND]
        self.api.mciSendStringW.restype = wintypes.DWORD
        self.api.mciGetErrorStringW.argtypes = [wintypes.DWORD, wintypes.LPWSTR, wintypes.UINT]
        self.alias = 'piano_' + uuid.uuid4().hex
        self.opened = False
        self.recording_temp = None
        self.midi_sequence = None
        self.device_id, self.device_name = self._piano_device()
        self.folder = tempfile.TemporaryDirectory(prefix='piano-audition-')

    def _piano_device(self):
        class Caps(ctypes.Structure):
            _fields_ = [('manufacturer', wintypes.WORD), ('product', wintypes.WORD),
                        ('version', wintypes.DWORD), ('name', wintypes.WCHAR * 32),
                        ('technology', wintypes.WORD), ('voices', wintypes.WORD),
                        ('notes', wintypes.WORD), ('channels', wintypes.WORD), ('support', wintypes.DWORD)]
        for ident in range(self.api.midiOutGetNumDevs()):
            caps = Caps()
            if not self.api.midiOutGetDevCapsW(ident, ctypes.byref(caps), ctypes.sizeof(caps)):
                if caps.name == 'Microsoft GS Wavetable Synth':
                    return ident, caps.name
        raise RuntimeError('Microsoft GS Wavetable Synth is unavailable; piano playback cannot start')

    def command(self, command):
        buffer = ctypes.create_unicode_buffer(1024)
        code = self.api.mciSendStringW(command, buffer, len(buffer), None)
        if code:
            error = ctypes.create_unicode_buffer(512)
            self.api.mciGetErrorStringW(code, error, len(error))
            raise MCIError(code,error.value)
        return buffer.value

    def stop(self):
        if self.midi_sequence is not None:
            self.midi_sequence.stop()
            self.midi_sequence = None
        if self.opened:
            self.command('close ' + self.alias)
            self.opened = False
        if self.recording_temp is not None:
            self.recording_temp.cleanup()
            self.recording_temp=None

    def _open(self, path, kind):
        self.stop()
        path = str(Path(path).resolve())
        if '"' in path:
            raise ValueError('Invalid playback filename')
        try:
            self.command('open "%s" type %s alias %s' % (path, kind, self.alias))
            self.opened = True
            self.command('set %s time format milliseconds' % self.alias)
            if kind == 'sequencer':
                self.command('set %s port %d' % (self.alias, self.device_id))
        except Exception:
            self.stop()
            raise

    def play_piece(self, piece, start, end):
        self.stop()
        path = Path(self.folder.name) / 'audition.mid'
        write_audition_midi(piece, start, end, path)
        from .midi_output import MidiSequence
        self.midi_sequence = MidiSequence(path, self.device_id)

    def play_recording(self, wav, start, end):
        if not all(math.isfinite(t) for t in (start, end)) or not 0 <= start < end:
            raise ValueError('Invalid recording playback range')
        try:
            self._open(wav, 'waveaudio')
        except MCIError as exc:
            # waveaudio on some Windows devices rejects long cache filenames (304).
            # Use an unchanged bounded local copy; no audio settings are modified.
            source=Path(wav)
            if exc.code!=304 or not source.is_file() or source.suffix.lower()!=".wav" or source.stat().st_size>512*1024*1024:
                raise
            scratch=tempfile.TemporaryDirectory(prefix=".piano-audio-",dir=Path.home())
            local=Path(scratch.name)/"a.wav"
            try:
                shutil.copyfile(source,local)
                self._open(local,'waveaudio')
            except Exception:
                scratch.cleanup()
                raise
            self.recording_temp=scratch
        try:
            duration = int(self.command('status %s length' % self.alias))
            if round(end*1000) > duration + 1:
                raise ValueError('Recording is shorter than the declared audio binding')
            self.command('play %s from %d to %d' % (self.alias, round(start*1000), min(duration, round(end*1000))))
        except Exception:
            self.stop()
            raise

    def status(self):
        if self.midi_sequence is not None:
            return self.midi_sequence.status()
        if not self.opened:
            return {'mode': 'stopped', 'position_ms': 0}
        return {'mode': self.command('status %s mode' % self.alias),
                'position_ms': int(self.command('status %s position' % self.alias))}

    def close(self):
        try:
            self.stop()
        finally:
            self.folder.cleanup()
