"""Local continuation receipt journal, independent of Cover and the project schema."""
from hashlib import sha256
import json
import math
from pathlib import Path
import sqlite3
import uuid


def point(seconds, duration):
    if (type(seconds) not in (int, float) or type(duration) not in (int, float)
            or not math.isfinite(seconds) or not math.isfinite(duration)
            or not 0 < seconds < duration):
        raise ValueError('续写点必须在来源音频内部。')
    return float(seconds)


# Group the state and operations for local preview.
class LocalPreview:
    """Offline wiring fixture: copies mock snippets from input, makes no music."""
    name = 'local-preview'

    # Submit.
    def submit(self, media, request, output):
        import soundfile as sf
        # Keep sound file on sf scoped to this block.
        with sf.SoundFile(media) as stream:
            # Reject this input when stream.frames < 2.
            if stream.frames < 2:
                raise ValueError('测试来源音频过短。')
            rate = stream.samplerate
            # Look up 'offset' on request['source'] for offset.
            offset = request['source'].get('offset', 0)
            # Take the smallest value for stop.
            stop = min(stream.frames, round((offset + request['duration'])*rate))
            # Take the largest value for lower.
            lower = max(0, round(offset*rate))
            # Reject this input when stop <= lower.
            if stop <= lower:
                raise ValueError('测试来源音频过短。')
            # Take the largest value for index.
            index = max(lower, min(stop-1, round((offset + request['point'])*rate)))
            # Seek on stream.
            stream.seek(index)
            # Use read on stream to compute tail.
            tail = stream.read(min(stop-index, 3*rate), dtype='float32', always_2d=True)
        results = []
        # Process i, n from enumerate((len(tail), max(1, len(tail) // 2))).
        for i, n in enumerate((len(tail), max(1, len(tail)//2))):
            ident = f"{request['id']}-{i+1}"
            # Divide to calculate path.
            path = output/(ident+'.wav')
            # Write on sf.
            sf.write(path, tail[:n], rate)
            # Collect this entry in results.
            results.append({'id':ident,'path':str(path),'duration':n/rate,
                            'state':'ready' if i == 0 else 'pending'})
        return results

    def poll(self, clip):
        return dict(clip, state='ready') if Path(clip['path']).is_file() else dict(clip,state='failed')


# Group the state and operations for gateway extend.
class GatewayExtend:
    """Interface contract only. Caller supplies authorized transport and materializer."""
    name = 'suno-api-io-extend'

    # Set up the gateway extend state and dependencies.
    def __init__(self, post, recover):
        self.post = post
        self.recover = recover

    # Submit.
    def submit(self, media, request, output):
        # Look up 'songId' on request['source'] for source.
        source = request['source'].get('songId')
        # Reject this input when not isinstance(source, str) or not source.strip().
        if not isinstance(source, str) or not source.strip():
            raise ValueError('此来源尚无续写编号；不会自动上传。')
        # Use post to compute data.
        data = self.post('/api/music/extend', {
            'model':'suno-v6', 'audioId':source, 'prompt':request['prompt'],
            'continueAt':request['point'], 'waitAudio':False,
        })
        if not isinstance(data,dict) or type(data.get('code')) is not int or data['code'] != 200:
            raise ValueError('续写回执未确认。')
        # Look up 'data' on data for response.
        response = data.get('data')
        # Choose rows based on isinstance(response, dict).
        rows = response.get('clips') if isinstance(response,dict) else None
        # Reject this input when not isinstance(rows, list) or not rows.
        if not isinstance(rows,list) or not rows:
            raise ValueError('续写回执未包含片段编号。')
        result = []
        # Process clip from rows.
        for clip in rows:
            # Choose ident based on isinstance(clip, dict).
            ident = clip.get('song_id') if isinstance(clip,dict) else None
            # Reject this input when not isinstance(ident, str) or not ident.strip().
            if not isinstance(ident,str) or not ident.strip():
                raise ValueError('续写回执包含无效片段编号。')
            # Look up 'status' on clip for status.
            status = clip.get('status')
            state = 'failed' if status in ('failed','error','cancelled','canceled') else 'pending'
            # Collect this entry in result.
            result.append({'id':ident,'state':state,'providerStatus':status})
        return result

    def poll(self, clip):
        # recover must use the exact receipt ID and return local playback metadata.
        result = self.recover(clip['id'])
        # Exit early when not isinstance(result, dict) or result.get('id') != clip['id'].
        if not isinstance(result,dict) or result.get('id') != clip['id']:
            return clip
        # Handle the case where result.get('state') == 'ready'.
        if result.get('state') == 'ready':
            path, duration = result.get('path'),result.get('duration')
            if (not isinstance(path,str) or not Path(path).is_file() or
                    type(duration) not in (int,float) or not math.isfinite(duration) or duration <= 0):
                return clip
        return result


# Group the state and operations for journal.
class Journal:
    # Set up the journal state and dependencies.
    def __init__(self, root, project, provider=None):
        # Use path to compute root.
        self.root = Path(root)
        # Normalize project to text.
        self.project = str(Path(project).resolve())
        self.provider = provider or LocalPreview()

    def _connection(self):
        # Mkdir on root.
        self.root.mkdir(parents=True, exist_ok=True)
        # Use connect on sqlite3 to compute db.
        db = sqlite3.connect(self.root/'requests.sqlite3')
        # Execute on db.
        db.execute('CREATE TABLE IF NOT EXISTS jobs (id TEXT PRIMARY KEY, project TEXT NOT NULL, '
                   'request_key TEXT UNIQUE NOT NULL, body TEXT NOT NULL)')
        return db

    # Save.
    def _save(self, doc):
        # Keep connection scoped to this block.
        with self._connection() as db:
            # Execute on db.
            db.execute('UPDATE jobs SET body=? WHERE id=? AND project=?',
                       (json.dumps(doc, ensure_ascii=False, allow_nan=False),doc['id'],self.project))

    def records(self):
        # Exit early when not (self.root / 'requests.sqlite3').is_file().
        if not (self.root/'requests.sqlite3').is_file():
            return []
        # Keep connection scoped to this block.
        with self._connection() as db:
            return [json.loads(r[0]) for r in db.execute(
                'SELECT body FROM jobs WHERE project=? ORDER BY rowid DESC', (self.project,))]

    # Submit.
    def submit(self, media, source, seconds, duration, prompt):
        # Use point to compute seconds.
        seconds = point(seconds,duration)
        # Use strip on prompt to compute prompt.
        prompt = prompt.strip()
        # Reject this input when not prompt or len(prompt) > 1000.
        if not prompt or len(prompt)>1000:
            raise ValueError('请输入 1–1000 字的创作要求。')
        # Reject this input when not Path(media).is_file().
        if not Path(media).is_file():
            raise ValueError('来源音频不可用。')
        args = [self.project,self.provider.name,source,seconds,prompt]
        # Use hexdigest to compute key.
        key = sha256(json.dumps(args, ensure_ascii=False).encode()).hexdigest()
        doc = {'id':uuid.uuid4().hex,'provider':self.provider.name,'source':source,
               'point':seconds,'duration':duration,'prompt':prompt,'status':'unknown','clips':[]}
        try:
            # Keep connection scoped to this block.
            with self._connection() as db:
                # Execute on db.
                db.execute('INSERT INTO jobs VALUES (?,?,?,?)',
                           (doc['id'],self.project,key,json.dumps(doc,ensure_ascii=False)))
        except sqlite3.IntegrityError as exc:
            raise ValueError('相同测试已记录，不会重新提交。') from exc
        # Divide to calculate output.
        output = self.root/doc['id']
        # Mkdir on output.
        output.mkdir()
        # Use submit on provider to compute clips.
        clips = self.provider.submit(media, doc, output)
        if not isinstance(clips,list) or not clips or len(set(c['id'] for c in clips))!=len(clips):
            raise ValueError('没有可确认的续写回执，未重新提交。')
        # Merge these entries into doc.
        doc.update(status='accepted',clips=clips)
        # Save.
        self._save(doc)
        return doc

    # Refresh.
    def refresh(self):
        # Process doc from self.records().
        for doc in self.records():
            if doc['status'] != 'accepted' or doc['provider'] != self.provider.name:
                continue
            # Process i, clip from enumerate(doc['clips']).
            for i, clip in enumerate(doc['clips']):
                # Handle the case where clip['state'] == 'pending'.
                if clip['state']=='pending':
                    try:
                        # Use poll on provider to compute update.
                        update = self.provider.poll(clip)
                        if update['id'] == clip['id'] and update['state'] in ('ready','pending','failed'):
                            doc['clips'][i] = update
                    except (OSError, ValueError, TimeoutError):
                        pass
            # Save.
            self._save(doc)
        return self.records()

    def candidates(self):
        rows = []
        # Process doc from self.records().
        for doc in self.records():
            # Process i, clip from enumerate(doc['clips'], 1).
            for i, clip in enumerate(doc['clips'],1):
                # Handle the case where clip['state'] == 'ready' and Path(clip['path']).is_file().
                if clip['state']=='ready' and Path(clip['path']).is_file():
                    # Collect this entry in rows.
                    rows.append(dict(id='continuation:'+clip['id'],path=clip['path'],
                                     label=f'续写片段 {i} · 本地测试',duration=clip['duration'],
                                     adopted=False,continuation=True,source=doc['source'],point=doc['point']))
        return rows
