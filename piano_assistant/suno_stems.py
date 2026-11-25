"""Candidate-bound separation. No network is used until an explicit UI action."""
from dataclasses import dataclass
from decimal import Decimal
from hashlib import sha256
import json
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import time

from . import suno_api_io
from .stem_media_cache import StemCache

MAX_PRICE = Decimal("3.00")
IDENT = re.compile(r"[A-Za-z0-9_-]{1,128}")
SAFE_HASH = re.compile(r"[a-f0-9]{64}")


def valid_id(value):
    return isinstance(value, str) and bool(IDENT.fullmatch(value))


@dataclass(frozen=True)
class Source:
    audio: str
    song: str

    @classmethod
    def capture(cls, row):
        audio, song = row.get("id"), (row.get("songId") or row.get("separationSongId"))
        if not isinstance(audio,str) or not SAFE_HASH.fullmatch(audio) or not valid_id(song):
            return None
        return cls(audio, song)


def attach_legacy_ids(model):
    """Recover only a locally preserved exact older Cover mapping, never titles or row order."""
    spec=suno_api_io.project_order(model)
    if not spec or spec.upload_digest!=model.binding.get("recording_sha256"):
        return
    try:
        a=json.loads((spec.folder/"order.json").read_text("utf8"))
        b=json.loads((spec.folder/"receipt.json").read_text("utf8"))
        links=json.loads((spec.folder/"candidate-audio.json").read_text("utf8"))
        keys=b["song_ids"]
        if (a.get("upload_sha256")!=spec.upload_digest
                or not a.get("local_attempt_id") or a["local_attempt_id"]!=b.get("local_attempt_id")
                or b.get("state")!="accepted" or b.get("source")!="/api/music/upload-cover"
                or b.get("http_status")!=200 or b.get("provider_code")!=200
                or not isinstance(links,dict) or not 1<=len(links)<=2
                or not isinstance(keys,list) or len(set(keys))!=len(keys)
                or len(keys)!=len(links) or set(keys)!=set(links.values())
                or any(not SAFE_HASH.fullmatch(k) or not valid_id(v) for k,v in links.items())):
            return
        for row in model.mixes:
            if not (row.get("songId") or row.get("separationSongId")) and row.get("id") in links:
                row["separationSongId"]=links[row["id"]]
    except (OSError,TypeError,ValueError,KeyError):
        return


@dataclass(frozen=True)
class Quote:
    source: Source
    amount: Decimal
    expires: float


def quote_amount(catalog):
    try:
        node=catalog["data"]["catalog"]
    except (TypeError,KeyError):
        return None
    def visit(obj):
        if isinstance(obj,dict):
            if obj.get("price_key")=="stems.auto_twelve":
                yield obj
            for v in obj.values():
                yield from visit(v)
        elif isinstance(obj,list):
            for v in obj:
                yield from visit(v)
    entries=list(visit(node))
    if len(entries)!=1:
        return None
    value=entries[0].get("price")
    if not isinstance(value,dict) or any(not isinstance(value.get(k),str) for k in ("zh","en")):
        return None
    cn=re.fullmatch(r"([0-9]+(?:[.][0-9]{1,2})?) *元/次",value.get("zh",""))
    en=re.fullmatch(r"¥([0-9]+(?:[.][0-9]{1,2})?) */ request",value.get("en",""))
    if cn and en and Decimal(cn[1])==Decimal(en[1]):
        return Decimal(cn[1])
    return None


STEM_ROLES = ("Backing Vocals","Vocals","Drums","Bass","Guitar","Keyboard","Percussion","Strings","Synth","FX","Brass","Woodwinds","Instrumental")
ROLE_NAMES = {r.lower():r for r in STEM_ROLES}

def track_label(row):
    import unicodedata
    labels=[]
    for key in ("title","song_title","stem_type_group_name","stem_task"):
        value=row.get(key)
        if isinstance(value,str):
            value=" ".join(c for c in value.split())
            value="".join(c for c in value if unicodedata.category(c)[0]!="C")
            if value:
                labels.append(value[:100])
    for label in labels:
        suffix=re.search(r"[(]([^()]+)[)]\s*$",label)
        role=ROLE_NAMES.get((suffix[1] if suffix else label).lower().strip())
        if role:
            return role,role
    return (labels[0] if labels else "", "")


