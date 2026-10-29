# UI-U3 候选采用与反馈闭环 → UI-U4 日常流程收尾（2026-10-29）

UI-U3 已完成：新增独立 `adopt` 事务和 `adoption-*` 工作版本，重新校验候选父版、revision、完整依赖组、范围、锁、路由与MIDI，失败原子回滚；候选不能通过历史恢复采用。试听反馈以不移动工作头的 `feedback` 历史事件保存候选/父版/选区/结论/文字；反馈再生成入口只准备可编辑要求，真正生成前取得本次外传确认，旧许可不复用。相关133项通过；完整818项通过、唯一既有沙箱DPAPI失败。只用合成项目/离线候选/假Provider，未登录、调用模型、处理真实样本或修改真实工程。固定快照：`docs/handoffs/2026-10-29-after-ui-U3.md`。

下一 UI-U4 先重审桌面缺口，不重复已完成卷帘批量编辑；优先问题标记解决/删除和日常流程收尾，再评估启动/安装/更新诊断与发布入口。MusicXML、五线谱、指法、逐组候选接受独立分期。继续合成测试；真实账号/模型/样本/外传须新明确授权。保留全部未提交改动，不提交/推送。

唯一 UI-U4 接手任务：`01a18524-72fd-71f3-9f8b-8bae11d7d63d`（piano saved project local），标题“钢琴助手：UI-U4日常流程收尾”。已要求先完整读取交接并仅确认接收、等待用户指示；本任务停止开发。

---

# UI-U2 账号与分析界面 → UI-U3 候选采用与反馈闭环（2026-10-29）

UI-U2 已完成：项目窗口现有 ChatGPT 套餐状态/登录/重新授权/退出/模型目录及可取消后台任务，无 API key 路径；分析页区分计算结果、候选、不确定性和人工确认并展示原始报告。未保存草稿不会被账号或报告入口清除，分析明确绑定保存基准。只用合成项目/假传输；未登录真实账号、调用模型或处理真实样本。相关200项通过；完整814项通过、唯一既有沙箱DPAPI失败。固定快照：`docs/handoffs/2026-10-29-after-ui-U2.md`。

下一 UI-U3 先定义候选采用事务和失败回滚，再做采用整个候选、保存试听反馈及反馈再生成入口。采用不能是历史恢复别名，继续校验父版/revision/范围/锁/依赖/MIDI/历史及未保存草稿守卫；首轮合成项目/假Provider，真实外传须新授权。保留全部未提交改动，不提交/推送。

唯一 UI-U3 接手任务：`01a1850e-f34a-7a61-aa29-ac4c98a5c0b0`（piano saved project local），标题“钢琴助手：UI-U3候选采用与反馈闭环”。旧任务停止开发。

---

# MF-C 真实旋律/6/8 hesitation 听验 → UI-U2 账号与分析界面（2026-10-29）

MF-C 已完成并由用户音乐验收，已正式写入真实工程；下一阶段恢复此前后移的 UI-U2。不要继续调整已验收音乐，除非用户给出新的具体听感问题。

- 用户最终确认修正版：“可以 很棒 完美”。验收基准为 `work/melody-flow-C/uniform-6-8-pulse-relock-validation/After`。
- 真实工程 `C:\Users\29227\Desktop\piano\work\user-projects\大涌橋路-17-bb53c2c6.piano` 已通过原子 correction 事务从 revision 25 / `correction-a5618c45608771b8` 保存为 revision 26 / `correction-18364b6497b1ba71`。
- 保存版本 MIDI 与用户验收预览逐字节一致，SHA256 `0e6db43e1d199ccbf5d07365ec7c8845b41d9a07955a34cc06f019acb1131c36`；预校验 piece 与数据库保存 piece 完全一致。完整证据：`work/melody-flow-C/adopted-pulse-relock-r26/verification.json`、`plan.json`、`saved-export`。
- 最终修整 122 个起音组 / 286 音。47–60 秒确认旋律修改数为 0；入口边界使用连续八分脉冲，47.793→47.787、48.248→48.265，间隔约478ms。
- 原 revision 25 仍在工程历史中可恢复；不要删除或重写版本历史。
- 相关22项通过；最终局部13项通过。最近完整回归810通过、唯一失败仍是既有沙箱 Windows DPAPI 测试，与音乐/保存无关；`git diff --check`仅换行警告。
- 阶段记录：`docs/iterations/v0.6-melody-flow-C.md`。固定快照：`docs/handoffs/2026-10-29-after-melody-flow-C.md`。

