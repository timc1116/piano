"""App-local media cache for verified Suno track groups."""
from hashlib import sha256
import json
from pathlib import Path
import re

# Use compile on re to compute clip.
CLIP = re.compile(r"[A-Za-z0-9_-]{1,128}")
# Scale the value for limit.
LIMIT = 512*1024*1024


def hash_file(path):
    # Use sha256 to compute result.
    result=sha256()
    # Keep open on path scoped to this block.
    with path.open("rb") as file:
        # Process block from iter(lambda : file.read(1024 * 1024), b'').
        for block in iter(lambda:file.read(1024*1024),b""):
            # Merge these entries into result.
            result.update(block)
    return result.hexdigest()


# Group the state and operations for stem cache.
class StemCache:
    # Set up the stem cache state and dependencies.
    def __init__(self,root):
        # Use path to compute root.
        self.root=Path(root)

    def source_token(self,source):
        return {"song":source.song,"audio":source.audio}

    def folder(self,source,batch,version):
        # Use hexdigest to compute key.
        key=sha256((source.song+":"+batch+":"+str(version)).encode()).hexdigest()
        return self.root/"tracks"/key

    # Index.
    def index(self,source):
        return self.root/(sha256(source.song.encode()).hexdigest()+".groups.json")

    @staticmethod
    def signature(group):
        return [[row["id"],row["label"],row["role"]] for row in sorted(group["tracks"],key=lambda x:x["id"])]

    # Read.
    @staticmethod
    def _read(path):
        try:
            # Handle the case where path.stat().st_size <= 65536.
            if path.stat().st_size<=65536:
                # Use loads on json to compute item.
                item=json.loads(path.read_text("utf8"))
                return item if isinstance(item,dict) else {}
        except (ValueError,OSError):
            pass
        return {}

    # Write.
    @staticmethod
    def _write(path,content):
        from .suno_api_io import save_record
        try:
            # Mkdir on parent.
            path.parent.mkdir(parents=True,exist_ok=True)
            # Save record.
            save_record(path,content)
        except OSError:
            pass # unusable cache is not a fault in the retrieved audio

    # Save groups.
    def save_groups(self,source,groups):
        # Write.
        self._write(self.index(source),dict(v=1,source=self.source_token(source),groups=groups))

    def groups(self,source):
        # Use read to compute item.
        item=self._read(self.index(source))
        if item.get("v")!=1 or item.get("source")!=self.source_token(source):
            return []
        # Look up 'groups' on item for groups.
        groups=item.get("groups")
        # Exit early when not isinstance(groups, list) or not 1 <= len(groups) <= 100.
        if not isinstance(groups,list) or not 1<=len(groups)<=100:
            return []
        # Snapshot seen as a set.
        seen=set(); ids=set()
        # Process g from groups.
        for g in groups:
            if not (isinstance(g,dict) and self._id(g.get("batch")) and type(g.get("version")) is int
                    and g["version"] in (0,1) and isinstance(g.get("tracks"),list) and 1<=len(g["tracks"])<=12):
                return []
            key=(g["batch"],g["version"])
            # Exit early when key in seen.
            if key in seen:return []
            # Collect key in seen.
            seen.add(key)
            # Process track from g['tracks'].
            for track in g["tracks"]:
                if not (isinstance(track,dict) and self._id(track.get("id")) and track["id"] not in ids and
                        isinstance(track.get("label"),str) and 1<=len(track["label"])<=100
                        and isinstance(track.get("role"),str) and len(track["role"])<=30):
                    return []
                # Collect track['id'] in ids.
                ids.add(track["id"])
        return groups

    @staticmethod
    def _id(value):
        return isinstance(value,str) and bool(CLIP.fullmatch(value))

    def expected(self,source,group):
        return dict(v=1,source=self.source_token(source),batch=group["batch"],version=group["version"],
                    tracks=self.signature(group))

    # Read assets.
    def _read_assets(self,source,group,folder):
        # Use read to compute data.
        data=self._read(folder/".verified-media.json")
        # Use expected to compute expected.
        expected=self.expected(source,group)
        if any(data.get(key)!=value for key,value in expected.items()):
            return {}
        # Look up 'assets' on data for assets.
        assets=data.get("assets")
        return assets if isinstance(assets,dict) else {}

    def verified_paths(self,source,group,folder,tracks=None):
        # Use read assets to compute indexed.
        indexed=self._read_assets(source,group,folder)
        verified={}
        # Process track from group['tracks'] if tracks is None else tracks.
        for track in group["tracks"] if tracks is None else tracks:
            # Look up track['id'] on indexed for rec.
            rec=indexed.get(track["id"])
            # Divide to calculate asset.
            asset=folder/(track["id"]+".wav")
            # Skip this entry when not isinstance(rec, dict).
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

    # Record.
    def record(self,source,group,folder,track,path):
        try:
            # Read size from path.stat().
            size=path.stat().st_size
            # Exit early when not 0 < size <= LIMIT.
            if not 0<size<=LIMIT:
                return
            # Use hash file to compute digest.
            digest=hash_file(path)
        except OSError:
            return
        # Use read assets to compute assets.
        assets=self._read_assets(source,group,folder)
        # Snapshot assets[track['id']] as a dict.
        assets[track["id"]]=dict(bytes=size,sha256=digest)
        # Write.
        self._write(folder/".verified-media.json",dict(self.expected(source,group),assets=assets))
