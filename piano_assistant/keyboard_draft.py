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
    # Divide to calculate manifest.
    manifest = project.parent / 'candidate-keyboards.json'
    # Exit early when not mixes or not manifest.is_file().
    if not mixes or not manifest.is_file():
        return
    # Use read json to compute entries.
    entries = read_json(manifest)
    # Process row from mixes.
    for row in mixes:
        # Look up row['id'] on entries for entry.
        entry = entries.get(row['id'])
        # Skip this entry when no entry.
        if not entry:
            continue
        # Snapshot entry as a dict.
        entry = dict(entry)
        # Process key from ('audio', 'midi').
        for key in ('audio', 'midi'):
            # Handle the case where entry.get(key).
            if entry.get(key):
                # Normalize entry[key] to text.
                entry[key] = str((manifest.parent / entry[key]).resolve())
        row['keyboard'] = entry


# Check file.
def check_file(path, expected, label):
    # Reject this input when not path or not Path(path).is_file().
    if not path or not Path(path).is_file():
        raise ValueError('缺少' + label + '，请选择此候选对应的本地文件。')
    # Use sha256 to compute digest.
    digest = sha256(path)
    # Reject this input when expected and digest != expected.
    if expected and digest != expected:
        raise ValueError(label + '与登记的文件不符，请检查分轨来源。')
    return digest


# Check audio.
def check_audio(cover, stem, duration):
    # Keep sound file on sf scoped to this block.
    with sf.SoundFile(str(stem)) as keys, sf.SoundFile(str(cover)) as mix:
        # Reject this input when abs(len(keys) / keys.samplerate - duration) > 0.15.
        if abs(len(keys)/keys.samplerate-duration) > .15:
            raise ValueError('键盘分轨与 Cover 全长不符，请选择从同一起点开始的全长分轨。')
        same = (keys.samplerate,keys.channels,len(keys)) == (mix.samplerate,mix.channels,len(mix))
        audible = False
        # Process each block.
        for block in keys.blocks(blocksize=65536, dtype='float32', always_2d=True):
            audible = audible or np.any(np.abs(block) > 1e-5)
            # Handle the case where same.
            if same:
                # Use array equal on np to compute same.
                same = np.array_equal(block,mix.read(len(block),dtype='float32',always_2d=True))
            # Exit early when audible and (not same).
            if audible and not same:
                return
        # Reject this input when no audible.
        if not audible:
            raise ValueError('键盘分轨为静音，无法制谱。')
        raise ValueError('所选文件是 Cover 本身，请提供独立键盘分轨。')


# Split hands.
def split_hands(group):
    # Collect the selected entries as pitches.
    pitches = [n['pitch'] for n in group]

    def cost(cut):
        left, right = pitches[:cut], pitches[cut:]
        # Total the values for excess.
        excess = sum(max(0, p[-1] - p[0] - 12) + 12 * max(0, len(p)-5)
                     for p in (left, right) if p)
        return 100 * excess + sum(max(0, p-62) for p in left) + sum(max(0, 62-p) for p in right)

    # Take the smallest value for cut.
    cut = min(range(len(group)+1), key=cost)
    return [('left', group[:cut]), ('right', group[cut:])]


def draft_grid(imported):
    """Preserve MIDI tempo and meter when supplied; label engraving assumptions."""
    tempi = []
    beat = seconds = 0.
    bpm = 120.
    # Process change from imported.get('tempo', {}).get('source_map', []).
    for change in imported.get('tempo', {}).get('source_map', []):
        # Accumulate beat for this step.
        beat += (change['time']-seconds)*bpm/60
        seconds, bpm = change['time'], change['bpm']
        # The score writer uses binary subdivisions, including for tempo marks.
        point = dict(beat=round(beat*16)/16, bpm=bpm)
        # Handle the case where tempi and tempi[-1]['beat'] == point['beat'].
        if tempi and tempi[-1]['beat'] == point['beat']:
            tempi[-1] = point
        else:
            # Collect point in tempi.
            tempi.append(point)
    signatures = imported.get('meter', {}).get('value') or []
    # Choose initial based on signatures and signatures[0]['time'] == 0.
    initial = signatures[0] if signatures and signatures[0]['time']==0 else {}
    meters = [dict(bar=1, numerator=initial.get('numerator',4), denominator=initial.get('denominator',4))]
    # Snapshot grid as a dict.
    grid = dict(version='1', status='candidate', origin_seconds=0, pickup_quarters=0,
                tempo_map=tempi or [dict(beat=0,bpm=120)], meter_map=meters)
    # Process change from signatures.
    for change in signatures:
        # Skip this entry when change['time'] == 0.
        if change['time'] == 0:
            continue
        # Use time grid to compute clock.
        clock = TimeGrid(grid, allow_candidate=True)
        bar = clock.beat_to_position(clock.seconds_to_beat(change['time']))['bar']
        # Handle the case where bar > meters[-1]['bar'].
        if bar > meters[-1]['bar']:
            # Collect this entry in meters.
            meters.append(dict(bar=bar,numerator=change['numerator'],denominator=change['denominator']))
    # Choose meter label based on initial.
    meter_label = '沿用 MIDI 拍号' if initial else '暂按 4/4'
    # Choose tempo label based on tempi.
    tempo_label = 'MIDI 编码速度' if tempi else '每分钟 120 拍'
    return grid, f'{meter_label}、{tempo_label}排版，拍点待核对'