def history_details(source, response):
    data = response.get("data") if isinstance(response,dict) and response.get("success") is True else None
    rows = data.get("items") if isinstance(data,dict) else None
    total = data.get("total") if isinstance(data,dict) else None
    diagnostic = dict(shape="data.items" if isinstance(rows,list) else "invalid",
                      total=total if type(total) is int and 0<=total<=10000 else None,
                      inspected=0, unrelated=0, unresolved=0, duplicate=0, pending=0,
                      batch_missing=0, version_missing=0, source_missing=0)
    if not isinstance(rows,list) or type(total) is not int or total!=len(rows) or not 0<=total<=100:
        return [],True,diagnostic,"unverified"
    from collections import Counter
    counts=Counter(r["song_id"] for r in rows if isinstance(r,dict) and valid_id(r.get("song_id")))
    grouped={}
    blocked=set()
    unknown_batch=False
    had_matching=False
    for row in rows:
        diagnostic["inspected"]+=1
        if not isinstance(row,dict):
            diagnostic["unresolved"]+=1;unknown_batch=True
            continue
        ident=row.get("song_id")
        parent=row.get("stem_from_id")
        if valid_id(parent) and parent!=source.song:
            diagnostic["unrelated"]+=1
            foreign_batch=row.get("stem_batch_id") or row.get("client_request_id")
            foreign_version=row.get("stem_version_index")
            if valid_id(foreign_batch) and type(foreign_version) is int and foreign_version in (0,1):
                blocked.add((foreign_batch,foreign_version))
            continue
        if parent==source.song:
            had_matching=True
        else:
            diagnostic["source_missing"]+=1
            diagnostic["unresolved"]+=1;unknown_batch=True
            continue
        batch=row.get("stem_batch_id") or row.get("client_request_id")
        version=row.get("stem_version_index")
        if not valid_id(batch):
            diagnostic["batch_missing"]+=1
        if type(version) is not int or version not in (0,1):
            diagnostic["version_missing"]+=1
        if not valid_id(batch) or type(version) is not int or version not in (0,1):
            diagnostic["unresolved"]+=1
            if valid_id(batch):
                blocked.update([(batch,0),(batch,1)])
            else:
                unknown_batch=True
            continue
        key=(batch,version)
        if not valid_id(ident) or counts[ident]!=1:
            diagnostic["unresolved"]+=1
            diagnostic["duplicate"]+=int(valid_id(ident))
            blocked.add(key)
            continue
        grouped.setdefault(key,[]).append(row)
    result=[]
    for (batch,version),rows_in_group in sorted(grouped.items()):
        if unknown_batch or (batch,version) in blocked or len(rows_in_group)>12:
            diagnostic["unresolved"]+=len(rows_in_group)
            continue
        tracks=[]
        for row in rows_in_group:
            name,role=track_label(row)
            if row.get("status") not in ("complete","completed"):
                diagnostic["pending"]+=1
            elif name:
                tracks.append(dict(id=row["song_id"],label=name,role=role))
            else:
                diagnostic["unresolved"]+=1
        if tracks and len(tracks)==len(rows_in_group):
            result.append(dict(batch=batch,version=version,tracks=tracks))
    reason="unverified" if diagnostic["unresolved"] or (rows and not had_matching) else "pending"
    return result,bool(rows),diagnostic,reason


def parse_history(source,response):
    """Strict API for tests/consumers that require verification of every row."""
    groups,seen,diagnostic,reason=history_details(source,response)
    if reason=="unverified" or diagnostic["unrelated"]:
        raise ValueError("Could not verify separation history.")
    return groups,seen


