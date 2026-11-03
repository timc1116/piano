"""Optional external FluidSynth preview. No bundled synth or sample license assumed."""
import json
import copy
import math
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time

import numpy as np
import soundfile as sf

from .climax import checkpoint, validate_document
from .climax_midi import atomic_create, canonical, digest, export_bytes


def resolve_tools(executable=None, soundfont=None):
    root=Path(__file__).resolve().parents[1]
    exe=Path(executable or os.environ.get('PIANO_FLUIDSYNTH', '') or root / 'work/emotion-feasibility/render-tools/fluidsynth/fluidsynth-v2.6.1-win10-x64-cpp11/bin/fluidsynth.exe')
    font=Path(soundfont or os.environ.get('PIANO_SOUNDFONT', '') or root / 'work/emotion-feasibility/render-tools/GeneralUser-GS.sf2')
    if not exe.is_file():
        raise ValueError('未找到本地 FluidSynth；请设置 PIANO_FLUIDSYNTH，或只导出 MIDI')
    if not font.is_file():
        raise ValueError('未找到本地 SoundFont；请设置 PIANO_SOUNDFONT，使用前核对独立许可')
    return exe, font


def run_process(args, cancel=None, timeout=180):
    """Bounded subprocess, drained output, cooperative cancellation and no visible console."""
    with tempfile.TemporaryFile() as log:
        process=subprocess.Popen([str(a) for a in args], stdout=log, stderr=subprocess.STDOUT,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        started=time.monotonic()
        try:
            while process.poll() is None:
                checkpoint(cancel)
                if time.monotonic()-started > timeout:
                    raise RuntimeError('本地音源渲染超时')
                time.sleep(.05)
            log.seek(0)
            output=log.read().decode('utf8',errors='replace')
            if process.returncode:
                raise RuntimeError('本地渲染失败：'+output[-1600:])
            return output
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()


def loudness(path, cancel):
    import imageio_ffmpeg
    output=run_process([imageio_ffmpeg.get_ffmpeg_exe(),'-hide_banner','-nostdin','-i',path,
                       '-af','loudnorm=I=-20:TP=-2:LRA=11:print_format=json','-f','null','-'],cancel)
    match=re.search(r'\{\s*"input_i".*?\}',output,re.S)
    if not match:
        raise RuntimeError('无法测量对比响度')
    info=json.loads(match.group(0))
    return {key:float(info[key]) for key in ('input_i','input_tp')}


def publish_directory(folder,output,cancel=None):
    """Bounded retry for Windows transient scanner locks, never overwrite."""
    for attempt in range(4):
        checkpoint(cancel)
        if Path(output).exists():raise FileExistsError(output)
        try:
            os.rename(folder,output)
            return
        except PermissionError:
            if attempt==3:raise
            time.sleep(.1*(attempt+1))


def render_comparison(doc, output, *, executable=None, soundfont=None, cancel=None, progress=None,
                      base_audio=None, audio_offset=0., fixed_calibration_db=None):
    """Publish a fresh directory only on success; A/B are separate matched-LUFS files.

    base_audio is already decoded project audio. With no recording, piano is a
    disclosed MIDI synthesis preview. Stems share context zero, rate and tail.
    """
    validate_document(doc)
    exe,font=resolve_tools(executable,soundfont)
    profile=doc.get('phrase_plan',{}).get('soundfont_sha256')
    if profile and digest(font.read_bytes())!=profile:
        raise ValueError('乐句计划的释音参数只核查过指定音源；更换音源前请重新测量')
    if fixed_calibration_db is None:
        fixed_calibration_db=doc.get('phrase_plan',{}).get('preview_calibration_db')
    if fixed_calibration_db is not None and (not math.isfinite(fixed_calibration_db) or not -40<=fixed_calibration_db<=24.1):
        raise ValueError('Invalid fixed comparison calibration')
    output=Path(output)
    if output.exists():
        raise FileExistsError(output)
    output.parent.mkdir(parents=True,exist_ok=True)
    rate=44100
    lo,hi=doc['selection']['context_start'],doc['selection']['context_end']
    if hi-lo > 600:
        raise ValueError('首版单次试听上下文上限为十分钟')
    length=math.ceil((hi-lo+2.5)*rate)
    with tempfile.TemporaryDirectory(prefix='.climax-render-',dir=output.parent) as tmp:
        folder=Path(tmp)
        stems={}
        calibrations={}

        def synth(name, data):
            checkpoint(cancel,progress,'渲染 '+name+'…')
            midi=folder/(name+'.mid')
            wav=folder/(name+'.full.wav')
            midi.write_bytes(data)
            run_process([exe,'-ni','-q','-R','0','-C','0','-g','0.65','-r',str(rate),'-F',wav,font,midi],cancel)
            audio,sr=sf.read(wav,always_2d=True,dtype='float32')
            if sr!=rate or not np.isfinite(audio).all():
                raise ValueError('Invalid synthesis audio')
            result=np.zeros((length,2),dtype=np.float32)
            clip=audio[round(lo*rate):round(lo*rate)+length,:2]
            if clip.shape[1]==1:
                clip=np.repeat(clip,2,axis=1)
            result[:len(clip)]=clip
            wav.unlink()
            midi.unlink()
            return result

        if base_audio is None:
            original=synth('piano',export_bytes(doc,metadata=False,base_only=True))
            base_kind='MIDI synthesis preview; not the original recording'
        else:
            # Read only the needed recording region, resampling through existing FFmpeg.
            import imageio_ffmpeg
            decoded=folder/'base-context.wav'
            run_process([imageio_ffmpeg.get_ffmpeg_exe(),'-hide_banner','-nostdin','-y',
                         '-ss',str(lo+audio_offset),'-i',base_audio,'-t',str(hi-lo+2.5),
                         '-ar',str(rate),'-ac','2',decoded],cancel)
            raw,sr=sf.read(decoded,always_2d=True,dtype='float32')
            original=np.zeros((length,2),dtype=np.float32)
            original[:min(length,len(raw))]=raw[:length]
            decoded.unlink()
            base_kind='original recording excerpt; no stretching or quantization'
        stems['base']=original
        mix=original.copy()
        for track in doc['tracks']:
            preview=copy.deepcopy(doc)
            next(t for t in preview['tracks'] if t['id']==track['id'])['gain_db']=0.
            audio=synth(track['id'],export_bytes(preview,metadata=False,audible=False,only_track=track['id']))
            mask=np.zeros(length,dtype=bool)
            for note in track['notes']:
                mask[max(0,round((note['start']-lo)*rate)):min(length,round((note['end']-lo)*rate))]=True
            stem_rms=float(np.sqrt(np.mean(audio[mask]**2))) if np.any(mask) else 0.
            piano_rms=float(np.sqrt(np.mean(original[mask]**2))) if np.any(mask) else 0.
            if stem_rms < 1e-8 and track['notes']:
                raise ValueError('音源未产生可测声音：'+track['name'])
            # Recording levels and SoundFont presets vary greatly. Calibrate each
            # instrument before the user's gain, then match final A/B LUFS.
            target=max(piano_rms,float(np.sqrt(np.mean(original**2)))*.5)*.5/max(1,len(doc['tracks']))**.5
            calibration=min(16.,target/max(stem_rms,1e-8))
            if fixed_calibration_db is not None:
                calibration=10**(fixed_calibration_db/20)
            calibrations[track['id']]=dict(calibration_db=20*math.log10(max(1e-8,calibration)),
                user_gain_db=track['gain_db'],stem_active_rms=stem_rms,piano_active_rms=piano_rms)
            audio*=calibration*10**(track['gain_db']/20)
            stems[track['id']]=audio
            if not track['muted']:
                mix+=audio
        if not np.isfinite(mix).all():
            raise ValueError('Non-finite mix')
        before_raw,after_raw=folder/'before-raw.wav',folder/'after-raw.wav'
        # Float intermediates avoid clipping before the common safety gain is calculated.
        sf.write(before_raw,original,rate,subtype='FLOAT')
        sf.write(after_raw,mix,rate,subtype='FLOAT')
        checkpoint(cancel,progress,'匹配 A/B 感知响度并检查峰值…')
        before_l,after_l=loudness(before_raw,cancel),loudness(after_raw,cancel)
        if not all(math.isfinite(x['input_i']) and math.isfinite(x['input_tp']) for x in (before_l,after_l)):
            raise ValueError('试听音频静音或响度不可测')
        target=min(-20.,before_l['input_i'],after_l['input_i'])
        db_a,db_b=target-before_l['input_i'],target-after_l['input_i']
        safety=min(0.,-2-max(before_l['input_tp']+db_a,after_l['input_tp']+db_b))
        gain_a,gain_b=10**((db_a+safety)/20),10**((db_b+safety)/20)
        before,after=original*gain_a,mix*gain_b
        sf.write(folder/'before.wav',before,rate,subtype='PCM_24')
        sf.write(folder/'after.wav',after,rate,subtype='PCM_24')
        stem_dir=folder/'stems'
        stem_dir.mkdir()
        for name,audio in stems.items():
            sf.write(stem_dir/(name+'.wav'),audio*gain_b,rate,subtype='FLOAT')
        before_raw.unlink()
        after_raw.unlink()
        report=dict(schema='climax-render-1',document_sha256=digest(canonical(doc)),
                    source_midi_sha256=doc['source']['midi_sha256'],
                    synth_sha256=digest(exe.read_bytes()),soundfont_sha256=digest(font.read_bytes()),
                    synth=str(exe),soundfont=str(font),sample_rate=rate,frames=length,
                    context_start=lo,context_end=hi,tail_seconds=2.5,base_kind=base_kind,
                    before_loudness=before_l,after_loudness=after_l,
                    track_calibration=calibrations,
                    calibration_mode='fixed_baseline' if fixed_calibration_db is not None else 'active_RMS_per_track',
                    before_gain_db=db_a+safety,after_gain_db=db_b+safety,
                    matched_target_lufs=target+safety,
                    before_peak=float(np.max(np.abs(before))),after_peak=float(np.max(np.abs(after))),
                    musical_listening_status='not_reviewed',
                    note='GM preview; no claim of real instrumental articulation. Float stems use after gain; muted stems excluded from mix.')
        (folder/'render.json').write_bytes(canonical(report))
        checkpoint(cancel)
        # All output is in a unique temporary directory; rename commits it together.
        publish_directory(folder,output,cancel)
    return dict(before=str(output/'before.wav'),after=str(output/'after.wav'),report=report)
