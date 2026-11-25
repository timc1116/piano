"""Build an editable piano reduction from a locally paired keyboard stem."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import soundfile as sf

from . import project_store
from .annotations import empty_annotation
from .midi_io import export_midi, import_midi
from .model import new_piece, read_json, sha256, write_json
from .playback import decode_recording
from .time_grid import TimeGrid


def linked_sources(project, mixes):
    """Local registrations follow the decoded candidate fingerprint, never its row number."""
    manifest = project.parent / 'candidate-keyboards.json'
    if not mixes or not manifest.is_file():
        return
    entries = read_json(manifest)
    for row in mixes:
        entry = entries.get(row['id'])
        if not entry:
            continue
        entry = dict(entry)
        for key in ('audio', 'midi'):
            if entry.get(key):
                entry[key] = str((manifest.parent / entry[key]).resolve())
        row['keyboard'] = entry


def check_file(path, expected, label):
    if not path or not Path(path).is_file():
        raise ValueError('缺少' + label + '，请选择此候选对应的本地文件。')
    digest = sha256(path)
    if expected and digest != expected:
        raise ValueError(label + '与登记的文件不符，请检查分轨来源。')
    return digest


def check_audio(cover, stem, duration):
    with sf.SoundFile(str(stem)) as keys, sf.SoundFile(str(cover)) as mix:
        if abs(len(keys)/keys.samplerate-duration) > .15:
            raise ValueError('键盘分轨与 Cover 全长不符，请选择从同一起点开始的全长分轨。')
        same = (keys.samplerate,keys.channels,len(keys)) == (mix.samplerate,mix.channels,len(mix))
        audible = False
        for block in keys.blocks(blocksize=65536, dtype='float32', always_2d=True):
            audible = audible or np.any(np.abs(block) > 1e-5)
            if same:
                same = np.array_equal(block,mix.read(len(block),dtype='float32',always_2d=True))
            if audible and not same:
                return
        if not audible:
            raise ValueError('键盘分轨为静音，无法制谱。')
        raise ValueError('所选文件是 Cover 本身，请提供独立键盘分轨。')


def split_hands(group):
    pitches = [n['pitch'] for n in group]

    def cost(cut):
        left, right = pitches[:cut], pitches[cut:]
        excess = sum(max(0, p[-1] - p[0] - 12) + 12 * max(0, len(p)-5)
                     for p in (left, right) if p)
        return 100 * excess + sum(max(0, p-62) for p in left) + sum(max(0, 62-p) for p in right)

    cut = min(range(len(group)+1), key=cost)
    return [('left', group[:cut]), ('right', group[cut:])]


def draft_grid(imported):
    """Preserve MIDI tempo and meter when supplied; label engraving assumptions."""
    tempi = []
    beat = seconds = 0.
    bpm = 120.
    for change in imported.get('tempo', {}).get('source_map', []):
        beat += (change['time']-seconds)*bpm/60
        seconds, bpm = change['time'], change['bpm']
        # The score writer uses binary subdivisions, including for tempo marks.
        point = dict(beat=round(beat*16)/16, bpm=bpm)
        if tempi and tempi[-1]['beat'] == point['beat']:
            tempi[-1] = point
        else:
            tempi.append(point)
    signatures = imported.get('meter', {}).get('value') or []
    initial = signatures[0] if signatures and signatures[0]['time']==0 else {}
    meters = [dict(bar=1, numerator=initial.get('numerator',4), denominator=initial.get('denominator',4))]
    grid = dict(version='1', status='candidate', origin_seconds=0, pickup_quarters=0,
                tempo_map=tempi or [dict(beat=0,bpm=120)], meter_map=meters)
    for change in signatures:
        if change['time'] == 0:
            continue
        clock = TimeGrid(grid, allow_candidate=True)
        bar = clock.beat_to_position(clock.seconds_to_beat(change['time']))['bar']
        if bar > meters[-1]['bar']:
            meters.append(dict(bar=bar,numerator=change['numerator'],denominator=change['denominator']))
    meter_label = '沿用 MIDI 拍号' if initial else '暂按 4/4'
    tempo_label = 'MIDI 编码速度' if tempi else '每分钟 120 拍'
    return grid, f'{meter_label}、{tempo_label}排版，拍点待核对'


def arrange(piece, clock):
    """Group attacks, spread wide chords and release keys before an unreachable move."""
    notes = sorted(piece['notes'], key=lambda n: n['start'])
    groups = []
    for note in notes:
        if (not groups or note['start']-groups[-1][0]['start'] > .045
                or any(n['pitch'] == note['pitch'] for n in groups[-1])):
            groups.append([])
        groups[-1].append(note)
    hands, roles = {}, {}
    for group in groups:
        for hand, chord in split_hands(sorted(group, key=lambda n: n['pitch'])):
            if not chord:
                continue
            anchor = chord[0]['pitch']
            step = 0
            for i, note in enumerate(chord):
                if note['pitch']-anchor > 12 or (i > 0 and i % 5 == 0):
                    anchor = note['pitch']
                    step += 1
                if step:
                    beat = clock.seconds_to_beat(group[0]['start']) + step/4
                    note['start'] = clock.beat_to_seconds(beat)
                    note['end'] = max(note['end'], note['start']+.025)
                hands[note['id']] = hand
                roles[note['id']] = ('bass' if hand == 'left' and i == 0 else
                                     'melody' if hand == 'right' and i == len(chord)-1 else 'inner')
    active = {'left': [], 'right': []}
    previous_pitch = {}
    for n in sorted(notes, key=lambda n: n['start']):
        hand = hands[n['id']]
        start = n['start']
        prior = previous_pitch.get(n['pitch'])
        if prior and prior['end'] > start:
            prior['end'] = start
        previous_pitch[n['pitch']] = n
        held = [a for a in active[hand] if a['end'] > start]
        for a in held:
            if abs(a['pitch'] - n['pitch']) > 12:
                a['end'] = start
        held = [a for a in held if a['end'] > start]
        if len(held) >= 5:
            held.pop(0)['end'] = start
        active[hand] = held + [n]
        n['end'] = min(n['end'], piece['duration_seconds'])
        n.update(program=0, track=0)
    if any(n['end'] <= n['start'] for n in notes):
        raise ValueError('错开击键后有音符无法容纳，请核对键盘 MIDI 的重奏或曲终。')
    piece['notes'] = sorted(notes, key=lambda n: (n['start'], n['pitch']))
    entries = []
    for n in piece['notes']:
        entry = empty_annotation(n['id'])
        entry['hand'] = dict(value=hands[n['id']], status='candidate')
        entry['role'] = dict(value=roles[n['id']], status='candidate')
        entries.append(entry)
    piece['annotations'] = dict(version='1', notes=entries)


def generate(row, sources, target):
    target = Path(target)
    if target.suffix.lower() != '.piano' or target.exists():
        raise ValueError('请选择尚不存在的 .piano 草稿文件')
    cover = Path(row['path'])
    check_file(cover, row['id'], '候选 Cover')
    stem = sources.get('audio')
    stem_hash = check_file(stem, sources.get('audio_sha256'), '独立键盘分轨音频')
    midi = sources.get('midi')
    midi_hash = check_file(midi, sources.get('midi_sha256'), '键盘 MIDI') if midi else None
    with TemporaryDirectory() as temp:
        folder = Path(temp)
        wav = folder / 'Keyboard.wav'
        decode_recording(stem, wav)
        duration = row['duration']
        check_audio(cover,wav,duration)
        if midi:
            imported = import_midi(midi)
            if any(n['program'] > 7 or n['track'] != 0 for n in imported['notes']):
                raise ValueError('请选择只含键盘声部的单轨 MIDI。')
        else:
            from .backends.basic_pitch import BasicPitchBackend
            from .backends.base import TranscriptionRequest
            imported = BasicPitchBackend().transcribe(TranscriptionRequest(wav, folder))
        if not imported['notes'] or imported['duration_seconds'] > duration + .15:
            raise ValueError('键盘识别没有可用音符或超出 Cover 的时长，请核对分轨。')
        piece = new_piece(wav, dict(name='local-keyboard-draft'), duration)
        piece['source']['path'] = wav.name
        grid, grid_source = draft_grid(imported)
        if sources.get('grid'):
            grid, grid_source = sources['grid'], '已有校对拍点'
        piece['keyboard_draft'] = dict(candidate_id=row['id'], song_id=row.get('songId',''),
            label=row['label'], audio_sha256=stem_hash, midi_sha256=midi_hash, grid=grid,
            grid_source=grid_source)
        piece['notes'] = imported['notes'] + deepcopy(sources.get('additional_notes', []))
        piece['pedals'] = sources.get('pedals', imported['pedals'])
        arrange(piece, TimeGrid(grid, allow_candidate=True))
        score, performance = folder/'piece.json', folder/'performance.mid'
        write_json(score, piece)
        export_midi(piece, performance)
        from .keyboard_score import notation
        notation(piece,folder/'draft.musicxml')
        project_store.create_project(target, cover, wav, score, performance, dict(
            recording_sha256=row['id'], input_sha256=piece['source']['sha256'],
            start_seconds=0, end_seconds=duration))
    return target
