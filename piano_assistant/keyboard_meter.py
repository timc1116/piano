"""Opening-only metric review for keyboard reductions, in project seconds."""
import json
import os
from pathlib import Path

from . import local_notation
from .local_score import phrase_grid
from .time_grid import TimeGrid

def has_b(piece, binding):
    # Use path to compute path.
    path = Path(os.environ.get('PIANO_KEYBOARD_OPENING',
                Path(__file__).resolve().parents[1] / '.piano-local' / 'keyboard-opening.json'))
    try:
        # Use loads on json to compute profile.
        profile = json.loads(path.read_text('utf-8-sig'))
    except FileNotFoundError:
        return False
    meta = piece['keyboard_draft']
    return (binding['start_seconds'] == 0 and binding['recording_sha256'] == meta['candidate_id']
            and binding['input_sha256'] == piece['source']['sha256'] == profile['source_sha256']
            and all(meta[k] == profile[k] for k in ('candidate_id', 'audio_sha256', 'midi_sha256'))
            and bool(local_notation.v3_record()))


def begin(piece, binding):
    meta = piece['keyboard_draft']
    # Handle the case where has_b(piece, binding).
    if has_b(piece, binding):
        beats = local_notation.v3_record()['beats']
        source = '原录音 B · 已核对本段时间轴'
    else:
        # Snap the provisional pulse to nearby attacks from this keyboard performance.
        clock = TimeGrid(meta['grid'], allow_candidate=True)
        # Take the smallest value for end.
        end = min(11., piece['duration_seconds'])
        # Order the entries for attacks.
        attacks = sorted(n['start'] for n in piece['notes'] if n['start'] < end)
        # Reject this input when no attacks.
        if not attacks:
            raise ValueError('开头没有键盘起音可供校对。')
        beats = [attacks[0]]
        # Combine the values for beat.
        beat = clock.seconds_to_beat(beats[0]) + 1
        # Keep processing while (target := clock.beat_to_seconds(beat)) < end - 0.05.
        while (target := clock.beat_to_seconds(beat)) < end - .05:
            # Collect the selected entries as nearby.
            nearby = [a for a in attacks if a > beats[-1]+.05 and abs(a-target) < .12]
            # Collect this entry in beats.
            beats.append(min(nearby,key=lambda a: abs(a-target)) if nearby else target)
            beat += 1
        # Reject this input when end - beats[-1] < 0.025.
        if end-beats[-1] < .025:
            raise ValueError('片段太短，无法校对拍点。')
        # Collect end in beats.
        beats.append(end)
        source = 'B 来源未匹配 · 按本工程键盘起音校对'
    # Use blank on local notation to compute doc.
    doc = local_notation.blank(piece, beats)
    # Merge these entries into doc.
    doc.update(meter=meta['grid']['meter_map'][0]['numerator'], origin_label=source,
               range_seconds=[beats[0], beats[-1]])
    return doc


def excerpt(piece, doc):
    # Reject this input when not doc['bars'].
    if not doc['bars']:
        raise ValueError('请点选拍线设为第一拍，再更新局部谱面。')
    # Use phrase grid to compute grid, quarters.
    grid, quarters = phrase_grid(doc)
    # Use bounds on local notation to compute start, end.
    start, end = local_notation.bounds(doc)
    # Collect the selected entries as notes.
    notes = [dict(n,start=max(start,n['start']),end=min(end,n['end']))
             for n in local_notation.notes_in(piece,doc)]
    # Reject this input when no notes.
    if not notes:
        raise ValueError('本段没有可排版的音符。')
    # Collect the selected entries as pedals.
    pedals = [dict(p) for p in piece['pedals'] if start <= p['time'] < end]
    # Collect the selected entries as previous.
    previous = [p for p in piece['pedals'] if p['time'] < start]
    if previous and previous[-1]['value'] >= 64 and (not pedals or pedals[0]['time'] > start):
        # Insert on pedals.
        pedals.insert(0,dict(previous[-1],time=start))
    # Handle the case where pedals and pedals[-1]['value'] >= 64.
    if pedals and pedals[-1]['value'] >= 64:
        # Collect this entry in pedals.
        pedals.append(dict(pedals[-1],time=end,value=0))
    grid['status'] = 'candidate'
    return dict(piece, notes=notes, pedals=pedals, keyboard_draft=dict(piece['keyboard_draft'],
                grid=grid, grid_source=doc['origin_label'], excerpt_quarters=quarters,
                opening_lead_in_bar=(doc['bars'][0] - doc['start'] == doc['meter']
                                     and grid['pickup_quarters'] == 0),
                label='开头局部 · 小节线待听审'))
