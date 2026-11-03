"""One source-bound, user-authorized provisional string audition; no variant search."""
import argparse
import copy
import json
import math
import os
from pathlib import Path
import sys
import tempfile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import numpy as np
import soundfile as sf
from piano_assistant.climax_midi import canonical,digest,atomic_create,export_bytes,import_arranged_midi,source_bytes,read_midi
from piano_assistant.climax_phrase import PhraseStringGenerator,validate_plan
from piano_assistant.climax_render import render_comparison,loudness

USER_QUOTE='我暂时不能确认这条和声骨架，请作为待验证候选，不要当作我已确认。先保留原钢琴，制作一个顶点在原曲约 33 秒的短段试听版，弦乐只做和声支撑；不确定的位置少写或留白。听过后我再决定是否把顶点延后到 35.2 秒。不要为了配合候选和弦而修改原钢琴。'


def make_plan(baseline,render):
    # This is a single-piece editorial plan, explicitly not automatic analysis.
    if baseline['source']['midi_sha256']!='900d7136fc3a117fcfb9fc2bebf3b1787c88e696f3115d4a7d907116cd9a2922':
        raise ValueError('This audition plan is only for the frozen unnamed piano source')
    def harmony(a,b,label,pcs,evidence):
        return dict(start=a,end=b,label=label,pcs=pcs,status='candidate' if pcs else 'unknown',
                    confidence=None,evidence=evidence,confirmed=False)
    def stage(a,b,label,target,voices,velocity,goal):
        return dict(start=a,end=b,label=label,target=target,voices=voices,velocity=velocity,goal=goal)
    def expression(points):
        return [dict(time=t,value=v) for t,v in points]
    return dict(schema='climax-string-plan-1',source_midi_sha256=baseline['source']['midi_sha256'],
        source_piece_sha256=baseline['source']['piece_sha256'],selection=copy.deepcopy(baseline['selection']),
        review=dict(status='provisional_audition',harmonic_status='candidate',generation_authorized=True,
                    evidence=USER_QUOTE,apex_status='user_requested_trial_not_final_confirmation'),
        intent='温暖、克制的和声支撑；顶点只做单音到开放双音的展开，不写副旋律，不靠整体加音量',
        apex=32.96,melody_note_ids=[],
        timing=dict(status='unknown',bars=None,beats=None,
                    basis='performed note/bass landmarks only; no invented meter or confirmed beat grid'),
        soundfont_sha256=render['soundfont_sha256'],release_guard_seconds=.35,
        release_guard_basis='program48 pitch64 probe: release to -20dB relative to sustain ~0.35s; -60dB ~1.69s. Residual tails remain.',
        preview_calibration_db=next(iter(render['track_calibration'].values()))['calibration_db'],
        harmony=[
            harmony(22.,27.69,'未确认前奏，不加弦乐',[],['旧窗口歧义，主动留白']),
            harmony(27.69,28.99,'A',[9,1,4],['n000162 A2','n000164 E3','n000165 A3','n000167 C#3']),
            harmony(28.99,30.33,'G#m',[8,11,3],['n000172 G#2','n000173 B4','n000177 D#4']),
            harmony(30.33,31.64,'C#m',[1,4,8],['n000178 C#2','n000179 E4','n000183 E3','n000185 G#4']),
            harmony(31.64,32.96,'F#7',[6,10,1,4],['n000186 E3','n000187 C#4','n000189 A#4','n000191 F#3']),
            harmony(32.96,34.28,'B/F#',[11,3,6],['n000195 D#5','n000196 B4','n000197 F#4','n000198 F#2']),
            harmony(34.28,36.42,'G#m / G#m/B',[8,11,3],['n000206 G#2','n000207 D#5','n000211 G#4','n000213 B4']),
            harmony(36.42,45.,'未确认后续，不加弦乐',[],['不为延长高潮而追逐后续窗口'])],
        phrases=[dict(id='entry',start=27.94,end=28.76,role='单音和声铺垫，不回应旋律',range=[60,72],
            entry_reason='27.69 A低音落下后，27.94 E伴奏攻击进入，给钢琴音头留空间',
            exit_reason='28.99 G#和声变化前收回；不确定跨和弦连接留白',
            stages=[stage(27.94,28.76,'entry',64,1,48,'一个稳定音，无上下游走')],
            expression=expression([(27.94,32),(28.15,58),(28.41,55),(28.76,0)])),
          dict(id='main',start=30.33,end=34.12,role='长线共同音连接，在33秒展开',range=[60,76],
            entry_reason='30.33 C#低音与新的中音区句子重新开始',
            exit_reason='B/F#展开后、34.28 G#新低音前，给下一句换气',
            stages=[stage(30.33,31.64,'develop',64,1,53,'单音稳定铺垫'),
                    stage(31.64,32.96,'approach',64,1,53,'优先保留共同音，不增加脉冲'),
                    stage(32.96,34.12,'apex',68,2,55,'在钢琴和弦展开处增加一个开放声部，而非统一提音量')],
            expression=expression([(30.33,35),(30.76,62),(31.64,62),(32.69,66),(33.37,66),(33.81,54),(34.12,0)])),
          dict(id='exit',start=34.73,end=36.42,role='单音余韵，归还钢琴前景',range=[60,72],
            entry_reason='34.28新低音后等到34.73 G#伴奏音，再轻接一句',
            exit_reason='36.42钢琴新动作前退出，之后不确定的和声全部留白',
            stages=[stage(34.73,36.42,'exit',63,1,48,'由双音退回一个稳定音，不再制造第二顶点')],
            expression=expression([(34.73,30),(35.17,54),(35.60,46),(36.00,30),(36.42,0)]))],
        rests=[dict(start=22.,end=27.94,reason='未确认前段与钢琴入句优先'),
               dict(start=28.76,end=30.33,reason='和声改变与长钢琴音处主动留白'),
               dict(start=34.12,end=34.73,reason='乐句呼吸与G#低音先行'),
               dict(start=36.42,end=45.,reason='未确认的后续进行不添音')],
        limits=['不是自动和声确认','不是主旋律分离','不生成或变形动机','同一SoundFont，不用混响掩盖问题'])


