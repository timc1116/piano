# UI-Roll-Edit 卷帘直接编辑 → UI-U2 账号与分析可见性（2026-10-26）

## 当前状态

用户要求直接在应用钢琴卷帘中通过拖动/右键自行调整音高、时间位置与力度。本独立阶段已完成：

- 音符条左键拖动：纵向按半音移动pitch，横向移动start，保持原duration；限制在作品时长及MIDI 0–127。
- 卷帘下方Velocity区：上下拖动对应单音力度，限制1–127，不改变播放器总音量。
- 音符条或力度条右键：打开精确编辑框，可输入pitch/start/end/velocity。
- 每次释放或对话框保存均要求用户确认，之后通过`ReviewSession.correct`创建独立correction版本；不直接改SQLite或共享piece。
- 继续执行当前工作头、已保存protection、source/revision、Strict/Adjacent/Free范围、所有锁、transition、MIDI及项目事务校验。无变化、取消或失败不写版本。
- 中英文界面、README、根目录使用指南、正式UI需求和卷帘契约已同步。

当前不提供批量拖动、量化/吸附、拖边改时值、画入新音符或完整DAW。拖动保持时值；改时值用右键精确填写，新增/删除仍可使用“精细校正”页签。

实现文件：

- `piano_assistant/piano_roll.py`
- `piano_assistant/review_ui.py`
- `piano_assistant/ui_language.py`
- `tests/test_piano_roll_ui.py`
- `docs/v0.6/PIANO_ROLL_CONTRACT.md`
- `docs/iterations/v0.6-ui-roll-edit.md`

验证：合成项目的真实Tk事件完成音符拖动、力度拖动、右键精确编辑及真实对话框输入；三次编辑形成三份校正版本并核对字段/revision。相关104项通过28.26秒，`work/ui-roll-edit/targeted.xml`；完整765项中764通过，唯一既有沙箱DPAPI失败87.33秒，`work/ui-roll-edit/full.xml`。`pip check`、`git diff --check`、改动Python文件`py_compile`通过。未处理真实样本、登录账号、调用模型或生成音乐。现有大量未提交改动属于用户项目，全部保留，不提交/推送。

## 下一阶段：UI-U2

继续桌面优先，不返回P1-B：

1. 将ChatGPT套餐账号状态、登录/重新授权、退出和模型可用性迁入GUI；保持现有DPAPI/授权/外传边界，不增加API key路径。
2. 在项目内展示可读分析摘要及原始报告，明确计算结果、候选、不确定和人工确认状态，不把分析称为审美结论。
3. 长任务不阻塞Tk，可取消且失败如实显示；先用合成项目和假传输，不登录真实账号、不调用模型、不处理真实样本。

另有既有最新状态：真实桌面生成的一次截断JSON已在原请求/响应不重试的前提下本地恢复并保存三候选；生产解析器的友好格式错误处理仍未修复。R6继续暂停，旧耗尽授权不重跑，真实用户样本仍只获本地sample授权。

## 必读绝对路径

- C:\Users\29227\Desktop\piano\MEMORY.md
- C:\Users\29227\Desktop\piano\HANDOFF.md
- C:\Users\29227\Desktop\piano\docs\handoffs\2026-10-26-after-ui-roll-edit.md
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

接手首轮只读核对，不创建递归任务；用户明确继续后再实施UI-U2。实际为Git仓库，但按用户约定使用saved project local；保留所有未提交改动。每次恢复先查五小时额度，低于15%停止、不重置。

唯一接手任务：`01a17842-98a2-7883-b2d5-b57391e4599b`（piano/local），标题“钢琴助手：UI-U2账号与分析界面（卷帘编辑后）”。
