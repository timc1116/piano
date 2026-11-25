from decimal import Decimal
from pathlib import Path
import pytest
from piano_assistant.suno_stems import Separation, Source, parse_history, quote_amount

SOURCE=Source("a"*64,"take-a")
OTHER=Source("b"*64,"take-b")
def clip(key, batch="order", version=0, song="take-a", status="complete"):
    return dict(song_id=key,stem_batch_id=batch,stem_version_index=version,stem_from_id=song,
                status=status,stem_task="Strings",audio_url="https://cdn.example/"+key)
def history(*rows,total=None): return dict(success=True,data=dict(total=len(rows) if total is None else total,items=list(rows)))
class Fake:
    def __init__(self):
        self.h=history()
        self.p=Decimal("3.00")
        self.posts=[]
    def price(self): return self.p
    def history(self,song): return self.h
    def submit(self,song):
        self.posts.append(song)
        return dict(code=200,clips=[clip("one")])

def test_one_confirmed_and_persists_no_duplicate(tmp_path):
    fake=Fake()
    a=Separation(tmp_path,fake)
    state,q=a.check(SOURCE)
    assert state=="quote" and not fake.posts and not a.journal(SOURCE).exists()
    assert a.submit(SOURCE,q)[0]=="accepted"
    assert Separation(tmp_path,fake).submit(SOURCE,q)[0]=="accepted"
    assert fake.posts==["take-a"]
    fake.h=history(clip("one"),clip("other",version=1))
    _,groups=a.check(SOURCE)
    assert [g["tracks"][0]["id"] for g in groups]==["one"]

def test_bad_identity_incomplete_and_multiple_groups():
    groups,seen=parse_history(SOURCE,history(clip("one",version=1),clip("two",version=0),clip("three",batch="else",version=1)))
    assert seen and len(groups)==3
    with pytest.raises(ValueError):parse_history(SOURCE,history(clip("one",song="wrong")))
    with pytest.raises(ValueError):parse_history(SOURCE,history(clip("one"),total=2))
    with pytest.raises(ValueError):parse_history(SOURCE,history(clip("one"),clip("one")))
    assert parse_history(SOURCE,history(clip("one",status="processing")))==([],True)

def test_unknown_no_retry_and_expired_or_different_source(tmp_path):
    fake=Fake()
    now=[0.]
    a=Separation(tmp_path,fake,lambda:now[0])
    _,q=a.check(SOURCE)
    with pytest.raises(ValueError):a.submit(OTHER,q)
    now[0]=181
    with pytest.raises(ValueError):a.submit(SOURCE,q)
    _,q=a.check(SOURCE)
    def timeout(song):
        fake.posts.append(song)
        raise TimeoutError()
    fake.submit=timeout
    assert a.submit(SOURCE,q)[0]=="unknown"
    assert Separation(tmp_path,fake,lambda:now[0]).submit(SOURCE,q)[0]=="unknown"
    assert fake.posts==["take-a"]

def test_requote_stays_unsent_and_existing_reuse(tmp_path):
    fake=Fake();a=Separation(tmp_path,fake)
    _,q=a.check(SOURCE)
    fake.p=Decimal("2.50")
    assert a.submit(SOURCE,q)[0]=="quote" and not fake.posts
    fake.p=Decimal("3.01")
    assert a.submit(SOURCE,q)[0]=="no-quote" and not fake.posts
    fake.h=history(clip("one"))
    assert a.submit(SOURCE,q)[0]=="ready" and not fake.posts

def test_quote_exact_catalog_entry():
    entry=dict(price_key="stems.auto_twelve",price={"zh":"3 \u5143/\u6b21","en":"\u00a53 / request"})
    def wrap(items):return dict(data=dict(catalog=dict(items=items)))
    assert quote_amount(wrap([entry]))==Decimal("3")
    assert quote_amount(wrap([entry,entry])) is None
    assert quote_amount(wrap([dict(entry,price={"zh":"3 \u5143/\u6b21","en":"$3 / request"})])) is None


