# 钢琴创作助手

[教师版 · 项目与三步演示](README-教师版.md)

**启动工作区**　安装后双击项目根目录的 `Piano 钢琴工作区.vbs`。[Windows 安装、DuET 配置与乐谱导出](docs/WINDOWS_WORKSPACE.md)

**中文** | **[English](README_EN.md)**

英文文档：**[简洁功能清单](FEATURES.md)** · **[使用指南](USER_GUIDE.md)**

高潮编配当前待听验：**R1 单弦乐乐句修复**。用户未确认候选和声，仅授权约33秒顶点试听；保留原钢琴，提供同音源 A/B/C/D 对照、实际输入计划及可回读MIDI。[本轮修改、试听与限制](docs/CLIMAX_REPAIR_R1.md)。未验收前不扩展其他乐器。

2026-11-01 新增 **高潮多乐器编配 V1 本地规则原型**：原录音核对窗口的新页支持选高潮范围、独立添轨、原卷帘编辑、静音/音量、撤销/保留旧版本、多轨 MIDI 回读和响度匹配 A/B。不是成熟 AI 编配，音乐听验及商业分发仍待完成。[使用、选型、许可与验证](docs/CLIMAX_V1.md)。

English documentation: **[README](README_EN.md)** · **[Feature List](FEATURES.md)** · **[User Guide](USER_GUIDE.md)**

中文文档：**[使用指南](使用指南.md)**

本地分析钢琴创意，保留音符来源、不确定性和作品版本。默认保持风格中性，根据录音判断。

当前包版本为 **0.6.0rc1（发布候选）**：Windows 桌面已打通音频导入、可选 Basic Pitch / Transkun 转录、音符校正与保护、分析、AI 三候选、A/B 试听、反馈再生成、整版或依赖组采用、历史恢复、MIDI 与 MusicXML 导出。复杂钢琴转录仍须人工核对；发布候选不等于清洁机验收通过。

v0.6阶段3-A/B/C已有本地项目归档、音符纠错、范围与片段锁、独立核对状态及Windows桌面试听入口。原录音/初始JSON/MIDI保留原始字节；用户听辨、真实AI候选和产品验收尚未完成。详见[项目保存契约](docs/v0.6/PROJECT_STORE_CONTRACT.md)及[核对与试听说明](docs/v0.6/LISTENING_REVIEW_CONTRACT.md)。

日常使用请打开 `Piano 钢琴工作区.vbs`。旧版入口为 `启动钢琴创作助手.vbs`。以下说明适用于旧版。启动器先做纯本机安装检查，再隐藏命令窗口打开应用；不会联网、加载模型、刷新账号或检查在线更新。首页可以打开已有 `.piano`，也可以拖入或选择 M4A、MP3、WAV 录音，选择本机实际可用的 Basic Pitch / Transkun，后台转录并创建项目；成功后自动进入核对窗口。界面有进度、取消和错误状态，失败或取消不会留下可打开的半成品项目。

首次安装或环境损坏时双击 `安装或修复钢琴创作助手.vbs`。它会先明确说明需要下载Python依赖并取得确认，只修改本目录的`.venv`，不读取作品、不登录账号，也不更新程序代码。`诊断钢琴创作助手.vbs`可随时生成并打开中英双语离线报告；首页也有“检查本机安装”。程序更新只通过人工取得并替换完整发布包，没有后台更新器或静默下载。

项目窗口的“ChatGPT 账号”页签可查看套餐登录状态、登录/重新授权、退出和检查可用模型；“分析与报告”页签可直接查看分为计算结果、候选、不确定性、人工确认的摘要及完整原始报告。账号动作和长任务在后台运行；查看报告或管理账号不会清除未保存音符草稿。模型检查不调用模型，不发送作品或测试提示。候选说明页可保存具体试听反馈、用反馈准备下一批、采用整个候选，或对每个完整依赖组作接受／拒绝决定；采用是独立原子事务，不是历史恢复。问题标记可设为已解决、重新打开或删除，并以新项目版本原子保存；旧历史仍保留。

以下命令仅供开发和故障排查；普通使用不需要打开 PowerShell：

```powershell
.\.venv\Scripts\python.exe -m piano_assistant review-ui
```

