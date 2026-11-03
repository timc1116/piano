# S0 文档勘误与 M1 首轮边界

日期：2026-11-02。项目：`C:/Users/29227/Desktop/piano`。

本文件依据独立验收报告修订 S0 描述。结论是否已通过，以 CURRENT_STATE.json 的 `acceptance_review` 及 `evidence/s0-closeout-verification.json` 为准。文档勘误不等于实现 T1。T1 保持 pending／未开始；本次不启动新任务、不实施、安装、下载或推理。

## E1：两个生成入口分别记录

- 高潮规则入口：`piano_assistant/review_ui.py` 创建 `ClimaxPanel`；`climax_ui.py:ClimaxPanel.generate` 无计划时通过 `ClimaxJob` 调用 `climax.py:RuleClimaxGenerator.generate`。载入计划时由 `climax_countermelody.py:plan_backend` 分派 PhraseStringGenerator、CountermelodyGenerator、MotifPlanGenerator、RelationshipPhraseGenerator；这些是规则、人工谱编译或自检索，非学习模型推理。TM1 有隔离 CLI，未进入此 GUI 分派。
- 旧 AI 钢琴候选入口：`review_ui.py:ReviewWindow.start_generation` → `generation_job.py:GenerationJob` → `candidate_provider.py:generate_project` → `ChatGPTProvider.generate`，存在真实远程模型请求代码。历史完成证据为 `work/v0.6-stage4B/real-cs327/call-1/call.json`，其工程验证为同项目 `verification.json`；不是 v2 新声部 T2/T3 通过。
- 不能称整个项目没有模型调用。“本轮未调用模型”仅描述对应检查轮次。Transkun／Basic Pitch 另属于转录模型，ACE Turbo 属隔离音频模型实验，不与新增轨编配混同。
- 原 `emotion_result` 在 `climax.py:music_map` 被保存但默认规则不消费它；auto mood 按密度选择，手选 mood 确实影响部分规则。AE1 `arrangement_planner.py:affect_distance` 消费显式来源绑定标签；继承情感结果在 `arrangement_analysis.py` 明示未消费。载入计划的 GUI 不传当前 mood，不能称自动情感分析已驱动作曲。

## E2：轨内音符与轨道管理分开

`climax_ui.py:add/delete/edit` → `climax.py:edit_document` 是已有轨道中的音符增删改；还支持静音、音量和版本。生成器能构造新增轨，`climax_midi.py:append_track` 能编码追加 MIDI 轨。当前未找到完整的手动轨道新增／删除界面。后续不能将“加音／删音”标注为完整轨道增删能力；M1 的一条独立新增轨由隔离导入工具创建，不扩建 DAW 轨道管理界面。

## E3：安全证据边界

已核对的证据范围：`evidence/protected-files-before.json` 中 242 个应用／脚本／测试／依赖声明／AGENTS／pytest.ini 文件的路径集合与 SHA256；`static-audit.json` 登记的五份 ACE/RP1/TM1 实验记录；Git 开始状态清单。独立验收检查时这些文件未发现变化，状态新增项位于预期文档目录。

这不能证明全机历史：缺少完整环境前后清单、安装事务日志、所有缓存及实验文件清单，因此历史是否曾安装依赖、下载模型、删除其他实验文件，**无法核实**；相同时点指纹也不能排除中途修改后恢复。不能将 requirements 不变扩大为依赖环境从未改变。本次文档收尾的前后文件检查另记于 closeout evidence，仅对其列明范围作结论。

原附件临时目录已不可访问；22 项保存清单和项目副本可核对，但不能再与原附件直接逐字比较。旧 S0 交接、38 项测试 XML、974/969 历史 XML及原核验 JSON 保持原样，均有各自时间范围，不重写历史为本轮新验证。

## E4：分块 MIDI 元数据识别缺口（未修复）

`climax_midi.py:export_bytes` 元数据较大时输出 `PART_PREFIX = PIANO_CLIMAX_V1_PART:`；底层 `import_arranged_midi` 支持单块和分块。`climax_ui.py:ClimaxPanel.open_midi` 当前只用 `PREFIX = PIANO_CLIMAX_V1:` 判断是否本项目编配，分块文件可能误入普通 MIDI 源导入分支。

独立验收通过内存扩展既有 document 的 warnings，使导出产生两块，并执行 GUI 同一识别表达式，得到 false；这是分支条件复现，**不是实际 GUI 全流程测试**。没有修复业务代码。

T1 必须验证：单块与多块回读的源 bytes/hash、原轨事件、增轨身份、音符 ID/时间一致；分块乱序按编号重组；缺块、重复索引、混合单块/分块、损坏校验和及超限必须拒绝且不部分写入。加入 GUI 当前识别条件的回归检查，不能绕过后宣称 GUI 已通过。

T1 首轮维持隔离工具、不改主界面：可在隔离入口明确识别两种格式，调用底层 importer 并输出现有可打开的编配 JSON。必须把直接 GUI 导入分块 MIDI 仍有缺口单列为产品限制。若所选验收路径必须修改主界面，停止并报告范围需求，不擅自扩大授权；未验证的路径不记通过。

## E5：状态与阻碍字段