def test_get_passes_exact_candidate_and_does_not_mix_groups(tmp_path):
    import numpy as np
    import soundfile as sf
    fake=Fake();a=Separation(tmp_path,fake)
    fake.h=history(clip("one", version=0),clip("two",version=1),clip("three",batch="earlier",version=1))
    got=[]
    def download(url,path):
        got.append(url); sf.write(str(path),np.ones(4000,dtype=np.float32)*.2,8000,format='WAV')
    fake.download=download
    rows=a.fetch(SOURCE,"order",1,tmp_path/'local')
    assert got==["two"] and len(rows)==1
    assert rows[0]["program"]==-2 and rows[0]["id"]=="two"
    assert Path(rows[0]["path"]).is_file()
    Path(rows[0]["path"]).write_bytes(b"untrusted")
    fake.h=history(clip("two",version=1,song="other"))
    with pytest.raises(ValueError): a.fetch(SOURCE,"order",1,tmp_path/'local')
    assert len(got)==1


def test_documented_envelope_durable_unverified_ids_and_recovery(tmp_path):
    fake=Fake(); a=Separation(tmp_path,fake)
    fake.submit=lambda song:dict(code=200,data=dict(clips=[dict(song_id="known",status="pending")]),
                                 _safe_http=200,_safe_trace={"x-request-id":"local_trace","other":"not-stored"},
                                 message="must-not-store")
    _,q=a.check(SOURCE)
    assert a.submit(SOURCE,q)[0]=="reconcile"
    b=Separation(tmp_path,fake)
    doc=b.recorded(SOURCE)
    assert doc["clips"]==[] and doc["clip_hints"]==["known"]
    assert doc["receipt_shape"]["trace"]=={"x-request-id":"local_trace"}
    assert "must-not-store" not in b.journal(SOURCE).read_text("utf8")
    fake.h=history(dict(clip("known"),stem_version_index=None))
    assert b.check(SOURCE)==("unverified",None)
    fake.h=history(clip("known",batch="new"),clip("old",batch="older"))
    status,groups=b.check(SOURCE)
    assert status=="ready" and [g["batch"] for g in groups]==["new"]

def test_partition_never_treats_wrong_or_ambiguous_records_as_empty(tmp_path):
    fake=Fake();a=Separation(tmp_path,fake)
    fake.price=lambda:pytest.fail("history not verified empty")
    fake.h=history(clip("here"),clip("there",song="different",batch="a-different-batch"))
    assert a.check(SOURCE)[0]=="ready"
    fake.h=history(clip("here"),clip("there",song="different"))
    assert a.check(SOURCE)==("unverified",None)
    fake.h=history(clip("unrelated",song="different"))
    assert a.check(SOURCE)==("unverified",None)
    fake.h=history(dict(clip("legacy"),stem_batch_id=None),clip("here",batch="new"))
    assert a.check(SOURCE)==("unverified",None)
    fake.h=history(dict(clip("legacy"),stem_version_index=None),clip("here",batch="new"))
    assert a.check(SOURCE)[0]=="ready"
    fake.h=history(clip("wait",status="processing"))
    assert a.check(SOURCE)==("pending",None)
    fake.h={"success":True,"data":{"items":[{}],"total":2}}
    assert a.check(SOURCE)==("unverified",None)

def test_mixed_partial_malformed_and_transport_receipts(tmp_path):
    from piano_assistant.suno_stems import inspect_receipt
    a=clip("same"); b=clip("wrong",song="other"); c=dict(song_id="hint")
    status,known,hint,meta=inspect_receipt(SOURCE,dict(code=200,data=dict(clips=[a,b,c,a])))
    assert (status,known,hint)==("reconcile",[],["hint"])
    assert meta["unmatched_count"]==3
    assert inspect_receipt(SOURCE,dict(code=200,clips=[a],data=dict(clips=[a])))[0]=="unknown"
    assert inspect_receipt(SOURCE,dict(code=200,clips=[a],_safe_http=401))[0]=="unknown"
    fake=Fake();svc=Separation(tmp_path,fake)
    fake.history=lambda song:(_ for _ in ()).throw(TimeoutError("signed-secret-placeholder"))
    assert svc.check(SOURCE)==("lookup-error",None)
    assert "signed-secret-placeholder" not in svc.journal(SOURCE).with_suffix(".lookup.json").read_text("utf8")

