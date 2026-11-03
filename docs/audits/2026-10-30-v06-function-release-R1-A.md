# v0.6 功能发布收尾 R1-A 审计

日期：2026-10-30。

## 结论

本阶段关闭了清洁机审计中三个明确的离线发布功能缺口，并修复用户实际遇到的双击启动失败。应用身份从历史`0.5.0/development`改为`0.6.0rc1/release_candidate`；运行时依赖不再安装`pytest`；桌面诊断会在隔离子进程真实导入必需模块，而不只检查模块名称存在。

用户要求暂不做实机、先完成功能，因此C1-C保持暂停。本阶段是开发机工程验证与发布候选门禁，不是`clean_machine_pass`，也不替代真实录音准确率和用户音乐验收。

## 双击启动修复

`启动钢琴创作助手.vbs`原第11行含中文弯引号，且三个VBS入口均为Windows Script Host不可靠解析的无BOM UTF-8。实际双击得到`800A0409`未结束字符串常量。

- 移除消息文本中的弯引号。
- 三个VBS入口统一为UTF-16LE BOM；测试固定该编码。
- `scripts/build-windows-release.ps1`统一为UTF-8 BOM，避免Windows PowerShell 5把中文入口名解码为乱码。
- 正常Windows用户环境实际运行修复后的启动器：`cscript_exit=0`，出现标题`钢琴创作助手 · 开始`的窗口和项目`.venv`的`pythonw`进程。

## 运行时身份与诊断

- `piano_assistant.__version__=0.6.0rc1`，manifest为`release_candidate`；诊断和离线门禁拒绝`development`频道。
- `pytest`移至`requirements-dev.txt`；`requirements.txt`与Windows运行时锁均不含pytest，安装器继续只使用运行时锁。
- 必需模块先检查可发现性，再以当前解释器`-I`隔离子进程真实导入，30秒超时；坏DLL、架构错误、崩溃、超时或非零退出均产生明确失败，不拖垮诊断主进程。
- 当前开发环境真实导入NumPy、librosa、pretty-midi、mido、soundfile、imageio-ffmpeg、Tk、tkinterdnd2、ONNX Runtime和Basic Pitch全部成功；诊断为`ready`。

## 验证

- 发布/诊断/VBS专项：21项通过；最终发布专项17项通过。
- 完整回归排除受限沙箱DPAPI：896项通过；DPAPI单项在正常Windows用户权限下1项通过。
- `pip check`、修改模块`py_compile`通过。
- 最终候选：`work/releases/c1-d-function-complete/piano-assistant-0.6.0rc1-windows-source.zip`。
- SHA256：`2A326B2106137E4F86B5236416A581A3B39D64064F8FFFD868893A80B0C0A25A`。
- 离线门禁：85/85，`state=pass`、`network_access=false`、`clean_machine_acceptance=false`。

## 未完成边界

下一阶段按用户“先完成功能”要求，逐项重建M01至M13当前矩阵，只修真正缺失或不完整的产品功能。三段独立真实手机录音、人工参考、准确率门槛、跨作品音乐价值和清洁Windows矩阵属于真实/人工验收，不能伪造成代码功能已完成。发布文档中的历史开发机路径、明确卸载入口、包内校验清单/签名仍须在后续审计中决定修复或明确降级。
