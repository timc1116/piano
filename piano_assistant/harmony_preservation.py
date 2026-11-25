"""Full-context phrase permissions and lossless pitch-only piano proposals.

No generator or provider is implemented here. Texture changes are a separate task.
"""
import base64
import copy
import io
import math
import uuid
from .climax import bind_source
from .climax_midi import canonical, digest, read_midi
from .protection import protected_ids, check_note_change


def prepare(piece, midi, start, end, accompaniment, protected, phrase_confirmed):
    if phrase_confirmed is not True:
        raise ValueError('请先试听并确认完整乐句边界')
    return _prepare(piece, midi, start, end, accompaniment, protected)


def _prepare(piece, midi, start, end, accompaniment, protected):
    bind_source(piece,midi)  # Reject stale/transcription-inconsistent MIDI.
    if not all(type(t) in (int,float) and math.isfinite(t) for t in (start,end)) or not 0<=start<end<=piece['duration_seconds']:
        raise ValueError('无效乐句范围')
    notes={n['id']:n for n in piece['notes']}
    allowed=set(accompaniment);fixed=set(protected)
    if not allowed or not fixed or not allowed.isdisjoint(fixed) or not (allowed|fixed)<=notes.keys():
        raise ValueError('请明确指定伴奏及不重叠的动机/旋律保护音符')
    if allowed & protected_ids(piece):
        raise ValueError('伴奏范围包含已有锁定音符')
    for ident in allowed:
        n=notes[ident]
        if not start<=n['start']<n['end']<=end:
            raise ValueError('跨边界或选区外音符必须保留')
    return dict(schema='piano-harmony-request-1',request_id=uuid.uuid4().hex,
        source_sha256=digest(canonical(piece)),source_midi_sha256=digest(midi),
        context=copy.deepcopy(piece),source_midi_base64=base64.b64encode(midi).decode(),
        phrase=dict(start=start,end=end,status='user_confirmed'),
        protected_ids=sorted(fixed),allowed_ids=sorted(allowed),
        edit_policy='pitch_only_preserve_texture',provider='suno',provider_status='not_connected',
        max_candidates=2,generated=False)


def prepare_auto(piece, midi, *, authorized=False):
    """Explicitly authorized whole-piece heuristic; never a human role confirmation."""
    if authorized is not True:
        raise ValueError('需要授权程序自动判断全曲保护范围')
    bind_source(piece, midi)
    locked = protected_ids(piece)
    locked |= {x['note_id'] for x in piece.get('annotations', {}).get('notes', [])
               if x.get('role', {}).get('status') == 'user_confirmed'
               and x.get('role', {}).get('value') in ('melody', 'motif')}
    evidence = []
    allowed = []
    for n in sorted(piece['notes'], key=lambda x: (x['start'], x['id'])):
        peers = [x for x in piece['notes'] if abs(x['start']-n['start']) <= .08
                 and min(x['end'], n['end'])-max(x['start'], n['start']) >= .12]
        upper = [x for x in peers if x['pitch'] >= n['pitch']+7]
        # Require a distinct upper chord and a shorter/equal low chord tone.
        eligible = (n['id'] not in locked and len({x['pitch'] for x in upper}) >= 2
                    and n['end']-n['start'] <= min(x['end']-x['start'] for x in upper)+.08)
        reason = ('已有保护锁定' if n['id'] in locked else
                  '近同时起音，上方至少两个相隔七半音的不同音高，低音未独立延长' if eligible else
                  '上声部、独立线条或伴奏证据不足；默认保留')
        if eligible:
            allowed.append(n['id'])
        evidence.append(dict(id=n['id'], role='accompaniment_candidate' if eligible else 'preserve_uncertain',
                             reason=reason, upper_ids=sorted(x['id'] for x in upper),
                             human_confirmed=False))
    fixed = sorted(n['id'] for n in piece['notes'] if n['id'] not in allowed)
    if not allowed:
        raise ValueError('自动分析没有足够证据允许改动的伴奏，原曲保留')
    request = _prepare(piece, midi, 0, piece['duration_seconds'], allowed, fixed)
    request.update(schema='piano-harmony-request-2',
                   authorization='user_authorized_auto_whole_piece',
                   analysis=dict(method='conservative_chord_roles_v1', notes=evidence,
                                 uncertainty='规则推断，可能漏判或误判内声旋律；非手别或节拍确认'))
    request['phrase']['status'] = 'whole_piece_auto_roles'
    return request


