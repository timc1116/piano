# 逐组候选接受 A1-A → 清洁机发布验收（2026-10-30）

## 已完成

- 完整候选组决定：每个dependency group一次标记`accept`或`reject`，不能传任意音符或裁剪组。
- 接受一个或多个完整组时一次原子建立`group-adoption-*`工作版本；全拒绝只保存决定和历史，不移动工作头。
- 完整候选和接受子集都重新执行父版、revision、source、依赖组、安全子集、范围、普通锁、片段锁、角色保护、路由、MIDI及transition校验。
- 分组决定与整版采用互斥；提交后不能补选、改选或换路由重复采用。
- 决定、可选版本、MIDI、工作头和历史同一SQLite事务；失败完整回滚。候选/批次/父版/反馈/旧历史保留并独立重放。
- 桌面候选说明页提供多选完整组、接受/拒绝摘要和一次确认；中英文、未保存草稿守卫及后台互斥保留。

契约`docs/v0.6/CANDIDATE_GROUP_ADOPTION_CONTRACT.md`，审计`docs/audits/2026-10-30-candidate-adoption-A1-A.md`，阶段`docs/iterations/v0.6-candidate-adoption-A1-A.md`，证据`work/candidate-adoption-A1-A`。

验证：相关107项通过；完整885项通过、唯一既有沙箱DPAPI失败。`pip check`、改动Python文件`py_compile`及`git diff --check`通过。

## 边界

只使用合成项目和离线候选。未处理真实工程、账号、模型，未联网、安装、下载、提交或推送。工程通过不证明音乐质量、组划分审美正确性或可演奏性。

## 下一独立阶段

按用户既定顺序进入清洁机发布验收。开始前完整读取`MEMORY.md`、`HANDOFF.md`、本快照，以及：

- `docs/v0.6/WINDOWS_RELEASE_CONTRACT.md`
- `docs/iterations/v0.6-ui-U4B.md`
- `docs/handoffs/2026-10-29-after-ui-U4B.md`
- `piano_assistant/desktop_diagnostics.py`
- `piano_assistant/import_workflow.py`
- `scripts/build-windows-release.ps1`
- `scripts/build_release_archive.py`
- `scripts/install.ps1`
- `启动钢琴创作助手.vbs`
- `诊断钢琴创作助手.vbs`
- `安装或修复钢琴创作助手.vbs`
- `tests/test_desktop_diagnostics.py`
- `tests/test_home_ui.py`

先审计并定义清洁Windows机器的验收矩阵，不得用当前开发机既有`.venv`、缓存、模型、凭据或源码回归冒充清洁机结果。任何实际下载、安装、虚拟机/外部机器操作或真实账号/模型/素材使用须按权限与用户边界明确批准。保留全部未提交改动，不提交或推送。

唯一C1-A接手任务：`01a18c35-1712-7212-b276-ab3302863d90`（piano saved project local），标题“钢琴助手：清洁机发布验收 C1-A”。