def arrange(piece, clock):
    """Group attacks, spread wide chords and release keys before an unreachable move."""
    # Order the entries for notes.
    notes = sorted(piece['notes'], key=lambda n: n['start'])
    groups = []
    # Process note from notes.
    for note in notes:
        if (not groups or note['start']-groups[-1][0]['start'] > .045
                or any(n['pitch'] == note['pitch'] for n in groups[-1])):
            # Collect this entry in groups.
            groups.append([])
        # Collect note in groups[-1].
        groups[-1].append(note)
    hands, roles = {}, {}
    # Process group from groups.
    for group in groups:
        # Process hand, chord from split_hands(sorted(group, key=lambda n: n['pitch'])).
        for hand, chord in split_hands(sorted(group, key=lambda n: n['pitch'])):
            # Skip this entry when no chord.
            if not chord:
                continue
            anchor = chord[0]['pitch']
            step = 0
            # Process i, note from enumerate(chord).
            for i, note in enumerate(chord):
                # Handle the case where note['pitch'] - anchor > 12 or (i > 0 and i % 5 == 0).
                if note['pitch']-anchor > 12 or (i > 0 and i % 5 == 0):
                    anchor = note['pitch']
                    step += 1
                # Handle the case where step.
                if step:
                    # Combine the values for beat.
                    beat = clock.seconds_to_beat(group[0]['start']) + step/4
                    # Use beat to seconds on clock to compute note['start'].
                    note['start'] = clock.beat_to_seconds(beat)
                    # Take the largest value for note['end'].
                    note['end'] = max(note['end'], note['start']+.025)
                hands[note['id']] = hand
                # Choose roles[note['id']] based on hand == 'left' and i == 0.
                roles[note['id']] = ('bass' if hand == 'left' and i == 0 else
                                     'melody' if hand == 'right' and i == len(chord)-1 else 'inner')
    active = {'left': [], 'right': []}
    previous_pitch = {}
    # Process n from sorted(notes, key=lambda n: n['start']).
    for n in sorted(notes, key=lambda n: n['start']):
        hand = hands[n['id']]
        start = n['start']
        # Look up n['pitch'] on previous pitch for prior.
        prior = previous_pitch.get(n['pitch'])
        # Handle the case where prior and prior['end'] > start.
        if prior and prior['end'] > start:
            prior['end'] = start
        previous_pitch[n['pitch']] = n
        # Collect the selected entries as held.
        held = [a for a in active[hand] if a['end'] > start]
        # Process a from held.
        for a in held:
            # Handle the case where abs(a['pitch'] - n['pitch']) > 12.
            if abs(a['pitch'] - n['pitch']) > 12:
                a['end'] = start
        # Collect the selected entries as held.
        held = [a for a in held if a['end'] > start]
        # Handle the case where len(held) >= 5.
        if len(held) >= 5:
            held.pop(0)['end'] = start
        # Combine the values for active[hand].
        active[hand] = held + [n]
        # Take the smallest value for n['end'].
        n['end'] = min(n['end'], piece['duration_seconds'])
        # Merge these entries into n.
        n.update(program=0, track=0)
    # Reject this input when any((n['end'] <= n['start'] for n in notes)).
    if any(n['end'] <= n['start'] for n in notes):
        raise ValueError('错开击键后有音符无法容纳，请核对键盘 MIDI 的重奏或曲终。')
    # Order the entries for piece['notes'].
    piece['notes'] = sorted(notes, key=lambda n: (n['start'], n['pitch']))
    # Start an empty list for entries.
    entries = []
    # Process n from piece['notes'].
    for n in piece['notes']:
        # Use empty annotation to compute entry.
        entry = empty_annotation(n['id'])
        # Snapshot entry['hand'] as a dict.
        entry['hand'] = dict(value=hands[n['id']], status='candidate')
        # Snapshot entry['role'] as a dict.
        entry['role'] = dict(value=roles[n['id']], status='candidate')
        # Collect entry in entries.
        entries.append(entry)
    # Snapshot piece['annotations'] as a dict.
    piece['annotations'] = dict(version='1', notes=entries)