- 顶层 `blockers` 只表示 **当前 S0 文档验收未关闭的问题**；为空不代表 T1 已实现或可以跳过测试。
- `t1_gaps` 表示仍待 T1 实现的接口／测试；`t1_entry_conditions` 表示启动条件，`pending_user_inputs` 表示后续资料需求。分别记录，不删除或伪装为已解决。
- S0 文档验收可以 passed，同时总流程 awaiting_user、T1 pending、`next_stage_started=false`。`user_acceptance` 不代用户填写。

## M1：T1 首轮唯一实施范围（尚未执行）

输入当前有效版本的原 MIDI → 导出结构化上下文 → 校验一条指定新增声部提案 → 写回一条独立音乐轨及可编辑文档。源轨完全冻结。M2/M3、原轨修改、旧钢琴候选改音分支延期；不引入原曲有限补丁实现。元数据轨是容器信息，不计为第二条音乐声部，但须单独记录。

### 当前有效来源与过期输入拒绝

1. 工程输入：在一致读快照中取得当前 head/version_id、revision、piece 与该版本保存的 MIDI bytes；记录 hash。存在未保存编辑草稿时停止并报告，不能自动保存、丢弃或退回旧 MIDI。若入口无法取得草稿状态，不宣称验证了它，应要求提供明确已保存的版本。
2. 对比当前 piece 中所有可表达的音符（身份、轨道／乐器、音高、力度、起止）、CC64、tempo/meter 元数据与解析后的 MIDI；映射与编码容差需显式定义并报告。现有 `bind_source` 的排序音符＋2ms 检查不足以覆盖完整一致性，不将它当作唯一门槛。
3. 对 piece 未表达的 CC、pitch bend、program、其他源消息，以冻结的原 MIDI 为保真基准；未知不等于一致。拍网格用户确认信息与 MIDI 编码速度分别标来源，不能强制两者等同。无法可靠建立身份映射、数据矛盾、来源混杂或歧义时拒绝并说明字段，不自动重建源轨。
4. 导出请求及提案绑定来源 hash、版本、revision；导入和发布前再检查有效版本与来源。编辑后 piece 与 MIDI 不一致，或导出后工程又发生变化，必须检测并报告 stale_source/source_mismatch，不悄悄用过期 MIDI。
5. 独立 MIDI 输入不伪造工程版本；明确登记其路径/hash、PPQ及完整源事件，重读时检查变化。当前有效 MIDI 若早已是固定速度编码，只保留其真实现状，不编造更早的 rubato tempo map。

### 可复用接口与待实现项

- 复用 `climax_midi.py:read_midi/MidiClock/source_bytes/export_bytes/import_arranged_midi`、`climax.py:bind_source/validate_document/edit_document`、`time_grid.py:TimeGrid` 与严格 JSON/source 校验思想。
- 待实现：原事件绝对 tick／轨／channel 与 piece ID 的映射；版本化上下文；绑定来源的单轨提案；目标区间／唯一乐器／轨数限制；源状态一致性与过期拒绝；原子导入发布；分块兼容验证。
- 普通 `midi_io.export_midi`、`project_store._render_midi` 会固定120 BPM重新编码，不作为 M1 源轨保真路径；旧候选协议会改钢琴，不能直接代替 M1。
- 不调用规则为模型补音，不自动吸附音高或重写节奏；和声疑点仅警告。GPT 未选定，备用 skills 不安装。T1 使用明确标注的 mock 提案，不产生冒称模型创作的音乐。

### T1 必须通过的工程验证

- 源事件一致性：保留原 bytes/hash；合并 MIDI 原 N 轨逐事件比较（顺序、轨/channel、绝对 tick及消息字段），保留 PPQ、tempo map、拍号、全部控制事件、弯音、音符及尾部时间。新增声部与源轨共享原时钟，不量化原曲；whole-file hash 不要求与原 MIDI 相同。
- 当前版本一致性：音符／踏板／元数据不匹配、旧 revision/head、请求过期、导入期间源变动、未保存草稿或状态未知均有明确拒绝路径；不把不匹配自动修成成功。
- 时间与约束：变速前后／边界、跨拍号／小节、弱起、未知节拍、tick↔秒与有理拍；同 tick 冲突 tempo 拒绝；非法数值、字段冲突、越界、通道碰撞、重叠／零tick音拒绝；只能增加一条指定音乐声部。
- 单块／分块元数据：执行 E4 的往返及异常用例；区分隔离入口、底层 importer 和直接 GUI 入口结果。
- 失败原子性：无部分工程修订或半套发布；不覆盖既有输出，取消／错误时源与旧版本不变；独立新增轨编辑后仍保留所有源事件。

### 停止条件

本轮仅收尾 S0。之后只有用户明确要求开始 T1，或主动在新聊天发送带有“开始 T1”意图的启动提示，才实施上述隔离范围。缺依赖、源不一致、必要验证失败、需要修改主界面或扩大范围时停下报告，不安装、不改源、不自动换模型。T1必要验证未执行／失败则不能passed；完成记录状态、交接后停止，不进入T2/T3。T1验收数据往返和原曲保护，真正音乐质量留到T2／T3。
