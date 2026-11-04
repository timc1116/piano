# 自动拍点候选与人工确认：最小测试 BR1

2026-11-03。工程切片已实现，真实音乐等待用户听审；不是可靠自动拍号识别，也不是 T2 音乐验收。没有生成小提琴，没有安装、下载模型或向外部音乐服务上传。

## 已有能力调查（以本轮实际代码为准）

未发现单独命名的“刚才 tick 调查”文件；已读 T1 首次/修复交接、T2 完整乐句/暂停诊断、S0_AUDIT，并补查下列真实源码。历史证据没有覆盖成本轮实测。

| 能力 | 实际入口／复用代码 | 现状与限制 |
|---|---|---|
| 原 tick 和速度图 | `climax_midi.MidiClock/read_midi`；`symbolic_source.inspect_midi/capture` | T1 原 bytes、绝对 tick、PPQ、tempo/CC 与唯一音符映射可复用。秒与编码四分单位不等于已确认音乐拍。type 2、SMPTE、歧义路由等继续拒绝。 |
| time_grid | `time_grid.TimeGrid/confirm_grid`；CLI `confirm-grid` | v1 已有秒↔四分音符拍↔小节、分段恒速、弱起、整小节拍号变化。只接受 user_confirmed；末段无限外推，不适合直接表示本轮局部未知/断点。 |
| 自动音频候选 | `beat_candidates.estimate_beats/estimate_grid_file`；CLI `estimate-grid`；`BeatGridJob` | 现有 librosa：start_bpm=120 搜索先验，恒速门槛，半/原/倍速及重音拍号替代解释；部分 rubato 有逐段 tempo 探索候选。不等于可靠变速或首拍识别，证据分数未校准。 |
| 旧人工网格 UI | `ReviewWindow.start_grid_estimation/_grid_draft/save_time_grid`；`ReviewSession.confirm_time_grid` | 原有 BPM/原点/拍号/弱起字段、点击试听、确认与工程版本。默认显示 120、3/4 也不是推断结果。无逐拍拖动；旧确认网格随显式音符编辑保留，未提供本轮这种源指纹过期保护。旧路径仍保留，不能把新保护扩称覆盖全部旧网格。 |
| 录音与 MIDI 对照 | `project_store.inspect_project/export_asset`、`ReviewWindow.play_recording/play_midi`、`playback.WindowsPlayer` | 已有 recording/input 资产哈希、片段 offset 映射和独立试听。mapping status 明确为 declared_not_acoustically_verified；不是自动声学对齐。MIDI 播放保持秒数，但普通片段播放器左边界持续音会重新触发。 |
| 版本与撤销 | 工程 SQLite、ReviewSession、原编辑器草稿 | 复用其源快照和实时草稿 probe；本轮拍点历史放独立 SQLite，避免修改音乐工程。 |
| MusicXML | `musicxml_io.export_musicxml/verify_musicxml_roundtrip`、工程导出、声部确认 UI | 已有；需要充分确认的旧 time_grid、声部/手及可记谱时值；踏板等有边界。本轮不把未知拍号或稀疏断点强行转换成谱面。 |
| 模型上下文 | `symbolic_m1.make_request`、`composition_context` | 旧上下文能带已存 time_grid；新 `beat_review.model_context` 显式可选，确认前默认 unknown；选择导出候选时标 candidate。未自动改动旧请求契约或调用模型。 |

本轮前置实测：time_grid、beat_candidates、musicxml_io、symbolic_m1 共 **140 passed**。本轮相关回归 **203 passed**（JUnit 在 work）；最终新增流程专项 **27 passed**，Tk 使用真实控件但 mock 声音设备／确认对话框。没有人工 GUI 验收或听音结论。

## 来源、时间轴和选型

沿用用户此前明确授权的“未名”原 MIDI 22.2697916667–40.0802083333 秒（原 tick 42758–76954，PPQ 960）。本轮没有另选歌曲、没有读其他未授权曲目做候选。

