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


class LocalPreview:
    """Offline wiring fixture: copies mock snippets from input, makes no music."""
    name = 'local-preview'

    def submit(self, media, request, output):
        import soundfile as sf
        with sf.SoundFile(media) as stream:
            if stream.frames < 2:
                raise ValueError('测试来源音频过短。')
            rate = stream.samplerate
            offset = request['source'].get('offset', 0)
            stop = min(stream.frames, round((offset + request['duration'])*rate))
            lower = max(0, round(offset*rate))
            if stop <= lower:
                raise ValueError('测试来源音频过短。')
            index = max(lower, min(stop-1, round((offset + request['point'])*rate)))
            stream.seek(index)
            tail = stream.read(min(stop-index, 3*rate), dtype='float32', always_2d=True)
        results = []
        for i, n in enumerate((len(tail), max(1, len(tail)//2))):
            ident = f"{request['id']}-{i+1}"
            path = output/(ident+'.wav')
            sf.write(path, tail[:n], rate)
            results.append({'id':ident,'path':str(path),'duration':n/rate,
                            'state':'ready' if i == 0 else 'pending'})
        return results

    def poll(self, clip):
        return dict(clip, state='ready') if Path(clip['path']).is_file() else dict(clip,state='failed')


class GatewayExtend:
    """Interface contract only. Caller supplies authorized transport and materializer."""
    name = 'suno-api-io-extend'

    def __init__(self, post, recover):
        self.post = post
        self.recover = recover

    def submit(self, media, request, output):
        source = request['source'].get('songId')
        if not isinstance(source, str) or not source.strip():
            raise ValueError('此来源尚无续写编号；不会自动上传。')
        data = self.post('/api/music/extend', {
            'model':'suno-v6', 'audioId':source, 'prompt':request['prompt'],
            'continueAt':request['point'], 'waitAudio':False,
        })
        if not isinstance(data,dict) or type(data.get('code')) is not int or data['code'] != 200:
            raise ValueError('续写回执未确认。')
        response = data.get('data')
        rows = response.get('clips') if isinstance(response,dict) else None
        if not isinstance(rows,list) or not rows:
            raise ValueError('续写回执未包含片段编号。')
        result = []
        for clip in rows:
            ident = clip.get('song_id') if isinstance(clip,dict) else None
            if not isinstance(ident,str) or not ident.strip():
                raise ValueError('续写回执包含无效片段编号。')
            status = clip.get('status')
            state = 'failed' if status in ('failed','error','cancelled','canceled') else 'pending'
            result.append({'id':ident,'state':state,'providerStatus':status})
        return result

    def poll(self, clip):
        # recover must use the exact receipt ID and return local playback metadata.
        result = self.recover(clip['id'])
        if not isinstance(result,dict) or result.get('id') != clip['id']:
            return clip
        if result.get('state') == 'ready':
            path, duration = result.get('path'),result.get('duration')
            if (not isinstance(path,str) or not Path(path).is_file() or
                    type(duration) not in (int,float) or not math.isfinite(duration) or duration <= 0):
                return clip
        return result


class Journal:
    def __init__(self, root, project, provider=None):
        self.root = Path(root)
        self.project = str(Path(project).resolve())
        self.provider = provider or LocalPreview()

    def _connection(self):
        self.root.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.root/'requests.sqlite3')
        db.execute('CREATE TABLE IF NOT EXISTS jobs (id TEXT PRIMARY KEY, project TEXT NOT NULL, '
                   'request_key TEXT UNIQUE NOT NULL, body TEXT NOT NULL)')
        return db

    def _save(self, doc):
        with self._connection() as db:
            db.execute('UPDATE jobs SET body=? WHERE id=? AND project=?',
                       (json.dumps(doc, ensure_ascii=False, allow_nan=False),doc['id'],self.project))

    def records(self):
        if not (self.root/'requests.sqlite3').is_file():
            return []
        with self._connection() as db:
            return [json.loads(r[0]) for r in db.execute(
                'SELECT body FROM jobs WHERE project=? ORDER BY rowid DESC', (self.project,))]

    def submit(self, media, source, seconds, duration, prompt):
        seconds = point(seconds,duration)
        prompt = prompt.strip()
        if not prompt or len(prompt)>1000:
            raise ValueError('请输入 1–1000 字的创作要求。')
        if not Path(media).is_file():
            raise ValueError('来源音频不可用。')
        args = [self.project,self.provider.name,source,seconds,prompt]
        key = sha256(json.dumps(args, ensure_ascii=False).encode()).hexdigest()
        doc = {'id':uuid.uuid4().hex,'provider':self.provider.name,'source':source,
               'point':seconds,'duration':duration,'prompt':prompt,'status':'unknown','clips':[]}
        try:
            with self._connection() as db:
                db.execute('INSERT INTO jobs VALUES (?,?,?,?)',
                           (doc['id'],self.project,key,json.dumps(doc,ensure_ascii=False)))
        except sqlite3.IntegrityError as exc:
            raise ValueError('相同测试已记录，不会重新提交。') from exc
        output = self.root/doc['id']
        output.mkdir()
        clips = self.provider.submit(media, doc, output)
        if not isinstance(clips,list) or not clips or len(set(c['id'] for c in clips))!=len(clips):
            raise ValueError('没有可确认的续写回执，未重新提交。')
        doc.update(status='accepted',clips=clips)
        self._save(doc)
        return doc

    def refresh(self):
        for doc in self.records():
            if doc['status'] != 'accepted' or doc['provider'] != self.provider.name:
                continue
            for i, clip in enumerate(doc['clips']):
                if clip['state']=='pending':
                    try:
                        update = self.provider.poll(clip)
                        if update['id'] == clip['id'] and update['state'] in ('ready','pending','failed'):
                            doc['clips'][i] = update
                    except (OSError, ValueError, TimeoutError):
                        pass
            self._save(doc)
        return self.records()

    def candidates(self):
        rows = []
        for doc in self.records():
            for i, clip in enumerate(doc['clips'],1):
                if clip['state']=='ready' and Path(clip['path']).is_file():
                    rows.append(dict(id='continuation:'+clip['id'],path=clip['path'],
                                     label=f'续写片段 {i} · 本地测试',duration=clip['duration'],
                                     adopted=False,continuation=True,source=doc['source'],point=doc['point']))
        return rows