首页的拖放区按 SHA256 把素材登记到 Git 忽略的 `work/user-samples`，重复文件复用已有副本；首批完整建档支持 M4A、MP3、WAV。MID/MIDI 当前只登记并明确提示尚未开放桌面建档，不会假装转录。整个导入链路不调用模型、不上传或公开分发。

选择秒数范围，分别听原手机录音和统一钢琴MIDI；先保存Strict范围，再选音符增删改。支持保护锁、历史恢复和跳过核对。局部边界余响、Windows设备与核对状态限制见上述说明。

窗口右上角的 `中文 / English` 可即时切换界面语言，沿用原有排版，并在下次打开时记住选择。语言偏好仅保存在本机 `.cache/review-ui.json`；切换不修改项目、选区或用户输入。候选理由、问题描述等已有内容保留原文，系统文件对话框的确认按钮语言由 Windows 决定。

### ChatGPT 套餐连接（v0.6 4-A）

本机已验证官方套餐授权与推理连接，4-B已在两份真实录音项目副本中各生成三个候选并验证MIDI及播放接口，详见文末三候选说明。无另行计费 API 回退。可选依赖见 `requirements-chatgpt-auth.txt`，本机已安装。

```powershell
.\.venv\Scripts\python.exe -m piano_assistant chatgpt login
.\.venv\Scripts\python.exe -m piano_assistant chatgpt models
.\.venv\Scripts\python.exe -m piano_assistant chatgpt probe --model gpt-6.1-sol
```

已有有效授权无需再次登录；模型须以本账户列表为准。`probe`会消耗套餐额度；本机最后一次短测试为23 token，不代表生成音乐的用量。需要代理时追加 `--proxy <实际HTTP CONNECT地址>`。`chatgpt status`检查本地登录记录（不是在线资格验证），`chatgpt logout`清除本地会话并尝试远端撤销；远端撤销未确认时按提示在ChatGPT设置断开。

凭据由Windows当前用户加密，保存在已排除Git的 `work/.chatgpt-auth`，不要分享该目录。当前窗口已支持钢琴卷帘定位/框选和AI候选试听；音乐效果仍待实际听验。

**0.2-A/B/C/D 已完成**：后端契约、独立 Transkun 环境、统一对比和质量提示。默认保留 Basic Pitch：本机短合成样本完整 CLI 约 8.4–9.8 秒，Transkun 约 36.0–38.7 秒；Transkun 合成和弦/琶音更好，但单旋律/短片段漏音，真实录音无参考准确率。需钢琴专用候选或踏板输出时可显式选择 Transkun。详细选择依据见 [0.2-D](docs/iterations/0.2-D.md)。

```powershell
.\.venv\Scripts\python.exe -m piano_assistant backends
.\.venv\Scripts\python.exe -m piano_assistant analyze '你的录音.wav' --backend basic-pitch --out work/selected-backend
```

Basic Pitch 与 Transkun 2.0.1 的短样本链路已验证，默认仍为 Basic Pitch。`backends` 列表展示能力而非安装检测。未知后端或推理失败不静默回退；MIDI/JSON 不适用 `--backend`。契约见 [BACKEND_CONTRACT.md](docs/BACKEND_CONTRACT.md)，资源与验证记录见 [0.2-B](docs/iterations/0.2-B.md)。

Transkun 使用独立 `.venv-transkun` / Python 3.11.13 / PyTorch 2.5.1 CPU，原 `.venv` 保留。安装前需项目内 `.tools/bin/uv.exe`（本机 0.8.22）；固定 `ncls==0.0.68` 使用官方 Windows wheel，避免 0.0.70 源码编译。完整依赖快照为 `requirements-transkun-windows-py311.lock.txt`，安装器使用它约束版本。需要代理时给安装命令追加 `--proxy <HTTP CONNECT 地址>`。

```powershell
.\.venv\Scripts\python.exe scripts/install_transkun.py
.\.venv\Scripts\python.exe -m piano_assistant analyze examples/fixtures/block_chords.wav --backend transkun --out work/my-transkun-trial
.\.venv\Scripts\python.exe scripts/verify_transkun_trial.py work/my-transkun-trial
```

