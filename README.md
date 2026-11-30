# Muse — 钢琴创作助手

> [!IMPORTANT]
> **下载可直接运行的 Muse r7 / Download Muse r7 for Windows x64**
> 
> [**Download the portable Windows demo (1.06 GB)**](https://github.com/timc1116/piano/releases/download/piano-team-windows-r7-nc/Piano-Team-Windows-x64-r7-NC.zip) · [Release notes and SHA-256](https://github.com/timc1116/piano/releases/tag/piano-team-windows-r7-nc) · [Course source code](https://github.com/timc1116/piano/tree/course/muse-dsa-source)
> 
> 下载后完整解压，再双击 **`Open Piano.vbs`**。请勿下载 GitHub 自动生成的 `Source code (zip)` 来运行演示。
> Extract the full archive and double-click **`Open Piano.vbs`**. No separate Python or MuseScore installation is needed. Non-commercial trial.

[English](README_EN.md) | [中文使用指南](使用指南.md) | [功能清册](FEATURES.md) | [技术与架构](docs/ARCHITECTURE.md)

Muse 是一个面向 Windows 的本地钢琴创作辅助程序。它把录音或 MIDI 转换为可审阅、可纠错、可保存和可比较的钢琴作品，并保留原始素材、源绑定关系、修改权限和版本历史。

当前包版本：**0.6.0rc1（release candidate）**。

> 软件会保留你的创作和原始素材，但不会把某个自动转录或候选模型输出自动当作音乐真值。和弦、旋律、踏板、节拍、可演奏性和候选质量仍需人工听辨。

## 主要功能

- 导入 M4A、MP3 和 WAV 录音。
- 使用本地 Basic Pitch 或可选的隔离 Transkun 环境进行钢琴转录。
- 在钢琴卷帘中查看、选择、移动、增删和修改音符。
- 桌面项目窗口采用一致的深色主题；全部编配、校正、核对和分析页面均可从左侧分类栏切换。
- 保存节拍网格、音符角色、编辑范围、片段锁定和单音锁定。
- 查看和弦、调性、节奏、动机、声部进行和旋律结构候选。
- 保存人工听辨问题、转录纠错、候选反馈和工作版本。
- 使用已验证的项目数据生成最多三个源绑定候选。
- 在原版、校正版和候选之间进行原始录音与 MIDI 对比。
- 导出 MIDI 和受支持的 notation-safe MusicXML。
- 为一个已保存作品保存独立乐器试验并做原钢琴保留编配。

## 当前状态

以下能力已经形成本地工程闭环：

- 音频解码、转录、分析和 MIDI 导出。
- `.piano` 项目、资产哈希、事务保存和版本恢复。
- 音符草稿、范围保护、源绑定和候选依赖组采用。
- 桌面钢琴卷帘、原始录音播放、MIDI 播放和候选比较。
- Basic Pitch 与 Transkun 后端契约。
- 人工标注和听辨状态。

以下部分仍未达到完整发布标准：

- 当前公开录音矩阵没有覆盖真实手机录音、踏板、rubato、故意错音和低质量环境的可靠准确率验证。
- 转录置信度不等于校准概率。
- 旋律、低音、声部和和声多为候选，不是确定标注。
- AI 候选只代表符号化提议，不代表经听验的通用音乐质量。
- 正式评论闭环、主动对话记忆和 MCP/Skill 包装尚未完成。
- 清洁 Windows 机器验收和跨作品音乐价值验收仍在进行或未通过。
- 音乐可演奏性、指法、踏板模型和出版级五线谱仍未完全验证。

详细状态请阅读 [FEATURES.md](FEATURES.md)、[v0.6 状态](docs/v0.6/STATUS.md)和 [已知限制](docs/VALIDATION.md)。

## 最快的普通用户使用方式

你不需要打开 PowerShell 或配置 API：

1. 安装或修复环境：双击 `安装或修复钢琴创作助手.vbs`。
2. 启动应用：双击 `启动钢琴创作助手.vbs`。
3. 在首页拖入一个 M4A、MP3 或 WAV 文件，或打开已有 `.piano` 项目。
4. 选择可用的本地转录后端并创建项目。
5. 播放原始录音和钢琴 MIDI。
6. 在卷帘中标记问题、校正音符或确认声部。
7. 保存编辑范围和锁定。
8. 生成候选、比较 A/B、保存反馈，然后采用或拒绝候选。
9. 导出 MIDI；当网格、声部和记谱信息足够时导出 MusicXML。

启动器会先执行离线本地诊断，不会联网、登录、加载模型或检查更新。

## 首次安装与修复

### 普通 Windows 安装

双击：

```text
安装或修复钢琴创作助手.vbs
```

安装入口会：

- 检查官方 Windows x86-64 CPython 3.9。
- 在项目目录创建或修复 `.venv`。
- 安装 `requirements.txt` 中声明的依赖。
- 不读取录音、不登录 ChatGPT、不上传作品。
- 不修改系统代理或自动下载其他 Python。

如果环境损坏，先双击：

```text
诊断钢琴创作助手.vbs
```

诊断报告会同时指出缺失模块、虚拟环境、启动入口、可用后端和常见修复建议。普通启动不需要诊断来加载模型。

### 开发者或维护者安装

打开 PowerShell，进入仓库根目录，然后运行：

```powershell
Set-ExecutionPolicy -Scope Process Bypass
.\scripts\install.ps1
```

安装脚本使用项目 `.venv`，不会将依赖安装到用户的系统 Python：

```powershell
.\.venv\Scripts\python.exe -m pip --version
.\.venv\Scripts\python.exe -m pip check
```

如果需要代理：

```powershell
.\scripts\install.ps1 -Proxy 'http://代理地址:端口'
```

代理参数只用于依赖安装，不会修改 Windows 系统代理。

## 安装和运行要求

| 项目 | 当前项目要求 |
|---|---|
| 操作系统 | Windows |
| 推荐架构 | x86-64 |
| 主环境 | CPython 3.9.7 |
| 桌面界面 | Tkinter |
| 音频解码 | FFmpeg + SoundFile |
| MIDI 与符号数据 | pretty_midi、mido |
| 乐理分析 | music21 |
| Basic Pitch | ONNX Runtime |
| 可选 Transkun | 独立 Python 3.11 + PyTorch CPU 环境 |
| 项目存储 | SQLite |
| 可选外部生成 | 官方 ChatGPT 套餐连接 |
| 测试 | pytest |

主环境的依赖列表位于 `requirements.txt`；开发工具位于 `requirements-dev.txt`；已验证依赖快照位于 `requirements-windows-py39.lock.txt`。

## 启动应用

### 图形启动

双击：

```text
启动钢琴创作助手.vbs
```

启动器会设置本机数据目录、运行离线诊断，并以隐藏命令窗口启动：

```text
.venv\Scripts\pythonw.exe -m piano_assistant review-ui
```

如果只安装了 `.venv\Scripts\python.exe`，启动入口会提示先运行安装修复，不会静默下载内容。

### 命令行启动桌面界面

```powershell
.\.venv\Scripts\python.exe -m piano_assistant review-ui
```

打开已有项目：

```powershell
.\.venv\Scripts\python.exe -m piano_assistant project-open '.\你的项目.piano'
```

## 导入和分析录音

列出注册后端：

```powershell
.\.venv\Scripts\python.exe -m piano_assistant backends
```

使用 Basic Pitch 分析：

```powershell
.\.venv\Scripts\python.exe -m piano_assistant analyze '.\你的录音.wav' --backend basic-pitch --out '.\work\first-analysis'
```

使用 Transkun：

```powershell
.\.venv\Scripts\python.exe -m piano_assistant analyze '.\你的录音.wav' --backend transkun --out '.\work\transkun-analysis'
```

支持：

- WAV
- MP3
- M4A
- 已有 MIDI / JSON 数据作为符号化输入

每次分析必须指定一个新的输出目录。原始输出不会被覆盖。

## 分析结果

一次分析通常会创建：

| 文件 | 内容 |
|---|---|
| `piece.json` | 音符、起止秒数、力度、踏板、来源、引擎和不确定性 |
| `analysis.json` | 结构化和弦、调性、节奏、动机、声部和乐句候选 |
| `transcription.mid` | 原始转录或导入数据的 MIDI |
| `report.md` | 面向人工阅读的计算报告 |
| `critique_context.md` | 提供给 AI 的证据与约束上下文 |
| `status.json` | running、complete、analysis_only 或 failed 状态 |

`report.md` 是确定性计算报告，不是已经完成的审美评论。

`critique_context.md` 也不是自动生成的音乐评价。它要求外部 AI 在引用证据前先识别转录不确定性，并明确说明哪些地方可以保留、哪些地方可以修改。

## 项目工作流

### 1. 创建项目

桌面导入会保存：

- 原始录音
- 解码或转录输入
- 初始 `piece.json`
- 初始 MIDI
- 录音到符号数据的显式绑定

项目使用 SQLite 存储资产、版本、修订号、工作头和历史。

### 2. 核对并纠错

在桌面卷帘中：

- 播放原始录音
- 播放钢琴 MIDI
- 框选或点击音符
- 保存问题标记
- 草拟音符增删改
- 保存一个原子纠错版本

直接编辑不会立即改写项目。草稿必须保存后才成为新版本。

### 3. 保存编辑范围和锁定

Strict 模式只允许选择范围内的完整音符改变。

Adjacent 模式允许更宽但明确的相邻范围。

Free 模式允许整个作品改变，但仍服从锁定和已有保护。

跨越选择边界的音符不会被自动截短。必须明确扩展范围来包含它的完整起止时间。

### 4. 确认声部角色

旋律、低音、内声部和左右手角色必须由用户根据听辨确认：

- 未确认最高音不会被当作旋律。
- 候选不会被自动提升为确认结果。
- 标签确认不会自动解锁或修改音符。
- 标签和锁定不会随普通 MIDI 导入恢复。

### 5. 比较和导出

项目可以导出：

- 工作版本 MIDI
- 历史版本 MIDI
- 候选 MIDI
- notation-safe MusicXML
- 原始资产副本

导出会检查可表示的音符、轨道和控制器，而不会静默伪造无法表示的数据。

## ChatGPT 候选生成

候选生成是可选功能。项目不会在普通启动或分析时发送录音或作品。

登录并查看套餐状态：

```powershell
.\.venv\Scripts\python.exe -m piano_assistant chatgpt login
.\.venv\Scripts\python.exe -m piano_assistant chatgpt status
.\.venv\Scripts\python.exe -m piano_assistant chatgpt models
```

测试连接：

```powershell
.\.venv\Scripts\python.exe -m piano_assistant chatgpt probe --model gpt-6.1-sol
```

只有明确触发候选生成时，程序才发送符号化请求。凭据保存在当前 Windows 用户的本地 DPAPI 加密目录，不应分享。

生成前请求会包含：

- 当前工作版本
- 可编辑范围
- 锁定音符
- 已确认角色
- 和弦与旋律证据
- 用户意图

候选必须通过独立校验，失败候选不会替换工作头。采用候选时，程序保存一个独立新版本，而不是覆盖历史。

退出登录：

```powershell
.\.venv\Scripts\python.exe -m piano_assistant chatgpt logout
```

## 常用底层命令

确认节拍和速度网格：

```powershell
.\.venv\Scripts\python.exe -m piano_assistant confirm-grid '.\work\piece.json' '.\examples\time-grid.json' --out '.\work\confirmed-grid'
```

保存音符角色：

```powershell
.\.venv\Scripts\python.exe -m piano_assistant annotate '.\work\piece.json' '.\plan.json' --out '.\work\annotated'
```

保存编辑约束：

```powershell
.\.venv\Scripts\python.exe -m piano_assistant constrain '.\work\piece.json' '.\constraints.json' --out '.\work\constrained'
```

修改音符：

```powershell
.\.venv\Scripts\python.exe -m piano_assistant revise '.\work\piece.json' '.\revision.json' --out '.\work\revised'
```

比较两个作品：

```powershell
.\.venv\Scripts\python.exe -m piano_assistant compare '.\work\original.json' '.\work\revised.json'
```

完整命令列表可运行：

```powershell
.\.venv\Scripts\python.exe -m piano_assistant --help
```

## 技术栈

| 层级 | 技术 |
|---|---|
| 应用语言 | Python |
| 桌面界面 | Tkinter / Tk |
| 音频解码 | FFmpeg、SoundFile、librosa |
| 基础转录 | Basic Pitch、ONNX Runtime |
| 可选钢琴转录 | Transkun、PyTorch、隔离虚拟环境 |
| MIDI | mido、pretty_midi |
| 乐理计算 | music21 |
| 项目存储 | SQLite |
| 结构化产物 | JSON / Markdown |
| 乐谱导出 | MusicXML |
| MIDI 播放 | Windows WinMM |
| 外部候选 | 官方 ChatGPT 套餐连接 |
| 测试 | pytest |
| Windows 入口 | VBScript 双击启动器与安装/诊断入口 |

核心模块位于 `piano_assistant/`：

- `audio.py`：音频解码。
- `backends/`：转录后端契约与适配器。
- `analysis.py`：确定性音乐分析入口。
- `harmonic_windows.py`：局部和弦窗口。
- `functional_harmony.py`：功能和声候选。
- `voice_leading.py`：声部进行候选。
- `melodic_structure.py`：旋律和动机结构。
- `project_store.py`：项目资产、版本和事务。
- `revision.py` 与 `correction.py`：音符派生版本。
- `candidate_provider.py` 与 `candidate_store.py`：候选请求、校验和采用。
- `midi_output.py` 与 `midi_io.py`：MIDI 播放、导入和导出。
- `musicxml_io.py`：notation-safe MusicXML。
- `__main__.py`：命令行入口。

## 测试与开发验证

运行主测试目录：

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests
```

不要把仓库根目录直接交给 pytest。该目录包含历史证据快照，其中可能含旧测试副本和旧环境代码。

运行常用诊断：

```powershell
.\.venv\Scripts\python.exe -m piano_assistant backends
.\.venv\Scripts\python.exe -m piano_assistant desktop-diagnostics --out '.\work\diagnostics.txt'
.\.venv\Scripts\python.exe -m pip check
```

完整验证记录位于 [docs/VALIDATION.md](docs/VALIDATION.md)、[迭代记录](docs/iterations/)和 [契约文档](docs/)。

## 数据位置与隐私

普通启动、分析、项目编辑、播放和导出都可以在本机完成。

- 项目和录音不会自动上传。
- 本地转录模型不会发送作品到外部服务。
- Optional ChatGPT 候选只会发送已记录的符号化请求，且需要明确触发。
- Windows 当前用户凭据使用 DPAPI 加密保存。
- 项目、录音、模型环境、缓存和凭据不应提交到 Git。

卸载入口不会删除项目或导入素材。只移除程序目录不会自动删除 `%LOCALAPPDATA%\PianoAssistant` 下的数据。

## 已知限制

- 真实钢琴录音的转录准确率和置信度未统一人工标注评估。
- 梅奏、踏板、rubato、装饰音和重叠音仍可能被误识别。
- 人为弹错一音不会自动区别于低质量转录。
- 和弦候选不保证调性、功能和声或节拍准确。
- 最高音不等于旋律。
- 当前版本不证明候选一定更好听。
- AI 候选不保证可演奏、指法合理或没有浑浊低音。
- MIDI 固定时间编码不恢复原始确认网格和所有控制器语义。
- Transkun 和 Basic Pitch 不是同口径真实数据准确率证明。
- MCP、完整对话式修改和跨作品审美泛化仍待实现。

## 延伸文档

- [英文 README](README_EN.md)
- [中文使用指南](使用指南.md)
- [功能清单](FEATURES.md)
- [架构说明](docs/ARCHITECTURE.md)
- [后端契约](docs/BACKEND_CONTRACT.md)
- [验证记录](docs/VALIDATION.md)
- [v0.6 状态](docs/v0.6/STATUS.md)
- [项目路线图](ROADMAP.md)
