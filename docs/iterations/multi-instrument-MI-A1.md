# MI-A1：多轨基础

2026-11-01后续：用户给出完整“高潮多乐器编配第一版”实施请求，范围不再限于本文件下方的旧微任务。新的工程交付、测试与未验收事项以 `docs/iterations/climax-v1.md` 和 `docs/CLIMAX_V1.md` 为准；旧契约保留，不自动改记为原计划全部音乐验收通过。

日期：2026-11-01。状态：进行中；首个有界微任务完成，阶段未验收。

## 本批次范围

新增独立 `ensemble-arrangement-1` 契约与验证器，不修改旧 `Piece 1.0`，也不复用会省略鼓轨的钢琴 MIDI 导入路径或强制钢琴音色的旧试听路径。合成夹具包含基础 WAV、小提琴、尼龙弦吉他和轻鼓事件。

已验证：共同秒级时间轴、基础音频 SHA-256/字节数绑定、旧 Piece 身份绑定且不被改写、全局唯一音符 ID、独立 program/bank/channel 路由、鼓固定 MIDI 通道 10（零基 9）、旋律乐器避开鼓通道、JSON 回读、时间越界与来源篡改拒绝。

变更文件：`piano_assistant/ensemble.py`、`tests/test_ensemble.py`、`docs/ENSEMBLE_CONTRACT.md`。

## 验证

- `python -m pytest -q tests/test_ensemble.py tests/test_midi_output.py tests/test_playback.py tests/test_pipeline.py`：33 passed。
- `python -m py_compile piano_assistant/ensemble.py tests/test_ensemble.py`：通过。
- 首次验证误引用不存在的 `tests/test_midi_io.py`，因此当次没有运行测试；随后已使用实际存在的回归文件并通过。

这些结果只证明当前数据契约、路由、来源保护及旧钢琴相关回归成立。尚未实现多轨 MIDI 导出、分轨渲染、自动音乐地图、自动编配或听觉验收。

## 额度与下一步

开始/结束快照：10080 分钟窗口均为已用 20%、剩余 80%；接口仍无独立五小时窗口。可用重置券 1 张，未使用。依 `ROADMAP.md` 不可观测五小时窗口降级为单个微任务，本批次在检查点收尾。

下一批次仍属于 MI-A1：先为此独立契约实现多轨 MIDI 导出与回读验证，确保小提琴/吉他 program 和鼓通道不丢失；随后才做独立分轨渲染最小 CLI。MI-A1 完成前不创建阶段交接任务，不开始 MI-A2。