13 秒样本首次 CPU 推理约 82 秒、峰值内存约 1.37 GiB，输出 15 音符；不是准确率结论。实际模型没有在此样本预测 CC64，非空踏板映射通过构造事件测试；真实踏板准确率、长音频和 GPU 尚未验证。权重来自固定官方包，来源/hash/包内 MIT 许可已存档；未发现单独权重许可，本项目不分发权重。

## 最简单的使用方式

在本项目中向 AI 提供录音路径，说：

> 分析这段创意，先不要大改。先核对转录，告诉我哪些地方值得保留、哪些地方可以改善，并给三个方案。

旧版用户打开 `启动钢琴创作助手.vbs`，在首页拖入录音、选择转录方式并创建项目；进入项目后可试听、核对、编辑、生成和比较候选。下面的命令仅用于开发者复现底层分析，不是普通用户步骤。

开发者后备入口：

```powershell
.\.venv\Scripts\python.exe -m piano_assistant analyze '你的录音.m4a' --out 'work/my-idea-v1'
```

支持 WAV、MP3、M4A（经随依赖安装的 FFmpeg 解码），以及 MIDI 和先前的 `piece.json`。输出目录必须不存在，以保护已有分析。失败目录保留 `status.json`，重试请换新目录。

让 AI 读取输出目录的 `critique_context.md` 并结合原录音提供评论。此文件包含完整证据和评论要求；`report.md` 只是计算报告，不能冒充已经完成的审美评论。命令本身不调用付费模型 API，也不会上传原录音。

## 安装与复现

已验证环境：Windows、CPython 3.9.7、CPU ONNX；Transkun 已隔离到 Python 3.11.13。Python 3.9 是当前机器的既有环境，不是长期部署版本建议；其他系统/版本尚未验证。music21 9.1 无法安装到当前 Python，因此基线使用 8.3.0。

普通用户双击 `安装或修复钢琴创作助手.vbs`；下面命令仅供开发与故障排查：

```powershell
./scripts/install.ps1
# 若系统代理被错误识别为 HTTPS 代理，可显式传入实际 HTTP 代理地址：
./scripts/install.ps1 -Proxy 'http://你的代理地址:端口'
```

安装脚本只使用项目虚拟环境，不更改系统代理配置。若旧 pip 在升级前报 `check_hostname requires server_hostname`，使用 `-Proxy` 显式指定 HTTP CONNECT 代理。首次安装下载依赖，之后分析可离线进行。`requirements.txt` 固定运行时直接依赖；运行时完整快照为 `requirements-windows-py39.lock.txt`。测试工具单独位于`requirements-dev.txt`，不会随普通用户安装。

Windows 发布入口要求官方 Windows x86-64 CPython 3.9，并会实际核对版本、64 位和 CPython 实现；缺失时只给出指引，不会自动下载 Python。发布入口把项目、素材、加密凭据和缓存放在 `%LOCALAPPDATA%\PianoAssistant`。更新时旧发布目录内的数据只会复制并校验，旧副本不会删除；不同项目/素材/凭据绝不覆盖。双击`卸载或清理钢琴创作助手.vbs`可查看卸载路径，或分别清缓存、清除凭据；它不会删除项目或导入素材。删除程序目录默认保留独立数据根。完整规则见 `docs/v0.6/WINDOWS_DATA_MIGRATION_CONTRACT.md`。

维护者可运行`scripts/build-windows-release.ps1`生成白名单Windows源码引导包。包内含启动、诊断、安装修复、卸载清理四个双击入口、应用源码、依赖清单和用户指南，不含`.venv`、模型、凭据、`work/`素材/项目、缓存或Git历史；发布契约见[Windows启动与发布契约](docs/v0.6/WINDOWS_RELEASE_CONTRACT.md)。

## 输出文件

| 文件 | 含义 |
| --- | --- |
| `piece.json` | 秒级音符、稳定 ID、源文件 hash、引擎参数、置信度未知项、版本 |
| `analysis.json` | 局部和弦/调性候选、外声部线索、重复模式、需核对的音符 |
| `transcription.mid` | 原始转录或导入 MIDI 的音符与 CC64 导出 |
| `report.md` | 人可读的计算报告 |
| `critique_context.md` | 提供给 AI 的完整证据包与创作评论约束 |
| `decoded.wav` / `model_outputs.npz` | 音频流程的解码结果与原始模型输出 |
| `status.json` | 运行状态；创作评论是否仍待 Agent 完成 |