- `work/cross-work-value-F3-B/transcription/unnamed/transcription.mid`：287 音、2 轨、603 事件，时长 48.8421875 秒；编码 tempo 为 500000 μs/四分音符（120 BPM），无拍号。此值用于准确还原秒数，不用于推断音乐拍子。
- `work/climax-v1/unnamed-demo.piano` 当前磁盘 head=original、revision=0，保存 MIDI 与该原转录 SHA256 相同。可读取其当前已保存版本，不代表已观察其他进程的未保存草稿。主 UI 入口用实时 editor probe 拒绝草稿/过期版本；独立试听绑定明确的 MIDI 文件。
- 原录音 `work/cross-work-value-F3-B/sources/holdout-work-5-unnamed.m4a` 可解码；工程 recording 与 transcription_input 相同 SHA256，登记 start=0、end=49.7693197279 秒。约 0.927 秒的音频尾部差异不构成节拍或漂移证明。
- 登记坐标一致，不等于声学对齐已经确认。本轮不估计 offset/drift，不融合音频与 MIDI 起音。录音试听始终标明“登记偏移，未声学验证”。

| 候选来源 | 可行性与风险 | 本轮选择 |
|---|---|---|
| 原录音 | 现有解码/librosa 可运行；踏板、混响、噪声、固定搜索先验与变速可能误导 | 保留旧入口，录音只独立对照，不运行新的音频模型 |
| 当前保存 MIDI | 已有原 tick→秒读取；受转录错误、和弦琶音、切分、脉冲层级影响 | 最小本地 MIDI 起音支持候选；全部低可信度 |
| 结合两者 | 需先验证截段、offset、漂移及编辑版音符是否仍对应录音 | 暂不融合；不能以登记 offset 冒充验证 |

本轮用已存在的 Python、mido/numpy/soundfile、ffmpeg、Tk、FluidSynth 和 GeneralUser GS；没有安装或下载。换环境缺组件时报错，不自动安装、换云端或下载权重。

## 本轮实现及坐标契约

新增 `beat_review.py`、`beat_review_ui.py`；在现有“节拍/拍号”页增加“逐拍候选 / 人工确认（试验）”，没有重写编辑器。

`midi-local-onset-pulse-1` 将 40ms 内近同时起音按首个起音聚类、取中位时刻，从有效相邻 IOI 的中位数初始化脉冲。局部连接允许 ±35% 变化，间隔逐步更新；过早起音跳过，过大间隔标断开并从局部证据重启。只用实际观察到的起音，不在停顿中补拍，不读取编码 BPM 作为演奏速度。不支持可靠切分解码、脉冲层级判定或急剧变速识别；不会输出高置信度。

候选列表的每项有稳定 ID、源 MIDI 秒、origin、`break_before`、`downbeat`（true/false/null）、`meter`（只在明确首拍设置，否则 null）、`pulse_unit`（unknown/quarter/eighth/dotted_quarter）。beat 是待确认脉冲；quarter 单位必须人工指定。首拍只表示用户明确标记的边界，未标记的边界未知；拍号标记是从该边界开始的局部说明，不自动推导后续小节线、编号或跨断点计数。弱起开始可以在首个已标记 downbeat 之前，系统不强迫把第一候选当小节首拍。

本轮自动拍号/小节线推断未新增：起音证据不足以区分重音、切分和声部，保留 unknown。用户可指定任意多个首拍与拍号变更；局部未知、停顿、弱起允许独立编辑。需要可靠自动小节建议时须另行验证算法，不能把现有重音排名当作确定答案。

归档 `beat-review-1`：候选与确认是**独立不可变版本行**，状态分别 candidate / user_confirmed；原候选不被确认覆盖。新编辑降回 candidate，记录源 MIDI/piece 哈希、音频哈希/映射、工程 head/revision（工程入口）、范围和坐标、方法版本、父版本、时间、恢复来源。SQLite 单事务 + 预期 revision 防覆盖；存取复用 T1 快照，在 Windows 保存期间锁源 MIDI/外部录音、工程写事务。使用前重验来源；过期结果只供历史查看，不能试听、保存/确认或导出有效上下文，需显式重生成。没有自动绑定新源或迁移旧拍点。