def test_concurrent_confirm_takes_one_paid_reservation(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    fake=Fake()
    a=Separation(tmp_path,fake); _,q=a.check(SOURCE)
    b=Separation(tmp_path,fake); barrier=Barrier(2)
    def race(svc):
        check=svc.check
        def synchronized(source):
            value=check(source); barrier.wait(timeout=3); return value
        svc.check=synchronized
        return svc.submit(SOURCE,q)[0]
    with ThreadPoolExecutor(max_workers=2) as pool:
        first=pool.submit(race,a);second=pool.submit(race,b)
        assert {first.result(),second.result()}=={"accepted","unknown"}
    assert fake.posts==[SOURCE.song]

def test_malformed_pre_send_journal_cannot_grant_second_order(tmp_path):
    fake=Fake();a=Separation(tmp_path,fake); _,quote=a.check(SOURCE)
    a.journal(SOURCE).write_text("{",encoding="utf8")
    try:
        assert a.submit(SOURCE,quote)[0]=="unknown"
    except ValueError:
        pass
    assert not fake.posts


def test_only_exact_clip_query_resolves_missing_source_never_version(tmp_path):
    fake=Fake();a=Separation(tmp_path,fake)
    fake.h=history(dict(clip("known"),stem_from_id=None))
    calls=[]
    def query(ids):
        calls.append(ids)
        return [dict(song_id="known",stem_from_id=SOURCE.song,status="complete",audio_url="same")]
    fake.query_tracks=query
    assert a.check(SOURCE)[0]=="ready" and calls==[["known"]]
    fake.h=history(dict(clip("known"),stem_from_id=None,stem_version_index=None))
    assert a.check(SOURCE)==("unverified",None)
    fake.query_tracks=lambda ids:[dict(song_id="other",stem_from_id=SOURCE.song)]
    assert a.check(SOURCE)==("unverified",None)


def test_media_transport_fixed_file_post_ignores_returned_url(monkeypatch,tmp_path):
    import requests
    from piano_assistant import suno_api_io
    from piano_assistant.suno_stems import Provider
    calls=[]
    class Response:
        status_code=200
        headers={"Content-Type":"audio/mpeg"}
        def __enter__(self): return self
        def __exit__(self,*args): return False
        def iter_content(self,n): yield b"media"
    class Session:
        headers={}
        def __enter__(self): return self
        def __exit__(self,*args): return False
        def get(self,url,**kw):
            Response.status_code=307
            calls.append(("legacy-get",url,kw))
            return Response()
        def post(self,url,**kw):
            calls.append(("post",url,kw)); return Response()
    monkeypatch.setattr(requests,"Session",Session)
    monkeypatch.setattr(suno_api_io,"test_key",lambda:"test-key")
    p=Provider()
    dest=tmp_path/'x.mp3';p.download("exact-verified-clip",dest)
    assert dest.read_bytes()==b'media'
    method,url,args=calls[0]
    assert method=="post"
    assert url=="https://www.suno-api.io/api/music/download-file"
    assert args["json"]=={"song_id":"exact-verified-clip","kind":"song"}
    assert args["stream"] and not args["allow_redirects"]
    Response.status_code=307
    Response.headers={"Content-Type":"text/html","Location":"https://third.example/secret"}
    with pytest.raises(ValueError,match="redirect"):p.download("id",tmp_path/'ignored.mp3')
    assert not (tmp_path/'ignored.mp3').exists()
    Response.status_code=200;Response.headers={"Content-Type":"application/json"}
    with pytest.raises(ValueError):p.download("id",tmp_path/'ignored.mp3')
    assert not (tmp_path/'ignored.mp3').exists()
    assert len(calls)==3 and all(c[0]=="post" and c[1].endswith("/download-file") for c in calls)

def test_group_role_previews_only_its_own_track(tmp_path):
    import soundfile as sf
    import numpy as np
    fake=Fake(); a=Separation(tmp_path,fake)
    fake.h=history(dict(clip("k0"),title="Song (Keyboard)",audio_url="unsafe"),
                   dict(clip("k1",version=1),title="Song (Keyboard)",audio_url=None),
                   clip("s1",version=1))
    seen=[]
    def dl(ident,path):
        seen.append(ident); sf.write(str(path),np.ones(4000,dtype=np.float32)*.2,8000,format='WAV')
    fake.download=dl
    groups=a.check(SOURCE)[1]
    assert [[t["role"] for t in g["tracks"]] for g in groups]==[["Keyboard"],["Keyboard","Strings"]]
    assert not any("url" in t for g in groups for t in g["tracks"])
    assert a.fetch(SOURCE,"order",0,tmp_path/"0",preview_role="Keyboard")[0]["id"]=="k0"
    assert a.fetch(SOURCE,"order",1,tmp_path/"1",preview_role="Keyboard")[0]["id"]=="k1"
    assert seen==["k0","k1"]


def test_media_diagnostic_is_bounded_and_distinguishes_failed_stage(tmp_path):
    import json
    from piano_assistant.suno_stems import MediaError
    fake=Fake(); a=Separation(tmp_path,fake);fake.h=history(clip("one"))
    def redirect(ident,path):
        raise MediaError("redirect",http=302,mime="html",redirect="other-origin",url="https://private.example/cookie")
    fake.download=redirect
    with pytest.raises(MediaError):a.fetch(SOURCE,"order",0,tmp_path/"x")
    log=a.journal(SOURCE).with_suffix(".media.json")
    diag=json.loads(log.read_text("utf8"))
    assert diag==dict(stage="redirect",redirect="other-origin",mime="html",action="download",
                      track_index=1,track_count=1,http=302,version=1)
    assert "private" not in log.read_text("utf8") and not a.journal(SOURCE).exists()
    def corrupt(ident,path):
        Path(path).write_bytes(b"not media")
        return dict(http=200,mime="binary")
    fake.download=corrupt
    with pytest.raises(MediaError):a.fetch(SOURCE,"order",0,tmp_path/"x")
    diag=json.loads(log.read_text("utf8"));assert diag["stage"]=="decode" and diag["http"]==200


def test_cache_exact_group_offline_and_repair_only_bad_track(tmp_path):
    import soundfile as sf
    import numpy as np
    from pathlib import Path
    fake=Fake();a=Separation(tmp_path,fake)
    fake.h=history(clip("one"),clip("two"),clip("other",version=1))
    downloads=[]; progress=[]
    def dl(ident,path):
        downloads.append(ident)
        sf.write(path,np.ones(4000,dtype='float32')*.1,8000,format='WAV')
    fake.download=dl
    root=a.media_cache.folder(SOURCE,"order",0)
    a.fetch(SOURCE,"order",0,root,on_progress=lambda done,total:progress.append((done,total)))
    assert progress==[(0,2),(1,2),(2,2)] and downloads==["one","two"]
    last_history=fake.history
    fake.history=lambda song:pytest.fail("verified complete cache should work offline")
    status,both=a.check(SOURCE)
    assert status=="ready" and [g["version"] for g in both]==[0,1]
    assert len(a.fetch(SOURCE,"order",0,root))==2 and len(downloads)==2
    # Same length but corrupt digest is not trusted.
    path=root/"one.wav"
    data=bytearray(path.read_bytes());data[-8]^=15;path.write_bytes(data)
    fake.history=last_history
    progress.clear()
    a.fetch(SOURCE,"order",0,root,on_progress=lambda done,total:progress.append((done,total)))
    assert progress==[(1,2),(2,2)] and downloads==["one","two","one"]
    # Different candidate may not claim any of the above hashed files.
    assert not a.media_cache.verified_paths(OTHER,both[0],root)


def test_cache_missing_manifest_and_failed_download_stops_progress(tmp_path):
    import soundfile as sf
    import numpy as np
    fake=Fake();a=Separation(tmp_path,fake)
    fake.h=history(clip("one"),clip("two"))
    root=a.media_cache.folder(SOURCE,"order",0);root.mkdir(parents=True)
    sf.write(root/"one.wav",np.ones(4000,dtype='float32')*.2,8000)
    asked=[]; progress=[]
    def fail_second(ident,path):
        asked.append(ident)
        if ident=="two":raise OSError("failed")
        sf.write(path,np.ones(4000,dtype='float32')*.1,8000,format='WAV')
    fake.download=fail_second
    with pytest.raises(ValueError):
        a.fetch(SOURCE,"order",0,root,on_progress=lambda done,total:progress.append((done,total)))
    assert asked==["one","two"] and progress==[(0,2),(1,2)]