音符 `activation_score` 是模型证据，不是准确率；`confidence=null` 表示未校准。Basic Pitch 力度为激活代理，Transkun 为模型预测。导出的 120 BPM 只是保证秒级时间的编码参考，不代表音频速度；不自动补入未知的 4/4 拍号。MIDI 导入的拍号仅视为源文件元数据。输出保留音符时间与 CC64，未承诺完整保留所有 MIDI 消息或原始 tempo map。

## 质量核对提示（0.2-D）

`analysis.json` 中的 `quality_review` 保存规则版本、阈值与适用状态；`review_flags` 保存秒级范围、音符 ID、实际触发依据和未知置信度。人可读报告及 Agent 上下文同时显示提示，不改变原音符或 MIDI。

| 提示 | 规则 0.2-D.1 | 核对限制 |
| --- | --- | --- |
| 疑似重复音 | 同轨/音色/音高，起音差 ≤30 ms，重叠 ≥较短音的 80% | 有意叠奏也可能触发 |
| 可能残响堆叠 | Basic Pitch 音符持续 ≥2 秒，并跨越 ≥3 组后续起音（80 ms 分组） | 长音和踏板也可能合理，不能自动截短 |
| 高起音密度 | 同轨/音色的 1 秒半开窗口内 ≥25 个起音 | 快速琶音、装饰音、密集和弦不一定有问题；非可演奏性认证 |
| 较低模型激活 | 已有 activation_score <0.5 | 延续旧提示，不是错误概率 |

新增三类规则仅用于原版音频音符，MIDI、未知来源和派生修改版标记不适用；低激活仍复述已有字段。密度逐起音扫描，命中后跳到该窗口末尾，避免重叠提示；末尾不足 1 秒不缩短分母。没有音符会提示核对录音。

阈值未经真实录音校准。对 C 阶段 22 份保存转录复查，新增三类规则均未触发，只有原有低激活提示；触发与边界由构造用例验证。这些规则覆盖有限，不能检测全部多音、漏音或真实残响，未触发不代表转录准确。旧分析文件需重新分析保存的 piece.json 才会包含新字段，无须重跑转录：

```powershell
.\.venv\Scripts\python.exe -m piano_assistant analyze work/my-idea-v1/piece.json --out work/my-idea-quality
```

## 局部修改与对比

### 确认速度、拍号与弱起（0.3-A）

用户确认的网格可另存到作品，无须重转录或改动原始音符秒数。复制并按用户确认内容填写 `examples/time-grid.json`，然后运行：

```powershell
.\.venv\Scripts\python.exe -m piano_assistant confirm-grid work/my-idea-v1/piece.json my-grid.json --out work/my-idea-grid
```

示例配置只用于演示，不能直接视为录音的真实速度。支持分段变速、完整小节边界上的拍号切换、网格原点和弱起；拍号未知时使用空 `meter_map`，不补4/4。秒↔拍↔小节内拍的 Python API、字段单位、边界容差见 [时间网格契约](docs/TIME_GRID_CONTRACT.md)。

输出包括带父版本的 `piece.json`、`analysis.json`、报告、`revised.mid` 和 `comparison.json`。网格存在JSON中，MIDI仍以120 BPM编码原始秒数；重新导入MIDI不恢复确认网格。`compare` 用 `time_grid_change` 单独显示网格差异。已有独立节拍候选与确认网格下的批量定位；候选不能自动确认。

### 标注声部、左右手与持久化锁定（0.4-A）

用户可为指定音符设置旋律、低音、内声部及左右手标签；各标签区分未知、候选与用户确认。标签确认与锁定独立，锁定后跨保存、重读和后续修改持续生效。按用户明确意见填写标注计划：

```json
{
  "version": "1",
  "status": "user_confirmed",
  "updates": [
    {"note_id": "n000003", "role": {"value": "melody", "status": "user_confirmed"}, "locked": true}
  ]
}
```

