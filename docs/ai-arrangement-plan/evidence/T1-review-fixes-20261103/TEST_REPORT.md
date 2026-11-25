# T1 独立验收修复与复核（2026-11-03）

本轮仅修复、复核 T1。既有未提交工作树为起点，Git HEAD 为 `f2d489db20759af7d8912805df40dddebc8a8b81`，不是干净基线。未重做 S0，未开始 T2，未安装依赖、下载模型、运行推理、上传音乐、提交或推送。所有输入都是程序合成测试数据；测试通过不代表音乐听感通过。

## 核实与最小修复

| 验收项 | 实际问题与改动 | 验证及证据 |
| --- | --- | --- |
| ID／revision 保存路径 | 确认 `save_revision` 原先直接拼接未校验值。`validate_document` 现在拒绝路径分隔符、父目录／绝对路径、Windows 盘符／流、保留设备名、非法字符、尾点／尾空格和无效 revision。revision 必须为非负整数；保存前解析路径并检查父目录等于预期版本目录。 | `test_unsafe_document_path_rejected_before_any_write` 35种恶意值；5种合法旧名称／revision；真实 GUI 导入 JSON／MIDI 的4项拒绝测试。合法中文、内部空格、点、下划线保持兼容。 |
| GUI 编辑范围 | 确认通用编辑器的 1ms 容差能让快速段越界 1 tick。新 M1 文档保存原始 `target_range`，每次编辑／导出／回读都按原 MIDI tempo map 映射到 tick 检查。旧 M1 文档从原有精确转换的选区恢复 tick。旧非 M1 规则文档不套用新增限制。 | 三个不同速度区间，选区首 tick、恰好结束、前移／后移1 tick，旧／新元数据共6项；5项范围元数据矛盾拒绝；实际 GUI edit handler 拒绝1921 tick并保留原文档及版本列表。 |
| SQLite 发布竞争 | 原实现已有 `BEGIN IMMEDIATE` 保留写锁，未发现需要改业务代码的缺陷；旧证据未直接验证竞争保存。 | 新增4项真实连接测试：DELETE／WAL × 上下文导出／提案发布。第二连接 UPDATE 因 `database is locked` 拒绝；另线程通过真实 `correct_project` 开始保存，trace确认已尝试 BEGIN，发布锁内仍未完成且 revision=0。发布完成解锁后保存为revision1；已发布上下文仍绑定revision0，MIDI嵌入原bytes及原hash。未mock锁／数据库／保存API，仅在发布调用处安排并发时序。 |
| 实际 GUI 导出 | 旧 `test_real_gui_import_edit_export_m1` 导入／编辑用实际GUI方法，但导出直接调用 `export_bytes`，未覆盖 `ClimaxPanel.export`。 | 现在单块／分块两种情况均调用真实 handler，只替换文件对话框与播放器。检查导出回读、成功状态、取消、已有文件拒绝及不误报成功；无人工点击或真实播放。 |
| 状态和证据冲突 | CURRENT_STATE 中 resolved 与“GUI限制仍在”冲突，旧报告措辞宽于实际覆盖。 | 更新当前描述；旧状态完整保存在before，旧报告正文和数值保留，增加勘误入口。本报告和本轮日志属于旧压缩包之外的新增证据。 |

`tests/test_t1_review_fixes.py` 新增55项；`test_symbolic_m1_ui.py` 增加4项并加强原2项。没有新模型或音乐生成代码。

## 实际结果

最终数值、每个命令的退出码和原始日志索引见同目录 `verification.json`、`commands.ps1`；JUnit XML逐项列出测试名称和结果。

