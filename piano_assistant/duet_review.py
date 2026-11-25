"""Offline, candidate-bound two-stem excerpt review and engraving."""
from copy import deepcopy
import json
import math
import os
from pathlib import Path
import shutil
import sqlite3
from tempfile import TemporaryDirectory
import xml.etree.ElementTree as ET

import numpy as np
import soundfile as sf

from .atomic_publish import publish_new_file
from .keyboard_draft import check_file, split_hands
from .keyboard_score import notation
from .score_view import MUSESCORE, render_musicxml, run_process
from .workspace_model import snapshot

PARTS = ('Piano', 'Violin', 'Ensemble')


def score_number(value, field):
    """Unbox supported NumPy scalars without parsing strings or narrowing precision."""
    if isinstance(value, (np.integer, np.floating)):
        value = value.item()
    if type(value) not in (int, float) or (type(value) is float and not math.isfinite(value)) or value < 0:
        raise ValueError(f'{field}: invalid {value!r} ({type(value).__name__})')
    return value


def score_beats(values):
    beats = [score_number(t, 'beats') for t in values]
    if len(beats) < 2 or any(b <= a for a, b in zip(beats, beats[1:])):
        raise ValueError('Beat times must increase strictly')
    return beats


def read_binding(db):
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='qt_duet_review'").fetchone():
        return json.loads(db.execute("SELECT document FROM qt_duet_review").fetchone()[0])


def bind(project, row, profile, *, target=None):
    doc = json.loads(profile.read_text('utf8'))
    if doc.get('schema') == 'candidate-stems-v1':
        from .candidate_score import bind_tracks
        doc = bind_tracks(doc, row, profile.parent)
        target = target or project.with_name(project.stem + '-分轨.piano')
    else:
        doc = bind_legacy(doc, row, profile)
        target = target or project.with_name(project.stem + '-双轨.piano')
    with TemporaryDirectory(dir=target.parent) as tmp:
        stage = Path(tmp)/'linked.piano'
        snapshot(project, stage)
        with sqlite3.connect(stage) as db:
            db.execute("CREATE TABLE IF NOT EXISTS qt_duet_review (document TEXT NOT NULL)")
            db.execute("DELETE FROM qt_duet_review")
            db.execute("INSERT INTO qt_duet_review VALUES (?)", (json.dumps(doc),))
        db.close()
        publish_new_file(stage, target)
    return target


def bind_legacy(doc, row, profile):
    source = (profile.parent / doc['source']).resolve()
    manifest = json.loads(source.read_text('utf8'))
    if not (doc['candidate'] == row['id'] and doc['song'] == row.get('songId') == manifest['song_id']):
        raise ValueError('双轨来源与所选候选不一致。')
    check_file(row['path'], row['id'], 'Cover')
    entries = {r['file']: r for r in manifest['tracks']}
    doc['tracks'] = {}
    for role in ('piano', 'violin'):
        name = doc[role]
        entry = entries[name]
        path = source.parent / name
        digest = check_file(path, entry['sha256'], name)
        doc['tracks'][role] = dict(path=str(path), sha256=digest)
    if doc['tracks']['piano']['sha256'] == doc['tracks']['violin']['sha256']:
        raise ValueError('两件乐器指向了同一轨。')
    checks = [sf.info(r['path']) for r in doc['tracks'].values()]
    p, v = checks
    beats, context = score_beats(doc['beats']), doc['context']
    if ((p.frames,p.samplerate,p.channels) != (v.frames,v.samplerate,v.channels)
            or abs(row['duration']-p.duration) > .15
            or doc['meter'] < 1 or len(beats)<2 or (len(beats)-1)%doc['meter']
            or not 0 <= context[0] <= beats[0] < beats[-1] <= context[1] <= p.duration):
        raise ValueError('分轨时长、拍点或校对范围不一致。')
    return doc


