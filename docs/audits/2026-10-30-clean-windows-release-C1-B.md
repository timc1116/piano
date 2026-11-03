# 清洁 Windows 发布整改 C1-B 审计

日期：2026-10-30。

## 结论

C1-A 的两个 P0 已完成离线整改与合成验证，但没有执行真实下载、安装、虚拟机/外部机器或清洁机操作；结论仍为 `preflight_pass`，不是 `clean_machine_pass`。

## Python 首装边界

- 安装器按显式 `-Python`、`py -3.9-64`、PATH 中 `python.exe/python3.exe` 顺序选择候选。
- 每个候选都执行机器可读探针，必须同时为 CPython、3.9、64 位；不再只看版本字符串。
- 缺失或错误解释器在创建数据目录、虚拟环境和下载依赖前拒绝，并给出官方 Windows x86-64 CPython 3.9 与显式路径说明；不会自动下载 Python。
- 已存在 `.venv` 会再次验证相同三项，不合格时不覆盖。
- 默认核心安装使用完整 Windows 锁文件；可选 ChatGPT 身份依赖不再与核心离线安装捆绑。

## 数据更新与清理边界

- 三个发布入口设置 `%LOCALAPPDATA%\PianoAssistant` 数据根；四个生产路径调用点统一读取该根。
- 旧 `work/user-projects`、`work/user-samples`、`work/.chatgpt-auth`、`.cache` 先在临时树复制并逐文件核对，再原子发布；源数据永不删除。
- 项目、素材或凭据冲突在写目标前拒绝覆盖。缓存冲突保留两侧。
- 提交阶段异常会删除本轮新目标；源数据和原有目标不变。重复迁移为幂等。
- 卸载默认只删除程序目录，保留数据根；缓存、凭据、项目和素材不得合并清理。

## 验证

- C1-B专项及发布相关：63项通过，唯一失败为既有受限环境DPAPI测试。
- 完整开发机回归：894项通过，唯一失败仍为同一DPAPI测试。
- `pip check`、Python编译、PowerShell语法解析、`git diff --check`通过；diff只有既有换行提示。
- 最终候选 `work/releases/c1-b-final/piano-assistant-0.5.0-windows-source.zip`，84/84白名单文件一致，SHA256 `6CB011E10EB8B7B40E1AA15E8069C14FF6ED97E1A295055B936CD7C0223EBBA1`；门禁仍显式 `clean_machine_acceptance=false`。`work/releases/c1-b`是文档收尾前的过期中间候选，不得用于后续矩阵。

## 余留

发布身份仍为 `0.5.0/development`，完整锁仍含开发期 `pytest`，二进制模块真实导入和清洁机网络/进程观察尚未完成。这些不再阻塞两个P0的离线整改，但必须在生产发布结论前处理或明确降级。下一阶段只有得到用户对实际下载、安装和虚拟机/外部机器操作的明确批准后，才能执行清洁机矩阵。
