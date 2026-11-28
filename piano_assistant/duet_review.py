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
from .windows_data import portable
from .workspace_model import snapshot

PARTS = ('Piano', 'Violin', 'Ensemble')


# Score number.
def score_number(value, field):
    """Unbox supported NumPy scalars without parsing strings or narrowing precision."""
    # Handle the case where isinstance(value, (np.integer, np.floating)).
    if isinstance(value, (np.integer, np.floating)):
        # Use item on value to compute value.
        value = value.item()
    if type(value) not in (int, float) or (type(value) is float and not math.isfinite(value)) or value < 0:
        raise ValueError(f'{field}: invalid {value!r} ({type(value).__name__})')
    return value


# Score beats.
def score_beats(values):
    # Collect the selected entries as beats.
    beats = [score_number(t, 'beats') for t in values]
    if len(beats) < 2 or any(b <= a for a, b in zip(beats, beats[1:])):
        raise ValueError('Beat times must increase strictly')
    return beats


# Read binding.
def read_binding(db):
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='qt_duet_review'").fetchone():
        return json.loads(db.execute("SELECT document FROM qt_duet_review").fetchone()[0])


def bind(project, row, profile, *, target=None):
    # Use loads on json to compute doc.
    doc = json.loads(profile.read_text('utf8'))
    # Handle the case where doc.get('schema') == 'candidate-stems-v1'.
    if doc.get('schema') == 'candidate-stems-v1':
        from .candidate_score import bind_tracks
        # Use bind tracks to compute doc.
        doc = bind_tracks(doc, row, profile.parent)
        # Evaluate the condition for target.
        target = target or project.with_name(project.stem + '-分轨.piano')
    else:
        # Use bind legacy to compute doc.
        doc = bind_legacy(doc, row, profile)
        target = target or project.with_name(project.stem + '-双轨.piano')
    # Keep temporary directory scoped to this block.
    with TemporaryDirectory(dir=target.parent) as tmp:
        # Divide to calculate stage.
        stage = Path(tmp)/'linked.piano'
        # Snapshot.
        snapshot(project, stage)
        # Keep connect on sqlite3 scoped to this block.
        with sqlite3.connect(stage) as db:
            # Execute on db.
            db.execute("CREATE TABLE IF NOT EXISTS qt_duet_review (document TEXT NOT NULL)")
            # Execute on db.
            db.execute("DELETE FROM qt_duet_review")
            # Execute on db.
            db.execute("INSERT INTO qt_duet_review VALUES (?)", (json.dumps(doc),))
        # Close on db.
        db.close()
        # Publish new file.
        publish_new_file(stage, target)
    return target


def bind_legacy(doc, row, profile):
    # Use resolve to compute source.
    source = (profile.parent / doc['source']).resolve()
    # Use loads on json to compute manifest.
    manifest = json.loads(source.read_text('utf8'))
    if not (doc['candidate'] == row['id'] and doc['song'] == row.get('songId') == manifest['song_id']):
        raise ValueError('双轨来源与所选候选不一致。')
    # Check file.
    check_file(row['path'], row['id'], 'Cover')
    # Index the selected entries as entries.
    entries = {r['file']: r for r in manifest['tracks']}
    doc['tracks'] = {}
    # Process role from ('piano', 'violin').
    for role in ('piano', 'violin'):
        name = doc[role]
        entry = entries[name]
        # Divide to calculate path.
        path = source.parent / name
        # Use check file to compute digest.
        digest = check_file(path, entry['sha256'], name)
        # Snapshot doc['tracks'][role] as a dict.
        doc['tracks'][role] = dict(path=str(path), sha256=digest)
    if doc['tracks']['piano']['sha256'] == doc['tracks']['violin']['sha256']:
        raise ValueError('两件乐器指向了同一轨。')
    # Collect the selected entries as checks.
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
    # Exit early when doc.get('schema') == 'candidate-stems-v1'.
    if doc.get('schema') == 'candidate-stems-v1':
        return doc  # This binding stores the full candidate clock in the project.
    path = project.with_suffix('.full-grid.json')
    # Reject this input when not path.is_file().
    if not path.is_file():
        raise ValueError('未找到本工程的全曲拍点文件：' + str(path))
    # Use loads on json to compute grid.
    grid = json.loads(path.read_text('utf8'))
    # Index the selected entries as hashes.
    hashes = {role: track['sha256'] for role, track in doc['tracks'].items()}
    if grid['candidate'] != doc['candidate'] or grid['tracks'] != hashes:
        raise ValueError('全曲拍点与工程双轨不一致。')
    # Use score beats to compute beats.
    beats = score_beats(grid['beats'])
    # Use score beats to compute local.
    local = score_beats(doc['beats'])
    meter = doc['meter']
    if (beats[0] != 0 or (len(beats)-1) % meter or local[0] not in beats
            or beats.index(local[0]) % meter
            or beats[beats.index(local[0]):beats.index(local[0])+len(local)] != local):
        raise ValueError('全曲拍点与已关联的局部小节不一致。')
    # Process role, track from doc['tracks'].items().
    for role, track in doc['tracks'].items():
        # Check file.
        check_file(track['path'], hashes[role], role)
        # Prepare info for this step.
        info = sf.info(track['path'])
        # Reject this input when round(beats[-1] * info.samplerate) != info.frames.
        if round(beats[-1]*info.samplerate) != info.frames:
            raise ValueError('全曲终点与分轨采样长度不符。')
    return dict(doc, beats=beats, context=[0, beats[-1]], reviewed=doc)