下一阶段 UI-U2 范围（从历史交接恢复）：

1. 将 ChatGPT 套餐账号状态、登录/重新授权、退出和模型可用性迁入 GUI，保持现有 DPAPI、授权与数据外传边界，不增加 API key 路径。
2. 在项目内展示可读分析摘要及原始报告，区分计算结果、候选、不确定性和人工确认，不把分析称为审美结论。
3. 长任务不阻塞 Tk，可取消且失败如实显示；先用合成项目和假传输，不登录真实账号、不调用模型、不处理真实样本。
4. 不得绕过未保存音符草稿守卫；保留当前范围、锁、项目事务与历史。
5. 先完整阅读 MEMORY、HANDOFF、本快照以及历史 UI-U2 必读文件；保留全部用户未提交改动。实际为 Git 仓库，但按 saved project local 工作，不自动提交或推送。

唯一接手任务已创建：`01a184fe-1c47-75c2-9c6e-b36e037134db`（piano saved project local），标题“钢琴助手：UI-U2账号与分析界面”。接手任务已开始补齐必读资料；本任务停止开发，避免并发修改。


---

# 历史交接：MF-B 旋律假设与联合诊断 → MF-C 授权边界与真实A/B（2026-10-28）

MF-B工程完成，真实音乐审美目标仍未验证。

- 新增`melody_judgment.py`：未标注多声部按确认锚点、动机复现、乐句组织、区别节奏及有节拍依据的切分形成可解释替代；最高音/绝对音高/最长音/力度不计分，证据接近时弃权，确认非旋律角色作为反证。
- 领先假设可供MF-A旋律流证据使用，但不写回角色；联合诊断把hesitation、有意停顿、rubato、切分、经过/邻音、倚音或张力、表现性跳进和同时其他声部保留为竞争解释，统一`context_required`。
- 新请求加入`melody_roles`、`melody_diagnosis`，提示升级`melody_flow_judgment_2`；旧MF-A请求形状、context、响应和重放兼容。
- 独立合成评价8项通过；相关138项通过14.34秒；完整788项中787通过、唯一既有沙箱DPAPI失败91.71秒；pip check、py_compile、diff check通过。证据在`work/melody-flow-B`。
- 未登录、调用模型、处理真实样本或做A/B。现有明确授权不覆盖新一轮真实模型外传/生成；旧耗尽许可不可复用，本地sample许可不等于外传许可。

下一MF-C先接收交接并核对授权边界：只有用户新增明确授权后，才冻结最小真实范围与原版做单轮A/B；未授权时等待或继续合成/离线评价。UI-U2/P1-B继续后移，R6暂停。固定快照`docs/handoffs/2026-10-28-after-melody-flow-B.md`，契约`docs/v0.6/MELODY_FLOW_B_CONTRACT.md`，阶段`docs/iterations/v0.6-melody-flow-B.md`。实际为Git仓库，继续saved project local，保留未提交改动、不提交/推送。恢复先查五小时额度，低于15%停止、不重置。

唯一MF-C接手任务：`01a1817d-513d-75c0-bf7e-dd90ed88e14a`（piano/saved project local），标题“钢琴助手：MF-C真实旋律A/B授权与听验”。旧任务完成归档后停止开发，避免并发修改。

---

# 历史交接：MF-A 旋律流畅性证据与入口 → MF-B 旋律假设与评价（2026-10-28）

