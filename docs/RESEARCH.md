# 开源方案调研与选型

调研日期：2026-09-23。仓库元数据及默认分支提交 SHA 见 [repositories.json](research/repositories.json)。下表日期为默认分支最后提交日期（UTC），不是网页抓取日期或 star 更新日期。仓库均未标记 archived；最近提交不等于质量保证。功能描述来自上游，尚不代表本项目已实测。

## 用户指定候选

| 项目 | 最后提交 | 许可证证据 | 能力与本项目决策 |
| --- | --- | --- | --- |
| [Woodshed AI](https://github.com/jtspetersen/woodshed-ai) | 2026-02-25 | GPL-3.0 | 功能方向相近：Basic Pitch、music21、对话、MIDI。参考其分层设计，但不直接 fork 整套 Next.js/Ollama/ChromaDB 系统，避免首版引入无关服务；GPL 代码不复制入当前实现。 |
| [Basic Pitch](https://github.com/spotify/basic-pitch) | 2025-11-13 | Apache-2.0 | 直接复用官方模型和推理库作为轻量基线，Windows 可用 ONNX；不是钢琴专用模型，无独立踏板识别。必须实测，不能以开箱即用推断精度达标。 |
| [midi-composer-mcp](https://github.com/voho/midi-composer-mcp) | 2026-06-14 | pyproject.toml 声明 MIT；仓库未见独立 LICENSE，GitHub 返回 null | 确定性乐理、声部进行、变奏工具值得参考。首版采用许可证文件明确的 music21/mido；若后续复制其代码，先补核许可证文本和归属。Python ≥3.10。 |
| [MCP Music Analysis](https://github.com/hugohow/mcp-music-analysis) | 2025-08-12 | MIT | librosa 音频特征包装，非钢琴创作评论引擎；直接复用 librosa 更少一层依赖。其配置要求 Python ≥3.11.11、旧 fastmcp 固定版本，不作为核心服务依赖。 |
| [Audio-Analysis-MCP](https://github.com/uribrecher/audio-analysis-mcp) | 2026-06-19 | GPL-3.0-or-later | 以音色重建为主，提供 Basic Pitch、频谱、分轨及比较。可参考音符检查流程，首版无需 Demucs 或设备录音栈。 |
| [HumTheory](https://github.com/junyaaa2819/humtheory) | 2026-08-30 | README 明确许可尚未定稿 | 公开仓库当前主要为说明、图片及发布入口。仅作产品参考，不作为已获开源授权的代码依赖。 |
| [docker-audiolla](https://github.com/psyb0t/docker-audiolla) | 2026-08-01 | 主项目 WTFPL，组件/权重各有许可证 | 提供多音频引擎、REST/MCP 及 Basic Pitch ONNX。可选外置服务，但首版不要求 Docker 或安装全部引擎；上游说明包含 GPL 组件和部分非商用模型。 |

以上选择是工程范围和依赖管理决策，并非断言未采用项目效果差。

## 钢琴专用转录对照

| 项目 | 最后提交 | 许可 / 兼容性 | 决策 |
| --- | --- | --- | --- |
| [Transkun](https://github.com/Yujia-Yan/Transkun) | 2024-11-22 | MIT；PyTorch/torchaudio/ncls 等依赖 | 下一轮钢琴专用基准首选。自带 checkpoint 的音符未按踏板延长，评估时必须统一 note-off 定义。先验证 Windows 安装、内存与延迟，再决定是否替换默认模型。 |
| [piano_transcription_inference](https://github.com/qiuqiangkong/piano_transcription_inference) | 2025-01-26 | 当前推理仓库未识别独立许可证；原文称 Windows 未测试，开发环境 Python 3.7/PyTorch 1.4 | 钢琴/踏板研究对照；[论文](https://arxiv.org/abs/2010.01815)涵盖音符与踏板。先核实推理代码和 checkpoint 授权，不直接作为默认分发依赖。 |
| [Aria-AMT](https://github.com/EleutherAI/aria-amt) | 2025-12-16 | 代码 Apache-2.0；Python 3.11；权重需单独下载并核实授权 | 有价值的第二候选。GPU/内存、权重体积和 Windows 路径需实测。公开 README 未给出足以与其他模型同口径比较的结果，不宣称最优。 |

本机检测：Windows、Python 3.9.7、RTX 3060 Laptop 6 GiB；PATH 未发现 ffmpeg 或 uv。首版用项目内 `.venv` 和 CPU ONNX 验证，避免更改全局 Python。Python 3.9 是本机验证环境，不作为长期版本建议；后续迁移至独立 Python 3.10/3.11 环境，并隔离转录与 MCP 依赖。

## 基础库

| 库 | 最后提交 | 许可 | 用法 |
| --- | --- | --- | --- |
| [music21](https://github.com/cuthbertLab/music21) | 2026-09-21 | BSD-3-Clause（自带语料需分别看授权） | 复用音符、和弦、调性和符号分析；首版只处理用户/自建素材，不分发语料。 |
| [librosa](https://github.com/librosa/librosa) | 2026-09-21 | ISC | 音频重采样、节拍候选与 onset 特征。自由速度下不据单个 BPM 强行划小节。 |
| [pretty_midi](https://github.com/craffel/pretty-midi) | 2025-10-08 | MIT | 秒级 MIDI 读写、音符及控制器；独立于乐谱量化。 |
| [mido](https://github.com/mido/mido) | 2026-09-16 | MIT | MIDI 底层消息与后续 tempo map 校验。 |
| [madmom](https://github.com/CPJKU/madmom) | 2024-08-25 | 代码 BSD 风格，模型 CC-BY-NC-SA-4.0 | 暂缓。编译依赖及模型授权增加复杂度；pushed_at 较新但默认分支提交较旧。 |
| [Essentia](https://github.com/MTG/essentia) | 2026-09-21 | AGPL-3.0，另有授权方案 | 功能丰富；首版已有 librosa，暂不引入额外原生构建和授权边界。 |

## 影响实现的源码发现

- Basic Pitch 的 `note_events` 第四项是平均模型激活幅度，不是校准后的正确概率；其 MIDI velocity 由该幅度映射，也不是可靠的演奏力度测量。分别保存 `activation_score`、`confidence=null` 和 `velocity_source`，避免误导。
- Basic Pitch MIDI 默认 tempo 120 是文件编码参考，不是音频 BPM 检测。项目中保留秒级时间，tempo 未识别时为空。
- 上游 `model_frames_to_time` 含窗口偏移校正；若关联原始激活，复用此函数，不自己以固定帧率硬算。
- 谱面时间、物理按键结束时间、踏板下声音结束时间是不同概念；数据契约必须保存来源与未知项。

源码依据：[Basic Pitch note_creation.py](https://github.com/spotify/basic-pitch/blob/fa5997af0a8210982619003269994a1be25eddf3/basic_pitch/note_creation.py)、[依赖配置](https://github.com/spotify/basic-pitch/blob/fa5997af0a8210982619003269994a1be25eddf3/pyproject.toml)、[midi-composer 配置](https://github.com/voho/midi-composer-mcp/blob/06d3ac2f66de338633dcdbe758e52376ec77a652/pyproject.toml)、[madmom LICENSE](https://github.com/CPJKU/madmom/blob/27f032e8947204902c675e5e341a3faf5dc86dae/LICENSE)。

## 验证边界

元数据和文档调研不能替代录音评测。首版需真实运行 Basic Pitch；合成音频只验证链路和可计算指标，不能代表手机钢琴质量。模型默认选择需在带参考 MIDI 的钢琴录音及用户真实创意上比较：onset F1、offset F1（踏板定义一致）、漏音/多音、八度错误、运行时间、模型激活分布；评论另检查是否把不确定转录当成演奏错误。
