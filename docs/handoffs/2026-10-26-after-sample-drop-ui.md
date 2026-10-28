# 桌面素材拖放入口 → P1-B 条件爵士重配（2026-10-26）

## 当前接手事项

用户明确要求先有现有桌面界面的真实拖放入口，再继续 P 版本。该独立 UI 阶段已完成：`review-ui` 顶部新增“本地素材导入 · 拖放文件”区域和“选择文件…”按钮；Windows 由 `tkinterdnd2==0.4.3` 注册真实 `<<Drop>>`，两种入口共用 `piano_assistant/sample_ingest.py`。单个 M4A/MP3/WAV/MID/MIDI 只登记到 Git 忽略的 `work/user-samples`，经 SHA256 去重、复制后复核及原子落盘；状态明确说明不转录、不上传。TkDND 初始化失败时保留选择按钮并如实显示降级原因。

已授权的 `大涌橋路 17.m4a` 真实 Windows Tk/TkDND 回调返回 `copy`，识别为既有相同样本，媒体数 6→6，没有重复复制；原件与项目副本 SHA256 均为 `bb53c2c6e349962ad09dc68d566676ccc6e8718c85c282641a448e53875cabfd`。未转录、未创建工程、未作音乐评价、未调用模型、未上传或公开分发。当前 Codex 会话不开放原生应用画面读取，所以没有伪称截图目视通过；Tk 控件、绑定、回调和状态均已运行验证。

相关回归 124 通过；完整集 754 项中 753 通过，唯一失败仍为沙箱 Windows DPAPI `tests/test_chatgpt_auth.py::test_dpapi_and_vault`。`pip check` 无损坏依赖，`git diff --check` 通过。当前五小时已用 63%、剩余 37%，高于 15% 停止线；每次恢复先查实时五小时额度，不重置。

下一 P1-B：条件爵士重配规则。先做扩展、副属与调式借用，每条保留显式前提、目标、音级来源、旋律冲突/解决检查及不适用结果；再在同阶段范围允许时做严格属七三全音替代与有前后声部依据的经过减七。不得从“名称含7”推断属七，不把小调 V 误标副属，不把一次借用称转调。不接默认 Provider/UI，不处理真实样本，先用合成正反例；固定和声 P1-A 路径与重配候选须共享同一显式计划，不能让低音/排列沿用旧和声。

## 必读绝对路径

- C:\Users\29227\Desktop\piano\MEMORY.md
- C:\Users\29227\Desktop\piano\docs\iterations\v0.6-sample-drop-ui.md
- C:\Users\29227\Desktop\piano\docs\v0.6\SAMPLE_DROP_UI_CONTRACT.md
- C:\Users\29227\Desktop\piano\piano_assistant\sample_ingest.py
- C:\Users\29227\Desktop\piano\tests\test_sample_ingest.py
- C:\Users\29227\Desktop\piano\tests\test_sample_drop_ui.py
- C:\Users\29227\Desktop\piano\docs\iterations\v0.6-arrangement-P1-A.md
- C:\Users\29227\Desktop\piano\docs\v0.6\VOICING_SEARCH_CONTRACT.md
- C:\Users\29227\Desktop\piano\piano_assistant\voicing_search.py
- C:\Users\29227\Desktop\piano\tests\test_voicing_search.py
- C:\Users\29227\Desktop\piano\docs\audits\2026-10-22-arrangement-resource-fit.md
- C:\Users\29227\Desktop\piano\docs\v0.6\ARRANGEMENT_RULE_CONTRACT.md
- C:\Users\29227\Desktop\piano\docs\v0.6\TEXTURE_REALIZER_CONTRACT.md
- C:\Users\29227\Desktop\piano\docs\v0.6\ARRANGEMENT_QUALITY_STANDARD.md

## 证据与边界

UI 证据：`work/sample-drop-ui/related.xml`（124 passed，36.828 秒）、`full.xml`（753 passed、1 个既有沙箱 DPAPI 失败，80.726 秒）。阶段记录：`docs/iterations/v0.6-sample-drop-ui.md`；契约：`docs/v0.6/SAMPLE_DROP_UI_CONTRACT.md`；固定快照：`docs/handoffs/2026-10-26-after-sample-drop-ui.md`。

接手首轮只读确认，不递归开新任务；后续按用户指示与实时额度推进。实际是 Git 仓库，但按用户交接约定使用 local；保留全部未提交改动，不自动提交/推送。旧任务交接后停止开发。真实用户样本只获本地 sample 授权，仍未确认网格、角色或和声，不得直接套模板、外传或公开分发。R6 仍暂停；R4/R5 及三份公开生成授权已耗尽，不重跑。

唯一接手任务：`01a175f9-cb98-70f3-a0b9-0e19b8df9631`（piano/local），标题“钢琴助手：P1-B条件爵士重配（拖放入口后）”。

## 历史入口

P1-A 固定和声排列连接见 `docs/handoffs/2026-10-26-after-arrangement-P1-A.md`；P0-B/P0-A 见同日对应固定快照。旧 R4/R5/R6 状态以 MEMORY 和各阶段记录为准，不作为恢复 P1-B 的许可。