def rebuild_request(piece, midi, request):
    if request.get('schema') == 'piano-harmony-request-2':
        return prepare_auto(piece, midi, authorized=request.get('authorization') == 'user_authorized_auto_whole_piece')
    return prepare(piece, midi, request['phrase']['start'], request['phrase']['end'],
                   request['allowed_ids'], request['protected_ids'], request['phrase']['status'] == 'user_confirmed')


def apply_pitch_proposal(piece,midi,request,pitches,provenance):
    """Verification/adapter seam, not generation. Preserve every non-pitch MIDI byte field."""
    if request['source_sha256']!=digest(canonical(piece)) or request['source_midi_sha256']!=digest(midi):
        raise ValueError('来源已变化，提案过期')
    rebuilt=rebuild_request(piece,midi,request)
    if set(request)!=set(rebuilt) or any(request.get(k)!=v for k,v in rebuilt.items() if k!='request_id'):
        raise ValueError('保护请求被修改')
    if not pitches or not set(pitches)<=set(request['allowed_ids']):
        raise ValueError('提案越过允许伴奏范围')
    if any(type(p) is not int or not 0<=p<=127 for p in pitches.values()):
        raise ValueError('无效音高')
    if provenance.get('method') not in ('manual_pitch_proposal','synthetic_test','local_triad_rules_v1'):
        raise ValueError('尚无已核验模型适配器；不接受自称模型输出')
    updated=copy.deepcopy(piece)
    for note in updated['notes']:
        if note['id'] in pitches:
            before=copy.deepcopy(note);note['pitch']=pitches[note['id']]
            check_note_change(piece,before,note)
    parsed,clock=read_midi(midi)
    pairs={}
    for ti,track in enumerate(parsed.tracks):
        active={};tick=0
        for i,msg in enumerate(track):
            tick+=msg.time
            if msg.type not in ('note_on','note_off'): continue
            key=(msg.channel,msg.note)
            if msg.type=='note_on' and msg.velocity:
                if key in active: raise ValueError('重叠同音 MIDI 不支持安全修改')
                active[key]=(tick,i,msg.velocity)
            else:
                if key not in active: raise ValueError('孤立 note-off，拒绝修改')
                a,j,velocity=active.pop(key)
                identity=(msg.note,a,tick,velocity)
                if identity in pairs: raise ValueError('多轨同音事件身份歧义')
                pairs[identity]=(ti,j,i,msg.channel)
        if active: raise ValueError('缺失 note-off')
    for n in piece['notes']:
        key=(n['pitch'],clock.to_tick(n['start']),clock.to_tick(n['end']),n['velocity'])
        if key not in pairs: raise ValueError('音符与原 MIDI 事件无法精确对应')
        if n['id'] in pitches:
            ti,a,b,ch=pairs[key]
            parsed.tracks[ti][a].note=parsed.tracks[ti][b].note=pitches[n['id']]
    # Reject newly introduced overlapping same-pitch notes, even across tracks/channels.
    ends={}
    for n in sorted(updated['notes'],key=lambda n:n['start']):
        if n['start']<ends.get(n['pitch'],-1): raise ValueError('修改产生重叠同音，拒绝提案')
        ends[n['pitch']]=n['end']
    output=io.BytesIO();parsed.save(file=output);raw=output.getvalue()
    bind_source(updated,raw)
    return dict(schema='piano-harmony-revision-1',mode='piano_reharmonized',
        revision_id=uuid.uuid4().hex,source_request=copy.deepcopy(request),
        provenance=copy.deepcopy(provenance),track_origin={'piano':'pitch_modified_performance'},
        piece=updated,midi_base64=base64.b64encode(raw).decode(),midi_sha256=digest(raw),
        changed_ids=sorted(pitches),audio=None,notation=None,time_grid_confirmation=None,
        hand_confirmation=None,selected_as_final=False)
