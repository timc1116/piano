# 高潮多乐器编配 V1（本地规则原型）

2026-11-01。用户最新“实现第一版”要求覆盖此前只推进 MI-A1 契约的微任务范围。工程链路已实现，音乐听验、清洁机和商业分发审计尚未完成。没有训练模型、上传音乐、购买服务、发布或部署。

## 使用

在原来的录音核对窗口打开“高潮多乐器编配”页：

1. 在主时间轴选范围，再点“使用主时间轴选区”，或直接填高潮起止秒数。范围是可修改的人为决定，不冒充自动识别。
2. 选择温暖、悲伤/舒缓、节奏推进或保守自动，点“生成 / 另存新编配”。自动模式按密度收敛织体，不是情绪分类器。
3. 下拉选择新增轨道。复用原 PianoRoll 修改音高、时间、力度，右键精确编辑；支持加音、删音、静音、音量、撤销。
4. “制作 A/B 试听”后台生成响度匹配的 WAV；A/B 按钮从相同片段起点播放，非无缝实时切换。修改音符或混音后必须重新制作。
5. “导出多轨 MIDI”保存原钢琴与独立新增轨道。“导入 MIDI”回读本功能导出的文件，或把外部 MIDI 作为新来源；“打开编配版本”恢复 JSON。

版本自动保存在 `<原工程.piano>.climax/versions`，录音副本在 `assets`，试听在 `previews`。请一起备份 sidecar 文件夹；原 `.piano` 不被本功能改写。每次重新生成另存新版本族，旧编辑版本保留，可撤销或手动打开。保存不覆盖已有文件。

本地示例启动（项目根目录 PowerShell）：

```powershell
.\.venv\Scripts\python.exe -m piano_assistant review-ui work/climax-v1/unnamed-demo.piano
```

进入新页，打开下文交付目录的 `arrangement.climax.json`，即可编辑。需要试听时点“制作 A/B 试听”。也可直接听目录中的 WAV。

离线命令入口，不影响原编辑器：

```powershell
.\.venv\Scripts\python.exe -m piano_assistant.climax_cli 原钢琴.mid --start 27 --end 40 --mood warm --out work/我的新编配 --render
```

`--piece` 可传与 MIDI 匹配的既有 Piece JSON，复用确认节拍/旋律标注；`--base-audio` 可提供与 MIDI 零点对齐的原录音。输出目录必须不存在。不传录音则使用 MIDI 合成，不能当作原演奏。UI 对已修改钢琴自动用当前 MIDI 合成，避免以旧录音伪装修改版。

## 检查与选择

实际技术栈是 Python 3.9.7 / Tkinter / ttk / 原 PianoRoll / SQLite `.piano`，不是网页或第二套编辑器。Piece 为秒级音符；原 `midi_io.py` 会固定速度重写、过滤鼓，原 MIDI 播放会转成钢琴音色，不能直接拿来做多轨保真输出。

| 既有能力 | 本次复用 / 必要改动 |
|---|---|
| Piece、工程版本与录音绑定 | 冻结当前版本与原始 MIDI 字节，不修改原工程 |
| TimeGrid、harmonic_windows、functional_harmony | 确认拍点、和弦候选、踏板竞争解释、24 个大小调候选；不确定保持 null/unknown |
| voice_candidates、旋律标注 | 候选/确认旋律、动机方向；不把最高音当旋律 |
| expression_evidence | 复用力度/密度等可观测证据；既有 emotion 字段保留。仓库没有可直接调用的稳定生产情绪分类接口，研究结果不冒充接口 |
| PianoRoll、音符精确编辑、WindowsPlayer | 新页复用同一编辑控件和 WAV 播放器；旧续写/生成不变 |
| mido、pretty_midi、numpy、soundfile、FFmpeg | raw MIDI 保真附轨、分析/校验、分轨混音和响度检测；没有新增 pip 依赖 |

候选核查来源：

