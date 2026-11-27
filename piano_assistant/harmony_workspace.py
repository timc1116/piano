"""Independent, losslessly archived piano revisions; no model generation here."""
import base64
import copy
import json
from pathlib import Path

from .climax_midi import atomic_create, canonical, digest
from .harmony_preservation import rebuild_request, apply_pitch_proposal


# Save immutable.
def save_immutable(path, raw):
    try:
        # Atomic create.
        atomic_create(path, raw)
    except FileExistsError:
        # Reject this input when Path(path).read_bytes() != raw.
        if Path(path).read_bytes() != raw:
            raise ValueError('目标文件已存在且不同，拒绝覆盖')


# Validate request.
def validate_request(request):
    # Use b64decode on base64 to compute raw.
    raw = base64.b64decode(request['source_midi_base64'], validate=True)
    # Use rebuild request to compute rebuilt.
    rebuilt = rebuild_request(request['context'], raw, request)
    if set(request) != set(rebuilt) or any(request[k] != v for k, v in rebuilt.items()
                                          if k != 'request_id'):
        raise ValueError('保护请求或原 MIDI 已变化')
    if not isinstance(request['request_id'], str) or not request['request_id']:
        raise ValueError('缺少保护请求身份')
    return raw


# Validate revision.
def validate_revision(value):
    request = value['source_request']
    # Use validate request to compute raw.
    raw = validate_request(request)
    # Index the selected entries as original.
    original = {n['id']: n for n in request['context']['notes']}
    # Index the selected entries as notes.
    notes = {n['id']: n for n in value['piece']['notes']}
    if set(notes) != set(original) or len(notes) != len(value['piece']['notes']):
        raise ValueError('音符身份或数量变化')
    # Index the selected entries as pitches.
    pitches = {i: notes[i]['pitch'] for i in value['changed_ids']}
    # Use apply pitch proposal to compute rebuilt.
    rebuilt = apply_pitch_proposal(request['context'], raw, request, pitches, value['provenance'])
    if set(value) != set(rebuilt) or any(value[k] != v for k, v in rebuilt.items()
                                       if k != 'revision_id'):
        raise ValueError('候选与保护范围 / MIDI / 来源不一致')
    if not isinstance(value['revision_id'], str) or not value['revision_id']:
        raise ValueError('缺少候选身份')
    return copy.deepcopy(value)


# Group the state and operations for harmony workspace.
class HarmonyWorkspace:
    """Local history is independent from both main-editor and arrangement history."""
    # Set up the harmony workspace state and dependencies.
    def __init__(self, request):
        # Use validate request to compute original midi.
        self.original_midi = validate_request(request)
        # Use deepcopy on copy to compute request.
        self.request = copy.deepcopy(request)
        self.current = None
        self.history = []
        self.future = []

    # Select.
    def select(self, value):
        # Use validate revision to compute candidate.
        candidate = validate_revision(value)
        # Reject this input when candidate['source_request'] != self.request.
        if candidate['source_request'] != self.request:
            raise ValueError('候选属于另一个保护请求；请另开工作区')
        # Collect copy.deepcopy(self.current) in history.
        self.history.append(copy.deepcopy(self.current))
        self.current = candidate
        # Clear on future.
        self.future.clear()

    def edit(self, pitches):
        # Always derive from the original; cumulative changes remain revalidated.
        proposed = {} if self.current is None else {
            n['id']: n['pitch'] for n in self.current['piece']['notes']
            if n['id'] in self.current['changed_ids']}
        # Merge these entries into proposed.
        proposed.update(pitches)
        # Select.
        self.select(apply_pitch_proposal(self.request['context'], self.original_midi,
                    self.request, proposed, {'method': 'manual_pitch_proposal',
                    'description': '软件内人工改音高；不是 Suno 生成'}))

    def undo(self):
        # Reject this input when not self.history.
        if not self.history:
            raise ValueError('没有可撤销的和声修改')
        # Collect current in future.
        self.future.append(self.current)
        # Use pop on history to compute current.
        self.current = self.history.pop()

    def redo(self):
        # Reject this input when not self.future.
        if not self.future:
            raise ValueError('没有可重做的和声修改')
        # Collect current in history.
        self.history.append(self.current)
        # Use pop on future to compute current.
        self.current = self.future.pop()

    def midi(self, original=False):
        # Exit early when original or self.current is None.
        if original or self.current is None:
            return self.original_midi
        # Use validate revision to compute checked.
        checked = validate_revision(self.current)
        return base64.b64decode(checked['midi_base64'], validate=True)

    # Save.
    def save(self, folder):
        # Handle a missing current.
        if self.current is None:
            raise ValueError('当前是原版，没有修改候选可另存')
        # Use validate revision to compute value.
        value = validate_revision(self.current)
        # Use canonical to compute raw.
        raw = canonical(value)
        # Divide to calculate path.
        path = Path(folder) / (digest(raw) + '.harmony.json')
        # Save immutable.
        save_immutable(path, raw)
        return path

    @classmethod
    def reopen(cls, path):
        # Use validate revision to compute value.
        value = validate_revision(json.loads(Path(path).read_text('utf8')))
        # Use cls to compute workspace.
        workspace = cls(value['source_request'])
        # Select on workspace.
        workspace.select(value)
        return workspace

    # Export.
    def export(self, folder):
        # Export exact stored bytes, including all original pedal/controller events.
        raw = self.midi()
        # Divide to calculate path.
        path = Path(folder) / (digest(raw) + '.mid')
        # Save immutable.
        save_immutable(path, raw)
        return path
