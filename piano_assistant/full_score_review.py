"""Version-bound, score-only review. Review windows are time ranges, not musical bars."""
from collections import defaultdict
from copy import deepcopy
import math
import xml.etree.ElementTree as ET

from .constraints import source_reference
from .local_notation import bounds, issue, v3_record, voice_current
from .local_score import lengths
from .musicxml_io import DIVISIONS, _measure_layout, _score_tree, read_musicxml_structure
from .time_grid import TimeGrid

WINDOW = 10


def parse_beats(text, start, end):
    """Each second optionally carries a bar's meter, e.g. 1.24:3/4."""
    beats = []
    for token in text.split():
        seconds, mark, signature = token.partition(':')
        seconds = float(seconds)
        if not start <= seconds < end or (beats and beats[-1][0] >= seconds):
            raise ValueError(f'拍点须在 {start:.3f} 至 {end:.3f} 秒内依次递增。')
        meter = None
        if mark:
            n, d = map(int, signature.split('/'))
            if not (1 <= n <= 32 and d in (2, 4, 8, 16)):
                raise ValueError('拍号可用 1–32 拍，分母可用 2、4、8、16。')
            meter = [n, d]
        beats.append((seconds, meter))
    return beats


def clock_for(sections):
    beats = [b for s in sections for b in parse_beats(s['gridText'], s['start'], s['end'])]
    bars = [(i,m) for i,(_,m) in enumerate(beats) if m]
    if len(beats) < 2 or not bars:
        raise ValueError('全曲至少需要两个拍点和一个带拍号的小节起点。')
    first, meter = bars[0]
    if first >= meter[0]:
        raise ValueError('第一条小节线前的弱起超出一小节。')
    meters = []
    for j,(i,m) in enumerate(bars):
        if j and i-bars[j-1][0] != bars[j-1][1][0]:
            raise ValueError(f'{beats[i][0]:.3f} 秒小节线与上一拍号不符。')
        if not j or m != bars[j-1][1]:
            meters.append(dict(bar=j+1,numerator=m[0],denominator=m[1]))
    if len(beats)-bars[-1][0] > bars[-1][1][0]:
        raise ValueError('末段缺少小节起点。')
    quarter = 0.
    tempo = []
    for (sec,m),(end,_) in zip(beats,beats[1:]):
        meter = m or meter
        unit = 4/meter[1]
        bpm = 60*unit/(end-sec)
        if not 5 <= bpm <= 600:
            raise ValueError(f'{sec:.3f} 秒附近拍点间隔超出可排版范围。')
        if not tempo or abs(bpm-tempo[-1]['bpm']) > 1e-7:
            tempo.append(dict(beat=quarter,bpm=bpm))
        quarter += unit
    return TimeGrid(dict(version='1',status='candidate',origin_seconds=beats[0][0],
                         pickup_quarters=first*4/bars[0][1][1],meter_map=meters,tempo_map=tempo),
                    allow_candidate=True)