# Generate.
def generate(row, sources, target):
    # Use path to compute target.
    target = Path(target)
    # Reject this input when target.suffix.lower() != '.piano' or target.exists().
    if target.suffix.lower() != '.piano' or target.exists():
        raise ValueError('请选择尚不存在的 .piano 草稿文件')
    # Use path to compute cover.
    cover = Path(row['path'])
    # Check file.
    check_file(cover, row['id'], '候选 Cover')
    # Look up 'audio' on sources for stem.
    stem = sources.get('audio')
    # Use check file to compute stem hash.
    stem_hash = check_file(stem, sources.get('audio_sha256'), '独立键盘分轨音频')
    # Look up 'midi' on sources for midi.
    midi = sources.get('midi')
    # Choose midi hash based on midi.
    midi_hash = check_file(midi, sources.get('midi_sha256'), '键盘 MIDI') if midi else None
    # Keep temporary directory scoped to this block.
    with TemporaryDirectory() as temp:
        # Use path to compute folder.
        folder = Path(temp)
        # Divide to calculate wav.
        wav = folder / 'Keyboard.wav'
        # Decode recording.
        decode_recording(stem, wav)
        duration = row['duration']
        # Check audio.
        check_audio(cover,wav,duration)
        # Handle the case where midi.
        if midi:
            # Use import midi to compute imported.
            imported = import_midi(midi)
            if any(n['program'] > 7 or n['track'] != 0 for n in imported['notes']):
                raise ValueError('请选择只含键盘声部的单轨 MIDI。')
        else:
            from .backends.basic_pitch import BasicPitchBackend
            from .backends.base import TranscriptionRequest
            # Use transcribe on BasicPitchBackend() to compute imported.
            imported = BasicPitchBackend().transcribe(TranscriptionRequest(wav, folder))
        if not imported['notes'] or imported['duration_seconds'] > duration + .15:
            raise ValueError('键盘识别没有可用音符或超出 Cover 的时长，请核对分轨。')
        # Use new piece to compute piece.
        piece = new_piece(wav, dict(name='local-keyboard-draft'), duration)
        piece['source']['path'] = wav.name
        # Use draft grid to compute grid, grid source.
        grid, grid_source = draft_grid(imported)
        # Handle the case where sources.get('grid').
        if sources.get('grid'):
            grid, grid_source = sources['grid'], '已有校对拍点'
        # Snapshot piece['keyboard_draft'] as a dict.
        piece['keyboard_draft'] = dict(candidate_id=row['id'], song_id=row.get('songId',''),
            label=row['label'], audio_sha256=stem_hash, midi_sha256=midi_hash, grid=grid,
            grid_source=grid_source)
        # Combine the values for piece['notes'].
        piece['notes'] = imported['notes'] + deepcopy(sources.get('additional_notes', []))
        # Look up 'pedals' on sources for piece['pedals'].
        piece['pedals'] = sources.get('pedals', imported['pedals'])
        # Arrange.
        arrange(piece, TimeGrid(grid, allow_candidate=True))
        score, performance = folder/'piece.json', folder/'performance.mid'
        # Write json.
        write_json(score, piece)
        # Export midi.
        export_midi(piece, performance)
        from .keyboard_score import notation
        # Notation.
        notation(piece,folder/'draft.musicxml')
        # Create project on project store.
        project_store.create_project(target, cover, wav, score, performance, dict(
            recording_sha256=row['id'], input_sha256=piece['source']['sha256'],
            start_seconds=0, end_seconds=duration))
    return target
