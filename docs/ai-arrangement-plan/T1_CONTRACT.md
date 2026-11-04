# T1 M1：结构化上下文与独立新增轨

2026-11-03。只完成工程数据链路。没有调用模型、生成真正的旋律、渲染音频或进行音乐听验。T2 尚未开始，用户验收待定。

## 2026-11-03 独立验收修复补充（当前有效）

文档ID必须是安全的单个文件名组成部分，拒绝路径、Windows保留名／非法字符和尾点尾空格；revision必须是非负整数（不接受bool或字符串）。保存前检查解析后的父目录仍为预期版本目录。旧合法ID（含中文、内部空格、点、下划线）兼容，不静默重命名恶意输入。

M1新增文档保存 `m1.target_range.start_tick/end_tick`，必须与选区对应；编辑／导出／回读都用原MIDI的速度图映射为tick，严格限制音符起止，允许恰好结束，拒绝超出1 tick。旧M1文档缺少该字段时，从已有原tick转换的选区恢复tick；此规则仅用于M1，非M1旧规则行为保持。来源piece/MIDI一致性的浮点比较容差与此编辑边界是不同检查。

真实SQLite竞争保存现在由DELETE／WAL两种journal模式、export／import两条发布路径共4项验证：第二连接写入受阻，生产保存API等待，解锁后成功且已发布输出仍绑定旧版本。测试只覆盖本机两连接／线程，不泛化到网络文件系统、进程崩溃或断电。GUI实际导出handler已通过（单块／分块、取消、已有目标拒绝），对话框和播放器被隔离，不代表人工点击或听验。旧1044测试中的GUI导出部分仅为底层导出回读；竞争保存也只有本轮才直接验证。

本轮全量1103通过、1项既有DPAPI排除；214项相关回归、10项课程mock通过。当前报告 `evidence/T1-review-fixes-20261103/TEST_REPORT.md`；旧报告和ZIP记录属于修复前快照，不能用于声称本轮新增覆盖。没有开始T2。

## 入口与复用

隔离入口为 `python -m piano_assistant.symbolic_m1`，包含 `export` 和 `import`，不加入主界面的生成按钮。复用 `climax_midi.MidiClock/export_bytes/import_arranged_midi` 和 `climax.validate_document/edit_document`；直接保留源 MIDI，不调用固定 120 BPM 的 `midi_io.export_midi` 或 `project_store._render_midi` 来重建原轨。

源读取、逐事件身份映射和工程一致性在 `symbolic_source.py`；契约、提案编译与整包发布在 `symbolic_m1.py`。现有 `.piano` 数据库不写入新增声部；结果是独立编配 JSON 和 MIDI。GUI 只修复既有 MIDI 导入对单块／多块元数据的识别，没有增加模型、轨道管理或原曲修改功能。

## 当前来源与草稿边界

- 独立 MIDI：显式 `--midi`，绑定绝对路径、完整文件 SHA256、PPQ、原轨和所有源事件。此模式只验证指定文件，不能推断它是否是另一个工程的最新导出；如果音乐仍在 `.piano` 中编辑，使用工程模式。
- 工程模式：一个 SQLite 一致读快照取得当前 `head/version_id/revision/piece/MIDI`，核对内部完整性和可表达的音符、轨／乐器、力度、起止、踏板、速度图和拍号。输入不接受另行指定的旧 MIDI。导入及发布前再次检查来源；发布阶段持有 SQLite 写保留锁，但不写数据库，阻止另一保存事务在检查和发布之间提交。
- 在同一 Tk 线程可使用 `symbolic_source.editor_probe(window)` 实时读取既有 `ReviewWindow.has_draft()`、会话版本和 piece 哈希；草稿、旧会话和未知状态均拒绝，绝不自动保存或丢弃。
- 独立命令行无法观察另一个 GUI 进程的内存草稿。工程 CLI 必须由操作者先保存或处理草稿、关闭编辑器，并提供 `--editor-closed --saved-head ... --saved-revision ... --saved-piece-sha256 ...`。这是明确声明，记录为 `operator_declared_editor_closed`，不是自动检测。缺少声明或版本不符会停止。
- `piece_sha256` 是 `climax_midi.digest(climax_midi.canonical(piece))`；它可能与数据库使用的另一种 JSON 编码哈希不同，不可混用。库调用可用实时 probe，CLI 应从同一保存快照取得上述字段。
- 音符按原轨／channel／note-on 事件序号标识，再唯一匹配 piece 的 ID、逻辑轨、program、pitch、velocity 和时序。时间容差为半个最大 MIDI tick 与 1ms 中的较小值，加 1ns 浮点裕量。没有唯一匹配就拒绝。
- piece 没有保存编码速度图时，报告其未知，采用原 MIDI 的实际编码图；已有 `source_map` 与当前 MIDI 矛盾则拒绝。用户确认的 `time_grid` 独立保留，不强行等同于 MIDI 编码速度。