def full_score_profile(doc, project):
    if doc.get('schema') == 'candidate-stems-v1':
        return doc  # This binding stores the full candidate clock in the project.
    path = project.with_suffix('.full-grid.json')
    if not path.is_file():
        raise ValueError('未找到本工程的全曲拍点文件：' + str(path))
    grid = json.loads(path.read_text('utf8'))
    hashes = {role: track['sha256'] for role, track in doc['tracks'].items()}
    if grid['candidate'] != doc['candidate'] or grid['tracks'] != hashes:
        raise ValueError('全曲拍点与工程双轨不一致。')
    beats = score_beats(grid['beats'])
    local = score_beats(doc['beats'])
    meter = doc['meter']
    if (beats[0] != 0 or (len(beats)-1) % meter or local[0] not in beats
            or beats.index(local[0]) % meter
            or beats[beats.index(local[0]):beats.index(local[0])+len(local)] != local):
        raise ValueError('全曲拍点与已关联的局部小节不一致。')
    for role, track in doc['tracks'].items():
        check_file(track['path'], hashes[role], role)
        info = sf.info(track['path'])
        if round(beats[-1]*info.samplerate) != info.frames:
            raise ValueError('全曲终点与分轨采样长度不符。')
    return dict(doc, beats=beats, context=[0, beats[-1]], reviewed=doc)


def read_audio(track, left, right):
    with sf.SoundFile(track['path']) as f:
        f.seek(round(left*f.samplerate))
        return f.read(round(right*f.samplerate)-f.tell(), always_2d=True), f.samplerate


def prepare_audio(doc, folder):
    folder.mkdir()
    left, right = doc['beats'][0], doc['beats'][-1]
    signals = []
    for role in ('piano','violin'):
        track = doc['tracks'][role]
        check_file(track['path'],track['sha256'],role)
        samples, rate = read_audio(track,left,right)
        if np.max(abs(samples)) < 1e-5:
            raise ValueError('试听段内分轨静音。')
        signals.append(samples)
    mix = signals[0]+signals[1]
    gain = 1/max(1, np.max(abs(mix)), *(np.max(abs(s)) for s in signals))
    for name, samples in zip(PARTS, [*signals, mix]):
        sf.write(folder/(name+'.wav'),samples*gain,rate,subtype='PCM_16')


