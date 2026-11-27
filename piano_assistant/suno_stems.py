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

# Use decimal to compute max price.
MAX_PRICE = Decimal("3.00")
# Use compile on re to compute ident.
IDENT = re.compile(r"[A-Za-z0-9_-]{1,128}")
# Use compile on re to compute safe hash.
SAFE_HASH = re.compile(r"[a-f0-9]{64}")


def valid_id(value):
    return isinstance(value, str) and bool(IDENT.fullmatch(value))


# Keep source fields together as one record.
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
    # Use project order on suno api io to compute spec.
    spec=suno_api_io.project_order(model)
    if not spec or spec.upload_digest!=model.binding.get("recording_sha256"):
        return
    try:
        # Use loads on json to compute a.
        a=json.loads((spec.folder/"order.json").read_text("utf8"))
        # Use loads on json to compute b.
        b=json.loads((spec.folder/"receipt.json").read_text("utf8"))
        # Use loads on json to compute links.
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
        # Process row from model.mixes.
        for row in model.mixes:
            if not (row.get("songId") or row.get("separationSongId")) and row.get("id") in links:
                row["separationSongId"]=links[row["id"]]
    except (OSError,TypeError,ValueError,KeyError):
        return


# Keep quote fields together as one record.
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
        # Handle the case where isinstance(obj, dict).
        if isinstance(obj,dict):
            # Handle the case where obj.get('price_key') == 'stems.auto_twelve'.
            if obj.get("price_key")=="stems.auto_twelve":
                yield obj
            # Process v from obj.values().
            for v in obj.values():
                yield from visit(v)
        elif isinstance(obj,list):
            # Process v from obj.
            for v in obj:
                yield from visit(v)
    # Snapshot entries as a list.
    entries=list(visit(node))
    # Exit early when len(entries) != 1.
    if len(entries)!=1:
        return None
    # Look up 'price' on entries[0] for value.
    value=entries[0].get("price")
    if not isinstance(value,dict) or any(not isinstance(value.get(k),str) for k in ("zh","en")):
        return None
    # Use fullmatch on re to compute cn.
    cn=re.fullmatch(r"([0-9]+(?:[.][0-9]{1,2})?) *元/次",value.get("zh",""))
    # Use fullmatch on re to compute en.
    en=re.fullmatch(r"¥([0-9]+(?:[.][0-9]{1,2})?) */ request",value.get("en",""))
    # Exit early when cn and en and (Decimal(cn[1]) == Decimal(en[1])).
    if cn and en and Decimal(cn[1])==Decimal(en[1]):
        return Decimal(cn[1])
    return None


STEM_ROLES = ("Backing Vocals","Vocals","Drums","Bass","Guitar","Keyboard","Percussion","Strings","Synth","FX","Brass","Woodwinds","Instrumental")
# Index the selected entries as role names.
ROLE_NAMES = {r.lower():r for r in STEM_ROLES}

# Track label.
def track_label(row):
    import unicodedata
    labels=[]
    # Process each key.
    for key in ("title","song_title","stem_type_group_name","stem_task"):
        # Look up key on row for value.
        value=row.get(key)
        # Handle the case where isinstance(value, str).
        if isinstance(value,str):
            # Use join on ' ' to compute value.
            value=" ".join(c for c in value.split())
            # Use join on '' to compute value.
            value="".join(c for c in value if unicodedata.category(c)[0]!="C")
            # Handle the case where value.
            if value:
                # Collect value[:100] in labels.
                labels.append(value[:100])
    # Process label from labels.
    for label in labels:
        # Use search on re to compute suffix.
        suffix=re.search(r"[(]([^()]+)[)]\s*$",label)
        # Use get on role names to compute role.
        role=ROLE_NAMES.get((suffix[1] if suffix else label).lower().strip())
        # Exit early when role.
        if role:
            return role,role
    return (labels[0] if labels else "", "")