撤销/重做只作用于当前内存；保存后仍能从历史恢复成新的候选草稿，再明确确认。关闭/取消不保存未提交修改；之前显式保存的历史不会被取消删除。真实归档目前只有 **revision 1 / candidate**，无用户确认。

新网格不写入原 piece.time_grid、不写工程库、不移动/量化音符、不修改源 MIDI/录音。范围以外、断点和未知拍号不外推。已确认结果可以显式导出模型上下文 JSON；未确认导出明确标 candidate，过期返回 stale 且没有 beats。导出不触发模型。本轮尚未自动接入 T1 请求、旧 MusicXML 导出或按小节编辑器，这是有意保留的未实现项。

## 操作

试听包：`work/beat-review-unnamed-20261103-01/LISTEN.html`。A 原录音，B 录音+候选，C 原 MIDI 合成，D MIDI+候选。四路同区间 17.810430839 秒；A/B 与 C/D 音源、响度不同，不用来做音色优劣比较。原 MIDI 从完整源渲染后截段，保留前文踏板历史；不新增小提琴。文件页是生成时的静态快照，不会随 UI 编辑自动改写。

从项目根目录运行：

```powershell
.venv/Scripts/python.exe -m piano_assistant.beat_review_ui --archive work/beat-review-unnamed-20261103-01/review.sqlite
```

或在现有项目主界面选定秒数范围，进入“节拍/拍号”→“逐拍候选 / 人工确认（试验）”。工程的独立档案在 `work/beat-reviews/`，与交付的独立 MIDI 试听档案不同，界面会显示实际路径。

1. 听原录音及 MIDI，核对是否对应当前想分析的版本。录音映射仍待人工核对；MIDI+点击不依赖录音对齐。
2. 双击添加；单击选中并拖动，或输入精确原曲秒数；删除、撤销、重做。密集候选可试“奇数位/偶数位隔点保留”，也可撤销，仍不指定首拍。
3. 选中拍点，设“首拍/非首拍/未知”；首拍处可填 `3/4`、`6/8` 等局部拍号，空白为未知。拍单位和前方断开独立设置；点击“应用所选拍点”。
4. “录音+当前拍点”按登记偏移，“MIDI+当前拍点”用现有本地音源渲染，无量化。低点击是普通/未知拍点，高点击仅代表你明确指定的首拍。长源渲染是同步的，最多等待60秒；本最小版无后台取消/播放光标。
5. 可以另存候选版本；只有“我已听审：确认当前拍点”并在确认框同意才写 user_confirmed。只确认拍点也允许首拍/拍号继续未知。关闭则取消未保存修改。
6. 重开重载；历史选择后“恢复此历史为待确认草稿”，明确保存或重新确认。导出可选模型上下文不会调用模型。

重新生成到一个**新目录**（不能覆盖旧试听）：

```powershell
.venv/Scripts/python.exe scripts/prepare_beat_review.py --midi work/cross-work-value-F3-B/transcription/unnamed/transcription.mid --start 22.269791666666666 --end 40.08020833333333 --audio work/cross-work-value-F3-B/sources/holdout-work-5-unnamed.m4a --audio-offset 0 --synth work/emotion-feasibility/render-tools/fluidsynth/fluidsynth-v2.6.1-win10-x64-cpp11/bin/fluidsynth.exe --soundfont work/emotion-feasibility/render-tools/GeneralUser-GS.sf2 --out work/beat-review-new-run
```

`--audio-offset 0` 是本工程已有登记值，不是通用默认；提供录音必须显式给 offset。可省略音频/渲染选项，生成纯 MIDI 来源的候选。

## 验证与误差

新测试 `tests/test_beat_review.py` 27 项：十类合成时序、40ms 和弦分组、非法时刻/拍号拒绝、编辑撤销/重做、保存重载、保留候选和确认历史、取消不保存、MIDI/音频/工程变化拒绝、草稿拒绝、并发旧 revision 拒绝、模型上下文状态隔离、停顿无虚构点击、实际 Tk 主入口与拖动/首拍/确认取消/历史/播放 handler。声卡与确认弹窗 mock；MIDI+点击 handler 的渲染器 mock，交付试听包另有真实 FluidSynth 运行证据。