def build(piece, local, saved):
    ref = source_reference(piece)
    saved = saved if saved.get('source') == ref else {}
    duration = piece['duration_seconds']
    native_grid = piece.get('time_grid', {})
    grid_ready = native_grid.get('status') == 'user_confirmed' and bool(native_grid.get('meter_map'))
    # A confirmed local pulse is reusable only inside the reviewed interval.
    fixed = {}
    local_range = None
    if (not grid_ready and local and local.get('accepted') == piece['version_id']
            and not issue(piece, local)):
        local_range = bounds(local)
        for j,t in enumerate(local['beats']):
            if local['start'] <= j <= local['end'] and local_range[0] <= t <= local_range[1]:
                fixed[t] = [local['meter'],local['unit']] if j in local['bars'] else None
    sections = []
    requested = saved.get("draft_meter")
    if requested not in ("3/4","4/4","6/4","6/8"):
        requested = None
    num,den = map(int,(requested or "4/4").split("/"))
    grouping=saved.get("draft_grouping")
    for i in range(max(1, math.ceil(duration/WINDOW))):
        start, end = i*WINDOW, min(duration,(i+1)*WINDOW)
        # The unconfirmed preview clock is a 120-qpm layout aid only. A user
        # choosing an explicit draft meter need not edit a raw beat list.
        step=2/den
        beats=' '.join(f'{j*step:g}'+(f':{num}/{den}' if j%num==0 else '')
                       for j in range(math.ceil(start/step),math.ceil(end/step)))
        grid = saved.get('grids',{}).get(str(i),{})
        grid_text = grid.get('text',beats)
        fixed_part = [(t,m) for t,m in fixed.items() if start <= t < end]
        locked = bool(local_range and local_range[0] <= start and end <= local_range[1])
        ok = bool(grid_ready or locked or grid.get('confirmed'))
        if local_range and start <= local_range[1] and end > local_range[0]:
            existing = parse_beats(grid_text,start,end)
            retained = [(t,m) for t,m in existing if not local_range[0] <= t <= local_range[1]]
            combined = sorted(retained + fixed_part)
            if existing != combined:
                ok = locked
            grid_text = ' '.join(str(t)+(f':{m[0]}/{m[1]}' if m else '') for t,m in combined)
        sections.append(dict(start=start,end=end,gridText=grid_text,gridOK=ok,
                             nativeGrid=bool(grid_ready),lockedGrid=locked,localRange=local_range or [],
                             draftMeter=requested if not grid_ready else None,
                             draftGrouping=grouping if requested=='6/4' and grouping in ('3+3','2+2+2') and not grid_ready else None,
                             quickMeter=not (grid_ready or local_range or saved.get('grids')),
                             fixedBeats=fixed_part,notes=[]))
    annotations = {a['note_id']:a for a in piece.get('annotations',{}).get('notes',[])}
    native = {ident:v for v in piece.get('notation_voices',{}).get('voices',[])
              for ident in v['note_ids']} if piece.get('notation_voices',{}).get('status')=='user_confirmed' else {}
    record = v3_record()
    melody = set(record['melody'])-set(record['uncertain']) if record and record['source']==ref else set()
    ends = defaultdict(dict)
    for note in sorted(piece['notes'],key=lambda n:(n['start'],n['end'],n['id'])):
        ident = note['id']
        a = annotations.get(ident,{})
        h = a.get('hand',{})
        native_hand = h.get('value') if h.get('status')=='user_confirmed' else None
        chosen = saved.get('notes',{}).get(ident,{})
        hand = native_hand or chosen.get('hand') or ('right' if note['pitch']>=60 else 'left')
        voice = native.get(ident,{}).get('id') or chosen.get('voice')
        interval = (note['start'],note['end'])
        lanes = ends[hand]
        if voice is None:
            number = 1
            while str(number) in lanes and lanes[str(number)][1]>interval[0] and lanes[str(number)]!=interval:
                number += 1
            voice = str(number)
        if voice not in lanes or lanes[voice][1] <= interval[1]:
            lanes[voice] = interval
        role = '旋律' if ident in melody else ''
        if local and local.get('source')==ref['piece_id'] and voice_current(local,note):
            role = '' if ident in local['uncertain'] else local['voices'][ident]
        if a.get('role',{}).get('status')=='user_confirmed':
            role = {'melody':'旋律','bass':'低音','inner':'内声'}[a['role']['value']]
        section = sections[min(len(sections)-1,int(note['start']//WINDOW))]
        section['notes'].append(dict(id=ident,pitch=note['pitch'],start=note['start'],end=note['end'],
            hand=hand, voice=voice, role=role, handOK=bool(native_hand or chosen),
            voiceOK=bool(ident in native or chosen),fixedHand=native_hand or '',fixedVoice=native.get(ident,{}).get('id','')))
    for section in sections:
        section['hands'] = sum(not n['handOK'] for n in section['notes'])
        section['voices'] = sum(not n['voiceOK'] for n in section['notes'])
    return sections


def requirement(sections):
    missing = sum(not s['gridOK'] or bool(s['hands'] or s['voices']) for s in sections)
    return f'全曲有 {missing} 段待确认。可先查看标记为草稿的全曲谱。' if missing else ''


def update(piece,saved,sections,index,action,text):
    if not 0 <= index < len(sections):
        raise ValueError('请重新选择听审段。')
    ref = source_reference(piece)
    result = deepcopy(saved) if saved.get('source')==ref else dict(source=ref,grids={},notes={})
    s = sections[index]
    if action=='draftMeter':
        if not s.get('quickMeter') or text not in ('','3/4','4/4','6/4','6/8'):
            raise ValueError('A saved or confirmed timing map cannot be replaced by a quick draft meter.')
        if text!='6/4': result.pop('draft_grouping',None)
        if text: result['draft_meter']=text
        else: result.pop('draft_meter',None)
    elif action=='draftGrouping':
        if s.get('draftMeter')!='6/4' or not s.get('quickMeter') or text not in ('','3+3','2+2+2'):
            raise ValueError('Invalid preview beat grouping.')
        if text: result['draft_grouping']=text
        else: result.pop('draft_grouping',None)
    elif action in ('grid','confirmGrid'):
        if s['nativeGrid'] or s['lockedGrid']:
            raise ValueError('已采用工程的全曲网格。')
        beats = parse_beats(text,s['start'],s['end'])
        if s['localRange']:
            a,b = s['localRange']
            if [(t,m) for t,m in beats if a <= t <= b] != s['fixedBeats']:
                raise ValueError('这段包含已核局部拍点，请保留范围内的拍点和小节线。')
        if action=='confirmGrid' and not beats and s['notes']:
            raise ValueError('本段有演奏音符，请先补充拍点。')
        result['grids'][str(index)] = dict(text=text,confirmed=action=='confirmGrid')
        if action=='confirmGrid':
            candidate = [dict(item, gridText=text) if i==index else item for i,item in enumerate(sections)]
            clock_for(candidate)
    elif action=='notes':
        available = {n['id']:n for n in s['notes']}
        batch = {}
        for line in text.splitlines():
            fields = line.partition('#')[0].split()
            if not fields:
                continue
            if len(fields)!=3:
                raise ValueError('每行需要音符 ID、左/右、声部编号或名称。')
            ident,label,voice = fields
            hand = {'左':'left','右':'right'}.get(label)
            n = available.get(ident)
            if not n or ident in batch or not hand or len(voice)>48:
                raise ValueError('请核对本段的音符、手别和声部：'+ident)
            if (n['fixedHand'] and hand!=n['fixedHand']) or (n['fixedVoice'] and voice!=n['fixedVoice']):
                raise ValueError('与工程已有确认冲突：'+ident)
            batch[ident] = dict(hand=hand,voice=voice)
        if not batch:
            raise ValueError('没有待确认的行。')
        result['notes'].update(batch)
    else:
        raise ValueError('未知的听审操作。')
    return result


def write_score(piece,sections,path,draft):
    issue = requirement(sections)
    if issue and not draft:
        raise ValueError(issue)
    clock = TimeGrid(piece['time_grid']) if sections[0]['nativeGrid'] else clock_for(sections)
    notes = [n for s in sections for n in s['notes']]
    if not notes or min(n['start'] for n in notes)<clock.seconds[0]:
        raise ValueError('请将首个拍点设在首音之前或与首音对齐。')
    if not sections[0]['nativeGrid']:
        pulses = [t for s in sections for t,_ in parse_beats(s['gridText'],s['start'],s['end'])]
        if max(n['end'] for n in notes) > pulses[-1]+pulses[-1]-pulses[-2]+1e-6:
            raise ValueError('末段拍点未覆盖末音，请补充拍点。')
    layouts = _measure_layout(piece,clock)
    for factor in (4,8,16,32):
        def tick(t):
            return round(clock.seconds_to_beat(t)*factor)*(DIVISIONS//factor)
        if all(tick(n['end'])>tick(n['start']) for n in notes):
            break
    else:
        raise ValueError('有短音在此网格内消失，请核对拍点。')
    omitted = 0
    reduced = False
    if draft:
        try:
            notes = allocate_voices(notes,tick)
        except VoiceCapacity:
            reduced = True
            original_count = len(notes)
            notes = melody_only_draft(notes,tick)
            omitted = original_count-len(notes)
    provisional = draft and not all(s['gridOK'] for s in sections)
    from . import metric_spelling
    grouping=sections[0].get('draftGrouping')
    groups=tuple(map(int,grouping.split('+'))) if grouping else None
    by_id = {n['id']:n for n in piece['notes']}
    hands, last, rows = {}, {}, []
    for n in sorted(notes,key=lambda n:(tick(n['start']),tick(n['end']),n['id'])):
        voice = n['hand']+'-'+n['voice']
        start, end = tick(n['start']),tick(n['end'])
        if voice in last and start<last[voice][1] and last[voice]!=(start,end):
            raise ValueError(f"{n['start']:.3f} 秒 {n['id']} 与同声部前音重叠，请在该段改用独立声部。")
        hands[voice] = n['hand']
        last[voice] = (start,end)
        segments = []
        for i,m in enumerate(layouts):
            left = max(start,m['start_tick'])
            right = min(end,m['start_tick']+m['duration'])
            for length in metric_spelling.spell(left,right,m,groups):
                segments.append(dict(measure=i,start=left,end=left+length))
                left += length
        annotation = {'role':dict(status='user_confirmed',value=n['role'])} if n['role'] else {}
        rows.append(dict(note=by_id[n['id']],hand=n['hand'],voice_id=voice,annotation=annotation,segments=segments))
    voices = sorted(hands, key=lambda v:(hands[v]!='right',v))
    if any(sum(h==hand for h in hands.values())>4 for hand in ('right','left')):
        raise ValueError('单手超过 MuseScore 的四个声部，请核对手别、重叠音和声部。')
    caption = ('全曲草稿（拍点、手别或声部待核）' if draft else '已确认全曲钢琴谱')+f" · {len(notes)} 音"
    if provisional and sections[0].get('draftMeter'):
        caption += f" | Draft meter {sections[0]['draftMeter']}; beat placement unconfirmed"
    elif provisional:
        caption += ' | Unconfirmed meter / \u62cd\u53f7\u672a\u786e\u8ba4'
    if reduced:
        caption += f' | Melody-only draft, {omitted} notes omitted / \u65cb\u5f8b\u8349\u7a3f\uff0c\u7701\u7565 {omitted} \u97f3'
    if grouping:
        caption += f' | Draft grouping {grouping}'
    from pathlib import PureWindowsPath
    title=piece.get('title') or PureWindowsPath(piece.get('source',{}).get('path','')).stem or 'Piano'
    tree = _score_tree(dict(piece,title=title),clock,layouts,rows,voices,hands,
                       {v:i+1 for i,v in enumerate(voices)},not draft,rest_spelling=lambda start,end,layout: metric_spelling.spell(start,end,layout,groups,rest=True))
    metric_spelling.add_beams(tree,layouts,groups)
    final=ET.SubElement(tree.findall('part/measure')[-1],'barline',location='right')
    ET.SubElement(final,'bar-style').text='light-heavy'
    if provisional and not sections[0].get('draftMeter'):
        for t in tree.findall('part/measure/attributes/time'):
            t.set('print-object','no')
    misc=tree.find('identification/miscellaneous')
    ET.SubElement(misc,'miscellaneous-field',name='meter-confirmation').text='provisional' if provisional else 'confirmed'
    ET.SubElement(misc,'miscellaneous-field',name='score-review-caption').text=caption
    if grouping:
        ET.SubElement(misc,'miscellaneous-field',name='draft-beat-grouping').text=grouping
    if reduced:
        ET.SubElement(misc,'miscellaneous-field',name='score-only-omitted-notes').text=str(omitted)
    # Keep the primary rest on each staff; hide simultaneous layout rests in secondary voices.
    primary = {str(next(i+1 for i,v in enumerate(voices) if hands[v]==h)) for h in set(hands.values())}
    for rest in tree.findall('.//note[rest]'):
        if rest.findtext('voice') not in primary:
            rest.set('print-object','no')
    tree.find(".//miscellaneous-field[@name='seconds-authoritative']").text = 'false'
    ET.indent(tree,space='  ')
    tree.write(path,encoding='utf-8',xml_declaration=True)
    actual = read_musicxml_structure(path)['notes']
    if sorted((n['id'],n['pitch'],n['hand'],round(n['start']*DIVISIONS),round((n['start']+n['duration'])*DIVISIONS)) for n in actual)!=sorted(
            (n['id'],n['pitch'],n['hand'],tick(n['start']),tick(n['end'])) for n in notes):
        raise ValueError('全曲音符往返核对失败。')
    return caption+f' · 谱面对齐至 {factor*4} 分音符'

class VoiceCapacity(ValueError):
    """More than four simultaneous compatible notation lanes on a staff."""


def allocate_voices(notes, tick):
    """Colour quantized intervals; an exact chord consumes one lane."""
    schedules = {"left": {}, "right": {}}
    auto = defaultdict(list)
    out = []
    def free(lane, a, b):
        return all((a,b)==(c,d) or b<=c or d<=a for c,d in lane)
    for note in notes:
        n = dict(note)
        a,b = tick(n['start']),tick(n['end'])
        if n.get('voiceOK'):
            lanes=schedules[n['hand']]
            lane=lanes.setdefault(n['voice'],[])
            if len(lanes)>4 or not free(lane,a,b):
                raise ValueError('Confirmed voices cannot fit without changing the score.')
            lane.append((a,b)); out.append(n)
        else:
            auto[(a,b,n['hand'])].append(n)
    for (a,b,h),group in sorted(auto.items(),key=lambda z:(z[0][0],not any(n.get('handOK') for n in z[1]),z[0][1],z[0][2])):
        fixed=[n for n in group if n.get('handOK')]
        flexible=[n for n in group if not n.get('handOK')]
        def find(hand):
            lanes=schedules[hand]
            for key,lane in lanes.items():
                if (a,b) in lane:
                    return key
            for key,lane in lanes.items():
                if free(lane,a,b):
                    return key
            if len(lanes)<4:
                key=next('automatic-'+str(i) for i in range(1,10) if 'automatic-'+str(i) not in lanes)
                lanes[key]=[]
                return key
            return None
        k=find(h)
        if k is None and not fixed:
            h='right' if h=='left' else 'left'
            k=find(h)
        if k is None:
            raise VoiceCapacity('Overlapping notes exceed four score voices per hand.')
        schedules[h][k].append((a,b))
        for n in fixed+flexible:
            out.append(dict(n,hand=h,voice=k))
    return out


def melody_only_draft(notes,tick):
    """Keep explicit geometry untouched; thinning applies only to unreviewed drafts."""
    if any(n.get('handOK') or n.get('voiceOK') for n in notes):
        raise VoiceCapacity('Confirmed notes exceed score capacity. Review the overlapping voices.')
    from collections import defaultdict
    groups=defaultdict(list)
    for n in notes: groups[tick(n['start'])].append(n)
    selected=[]
    for at,ns in sorted(groups.items(),reverse=True):
        n=max(ns,key=lambda x:(x.get('role')=='\u65cb\u5f8b',x['pitch']))
        cut = selected[-1]['start'] if selected else n['end']
        selected.append(dict(n,hand='right',voice='automatic-1',end=min(n['end'],cut)))
    return list(reversed(selected))