def inspect_receipt(source,result):
    data=result.get("data") if isinstance(result,dict) else None
    a=result.get("clips") if isinstance(result,dict) else None
    b=data.get("clips") if isinstance(data,dict) else None
    clips=a if b is None else b if a is None else None
    code=result.get("code") if isinstance(result,dict) else None
    diagnostic=dict(shape="top" if a is not None and b is None else "nested" if b is not None and a is None else "ambiguous" if a is not None else "missing",
                    code=code if type(code) is int and 100<=code<=599 else None,
                    clip_count=len(clips) if isinstance(clips,list) and len(clips)<=1000 else None)
    http=result.get("_safe_http") if isinstance(result,dict) else None
    if type(http) is int and 100<=http<=599:
        diagnostic["http"]=http
    traces=result.get("_safe_trace",{}) if isinstance(result,dict) else {}
    if isinstance(traces,dict):
        trace={k: v for k,v in traces.items() if k in ("x-request-id","request-id","cf-ray") and valid_id(v)}
        if trace:
            diagnostic["trace"]=trace
    if http is not None and http!=200:
        return "unknown",[],[],diagnostic
    if type(code) is not int or code!=200 or not isinstance(clips,list) or not 1<=len(clips)<=24:
        return "unknown",[],[],diagnostic
    from collections import Counter
    counts=Counter(c["song_id"] for c in clips if isinstance(c,dict) and valid_id(c.get("song_id")))
    proven=[];hints=[]
    for c in clips:
        if not isinstance(c,dict) or not valid_id(c.get("song_id")) or counts[c["song_id"]]!=1:
            continue
        if c.get("stem_from_id")==source.song:
            proven.append(c["song_id"])
        elif c.get("stem_from_id") is None:
            hints.append(c["song_id"])
    diagnostic.update(proven_count=len(proven),unverified_count=len(hints),unmatched_count=len(clips)-len(proven)-len(hints))
    return ("accepted" if len(proven)==len(clips) else "reconcile" if proven or hints else "unknown"),proven,hints,diagnostic


class MediaError(ValueError):
    def __init__(self, stage, **details):
        super().__init__(stage)
        self.details = dict(stage=stage, **details)