```powershell
.\.venv\Scripts\python.exe -m piano_assistant annotate work/my-idea-v1/piece.json labels.json --out work/my-idea-labeled
```

请替换为实际音符ID；示例不代表对录音的确认。后续编辑使用新目录的piece.json。解锁需另一次annotate明确设置`locked:false`，省略字段保留原值。未锁定音符修改音高或时间后，其已有标签退回候选；仅改力度保留标签确认。标签与锁只存在JSON中，重新导入MIDI不恢复。完整字段、旧数据兼容与边界见[标注契约](docs/ANNOTATION_CONTRACT.md)。

### 声部连续性候选（0.4-B）

读取已保存作品，生成连续音符线条、歧义证据及待核对标注草稿：

```powershell
.\.venv\Scripts\python.exe -m piano_assistant estimate-voices work/my-idea-v1/piece.json --out work/voice-review
```

输出`voice_candidates.json`、`report.md`和`annotation_plan.draft.json`；重新`analyze`也会在分析、报告和Agent上下文中显示候选。候选不会改动作品、已有标签、锁或MIDI，不重转录。

连续性启发式使用相邻可接起音组、音程与时间间隙；竞争连接和交叉保持歧义。无确认锚点时，多声部角色与左右手保持未知；单一连续线条可提示旋律候选，但仍需核对。用户确认标签可为同线条提供候选依据，不从最高音或音区直接判定旋律/手。

草稿只建议未锁音符的未知维度，已有候选与确认标签均保留。草稿顶层`status=candidate`，直接交给`annotate`会拒绝；必须核对同一源作品版本，并按用户明确意见另存计划后提交，空草稿不能提交。详细阈值、确认步骤及限制见[声部候选契约](docs/VOICE_CANDIDATES.md)。未经真实录音准确率验证，不代表可靠自动声部识别。

### 保留声部与限定修改范围（0.4-C）

“保留旋律/低音”先核对全曲role标签，未知或候选会拒绝保存；确认后固定受保护音符ID。“只改某段”使用秒级起止，修改前后的完整音符都须包含在范围内。普通锁仍独立生效。

按用户明确意见生成绑定当前作品指纹的完整计划（字段和Python示例见[约束契约](docs/CONSTRAINT_CONTRACT.md)），再保存约束：

```powershell
.\.venv\Scripts\python.exe -m piano_assistant constrain work/my-idea-labeled/piece.json constraints-plan.json --out work/my-idea-constrained
.\.venv\Scripts\python.exe -m piano_assistant revise work/my-idea-constrained/piece.json plan.json --out work/my-idea-revised
```

后续必须使用最新子版本piece.json。保护不会因更正标签、网格或清空普通锁列表而解除；替换或清除须另一次明确constrain操作。约束仅存在JSON中，MIDI重导入不恢复；小节范围需已确认网格换算，当前接口仅收秒数。Agent负责意图转计划，程序不直接解析自然语言。

### 修改音符

v0.6 阶段3-B：`revise` 计划现在必须包含当前 `source_reference(piece)`，缺失、过期或未知字段都会拒绝。旧计划须先核对当前作品再重新绑定，不能直接重放。`correct` 提供转录纠错的新增、删除及音高/时间/力度更新。两者共享范围与锁定验证。

用 `protect <piece.json> <policy.json> --out <新目录>` 保存 Strict/Adjacent/Free、明确选区、实际允许范围、跨界音符授权、单音和片段锁；托管项目用 `project-protect <project.piano> <policy.json> --expected-revision <当前revision>`。配置及限制见 [保护契约](docs/v0.6/PROTECTION_CONTRACT.md)。锁定音的声部/手标签须先通过独立操作解除对应锁再修改。

所有 MIDI 导出均预检同轨同音重叠和过短音符。无法安全导出时，`analyze` 保留 JSON 与分析，状态为 `analysis_only`、`midi.state=unavailable`，并报告原因；不能作为可试听候选。`correct/revise/project-*` 编辑保存须能安全导出，否则拒绝。不会自动截短音符。

