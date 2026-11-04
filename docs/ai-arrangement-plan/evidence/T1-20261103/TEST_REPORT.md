> 2026-11-03 独立验收勘误：下列正文与1044项结果保留为历史记录。原“GUI导出回读”实际为GUI导入／编辑后直接调用底层export_bytes，未测试export handler；原SQLite发布锁说明不等于已验证竞争保存。本轮已补实际handler和真实SQLite竞争测试，结果与边界见 [新修复报告](../T1-review-fixes-20261103/TEST_REPORT.md)。新证据在旧ZIP之外，旧包未重做。此文件修改前原件保存在新证据目录before中。

# T1 实际测试与课程证据（2026-11-03）

环境：Windows，项目现有 `.venv`，基线 Git `f2d489db20759af7d8912805df40dddebc8a8b81`。开始时工作树干净；没有安装或升级依赖。所有音乐输入、提案和工程均为明确 mock，未调用模型、使用真实歌曲、渲染或播放音乐。

## 结果

- 最终全量：1044 passed、1 deselected，93.54秒。被排除的是既有 `tests/test_chatgpt_auth.py::test_dpapi_and_vault`，当前沙箱有已知 DPAPI 限制；本轮未运行、不计通过，也未读取真实凭据。
- 其中新增 T1 测试70项：`test_symbolic_m1.py` 67项，`test_symbolic_m1_ui.py` 3项。
- 前一轮相关回归151项通过，19.69秒。此后增加4项首版输入／时间／真实分块阈值测试并在最终全量运行。
- 十项课程验证：10 passed、0 failed，详见 `mock-course-final/test-records.json`。每项记录 purpose、input、operation、expected、actual、status 和 evidence_path；这是工程测试，不是学校评分结论。
- 首轮专项为62 passed、1 failed：新测试夹具误用 SQLite `assets.data`，正确字段为 `content`。修正夹具后通过，保留 `development-first.xml`，没有把首轮失败删掉。

## 十项功能测试

输入及每项操作／原始实际结果以 [test-records.json](mock-course-final/test-records.json) 为准。样例原件、请求、提案、成功输出和故意损坏的样例均在 `mock-course-final/`；名称含 missing／invalid 的文件不是可交付音乐。

| ID | 目的与操作 | 预期 | 实际 |
| --- | --- | --- | --- |
| T1-F01 | 三段速度、两次拍号、弱起起音和跨边界音符；2401个 tick 往返 | tick精确还原 | 2401/2401；960 tick=1.08秒 |
| T1-F02 | 导出结构化上下文与未知项 | 源hash／事件ID可追踪，不伪造小节与旋律 | 通过，context.json已保存 |
| T1-F03 | 写入一条音乐轨并回读，逐项比较源事件 | 原N轨完全保持，一音乐轨＋一元数据轨 | 16个源事件、2源轨保留，新增2个mock音符 |
| T1-F04 | 编辑新增音力度并回写 | 新音改动保留，源bytes不变 | 力度31回读一致，原曲保护通过 |
| T1-F05 | 非法音高128、越界end_tick、力度0 | 明确拒绝，无成功目录 | 三项均拒绝 |
| T1-F06 | 提案绑定错误源hash | source_mismatch | 拒绝，无发布 |
| T1-F07 | 请求后修改保存工程，再用旧head/revision提案 | stale_source | 当前revision1拒绝revision0请求 |
| T1-F08 | 草稿未知与未保存草稿 | 不自动保存／丢弃，明确拒绝 | 两项拒绝，无发布 |
| T1-F09 | 注入磁盘写入错误／取消 | 不留下半套成功输出 | 无目标目录，无本次pending目录 |
| T1-F10 | 使用真实400000字符分块阈值，乱序与缺块 | 正常／乱序可读，缺块拒绝 | 通过；GUI另由实际Tk测试验证 |

附加自动化覆盖：当前保存piece与MIDI的音符／轨／program／踏板／tempo／meter矛盾，过期revision及恢复相同head后的旧请求，实时Tk草稿，Windows源文件写锁、发布前草稿变化、不覆盖输出、损坏MIDI回读、重命名失败、同音重叠与复音上限、冲突tempo／meter、type0、未知拍号／默认tempo、独立人工拍网格、单块／多块／乱序／缺块／重复／混合／损坏checksum／超限／畸形分块、重复JSON字段／非法数值。

实际 Tk 测试使用真实 `ReviewWindow` 和 `ClimaxPanel.open_midi`，仅文件选择框和播放器替换为测试对象。单块／多块导入、卷帘新轨编辑、导出回读通过；坏块拒绝且原GUI文档与版本列表不变。没有声称人工点击、真实音频设备或音乐质量通过。

## 实际命令

工作目录统一为 `C:/Users/29227/Desktop/piano`。测试设置 `PYTHONDONTWRITEBYTECODE=1`；pytest另设 `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1`。以下路径已存在；复跑必须换全新输出路径，不能覆盖旧证据。

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_symbolic_m1.py -q -p no:cacheprovider --basetemp=work/T1-tests-dev1 --junitxml=work/T1-tests-dev1.xml
.\.venv\Scripts\python.exe -m pytest tests/test_symbolic_m1.py tests/test_symbolic_m1_ui.py tests/test_climax.py tests/test_climax_ui.py tests/test_time_grid.py tests/test_project_store.py -q -p no:cacheprovider --basetemp=work/T1-tests-dev2 --junitxml=work/T1-tests-dev2.xml
.\.venv\Scripts\python.exe -m pytest tests -q -p no:cacheprovider -k 'not test_dpapi_and_vault' --basetemp=work/T1-full-tests --junitxml=work/T1-full-tests.xml *> work/T1-full-tests.txt
.\.venv\Scripts\python.exe scripts/verify_symbolic_m1.py --out docs/ai-arrangement-plan/evidence/T1-20261103/mock-course-run
.\.venv\Scripts\python.exe scripts/verify_symbolic_m1.py --out docs/ai-arrangement-plan/evidence/T1-20261103/mock-course-final
git diff --check
```

`mock-course-run`是首份十项结果；之后仅补充脚本每项输入名称的准确描述，在`mock-course-final`重新实际运行并保存最终结果。两份都保留。完整测试输出副本为 [full-tests.txt](full-tests.txt) 和 [full-tests.xml](full-tests.xml)，相关回归为 [related-tests.xml](related-tests.xml)。

## 未执行与限制

未做真实音乐输入、模型选择／推理、云API、下载、音频渲染、设备播放、用户听验、M2/M3或产品默认生成接入。无用户评分或音乐验收run ID。工具输入限制、CLI关闭编辑器声明以及现有工程tempo元数据不一致时的拒绝行为见 `../../T1_CONTRACT.md`。

课程测试是这条M1链路的十项可复现功能检查，不等于已满足尚未提供的课程评分标准，也不代表十项独立产品大功能。后续应根据实际课程要求整理，不夸大范围。
