"""Explicit WinMM MIDI delivery, avoiding the MCI sequencer's dense-event loss."""
import ctypes
from threading import Event, Thread
import time

import mido


def schedule(path):
    """Read actual encoded times, including trailing silence; never coalesce events."""
    events, elapsed = [], 0.
    for message in mido.MidiFile(str(path)):
        elapsed += message.time
        if not message.is_meta:
            if message.type not in ('note_on', 'note_off', 'control_change', 'program_change'):
                raise ValueError('Unsupported audition MIDI message: ' + message.type)
            events.append((elapsed, bytes(message.bytes())))
    return events, elapsed


class WinMidiPort:
    def __init__(self, device_id):
        from ctypes import wintypes
        self.api = ctypes.WinDLL('winmm')
        self.api.midiOutOpen.argtypes = [ctypes.POINTER(ctypes.c_void_p), wintypes.UINT,
                                        ctypes.c_size_t, ctypes.c_size_t, wintypes.DWORD]
        self.api.midiOutOpen.restype = wintypes.UINT
        for name in ('midiOutReset', 'midiOutClose'):
            getattr(self.api, name).argtypes = [ctypes.c_void_p]
            getattr(self.api, name).restype = wintypes.UINT
        self.api.midiOutShortMsg.argtypes = [ctypes.c_void_p, wintypes.DWORD]
        self.api.midiOutShortMsg.restype = wintypes.UINT
        self.handle = ctypes.c_void_p()
        self._check(self.api.midiOutOpen(ctypes.byref(self.handle), device_id, 0, 0, 0))

    @staticmethod
    def _check(code):
        if code:
            raise RuntimeError('MIDI output error %d' % code)

    def send(self, data):
        self._check(self.api.midiOutShortMsg(self.handle, int.from_bytes(data, 'little')))

    def close(self):
        if self.handle:
            try:
                self._check(self.api.midiOutReset(self.handle))
            finally:
                code = self.api.midiOutClose(self.handle)
                self.handle = ctypes.c_void_p()
                self._check(code)


class MidiSequence:
    def __init__(self, path, device_id, port_factory=WinMidiPort):
        self.events, self.duration = schedule(path)
        self.port = port_factory(device_id)
        self.cancelled = Event()
        self.finished = Event()
        self.error = None
        self.started = time.monotonic()
        self.thread = Thread(target=self._run, name='piano-midi', daemon=False)
        try:
            self.thread.start()
        except Exception:
            self.port.close()
            raise

    def _run(self):
        try:
            # Known initial controller state for every channel used by this excerpt.
            for channel in sorted({data[0] & 15 for _, data in self.events}):
                for data in (bytes([0xb0 | channel, 121, 0]), bytes([0xb0 | channel, 64, 0])):
                    self.port.send(data)
            self.started = time.monotonic()
            for deadline, data in self.events:
                if self.cancelled.wait(max(0., self.started + deadline - time.monotonic())):
                    return
                self.port.send(data)
            self.cancelled.wait(max(0., self.started + self.duration - time.monotonic()))
        except Exception as error:
            self.error = error
        finally:
            try:
                self.port.close()
            except Exception as error:
                if self.error is None:
                    self.error = error
            self.finished.set()

    def status(self):
        if self.error is not None:
            raise RuntimeError('MIDI playback failed: ' + str(self.error))
        return dict(mode='stopped' if self.finished.is_set() else 'playing',
                    position_ms=round(min(self.duration, max(0., time.monotonic()-self.started))*1000))

    def stop(self):
        self.cancelled.set()
        self.thread.join()