class Separation:
    def __init__(self, folder, provider, clock=time.monotonic):
        self.folder=Path(folder)
        self.provider=provider
        self.clock=clock
        self.media_cache=StemCache(self.folder)

    def journal(self,source):
        return self.folder/(sha256(source.song.encode()).hexdigest()+".json")

    def recorded(self,source):
        journal=self.journal(source)
        if not journal.exists():
            return None
        data=json.loads(journal.read_text("utf8"))
        if data.get("song")!=source.song or data.get("audio")!=source.audio:
            raise ValueError("Separation order belongs to a different candidate. No request sent.")
        return data

    def enrich_from_query(self,source,response):
        # The documented read-only query gives exact clip source/status, not batch or version.
        # Never infer those from the query response, row order or title.
        query=getattr(self.provider,"query_tracks",None)
        data=response.get("data") if isinstance(response,dict) and response.get("success") is True else None
        rows=data.get("items") if isinstance(data,dict) else None
        if (not query or not isinstance(rows,list) or data.get("total")!=len(rows) or not 0<len(rows)<=100):
            return response,0
        ids=[r["song_id"] for r in rows if isinstance(r,dict) and valid_id(r.get("song_id")) and
             r.get("stem_from_id") in (None,source.song) and
             (not r.get("stem_from_id") or not r.get("status"))]
        if not 1<=len(ids)<=24 or len(ids)!=len(set(ids)):
            return response,0
        try:
            details=query(ids)
        except (OSError,RuntimeError,ValueError):
            return response,0
        if not isinstance(details,list) or len(details)>len(ids):
            return response,0
        found={}
        for d in details:
            if not (isinstance(d,dict) and d.get("song_id") in ids and d["song_id"] not in found):
                return response,0
            found[d["song_id"]]=d
        result=[]
        updated=0
        for row in rows:
            detail=found.get(row.get("song_id")) if isinstance(row,dict) else None
            if detail and valid_id(detail.get("stem_from_id")):
                patch=dict(stem_from_id=detail["stem_from_id"])
                # A contradiction remains unresolved, rather than trusting either feed.
                if row.get("stem_from_id") not in (None,detail["stem_from_id"]):
                    patch=dict(stem_from_id=None)
                for key in ("status","audio_url"):
                    if isinstance(detail.get(key),str):
                        patch[key]=detail[key]
                row={**row,**patch}
                updated+=1
            result.append(row)
        return {**response,"data":{**data,"items":result}},updated

    def recover_groups(self,source,existing,*,save_diagnostic):
        try:
            response,probed=self.enrich_from_query(source,self.provider.history(source.song))
            groups,seen,diagnostic,reason=history_details(source,response)
            diagnostic["exact_query_matches"]=probed
        except (OSError,RuntimeError,ValueError):
            groups,seen,diagnostic,reason=[],True,dict(shape="transport"),"lookup-error"
        if save_diagnostic:
            try:
                self.folder.mkdir(parents=True,exist_ok=True)
                suno_api_io.save_record(self.journal(source).with_suffix(".lookup.json"),diagnostic)
            except OSError:
                pass # no change to eligibility or accounting
        if existing and existing.get("state") in ("accepted","reconcile"):
            claimed=set(existing.get("clips",[]))|set(existing.get("clip_hints",[]))
            groups=[g for g in groups if {t["id"] for t in g["tracks"]}<=claimed]
        return groups,seen,reason

    def _authorized_groups(self,groups,existing):
        if existing and existing.get("state") in ("accepted","reconcile"):
            claimed=set(existing.get("clips",[]))|set(existing.get("clip_hints",[]))
            return [g for g in groups if {t["id"] for t in g["tracks"]}<=claimed]
        return groups

    def _cached_groups(self,source,existing):
        return self._authorized_groups(self.media_cache.groups(source),existing)

    def check(self,source):
        existing=self.recorded(source)
        cached=self._cached_groups(source,existing)
        if any(len(self.media_cache.verified_paths(source,g,
                   self.media_cache.folder(source,g["batch"],g["version"])))==len(g["tracks"]) for g in cached):
            return "ready",cached
        # On ambiguous acceptance, read-only history remains safe, but no second paid action.
        groups,seen,reason=self.recover_groups(source,existing,save_diagnostic=True)
        if groups:
            self.media_cache.save_groups(source,groups)
            return "ready",groups
        if reason in ("unverified","lookup-error"):
            return reason,None
        if existing:
            return existing.get("state","unknown"),None
        if seen:
            return "pending",None
        amount=self.provider.price()
        if type(amount) is not Decimal or not amount.is_finite() or not Decimal(0)<amount<=MAX_PRICE:
            return "no-quote",None
        return "quote",Quote(source,amount,self.clock()+180)

    def submit(self,source,quote):
        if not isinstance(quote,Quote) or quote.source!=source or self.clock()>=quote.expires:
            raise ValueError("The separation quote expired or belongs to another candidate.")
        state,value=self.check(source)
        if state!="quote":
            return state,value
        if value.amount!=quote.amount:
            return "quote",value # a new visible confirmation is needed
        journal=self.journal(source)
        journal.parent.mkdir(parents=True,exist_ok=True)
        data=dict(song=source.song,audio=source.audio,state="unknown",price=str(quote.amount))
        try:
            with journal.open("x",encoding="utf8") as f:
                json.dump(data,f)
                f.flush(); os.fsync(f.fileno())
        except FileExistsError:
            return "unknown",None
        # Preserve a small sanitized receipt even when verification is partial.
        try:
            result=self.provider.submit(source.song)
            status,ids,hints,metadata=inspect_receipt(source,result)
        except Exception:
            status,ids,hints,metadata="unknown",[],[],dict(shape="transport")
        data.update(state=status,clips=ids,clip_hints=hints,receipt_shape=metadata)
        try:
            suno_api_io.save_record(journal,data)
        except OSError:
            return "unknown",None
        return status,None

    def write_media_diag(self, source, data):
        enums={
            "stage":{"history","identity","redirect","http","mime","size","stream","empty",
                     "transport","decode-format","decode","save","ready"},
            "redirect":{"same-origin","other-origin","invalid","missing"},
            "mime":{"audio","binary","json","html","other","missing"},
            "action":{"preview","download"},
        }
        safe={k:v for k,values in enums.items() if isinstance((v:=data.get(k)),str) and v in values}
        for key,low,high in (("track_index",1,12),("track_count",1,12),("http",100,599),("version",1,2)):
            value=data.get(key)
            if type(value) is int and low<=value<=high:
                safe[key]=value
        try:
            self.folder.mkdir(parents=True,exist_ok=True)
            suno_api_io.save_record(self.journal(source).with_suffix(".media.json"),safe)
        except OSError:
            pass

    def local_groups(self, source):
        return [g for g in self._cached_groups(source, self.recorded(source))
                if len(self.media_cache.verified_paths(source,g,
                       self.media_cache.folder(source,g["batch"],g["version"])))==len(g["tracks"])]

    def fetch(self,source,batch,version,target,*,preview_role=None,on_progress=None,cache_only=False):
        existing=self.recorded(source)
        target=Path(target)
        def pick(groups):
            return next((g for g in groups if g["batch"]==batch and g["version"]==version),None)
        def select(group):
            rows=group["tracks"]
            if preview_role is None:
                return rows
            rows=[t for t in rows if t["role"]==preview_role]
            if len(rows)!=1 or preview_role not in STEM_ROLES:
                raise MediaError("identity")
            return rows
        def row(track,path):
            return dict(id=track["id"],label=track["label"],path=str(path),
                        midi="",kind="isolated",program=-2)
        known=pick(self._cached_groups(source,existing))
        if known:
            chosen=select(known)
            verified=self.media_cache.verified_paths(source,known,target,chosen)
            if len(verified)==len(chosen):
                if on_progress:
                    on_progress(len(chosen),len(chosen))
                return [row(t,verified[t["id"]]) for t in chosen]
        if cache_only:
            raise MediaError("local")
        groups,_,_=self.recover_groups(source,existing,save_diagnostic=True)
        group=pick(groups)
        if not group or known and self.media_cache.signature(known)!=self.media_cache.signature(group):
            self.write_media_diag(source,dict(stage="history"))
            raise MediaError("history")
        self.media_cache.save_groups(source,groups)
        chosen=select(group)
        verified=self.media_cache.verified_paths(source,group,target,chosen)
        complete=len(verified)
        if on_progress:
            on_progress(complete,len(chosen))
        target=Path(target)
        target.mkdir(parents=True,exist_ok=True)
        ret=[]
        with TemporaryDirectory(dir=target) as temp:
            for index,track in enumerate(chosen,1):
                if track["id"] in verified:
                    ret.append(row(track,verified[track["id"]]))
                    continue
                meta=dict(track_index=index,track_count=len(chosen),version=version+1,action="preview" if preview_role else "download")
                # File paths are constructed from a validated clip ID, never a URL or title.
                incoming=Path(temp)/(track["id"]+".mp3")
                try:
                    details=self.provider.download(track["id"],incoming) or {}
                except MediaError as exc:
                    self.write_media_diag(source,{**meta,**exc.details})
                    raise
                except (RuntimeError,ValueError,OSError):
                    self.write_media_diag(source,dict(meta,stage="transport"))
                    raise MediaError("transport") from None
                wave=target/(track["id"]+".wav")
                staged=Path(temp)/(track["id"]+".wav")
                try:
                    import soundfile as sf
                    with sf.SoundFile(str(incoming)) as src:
                        if not 8000<=src.samplerate<=192000 or not 1<=src.channels<=2 or not 0<src.frames/src.samplerate<=600:
                            raise MediaError("decode-format")
                        with sf.SoundFile(str(staged),mode="w",samplerate=src.samplerate,channels=src.channels,format="WAV",subtype="PCM_16") as out:
                            for block in src.blocks(blocksize=65536):
                                out.write(block)
                except (RuntimeError,OSError,MediaError) as exc:
                    stage=exc.details["stage"] if isinstance(exc,MediaError) else "decode"
                    self.write_media_diag(source,dict(meta,**details,stage=stage))
                    raise MediaError(stage) from None
                try:
                    os.replace(staged,wave)
                except OSError:
                    self.write_media_diag(source,dict(meta,**details,stage="save"))
                    raise MediaError("save") from None
                self.media_cache.record(source,group,target,track,wave)
                self.write_media_diag(source,dict(meta,**details,stage="ready"))
                ret.append(row(track,wave))
                complete+=1
                if on_progress:
                    on_progress(complete,len(chosen))
        return ret