def history_details(source, response):
    data = response.get("data") if isinstance(response,dict) and response.get("success") is True else None
    # Choose rows based on isinstance(data, dict).
    rows = data.get("items") if isinstance(data,dict) else None
    # Choose total based on isinstance(data, dict).
    total = data.get("total") if isinstance(data,dict) else None
    # Snapshot diagnostic as a dict.
    diagnostic = dict(shape="data.items" if isinstance(rows,list) else "invalid",
                      total=total if type(total) is int and 0<=total<=10000 else None,
                      inspected=0, unrelated=0, unresolved=0, duplicate=0, pending=0,
                      batch_missing=0, version_missing=0, source_missing=0)
    if not isinstance(rows,list) or type(total) is not int or total!=len(rows) or not 0<=total<=100:
        return [],True,diagnostic,"unverified"
    from collections import Counter
    # Use counter to compute counts.
    counts=Counter(r["song_id"] for r in rows if isinstance(r,dict) and valid_id(r.get("song_id")))
    grouped={}
    # Snapshot blocked as a set.
    blocked=set()
    unknown_batch=False
    had_matching=False
    # Process row from rows.
    for row in rows:
        diagnostic["inspected"]+=1
        # Handle the case where not isinstance(row, dict).
        if not isinstance(row,dict):
            diagnostic["unresolved"]+=1;unknown_batch=True
            continue
        # Look up 'song_id' on row for ident.
        ident=row.get("song_id")
        # Look up 'stem_from_id' on row for parent.
        parent=row.get("stem_from_id")
        # Handle the case where valid_id(parent) and parent != source.song.
        if valid_id(parent) and parent!=source.song:
            diagnostic["unrelated"]+=1
            foreign_batch=row.get("stem_batch_id") or row.get("client_request_id")
            # Look up 'stem_version_index' on row for foreign version.
            foreign_version=row.get("stem_version_index")
            if valid_id(foreign_batch) and type(foreign_version) is int and foreign_version in (0,1):
                # Collect foreign batch, foreign version in blocked.
                blocked.add((foreign_batch,foreign_version))
            continue
        # Handle the case where parent == source.song.
        if parent==source.song:
            had_matching=True
        else:
            diagnostic["source_missing"]+=1
            diagnostic["unresolved"]+=1;unknown_batch=True
            continue
        batch=row.get("stem_batch_id") or row.get("client_request_id")
        # Look up 'stem_version_index' on row for version.
        version=row.get("stem_version_index")
        # Handle the case where not valid_id(batch).
        if not valid_id(batch):
            diagnostic["batch_missing"]+=1
        # Handle the case where type(version) is not int or version not in (0, 1).
        if type(version) is not int or version not in (0,1):
            diagnostic["version_missing"]+=1
        if not valid_id(batch) or type(version) is not int or version not in (0,1):
            diagnostic["unresolved"]+=1
            # Handle the case where valid_id(batch).
            if valid_id(batch):
                # Merge these entries into blocked.
                blocked.update([(batch,0),(batch,1)])
            else:
                unknown_batch=True
            continue
        key=(batch,version)
        # Handle the case where not valid_id(ident) or counts[ident] != 1.
        if not valid_id(ident) or counts[ident]!=1:
            diagnostic["unresolved"]+=1
            # Accumulate diagnostic['duplicate'] for this step.
            diagnostic["duplicate"]+=int(valid_id(ident))
            # Collect key in blocked.
            blocked.add(key)
            continue
        # Collect row in grouped.setdefault(key, []).
        grouped.setdefault(key,[]).append(row)
    # Start an empty list for result.
    result=[]
    # Process batch, version, rows in group from sorted(grouped.items()).
    for (batch,version),rows_in_group in sorted(grouped.items()):
        if unknown_batch or (batch,version) in blocked or len(rows_in_group)>12:
            # Accumulate diagnostic['unresolved'] for this step.
            diagnostic["unresolved"]+=len(rows_in_group)
            continue
        tracks=[]
        # Process row from rows_in_group.
        for row in rows_in_group:
            # Use track label to compute name, role.
            name,role=track_label(row)
            # Handle the case where row.get('status') not in ('complete', 'completed').
            if row.get("status") not in ("complete","completed"):
                diagnostic["pending"]+=1
            elif name:
                # Collect this entry in tracks.
                tracks.append(dict(id=row["song_id"],label=name,role=role))
            else:
                diagnostic["unresolved"]+=1
        # Handle the case where tracks and len(tracks) == len(rows_in_group).
        if tracks and len(tracks)==len(rows_in_group):
            # Collect this entry in result.
            result.append(dict(batch=batch,version=version,tracks=tracks))
    reason="unverified" if diagnostic["unresolved"] or (rows and not had_matching) else "pending"
    return result,bool(rows),diagnostic,reason