错误处理：`stale_source` 表示应重新读取当前已保存版本、导出新请求，不能复用旧提案；`source_mismatch` 表示需定位并明确修复保存版本／MIDI 的不一致，不能删除校验字段、使用更旧 MIDI 或偷偷重导出来绕过。既有工程保存路径若留下过时 `source_map`，本工具会拒绝，T1 不自动迁移或修改原工程。

Windows 独立 MIDI 发布期间持有只允许共享读取的文件句柄，阻止写入和替换；发布前还重读比对。其他平台只有前后检查，不宣称已经验证同等并发保证。本阶段运行与验收环境是 Windows。

## 配置：piano-m1-config-1

所有下列字段必填，未知项用规定的 null／unknown，不接受未知字段。MIDI channel、program 均从 0 开始；program 40 为 GM 小提琴。以下是 mock 工程样例，不是音乐建议。

```json
{
  "schema": "piano-m1-config-1",
  "selection": {"start_tick": 0, "end_tick": 1920, "context_start_tick": 0, "context_end_tick": 2400},
  "target": {"id": "mock-violin", "name": "Mock violin", "channel": 1, "program": 40,
    "bank_msb": 0, "bank_lsb": 0, "range": [55, 96], "polyphony": 1},
  "intent": {"input_role": "B", "emotion": null, "climax_tick": null}
}
```

选区限制实际新增音符；上下文可以更宽。A 是伴奏上写主旋律，B 是已有完整歌曲上的互补旋律；`unknown` 只保留未知，真实 T2 前需明确。范围不能超过当前实际时间轴。必须指定未被源 MIDI 使用的非打击乐通道。

## 导出：piano-m1-context-1

输出 `context.json`、空的 `proposal-template.json` 和 `PROMPT.txt`。请求包含源身份及其 hash、请求内容 hash、配置、原 PPQ、轨数、结束 tick、完整编码 tempo/meter map、选区与上下文的 tick／秒映射、交叠上下文的完整音符和原事件地址、音名、精确有理数四分单位、上下文内原事件，以及此前控制消息历史。

已有 annotations 和人工 time_grid 按原来源保留；不运行新的和声／旋律／情绪推断。未知的主旋律、和声、乐句、拍点、小节或弱起不伪造。编码四分单位不是已确认的音乐节拍；无 `set_tempo` 时 500000 微秒标为 MIDI 默认。原 MIDI 中实际有的拍号标为 source_midi，不当成人工真值。

请求的全部内容在导入时根据当前来源重建比较；手改上下文、选区或 hash 会拒绝，应修改配置后重新导出。导出文件只是本地文件，工具不会发送任何数据。

## 提案：piano-m1-proposal-1

顶层严格只有 `schema/request_id/source/track/notes`。`source` 和 `track` 原样复制请求模板；source 包含工程版本（工程模式）或独立文件身份，track 必须与指定目标完全一致。没有第二轨、更新／删除原轨、乐器更换或控制器提案字段。