端到端 MIDI 合成脚本 `scripts/verify_beat_review.py`，人工编写理想拍点真值→任意100BPM编码 MIDI→原 tick/秒读取→候选→独立保存重载。不是音频 onset 检测误差，也不代表真实作品精度。

| 合成场景 | 候选到最近真值最大误差 | 真值70ms内覆盖 | 限制 |
|---|---:|---:|---|
| 恒速、停顿、首拍歧义 | 0ms | 100% | 歧义首拍保持未知；停顿断开 |
| 渐快、渐慢 | 0.25ms | 100% | 理想每拍都有起音，误差来自 tick 取整 |
| 弱起 | 0ms | 16/17 | 漏一个参考拍；并非全对 |
| 缺失首拍 | 0ms | 15/16 | 不补造缺失首拍 |
| 切分 | 250ms | 5/16 | 明确失败边界；候选中70ms命中5/11，不能称识别成功 |
| 自由节奏、静音 | 不适用 | 不适用 | 自由节奏只给低可信脉冲假设；静音 unknown |

原始结果 `work/beat-review-synthetic-midi-20261103/results.json`，初步理想起音测试 `work/beat-review-synthetic-20261103/results.json`。真实片段无人工参考答案，**准确率和拍点误差均未知**；不能用 MIDI 自身起音作为独立人工节拍真值。

真实试听候选70点，全为 low，首拍/拍号 unknown；没有宣称正确脉冲层级。`verification.json` 验证原 MIDI SHA256 `900d7136…a2922` 与录音 `dcaa102a…be0e` 前后不变；四路音频有限值、无数字削波，长度一致。`previous-music-protection.json` 对此前409项哈希核对：408项一致，唯一变化是本轮授权修改的 `piano_assistant/review_ui.py`，不是音乐文件；旧T1/T2音乐产物保持不变。

运行测试：

```powershell
.venv/Scripts/python.exe -m pytest tests/test_beat_review.py -q -p no:cacheprovider
.venv/Scripts/python.exe -m pytest tests/test_beat_review.py tests/test_time_grid.py tests/test_beat_candidates.py tests/test_musicxml_io.py tests/test_symbolic_m1.py tests/test_symbolic_m1_ui.py tests/test_project_store.py -q -p no:cacheprovider
.venv/Scripts/python.exe scripts/verify_beat_review.py --out work/beat-review-synthetic-new-run
```

本轮没有跑全量项目测试；相关回归203项已覆盖改动接口。曾有一次回归命令误写不存在的 `tests/test_review_ui.py`，退出1/no tests ran；已用上面的实际测试文件重新执行并通过，不把失败命令算通过。所有旧证据保留。

## 改动文件与停点

- 新增：`piano_assistant/beat_review.py`、`piano_assistant/beat_review_ui.py`、`scripts/prepare_beat_review.py`、`scripts/verify_beat_review.py`、`tests/test_beat_review.py`。
- 修改：`piano_assistant/review_ui.py`，只增加试验入口与打开窗口的方法。
- 文档：本文件、`docs/iterations/beat-review-BR1.md`、`docs/handoffs/2026-11-03-beat-review-BR1.md`、`docs/beat-review/STATUS.json`；根 MEMORY/HANDOFF 增加最新入口，旧 T1/T2 记录不覆盖。
- 未实现：可靠自动拍号/小节识别、声学对齐/漂移校正、音频与 MIDI 融合、连续自由速度模型、自动谱面/小节编辑接入、新网格到旧 time_grid 的安全转换、模型请求自动接入、跨进程未保存 MIDI 草稿检测。静态试听页不代替 Tk 保存。

完成后停止等待本次候选听审；不宣称准确识别，不继续生成旋律，不开始正式T2，不自动创建接手任务。本轮最新停止要求优先于旧自动阶段交接流程。
