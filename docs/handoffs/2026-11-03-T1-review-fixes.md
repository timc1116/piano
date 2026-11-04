# T1 独立验收修复交接

## 阶段与结果

- 范围：T1/M1独立验收意见1–6；工程复核通过，状态 awaiting_user。用户验收未知，T2未开始。
- Git HEAD：`f2d489db20759af7d8912805df40dddebc8a8b81`。开始已存在前轮T1未提交／未跟踪文件，保留并基于实际文件修复；未commit/push。
- 完成：确认并修复文档保存路径注入、M1秒数容差导致1 tick越界；补真实SQLite发布并发与GUI导出handler验证；纠正状态和证据范围。

## 文件变更

- 修改 `piano_assistant/climax.py`：校验安全ID／整数revision、保存路径包含关系；M1按原MIDI tick约束新轨编辑。
- 修改 `piano_assistant/symbolic_m1.py`：输出明确 `m1.target_range`，旧M1选区可兼容恢复tick。
- 新增 `tests/test_t1_review_fixes.py` 55项；修改 `tests/test_symbolic_m1_ui.py`，增加4项并改为实际export handler。
- 当前状态、契约、根交接、记忆、决策、阶段记录和下一提示更新；旧报告增加勘误入口，旧结果正文及数值保留。
- 本轮实际变化清单／hash：`../evidence/T1-review-fixes-20261103/changed-files.json`；增量patch `T1-review-fixes.diff`，基于本轮前快照，包含未跟踪文件。
- 未重写项目／MIDI导出／SQLite锁；未改变旧非M1规则的范围策略，原音乐保持冻结。之前的业务改动没有reset或还原。before快照可追溯。

## 验证与证据

- 工作目录：`C:/Users/29227/Desktop/piano`。现有Python3.9.7/Windows/Tk8.6/SQLite3.35.5；完整环境、命令见新证据目录 `environment.json`、`commands.ps1`。
- 修复前安全复现39失败、2通过（预期暴露旧问题），首个探索运行中断，无完整结果；均保留并明确标注，不混入最终通过。
- 首轮专项53通过；最终相关回归214通过；全量1103通过、1 deselected（96.09秒）；10项课程mock实际重跑10/10。
- 未运行：DPAPI测试（既有沙箱限制）、真实歌曲／模型／音频渲染／设备播放／听验。音乐验收和用户试听run ID：不适用，未试听。
- SQLite竞争测试：真实第二连接UPDATE被拒绝，真实保存API在线程中等待发布锁，解锁后保存；DELETE/WAL及export/import共4项。输出始终绑定发布前revision0。没有验证跨机器／断电／独立进程崩溃。
- Tk自动调用实际open_midi/open_version/edit/export；只隔离文件对话框和播放器，非人工操作。原旧测试导出部分仅调用底层函数的事实已勘误。
- 详情与限制：`../evidence/T1-review-fixes-20261103/TEST_REPORT.md`。

## 符号创作试验

仅合成工程fixture及mock提案；原PPQ、三段速度、两拍号及绝对tick回读。没有模型新增音符或真实创作；无人工音乐修订、音源、A/B或评分。当前范围只验证接口和保护机制。

## 真实模型试验

未运行。

## 授权与限制

- 用户2026-11-03明确授权“修复并复核T1”，要求先核实、最小修改、补测、交接及diff，禁止启动T2。本轮遵守。
- 未下载、安装、调用模型／付费API或上传音乐；不重做S0、不重打整个项目包、不提交推送。
- 旧验收ZIP保持原hash与原1044证据；本轮修复、1103结果、真实handler／并发证据全部在包外。不能拿旧ZIP声明已含修复。
- CLI跨进程草稿、歧义来源、断电及跨平台等原有限制仍在；详见契约。文件已落盘，工作树未提交，不能证明外部编辑器无内存草稿。

## 下一对话

- 仍为T1等待验收；先读MEMORY、CURRENT_STATE、此交接、新TEST_REPORT及T1_CONTRACT。
- 唯一优先任务：用户审阅本轮修复和证据。需新问题时继续T1；只有用户验收并明确启动才进入T2。
- 下一提示：`../prompts/T2_NEXT_CHAT.txt`，已补最新证据入口，不代表授权执行。
- 不重复S0、打包、安装或旧失败尝试；复测使用新输出路径。停止，不创建新任务。
