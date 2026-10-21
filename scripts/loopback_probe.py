"""Bounded local Windows render-endpoint capture for playback diagnostics (no microphone)."""
import ctypes as c
import time
import uuid
import numpy as np

P=c.c_void_p
U=c.c_uint32


def guid(value):
    return (c.c_byte*16).from_buffer_copy(uuid.UUID(value).bytes_le)


def call(obj, index, types, *args):
    table=c.cast(obj,c.POINTER(c.POINTER(P))).contents
    fn=c.WINFUNCTYPE(c.c_long,P,*types)(table[index])
    result=fn(obj,*args)
    if result<0: raise OSError('WASAPI HRESULT %08x' % (result & 0xffffffff))
    return result


class Loopback:
    def __enter__(self):
        self.ole=c.OleDLL('ole32')
        self.ole.CoInitializeEx(None,0)
        self.objects=[]
        enumerator=P()
        self.ole.CoCreateInstance(c.byref(guid('bcde0395-e52f-467c-8e3d-c4579291692e')),None,23,
            c.byref(guid('a95664d2-9614-4f35-a746-de8db63617e6')),c.byref(enumerator))
        self.objects.append(enumerator)
        device=P(); call(enumerator,4,[c.c_int,c.c_int,P],0,0,c.byref(device));self.objects.append(device)
        self.client=P(); call(device,3,[P,U,P,P],c.byref(guid('1cb9ad4c-dbfa-4c32-b178-c2f568a703b2')),23,None,c.byref(self.client))
        self.objects.append(self.client)
        fmt=P();call(self.client,8,[P],c.byref(fmt))
        import struct
        tag,self.channels,self.rate,_,self.align,bits,extra=struct.unpack('<HHIIHHH',c.string_at(fmt,18))
        sub=c.string_at(fmt.value+24,16) if tag==65534 else None
        is_float=tag==3 or sub==uuid.UUID('00000003-0000-0010-8000-00aa00389b71').bytes_le
        if not is_float or bits!=32:raise ValueError('Probe requires float32 endpoint mix format')
        call(self.client,3,[c.c_int,U,c.c_int64,c.c_int64,P,P],0,0x20000,10000000,0,fmt,None)
        self.ole.CoTaskMemFree.argtypes=[P];self.ole.CoTaskMemFree(fmt)
        self.capture=P();call(self.client,14,[P,P],c.byref(guid('c8adbd64-e71e-48a0-a4de-185c395cd317')),c.byref(self.capture))
        self.objects.append(self.capture)
        self.chunks=[];self.flags=[]
        call(self.client,10,[])
        return self

    def drain(self):
        size=U();call(self.capture,5,[P],c.byref(size))
        while size.value:
            data=P();frames=U();flags=U();pos=c.c_uint64();qpc=c.c_uint64()
            call(self.capture,3,[P,P,P,P,P],c.byref(data),c.byref(frames),c.byref(flags),c.byref(pos),c.byref(qpc))
            self.chunks.append(bytes(frames.value*self.align) if flags.value&2 else c.string_at(data,frames.value*self.align))
            self.flags.append(int(flags.value))
            call(self.capture,4,[U],frames.value)
            call(self.capture,5,[P],c.byref(size))

    def record(self,seconds):
        end=time.monotonic()+seconds
        while time.monotonic()<end:
            self.drain();time.sleep(.005)
        self.drain()
        return np.frombuffer(b''.join(self.chunks),dtype='<f4').reshape(-1,self.channels).copy()

    def __exit__(self,*args):
        call(self.client,11,[])
        for obj in reversed(self.objects):call(obj,2,[])
        self.ole.CoUninitialize()


if __name__=='__main__':
    import argparse,sys
    from pathlib import Path
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
    from piano_assistant.playback import WindowsPlayer
    from scipy.io.wavfile import write
    parser=argparse.ArgumentParser();parser.add_argument('midi');parser.add_argument('out');parser.add_argument('--seconds',type=float,default=5)
    parser.add_argument('--direct',action='store_true')
    args=parser.parse_args()
    if Path(args.out).exists():raise ValueError('Output exists')
    player=WindowsPlayer()
    try:
        with Loopback() as capture:
            if args.direct:
                from piano_assistant.midi_output import MidiSequence
                player.midi_sequence=MidiSequence(args.midi,player.device_id)
            else:
                player._open(args.midi,'sequencer');player.command('play '+player.alias+' from 0')
            data=capture.record(args.seconds)
            write(args.out,capture.rate,data)
            print({'frames':len(data),'rate':capture.rate,'peak':float(np.max(np.abs(data))), 'flags':sorted(set(capture.flags))})
    finally:player.close()
