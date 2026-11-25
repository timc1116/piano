import math
import wave
from pathlib import Path

import pytest

from piano_assistant.continuation_preview import GatewayExtend, Journal, point


@pytest.fixture
def source(tmp_path):
    path = tmp_path/'source.wav'
    with wave.open(str(path),'wb') as f:
        f.setparams((1,2,8000,0,'NONE','PCM'))
        f.writeframes(b'\x00\x01'*32000)
    return path


@pytest.mark.parametrize('bad',[0,4,4.1,-1,True,'1',float('nan'),math.inf])
def test_excludes_non_interior_points(bad):
    with pytest.raises(ValueError):
        point(bad,4)


def test_local_mock_records_playable_sibling_before_pending_recovery(tmp_path,source):
    root, project = tmp_path/'journal', tmp_path/'track.piano'
    j=Journal(root,project)
    result=j.submit(source,{'id':'A'},3.2,4,'Continue quietly')
    assert len(result['clips'])==2
    resumed=Journal(root,project)
    playable=resumed.candidates()
    assert len(playable)==1 and Path(playable[0]['path']).is_file() and not playable[0]['adopted']
    assert resumed.records()[0]['clips'][1]['state']=='pending'
    resumed.refresh()
    assert len(resumed.candidates())==2
    assert Journal(root,tmp_path/'other.piano').candidates()==[]


def test_timed_out_submit_is_never_sent_again(tmp_path,source):
    calls=[]
    def post(url,payload):
        calls.append((url,payload))
        raise TimeoutError()
    gateway=GatewayExtend(post, lambda ident: pytest.fail('no confirmed id'))
    root,project=tmp_path/'journal',tmp_path/'a.piano'
    j=Journal(root,project,gateway)
    with pytest.raises(TimeoutError):
        j.submit(source, {'songId':'song-A'}, 1, 4,'end')
    resumed=Journal(root,project,gateway)
    assert resumed.refresh()[0]['status']=='unknown'
    with pytest.raises(ValueError,match='不会重新提交'):
        resumed.submit(source, {'songId':'song-A'}, 1, 4,'end')
    assert calls==[('/api/music/extend',{'model':'suno-v6','audioId':'song-A','prompt':'end',
                                        'continueAt':1.,'waitAudio':False})]


def test_gateway_only_uses_receipt_ids_and_recovers_siblings_independently(tmp_path,source):
    posts=[]
    def post(url,payload):
        posts.append(url)
        return dict(code=200,data={'clips':[{'song_id':'left','status':'pending'},
                                            {'song_id':'right','status':'pending'}]})
    polled=[]
    def recover(ident):
        polled.append(ident)
        if ident=='left':
            return {'id':ident,'state':'ready','path':str(source),'duration':4}
        if polled.count('right')==1:
            raise TimeoutError()
        return {'id':'unrelated','state':'ready','path':str(source),'duration':4}
    gateway=GatewayExtend(post,recover)
    root,project=tmp_path/'journal',tmp_path/'a.piano'
    Journal(root,project,gateway).submit(source, {'songId':'song-A'},1,4,'end')
    j=Journal(root,project,gateway)
    assert [c['state'] for c in j.refresh()[0]['clips']]==['ready','pending']
    assert len(j.candidates())==1 and not j.candidates()[0]['adopted']
    assert [c['state'] for c in j.refresh()[0]['clips']]==['ready','pending']
    assert posts==['/api/music/extend'] and polled==['left','right','right']


def test_offline_snippet_never_reads_past_the_original_selection(tmp_path,source):
    j=Journal(tmp_path/'journal',tmp_path/'a.piano')
    row=j.submit(source,{'id':'original:v1','offset':1},.75,1,'inside')['clips'][0]
    assert row['duration']==.25
    with wave.open(row['path'],'rb') as clip:
        assert clip.getnframes()==2000