# Parse history.
def parse_history(source,response):
    """Strict API for tests/consumers that require verification of every row."""
    # Use history details to compute groups, seen, diagnostic, reason.
    groups,seen,diagnostic,reason=history_details(source,response)
    # Reject this input when reason == 'unverified' or diagnostic['unrelated'].
    if reason=="unverified" or diagnostic["unrelated"]:
        raise ValueError("Could not verify separation history.")
    return groups,seen


def inspect_receipt(source,result):
    # Choose data based on isinstance(result, dict).
    data=result.get("data") if isinstance(result,dict) else None
    # Choose a based on isinstance(result, dict).
    a=result.get("clips") if isinstance(result,dict) else None
    # Choose b based on isinstance(data, dict).
    b=data.get("clips") if isinstance(data,dict) else None
    # Choose clips based on b is None.
    clips=a if b is None else b if a is None else None
    # Choose code based on isinstance(result, dict).
    code=result.get("code") if isinstance(result,dict) else None
    # Snapshot diagnostic as a dict.
    diagnostic=dict(shape="top" if a is not None and b is None else "nested" if b is not None and a is None else "ambiguous" if a is not None else "missing",
                    code=code if type(code) is int and 100<=code<=599 else None,
                    clip_count=len(clips) if isinstance(clips,list) and len(clips)<=1000 else None)
    # Choose http based on isinstance(result, dict).
    http=result.get("_safe_http") if isinstance(result,dict) else None
    # Handle the case where type(http) is int and 100 <= http <= 599.
    if type(http) is int and 100<=http<=599:
        diagnostic["http"]=http
    # Choose traces based on isinstance(result, dict).
    traces=result.get("_safe_trace",{}) if isinstance(result,dict) else {}
    # Handle the case where isinstance(traces, dict).
    if isinstance(traces,dict):
        # Index the selected entries as trace.
        trace={k: v for k,v in traces.items() if k in ("x-request-id","request-id","cf-ray") and valid_id(v)}
        # Handle the case where trace.
        if trace:
            diagnostic["trace"]=trace
    # Exit early when http is not None and http != 200.
    if http is not None and http!=200:
        return "unknown",[],[],diagnostic
    if type(code) is not int or code!=200 or not isinstance(clips,list) or not 1<=len(clips)<=24:
        return "unknown",[],[],diagnostic
    from collections import Counter
    # Use counter to compute counts.
    counts=Counter(c["song_id"] for c in clips if isinstance(c,dict) and valid_id(c.get("song_id")))
    proven=[];hints=[]
    # Process c from clips.
    for c in clips:
        if not isinstance(c,dict) or not valid_id(c.get("song_id")) or counts[c["song_id"]]!=1:
            continue
        # Handle the case where c.get('stem_from_id') == source.song.
        if c.get("stem_from_id")==source.song:
            # Collect c['song_id'] in proven.
            proven.append(c["song_id"])
        elif c.get("stem_from_id") is None:
            # Collect c['song_id'] in hints.
            hints.append(c["song_id"])
    # Merge these entries into diagnostic.
    diagnostic.update(proven_count=len(proven),unverified_count=len(hints),unmatched_count=len(clips)-len(proven)-len(hints))
    return ("accepted" if len(proven)==len(clips) else "reconcile" if proven or hints else "unknown"),proven,hints,diagnostic