class Provider:
    def _call(self,endpoint,body=None,query=None):
        import requests
        with requests.Session() as client:
            client.trust_env=False
            client.headers["Authorization"]="Bearer "+suno_api_io.test_key()
            return suno_api_io.api(client,endpoint,body=body,query=query)

    def history(self,song):
        return self._call("/api/music/songs",query={"stem_only":1,"source_song_id":song,"page":1,"page_size":100})

    def query_tracks(self,ids):
        return self._call("/api/music/query",body={"song_ids":",".join(ids)})

    def price(self):
        return quote_amount(self._call("/api/pricing/catalog"))

    def submit(self,song):
        import requests
        with requests.Session() as client:
            client.trust_env=False
            client.headers["Authorization"]="Bearer "+suno_api_io.test_key()
            with client.post(suno_api_io.ORIGIN+"/api/music/separate",
                             json={"song_id":song,"stem_mode":"twelve"},
                             timeout=(20,320),allow_redirects=False,stream=True) as response:
                safe={"_safe_http":response.status_code,
                      "_safe_trace":{k:response.headers[k] for k in ("x-request-id","request-id","cf-ray")
                                     if valid_id(response.headers.get(k))}}
                if response.status_code!=200:
                    return safe
                body=bytearray()
                for chunk in response.iter_content(8192):
                    body.extend(chunk)
                    if len(body)>1024*1024:
                        return safe
                try:
                    payload=json.loads(body)
                except (UnicodeDecodeError,ValueError):
                    return safe
                if not isinstance(payload,dict):
                    return safe
                return {**payload,**safe}

    def download(self,clip_id,path):
        import requests
        from urllib.parse import urljoin, urlsplit
        if not valid_id(clip_id):
            raise MediaError("identity")
        # Only the documented file-stream media endpoint; never repeat a paid split.
        endpoint=suno_api_io.ORIGIN+"/api/music/download-file"
        with requests.Session() as client:
            client.trust_env=False
            client.headers["Authorization"]="Bearer "+suno_api_io.test_key()
            with client.post(endpoint,json={"song_id":clip_id,"kind":"song"},
                            timeout=(15,120),allow_redirects=False,stream=True) as response:
                mime=response.headers.get("Content-Type","").split(";")[0].strip().lower()
                group=("audio" if mime.startswith("audio/") else "binary" if mime=="application/octet-stream"
                       else "json" if mime in ("application/json","application/problem+json")
                       else "html" if mime=="text/html" else "other" if mime else "missing")
                safe=dict(http=response.status_code,mime=group)
                if 300<=response.status_code<400:
                    redirect="missing"
                    location=response.headers.get("Location","")
                    if location:
                        try:
                            dst=urlsplit(urljoin(endpoint,location))
                            redirect=("same-origin" if dst.scheme=="https" and dst.hostname=="www.suno-api.io"
                                      and dst.port in (None,443) and not dst.username and not dst.password else "other-origin")
                        except ValueError:
                            redirect="invalid"
                    raise MediaError("redirect",**safe,redirect=redirect)
                if response.status_code!=200:
                    raise MediaError("http",**safe)
                if group not in ("audio","binary"):
                    raise MediaError("mime",**safe)
                received=0
                with Path(path).open("xb") as out:
                    try:
                        for chunk in response.iter_content(65536):
                            if not chunk:
                                continue
                            received+=len(chunk)
                            if received>64*1024*1024:
                                raise MediaError("size",**safe)
                            out.write(chunk)
                    except requests.RequestException:
                        raise MediaError("stream",**safe) from None
                if not received:
                    raise MediaError("empty",**safe)
                return safe