def violin_events(samples, rate, origin):
    import librosa
    from scipy import ndimage, signal
    mono = samples.mean(axis=1)
    div = math.gcd(rate,16000)
    x = signal.resample_poly(mono,16000//div,rate//div)
    f, _, _ = librosa.pyin(x,fmin=180,fmax=1600,sr=16000,frame_length=1024,hop_length=160)
    frames = np.minimum(np.rint(np.arange(len(f))*rate/100).astype(int),len(mono)-1)
    rms = np.sqrt(ndimage.uniform_filter1d(mono**2,round(rate*.03))[frames].clip(1e-12))
    states = np.r_[0,np.arange(54,97)]
    pitch = 69+12*np.log2(f/440)
    cost = .6*np.minimum((np.nan_to_num(pitch[:,None],nan=55)-states)**2,16)
    silent = ~np.isfinite(f) | (rms < .004)
    cost[silent,:] = 2.1
    cost[:,0] = np.where(silent,0,2.3)
    transition = 6*(states[:,None]!=states[None,:])
    back = []
    value = cost[0]
    for frame in cost[1:]:
        matrix = value[:,None]+transition
        indices = matrix.argmin(axis=0)
        value = frame+matrix[indices,np.arange(len(states))]
        back.append(indices)
    index = value.argmin()
    path = [states[index]]
    for indices in reversed(back):
        index = indices[index]
        path.append(states[index])
    path = np.array(path[::-1])
    cuts = np.r_[0,np.flatnonzero(np.diff(path))+1,len(path)]
    for a,b in zip(cuts,cuts[1:]):
        if path[a] and b-a>=7:
            level = mono[round(a*rate/100):round(b*rate/100)].std()
            yield origin+a/100, origin+b/100, path[a], np.clip(76+12*np.log2(max(.01,level)/.08),52,100)


def clipped(events, left, right, release_margin):
    result = []
    for start,end,pitch,velocity in events:
        start = score_number(start, 'note.start')
        end = score_number(end, 'note.end')
        if end <= start:
            raise ValueError('Note end must follow its start')
        if end > left+release_margin and start < right-.035:
            result.append(dict(id=str(len(result)),pitch=int(pitch),velocity=int(velocity),
                               start=max(0,start-left),end=min(end,right)-left))
    return result


def notation_tail(clock):
    """Put the final partial beat on the engraver's 1/64-quarter grid.

    Only the display grid changes. The final tempo maps this notated length
    onto the same exact source-audio interval, without moving earlier beats.
    """
    if not clock:
        return 1.
    return max(1,min(64,round(clock["tail"]*64)))/64


def engrave(name, notes, pedals, doc, folder, *, spec=None):
    beats = score_beats(doc['beats'])
    duration = beats[-1] - beats[0]
    notes = [dict(n, start=score_number(n['start'], 'note.start'),
                  end=score_number(n['end'], 'note.end')) for n in notes]
    pedals = [dict(e, time=score_number(e['time'], 'pedal.time')) for e in pedals]
    if any(not n['start'] < n['end'] <= duration for n in notes):
        raise ValueError('Invalid excerpt note interval')
    if any(e['time'] > duration for e in pedals):
        raise ValueError('Pedal outside excerpt')
    single_staff = spec['program'] != 0 if spec else name == 'Violin'
    groups = []
    for note in notes:
        if not groups or note['start']-groups[-1][0]['start']>.055:
            groups.append([])
        groups[-1].append(note)
    hands = {}
    for group in groups:
        for hand, chord in split_hands(sorted(group,key=lambda n:n['pitch'])):
            for n in chord:
                hands[n['id']] = ({1:'right',2:'left'}[n['duet_staff']] if 'duet_staff' in n else
                                  'right' if single_staff or n['pitch']>=61 else hand)
    reviewed_clock=doc.get('clock') or {}
    tail=notation_tail(reviewed_clock)
    from . import meter_choices
    denominator=meter_choices.denominator_for(doc['meter'],reviewed_clock,legacy_review=bool(reviewed_clock))
    grouping=meter_choices.definition(doc['meter'],denominator,reviewed_clock.get('grouping'))
    compound=denominator==8 and all(x==3 for x in grouping)
    grid = dict(version='1',status='candidate',origin_seconds=0,pickup_quarters=reviewed_clock.get('pickup',0)*4/denominator,
                meter_map=[dict(bar=1,numerator=doc['meter'],denominator=denominator)],
                tempo_map=[dict(beat=i,bpm=score_number(60*(tail if i==len(beats)-2 else 1)/(b-a), 'bpm'))
                           for i,(a,b) in enumerate(zip(beats,beats[1:]))])
    meta = dict(label=doc['title'],grid=grid,grid_source='双轨校对拍点',excerpt_quarters=len(beats)-2+tail if reviewed_clock else len(beats)-1,
                treble_only=single_staff,compound_pulse=compound,simplify_note_spelling=True,
                meter_groups=grouping if 'denominator' in reviewed_clock else None)
    piece = dict(piece_id=name,version_id='excerpt',keyboard_draft=meta,notes=notes,pedals=pedals,
                 annotations=dict(notes=[dict(note_id=k,hand=dict(value=h)) for k,h in hands.items()]))
    path = folder/(name+'.musicxml')
    notation(piece,path)
    tree = ET.parse(path)
    part, header = tree.find('part'),tree.find('part-list/score-part')
    pid = spec['key'] if spec else ('P2' if single_staff else 'P1')
    label = spec['label'] if spec else name
    part.set('id',pid)
    header.set('id',pid)
    header.find('part-name').text = label
    inst = ET.SubElement(header,'score-instrument',id=pid+'-I1')
    ET.SubElement(inst,'instrument-name').text = label
    midi = ET.SubElement(header,'midi-instrument',id=pid+'-I1')
    ET.SubElement(midi,'midi-channel').text = str(spec['channel']) if spec else ('2' if single_staff else '1')
    ET.SubElement(midi,'midi-program').text = str(spec['program'] + 1) if spec else ('41' if single_staff else '1')
    attr = part.find('measure/attributes')
    key = ET.Element('key')
    ET.SubElement(key,'fifths').text = str(doc.get('fifths',0))
    attr.insert(1,key)
    if single_staff:
        attr.remove(attr.find("clef[@number='2']"))
        attr.find('staves').text = '1'
    tree.find('work/work-title').text = doc['title']+' · '+label
    return tree


def label_midi(path, name, end_quarters=None, labels=None, *, meter_doc=None):
    """Move the shared clock to track zero and label MuseScore's staff tracks."""
    import mido
    midi = mido.MidiFile(path)
    clock = {}
    music = []
    for track in midi.tracks:
        cleaned = mido.MidiTrack()
        tick = last = 0
        for event in track:
            tick += event.time
            if event.type in ('set_tempo','time_signature','key_signature'):
                clock[tick,event.type] = event
            elif event.type not in ('end_of_track','track_name'):
                cleaned.append(event.copy(time=tick-last))
                last = tick
        if cleaned:
            music.append(cleaned)
    conductor = mido.MidiTrack()
    if meter_doc and (meter_doc.get('clock') or {}).get('denominator'):
        from . import meter_choices
        notated=meter_doc['meter']
        timing=meter_doc['clock']
        denominator=timing['denominator']
        groups=meter_choices.definition(notated,denominator,timing.get('grouping'))
        # SMF supports only a constant click period. Asymmetric meters use
        # the denominator pulse plus a non-sounding grouping marker.
        clicks=round(24*meter_choices.tap_scale(denominator,groups,meter_choices.default_tap(denominator,groups)))
        clock[0,'time_signature']=mido.MetaMessage('time_signature',numerator=notated,denominator=denominator,clocks_per_click=clicks)
        if denominator==8 and len(set(groups))>1:
            clock[0,'~meter_grouping']=mido.MetaMessage('marker',text='Beat grouping: '+'+'.join(map(str,groups))+' (eighth notes)')
    previous = 0
    for (tick,_),event in sorted(clock.items()):
        conductor.append(event.copy(time=tick-previous))
        previous = tick
    if end_quarters is not None:
        end_tick = round(end_quarters*midi.ticks_per_beat)
        conductor.append(mido.MetaMessage('end_of_track', time=end_tick-previous))
    labels = labels or {'Ensemble':['Violin','Piano RH','Piano LH'],
              'Piano':['Piano RH','Piano LH'], 'Violin':['Violin']}[name]
    if len(music) != len(labels):
        raise ValueError('MIDI 声部数与谱表不一致。')
    for label, track in zip(labels,music):
        track.insert(0,mido.MetaMessage('track_name',name=label))
    midi.tracks = [conductor,*music]
    midi.save(path)


def merge_scores(p, v, title):
    ensemble = deepcopy(v)
    ensemble.find('work/work-title').text = title+' · 合奏'
    header = deepcopy(p.find('part-list/score-part'))
    keyboard = deepcopy(p.find('part'))
    used = {node.get('id') for node in ensemble.iter() if 'id' in node.attrib}
    reserved = used | {node.get('id') for node in p.iter() if 'id' in node.attrib}
    renamed = {}
    for note in keyboard.findall('.//note[@id]'):
        old = note.get('id')
        if old in used:
            base = f"{keyboard.get('id')}-{old}"
            new = base
            suffix = 2
            while new in reserved:
                new = f'{base}-{suffix}'
                suffix += 1
            reserved.add(new)
            note.set('id', new)
            renamed[old] = new

    # A local XLink resolves within its source score before the parts are merged.
    href = '{http://www.w3.org/1999/xlink}href'
    for subtree in (header, keyboard):
        for node in subtree.iter():
            target = node.get(href, '')
            if target.startswith('#') and target[1:] in renamed:
                node.set(href, '#' + renamed[target[1:]])
    ensemble.find('part-list').append(header)
    ensemble.getroot().append(keyboard)
    for bar in keyboard.findall('measure'):
        for direction in bar.findall('direction'):
            if direction.find('sound[@tempo]') is not None:
                bar.remove(direction)
    return ensemble


def piano_events(doc, folder):
    import pretty_midi
    folder.mkdir(exist_ok=True)
    origin, stop = doc['context']
    samples, rate = read_audio(doc['tracks']['piano'], origin, stop)
    piano_wav = folder/'analysis.wav'
    sf.write(piano_wav,samples,rate,subtype='PCM_16')
    python = Path(__file__).resolve().parents[1]/'.venv-transkun/Scripts/python.exe'
    raw = folder/'transcription.mid'
    run_process([python,'-m','transkun.transcribe',piano_wav,raw],timeout=600)
    instrument = pretty_midi.PrettyMIDI(str(raw)).instruments[0]
    notes = sorted((score_number(n.start,'note.start')+origin,
                    score_number(n.end,'note.end')+origin,n.pitch,n.velocity)
                   for n in instrument.notes)
    sustain = sorted((score_number(c.time,'pedal.time')+origin,c.value)
                     for c in instrument.control_changes if c.number==64)
    return notes, sustain


def join_performances(before, after, boundary, limit, direction):
    # In the overlapping analysis context, find a stable point with the same
    # held keys and pedal on both sides. Carry each held key to its new release.
    def state(performance, t):
        notes, sustain = performance
        held = {p:b for a,b,p,_ in notes if a<t<b}
        pedal = next((v for a,v in reversed(sustain) if a<t),0)
        edges = [e for a,b,_,_ in notes for e in (a,b)] + [a for a,_ in sustain]
        return held, pedal, min((abs(e-t) for e in edges),default=float('inf'))

    for step in range(12, int(abs(limit-boundary)*100)):
        t = boundary + direction*step/100
        left, pedal, gap = state(before,t)
        right, other_pedal, other_gap = state(after,t)
        if left.keys()==right.keys() and pedal==other_pedal and min(gap,other_gap)>.05:
            notes = [(a,right[p] if b>t else b,p,v) for a,b,p,v in before[0] if a<t]
            notes.extend(n for n in after[0] if n[0]>=t)
            controls = [e for e in before[1] if e[0]<t] + [e for e in after[1] if e[0]>=t]
            return notes, controls
    raise ValueError('双轨校对段外未找到键位与踏板一致的接点。')


def piano_part(doc, folder):
    beats = score_beats(doc['beats'])
    left,right = beats[0],beats[-1]
    performance = piano_events(doc, folder)
    if 'reviewed' in doc:
        reviewed = doc['reviewed']
        local = piano_events(reviewed, folder/'reviewed')
        lead = join_performances(performance, local, reviewed['beats'][0], reviewed['context'][0], -1)
        performance = join_performances(lead, performance, reviewed['beats'][-1], reviewed['context'][1], 1)
    return piano_notation_events(performance, left, right)


def piano_notation_events(performance, left, right):
    notes, sustain = performance
    piano = clipped(notes,left,right,.025)
    pedals = []
    active = False
    for at,val in sustain:
        if at >= right:
            break
        if (val>=64) != active:
            active = val>=64
            if at>=left:
                pedals.append(dict(time=at-left,value=val))
    initial = [v for t,v in sustain if t<left]
    if initial and initial[-1]>=64:
        pedals.insert(0,dict(time=0,value=127))
    if active:
        pedals.append(dict(time=right-left,value=0))
    return piano, pedals


def violin_part(doc):
    origin, stop = doc['context']
    left, right = doc['beats'][0], doc['beats'][-1]
    samples,rate = read_audio(doc['tracks']['violin'],origin,stop)
    # Use the same signed 16-bit analysis depth as the keyboard transcription.
    samples = np.floor(samples.clip(-1,32767/32768)*32768)/32768
    violin = clipped(violin_events(samples,rate,origin),left,right,.045)
    return violin, []


def render_aligned_preview(path):
    # Rendering an already-written XML with Verovio is not DuET model inference.
    try:
        return render_musicxml(path)
    except (OSError, ValueError, RuntimeError) as exc:
        from . import duet_notation
        (path.parent/'aligned-renderer-error.txt').write_text(str(exc),encoding='utf-8')
        try:
            return duet_notation.render_preview(path)
        except duet_notation.GENERATION_ERRORS:
            return []


def generate(doc, folder, *, standalone_piano=False):
    if doc.get('schema') == 'candidate-stems-v1':
        from .candidate_score import generate_parts
        return generate_parts(doc, folder, standalone_piano=standalone_piano)
    folder.mkdir()
    beats = score_beats(doc['beats'])
    piano, pedals = piano_part(doc, folder)
    violin, _ = violin_part(doc)
    if not piano or not violin:
        raise ValueError('本段某个声部未识别到音符。')
    previews, issues = {}, {}
    if standalone_piano:
        from .candidate_score import derive_duet_part, check_aligned_attack_parity, analysis_key
        piano_input=derive_duet_part(previews,issues,folder,doc,'Piano',piano,pedals,program=0)
        violin_input=derive_duet_part(previews,issues,folder,doc,'Violin',violin,[],program=40)
        parts=[]
        for name, mapped, program in (('Piano',piano_input,0),('Violin',violin_input,40)):
            if mapped is None:
                continue
            try:
                tree=engrave(name,*mapped,doc,folder)
                check_aligned_attack_parity(tree,mapped[0])
                tree.find('work/work-title').text += ' · DuET 对齐'
            except (ValueError, KeyError, OSError, RuntimeError, ET.ParseError) as exc:
                issues[name]='DuET 对齐制谱失败，未回退旧谱。'
                (folder/analysis_key(name,program)/'aligned-rejected.txt').write_text(str(exc),encoding='utf-8')
            else:
                parts.append((name,tree))
        if len(parts)==2:
            parts.append(('Ensemble',merge_scores(parts[0][1],parts[1][1],doc['title']+' · DuET')))
        else:
            issues['Ensemble']='有分轨未通过 DuET 对齐，未发布旧总谱。'
    else:
        p = engrave('Piano',piano,pedals,doc,folder)
        v = engrave('Violin',violin,[],doc,folder)
        parts = [('Piano',p),('Violin',v),('Ensemble',merge_scores(p,v,doc['title']))]
    for name,tree in parts:
        part_dir = folder/name
        part_dir.mkdir()
        path = part_dir/(name+'.musicxml')
        ET.indent(tree)
        tree.write(path,encoding='utf-8',xml_declaration=True)
        if standalone_piano:
            previews[name] = render_aligned_preview(path)
            midi=path.with_suffix('.mid')
            try:
                run_process([MUSESCORE,'-o',midi,path])
                label_midi(midi,name,len(beats)-1 if 'reviewed' in doc else None,meter_doc=doc)
            except (OSError, ValueError, RuntimeError) as exc:
                (part_dir/'aligned-midi-error.txt').write_text(str(exc),encoding='utf-8')
                midi.unlink(missing_ok=True)
        else:
            previews[name] = render_musicxml(path)
            run_process([MUSESCORE,'-o',path.with_suffix('.mid'),path])
            label_midi(path.with_suffix('.mid'),name,len(beats)-1 if 'reviewed' in doc else None,meter_doc=doc)
    if standalone_piano:
        return previews, issues
    return previews


def export(folder, parent, full=False, parts=PARTS, suffixes=('.musicxml','.mid'), *, label=None):
    label = label or ('双轨全曲导出' if full else '双轨局部导出')
    target = parent/label
    with TemporaryDirectory(dir=parent) as tmp:
        stage = Path(tmp)/'scores'
        stage.mkdir()
        for name in parts:
            for suffix in suffixes:
                shutil.copyfile(folder/name/(name+suffix),stage/(name+suffix))
        revision = 1
        while True:
            try:
                stage.rename(target)
                break
            except FileExistsError:
                revision += 1
                target = parent/f'{label}-{revision}'
    return target
