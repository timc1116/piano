# S0 本机源码与接口核对（2026-11-02）

本文主体是首次 S0 审计记录；独立验收后的勘误及 M1 首轮约束见 S0_CLOSEOUT.md。最新验收结论以 CURRENT_STATE.json 的 acceptance_review 与 closeout-verification证据为准。242个受保护文件及指定实验记录的指纹只支持列明范围的结论，不能证明全机历史没有安装、下载或删除。首次检查记录未执行模型调用；整个项目存在旧AI钢琴候选模型入口。T1仍未开始。

## 本机基线与计划接入

- 实际项目：`C:/Users/29227/Desktop/piano`，源码 `piano_assistant/`、`scripts/`、`tests/` 可读。不是附件替代项目。
- Git HEAD：`fd4e4292c16cd00051b852097b41d6fc0acd42c4`（Record GitHub synchronization）。大量已有未提交/未跟踪文件，HEAD 不能单独代表本次检查版本；逐文件指纹见 `evidence/protected-files-before.json`，原工作树清单见 `evidence/git-status-before.txt`。
- 附件原目录：`C:/Users/29227/AppData/Local/Temp/BNZ.6ae8857ca8ada`。目标原先不存在；首次接入 v2，未执行 v1 迁移。20 个计划文件保持相对结构复制到本目录；另保存包根 START_HERE.txt、UPGRADE_PLAN.txt，共 22 文件，复制时逐一 SHA256 一致，见 `evidence/import-manifest.json`。UPGRADE_PLAN 和迁移文档只作原包资料，不作为本轮指令。
- 实际读了 START_HERE、GOALS_AND_BASELINE、ROADMAP、CURRENT_STATE、SCORE_FIRST_PILOT、COURSE_DEADLINE、prompts/S0、HANDOFF_TEMPLATE、prompts/T1、DECISIONS；必需文件无缺失。
- 旧根 HANDOFF 完整保存在 `evidence/HANDOFF-before-S0.md`；根入口只前置 S0 导航，保留旧正文。不覆盖既有阶段、实验、决定与试听记录。
- 本轮用户要求 S0 后停止并提供可复制提示词，优先于旧规则自动创建接手任务。本轮不创建新任务、不开始 T1。旧 AGENTS 的“不是 Git 仓库”已过时；本轮按实际 Git 工作树保护，AGENTS 原文不改。

## 可复用能力与边界

