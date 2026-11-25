"""Opening-only metric review for keyboard reductions, in project seconds."""
import json
import os
from pathlib import Path

from . import local_notation
from .local_score import phrase_grid
from .time_grid import TimeGrid

def has_b(piece, binding):
    path = Path(os.environ.get('PIANO_KEYBOARD_OPENING',
                Path(__file__).resolve().parents[1] / '.piano-local' / 'keyboard-opening.json'))
    try:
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
    if has_b(piece, binding):
        beats = local_notation.v3_record()['beats']
        source = '原录音 B · 已核对本段时间轴'
    else:
        # Snap the provisional pulse to nearby attacks from this keyboard performance.
        clock = TimeGrid(meta['grid'], allow_candidate=True)
        end = min(11., piece['duration_seconds'])
        attacks = sorted(n['start'] for n in piece['notes'] if n['start'] < end)
        if not attacks:
            raise ValueError('开头没有键盘起音可供校对。')
        beats = [attacks[0]]
        beat = clock.seconds_to_beat(beats[0]) + 1
        while (target := clock.beat_to_seconds(beat)) < end - .05:
            nearby = [a for a in attacks if a > beats[-1]+.05 and abs(a-target) < .12]
            beats.append(min(nearby,key=lambda a: abs(a-target)) if nearby else target)
            beat += 1
        if end-beats[-1] < .025:
            raise ValueError('片段太短，无法校对拍点。')
        beats.append(end)
        source = 'B 来源未匹配 · 按本工程键盘起音校对'
    doc = local_notation.blank(piece, beats)
    doc.update(meter=meta['grid']['meter_map'][0]['numerator'], origin_label=source,
               range_seconds=[beats[0], beats[-1]])
    return doc


def excerpt(piece, doc):
    if not doc['bars']:
        raise ValueError('请点选拍线设为第一拍，再更新局部谱面。')
    grid, quarters = phrase_grid(doc)
    start, end = local_notation.bounds(doc)
    notes = [dict(n,start=max(start,n['start']),end=min(end,n['end']))
             for n in local_notation.notes_in(piece,doc)]
    if not notes:
        raise ValueError('本段没有可排版的音符。')
    pedals = [dict(p) for p in piece['pedals'] if start <= p['time'] < end]
    previous = [p for p in piece['pedals'] if p['time'] < start]
    if previous and previous[-1]['value'] >= 64 and (not pedals or pedals[0]['time'] > start):
        pedals.insert(0,dict(previous[-1],time=start))
    if pedals and pedals[-1]['value'] >= 64:
        pedals.append(dict(pedals[-1],time=end,value=0))
    grid['status'] = 'candidate'
    return dict(piece, notes=notes, pedals=pedals, keyboard_draft=dict(piece['keyboard_draft'],
                grid=grid, grid_source=doc['origin_label'], excerpt_quarters=quarters,
                opening_lead_in_bar=(doc['bars'][0] - doc['start'] == doc['meter']
                                     and grid['pickup_quarters'] == 0),
                label='开头局部 · 小节线待听审'))
