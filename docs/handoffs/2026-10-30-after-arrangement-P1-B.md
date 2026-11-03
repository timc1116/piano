# P1-B 条件爵士重配 → MusicXML／完整五线谱 N1-A（2026-10-30）

## 已完成

- 新增`piano_assistant/reharm_rules.py`与严格`reharm_context_1`、`reharm_instruction_1`、`reharm_result_1`、`reharm_audit_1`。
- 只接受显式调性状态及与`texture_plan_1`一一绑定的逐槽根音、精确和弦质量/音级、导向音、低音和实际旋律；不解析和弦名、不猜调性/旋律/角色、不授予权限。
- 支持白名单扩展、副属、大调平行小调iv/♭VI/♭VII单槽借用、严格属七三全音替代、经过减七；错误目标、无解决、旋律冲突、maj7误替代、主属/小调v误标副属、过期上下文均明确不可用。
- 成功结果在同一P0计划更新低音，并重走P1-A全部槽排列路径；内声部高于全部低音，随后继续P0-A/P0-B/候选/MIDI完整校验。没有低音、和弦轨与排列各自抽样。

## 验证

- `work/arrangement-P1-B/targeted-final.xml`：19 passed in 2.69s。
- `work/arrangement-P1-B/related.xml`：331 passed in 33.96s。
- `work/arrangement-P1-B/full.xml`：846 passed, 1 failed in 62.53s；唯一失败仍是受限环境Windows DPAPI，与本阶段无关。
- `pip check`、新Python文件`py_compile`及本阶段`git diff --check`通过。
- 契约：`docs/v0.6/REHARMONIZATION_CONTRACT.md`；阶段：`docs/iterations/v0.6-arrangement-P1-B.md`。
- 仅合成夹具；未联网、安装/下载、处理用户样本、登录账号、调用模型、接默认Provider/UI、提交或推送。归档前五小时额度剩余88%。

## 下一 N1-A

按用户确认顺序进入 MusicXML／完整五线谱。先完整读取本快照、`MEMORY.md`、`HANDOFF.md`及以下关键文件，做现状审计后定义并实现首个可往返核验的MusicXML导出闭环：

- `piano_assistant/model.py`
- `piano_assistant/time_grid.py`
- `piano_assistant/midi_io.py`
- `piano_assistant/annotations.py`
- `piano_assistant/review_ui.py`
- `piano_assistant/project_store.py`
- `docs/TIME_GRID_CONTRACT.md`
- `docs/ANNOTATION_CONTRACT.md`
- `docs/v0.6/PIANO_ROLL_CONTRACT.md`
- `README.md`、`USER_GUIDE.md`、`使用指南.md`

首要边界：未知拍号/速度/小节、未确认声部/手别、踏板声学与量化不可伪造；确认网格和秒级原演奏要区分；MusicXML结构正确不等于谱面分手、排版或可奏性已验收。先用合成项目，不处理真实工程。完整五线谱若需拆分桌面查看/布局小阶段，应按AGENTS逐阶段交接；不要提前做指法、逐组候选接受或清洁机安装验收。任何安装/下载仍需另获批准。

继续保留全部未提交改动，不提交/推送。实际是Git仓库，使用saved project local。新任务先完整阅读并确认交接，再按用户已确认顺序推进；每完成一个可验收小阶段只创建一个后续接手任务。

唯一接手任务：`01a18a63-7cb0-75f0-bc1e-f6d5685135a9`（piano saved project local），标题“钢琴助手：MusicXML与五线谱 N1-A”。旧任务停止开发。