| 能力 | 实际代码与入口 | 已有证据／本轮验证 | T1 使用限制 |
| --- | --- | --- | --- |
| 录音转 MIDI | `backends/basic_pitch.py`、`backends/transkun.py`、`transcription.py` | 有实现、既有转录记录；本轮不重新转录 | 用户认为现有转录大部分准确；不是人工真值结论。复用所选 MIDI |
| 统一音符表示与 MIDI 读取 | `model.py`、`midi_io.py:import_midi` | notes ID/pitch/start/end/velocity/track/program、CC64、源 tempo/meter；本轮读代码 | 秒级 piece 丢失原 tick/PPQ、非 CC64 控制和 pitch bend，必须同时保管原 MIDI bytes |
| 原始 MIDI 速度图与添轨 | `climax_midi.py:MidiClock/read_midi/source_bytes/export_bytes/import_arranged_midi` | 本轮旧 RP1.1 文件回读、导出内存中原轨逐消息相同，5 个既有新增音符回读；历史 `test_climax.py` 覆盖变速、踏板、弯音与篡改 | 推荐复用此路径。支持同步 PPQ type 0/1，不支持 type 2、SMPTE、非零 MIDI port。音符内部仍是秒，T1 需要精确 tick adapter |
| 人工确认节拍／小节 | `time_grid.py:TimeGrid/confirm_grid` | 本轮既有测试含变速、拍号、弱起、边界和往返，实际通过 | 四分音符为 beat 单位；必须 user_confirmed。MIDI 编码 tempo 与音乐节拍不是同一证明；无可靠小节时用事件时间 |
| 新增轨编辑、混音与版本 | `climax.py:bind_source/validate_document/edit_document/save_revision/track_piece`；`climax_ui.py` | 本轮在内存编辑旧新增轨力度、源不变、非法音高拒绝。历史测试有保存、撤销、重开、取消、外部 MIDI 编辑回读 | 契约 `piano-climax-1` 可复用；目前允许多轨且按 context 边界校验，不自动满足“只增一个指定声部／目标区间” |
| 工程版本与导出 | `project_store.py:_load/read_version/_expect/restore_project/export_version`、`piano_roll.py`、`review_session.py` | 存在工程事务、revision、历史和钢琴编辑；本轮静态检查，历史测试报告覆盖 | T1 先独立 sidecar/输出目录。不要把未经适配的新轨写成原钢琴修订；优先取当前版本原 MIDI bytes |
| 播放与合奏试听 | `midi_output.py:schedule/MidiSequence`、`playback.py:WindowsPlayer`、`climax_render.py:render_comparison`、`climax_ui.py:play/export/open_midi` | 本轮 4 项模拟端口调度测试通过；历史 RP1.1/TM1 报告记录 FluidSynth/GeneralUser、LUFS、无削波、分轨 | 本轮未打开真实 MIDI 设备、渲染或试听；调度通过不等于听感。普通 excerpt 播放强制钢琴音色，新增弦乐用现有多轨渲染路径 |
| 可读分析与不确定性 | `composition_context.py`、`arrangement_analysis.py`、`voice_candidates.py`、`climax.py:music_map` | 已有来源绑定、候选和声／旋律／情绪证据；本轮静态核对 | 不能将最高音、候选和弦、密度 mood 当用户确认；用户意图需明确入 T1 上下文 |
| 旧模型提案／离线导入 | `candidates.py:request_context/build_request/parse_response/evaluate_response`、`candidate_store.py`、`candidate_provider.py`；CLI `project-candidate-request/import` | 真实旧调用记录在 `work/v0.6-stage4B/real-cs327/call-1/call.json`、`work/arrangement-R5/debussy-once/call.json`；本轮只读 | 钢琴有限补丁、三策略槽、最多 2000 notes／1MB；并非通用新增弦乐协议。可借鉴严格 JSON、source/revision/hash、失败留证，不能直接调用旧 Provider，也不把旧模型标识当本轮选型 |
| MusicXML | `musicxml_io.py:export_musicxml/verify_musicxml_roundtrip`、`notation_voices.py` | 已有实现、历史测试，不再是纯待办 | 当前要求确认 time_grid/手／声部及可记谱时值，不接受 CC64 谱面输出。只作可选人读副本，不应成为 T1 前置门槛 |

所有代码路径均相对于项目根 `piano_assistant/`（表内已带其他目录的除外）。详细函数行号可由 `evidence/commands.md` 的 rg 命令定位。

## 关键差异与后续风险

1. `midi_io.export_midi` 固定 initial_tempo=120、resolution=960，按秒保留演奏，不能称原 tempo map／PPQ／所有控制消息保真。原琴冻结必须使用 `climax_midi` 原始轨道路径。已有工程若已在更早阶段转成固定 tempo，本轮不能恢复不存在的原图；原时间应以选定 MIDI 的实际编码为准。
2. `MidiClock` 同 tick 的 tempo 用字典覆盖，遇不同轨矛盾 tempo 当前是后读者生效。T1 应检测歧义并拒绝／报告，不将此视为已验证乐谱。源缺 set_tempo 时 500000 是 MIDI 编码默认值，应标明来源。
3. `bind_source` 核对音高、力度、起止（2ms 容差），没有建立源轨／channel／绝对 tick 到 piece ID 的完整事件身份映射；T1 需补，不能从秒四舍五入后冒称输入本来就是该 tick。
4. `validate_document` 验证 source hash、音域、通道、复音、时长和重叠，但不约束为唯一指定新增轨，也不将新增音限制到 selection（其边界为 context）。现有导入器需要嵌入 manifest，不能直接接受任意外部模型 MIDI 并宣称原琴安全。
5. 现有 metadata 导出保留源 bytes/hash，但整个输出 MIDI 文件当然与源不同（type 1、新轨和元数据）。应分别验证原始源 bytes 与输出前 N 条源轨的逐消息语义，不要求整个合并文件 hash 等于原件。
6. 不用 Rule、AE1、RP1 或 TM1 为模型提案补音。和声不协和可提示，不能沿用旧生成器的和声筛查自动改写模型的音高／节奏。

