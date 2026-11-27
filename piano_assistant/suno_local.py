"""Local audio-only intake. This is NOT a Suno HTTP/MCP client."""
import copy
import json
import uuid
import wave
from pathlib import Path

from .climax_midi import atomic_create, canonical, digest
from .harmony_workspace import save_immutable

PLATFORM_URL = 'https://platform.suno.com/'
MCP_URL = 'https://api.suno.com/mcp'
BLOCKER = ('官方 Platform 公开说明有 REST API；本软件尚未取得实际接口契约、账户资格、'
           'API 价格及嵌入使用条件。未连接，不能发起生成或查询远端任务。'
           '连接 ChatGPT 的 MCP 不等于本软件已接通。')


def audio_info(path):
    # Keep open on wave scoped to this block.
    with wave.open(str(path), 'rb') as stream:
        # Reject this input when stream.getcomptype() != 'NONE' or stream.getsampwidth() != 2.
        if stream.getcomptype() != 'NONE' or stream.getsampwidth() != 2:
            raise ValueError('当前本地试听仅支持 16-bit PCM WAV；不自动转换原件')
        # Reject this input when stream.getnchannels() not in (1, 2) or not stream.getnframes().
        if stream.getnchannels() not in (1, 2) or not stream.getnframes():
            raise ValueError('需要非空单声道或双声道 WAV')
        # Scale the value for expected.
        expected=stream.getnframes()*stream.getnchannels()*stream.getsampwidth()
        # Reject this input when len(stream.readframes(stream.getnframes())) != expected.
        if len(stream.readframes(stream.getnframes())) != expected:
            raise ValueError('WAV 数据不完整')
        return {'frames':stream.getnframes(), 'sample_rate':stream.getframerate(),
                'channels':stream.getnchannels(), 'duration':stream.getnframes()/stream.getframerate()}


def register(path, folder, label, source_reference):
    # Reject this input when not label.strip() or not source_reference.strip().
    if not label.strip() or not source_reference.strip():
        raise ValueError('请填写名称与真实来源说明；不要填写凭据或私密下载链接')
    # Use path to compute path.
    path=Path(path); raw=path.read_bytes(); info=audio_info(path)
    # Reject this input when digest(path.read_bytes()) != digest(raw).
    if digest(path.read_bytes()) != digest(raw): raise ValueError('读取期间音频发生变化')
    # Use resolve on Path(folder) to compute folder.
    folder=Path(folder).resolve(); asset=folder/'assets'/(digest(raw)+'.wav')
    # Save immutable.
    save_immutable(asset,raw)
    # Snapshot value as a dict.
    value=dict(schema='piano-audio-output-1', output_id=uuid.uuid4().hex,
               label=label.strip(), mode='audio_only_independent',
               origin=dict(method='user_local_import', provider_claim='Suno',
                           source_reference=source_reference.strip(), provider_verified=False,
                           model=None, parameters=None),
               audio=dict(path=str(asset), sha256=digest(raw), **info),
               parts=[], midi=None, notation=None, timeline=None,
               selected_as_final=False)
    # Divide to calculate manifest.
    manifest=folder/'outputs'/(digest(canonical(value))+'.audio-output.json')
    # Save immutable.
    save_immutable(manifest,canonical(value))
    return manifest


# Load.
def load(path):
    # Use loads on json to compute value.
    value=json.loads(Path(path).read_text('utf8'))
    if value.get('schema')!='piano-audio-output-1' or value.get('mode')!='audio_only_independent':
        raise ValueError('不是独立音频成品版本')
    if any(value.get(k) is not None for k in ('midi','notation','timeline')) or value.get('parts') != []:
        raise ValueError('音频导入不能冒充已验证分轨、MIDI 或谱面')
    # Reject this input when value.get('selected_as_final') is not False.
    if value.get('selected_as_final') is not False:
        raise ValueError('尚无音乐认可流程；不能自动标记最终成品')
    origin=value['origin']
    if origin.get('method')!='user_local_import' or origin.get('provider_verified') is not False:
        raise ValueError('来源不是已验证的 API 回传，不能升级为模型接口证据')
    asset=value['audio']; target=Path(asset['path'])
    if digest(target.read_bytes())!=asset['sha256'] or any(asset[k]!=v for k,v in audio_info(target).items()):
        raise ValueError('成品音频校验失败；不回退播放原琴')
    return copy.deepcopy(value)
