import time
import mido
import pytest

from piano_assistant.midi_output import MidiSequence, schedule


def fixture_midi(path):
    midi=mido.MidiFile(ticks_per_beat=960)
    track=mido.MidiTrack();midi.tracks.append(track)
    track.extend([mido.MetaMessage('set_tempo',tempo=500000),
        mido.Message('program_change',program=0),
        mido.Message('note_on',note=60,velocity=45,time=96),
        mido.Message('note_on',note=64,velocity=60,time=1),
        mido.Message('note_on',note=67,velocity=48,time=0),
        mido.Message('control_change',control=64,value=127,time=2),
        mido.Message('note_on',note=60,velocity=0,time=95),
        mido.Message('note_off',note=64,velocity=0,time=1),
        mido.Message('note_off',note=67,velocity=0,time=0),
        mido.MetaMessage('end_of_track',time=192)])
    midi.save(path)


class Port:
    def __init__(self,device):self.sent=[];self.closed=False
    def send(self,data):self.sent.append(data)
    def close(self):self.closed=True


def test_every_dense_event_delivered_in_order_without_quantizing(tmp_path):
    path=tmp_path/'dense.mid';fixture_midi(path)
    events,duration=schedule(path)
    assert events[2][0]-events[1][0]==pytest.approx(1/1920)
    assert events[3][0]==events[2][0]
    seq=MidiSequence(path,0,port_factory=Port)
    assert seq.finished.wait(2)
    assert seq.port.sent[2:]==[data for _,data in events]
    assert seq.port.closed
    assert seq.status()==dict(mode='stopped',position_ms=round(duration*1000))
    seq.stop();assert not seq.thread.is_alive()


def test_cancel_interrupts_wait_and_resets_port(tmp_path):
    path=tmp_path/'dense.mid';fixture_midi(path)
    seq=MidiSequence(path,0,port_factory=Port)
    seq.stop()
    assert seq.port.closed and not seq.thread.is_alive()
    assert not any(data[0]==0x90 for data in seq.port.sent)


def test_delivery_failure_is_reported_and_port_closed(tmp_path):
    path=tmp_path/'dense.mid';fixture_midi(path)
    class Failed(Port):
        def send(self,data):
            if data[0]==0x90:raise OSError('device lost')
            super().send(data)
    seq=MidiSequence(path,0,port_factory=Failed)
    assert seq.finished.wait(2)
    with pytest.raises(RuntimeError,match='device lost'):seq.status()
    assert seq.port.closed
    seq.stop()


def test_program_and_sustain_initialized_for_each_channel(tmp_path):
    path=tmp_path/'dense.mid';fixture_midi(path)
    midi=mido.MidiFile(path)
    for message in midi.tracks[0]:
        if not message.is_meta:message.channel=3
    midi.save(path)
    seq=MidiSequence(path,0,port_factory=Port)
    assert seq.finished.wait(2)
    assert seq.port.sent[:2]==[bytes([0xb3,121,0]),bytes([0xb3,64,0])]
    assert bytes([0xc3,0]) in seq.port.sent
    assert bytes([0xb3,64,127]) in seq.port.sent
    seq.stop()