# Read audio.
def read_audio(track, left, right):
    # Keep sound file on sf scoped to this block.
    with sf.SoundFile(track['path']) as f:
        # Seek on f.
        f.seek(round(left*f.samplerate))
        return f.read(round(right*f.samplerate)-f.tell(), always_2d=True), f.samplerate


# Prepare audio.
def prepare_audio(doc, folder):
    # Mkdir on folder.
    folder.mkdir()
    left, right = doc['beats'][0], doc['beats'][-1]
    signals = []
    # Process role from ('piano', 'violin').
    for role in ('piano','violin'):
        track = doc['tracks'][role]
        # Check file.
        check_file(track['path'],track['sha256'],role)
        # Use read audio to compute samples, rate.
        samples, rate = read_audio(track,left,right)
        # Reject this input when np.max(abs(samples)) < 1e-05.
        if np.max(abs(samples)) < 1e-5:
            raise ValueError('试听段内分轨静音。')
        # Collect samples in signals.
        signals.append(samples)
    # Combine the values for mix.
    mix = signals[0]+signals[1]
    # Divide to calculate gain.
    gain = 1/max(1, np.max(abs(mix)), *(np.max(abs(s)) for s in signals))
    # Process name, samples from zip(PARTS, [*signals, mix]).
    for name, samples in zip(PARTS, [*signals, mix]):
        # Write on sf.
        sf.write(folder/(name+'.wav'),samples*gain,rate,subtype='PCM_16')


