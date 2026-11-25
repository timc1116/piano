"""Independent, losslessly archived piano revisions; no model generation here."""
import base64
import copy
import json
from pathlib import Path

from .climax_midi import atomic_create, canonical, digest
from .harmony_preservation import rebuild_request, apply_pitch_proposal


def save_immutable(path, raw):
    try:
        atomic_create(path, raw)
    except FileExistsError:
        if Path(path).read_bytes() != raw:
            raise ValueError('目标文件已存在且不同，拒绝覆盖')


def validate_request(request):
    raw = base64.b64decode(request['source_midi_base64'], validate=True)
    rebuilt = rebuild_request(request['context'], raw, request)
    if set(request) != set(rebuilt) or any(request[k] != v for k, v in rebuilt.items()
                                          if k != 'request_id'):
        raise ValueError('保护请求或原 MIDI 已变化')
    if not isinstance(request['request_id'], str) or not request['request_id']:
        raise ValueError('缺少保护请求身份')
    return raw


def validate_revision(value):
    request = value['source_request']
    raw = validate_request(request)
    original = {n['id']: n for n in request['context']['notes']}
    notes = {n['id']: n for n in value['piece']['notes']}
    if set(notes) != set(original) or len(notes) != len(value['piece']['notes']):
        raise ValueError('音符身份或数量变化')
    pitches = {i: notes[i]['pitch'] for i in value['changed_ids']}
    rebuilt = apply_pitch_proposal(request['context'], raw, request, pitches, value['provenance'])
    if set(value) != set(rebuilt) or any(value[k] != v for k, v in rebuilt.items()
                                       if k != 'revision_id'):
        raise ValueError('候选与保护范围 / MIDI / 来源不一致')
    if not isinstance(value['revision_id'], str) or not value['revision_id']:
        raise ValueError('缺少候选身份')
    return copy.deepcopy(value)


class HarmonyWorkspace:
    """Local history is independent from both main-editor and arrangement history."""
    def __init__(self, request):
        self.original_midi = validate_request(request)
        self.request = copy.deepcopy(request)
        self.current = None
        self.history = []
        self.future = []

    def select(self, value):
        candidate = validate_revision(value)
        if candidate['source_request'] != self.request:
            raise ValueError('候选属于另一个保护请求；请另开工作区')
        self.history.append(copy.deepcopy(self.current))
        self.current = candidate
        self.future.clear()

    def edit(self, pitches):
        # Always derive from the original; cumulative changes remain revalidated.
        proposed = {} if self.current is None else {
            n['id']: n['pitch'] for n in self.current['piece']['notes']
            if n['id'] in self.current['changed_ids']}
        proposed.update(pitches)
        self.select(apply_pitch_proposal(self.request['context'], self.original_midi,
                    self.request, proposed, {'method': 'manual_pitch_proposal',
                    'description': '软件内人工改音高；不是 Suno 生成'}))

    def undo(self):
        if not self.history:
            raise ValueError('没有可撤销的和声修改')
        self.future.append(self.current)
        self.current = self.history.pop()

    def redo(self):
        if not self.future:
            raise ValueError('没有可重做的和声修改')
        self.history.append(self.current)
        self.current = self.future.pop()

    def midi(self, original=False):
        if original or self.current is None:
            return self.original_midi
        checked = validate_revision(self.current)
        return base64.b64decode(checked['midi_base64'], validate=True)

    def save(self, folder):
        if self.current is None:
            raise ValueError('当前是原版，没有修改候选可另存')
        value = validate_revision(self.current)
        raw = canonical(value)
        path = Path(folder) / (digest(raw) + '.harmony.json')
        save_immutable(path, raw)
        return path

    @classmethod
    def reopen(cls, path):
        value = validate_revision(json.loads(Path(path).read_text('utf8')))
        workspace = cls(value['source_request'])
        workspace.select(value)
        return workspace

    def export(self, folder):
        # Export exact stored bytes, including all original pedal/controller events.
        raw = self.midi()
        path = Path(folder) / (digest(raw) + '.mid')
        save_immutable(path, raw)
        return path
