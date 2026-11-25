"""App-local media cache for verified Suno track groups."""
from hashlib import sha256
import json
from pathlib import Path
import re

CLIP = re.compile(r"[A-Za-z0-9_-]{1,128}")
LIMIT = 512*1024*1024


def hash_file(path):
    result=sha256()
    with path.open("rb") as file:
        for block in iter(lambda:file.read(1024*1024),b""):
            result.update(block)
    return result.hexdigest()


class StemCache:
    def __init__(self,root):
        self.root=Path(root)

    def source_token(self,source):
        return {"song":source.song,"audio":source.audio}

    def folder(self,source,batch,version):
        key=sha256((source.song+":"+batch+":"+str(version)).encode()).hexdigest()
        return self.root/"tracks"/key

    def index(self,source):
        return self.root/(sha256(source.song.encode()).hexdigest()+".groups.json")

    @staticmethod
    def signature(group):
        return [[row["id"],row["label"],row["role"]] for row in sorted(group["tracks"],key=lambda x:x["id"])]

    @staticmethod
    def _read(path):
        try:
            if path.stat().st_size<=65536:
                item=json.loads(path.read_text("utf8"))
                return item if isinstance(item,dict) else {}
        except (ValueError,OSError):
            pass
        return {}

    @staticmethod
    def _write(path,content):
        from .suno_api_io import save_record
        try:
            path.parent.mkdir(parents=True,exist_ok=True)
            save_record(path,content)
        except OSError:
            pass # unusable cache is not a fault in the retrieved audio

    def save_groups(self,source,groups):
        self._write(self.index(source),dict(v=1,source=self.source_token(source),groups=groups))

    def groups(self,source):
        item=self._read(self.index(source))
        if item.get("v")!=1 or item.get("source")!=self.source_token(source):
            return []
        groups=item.get("groups")
        if not isinstance(groups,list) or not 1<=len(groups)<=100:
            return []
        seen=set(); ids=set()
        for g in groups:
            if not (isinstance(g,dict) and self._id(g.get("batch")) and type(g.get("version")) is int
                    and g["version"] in (0,1) and isinstance(g.get("tracks"),list) and 1<=len(g["tracks"])<=12):
                return []
            key=(g["batch"],g["version"])
            if key in seen:return []
            seen.add(key)
            for track in g["tracks"]:
                if not (isinstance(track,dict) and self._id(track.get("id")) and track["id"] not in ids and
                        isinstance(track.get("label"),str) and 1<=len(track["label"])<=100
                        and isinstance(track.get("role"),str) and len(track["role"])<=30):
                    return []
                ids.add(track["id"])
        return groups

    @staticmethod
    def _id(value):
        return isinstance(value,str) and bool(CLIP.fullmatch(value))

    def expected(self,source,group):
        return dict(v=1,source=self.source_token(source),batch=group["batch"],version=group["version"],
                    tracks=self.signature(group))

    def _read_assets(self,source,group,folder):
        data=self._read(folder/".verified-media.json")
        expected=self.expected(source,group)
        if any(data.get(key)!=value for key,value in expected.items()):
            return {}
        assets=data.get("assets")
        return assets if isinstance(assets,dict) else {}

    def verified_paths(self,source,group,folder,tracks=None):
        indexed=self._read_assets(source,group,folder)
        verified={}
        for track in group["tracks"] if tracks is None else tracks:
            rec=indexed.get(track["id"])
            asset=folder/(track["id"]+".wav")
            if not isinstance(rec,dict):
                continue
            try:
                if (asset.is_symlink() or asset.resolve().parent!=folder.resolve() or
                    not 0<asset.stat().st_size<=LIMIT or rec.get("bytes")!=asset.stat().st_size or
                    rec.get("sha256")!=hash_file(asset)):
                    continue
                verified[track["id"]]=asset
            except OSError:
                pass
        return verified

    def record(self,source,group,folder,track,path):
        try:
            size=path.stat().st_size
            if not 0<size<=LIMIT:
                return
            digest=hash_file(path)
        except OSError:
            return
        assets=self._read_assets(source,group,folder)
        assets[track["id"]]=dict(bytes=size,sha256=digest)
        self._write(folder/".verified-media.json",dict(self.expected(source,group),assets=assets))