最新用户重点是识别动机后修整旋律线、hesitation及对应伴奏，覆盖下面历史UI-U2优先级。MF-A已完成工程接入，整体音乐质量目标未完成。

- 新增piano_assistant/melody_flow.py，绑定既有连续性与旋律角色假设，提供连接/间隔、重复动机节奏及其他声部交集；未知不自动补成旋律，半音/长间隔不自动判错。
- candidates.build_request新增evidence.melody_flow，提示melody_flow_judgment_1；旧context、响应和档案重放保持兼容。
- 桌面AI生成页的“旋律流畅性与伴奏”按钮填入中英文专用要求；不发网络请求、不改草稿；正式生成沿用保存/放弃/取消守卫。
- 相关81通过19.59秒；完整780项779通过、唯一既有沙箱DPAPI失败101.81秒；pip check/diff check通过。证据work/melody-flow/{targeted,full}.xml。
- 本阶段只用合成样例和假Provider，未登录、调用模型或处理真实样本。尚未证明实际hesitation判断、核心动机或主流审美可靠。

下一MF-B：首先解决未标注多声部的旋律假设与角色歧义（当前经常insufficient_role_or_continuity），补动机识别与旋律/伴奏联合诊断的反例及独立样例，再做获授权真实样本A/B听验。不得拿最高音直接当旋律，不把长停顿或半音统一当错误。UI-U2、P1-B后移，R6暂停，旧耗尽授权不重跑。保留当前草稿契约、范围/锁及用户原版；新真实样本外传仍需相应授权。

新增必读绝对路径：

- C:\Users\29227\Desktop\piano\docs\handoffs\2026-10-28-after-melody-flow-A.md
- C:\Users\29227\Desktop\piano\docs\iterations\v0.6-melody-flow-A.md
- C:\Users\29227\Desktop\piano\docs\v0.6\MELODY_FLOW_CONTRACT.md
- C:\Users\29227\Desktop\piano\piano_assistant\melody_flow.py
- C:\Users\29227\Desktop\piano\piano_assistant\melodic_structure.py
- C:\Users\29227\Desktop\piano\piano_assistant\voice_candidates.py
- C:\Users\29227\Desktop\piano\piano_assistant\candidates.py
- C:\Users\29227\Desktop\piano\tests\test_melody_flow.py

唯一MF-B接手任务：`01a1816f-fa38-7c63-a4ba-07ce21b52b55`（piano/saved project local），标题“钢琴助手：MF-B旋律假设与流畅性评价”。接手任务已完成核验并开始实施；本任务停止开发。当前项目实际为Git仓库，继续saved project local，保留全部历史未提交改动、不提交/推送。恢复先查五小时额度，低于15%停止、不重置。

---

# 历史交接：UI-Batch-Edit（下一阶段安排以本文顶部为准）

## 当前状态

用户要求完成所有音符调整后一次保存，避免每个手势建立一个correction。本独立阶段已完成：

- 音符条左键拖动：纵向按半音移动pitch，横向移动start，保持原duration；限制在作品时长及MIDI 0–127。
- 卷帘下方Velocity区：上下拖动对应单音力度，限制1–127，不改变播放器总音量。
- 音符条或力度条右键：打开精确编辑框，可输入pitch/start/end/velocity。
- 卷帘拖动、右键精确编辑及精细校正的增删改统一进入以当前工作版本为基准的内存草稿，可连续多音修改并试听；保存前revision、工作头及分析身份不变。
- “保存全部修改”计算净差异：同音反复修改合并，改回原值和新增后删除消除无效操作；全部变化一次调用`ReviewSession.correct`，只形成一个原子correction版本。
- 继续执行当前工作头、已保存protection、source/revision、Strict/Adjacent/Free范围、所有锁、transition、MIDI及项目事务校验。失败不写半成品且保留草稿；“放弃修改”恢复基准。
- 切换/刷新/恢复/导出、保护/核对/标记、候选A/B、AI生成及关闭窗口统一提示保存、放弃或取消。Velocity只点击不再误改值。
- 中英文界面、README、根目录使用指南、正式UI需求和卷帘契约已同步。