MusicXML N1-B 支持确认 tempo/meter 变化、跨小节 ties，以及通过 `confirm-notation-voices` / `project-confirm-notation-voices` 明确保存的多音乐声部；逐音手别、精确记谱位置和无CC64仍是硬前提，未知信息不会补猜或量化。MuseScore 只用于开发期独立渲染 QA，不捆绑、不调用，也不是成品依赖；内置五线谱查看器仍是后续能力。详见 [MusicXML契约](docs/v0.6/MUSICXML_CONTRACT.md)。

音符拆分段和休止符必须能精确写成标准MusicXML `type`及最多三附点；当前不伪造tuplet。无法精确表示时导出会在创建文件前拒绝。不同已确认音乐声部保持独立；只有同一声部且起止完全相同的音才写成一个和弦。

通过 `plan.json` 明确指定音符 ID、锁定音符和改动字段：

```json
{
  "locked_note_ids": ["n000003"],
  "source": {"piece_id": "实际作品ID", "version_id": "当前版本ID", "sha256": "source_reference生成的完整内容指纹"},
  "edits": [{"note_id": "n000001", "set": {"pitch": 64}}]
}
```

```powershell
.\.venv\Scripts\python.exe -m piano_assistant revise work/my-idea-v1/piece.json plan.json --out work/my-idea-v2
.\.venv\Scripts\python.exe -m piano_assistant compare work/my-idea-v1/piece.json work/my-idea-v2/piece.json
```

生成派生 `piece.json`、`revised.mid` 与 `comparison.json`，不重跑转录，不修改原版。revise支持已有音符的音高、起止和力度编辑；增删转录音符使用correct。不支持自动延长作品、自动声部识别或可演奏性认证。锁定以明确 ID 为准，不能把最高音自动等同于旋律。已有持久化锁与本次locked_note_ids取并集；本次新增锁在成功修改后也会保存，空列表不能解除已有锁。compare通过annotations_change单独报告标注和锁定变化，已保存选区时每项音符差异包含outside_selection。

## 已生成的示例

- [首个音频分析](examples/first_audio_run/report.md)：自制柱式和弦音频转录，暴露额外音符问题。
- [参考 MIDI 分析](examples/midi_reference/report.md)：已知 C → Am → F → G，16 个音符。
- [Agent 创作评论](examples/CRITIQUE.md)：保留轮廓与三个具体方向，明确左右手音符和限制。
- [原版 MIDI](examples/midi_reference/transcription.mid)、[方案 A](examples/suggestion_A/revised.mid)、[方案 B](examples/suggestion_B/revised.mid)、[方案 C](examples/suggestion_C/revised.mid)。可导入 DAW 或 MIDI 播放器比较。

方案来自已知参考 MIDI，不是对不可靠音频转录自动“纠错”。它们展示约束修改能力，不代表已经实现通用重配和声引擎。

