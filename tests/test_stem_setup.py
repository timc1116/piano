from hashlib import sha256
import json
from pathlib import Path
import wave

import pytest

from piano_assistant import candidate_score as score, stem_setup
from test_project_store import project, inputs
from test_candidate_score import profile  # reusable isolated stems


def form(profile,tmp_path):
    doc,row=profile
    row=dict(row,label='Synthetic cover')
    grid=tmp_path/'grid.json'
    grid.write_text(json.dumps({k:doc[k] for k in ('candidate','song','beats','meter')}),'utf8')
    tracks=[]
    for raw in doc['tracks']:
        row_=dict(raw,kind='combined' if raw['kind']=='combined' else 'isolated',program=raw['program'] if 'program' in raw else 0)
        for key in ('path','midi'):
            if key in row_:
                row_[key]=str(tmp_path/row_[key])
        tracks.append(row_)
    return row,dict(grid=str(grid),aligned=True,tracks=tracks)


def test_stem_editor_review_and_distinct_siblings(profile,tmp_path):
    row,settings=form(profile,tmp_path)
    out=tmp_path/'wrong.wav'
    with wave.open(str(out),'wb') as f:
        f.setparams((1,2,8000,0,'NONE','PCM'))
        f.writeframes(bytes((8,0))*8000)
    settings['tracks'].append(dict(id='wrong-time',label='Wrong duration',kind='isolated',program=0,path=str(out)))
    with wave.open(str(tmp_path/'silent.wav'),'wb') as f:
        f.setparams((1,2,8000,0,'NONE','PCM'))
        f.writeframes(b'\x00\x00'*32000)
    settings['tracks'].append(dict(id='muted',label='Silent',kind='isolated',program=40,path=str(tmp_path/'silent.wav')))
    settings['tracks'][5]['path']=settings['tracks'][0]['path']
    settings['tracks'][5]['program']=41
    settings['tracks'][6]['path']=settings['tracks'][1]['path']
    profile,issues=stem_setup.prepare(row,None,tmp_path/'unused.piano',settings)
    assert issues['wrong-time']==stem_setup.STATUS['duration']
    assert issues['muted']==stem_setup.STATUS['empty']
    assert issues['combined']==stem_setup.STATUS['combined']
    assert issues['missing']==stem_setup.STATUS['midi_missing']
    assert issues['empty']==stem_setup.STATUS['midi_invalid']
    bound=score.bind_tracks(profile,row,tmp_path)
    assert score.readiness(bound['tracks']['wrong-time'])=='duration'
    assert score.readiness(bound['tracks']['lead'])==''
    assert bound['tracks']['lead']['key']!=bound['tracks']['echo']['key']


def test_verified_grid_and_alignment_required(profile,tmp_path):
    row,settings=form(profile,tmp_path)
    with pytest.raises(ValueError,match='同一时间点'):
        stem_setup.prepare(row,None,tmp_path/'unused.piano',dict(settings,aligned=False),require_aligned=True)
    with pytest.raises(ValueError,match='核对的全曲拍点'):
        stem_setup.prepare(row,None,tmp_path/'unused.piano',dict(settings,grid=''))
    f=Path(settings['grid'])
    other=json.loads(f.read_text('utf8'))
    other['candidate']='another candidate'
    f.write_text(json.dumps(other),'utf8')
    with pytest.raises(ValueError,match='不属于'):
        stem_setup.prepare(row,None,tmp_path/'unused.piano',settings)


def test_user_save_manifest_and_reopen_no_overwrite(profile,tmp_path,project):
    from piano_assistant import arrangement_audio
    from piano_assistant.workspace_model import WorkspaceModel
    row,settings=form(profile,tmp_path)
    arrangement_audio.add(project,row['path'],4)
    model=WorkspaceModel(project)
    try:
        row=model.mixes[0]
        grid=Path(settings['grid'])
        data=json.loads(grid.read_text('utf8'))
        data.update(candidate=row['id'],song=score.candidate_identity(row))
        grid.write_text(json.dumps(data),'utf8')
        before=sha256(project.read_bytes()).hexdigest()
        target=tmp_path/'verified.piano'
        actual,manifest,issues=stem_setup.save(project,row,None,settings,target)
        assert actual==target and manifest==target.with_suffix('.candidate-stems.json')
        copy=WorkspaceModel(target)
        try:
            assert copy.duet['candidate']==row['id']
            assert copy.duet['song']==score.candidate_identity(row)
            assert copy.duet['tracks']['lead']['id']=='lead'
            assert not any(c['adopted'] for c in copy.mixes)
        finally:
            copy.close()
        assert sha256(project.read_bytes()).hexdigest()==before
        with pytest.raises(FileExistsError):
            stem_setup.save(project,row,None,settings,target)
    finally:
        model.close()