当前不提供批量拖动、量化/吸附、拖边改时值、画入新音符或完整DAW。拖动保持时值；改时值用右键精确填写，新增/删除仍可使用“精细校正”页签。

实现文件：

- `piano_assistant/piano_roll.py`
- `piano_assistant/review_ui.py`
- `piano_assistant/ui_language.py`
- `tests/test_piano_roll_ui.py`
- `docs/v0.6/PIANO_ROLL_CONTRACT.md`
- `docs/iterations/v0.6-ui-roll-edit.md`
- `docs/iterations/v0.6-ui-batch-edit.md`

验证：合成Tk/项目会话覆盖三次连续卷帘编辑合并、两音一次提交只增加一个revision、净零修改、新增后删除、失败保留草稿、放弃恢复及力度点击无修改。相关187项通过37.17秒，`work/ui-batch-edit/targeted.xml`；完整768项中767通过，唯一既有沙箱DPAPI失败78.47秒，`work/ui-batch-edit/full.xml`。`pip check`、`git diff --check`、改动Python文件`py_compile`通过。未处理真实样本、登录账号、调用模型或修改真实项目。现有大量未提交改动属于用户项目，全部保留，不提交/推送。

## 历史计划：UI-U2（已后移）

继续桌面优先，不返回P1-B：

1. 将ChatGPT套餐账号状态、登录/重新授权、退出和模型可用性迁入GUI；保持现有DPAPI/授权/外传边界，不增加API key路径。
2. 在项目内展示可读分析摘要及原始报告，明确计算结果、候选、不确定和人工确认状态，不把分析称为审美结论。
3. 长任务不阻塞Tk，可取消且失败如实显示；先用合成项目和假传输，不登录真实账号、不调用模型、不处理真实样本。
4. 新账号/分析界面不得绕过或误清除未保存音符草稿，进入相关动作时保持新草稿契约。

另有既有最新状态：真实桌面生成的一次截断JSON已在原请求/响应不重试的前提下本地恢复并保存三候选；生产解析器的友好格式错误处理仍未修复。R6继续暂停，旧耗尽授权不重跑，真实用户样本仍只获本地sample授权。

## 必读绝对路径

- C:\Users\29227\Desktop\piano\MEMORY.md
- C:\Users\29227\Desktop\piano\HANDOFF.md
- C:\Users\29227\Desktop\piano\docs\handoffs\2026-10-26-after-ui-batch-edit.md
- C:\Users\29227\Desktop\piano\docs\iterations\v0.6-ui-batch-edit.md
- C:\Users\29227\Desktop\piano\docs\iterations\v0.6-ui-roll-edit.md
- C:\Users\29227\Desktop\piano\docs\v0.6\PIANO_ROLL_CONTRACT.md
- C:\Users\29227\Desktop\piano\docs\audits\2026-10-26-desktop-workflow-gap.md
- C:\Users\29227\Desktop\piano\piano_assistant\piano_roll.py
- C:\Users\29227\Desktop\piano\piano_assistant\review_ui.py
- C:\Users\29227\Desktop\piano\piano_assistant\ui_language.py
- C:\Users\29227\Desktop\piano\tests\test_piano_roll_ui.py
- C:\Users\29227\Desktop\piano\piano_assistant\chatgpt_auth.py
- C:\Users\29227\Desktop\piano\piano_assistant\analysis.py
- C:\Users\29227\Desktop\piano\piano_assistant\report.py

此段为2026-10-26历史交接；当前接续任务以本文顶部MF-B为准，UI-U2后移。实际为Git仓库，但按用户约定使用saved project local；保留所有未提交改动。每次恢复先查五小时额度，低于15%停止、不重置。

唯一接手任务：`01a17888-d407-7541-b733-626cb2e389d9`（piano/local），标题“钢琴助手：UI-U2账号与分析界面（批量草稿后）”。
