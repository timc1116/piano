# T1 阶段交接：M1 数据链路与原曲保护

## 阶段与结果
- 阶段／范围：T1，M1 当前有效钢琴MIDI→结构化上下文→单指定新增声部提案→独立轨和回读。M2/M3延期。
- 状态：passed（工程门槛），总流程 awaiting_user；等待用户验收。未代填 user_acceptance。T2 pending，未开始。
- 基线：`f2d489db20759af7d8912805df40dddebc8a8b81`，实际Git仓库，开始时工作树干净；本轮改动保留本地，未提交／推送。旧S0的dirty基线为历史，不再代表本轮起点。
- 实际完成：隔离导出／导入CLI、来源与版本检查、单声部严格契约、原MIDI保真添轨、原子目录发布、现有可编辑文档与回读、分块GUI识别修复、自动化测试及十项课程证据。详细契约 `docs/ai-arrangement-plan/T1_CONTRACT.md`。

## 文件变更
- 新增 `piano_assistant/symbolic_source.py`：原事件与音符身份映射、piece/MIDI一致性、项目快照／草稿probe、Windows文件读锁。
- 新增 `piano_assistant/symbolic_m1.py`：版本化配置／上下文／提案、离线CLI、工程校验、编译／回读／整包发布。
- 修改 `piano_assistant/climax_midi.py`：统一识别PREFIX/PART_PREFIX的小函数；原export/import算法未重写。
- 修改 `piano_assistant/climax_ui.py`：既有open_midi采用双格式识别，坏块进入严格拒绝分支，不误作普通源。
- 新增 `tests/test_symbolic_m1.py`、`tests/test_symbolic_m1_ui.py`：70项新增测试。
- 新增 `scripts/verify_symbolic_m1.py`：十项课程功能检查，创建明确mock样例和记录，无模型／音乐生成器。
- 新增契约、本交接、根docs/handoffs副本、阶段记录、T2_NEXT_CHAT和`evidence/T1-20261103/`；更新状态／决定／MEMORY／根HANDOFF和英文状态入口。
- 未修改原曲／真实工程、旧实验、原轨编辑、普通导出、项目保存事务、依赖声明或主UI生成默认后端。没有既有未提交修改需要合并；不reset／清理用户文件。

## 验证与证据
- 工作目录 `C:/Users/29227/Desktop/piano`。完整命令／实际结果：`docs/ai-arrangement-plan/evidence/T1-20261103/TEST_REPORT.md`。
- passed：最终全量1044，93.54秒；此前相关151，19.69秒；课程十项10/10。原PPQ／轨顺序／全部源消息／原bytes／新音符ID和精确tick回读，当前项目与过期拒绝、错误无发布等均有实测。
- failed：首轮测试夹具错用SQLite列名，62通过／1失败；修正夹具后最终通过。保留development-first.xml，不隐藏开发失败。
- skipped：既有DPAPI凭据测试1项因当前沙箱已知限制被显式排除，没有读取真实凭据或声称通过。未执行真实音乐、音频渲染／播放、模型／云调用、跨平台并发保证、人工GUI点击和音乐听审。
- GUI：实际Tk窗口＋mock文件选择框／播放器；单块和多块导入、编辑、导出、坏块不变均通过。不是只测试底层识别表达式。没有音频播放。
- 最终课程原件与逐项证据：`evidence/T1-20261103/mock-course-final/test-records.json`及同目录所有输入／输出。另保留首份mock-course-run。
- 用户试听原话／日期／run ID：未试听，无真实模型run或评分。

## 符号创作试验
- schema：`piano-m1-config-1`、`piano-m1-context-1`、`piano-m1-proposal-1`；兼容既有`piano-climax-1`编辑文档。
- tick为权威，秒和有理数四分单位是派生；未知拍点／小节／主旋律／和声保留未知。原tempo/meter和用户确认time_grid分别标来源。
- 源绑定：工程head/version/revision/piece与原MIDI哈希，独立MIDI路径／hash；导入及发布前复查。不接受外部旧MIDI替代当前工程版本。
- 草稿：库可用`editor_probe(ReviewWindow)`实时检查；CLI不能看见另一个进程，要求操作者明确关闭编辑器并指定已保存head/revision/piece canonical hash，记录声明来源，默认未知拒绝。
- 模型输入／提示：仅本地生成context、空提案模板和PROMPT.txt。无模型响应；测试提案是两音mock，不是作曲结果。GPT未选定。
- 只校验并忠实编译；不吸附音高、不替模型填音、不重写原琴。提案原始字节保留。结果为原N轨＋一音乐轨＋一元数据轨，嵌入原bytes并逐源事件核验。
- 首个／最佳候选、修订预算、人工音乐干预：不适用。只有工程fixture与坏输入变体，无音乐候选比较。

## 真实模型试验
未运行。无权重下载、CUDA测试、推理、设备／dtype／offload、真实stem、混音、音源、响度比较或模型失败日志。T1测试日志不冒充真实模型证据。

## 授权与限制
- 用户2026-11-03明确要求执行T1，允许最小隔离实现与测试，并允许安全修复分块GUI兼容问题；覆盖旧S0中此兼容修复的范围限制。只改既有识别分支，未扩主界面。
- 用户要求完成T1后停止等验收；本轮不创建或唤醒下一任务，覆盖旧自动交接动作。提供T2启动提示文件即可。
- 未授权／未执行：模型下载、依赖安装升级、推理、付费API、上传音乐、发布／部署、Git提交／推送、T2或原轨改编。未保存任何凭据。
- 限制：有歧义的同音重叠、跨源轨共享channel、中途换program、非零port、打击乐、type2/SMPTE及不一致来源会拒绝，不自动规范化。既有工程若因固定120BPM保存而残留过时source_map，也会明确拒绝，不绕过／自动改原工程。
- Windows源文件共享锁和SQLite保留锁已测；其他平台未保证等效并发排他。断电/强制杀进程可能留下明确命名的pending目录，不是成功目录。未测试真实音源与音乐效果。

## 下一对话
- 下一阶段T2，必须先由用户验收T1并明确启动。当前没有技术阻塞，真实音乐与课程要求仍待确认。
- 必须先读 MEMORY、AGENTS、HANDOFF；计划CURRENT_STATE、本交接、T1_CONTRACT、TEST_REPORT、SCORE_FIRST_PILOT、GOALS_AND_BASELINE、ROADMAP、COURSE_DEADLINE、DECISIONS及prompts/T2.txt。
- 唯一优先任务：确认真实当前工程／MIDI、最小片段、A/B角色、情感／高潮，再评估少量模型候选与对应数据发送／推理授权；不预定GPT，不从mock通过推导音乐能力。
- 可复现命令：见TEST_REPORT；复跑须换全新输出目录。下一完整提示 `C:/Users/29227/Desktop/piano/docs/ai-arrangement-plan/prompts/T2_NEXT_CHAT.txt`。
- 待输入：T1用户验收，真实来源／片段／意图，课程评分标准；真实模型使用须届时明确授权。无授权不上传或调用模型。
- 不再做：不重做转录，不回旧规则补音，不自动恢复Base/Turbo环境，不重复安装，不跨T2/T3。
