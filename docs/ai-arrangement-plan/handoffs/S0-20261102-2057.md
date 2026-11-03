# S0 阶段交接：v2 首次接入与本机核对

## 阶段与结果
- 阶段 ID／本轮范围：S0；仅核对与文档接入。
- 状态：passed（S0 门槛）；流程 awaiting_user，用户未确认进入 T1。
- 当前工作树版本／基线 commit：fd4e4292c16cd00051b852097b41d6fc0acd42c4。实际有 Git、大量既有未提交及未跟踪内容；242 个受保护文件指纹与原 status 在 evidence。不能仅用 HEAD 代表所查代码。
- 目标与实际完成：确认真实源码、首次复制 v2，阅读必需资料，核对 MIDI/时间/编辑/播放/导出/旧提案/实验接口，明确 T1 最小范围和缺口。详见 docs/ai-arrangement-plan/S0_AUDIT.md。

## 文件变更
- 新增 docs/ai-arrangement-plan/：20 份原计划文件按原结构复制，另保存 START_HERE.txt、UPGRADE_PLAN.txt；没有执行 v1 升级。复制时 22 文件 hash 一致。
- 本轮修改新复制的 CURRENT_STATE.json、DECISIONS.md，记录实际现状，保留原包决定；其他原包文件原样。
- 新增 S0_AUDIT.md、prompts/T1_NEXT_CHAT.txt、此 handoffs/S0 文件、evidence/ 下导入清单、受保护文件 hash、原 git status、旧 HANDOFF 副本、命令记录、静态核对、测试文本/XML/合成临时产物、现有 MIDI 核对及最终核验。
- 新增 docs/iterations/ai-arrangement-plan-S0.md、docs/handoffs/2026-11-02-ai-arrangement-plan-S0.md；根 HANDOFF.md 前置当前入口，MEMORY.md 更新最新状态及过时待办说明。
- 未修改：业务代码、测试代码、脚本、依赖、AGENTS、现有项目/音乐/实验产物。既有改动没有 reset、清理、提交或覆盖。旧根 HANDOFF 完整保留在 evidence/HANDOFF-before-S0.md，且原文仍保留在根入口之后。

## 验证与证据
- 工作目录：C:/Users/29227/Desktop/piano；实际命令与检查细节见 docs/ai-arrangement-plan/evidence/commands.md。
- passed：原包 22 文件复制时 SHA256 一致；225 个 .py AST 解析；旧 JSON 与 XML 可读；既有 time_grid/midi_output 共38测试通过，3.56秒；旧RP1.1 5音MIDI回读、原轨逐消息保留、内存编辑原件不变、非法编辑拒绝；受保护文件最终 hash 核验。
- 本轮 pytest：`.venv/Scripts/python.exe -m pytest tests/test_time_grid.py tests/test_midi_output.py -q -p no:cacheprovider --basetemp=docs/ai-arrangement-plan/evidence/s0-pytest-temp --junitxml=docs/ai-arrangement-plan/evidence/s0-interface-tests.xml`（已设置禁写 pyc/禁自动插件；日志重定向 txt）。再次执行必须用新输出目录。
- failed：本轮产品测试无失败。早期 rg 的 Windows glob 写法报错，改为目录＋-g后完成；读取不存在 tests/conftest.py 后核对测试内 fixture。不是缺失必需计划文件。
- skipped／未执行：全量回归、转录、规则生成、真实设备播放、重渲染、模型加载/推理、云请求、上传、T1新契约工程测试和音乐听审。
- mock：midi_output 使用模拟端口；pytest 样本为合成 fixture。旧真实音乐文件仅本地技术回读，不是新模型结果。历史974/969测试报告非本轮重跑；DPAPI凭据项未纳入历史报告，不算通过。
- 输出／日志：docs/ai-arrangement-plan/evidence/static-audit.json、s0-interface-tests.txt/xml、existing-midi-check.json、s0-final-verification.json。
- 用户试听原话／日期／run ID：本轮未试听、没有新run。旧反馈与失败保持原实验记录，不为 v2 填造评分。LISTENING_EVAL.csv 原样保留。

## 符号创作试验
- 源乐谱导出/schema：本轮没有新建 T1 导出契约；现有 piece schema1.0、piano-climax-1 已核对。原 MIDI MidiClock 与人工 TimeGrid 可复用；来源缺节拍时不得伪造小节。
- 模型输入／提示／原始回答／模型标识：本轮不适用，未调用模型。历史旧钢琴提案 call.json 存在，不能视为T2通过。
- 新增音符／校验修订：本轮没有新音符。旧RP1.1文件已有5音，内存修改仅验证编辑接口，不保存结果。
- MIDI／原琴／渲染／反馈：旧文件本地回读与原轨事件比较通过；没有新MIDI或音频交付，无音乐结论。
- 候选与修订预算／人工干预：本轮候选0、修订0；未代模型创作。

## 真实模型试验
未运行。历史仅 Turbo repaint/cover CPU 两次，Base/Lego 尚无实际记录。现有 Turbo 脚本和上游 checkout 保留；项目源码/脚本/测试范围未发现独立 Base/Lego 工具。上游本地 HEAD ca1e85fe9430179831e6bc6be790c332190a3866，不能假设等于历史运行版本或在线最新。主环境无可发现 torch、ACE环境/权重目录不存在；硬件沿用历史记录、本轮未重测。不是 T1 依赖阻碍。

## 授权与限制
- 2026-11-02 用户：“请把我提供的 v2 计划接入现有 piano 项目，并且只完成 S0 阶段”；允许本机源码/历史检查、计划/交接记录更新及必要不调用模型的验证。
- 未允许：业务实现、依赖安装/升级、模型下载/加载/推理、云API、上传音乐、购买/付费、发布、自动下一阶段。备用skills仅供以后对照，不安装。
- 默认冻结原琴，区分伴奏输入新增主旋律与完整曲新增互补旋律。情感与高潮、旋律可听性优先；程序合法不代替音乐验收。模型未定，GPT只是候选。
- 用户明确 S0 后停止等待确认，本轮不按旧自动交接规则创建任务；提供可复制提示。没有密钥/凭据写入记录。

## 下一对话
- 下一阶段：T1 pending，须用户确认开始。S0无阻塞。
- 必读：项目 MEMORY.md、AGENTS.md、HANDOFF.md；本计划 CURRENT_STATE.json、本交接、S0_AUDIT.md、GOALS_AND_BASELINE.md、ROADMAP.md、SCORE_FIRST_PILOT.md、COURSE_DEADLINE.md、DECISIONS.md、prompts/T1.txt。
- 唯一优先任务：隔离实现精确时间与source绑定的结构化导出→单指定新轨提案→校验→保真MIDI/可编辑JSON，不改主UI、不选模型、不生成音乐。复用原 MIDI bytes/climax_midi 与已有轨道编辑，不经固定120 BPM普通导出重建原轨。
- 下一提示文件：docs/ai-arrangement-plan/prompts/T1_NEXT_CHAT.txt。确认前只读接收；确认后才按 prompts/T1.txt 实施。
- 阻碍：T1专用契约、raw MIDI事件/音符ID映射、严格目标区间/乐器/新轨数限制、原子导入工具尚未实现；没有发现必须新装依赖。真实输入路径/片段/A或B/情感/高潮尚未为v2冻结，T1可用mock，T2前须确定。课程评分标准待补，不影响S0。
- 不再做：不执行v1迁移、不重做转录、不继续旧规则调参或Turbo重试、不冒称Base失败/通过、不把声部合法性当音乐质量、不自动进入T2。
