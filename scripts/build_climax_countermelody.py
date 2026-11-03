"""One explicitly composed source-motive violin audition; never overwrite a run."""
import argparse
import copy
import json
import os
from pathlib import Path
import sys
import tempfile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import numpy as np
import soundfile as sf
from piano_assistant.climax_countermelody import CountermelodyGenerator,validate_plan
from piano_assistant.climax_midi import canonical,digest,atomic_create,export_bytes,import_arranged_midi,read_midi,source_bytes
from piano_assistant.climax_phrase import overlap
from piano_assistant.climax_render import render_comparison,loudness
from scripts.build_climax_repair import make_plan as support_plan

BASE=ROOT/'work/climax-repair-R1/baseline'
SUPPORT=ROOT/'work/climax-repair-R1/audition/new-strings.climax.json'
USER_INTENT='本轮目标调整为生成一条具有完整乐句和情绪发展的小提琴对旋律，不是弦乐和声铺底。保留原钢琴，以原曲动机、主旋律节奏和乐句走向为依据。'


def make_plan(old,render):
    # The previous builder checks this exact source hash. This is deliberately
    # a piece-specific composition, not a hidden generic generation template.
    support=support_plan(old,render)
    notes={n['id']:n for n in old['source']['piece']['notes']}
    def t(ident):return notes[ident]['start']
    def motif(ident,ids,interpretation):
        return dict(id=ident,source_notes=[{k:notes[i][k] for k in ('id','pitch','start')} for i in ids],
                    interpretation=interpretation,uncertainty='editorial candidate; polyphonic audio transcription, not confirmed melody separation')
    onset=t('n000173')
    answer=[onset+t(i)-t('n000163') for i in ('n000163','n000166','n000168','n000171')]
    a,b,c,d=answer
    e=t('n000182');breath=t('n000185');resume=t('n000188')
    f,g,h,peak=(t(i) for i in ('n000188','n000192','n000193','n000195'))
    fall=t('n000203');anticipate=t('n000205');change=t('n000206')
    neighbor=t('n000210');resolve=neighbor+(t('n000171')-t('n000168'))
    finish=t('n000216');last_off=finish-.30
    def event(ident,pitch,start,end,velocity,reason,timing,**extra):
        return dict(id=ident,pitch=pitch,start=start,end=end,velocity=velocity,reason=reason,timing_basis=timing,**extra)
    def curve(points):return [dict(time=t,value=v) for t,v in points]
    first=[
        event('answer1',75,a,b-.025,56,'D#回答钢琴长B，保留三度关系而非同度跟随','n000173 onset; source call relative IOIs'),
        event('answer2',76,b,c-.025,53,'D#的上邻音E，短暂张力后回D#','translated n000166 IOI',resolution=dict(type='neighbor',target='answer3')),
        event('answer3',75,c,d-.025,55,'回到D#，完成邻音回转，不连续攀升','translated n000168 IOI'),
        event('answer4',73,d,e-.025,54,'下行C#提前进入下一和声并保持，避免换窗重触发','translated n000171 IOI; hold across bass change',resolution=dict(type='anticipation',time=t('n000178'))),
        event('answer5',76,e,breath-.09,55,'由C#上三度E，结束回答；把下一轮上行动作交回钢琴','n000182 attack; release before n000185')]
    second=[
        event('rise1',73,f,g-.025,55,'钢琴A#到B上行时小提琴从C#起步，与钢琴保持不同音程','n000188 onset'),
        event('rise2',76,g,h-.025,58,'延展前句C#到E三度，E为候选F#7的七音','n000192 onset'),
        event('rise3',78,h,peak-.025,60,'E上行F#，为四度跨越顶点准备支点','n000193 onset'),
        event('summit',83,peak,fall-.07,62,'B5为唯一最高音，与钢琴B/D#/F#共同落点汇合，随后不再抬高','n000195 onset',function='apex'),
        event('descent1',82,fall,anticipate-.025,55,'B到G#之间的A#经过音；不把它吸附成B或F#','n000203 onset',resolution=dict(type='passing',target='descent2')),
        event('descent2',80,anticipate,neighbor-.025,54,'G#提前出现，跨入34.28秒的G#低音后保持；形成向下解决','n000205 onset through n000206 bass',resolution=dict(type='anticipation',time=change)),
        event('return_neighbor',78,neighbor,resolve-.025,49,'把开头上邻音回转改为G#–F#–G#下邻音回转','n000210 onset; source last IOI',resolution=dict(type='neighbor',target='cadence')),
        event('cadence',80,resolve,last_off,51,'回到G#结束拱形；仅末端与钢琴G#形成短暂八度汇合，随后钢琴独奏','n000210 plus n000168→n000171 IOI; note-off before n000216')]
    harmony=[]
    for cell in support['harmony']:
        cell=copy.deepcopy(cell)
        cell['start']=max(26.,cell['start']);cell['end']=min(40.,cell['end'])
        if cell['start']<cell['end']:harmony.append(cell)
    # Use actual performance anchors for the four active harmonic changes.
    edges=[t('n000172'),t('n000178'),t('n000187'),peak,change,t('n000216')]
    for edge,index in zip(edges,range(1,7)):
        harmony[index]['end']=edge;harmony[index+1]['start']=edge
    return dict(schema='climax-countermelody-plan-1',source_midi_sha256=old['source']['midi_sha256'],
        source_piece_sha256=old['source']['piece_sha256'],
        selection=dict(start=27.,end=40.,context_start=26.,context_end=40.,timing_basis='source performed note landmarks; no quantization'),
        review=dict(status='provisional_audition',generation_authorized=True,evidence=USER_INTENT,
                    harmonic_status='candidate_not_user_confirmed',melody_status='editorial_candidate',
                    apex_status='retain previously authorized ~33s trial, not final approval'),
        intent='从回答到向上展开，33秒一次汇合，回转后收束；温柔但有方向，不以密度或总音量代替发展',
        apex=peak,timing=copy.deepcopy(support['timing']),harmony=harmony,
        soundfont_sha256=support['soundfont_sha256'],preview_calibration_db=23.,
        preview_calibration_basis='fixed +23dB, user gain -7dB. Pilot +15dB measured violin active RMS only 0.089 of piano; +8dB yields ~0.223 for an audible subordinate line. This is level calibration, not proof of musical improvement; old ensemble timbre comparison is separate.',
        articulation=dict(program=40,profile='sustained-gm',cc=[11],note_overlap=False,
            note_off_policy='short bow gaps 25ms within figures, structural breath after answer, final 300ms release window',
            limitations='no verified legato/keyswitch/bow changes; short neighbor notes may not reach full sampled attack'),
        motives=[motif('turn',['n000163','n000166','n000168','n000171'],'C#–D#–C#–B: upper-neighbor return then descent; long/short/short onset pattern'),
                 motif('earlier_turn',['n000140','n000143','n000144'],'Earlier C#–D#–C# occurrence supports recurrence, not a unique two-note coincidence'),
                 motif('ascent',['n000179','n000180','n000182','n000184','n000185'],'E–D#–E–F#–G#: return followed by ascent, used as directional context, not copied note-for-note')],
        phrases=[dict(id='answer',start=a,end=breath,role='接答而非伴奏铺底',piano_role='27.72–28.81先说动机，28.99长B时让小提琴移动',
            entry_reason='钢琴完成C#–D#–C#–B后接答，不与原句同步复制',exit_reason='钢琴31.22上行到G#时停止，再给31.64新句留气口',
            motive_id='turn',transformation='performed IOIs translated intact; C#–D#–C#–B becomes D#–E–D#–C#, diatonic neighbor size adjusted; C# sustained across next harmony, E extension',
            contour='回转→下行→三度回升后休止',events=first,
            expression=curve([(a,48),(b,70),(d,64),(e,67),(breath-.09,49),(breath,0)])),
          dict(id='develop_and_release',start=f,end=finish,role='展开、一次顶点、下行收束',piano_role='钢琴31.64–32.96上行，小提琴扩大音区；33秒和声同落点；35.17后归还钢琴',
            entry_reason='31.64新句起点后，以前句C#–E延展向上',exit_reason='36.42钢琴新动作前完成G#长尾与呼吸',
            motive_id='turn',transformation='extend C#→E into C#–E–F#–B; descend B–A#–G#; invert the opening upper-neighbor gesture as G#–F#–G#; no ongoing parallel copy',
            contour='三度/二度/四度上展到B5→级进回落→下邻音回转→G#解决',events=second,
            expression=curve([(f,50),(g,65),(h,72),(peak,76),(fall,65),(change,60),(resolve,58),(last_off,42),(finish,0)]))],
        rests=[dict(start=26.,end=a,reason='钢琴先陈述，动机不确定的前段不加音'),
               dict(start=breath-.09,end=f,reason='回答后换气，钢琴接手'),
               dict(start=last_off,end=40.,reason='结尾释音后归还钢琴；36.42以后和声未知不续写')],
        limitations=['针对单曲的乐谱设计，不是通用AI编配模型','和声与主旋律解释待听审；不改原钢琴以适配候选和弦',
                     '无自动节拍/拍号确认；按演奏起音关系组织节奏','小提琴预览音色仍为原本地GeneralUser SoundFont'])