def test_long_stem_silence_and_sparse_midi_keep_source_times(tmp_path,project):
    import pretty_midi
    from piano_assistant import arrangement_audio
    from piano_assistant.workspace_model import WorkspaceModel
    wav=tmp_path/'full.wav'
    midi=tmp_path/'sparse.mid'
    with wave.open(str(wav),'wb') as f:
        f.setparams((1,2,8000,0,'NONE','PCM'))
        samples=bytearray(12*8000*2)
        for t in (4,8):
            samples[t*16000:t*16000+8000]=b'\x08\x00'*4000
        f.writeframes(samples)
    data=pretty_midi.PrettyMIDI()
    instrument=pretty_midi.Instrument(73)
    instrument.notes=[pretty_midi.Note(start=t,end=t+.5,pitch=72,velocity=85) for t in (4,8)]
    data.instruments=[instrument]
    data.write(str(midi))
    arrangement_audio.add(project,wav,4)
    model=WorkspaceModel(project)
    try:
        row=model.mixes[0]
        grid=tmp_path/'grid12.json'
        grid.write_text(json.dumps(dict(candidate=row['id'],meter=4,beats=list(range(13)))),'utf8')
        options=dict(grid=str(grid),aligned=True,tracks=[dict(id='flute',label='Flute',kind='isolated',
                  program=73,path=str(wav),midi=str(midi))])
        target=tmp_path/'sparse-copy.piano'
        _,manifest,issues=stem_setup.save(project,row,None,options,target)
        assert manifest.is_file() and issues['flute']==stem_setup.STATUS['ready']
        reopened=WorkspaceModel(target)
        try:
            notes,_=score._events(reopened.duet,reopened.duet['tracks']['flute'],tmp_path)
            assert [n['start'] for n in notes]==pytest.approx([4,8])
            assert [n['end'] for n in notes]==pytest.approx([4.5,8.5])
            assert reopened.duet['beats'][-1]==12
        finally:
            reopened.close()
    finally:
        model.close()


def test_pending_timing_can_save_audio_but_not_engrave(profile,tmp_path,project):
    from piano_assistant import arrangement_audio
    from piano_assistant.workspace_model import WorkspaceModel
    row,settings=form(profile,tmp_path)
    arrangement_audio.add(project,row['path'],4)
    model=WorkspaceModel(project)
    try:
        row=model.mixes[0]
        settings.update(grid='',aligned=True,allow_pending=True)
        settings['tracks']=settings['tracks'][:3]
        settings['tracks'][2].pop('midi')
        settings['tracks'].append(dict(id='not-a-stem',label='Same mix',kind='isolated',program=0,path=row['path']))
        settings['tracks'].append(dict(id='bad-file',label='Bad WAV',kind='isolated',program=0,path=str(tmp_path/'broken.wav')))
        (tmp_path/'broken.wav').write_bytes(b'not audio')
        draft,issues=stem_setup.prepare(row,None,project,settings)
        assert draft['timing_pending'] and draft['meter'] is None and draft['beats']==[]
        assert issues['not-a-stem']==stem_setup.STATUS['same_mix'] and issues['bad-file']==stem_setup.STATUS['unreadable']
        assert len([t for t in draft['tracks'] if stem_setup.audio_usable(t)])==3
        settings['proof']=stem_setup.verified_profile(draft)
        target=tmp_path/'pending.piano'
        stem_setup.save(project,row,None,settings,target)
        reopened=WorkspaceModel(target)
        try:
            assert reopened.duet['timing_pending'] and not reopened.duet['beats']
            with pytest.raises(ValueError):
                score.generate_parts(reopened.duet,tmp_path/'blocked-score')
        finally:
            reopened.close()
        settings['tracks'][0]['label']='changed after review'
        with pytest.raises(ValueError):
            stem_setup.save(project,row,None,settings,tmp_path/'stale.piano')
        assert not (tmp_path/'stale.piano').exists()
    finally:
        model.close()


def test_stem_audition_skips_silent_start_but_never_boosts(tmp_path):
    from piano_assistant.stem_setup import audition_window
    import numpy as np
    import soundfile as sf
    sr=8000
    x=np.zeros((25*sr,2),dtype=np.float32)
    x[8*sr:12*sr]=.1
    path=tmp_path/'late.wav'
    sf.write(path,x,sr)
    assert audition_window(path)==(7.75,22.75)
    x[:]=.0002
    sf.write(path,x,sr)
    assert audition_window(path) is None
    x[:sr]=.1
    sf.write(path,x,sr)
    assert audition_window(path)==(0.,15.)
    x[:]=0;x[-800:]=.1
    sf.write(path,x,sr)
    assert audition_window(path)==(10.,25.)
