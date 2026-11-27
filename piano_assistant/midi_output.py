"""Explicit WinMM MIDI delivery, avoiding the MCI sequencer's dense-event loss."""
import ctypes
from threading import Event, Thread
import time

import mido


# Schedule.
def schedule(path):
    """Read actual encoded times, including trailing silence; never coalesce events."""
    events, elapsed = [], 0.
    # Process message from mido.MidiFile(str(path)).
    for message in mido.MidiFile(str(path)):
        elapsed += message.time
        # Handle the case where not message.is_meta.
        if not message.is_meta:
            if message.type not in ('note_on', 'note_off', 'control_change', 'program_change'):
                raise ValueError('Unsupported audition MIDI message: ' + message.type)
            # Collect elapsed, bytes(message.bytes()) in events.
            events.append((elapsed, bytes(message.bytes())))
    return events, elapsed


# Group the state and operations for win midi port.
class WinMidiPort:
    # Set up the win midi port state and dependencies.
    def __init__(self, device_id):
        from ctypes import wintypes
        # Use win dll on ctypes to compute api.
        self.api = ctypes.WinDLL('winmm')
        # Assemble the list for argtypes.
        self.api.midiOutOpen.argtypes = [ctypes.POINTER(ctypes.c_void_p), wintypes.UINT,
                                        ctypes.c_size_t, ctypes.c_size_t, wintypes.DWORD]
        self.api.midiOutOpen.restype = wintypes.UINT
        # Process name from ('midiOutReset', 'midiOutClose').
        for name in ('midiOutReset', 'midiOutClose'):
            # Assemble the list for argtypes.
            getattr(self.api, name).argtypes = [ctypes.c_void_p]
            getattr(self.api, name).restype = wintypes.UINT
        # Assemble the list for argtypes.
        self.api.midiOutShortMsg.argtypes = [ctypes.c_void_p, wintypes.DWORD]
        self.api.midiOutShortMsg.restype = wintypes.UINT
        # Use c void p on ctypes to compute handle.
        self.handle = ctypes.c_void_p()
        # Check.
        self._check(self.api.midiOutOpen(ctypes.byref(self.handle), device_id, 0, 0, 0))

    # Check.
    @staticmethod
    def _check(code):
        # Reject this input when code.
        if code:
            raise RuntimeError('MIDI output error %d' % code)

    # Send.
    def send(self, data):
        # Check.
        self._check(self.api.midiOutShortMsg(self.handle, int.from_bytes(data, 'little')))

    # Close.
    def close(self):
        # Handle the case where self.handle.
        if self.handle:
            try:
                # Check.
                self._check(self.api.midiOutReset(self.handle))
            finally:
                # Use midi out close on api to compute code.
                code = self.api.midiOutClose(self.handle)
                # Use c void p on ctypes to compute handle.
                self.handle = ctypes.c_void_p()
                # Check.
                self._check(code)


# Group the state and operations for midi sequence.
class MidiSequence:
    # Set up the midi sequence state and dependencies.
    def __init__(self, path, device_id, port_factory=WinMidiPort):
        # Use schedule to compute events, duration.
        self.events, self.duration = schedule(path)
        # Prepare port for this step.
        self.port = port_factory(device_id)
        # Use event to compute cancelled.
        self.cancelled = Event()
        # Use event to compute finished.
        self.finished = Event()
        self.error = None
        # Use monotonic on time to compute started.
        self.started = time.monotonic()
        # Use thread to compute thread.
        self.thread = Thread(target=self._run, name='piano-midi', daemon=False)
        try:
            # Start on thread.
            self.thread.start()
        except Exception:
            # Close on port.
            self.port.close()
            raise

    # Run.
    def _run(self):
        try:
            # Known initial controller state for every channel used by this excerpt.
            for channel in sorted({data[0] & 15 for _, data in self.events}):
                # Process each data.
                for data in (bytes([0xb0 | channel, 121, 0]), bytes([0xb0 | channel, 64, 0])):
                    # Send on port.
                    self.port.send(data)
            # Use monotonic on time to compute started.
            self.started = time.monotonic()
            # Process deadline, data from self.events.
            for deadline, data in self.events:
                if self.cancelled.wait(max(0., self.started + deadline - time.monotonic())):
                    return
                # Send on port.
                self.port.send(data)
            # Wait on cancelled.
            self.cancelled.wait(max(0., self.started + self.duration - time.monotonic()))
        except Exception as error:
            self.error = error
        finally:
            try:
                # Close on port.
                self.port.close()
            except Exception as error:
                # Handle a missing error.
                if self.error is None:
                    self.error = error
            # Set on finished.
            self.finished.set()

    def status(self):
        # Use the available error.
        if self.error is not None:
            raise RuntimeError('MIDI playback failed: ' + str(self.error))
        return dict(mode='stopped' if self.finished.is_set() else 'playing',
                    position_ms=round(min(self.duration, max(0., time.monotonic()-self.started))*1000))

    # Stop.
    def stop(self):
        # Set on cancelled.
        self.cancelled.set()
        # Join on thread.
        self.thread.join()