def run(baseline_folder,output,plan_path=None):
    baseline_folder,output=Path(baseline_folder),Path(output)
    if output.exists():
        raise FileExistsError(output)
    old_raw=(baseline_folder/'arrangement.climax.json').read_bytes()
    old=json.loads(old_raw);old_render=json.loads((baseline_folder/'audio/render.json').read_text('utf8'))
    plan=json.loads(Path(plan_path).read_text('utf8')) if plan_path else make_plan(old,old_render)
    validate_plan(plan,old['source'])
    output.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.string-repair-',dir=output.parent) as tmp:
        folder=Path(tmp)
        # Actual generation input is published before invoking the generator.
        atomic_create(folder/'phrase-plan.json',canonical(plan))
        new=PhraseStringGenerator().generate(old['source'],plan,baseline=old,progress=print)
        atomic_create(folder/'new-strings.climax.json',canonical(new))
        atomic_create(folder/'new-strings.mid',export_bytes(new))
        back=import_arranged_midi(folder/'new-strings.mid')
        raw_midi,_=read_midi(source_bytes(new));out_midi,_=read_midi((folder/'new-strings.mid').read_bytes())
        assert [[m.dict() for m in t] for t in raw_midi.tracks]==[[m.dict() for m in t] for t in out_midi.tracks[:len(raw_midi.tracks)]]
        aa=sorted(new['tracks'][0]['notes'],key=lambda n:n['id']);bb=sorted(back['tracks'][0]['notes'],key=lambda n:n['id'])
        assert len(aa)==len(bb) and all(a['id']==b['id'] and a['pitch']==b['pitch'] and abs(a['start']-b['start'])<.002 and abs(a['end']-b['end'])<.002 for a,b in zip(aa,bb))
        recording=old['source'].get('recording')
        if not recording or digest(Path(recording['path']).read_bytes())!=recording['sha256']:
            raise ValueError('Missing or changed baseline recording')
        kwargs=dict(base_audio=recording['path'],audio_offset=recording['offset'],
                    fixed_calibration_db=plan['preview_calibration_db'],progress=print)
        b=render_comparison(old,folder/'B-render',**kwargs)
        c=render_comparison(new,folder/'C-render',**kwargs)
        for key in ('synth_sha256','soundfont_sha256','sample_rate','frames','source_midi_sha256'):
            assert b['report'][key]==c['report'][key]
        assert b['report']['soundfont_sha256']==old_render['soundfont_sha256']
        assert b['report']['synth_sha256']==old_render['synth_sha256']
        # A/B/C use a common measured integrated-LUFS target. D retains its exact
        # level from C for causal inspection; it is intentionally NOT normalized.
        paths={'A-original-piano':Path(b['before']),'B-old-strings':Path(b['after']),
               'C-phrase-strings':Path(c['after'])}
        levels={name:loudness(path,None) for name,path in paths.items()}
        target=min([-20.]+[x['input_i'] for x in levels.values()])
        safety=min([0.]+[-2-(x['input_tp']+target-x['input_i']) for x in levels.values()])
        gains={}
        for name,path in paths.items():
            audio,rate=sf.read(path,always_2d=True)
            gains[name]=target+safety-levels[name]['input_i']
            audio*=10**(gains[name]/20)
            assert np.max(np.abs(audio))<1
            sf.write(folder/(name+'.wav'),audio,rate,subtype='PCM_24')
        solo,rate=sf.read(folder/'C-render/stems'/(new['tracks'][0]['id']+'.wav'),always_2d=True)
        solo*=10**(gains['C-phrase-strings']/20)
        sf.write(folder/'D-new-strings-solo.wav',solo,rate,subtype='PCM_24')
        final_levels={name:loudness(folder/(name+'.wav'),None) for name in paths}
        assert max(x['input_i'] for x in final_levels.values())-min(x['input_i'] for x in final_levels.values())<.25
        # Equivalent unmuted MIDI and source hashes, same full baseline archive.
        report=dict(baseline_document_sha256=digest(old_raw),source_preserved=True,tempo_and_cc_preserved=True,
            roundtrip_time_tolerance_seconds=.002,plan_sha256=digest(canonical(plan)),
            synth_sha256=b['report']['synth_sha256'],soundfont_sha256=b['report']['soundfont_sha256'],
            render_settings=dict(rate=44100,synth_gain=.65,reverb=False,chorus=False,
                preset=48,bank=0,track_gain_db=-7,pan=-.18,fixed_calibration_db=plan['preview_calibration_db']),
            loudness_method='integrated LUFS via FFmpeg loudnorm measurement, scalar gain only',
            calibration_note='one fixed gain from old baseline active RMS calibration; no per-version RMS renormalization',
            final_loudness=final_levels,solo_policy='D at the exact level used in C, not LUFS matched',
            old_note_count=sum(len(t['notes']) for t in old['tracks']),new_note_count=len(new['tracks'][0]['notes']),
            music_status='provisional_user_authorized_audition; harmony not confirmed; not listened by assistant',
            untouched_baseline=digest((baseline_folder/'arrangement.climax.json').read_bytes())==digest(old_raw))
        atomic_create(folder/'comparison.json',canonical(report))
        os.rename(folder,output)
    return report


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('baseline');p.add_argument('--out',required=True);p.add_argument('--plan')
    args=p.parse_args();print(json.dumps(run(args.baseline,args.out,args.plan),ensure_ascii=True))