## 实验状态，不能合并成“AI 已通过”

- 高潮编配 UI 无载入计划时仍为 `RuleClimaxGenerator`。载入计划可分派 CM、R1、AE1、RP1；TM1 schema 不在默认分派中，属隔离 CLI。另一个主编辑器入口 start_generation→GenerationJob→ChatGPTProvider 会调用旧AI钢琴候选模型，不能将两者混称。
- CM-V1 是单曲人工谱；AE1 为自检索，RP1.1 为手写整句搜索，TM1 为有限动机发展；不是本轮要验证的学习型新增轨后端。
- `work/relationship-RP1.1-development/replay-audit.json` 三曲源保真、重建与 MIDI 回读报告通过，但 holdout=0，记录明确未听验。`work/TM1-audition/diagnosis.json` 13/8 条轨迹被拒绝，`verification.json` viable=[]；H/J 是旧 RP1.1 仅改候选分析，不能充当 TM1 成功输出。
- `work/TM1-tests.xml` 记录 974 项、零失败；RP1.1 最终报告 969 项、零失败。是历史实际运行报告，本轮未重跑全套；根据阶段记录，凭据 DPAPI 单项未纳入，不能把缺席说成通过。报告没有证明音乐好听。
- 旧 GPT 真实钢琴改音调用已存在，本轮读了 call.json；属于旧钢琴修改/事件计划，不能据此让 T2/T3 passed。GPT 仍只是待测候选，本轮未审查新候选资料、未联网选型。
- 两份 ACE run-metrics 实际均 `acestep-v15-turbo`、8 steps、CPU：repaint 和 cover；不是 Base/Lego。阶段文档有用户拒绝记录。Repaint 历史 CUDA OOM 缺完整 traceback；Cover 脚本默认 CPU，不算第二次 GPU 失败。
- 在 `piano_assistant/ scripts/ tests/` 搜索未发现独立 Base/Lego 适配工具或测试。旧 Turbo 两脚本和实验原样保留；可将日志结构作为未来参考，不能作为 S1 已实现。上游 checkout 自带 Lego 不等于本项目 S1 工具。
- 本地上游 `work/external/ACE-Step-1.5` HEAD=`ca1e85fe9430179831e6bc6be790c332190a3866`，只读 status 无改动。pyproject 的 Windows 约束为 Python >=3.11,<3.13、torch 2.7.1+cu128；这是本地快照，不是在线最新核验，也不确定等于历史推理 commit。
- 本轮现有主环境 Python 3.9.7，mido/pretty_midi/pytest 可用；只查模块发现结果，torch 不存在。ACE .venv 和 checkpoints 不存在。硬件型号与瞬时空闲沿用既有预检记录，本轮未重测 GPU/RAM，不声称 CUDA 可用。这些不是 T1 阻碍。

## T1 最小实施范围（尚未执行）

