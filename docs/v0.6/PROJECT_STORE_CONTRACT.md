# 本地项目保存契约 v1（阶段3-A）

2026-10-15 3-C增补：新增review版本及project-review，声明绑定父source/revision和演奏内容指纹，打开时独立重放，校验历史动作对应类型/父链。inspect_project根据实际内容返回review_status/listening_review，不再固定not_verified；默认与skipped仍未核对，编辑后旧声明失效，元数据变动保留。支持review-ui桌面核对。以下尚待核对/播放器的描述为历史，当前见LISTENING_REVIEW_CONTRACT.md。真实用户听验和产品验收尚未完成。

2026-10-14 3-B增补：现接受initial/correction/protection三种版本；新增project-protect与protect保存明确范围和硬锁。protection由父版本重放protect验证，不能任意替换piece；沿用source/revision、事务和恢复机制。旧归档兼容已用两份真实既有产物副本核验。全局MIDI预检已接入，旧revise须source，annotate保护锁定声部。以下3-A“仍待保护/旧入口未修”为历史，当前见PROTECTION_CONTRACT.md。review_status仍not_verified，播放器与核对状态尚待3-C。

2026-10-14。`piano_assistant/project_store.py`，CLI `project-*`。这是纠错与原作保护阶段的保存子阶段；完整阶段3尚未验收。

## 文件和原件

一个 `.piano` 文件是 SQLite 数据库，保存四份原始字节资产：`recording`（原手机文件）、`transcription_input`（实际转录的解码片段）、`initial_piece`、`initial_midi`。数据库内另外登记规范化版本JSON、可重读MIDI、父版本、工作头和历史。原始JSON字节与规范化版本并存；版本中历史source.path不被重写，也不用于定位托管原音。读取/导出原音须走project-asset，不能沿用外部source.path判断托管资产是否可用。

初始化仅接受original/null父版本，输入hash必须匹配piece.source；初始MIDI须通过当前支持的音符/CC64往返检查。不会将另一版JSON冒充初始转录。同轨同音重叠及短于MIDI编码tick的音符拒绝入库，不静默缩短或删除；现有转录JSON仍保留在原位置，可继续核对。MIDI检查目前限音符音高、力度、轨道、起止时间及CC64（容差1ms），不是完整MIDI规范或真实音频准确率验证。

binding必须包含recording_sha256、input_sha256、start_seconds、end_seconds；时间是录音解码后的秒坐标。区间长度与piece.duration_seconds一致（容差1ms）。两份音频hash均核对，但程序不自动证明解码片段在听觉上确实来自原文件；状态明确为`declared_not_acoustically_verified`。当前真实样例复用阶段2已生成的inputs绑定记录，不重新解码/推理。输入格式和原录音时长元数据/播放器接入留待后续媒体层；不能据此声称已支持所有手机格式。

## 版本、事务和恢复

只提供创建、绑定基准的纠错、恢复已有版本、读取和导出。没有任意替换piece或删除原始资产的入口。纠错使用apply_correction：完整内容指纹、稳定音符ID、严格字段及已实现的普通音锁/保存的秒范围和声部保护。成功纠错是明确用户动作，登记correction版本并原子更新工作头；生成候选及整版采用尚未接入，不能借此自动采用未来候选。

每次写入必须提交project-open读出的整数`revision`。即使工作头经历A→B→A，也拒绝旧revision；SQLite BEGIN IMMEDIATE串行化写入。纠错先预检/导出/读回MIDI，版本插入、工作头及历史更新同一事务提交。出错回滚，不产生注册但不可用的版本。重复采用同一确定性纠错版本只复用一致内容，不覆盖记录。

restore切换已有工作头并追加历史，不删除纠错分支。恢复整个旧版本同时恢复其中已有约束/标签，因此这是显式恢复操作，不是将旧音符并入当前锁定条件。未来跨候选合并不在此接口范围。

新项目先在同目录临时数据库完成提交/验证，再以不覆盖目标的硬链接发布；当前Windows文件系统已实测。文件系统不支持硬链接则明确失败，不降级覆盖目标。进程在发布前中断可能残留未引用的`.piano-create-*`文件；已发布项目不依赖它。未验证硬盘故障或断电，不能把进程退出测试等同物理掉电保证。

打开会校验数据库、所有资产/版本hash、初始原件、source、父链、历史，以及独立重放每份纠错计划。外部文件不再必需，单文件可移动；操作期间勿搬动正在写入的文件。允许SQLite自动恢复中断事务的journal，因此打开要求项目所在位置可写。大型原录音目前整块载入校验，性能及内存需在后续整曲场景测量。

## 最小使用方式

在项目根目录使用现有Python环境；binding.json来自实际素材清单，不能复制占位hash。

```powershell
.venv/Scripts/python.exe -m piano_assistant project-init --recording <原手机录音> --input-audio <实际转录片段> --piece <初始piece.json> --midi <初始transcription.mid> --binding <binding.json> --out work/my-project.piano
.venv/Scripts/python.exe -m piano_assistant project-open work/my-project.piano
.venv/Scripts/python.exe -m piano_assistant project-export work/my-project.piano --out work/current-export
.venv/Scripts/python.exe -m piano_assistant project-asset work/my-project.piano recording --out work/original-copy.m4a
.venv/Scripts/python.exe -m piano_assistant project-correct work/my-project.piano <纠错计划.json> --expected-revision 0
.venv/Scripts/python.exe -m piano_assistant project-restore work/my-project.piano original --expected-revision 1
```

示例中的revision仅表示第一次纠错/恢复，实际应先open读取；原件导出的扩展名应取assets.recording.filename。project-export可用`--version <ID>`导出历史版本，新目录拒绝覆盖。project-asset要求新文件路径。导出副本如遇磁盘错误可不完整，但不影响数据库及其工作头；失败时不会返回成功结果。

纠错计划格式见STAGE3_CHECKPOINT.md；source应由导出JSON的source_reference或project-open的source生成。store.read_version供后续界面读取当前/历史piece。重新分析可对导出的JSON调用现有analyze；保存层自身不把陈旧分析缓存当成当前分析。

## 范围限制

本阶段不是图形界面、播放器或人工参考审核。review_status固定为not_verified；保存或恢复不代表已核对。片段锁、Strict/Adjacent/Free、全入口硬锁、独立核对状态和统一钢琴音源仍待后续。旧revise/annotate和全局MIDI导出问题仍见STAGE3_CHECKPOINT.md，不因本层通过而消失。数据库可被外部工具改写，hash是意外损坏检测，不是抗恶意篡改/加密系统。录音仍只在本地work下，未上传。