# Group the state and operations for media error.
class MediaError(ValueError):
    # Set up the media error state and dependencies.
    def __init__(self, stage, **details):
        # Init on super().
        super().__init__(stage)
        # Snapshot details as a dict.
        self.details = dict(stage=stage, **details)


# Group the state and operations for separation.
class Separation:
    # Set up the separation state and dependencies.
    def __init__(self, folder, provider, clock=time.monotonic):
        # Use path to compute folder.
        self.folder=Path(folder)
        self.provider=provider
        self.clock=clock
        # Use stem cache to compute media cache.
        self.media_cache=StemCache(self.folder)

    def journal(self,source):
        return self.folder/(sha256(source.song.encode()).hexdigest()+".json")

    def recorded(self,source):
        # Use journal to compute journal.
        journal=self.journal(source)
        # Exit early when not journal.exists().
        if not journal.exists():
            return None
        # Use loads on json to compute data.
        data=json.loads(journal.read_text("utf8"))
        if data.get("song")!=source.song or data.get("audio")!=source.audio:
            raise ValueError("Separation order belongs to a different candidate. No request sent.")
        return data

    def enrich_from_query(self,source,response):
        # The documented read-only query gives exact clip source/status, not batch or version.
        # Never infer those from the query response, row order or title.
        query=getattr(self.provider,"query_tracks",None)
        data=response.get("data") if isinstance(response,dict) and response.get("success") is True else None
        # Choose rows based on isinstance(data, dict).
        rows=data.get("items") if isinstance(data,dict) else None
        if (not query or not isinstance(rows,list) or data.get("total")!=len(rows) or not 0<len(rows)<=100):
            return response,0
        # Collect the selected entries as ids.
        ids=[r["song_id"] for r in rows if isinstance(r,dict) and valid_id(r.get("song_id")) and
             r.get("stem_from_id") in (None,source.song) and
             (not r.get("stem_from_id") or not r.get("status"))]
        # Exit early when not 1 <= len(ids) <= 24 or len(ids) != len(set(ids)).
        if not 1<=len(ids)<=24 or len(ids)!=len(set(ids)):
            return response,0
        try:
            # Use query to compute details.
            details=query(ids)
        except (OSError,RuntimeError,ValueError):
            return response,0
        # Exit early when not isinstance(details, list) or len(details) > len(ids).
        if not isinstance(details,list) or len(details)>len(ids):
            return response,0
        # Start an empty mapping for found.
        found={}
        # Process d from details.
        for d in details:
            if not (isinstance(d,dict) and d.get("song_id") in ids and d["song_id"] not in found):
                return response,0
            found[d["song_id"]]=d
        result=[]
        updated=0
        # Process row from rows.
        for row in rows:
            # Choose detail based on isinstance(row, dict).
            detail=found.get(row.get("song_id")) if isinstance(row,dict) else None
            # Handle the case where detail and valid_id(detail.get('stem_from_id')).
            if detail and valid_id(detail.get("stem_from_id")):
                # Snapshot patch as a dict.
                patch=dict(stem_from_id=detail["stem_from_id"])
                # A contradiction remains unresolved, rather than trusting either feed.
                if row.get("stem_from_id") not in (None,detail["stem_from_id"]):
                    # Snapshot patch as a dict.
                    patch=dict(stem_from_id=None)
                # Process key from ('status', 'audio_url').
                for key in ("status","audio_url"):
                    # Handle the case where isinstance(detail.get(key), str).
                    if isinstance(detail.get(key),str):
                        patch[key]=detail[key]
                row={**row,**patch}
                updated+=1
            # Collect row in result.
            result.append(row)
        return {**response,"data":{**data,"items":result}},updated

    def recover_groups(self,source,existing,*,save_diagnostic):
        try:
            # Use enrich from query to compute response, probed.
            response,probed=self.enrich_from_query(source,self.provider.history(source.song))
            # Use history details to compute groups, seen, diagnostic, reason.
            groups,seen,diagnostic,reason=history_details(source,response)
            diagnostic["exact_query_matches"]=probed
        except (OSError,RuntimeError,ValueError):
            groups,seen,diagnostic,reason=[],True,dict(shape="transport"),"lookup-error"
        # Handle the case where save_diagnostic.
        if save_diagnostic:
            try:
                # Mkdir on folder.
                self.folder.mkdir(parents=True,exist_ok=True)
                # Save record on suno api io.
                suno_api_io.save_record(self.journal(source).with_suffix(".lookup.json"),diagnostic)
            except OSError:
                pass # no change to eligibility or accounting
        if existing and existing.get("state") in ("accepted","reconcile"):
            # Combine the flags or values for claimed.
            claimed=set(existing.get("clips",[]))|set(existing.get("clip_hints",[]))
            # Collect the selected entries as groups.
            groups=[g for g in groups if {t["id"] for t in g["tracks"]}<=claimed]
        return groups,seen,reason

    def _authorized_groups(self,groups,existing):
        # Handle the case where existing and existing.get('state') in ('accepted', 'reconcile').
        if existing and existing.get("state") in ("accepted","reconcile"):
            # Combine the flags or values for claimed.
            claimed=set(existing.get("clips",[]))|set(existing.get("clip_hints",[]))
            return [g for g in groups if {t["id"] for t in g["tracks"]}<=claimed]
        return groups

    def _cached_groups(self,source,existing):
        return self._authorized_groups(self.media_cache.groups(source),existing)

    # Check existing separation state before offering a new submission.
    def check(self,source):
        # Use recorded to compute existing.
        existing=self.recorded(source)
        # Prepare cached for this step.
        cached=self._cached_groups(source,existing)
        if any(len(self.media_cache.verified_paths(source,g,
                   self.media_cache.folder(source,g["batch"],g["version"])))==len(g["tracks"]) for g in cached):
            return "ready",cached
        # On ambiguous acceptance, read-only history remains safe, but no second paid action.
        groups,seen,reason=self.recover_groups(source,existing,save_diagnostic=True)
        # Handle the case where groups.
        if groups:
            # Save groups on media cache.
            self.media_cache.save_groups(source,groups)
            return "ready",groups
        # Exit early when reason in ('unverified', 'lookup-error').
        if reason in ("unverified","lookup-error"):
            return reason,None
        # Exit early when existing.
        if existing:
            return existing.get("state","unknown"),None
        # Exit early when seen.
        if seen:
            return "pending",None
        # Use price on provider to compute amount.
        amount=self.provider.price()
        if type(amount) is not Decimal or not amount.is_finite() or not Decimal(0)<amount<=MAX_PRICE:
            return "no-quote",None
        return "quote",Quote(source,amount,self.clock()+180)

    # Journal the confirmed submission so an uncertain response does not invite a repeat charge.
    def submit(self,source,quote):
        if not isinstance(quote,Quote) or quote.source!=source or self.clock()>=quote.expires:
            raise ValueError("The separation quote expired or belongs to another candidate.")
        # Use check to compute state, value.
        state,value=self.check(source)
        # Exit early when state != 'quote'.
        if state!="quote":
            return state,value
        # Exit early when value.amount != quote.amount.
        if value.amount!=quote.amount:
            return "quote",value # a new visible confirmation is needed
        journal=self.journal(source)
        # Mkdir on parent.
        journal.parent.mkdir(parents=True,exist_ok=True)
        # Snapshot data as a dict.
        data=dict(song=source.song,audio=source.audio,state="unknown",price=str(quote.amount))
        try:
            # Keep open on journal scoped to this block.
            with journal.open("x",encoding="utf8") as f:
                # Dump on json.
                json.dump(data,f)
                # Flush on f.
                f.flush(); os.fsync(f.fileno())
        except FileExistsError:
            return "unknown",None
        # Preserve a small sanitized receipt even when verification is partial.
        try:
            # Use submit on provider to compute result.
            result=self.provider.submit(source.song)
            # Use inspect receipt to compute status, ids, hints, metadata.
            status,ids,hints,metadata=inspect_receipt(source,result)
        except Exception:
            status,ids,hints,metadata="unknown",[],[],dict(shape="transport")
        # Merge these entries into data.
        data.update(state=status,clips=ids,clip_hints=hints,receipt_shape=metadata)
        try:
            # Save record on suno api io.
            suno_api_io.save_record(journal,data)
        except OSError:
            return "unknown",None
        return status,None

    # Write media diag.
    def write_media_diag(self, source, data):
        enums={
            "stage":{"history","identity","redirect","http","mime","size","stream","empty",
                     "transport","decode-format","decode","save","ready"},
            "redirect":{"same-origin","other-origin","invalid","missing"},
            "mime":{"audio","binary","json","html","other","missing"},
            "action":{"preview","download"},
        }
        # Index the selected entries as safe.
        safe={k:v for k,values in enums.items() if isinstance((v:=data.get(k)),str) and v in values}
        # Process each key, low, high.
        for key,low,high in (("track_index",1,12),("track_count",1,12),("http",100,599),("version",1,2)):
            # Look up key on data for value.
            value=data.get(key)
            # Handle the case where type(value) is int and low <= value <= high.
            if type(value) is int and low<=value<=high:
                safe[key]=value
        try:
            # Mkdir on folder.
            self.folder.mkdir(parents=True,exist_ok=True)
            # Save record on suno api io.
            suno_api_io.save_record(self.journal(source).with_suffix(".media.json"),safe)
        except OSError:
            pass

    def local_groups(self, source):
        return [g for g in self._cached_groups(source, self.recorded(source))
                if len(self.media_cache.verified_paths(source,g,
                       self.media_cache.folder(source,g["batch"],g["version"])))==len(g["tracks"])]

    # Fetch the selected separation group and check the local media before using it for scoring.
    def fetch(self,source,batch,version,target,*,preview_role=None,on_progress=None,cache_only=False):
        # Use recorded to compute existing.
        existing=self.recorded(source)
        # Use path to compute target.
        target=Path(target)
        # Pick.
        def pick(groups):
            return next((g for g in groups if g["batch"]==batch and g["version"]==version),None)
        # Select.
        def select(group):
            rows=group["tracks"]
            # Handle a missing preview role.
            if preview_role is None:
                return rows
            # Collect the selected entries as rows.
            rows=[t for t in rows if t["role"]==preview_role]
            # Reject this input when len(rows) != 1 or preview_role not in STEM_ROLES.
            if len(rows)!=1 or preview_role not in STEM_ROLES:
                raise MediaError("identity")
            return rows
        def row(track,path):
            return dict(id=track["id"],label=track["label"],path=str(path),
                        midi="",kind="isolated",program=-2)
        # Use pick to compute known.
        known=pick(self._cached_groups(source,existing))
        # Handle the case where known.
        if known:
            # Use select to compute chosen.
            chosen=select(known)
            # Prepare verified for this step.
            verified=self.media_cache.verified_paths(source,known,target,chosen)
            # Handle the case where len(verified) == len(chosen).
            if len(verified)==len(chosen):
                # Handle the case where on_progress.
                if on_progress:
                    # On progress.
                    on_progress(len(chosen),len(chosen))
                return [row(t,verified[t["id"]]) for t in chosen]
        # Reject this input when cache_only.
        if cache_only:
            raise MediaError("local")
        # Use recover groups to compute groups, , .
        groups,_,_=self.recover_groups(source,existing,save_diagnostic=True)
        # Use pick to compute group.
        group=pick(groups)
        if not group or known and self.media_cache.signature(known)!=self.media_cache.signature(group):
            # Write media diag.
            self.write_media_diag(source,dict(stage="history"))
            raise MediaError("history")
        # Save groups on media cache.
        self.media_cache.save_groups(source,groups)
        # Use select to compute chosen.
        chosen=select(group)
        # Prepare verified for this step.
        verified=self.media_cache.verified_paths(source,group,target,chosen)
        # Count items for complete.
        complete=len(verified)
        # Handle the case where on_progress.
        if on_progress:
            # On progress.
            on_progress(complete,len(chosen))
        # Use path to compute target.
        target=Path(target)
        # Mkdir on target.
        target.mkdir(parents=True,exist_ok=True)
        ret=[]
        # Keep temporary directory scoped to this block.
        with TemporaryDirectory(dir=target) as temp:
            # Process index, track from enumerate(chosen, 1).
            for index,track in enumerate(chosen,1):
                # Handle the case where track['id'] in verified.
                if track["id"] in verified:
                    # Collect this entry in ret.
                    ret.append(row(track,verified[track["id"]]))
                    continue
                # Snapshot meta as a dict.
                meta=dict(track_index=index,track_count=len(chosen),version=version+1,action="preview" if preview_role else "download")
                # File paths are constructed from a validated clip ID, never a URL or title.
                incoming=Path(temp)/(track["id"]+".mp3")
                try:
                    details=self.provider.download(track["id"],incoming) or {}
                except MediaError as exc:
                    # Write media diag.
                    self.write_media_diag(source,{**meta,**exc.details})
                    raise
                except (RuntimeError,ValueError,OSError):
                    # Write media diag.
                    self.write_media_diag(source,dict(meta,stage="transport"))
                    raise MediaError("transport") from None
                # Divide to calculate wave.
                wave=target/(track["id"]+".wav")
                # Divide to calculate staged.
                staged=Path(temp)/(track["id"]+".wav")
                try:
                    import soundfile as sf
                    # Keep sound file on sf scoped to this block.
                    with sf.SoundFile(str(incoming)) as src:
                        if not 8000<=src.samplerate<=192000 or not 1<=src.channels<=2 or not 0<src.frames/src.samplerate<=600:
                            raise MediaError("decode-format")
                        # Keep sound file on sf scoped to this block.
                        with sf.SoundFile(str(staged),mode="w",samplerate=src.samplerate,channels=src.channels,format="WAV",subtype="PCM_16") as out:
                            # Process block from src.blocks(blocksize=65536).
                            for block in src.blocks(blocksize=65536):
                                # Write on out.
                                out.write(block)
                except (RuntimeError,OSError,MediaError) as exc:
                    # Choose stage based on isinstance(exc, MediaError).
                    stage=exc.details["stage"] if isinstance(exc,MediaError) else "decode"
                    # Write media diag.
                    self.write_media_diag(source,dict(meta,**details,stage=stage))
                    raise MediaError(stage) from None
                try:
                    # Replace on os.
                    os.replace(staged,wave)
                except OSError:
                    # Write media diag.
                    self.write_media_diag(source,dict(meta,**details,stage="save"))
                    raise MediaError("save") from None
                # Record on media cache.
                self.media_cache.record(source,group,target,track,wave)
                # Write media diag.
                self.write_media_diag(source,dict(meta,**details,stage="ready"))
                # Collect row(track, wave) in ret.
                ret.append(row(track,wave))
                complete+=1
                # Handle the case where on_progress.
                if on_progress:
                    # On progress.
                    on_progress(complete,len(chosen))
        return ret