1. **一个隔离导出入口**：从原 MIDI bytes＋可选当前 piece/工程版本读一段及前后上下文；版本化 JSON，包含 source hash、事件身份、PPQ、原 tempo/meter、tick/秒、可推导的有理拍、踏板／控制、分析来源与不确定项。8–16 小节仅在小节可信时使用，否则按明确时间范围。不重做转录、不改默认界面。
2. **一个只新增轨提案契约**：冻结原琴，默认单小提琴；显式分开输入 A/B 与操作 M1/P。提案绑定源 hash、请求版本、目标范围、乐器；用整数 tick 或明确有理拍，冲突拒绝。保留原始提案，不实现 M2/M3 原琴改写。
3. **一个严格导入／编译入口**：只做工程校验，适配 `piano-climax-1` 并复用现有 edit/export/render 基础，离线导入生成可编辑新轨。固定输出身份和来源为 mock/manual/model 的实际类别。不得调用旧规则填旋律，不吸附和弦音。原始提案＋验证报告＋MIDI/JSON 作为一次完整发布，不覆盖既有产物。
4. **必要无模型验证与提示模板**：变速/拍号/弱起/跨小节、tick↔秒、重复键/未知字段/非法数值、冲突 tempo、源不变、只增指定轨及限定区间、原音符与所有 CC/弯音、保存回读/编辑兼容、失败和取消不部分发布。fixture 明示 mock，不作音乐输出。已有渲染工具若用于后续试听需单独验证，不新装依赖。

T1 当前无已发现的依赖安装阻碍，缺的是专用契约与 adapter，而不是整个 MIDI 基座。**开始阻碍是用户尚未确认进入 T1**。所选真实工程/MIDI、片段与 A/B 角色、情感／高潮位置尚未为 v2 冻结；T1 工程测试可先用明确 mock，T2 前必须确认真实输入。课程评分标准、演示时长与是否需训练模型仍未知，不阻塞 S0，不自行假定已满足课程评分。

T2 才研究并选择模型，用户主动发送文件或其他授权范围需届时明确。GPT 不预定、备用 skills 不安装。S1–S3 继续 pending/deferred，不能标 not_applicable 或 passed。

## 独立验收勘误（优先解释）

- `add/delete/edit` 是轨内音符增删改，不是完整手动轨道新增/删除界面。
- 安全证据只覆盖所列文件及记录；历史全环境安装/下载/其他实验删除无法核实。原附件临时目录已不可访问。
- GUI只识别PREFIX而导出可写PART_PREFIX，分块MIDI识别缺口未修复；底层回读通过不等于GUI通过。T1回归要求见S0_CLOSEOUT.md的E4。
- blockers只表示S0验收未关闭问题；T1缺口和启动条件独立保留。
- T1首轮仅M1，当前有效版本原MIDI为源。编辑状态/MIDI不一致、来源过期须检测拒绝，不自动使用旧MIDI；原轨修改延期。源事件一致性、分块回读测试与停止点以S0_CLOSEOUT.md和更新T1_NEXT_CHAT.txt为准。

## 首次 S0 验证摘要（不是收尾轮重跑）

- 22 个原包文件初始复制 hash 一致；保留所有目录结构。
- 225 个项目 Python 文件 AST 解析通过（未执行模型）；旧实验 JSON 和两份测试 XML 可解析，见 `evidence/static-audit.json`。
- 既有 `tests/test_time_grid.py` + `tests/test_midi_output.py`：38 passed，3.56s；模拟端口，不是真实音频设备。命令、XML 和输出在 evidence。
- 旧 RP1.1 5 音新增轨文件：本轮验证源轨事件一致、内存导出、既有 MIDI 回读、内存独立编辑与非法编辑拒绝，见 `evidence/existing-midi-check.json`。该文件仅一个 tempo 点，本次检查不能代替 T1 多 tempo 的 raw MIDI 测试。
- 最终受保护文件 hash 与计划完整性见 `evidence/s0-final-verification.json`。
- 未运行：全量测试、转录、规则生成、模型加载或推理、实时设备播放、FluidSynth 重渲染、音乐听审、T1 新契约端到端测试。新 T1 契约尚不存在，不能写 passed。