def run(output):
    output=Path(output)
    if output.exists():raise FileExistsError(output)
    old_path=BASE/'arrangement.climax.json'
    old_raw=old_path.read_bytes();old=json.loads(old_raw)
    support_raw=SUPPORT.read_bytes();support=json.loads(support_raw)
    plan=make_plan(old,json.loads((BASE/'audio/render.json').read_text('utf8')))
    validate_plan(plan,old['source'])
    output.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.countermelody-',dir=output.parent) as tmp:
        folder=Path(tmp)
        atomic_create(folder/'countermelody-plan.json',canonical(plan))
        atomic_create(folder/'baseline-V1.climax.json',old_raw)
        atomic_create(folder/'baseline-R1.climax.json',support_raw)
        new=CountermelodyGenerator().generate(old['source'],plan,baseline=support,progress=print)
        atomic_create(folder/'piano-violin.climax.json',canonical(new))
        midi=export_bytes(new)
        atomic_create(folder/'piano-violin.mid',midi)
        atomic_create(folder/'violin-only.mid',export_bytes(new,metadata=False,only_track=new['tracks'][0]['id']))
        original,_=read_midi(source_bytes(new));full,_=read_midi(midi)
        assert [[m.dict() for m in tr] for tr in original.tracks]==[[m.dict() for m in tr] for tr in full.tracks[:len(original.tracks)]]
        restored=import_arranged_midi(folder/'piano-violin.mid')
        expected=sorted(new['tracks'][0]['notes'],key=lambda n:n['start'])
        actual=sorted(restored['tracks'][0]['notes'],key=lambda n:n['start'])
        assert len(expected)==len(actual)
        assert all(a['id']==b['id'] and a['pitch']==b['pitch'] and a['velocity']==b['velocity'] and max(abs(a['start']-b['start']),abs(a['end']-b['end']))<.002 for a,b in zip(expected,actual))
        assert restored['source']==new['source'] and restored['phrase_plan']==plan
        recording=new['source']['recording']
        if digest(Path(recording['path']).read_bytes())!=recording['sha256']:
            raise ValueError('Original recording changed')
        result=render_comparison(new,folder/'render',base_audio=recording['path'],audio_offset=recording['offset'],progress=print)
        atomic_create(folder/'A-original-piano.wav',Path(result['before']).read_bytes())
        atomic_create(folder/'B-piano-violin.wav',Path(result['after']).read_bytes())
        stem=folder/'render/stems'/(new['tracks'][0]['id']+'.wav')
        solo,rate=sf.read(stem,always_2d=True)
        sf.write(folder/'D-violin-in-mix-level.wav',solo,rate,subtype='PCM_24')
        level=loudness(stem,None)
        solo_db=min(-20.-level['input_i'],-2.-level['input_tp'])
        sf.write(folder/'C-violin-solo.wav',solo*10**(solo_db/20),rate,subtype='PCM_24')
        levels={name:loudness(folder/(name+'.wav'),None) for name in ('A-original-piano','B-piano-violin','C-violin-solo')}
        assert abs(levels['A-original-piano']['input_i']-levels['B-piano-violin']['input_i'])<.25
        peaks={}
        for name in ('A-original-piano','B-piano-violin','C-violin-solo','D-violin-in-mix-level'):
            audio,sr=sf.read(folder/(name+'.wav'),always_2d=True)
            assert sr==44100 and len(audio)==result['report']['frames'] and np.isfinite(audio).all()
            peaks[name]=float(np.max(np.abs(audio)));assert 0<peaks[name]<1
        # A renderer change must not modify the original recorded piano or add
        # unreported processing. The mixed file equals its two published stems.
        base,sr=sf.read(folder/'render/stems/base.wav',always_2d=True)
        ensemble,sr=sf.read(folder/'B-piano-violin.wav',always_2d=True)
        assert np.max(np.abs(ensemble-base-solo))<3e-7
        old_unchanged=old_path.read_bytes()==old_raw and SUPPORT.read_bytes()==support_raw
        assert old_unchanged
        report=dict(source_preserved=True,original_midi_messages_preserved=True,old_versions_unchanged=old_unchanged,
            plan_sha256=digest(canonical(plan)),source_midi_sha256=new['source']['midi_sha256'],
            baseline_hashes=dict(V1=digest(old_raw),R1=digest(support_raw)),
            note_count=len(expected),monophonic=True,max_step_semitones=max(abs(a['pitch']-b['pitch']) for a,b in zip(expected,expected[1:])),
            first_onset=expected[0]['start'],apex=plan['apex'],last_note_off=expected[-1]['end'],
            roundtrip_tolerance_seconds=.002,loudness_method='integrated LUFS, FFmpeg loudnorm measurement; scalar gain only',
            measured_loudness=levels,peaks=peaks,solo_gain_above_mix_db=solo_db,
            solo_policy='C is raised for solo listening; D is the exact in-mix level. C is NOT the level used in B.',
            renderer=result['report'],
            exact_unison_overlap_seconds=sum(overlap(n['start'],n['end'],p['start'],p['end']) for n in expected for p in new['source']['piece']['notes'] if n['pitch']==p['pitch']),
            music_status='not listened by assistant; candidate harmony/melody, user audition required',
            comparison_scope='A versus B tests this new violin arrangement. Compared with historical R1 both score AND preset differ; no causal claim against R1.',
            implementation={str(p.relative_to(ROOT)):digest(p.read_bytes()) for p in (ROOT/'piano_assistant/climax_countermelody.py',Path(__file__))})
        atomic_create(folder/'verification.json',canonical(report))
        os.rename(folder,output)
    return report


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--out',required=True)
    args=parser.parse_args();print(json.dumps(run(args.out),ensure_ascii=True))