- 修复前安全复现：39 failed、2 passed、9 deselected（`before-safe-tests.xml/.txt`）。35种未校验值到达写入边界；测试拦截写入，不真的使用恶意绝对路径。4项速度边界未拒绝1 tick越界；2项因旧秒数限制已经拒绝。
- 更早的探索运行被主动中断，没有完整pytest结果，不计通过或失败；`before-tests.txt`为空。其两次相对路径逃逸产物仅在合成fixture根内，见 `pre-fix-path-observation.json` 和 `work/T1-review-before/`。随后改用写入边界拦截完成上述安全复现，未继续向绝对／网络路径尝试写入。
- 首轮修复专项：53 passed（`focused-1.xml/.txt`）。随后增加导入 handler 和范围元数据测试。
- 最终相关回归：214 passed，22.32秒（`related-tests.xml/.txt`）。
- 全量回归：1103 passed、1 deselected，96.09秒（`full-tests.xml/.txt`）；排除既有 `test_dpapi_and_vault`，没有把排除项计为通过。
- 课程 mock：10 passed、0 failed，重新实际运行；目的、输入、操作、预期、实际、结论和证据路径见 `mock-course/test-records.json`。

## 复现

环境为现有 `.venv`：Python3.9.7、pytest8.3.5、SQLite3.35.5、Tk8.6、mido1.3.3、pretty_midi0.2.10；Windows，详情 `environment.json`。工作目录项目根。设置 `PYTHONDONTWRITEBYTECODE=1`、`PYTEST_DISABLE_PLUGIN_AUTOLOAD=1`，使用现有 `pytest.ini` 的 sys capture，不安装依赖。

`commands.ps1` 保存实际命令。重跑时为 basetemp、JUnit和课程输出选新的路径，避免覆盖历史。修复前失败结果需使用 [历史修复前快照](https://github.com/timc1116/piano/tree/8890f6e9e1b561d9e8c633517fa3838fd00edfda/docs/ai-arrangement-plan/evidence/T1-review-fixes-20261103/before) 中的旧源码（仅在隔离副本复现，不能覆盖当前项目）；不能用修复后代码声称重现旧失败。

## 压缩包内外与历史更正

旧 `review_packages/T1-independent-review-20261103-205524.zip` 保持原样，SHA256 `62d8992182407bb7e13343f9d11c834859886815463ff26a3a2c39642f877c85`。包内是修复前源码、1044项结果、3项Tk结果、当时10项课程记录；不含本轮修复或新测试结果。原包不提供完整1044项测试源码，因此全量复跑仍需要完整项目。

本目录、最新交接及当前源码属于包外补充；本轮不重打包。`T1-review-fixes.diff` 以开始本轮时的实际文件为基线，包括此前未跟踪源码和本轮新增测试；不是单凭 git diff。`git-tracked.diff` 是当前整个工作树相对HEAD的已跟踪差异，包含前轮改动，不可误认为本轮差异。`changed-files.json` 记录本轮修改／新增文件及hash；[历史修复前快照](https://github.com/timc1116/piano/tree/8890f6e9e1b561d9e8c633517fa3838fd00edfda/docs/ai-arrangement-plan/evidence/T1-review-fixes-20261103/before) 保留旧文件快照，历史结果没有被冒充为本轮复测。

旧报告中“GUI导出回读通过”的准确旧含义是GUI导入／编辑后调用底层导出回读；只有本轮直接测试导出handler。旧SQLite锁说明属于实现事实，1044项结果没有直接证明竞争保存；本轮4项新增测试才提供此证据。旧1044数值本身不变。

## 尚存限制与未运行项

- `tests/test_chatgpt_auth.py::test_dpapi_and_vault`：沿用既有沙箱DPAPI限制，明确排除，本轮不读取真实凭据、不验证该功能；没有新的失败或通过结论。
- 并发验证针对本机SQLite的两个连接／线程、两种journal模式与发布窗口；未验证跨机器网络文件系统、独立进程崩溃、强制断电或其他平台。保留原实现的故障边界，不扩大保证。
- GUI是真实Tk组件／handler自动调用，文件选择框和播放器隔离；没有人工点击、音频设备、音源、渲染或听验。分块通过不表示任意第三方编辑器均兼容。
- CLI编辑器关闭声明仍非跨进程草稿自动观察；歧义来源及陈旧source_map仍按原契约拒绝。没有修改原工程或迁移旧音乐。
- 本地文件均已写盘；存在未提交和未跟踪的代码／文档，详见状态文件。无法据此判断外部编辑器未保存的内存缓冲。没有提交、推送或生成新压缩包。用户验收仍待定，T2未开始。