`notes` 为 1–4096 个对象，每个严格只有 `id/pitch/start_tick/end_tick/velocity`。ID 唯一非空、最长128字符；pitch 在目标音域内，velocity 为1–127；tick 为非负整数，全部位于目标范围，end > start。同音重叠、超过指定复音数、零长度、浮点 tick、布尔值冒充整数、未知字段、重复 JSON key、NaN／Infinity、错误来源和请求 ID 均拒绝。原始 JSON 最多32MiB。

只支持绝对 tick，避免多个时间字段矛盾。转换后再验证 tick→秒→tick 精确往返。程序不选择音高、不修正节奏、不吸附和弦音，也不调用旧 Rule／AE1／RP1／TM1 或旧钢琴三候选 Provider。`--provenance mock/manual/model` 必须由导入操作者如实填写；这只是来源声明，不能独立证明模型调用。T1 全部是 mock。

## 输出与失败行为

在目标目录旁的私有临时目录完成编译、写出和底层回读检查，最终一次目录重命名发布；不覆盖已有目录。可取消，写入／回读／版本检查／重命名失败清除本次临时目录，不产生最终成功目录。过程强制退出可能留下名为 `.m1-pending-*` 的临时目录，它不是交付目录；不保证断电后的目录元数据持久性。

交付目录包含：

- `proposal-original.json`：输入原始字节，不改写。
- `context.json`：对应冻结请求。
- `arrangement.climax.json`：兼容现有编辑器的独立文档，记录来源与提案。
- `arranged.mid`：源 N 轨 + 一条新增音乐轨 + 一条容器元数据轨。
- `verification.json`：源消息顺序、delta／绝对 tick、PPQ、嵌入原 bytes、来源和新增音符 ID／pitch／velocity／tick 回读结果；`musical_acceptance=null`。

原轨比较覆盖音符、note-off力度、tempo、拍号、所有 CC、弯音、program、元数据和尾部时间。原始 bytes 另外完整嵌入；合并文件自身 hash 自然不同。原文件 type 0 可以变为合并文件 type 1，原轨消息不变。

可通过现有 GUI 的“导入 MIDI”或“打开编配版本”读取结果、编辑新轨并再导出。文档的可编辑范围限制为目标选区；较宽阅读上下文留在请求里。GUI 的既有重新生成按钮仍是旧生成路径，不能视为 M1 模型生成入口。本轮只验证导入／新音符编辑／导出，未验证声音或渲染。

## 已知输入限制

首版拒绝 type 2、SMPTE、非零 MIDI port、源打击乐、跨源轨共享 channel、同声部中途换 program、同音重叠／未配对 note-off／未释放音、无唯一映射的音符、只有踏板却没有可映射音符的通道，以及冲突 tempo／meter。拒绝会说明字段；不自动规范化源。目标 program 与音域是工程声明，不代表实际音源已装好或声音可信。

## 可复现验证

项目根目录下，使用现有环境；输出路径必须全新：

```powershell
$env:PYTHONDONTWRITEBYTECODE='1'
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD='1'
.\.venv\Scripts\python.exe scripts/verify_symbolic_m1.py --out work/T1-course-replay-new
.\.venv\Scripts\python.exe -m pytest tests/test_symbolic_m1.py tests/test_symbolic_m1_ui.py -q -p no:cacheprovider --basetemp=work/T1-targeted-new --junitxml=work/T1-targeted-new.xml
```

单独试用（全部是上面脚本生成的 mock 文件，不能用于 T2 验收）：

```powershell
.\.venv\Scripts\python.exe -m piano_assistant.symbolic_m1 export --midi work/T1-course-replay-new/mock-source.mid --config work/T1-course-replay-new/config.json --out work/T1-context-new
# 模板 notes 为空，不可直接导入。脚本内 mock-proposal 只匹配它自己的 request。
.\.venv\Scripts\python.exe -m piano_assistant.symbolic_m1 import --request work/T1-course-replay-new/request/context.json --proposal work/T1-course-replay-new/mock-proposal.json --provenance mock --out work/T1-result-new
```

正式结果、完整命令和十项记录见 `evidence/T1-20261103/TEST_REPORT.md`。必要专项和全量回归通过仅证明这些工程条件，不能证明旋律、情绪、合奏或音色质量。
