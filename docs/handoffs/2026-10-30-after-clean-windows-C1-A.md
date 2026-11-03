# 清洁 Windows 发布验收 C1-A → C1-B（2026-10-30）

## C1-A 已完成

C1-A只完成清洁机前置审计、验收语义/证据矩阵和当前源码候选的纯离线完整性门禁；没有进行清洁机安装或功能验收，不得写成`clean_machine_pass`。

- 契约：`docs/v0.6/CLEAN_WINDOWS_ACCEPTANCE_CONTRACT.md`
- 审计：`docs/audits/2026-10-30-clean-windows-release-C1-A.md`
- 阶段记录：`docs/iterations/v0.6-clean-windows-C1-A.md`
- 门禁：`scripts/audit_windows_release.py`
- 测试：`tests/test_windows_release_audit.py`
- 新候选：`work/releases/c1-a/piano-assistant-0.5.0-windows-source.zip`
- SHA256：`1C240BAA1D9E578E7DA60D8A16DA4BE69A358571C7FE21F884ED1D260A623D43`
- 门禁证据：`work/releases/c1-a/preflight-audit.json`，81/81当前白名单文件逐字节一致，`clean_machine_acceptance=false`。

旧U4B包SHA仍正确，但缺当前四个模块，只作历史证据，不能进入当前实机矩阵。

验证：相关18项通过；完整开发机回归888项通过，唯一既有沙箱DPAPI失败；pip/py_compile/diff通过。所有开发机结果均不冒充清洁机证据。

## C1-B 边界

优先处理两个P0发布阻塞：

1. 清洁Windows没有Python时的明确引导、解释器选择和真实x64校验；安装/依赖下载仍需相应批准，未获批准时只能离线修脚本与测试。
2. `work/user-projects`、`work/user-samples`、`work/.chatgpt-auth`、`.cache`位于安装目录，而人工更新/删除目录没有备份、迁移、卸载和默认保留规则。先定义并验证无数据丢失的更新/清理契约。

随后处理锁文件未用于安装、二进制模块只查`find_spec`、0.5.0/development身份、发布文档断链/开发机路径、可选依赖与运行依赖混装等P1/P2。

任何真实下载、安装、虚拟机/外部机器、真实账号/模型/素材仍须明确批准。未获批准时停在完整离线整改和清晰权限点。不要提交或推送，保留全部未提交改动。

唯一C1-B接手任务：`01a18c40-2702-71f3-add2-899a3c861ea6`（piano saved project local），标题“钢琴助手：清洁机发布验收 C1-B”。已要求先只确认交接并等待用户选择，不开发或递归创建任务；本任务停止开发。