## 验证

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe scripts/make_fixtures.py
.\.venv\Scripts\python.exe scripts/benchmark.py --out work/new-benchmark
```

完整结果见 [VALIDATION.md](docs/VALIDATION.md)。十类合成音频的音符起点 F1 从约 0.604 到 1.000；这些不是手机钢琴录音的准确率。公开独奏钢琴样本只做链路测试，没有参考 MIDI，不能报告准确率。

两个后端的统一评测使用独立 CLI 进程逐项计时，并保存可恢复的结果：

```powershell
.\.venv\Scripts\python.exe scripts/compare_backends.py --out work/new-comparison
.\.venv\Scripts\python.exe scripts/report_backend_comparison.py work/new-comparison
.\.venv\Scripts\python.exe scripts/verify_backend_comparison.py work/new-comparison
```

需要两个后端环境、现有 fixtures 和本地 `work/external/pistachio-15s.wav`，后者来源及使用限制见 VALIDATION。每项结果原子保存；在输出根创建 `STOP` 文件会在当前项结束后暂停，移除后加 `--resume` 继续。恢复前确认旧进程已结束；输入 hash 变化或未记录的残留输出会拒绝恢复，避免覆盖证据。`--max-jobs N` 可限制本次任务数。失败项保留结果，不自动重试。合成 offset/踏板指标和无参考真实录音准确率不计算。

## 节拍与速度候选（0.3-B）

```powershell
.\.venv\Scripts\python.exe -m piano_assistant estimate-grid '你的录音.wav' --out work/beat-review
```

生成独立候选JSON和核对报告，提供半速/跟踪速度/倍速、3/4、3/8、6/8、2/4、4/4及第一拍相位替代。固定网格遇到rubato可拒判，同时在拍点稳定时给出跟随演奏的探索候选。候选不修改音符，也不自动确认拍号、弱起或网格。桌面“节拍与拍号”页签可离线识别、切换候选、试听强弱拍并由用户确认保存；方法、限制见 [节拍候选说明](docs/BEAT_CANDIDATES.md)。

用户确认全曲统一6/8且已标记旋律后，同页“自动修整 hesitation”会把完整和弦/起音组按一个恒速网格校正：90ms内同次和弦攻击落在同一节点，当前作品的未确认伴奏只落八分正拍；旋律保持已得到较好反馈的上一版，只对修整后发生碰撞的短间隔同音hesitation缩短前音并保留后音。结果先进入音符草稿，不自动保存；明确转拍或变速须先分段确认。详见[hesitation修整契约](docs/v0.6/HESITATION_REPAIR_CONTRACT.md)。

## 休止候选、密度与小节定位（0.3-C）

重新分析保存的 piece.json 即可生成新字段，无须重转录。analysis.json 的 rhythm 保存音符定位、全体音符区间并集的空隙，以及固定2秒窗口的音符/不同起音时刻密度。报告同步展示休止候选和密度。

仅用户确认且拍号已知的网格提供小节位置；其他情况继续使用秒数。segments.measure 是起点小节，不表示整个片段。弱起为第0小节，区间右端不含。网格修正后位置重新计算，原作品和原MIDI时间不变。本版不提供量化操作。

音符空隙不等于可听静音或谱面休止；踏板余响未建模，密度也不代表复杂度或质量。完整字段见 [节奏定位契约](docs/RHYTHM_CONTRACT.md)，验证见 [0.3-C](docs/iterations/0.3-C.md)。

## 和声窗口与竞争解释（0.5-A）

读取保存的作品即可分析琶音、转位与扩展音，无须重新转录：

```powershell
.\.venv\Scripts\python.exe -m piano_assistant analyze work/my-idea-constrained/piece.json --out work/harmony-review
```

`analysis.json`新增`harmony`，报告与Agent上下文同步提供0.6秒、1.2秒两种起音聚合假设。分别列出新起音、持续音、踏板可能延续的音，不自动选定唯一切分。原局部和弦候选继续保留。

显式词汇包含三和弦、转位/斜线低音、七和弦及部分扩展和弦；每个候选列支持音符与未解释音符。例如C/E/G/D可保留Cadd9与C三和弦加待解释D，不能据此把D当作错音。低音是证据集合最低音，不等于已确认低音声部；缺音、无根音及未覆盖的和弦可保持未知。相邻窗口的和声变化也只是候选。

作品事件、网格、标签、锁、意图约束及MIDI不改。阈值与踏板声学未做真实录音校准；方法、字段、词汇与边界见[和声契约](docs/HARMONY_CONTRACT.md)。

## 后续工作

0.5-B功能和声候选已验收。重新分析保存的piece.json即可得到`functional_harmony`：局部调性证据通过门槛后提供副属、借用、半音连接和张力解决候选，保持未知与多种调性，不用key相关系数当正确率。半音/解决仅是音级证据，不确认声部移动。原事件、网格、标签、锁、约束不变；方法和限制见[功能和声契约](docs/FUNCTIONAL_HARMONY_CONTRACT.md)。

0.5-C声部进行已验收。重新分析已有piece.json得到`voice_leading`：分别保存确认角色条件与连续性候选的音符配对、共同音高/半音/跳进及双线运动。角色不等于唯一声部身份，交叉和同音边界保持未知；半音层面平行不代表所有谱面平行，歧义与原事件均保留。详见[声部进行契约](docs/VOICE_LEADING_CONTRACT.md)。

0.5-D新增只读`melodic_structure`：在无歧义连续性线条条件下给出轮廓、半音音程、3/4/6音片段的原样/移调/节奏变化关系及严格半音模进候选。节奏包含起音间隔及末音在内的每音时长，区分确认网格拍数和实际秒数；跨线条相似不等于同一声部，未知角色不自动称旋律。旧`motif_candidates`仍只是最高音提示。支持拍号下检查弱位起音延续跨主拍的切分条件，网格不足保持未知；乐句/段落仅由音符空隙提出，不强制verse/chorus。搜索/报告上限及全部限制见[旋律结构契约](docs/MELODIC_STRUCTURE_CONTRACT.md)。

可重新分析保存的作品，无需重新转录（输出目录须不存在）：

```powershell
.\.venv\Scripts\python.exe -m piano_assistant analyze <piece.json> --out <新目录>
```

逐版本历史见 [ROADMAP.md](ROADMAP.md)，当前发布候选状态见 [v0.6实施状态](docs/v0.6/STATUS.md)。0.5-A/B/C/D是历史基础；现有0.6.0rc1已在其上完成桌面导入、纠错保护、真实Provider三候选、试听反馈与采用、MusicXML、音乐声部、指法候选及发布诊断等后续阶段。真实转录准确率、跨作品音乐价值与清洁Windows验收仍须分别按证据完成，不能由自动化回归替代。
# MIDI 可视化核对（2026-10-17）

旧版用户打开 `启动钢琴创作助手.vbs`，可打开已有 `.piano`，也可从 M4A/MP3/WAV 在首页转录并建档。音符图支持放大/缩小、左右平移、点击选音和拖框选片段；保存编辑范围后，可拖动音符改音高/起音、拖动下方力度条改velocity，或右键精确填写音高、起止和力度。所有增删改先进入内存草稿，可连续调整和试听；点击“保存全部修改”后才把净变化合并为一个原子校正版本并重新分析。放弃草稿会恢复保存版本，涉及其他项目操作时会先提示保存、放弃或取消。问题标记可保存、跳转、设为已解决、重开或删除；“确认声部角色”页签保存用户听辨的旋律、低音或内声部；“节拍与拍号”页签在本机识别替代候选并叠加高低点击试听，只有用户点击保存才建立网格版本。这些标记和确认操作均不自动修改音符。详见 `docs/v0.6/PIANO_ROLL_CONTRACT.md`、`docs/v0.6/DESKTOP_IMPORT_CONTRACT.md` 与 [节拍候选说明](docs/BEAT_CANDIDATES.md)。
# v0.6 三候选入口（4-B 工程验证完成）

已保存明确编辑范围的 `.piano` 项目可通过 `project-generate` 请求三个候选，使用现有 ChatGPT 套餐授权。该操作会将音符、分析摘要、范围/锁定和创作意图发送至 OpenAI；原始录音留在本地。候选独立保存，不自动替换工作版本。两份真实项目副本各三个候选已通过生成、保护、MIDI重读与GS播放接口验证；音乐效果仍待用户试听。

```powershell
.venv/Scripts/python.exe -m piano_assistant project-open <项目.piano>
.venv/Scripts/python.exe -m piano_assistant project-generate <项目.piano> --expected-revision <上一步revision> --intent "保留动机，优化伴奏连接" --out <新的证据目录>
.venv/Scripts/python.exe -m piano_assistant review-ui <项目.piano>
```

核对窗口的版本列表可选 `candidate-` 版本，在“候选修改说明”页看实际变化，并试听/导出。可在同页为当前选区保存具体听感、准备下一批要求，或原子采用整个候选。也可在分组列表选择要接受的完整依赖组；未选组会明确拒绝，全部决定一次提交。接受真子集会建立新的 `group-adoption-*` 工作版本，全拒绝只记录决定、不移动工作头。两条采用路径都重新校验父版、revision、source、全部依赖组、范围、锁、路由和 MIDI；候选、父版、反馈与历史保留。反馈准备本身不联网，真正再生成前会重新确认本次外传。请求失败、部分候选不合法或约束无解会保留真实状态，不能当作三个成功版本。详见 [候选契约](docs/v0.6/CANDIDATE_CONTRACT.md)、[UI-U3契约](docs/v0.6/UI_U3_CONTRACT.md)与[分组决定契约](docs/v0.6/CANDIDATE_GROUP_ADOPTION_CONTRACT.md)。
