# 转录后端契约 v1

0.2-A/B 已验收；已注册 Basic Pitch 和 Transkun，后者在隔离环境完成短样本验证。数据仍使用 piece schema 1.0，旧文件不要求具备新能力字段。

## 调用与输出

`TranscriptionBackend` 定义于 `piano_assistant/backends/base.py`，含不可变 `capabilities` 和 `transcribe(TranscriptionRequest) -> dict`。

请求使用源文件和本次输出目录的绝对路径；目录由 pipeline 创建，必须是新目录。适配器只负责解码、推理、保存模型中间产物及映射为 piece。公共 facade 负责验证，pipeline 负责分析、MIDI、报告和 status。旧的 `transcribe(source, output_dir)` 保持兼容。

返回完整 schema 1.0：秒级起止、源文件路径/hash、引擎名/版本/权重 hash/参数、音符 ID、origin、velocity_source、activation_score、confidence、pedals、warnings。模型没有的信息为 null 或明确 unknown，不根据模型内部 MIDI 的默认速度推断录音速度。空音符列表是允许的结果。

能力字段：name、sample_rate、pedal_estimation、offset_semantics、velocity_source、calibrated_confidence、runtime、environment。当前 Basic Pitch 的结束时间可能包含残响，力度来自激活映射，不输出踏板或校准概率。

`validate_result` 检查 piece 原有时间/音高约束、来源 hash/path、引擎名称、踏板能力、音符来源、力度来源、显式未知证据及 JSON 可序列化。无校准能力却输出 confidence 数值会报错。通过后新增 `engine.backend_contract_version` 和 `engine.capabilities`，不改变历史音符、时间或置信度字段。

## 选择与失败

`backends` 命令展示已注册的能力，不探测安装状态、不下载权重、不导入 ML runtime。`analyze --backend basic-pitch` 仅作用于音频；对 MIDI/JSON 显式使用该选项会报错，防止误认为它们重新转录。

未知后端或推理失败不会改用其他后端。pipeline 返回非零 CLI 退出码并保留 failed 状态；目录若尚未创建（例如无效输入）则不会伪造运行记录。失败输出目录不覆盖重试，另选新目录。

## 环境边界

保留 `.venv` / Python 3.9.7 的 Basic Pitch。Transkun 使用独立 `.venv-transkun` / Python 3.11.13 / PyTorch 2.5.1 CPU，输出 key-release 结束语义、模型力度、null confidence/activation_score；只将 -64 事件映射为 CC64，其他控制器保存在 raw-events.json。

Transkun 子进程适配器实现同一 Python 接口：请求/响应 JSON、显式解释器路径、参数数组调用、超时、stdout/stderr 和退出码。推理超时 600 秒；保存原始事件、资源遥测、权重/config hash 和日志。禁止让候选模型依赖修改旧环境，禁止为了接入模型删减来源或不确定性信息。

## 回归复现

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe scripts/verify_backend_migration.py --out work/0.2-A/new-verification
```

第二条命令真实运行旧音频命令、显式后端命令和旧 MIDI 命令，逐项比较 v0.1 产物，保存子进程日志；单命令超时 180 秒，输出根目录也要求不存在。基线 30 个转录音符（参考音符为 16）的多音缺陷会保留，本阶段只证明迁移兼容，不宣称准确率提升。