- [Q&A / Query-and-reArrange](https://github.com/zhaojw1998/Query-and-reArrange)，commit `fdc52cbed5768b96d6c8b93e00a40e7cdfc5399b`。已读取作者推理 notebook：POP909 钢琴和 Slakh 多轨参考，8 小节、每小节16格，参考轨道 function/style 输入，示例硬编码 CUDA，结果按100 BPM重建。主检查点 `Q&A_epoch_029.pt` 75,353,038字节，仓库 MIT 不足以独立确认权重/训练与示例数据权利。作者示例未运行；没有下载权重、复制代码或将它接进产品。阻断点是目标接口/时间保持和权利链未满足，不是断言模型质量差。
- [AccoMontage](https://github.com/zhaojw1998/AccoMontage)，commit `9630afe08eb2e90b0b94fcf97154d9385fda5e4c`。MIT 代码、lead sheet 到钢琴伴奏，使用乐句检索、外部权重和 POP909 等素材，且有拍级表示约束；不是保留钢琴另加多乐器轨道的直接实现。未复制代码/素材。
- [pretty_midi](https://github.com/craffel/pretty-midi) 仅做分析与来源一致性核验。保真导出改用 mido 在原 MIDI 轨道后附加新轨，避免其速度/控制信息重建风险。
- [FluidSynth](https://github.com/FluidSynth/fluidsynth) 仅作为可选外部 GM SoundFont 合成器，绝不作为作曲模型。许可见下节。

选择自写可替换 `RuleClimaxGenerator.generate(source, start, end, mood, cancel, progress)`：在既有栈实现保守、可解释的 CPU 基线，先完成加轨编辑闭环。规则不等于成熟 AI 编配；未运行的研究模型不能宣称已经验证成功。

## 音乐与数据约束

先决定持续和声、低音留白支撑、动机回应、节奏推进是否需要，再选择少量乐器。弦乐/中提琴负责持续层；低音已经密集时不添贝斯；只有锚定旋律且存在空隙才生成短单簧管回应；可信拍点且空间允许时可添少量尼龙吉他或轻鼓。每个结果只是一份编配，不生成候选商城。根据输入可能只加一轨，绝不为凑乐器数填满。

上下文为确认拍点前后8个四分音符，或 MIDI 当前拍号前后约两小节；缺少可靠拍号时前后5秒、不生成固定鼓循环。变拍号上下文宽度按高潮起点拍号估算（不是完整分句器）。原音符不量化。分析使用演奏起音聚合，新增音符经原速度图映射到 tick；量化误差至多半个原 MIDI tick。

和弦候选、局部调性门槛、踏板持续解释、低音/旋律候选、密度和乐句空隙写入 analysis；置信度未校准保持 null。没有强行确认全曲调性。生成按局部和声、就近声部进行和音域限制选音，不平行复制全组钢琴。计划记录角色、乐器、进入退出、音区、策略及进入—发展—高潮—退出阶段。

弦乐使用力度与 GM CC11 渐变；拨弦与鼓仅使用已声明的力度/控制能力，不伪造所有音源通用连奏。最终还是 SoundFont 预览，不等于真实弓法、呼吸或录音棚演奏。

`piano-climax-1` 独立文档保存原 MIDI/分析 hash、稳定轨道 ID、独立 note ID、bank/program/channel/is_drum。ID 不等于 channel；避开原 MIDI 使用的通道，鼓固定 MIDI 第10通道（代码9）。支持同步 PPQ type0/1；不支持 type2、SMPTE、多端口。

前一微任务的 `ensemble-arrangement-1` 仍是保留的通用音频绑定契约/合成夹具；本次 raw MIDI 保真功能以 `piano-climax-1` 为准，未实现两者自动迁移，也没有把旧夹具当成已接入生产的生成器。

导出 type1 MIDI 保留源轨消息（含速度、拍号、控制、踏板、弯音）不变，文件级编码不是逐字节相同；内嵌 manifest 保存原始字节和编辑身份。回读验证源轨和新增路由，拒绝篡改速度图/原钢琴。外部软件若删掉 manifest 或改源轨，应作为新来源，不虚称恢复旧身份。

## 本机与音源

本次重新读取实际硬件：Intel i7-12700H，14核20线程，物理内存16,823,717,888字节（约15.67 GiB），RTX3060 Laptop 实测约6 GiB、Intel Iris Xe。独立研究环境 torch2.7.1+cu128 实测 CUDA 可用；本功能完全 CPU、不依赖 torch/CUDA、不要求训练。不是沿用历史假设；未实测低配机器最低内存。

开发机已存在 FluidSynth2.6.1 与 GeneralUser GS2.0.3，所以本次没有下载新音源。其他机器可设置 `PIANO_FLUIDSYNTH` 为可执行文件、`PIANO_SOUNDFONT` 为自行核查许可的 SF2；没有音源则显示具体原因，仍能生成/导出 MIDI。合成子进程隐藏窗口、有超时和取消。

依赖/权重/数据/音源分别记录在 `CLIMAX_COMPONENTS.json`。FluidSynth LGPL2.1 不代表 SF2 可自动商用；GeneralUser 自身明确披露部分采样来源不可完全追溯。此音源只作本地开发试听，不纳入本功能可分发构建。已有 FFmpeg4.2.2 二进制带 `--enable-gpl --enable-version3`，不是仅因 Python wrapper 为 BSD 就可忽略二进制义务。销售前必须单独完成依赖、对应源码、通知和素材链审计或更换；本文不提供法律层面的商用保证。

## 验证和交付

权威交付目录：`work/climax-v1/unnamed-v1-delivery`（本地用户素材，不进入发布包）。之前 `unnamed-first` / `unnamed-preview` / `unnamed-v1` / `unnamed-v1-final` 为调试历史，不作为当前试听。

- 用户此前确认有权用于私下评价的“未名”录音及其现有转录，原钢琴287音。开发示例暂定高潮27–40秒；该高潮范围未由用户确认。A/B覆盖22–45秒加2.5秒尾音。
- 编配只添加温暖弦乐持续和声26音，密集低音不重复，未知拍号/旋律不冒加鼓或旋律轨。MIDI及JSON可回读再编辑；源 MIDI hash `900d7136fc3a117fcfb9fc2bebf3b1787c88e696f3115d4a7d907116cd9a2922`。
- `audio/before.wav` 原录音片段；`audio/after.wav` 原录音加合成声部，最终分别测量 LUFS、true peak；具体值见 `verification.json`。分轨 WAV 与基准同零点、采样率和长度。未做音高拉伸或原钢琴量化。
- 专项测试覆盖变速、原CC/踏板/弯音保持、密集低音、慢速稀疏段、未知拍号、鼓通道、身份回读、独立编辑、保留旧版本、撤销、取消、失败、缺音源及当前钢琴修改后的试听基准。
- 自动 UI 测试运行真实 Tk 控件，生成/编辑/静音/撤销/导出/回读；另用 computer-use 技能检查了最大化窗口中新页入口与布局。没有声称完成了真人连续操作或主观听验。
- 全项目回归的最终数字见 `iterations/climax-v1.md` 和 `work/climax-v1/all-tests.xml`。DPAPI凭据测试不属于本功能，沙箱内未运行；未接触真实凭据。

主要新增文件：`climax.py`、`climax_midi.py`、`climax_render.py`、`climax_job.py`、`climax_ui.py`、`climax_cli.py`；原 `review_ui.py` 仅增加新页、后台结果轮询和安全关闭，`ui_language.py` 增加两条翻译；没有重写原编辑/续写系统。

尚未验收：听感贴合与过渡自然、跨作品泛化、干净机器部署、完整英文新页、外部 DAW 任意改写兼容性和商业分发。声音能渲染、峰值安全、测试通过均不等于“每首输入一次就好听”。请先实际听示例，再决定音乐整改；不自动触发云端模型或多轮搜索。