def violin_events(samples, rate, origin):
    import librosa
    from scipy import ndimage, signal
    # Use mean on samples to compute mono.
    mono = samples.mean(axis=1)
    # Use gcd on math to compute div.
    div = math.gcd(rate,16000)
    # Use resample poly on signal to compute x.
    x = signal.resample_poly(mono,16000//div,rate//div)
    # Use pyin on librosa to compute f, , .
    f, _, _ = librosa.pyin(x,fmin=180,fmax=1600,sr=16000,frame_length=1024,hop_length=160)
    # Use minimum on np to compute frames.
    frames = np.minimum(np.rint(np.arange(len(f))*rate/100).astype(int),len(mono)-1)
    # Use sqrt on np to compute rms.
    rms = np.sqrt(ndimage.uniform_filter1d(mono**2,round(rate*.03))[frames].clip(1e-12))
    states = np.r_[0,np.arange(54,97)]
    # Combine the values for pitch.
    pitch = 69+12*np.log2(f/440)
    # Scale the value for cost.
    cost = .6*np.minimum((np.nan_to_num(pitch[:,None],nan=55)-states)**2,16)
    # Combine the flags or values for silent.
    silent = ~np.isfinite(f) | (rms < .004)
    cost[silent,:] = 2.1
    # Use where on np to compute cost[:, 0].
    cost[:,0] = np.where(silent,0,2.3)
    # Scale the value for transition.
    transition = 6*(states[:,None]!=states[None,:])
    back = []
    value = cost[0]
    # Process frame from cost[1:].
    for frame in cost[1:]:
        # Combine the values for matrix.
        matrix = value[:,None]+transition
        # Use argmin on matrix to compute indices.
        indices = matrix.argmin(axis=0)
        # Combine the values for value.
        value = frame+matrix[indices,np.arange(len(states))]
        # Collect indices in back.
        back.append(indices)
    # Use argmin on value to compute index.
    index = value.argmin()
    path = [states[index]]
    # Process indices from reversed(back).
    for indices in reversed(back):
        index = indices[index]
        # Collect states[index] in path.
        path.append(states[index])
    # Use array on np to compute path.
    path = np.array(path[::-1])
    cuts = np.r_[0,np.flatnonzero(np.diff(path))+1,len(path)]
    # Process a, b from zip(cuts, cuts[1:]).
    for a,b in zip(cuts,cuts[1:]):
        # Handle the case where path[a] and b - a >= 7.
        if path[a] and b-a>=7:
            # Use std to compute level.
            level = mono[round(a*rate/100):round(b*rate/100)].std()
            yield origin+a/100, origin+b/100, path[a], np.clip(76+12*np.log2(max(.01,level)/.08),52,100)


def clipped(events, left, right, release_margin):
    result = []
    # Process start, end, pitch, velocity from events.
    for start,end,pitch,velocity in events:
        # Use score number to compute start.
        start = score_number(start, 'note.start')
        # Use score number to compute end.
        end = score_number(end, 'note.end')
        # Reject this input when end <= start.
        if end <= start:
            raise ValueError('Note end must follow its start')
        # Handle the case where end > left + release_margin and start < right - 0.035.
        if end > left+release_margin and start < right-.035:
            # Collect this entry in result.
            result.append(dict(id=str(len(result)),pitch=int(pitch),velocity=int(velocity),
                               start=max(0,start-left),end=min(end,right)-left))
    return result


def notation_tail(clock):
    """Put the final partial beat on the engraver's 1/64-quarter grid.

    Only the display grid changes. The final tempo maps this notated length
    onto the same exact source-audio interval, without moving earlier beats.
    """
    # Exit early when no clock.
    if not clock:
        return 1.
    return max(1,min(64,round(clock["tail"]*64)))/64


def engrave(name, notes, pedals, doc, folder, *, spec=None):
    # Use score beats to compute beats.
    beats = score_beats(doc['beats'])
    # Subtract to find duration.
    duration = beats[-1] - beats[0]
    # Collect the selected entries as notes.
    notes = [dict(n, start=score_number(n['start'], 'note.start'),
                  end=score_number(n['end'], 'note.end')) for n in notes]
    # Collect the selected entries as pedals.
    pedals = [dict(e, time=score_number(e['time'], 'pedal.time')) for e in pedals]
    # Reject this input when any((not n['start'] < n['end'] <= duration for n in notes)).
    if any(not n['start'] < n['end'] <= duration for n in notes):
        raise ValueError('Invalid excerpt note interval')
    # Reject this input when any((e['time'] > duration for e in pedals)).
    if any(e['time'] > duration for e in pedals):
        raise ValueError('Pedal outside excerpt')
    # Choose single staff based on spec.
    single_staff = spec['program'] != 0 if spec else name == 'Violin'
    groups = []
    # Process note from notes.
    for note in notes:
        # Handle the case where not groups or note['start'] - groups[-1][0]['start'] > 0.055.
        if not groups or note['start']-groups[-1][0]['start']>.055:
            # Collect this entry in groups.
            groups.append([])
        # Collect note in groups[-1].
        groups[-1].append(note)
    # Start an empty mapping for hands.
    hands = {}
    # Process group from groups.
    for group in groups:
        # Process hand, chord from split_hands(sorted(group, key=lambda n: n['pitch'])).
        for hand, chord in split_hands(sorted(group,key=lambda n:n['pitch'])):
            # Process n from chord.
            for n in chord:
                # Choose hands[n['id']] based on 'duet_staff' in n.
                hands[n['id']] = ({1:'right',2:'left'}[n['duet_staff']] if 'duet_staff' in n else
                                  'right' if single_staff or n['pitch']>=61 else hand)
    reviewed_clock=doc.get('clock') or {}
    # Use notation tail to compute tail.
    tail=notation_tail(reviewed_clock)
    from . import meter_choices
    # Prepare denominator for this step.
    denominator=meter_choices.denominator_for(doc['meter'],reviewed_clock,legacy_review=bool(reviewed_clock))
    # Use definition on meter choices to compute grouping.
    grouping=meter_choices.definition(doc['meter'],denominator,reviewed_clock.get('grouping'))
    compound=denominator==8 and all(x==3 for x in grouping)
    # Snapshot grid as a dict.
    grid = dict(version='1',status='candidate',origin_seconds=0,pickup_quarters=reviewed_clock.get('pickup',0)*4/denominator,
                meter_map=[dict(bar=1,numerator=doc['meter'],denominator=denominator)],
                tempo_map=[dict(beat=i,bpm=score_number(60*(tail if i==len(beats)-2 else 1)/(b-a), 'bpm'))
                           for i,(a,b) in enumerate(zip(beats,beats[1:]))])
    # Snapshot meta as a dict.
    meta = dict(label=doc['title'],grid=grid,grid_source='双轨校对拍点',excerpt_quarters=len(beats)-2+tail if reviewed_clock else len(beats)-1,
                treble_only=single_staff,compound_pulse=compound,simplify_note_spelling=True,
                meter_groups=grouping if 'denominator' in reviewed_clock else None)
    # Snapshot piece as a dict.
    piece = dict(piece_id=name,version_id='excerpt',keyboard_draft=meta,notes=notes,pedals=pedals,
                 annotations=dict(notes=[dict(note_id=k,hand=dict(value=h)) for k,h in hands.items()]))
    # Divide to calculate path.
    path = folder/(name+'.musicxml')
    # Notation.
    notation(piece,path)
    # Use parse on et to compute tree.
    tree = ET.parse(path)
    part, header = tree.find('part'),tree.find('part-list/score-part')
    # Choose pid based on spec.
    pid = spec['key'] if spec else ('P2' if single_staff else 'P1')
    # Choose label based on spec.
    label = spec['label'] if spec else name
    # Set on part.
    part.set('id',pid)
    # Set on header.
    header.set('id',pid)
    header.find('part-name').text = label
    # Use sub element on et to compute inst.
    inst = ET.SubElement(header,'score-instrument',id=pid+'-I1')
    ET.SubElement(inst,'instrument-name').text = label
    # Use sub element on et to compute midi.
    midi = ET.SubElement(header,'midi-instrument',id=pid+'-I1')
    # Choose text based on spec.
    ET.SubElement(midi,'midi-channel').text = str(spec['channel']) if spec else ('2' if single_staff else '1')
    # Choose text based on spec.
    ET.SubElement(midi,'midi-program').text = str(spec['program'] + 1) if spec else ('41' if single_staff else '1')
    # Look up 'measure/attributes' on part for attr.
    attr = part.find('measure/attributes')
    # Use element on et to compute key.
    key = ET.Element('key')
    # Normalize text to text.
    ET.SubElement(key,'fifths').text = str(doc.get('fifths',0))
    # Insert on attr.
    attr.insert(1,key)
    # Handle the case where single_staff.
    if single_staff:
        # Remove on attr.
        attr.remove(attr.find("clef[@number='2']"))
        attr.find('staves').text = '1'
    # Combine the values for text.
    tree.find('work/work-title').text = doc['title']+' · '+label
    return tree


def label_midi(path, name, end_quarters=None, labels=None, *, meter_doc=None):
    """Move the shared clock to track zero and label MuseScore's staff tracks."""
    import mido
    # Prepare midi for this step.
    midi = mido.MidiFile(path)
    # Start an empty mapping for clock.
    clock = {}
    # Start an empty list for music.
    music = []
    # Process track from midi.tracks.
    for track in midi.tracks:
        # Use midi track on mido to compute cleaned.
        cleaned = mido.MidiTrack()
        tick = last = 0
        # Process event from track.
        for event in track:
            tick += event.time
            # Handle the case where event.type in ('set_tempo', 'time_signature', 'key_signature').
            if event.type in ('set_tempo','time_signature','key_signature'):
                clock[tick,event.type] = event
            elif event.type not in ('end_of_track','track_name'):
                # Collect event.copy(time=tick - last) in cleaned.
                cleaned.append(event.copy(time=tick-last))
                last = tick
        # Handle the case where cleaned.
        if cleaned:
            # Collect cleaned in music.
            music.append(cleaned)
    # Use midi track on mido to compute conductor.
    conductor = mido.MidiTrack()
    # Handle the case where meter_doc and (meter_doc.get('clock') or {}).get('denominator').
    if meter_doc and (meter_doc.get('clock') or {}).get('denominator'):
        from . import meter_choices
        notated=meter_doc['meter']
        timing=meter_doc['clock']
        # Read denominator from timing['denominator'].
        denominator=timing['denominator']
        # Use definition on meter choices to compute groups.
        groups=meter_choices.definition(notated,denominator,timing.get('grouping'))
        # SMF supports only a constant click period. Asymmetric meters use
        # the denominator pulse plus a non-sounding grouping marker.
        clicks=round(24*meter_choices.tap_scale(denominator,groups,meter_choices.default_tap(denominator,groups)))
        # Use meta message on mido to compute clock[0, 'time_signature'].
        clock[0,'time_signature']=mido.MetaMessage('time_signature',numerator=notated,denominator=denominator,clocks_per_click=clicks)
        # Handle the case where denominator == 8 and len(set(groups)) > 1.
        if denominator==8 and len(set(groups))>1:
            # Use meta message on mido to compute clock[0, '~meter_grouping'].
            clock[0,'~meter_grouping']=mido.MetaMessage('marker',text='Beat grouping: '+'+'.join(map(str,groups))+' (eighth notes)')
    previous = 0
    # Process tick, , event from sorted(clock.items()).
    for (tick,_),event in sorted(clock.items()):
        # Collect this entry in conductor.
        conductor.append(event.copy(time=tick-previous))
        previous = tick
    # Use the available end quarters.
    if end_quarters is not None:
        # Round the computed end tick.
        end_tick = round(end_quarters*midi.ticks_per_beat)
        # Collect this entry in conductor.
        conductor.append(mido.MetaMessage('end_of_track', time=end_tick-previous))
    labels = labels or {'Ensemble':['Violin','Piano RH','Piano LH'],
              'Piano':['Piano RH','Piano LH'], 'Violin':['Violin']}[name]
    # Reject this input when len(music) != len(labels).
    if len(music) != len(labels):
        raise ValueError('MIDI 声部数与谱表不一致。')
    # Process label, track from zip(labels, music).
    for label, track in zip(labels,music):
        # Insert on track.
        track.insert(0,mido.MetaMessage('track_name',name=label))
    midi.tracks = [conductor,*music]
    # Save on midi.
    midi.save(path)


# Merge scores.
def merge_scores(p, v, title):
    # Use deepcopy to compute ensemble.
    ensemble = deepcopy(v)
    # Combine the values for text.
    ensemble.find('work/work-title').text = title+' · 合奏'
    # Use deepcopy to compute header.
    header = deepcopy(p.find('part-list/score-part'))
    # Use deepcopy to compute keyboard.
    keyboard = deepcopy(p.find('part'))
    # Deduplicate entries for used.
    used = {node.get('id') for node in ensemble.iter() if 'id' in node.attrib}
    # Combine the flags or values for reserved.
    reserved = used | {node.get('id') for node in p.iter() if 'id' in node.attrib}
    renamed = {}
    # Process note from keyboard.findall('.//note[@id]').
    for note in keyboard.findall('.//note[@id]'):
        # Look up 'id' on note for old.
        old = note.get('id')
        # Handle the case where old in used.
        if old in used:
            base = f"{keyboard.get('id')}-{old}"
            new = base
            suffix = 2
            # Keep processing while new in reserved.
            while new in reserved:
                new = f'{base}-{suffix}'
                suffix += 1
            # Collect new in reserved.
            reserved.add(new)
            # Set on note.
            note.set('id', new)
            renamed[old] = new

    # A local XLink resolves within its source score before the parts are merged.
    href = '{http://www.w3.org/1999/xlink}href'
    # Process subtree from (header, keyboard).
    for subtree in (header, keyboard):
        # Process node from subtree.iter().
        for node in subtree.iter():
            # Look up href on node for target.
            target = node.get(href, '')
            # Handle the case where target.startswith('#') and target[1:] in renamed.
            if target.startswith('#') and target[1:] in renamed:
                # Set on node.
                node.set(href, '#' + renamed[target[1:]])
    # Collect header in ensemble.find('part-list').
    ensemble.find('part-list').append(header)
    # Collect keyboard in ensemble.getroot().
    ensemble.getroot().append(keyboard)
    # Process bar from keyboard.findall('measure').
    for bar in keyboard.findall('measure'):
        # Process direction from bar.findall('direction').
        for direction in bar.findall('direction'):
            # Handle the case where direction.find('sound[@tempo]') is not None.
            if direction.find('sound[@tempo]') is not None:
                # Remove on bar.
                bar.remove(direction)
    return ensemble


def piano_events(doc, folder):
    import pretty_midi
    # Mkdir on folder.
    folder.mkdir(exist_ok=True)
    origin, stop = doc['context']
    # Use read audio to compute samples, rate.
    samples, rate = read_audio(doc['tracks']['piano'], origin, stop)
    # Divide to calculate piano wav.
    piano_wav = folder/'analysis.wav'
    # Write on sf.
    sf.write(piano_wav,samples,rate,subtype='PCM_16')
    raw = folder/'transcription.mid'
    if portable():
        from .backends import get_backend
        from .backends.base import TranscriptionRequest
        from .midi_io import export_midi
        piece = get_backend('transkun').transcribe(TranscriptionRequest(piano_wav, folder))
        export_midi(piece, raw)
    else:
        python = Path(__file__).resolve().parents[1]/'.venv-transkun/Scripts/python.exe'
        run_process([python,'-m','transkun.transcribe',piano_wav,raw],timeout=600)
    instrument = pretty_midi.PrettyMIDI(str(raw)).instruments[0]
    # Order the entries for notes.
    notes = sorted((score_number(n.start,'note.start')+origin,
                    score_number(n.end,'note.end')+origin,n.pitch,n.velocity)
                   for n in instrument.notes)
    # Order the entries for sustain.
    sustain = sorted((score_number(c.time,'pedal.time')+origin,c.value)
                     for c in instrument.control_changes if c.number==64)
    return notes, sustain


# Join performances.
def join_performances(before, after, boundary, limit, direction):
    # In the overlapping analysis context, find a stable point with the same
    # held keys and pedal on both sides. Carry each held key to its new release.
    def state(performance, t):
        notes, sustain = performance
        # Index the selected entries as held.
        held = {p:b for a,b,p,_ in notes if a<t<b}
        # Use next to compute pedal.
        pedal = next((v for a,v in reversed(sustain) if a<t),0)
        # Combine the values for edges.
        edges = [e for a,b,_,_ in notes for e in (a,b)] + [a for a,_ in sustain]
        return held, pedal, min((abs(e-t) for e in edges),default=float('inf'))

    # Process step from range(12, int(abs(limit - boundary) * 100)).
    for step in range(12, int(abs(limit-boundary)*100)):
        # Combine the values for t.
        t = boundary + direction*step/100
        # Use state to compute left, pedal, gap.
        left, pedal, gap = state(before,t)
        # Use state to compute right, other pedal, other gap.
        right, other_pedal, other_gap = state(after,t)
        if left.keys()==right.keys() and pedal==other_pedal and min(gap,other_gap)>.05:
            # Collect the selected entries as notes.
            notes = [(a,right[p] if b>t else b,p,v) for a,b,p,v in before[0] if a<t]
            # Merge these entries into notes.
            notes.extend(n for n in after[0] if n[0]>=t)
            # Combine the values for controls.
            controls = [e for e in before[1] if e[0]<t] + [e for e in after[1] if e[0]>=t]
            return notes, controls
    raise ValueError('双轨校对段外未找到键位与踏板一致的接点。')


def piano_part(doc, folder):
    # Use score beats to compute beats.
    beats = score_beats(doc['beats'])
    left,right = beats[0],beats[-1]
    # Use piano events to compute performance.
    performance = piano_events(doc, folder)
    # Handle the case where 'reviewed' in doc.
    if 'reviewed' in doc:
        reviewed = doc['reviewed']
        # Use piano events to compute local.
        local = piano_events(reviewed, folder/'reviewed')
        # Use join performances to compute lead.
        lead = join_performances(performance, local, reviewed['beats'][0], reviewed['context'][0], -1)
        # Use join performances to compute performance.
        performance = join_performances(lead, performance, reviewed['beats'][-1], reviewed['context'][1], 1)
    return piano_notation_events(performance, left, right)


def piano_notation_events(performance, left, right):
    notes, sustain = performance
    # Use clipped to compute piano.
    piano = clipped(notes,left,right,.025)
    pedals = []
    active = False
    # Process at, val from sustain.
    for at,val in sustain:
        # Handle the case where at >= right.
        if at >= right:
            break
        # Handle the case where (val >= 64) != active.
        if (val>=64) != active:
            # Evaluate the condition for active.
            active = val>=64
            # Handle the case where at >= left.
            if at>=left:
                # Collect this entry in pedals.
                pedals.append(dict(time=at-left,value=val))
    # Collect the selected entries as initial.
    initial = [v for t,v in sustain if t<left]
    # Handle the case where initial and initial[-1] >= 64.
    if initial and initial[-1]>=64:
        # Insert on pedals.
        pedals.insert(0,dict(time=0,value=127))
    # Handle the case where active.
    if active:
        # Collect this entry in pedals.
        pedals.append(dict(time=right-left,value=0))
    return piano, pedals


def violin_part(doc):
    origin, stop = doc['context']
    left, right = doc['beats'][0], doc['beats'][-1]
    # Use read audio to compute samples, rate.
    samples,rate = read_audio(doc['tracks']['violin'],origin,stop)
    # Use the same signed 16-bit analysis depth as the keyboard transcription.
    samples = np.floor(samples.clip(-1,32767/32768)*32768)/32768
    # Use clipped to compute violin.
    violin = clipped(violin_events(samples,rate,origin),left,right,.045)
    return violin, []


# Render aligned preview.
def render_aligned_preview(path):
    # Rendering an already-written XML with Verovio is not DuET model inference.
    try:
        return render_musicxml(path)
    except (OSError, ValueError, RuntimeError) as exc:
        from . import duet_notation
        # Write text.
        (path.parent/'aligned-renderer-error.txt').write_text(str(exc),encoding='utf-8')
        try:
            return duet_notation.render_preview(path)
        except duet_notation.GENERATION_ERRORS:
            return []


# Generate.
def generate(doc, folder, *, standalone_piano=False):
    # Handle the case where doc.get('schema') == 'candidate-stems-v1'.
    if doc.get('schema') == 'candidate-stems-v1':
        from .candidate_score import generate_parts
        return generate_parts(doc, folder, standalone_piano=standalone_piano)
    # Mkdir on folder.
    folder.mkdir()
    # Use score beats to compute beats.
    beats = score_beats(doc['beats'])
    # Use piano part to compute piano, pedals.
    piano, pedals = piano_part(doc, folder)
    # Use violin part to compute violin, .
    violin, _ = violin_part(doc)
    # Reject this input when not piano or not violin.
    if not piano or not violin:
        raise ValueError('本段某个声部未识别到音符。')
    previews, issues = {}, {}
    # Handle the case where standalone_piano.
    if standalone_piano:
        from .candidate_score import derive_duet_part, check_aligned_attack_parity, analysis_key
        # Use derive duet part to compute piano input.
        piano_input=derive_duet_part(previews,issues,folder,doc,'Piano',piano,pedals,program=0)
        # Use derive duet part to compute violin input.
        violin_input=derive_duet_part(previews,issues,folder,doc,'Violin',violin,[],program=40)
        parts=[]
        # Process each name, mapped, program.
        for name, mapped, program in (('Piano',piano_input,0),('Violin',violin_input,40)):
            # Handle a missing mapped.
            if mapped is None:
                continue
            try:
                # Use engrave to compute tree.
                tree=engrave(name,*mapped,doc,folder)
                # Check aligned attack parity.
                check_aligned_attack_parity(tree,mapped[0])
                tree.find('work/work-title').text += ' · DuET 对齐'
            except (ValueError, KeyError, OSError, RuntimeError, ET.ParseError) as exc:
                issues[name]='DuET 对齐制谱失败，未回退旧谱。'
                # Write text.
                (folder/analysis_key(name,program)/'aligned-rejected.txt').write_text(str(exc),encoding='utf-8')
            else:
                # Collect name, tree in parts.
                parts.append((name,tree))
        # Handle the case where len(parts) == 2.
        if len(parts)==2:
            # Collect 'Ensemble',  in parts.
            parts.append(('Ensemble',merge_scores(parts[0][1],parts[1][1],doc['title']+' · DuET')))
        else:
            issues['Ensemble']='有分轨未通过 DuET 对齐，未发布旧总谱。'
    else:
        # Use engrave to compute p.
        p = engrave('Piano',piano,pedals,doc,folder)
        # Use engrave to compute v.
        v = engrave('Violin',violin,[],doc,folder)
        # Assemble the list for parts.
        parts = [('Piano',p),('Violin',v),('Ensemble',merge_scores(p,v,doc['title']))]
    # Process name, tree from parts.
    for name,tree in parts:
        # Divide to calculate part dir.
        part_dir = folder/name
        # Mkdir on part dir.
        part_dir.mkdir()
        # Divide to calculate path.
        path = part_dir/(name+'.musicxml')
        # Indent on et.
        ET.indent(tree)
        # Write on tree.
        tree.write(path,encoding='utf-8',xml_declaration=True)
        # Handle the case where standalone_piano.
        if standalone_piano:
            # Use render aligned preview to compute previews[name].
            previews[name] = render_aligned_preview(path)
            if portable():
                continue
            # Use with suffix on path to compute midi.
            midi=path.with_suffix('.mid')
            try:
                # Run process.
                run_process([MUSESCORE,'-o',midi,path])
                # Label midi.
                label_midi(midi,name,len(beats)-1 if 'reviewed' in doc else None,meter_doc=doc)
            except (OSError, ValueError, RuntimeError) as exc:
                # Write text.
                (part_dir/'aligned-midi-error.txt').write_text(str(exc),encoding='utf-8')
                # Unlink on midi.
                midi.unlink(missing_ok=True)
        else:
            # Use render musicxml to compute previews[name].
            previews[name] = render_musicxml(path)
            if portable():
                continue
            # Run process.
            run_process([MUSESCORE,'-o',path.with_suffix('.mid'),path])
            # Label midi.
            label_midi(path.with_suffix('.mid'),name,len(beats)-1 if 'reviewed' in doc else None,meter_doc=doc)
    # Exit early when standalone_piano.
    if standalone_piano:
        return previews, issues
    return previews


# Export.
def export(folder, parent, full=False, parts=PARTS, suffixes=('.musicxml','.mid'), *, label=None):
    label = label or ('双轨全曲导出' if full else '双轨局部导出')
    # Divide to calculate target.
    target = parent/label
    # Keep temporary directory scoped to this block.
    with TemporaryDirectory(dir=parent) as tmp:
        # Divide to calculate stage.
        stage = Path(tmp)/'scores'
        # Mkdir on stage.
        stage.mkdir()
        # Process name from parts.
        for name in parts:
            # Process suffix from suffixes.
            for suffix in suffixes:
                # Copyfile on shutil.
                shutil.copyfile(folder/name/(name+suffix),stage/(name+suffix))
        revision = 1
        # Keep processing while True.
        while True:
            try:
                # Rename on stage.
                stage.rename(target)
                break
            except FileExistsError:
                revision += 1
                # Divide to calculate target.
                target = parent/f'{label}-{revision}'
    return target