# Group the state and operations for provider.
class Provider:
    def _call(self,endpoint,body=None,query=None):
        import requests
        # Keep session on requests scoped to this block.
        with requests.Session() as client:
            client.trust_env=False
            # Combine the values for client.headers['Authorization'].
            client.headers["Authorization"]="Bearer "+suno_api_io.test_key()
            return suno_api_io.api(client,endpoint,body=body,query=query)

    def history(self,song):
        return self._call("/api/music/songs",query={"stem_only":1,"source_song_id":song,"page":1,"page_size":100})

    def query_tracks(self,ids):
        return self._call("/api/music/query",body={"song_ids":",".join(ids)})

    def price(self):
        return quote_amount(self._call("/api/pricing/catalog"))

    # Submit.
    def submit(self,song):
        import requests
        # Keep session on requests scoped to this block.
        with requests.Session() as client:
            client.trust_env=False
            # Combine the values for client.headers['Authorization'].
            client.headers["Authorization"]="Bearer "+suno_api_io.test_key()
            # Keep post on client scoped to this block.
            with client.post(suno_api_io.ORIGIN+"/api/music/separate",
                             json={"song_id":song,"stem_mode":"twelve"},
                             timeout=(20,320),allow_redirects=False,stream=True) as response:
                # Assemble the mapping for safe.
                safe={"_safe_http":response.status_code,
                      "_safe_trace":{k:response.headers[k] for k in ("x-request-id","request-id","cf-ray")
                                     if valid_id(response.headers.get(k))}}
                # Exit early when response.status_code != 200.
                if response.status_code!=200:
                    return safe
                # Use bytearray to compute body.
                body=bytearray()
                # Process chunk from response.iter_content(8192).
                for chunk in response.iter_content(8192):
                    # Merge these entries into body.
                    body.extend(chunk)
                    # Exit early when len(body) > 1024 * 1024.
                    if len(body)>1024*1024:
                        return safe
                try:
                    # Use loads on json to compute payload.
                    payload=json.loads(body)
                except (UnicodeDecodeError,ValueError):
                    return safe
                # Exit early when not isinstance(payload, dict).
                if not isinstance(payload,dict):
                    return safe
                return {**payload,**safe}

    def download(self,clip_id,path):
        import requests
        from urllib.parse import urljoin, urlsplit
        # Reject this input when not valid_id(clip_id).
        if not valid_id(clip_id):
            raise MediaError("identity")
        # Only the documented file-stream media endpoint; never repeat a paid split.
        endpoint=suno_api_io.ORIGIN+"/api/music/download-file"
        # Keep session on requests scoped to this block.
        with requests.Session() as client:
            client.trust_env=False
            # Combine the values for client.headers['Authorization'].
            client.headers["Authorization"]="Bearer "+suno_api_io.test_key()
            # Keep post on client scoped to this block.
            with client.post(endpoint,json={"song_id":clip_id,"kind":"song"},
                            timeout=(15,120),allow_redirects=False,stream=True) as response:
                # Use lower to compute mime.
                mime=response.headers.get("Content-Type","").split(";")[0].strip().lower()
                # Choose group based on mime.startswith('audio/').
                group=("audio" if mime.startswith("audio/") else "binary" if mime=="application/octet-stream"
                       else "json" if mime in ("application/json","application/problem+json")
                       else "html" if mime=="text/html" else "other" if mime else "missing")
                # Snapshot safe as a dict.
                safe=dict(http=response.status_code,mime=group)
                # Handle the case where 300 <= response.status_code < 400.
                if 300<=response.status_code<400:
                    redirect="missing"
                    # Look up 'Location' on headers for location.
                    location=response.headers.get("Location","")
                    # Handle the case where location.
                    if location:
                        try:
                            # Use urlsplit to compute dst.
                            dst=urlsplit(urljoin(endpoint,location))
                            redirect=("same-origin" if dst.scheme=="https" and dst.hostname=="www.suno-api.io"
                                      and dst.port in (None,443) and not dst.username and not dst.password else "other-origin")
                        except ValueError:
                            redirect="invalid"
                    raise MediaError("redirect",**safe,redirect=redirect)
                # Reject this input when response.status_code != 200.
                if response.status_code!=200:
                    raise MediaError("http",**safe)
                # Reject this input when group not in ('audio', 'binary').
                if group not in ("audio","binary"):
                    raise MediaError("mime",**safe)
                received=0
                # Keep open on Path(path) scoped to this block.
                with Path(path).open("xb") as out:
                    try:
                        # Process chunk from response.iter_content(65536).
                        for chunk in response.iter_content(65536):
                            # Skip this entry when no chunk.
                            if not chunk:
                                continue
                            # Accumulate received for this step.
                            received+=len(chunk)
                            # Reject this input when received > 64 * 1024 * 1024.
                            if received>64*1024*1024:
                                raise MediaError("size",**safe)
                            # Write on out.
                            out.write(chunk)
                    except requests.RequestException:
                        raise MediaError("stream",**safe) from None
                # Reject this input when no received.
                if not received:
                    raise MediaError("empty",**safe)
                return safe
