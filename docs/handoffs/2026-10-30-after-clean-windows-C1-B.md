# 清洁 Windows 发布整改 C1-B 固定交接快照

日期：2026-10-30。

## 已完成

C1-A两个P0已完成离线整改：无Python清洁机有明确指引，安装器选择并校验CPython 3.9 x64；发布数据根迁出安装目录，旧项目、素材、凭据、缓存按复制核验且保留源副本的契约迁移，冲突不覆盖，卸载默认保留用户数据。

最终候选：`work/releases/c1-b-final/piano-assistant-0.5.0-windows-source.zip`
SHA256：`6CB011E10EB8B7B40E1AA15E8069C14FF6ED97E1A295055B936CD7C0223EBBA1`
门禁：84/84一致，`work/releases/c1-b-final/preflight-audit.json`，`clean_machine_acceptance=false`。`work/releases/c1-b`为过期中间候选。

验证：专项63项、完整894项通过；唯一失败是既有受限环境Windows DPAPI。`pip check`、Python编译、PowerShell语法解析和`git diff --check`通过。

## 必读

- `C:\Users\29227\Desktop\piano\MEMORY.md`
- `C:\Users\29227\Desktop\piano\HANDOFF.md`
- `C:\Users\29227\Desktop\piano\docs\v0.6\CLEAN_WINDOWS_ACCEPTANCE_CONTRACT.md`
- `C:\Users\29227\Desktop\piano\docs\v0.6\WINDOWS_DATA_MIGRATION_CONTRACT.md`
- `C:\Users\29227\Desktop\piano\docs\audits\2026-10-30-clean-windows-release-C1-B.md`
- `C:\Users\29227\Desktop\piano\docs\iterations\v0.6-clean-windows-C1-B.md`
- `C:\Users\29227\Desktop\piano\piano_assistant\windows_data.py`
- `C:\Users\29227\Desktop\piano\piano_assistant\desktop_diagnostics.py`
- `C:\Users\29227\Desktop\piano\scripts\install.ps1`
- `C:\Users\29227\Desktop\piano\tests\test_windows_data.py`
- `C:\Users\29227\Desktop\piano\tests\test_desktop_diagnostics.py`
- `C:\Users\29227\Desktop\piano\scripts\audit_windows_release.py`
- `C:\Users\29227\Desktop\piano\tests\test_windows_release_audit.py`

## 下一阶段边界

C1-C先只确认接收并等待用户选择。任何真实下载、安装、虚拟机/外部机器、真实账号/模型/素材仍须用户明确批准；未获批准不得执行，也不得将开发机证据写为清洁机通过。获批后从固定清洁Windows x64快照按C1-01至C1-14执行证据矩阵。

仍需后续处理的P1/P2：发布身份`0.5.0/development`、完整锁包含pytest、诊断对二进制模块尚未做安全真实导入。保留全部未提交改动，不提交或推送。

唯一C1-C接手任务：`01a18c61-3905-7f73-8d5a-175861f2e69e`（piano saved project local），标题“钢琴助手：清洁机实机验收 C1-C”。旧任务交接后停止开发。
