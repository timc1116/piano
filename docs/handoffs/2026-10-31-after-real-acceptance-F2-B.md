# v0.6 真实录音验收 F2-B 固定交接快照

日期：2026-10-31。

## 已完成

- 用户指示直接使用此前上传的录音；本地使用授权已记录，未扩展为外传、公开分发或权属声明。
- 在转录前冻结 `cs327` 全段 33.812 秒、`大涌橋路 17` 首 45 秒、`290` 首 45 秒；三个源 SHA256 不同。
- 冻结验收协议 `docs/v0.6/REAL_RECORDING_ACCEPTANCE_F2B.md`：50 ms 起音/50 cents 音高一对一匹配，每曲 P/R/F1 至少 0.75，三曲宏平均至少 0.80，匹配起音中位误差不高于 25 ms，九窗至少八窗只需 0–2 次纠错且每曲至少两窗，并要求用户逐曲确认可继续。
- Basic Pitch 与 Transkun 对三份片段的六次本地转录全部完成；源与片段哈希不变，MIDI 回读一致。
- 九个互不重叠的人工核对窗口和空白 reference draft 已生成于 `work/real-acceptance-F2-B/human-review`。
- `tests/test_reference_metrics.py` 13 项通过；F2-B 证据完整性 94 项通过；脚本编译和 diff 检查通过。
- 全程无网络、无下载、无云端模型调用、无 C1 实机、无提交推送。

## 明确未完成

- 九个 reference 仍是 draft；模型一致和分歧都不是真值，准确率必须保持未测。
- “至少一份为用户本人演奏”“三份均为手机实录”及类型覆盖仍须用户明确确认或由可核查来源证明。
- 人工纠错次数/耗时、用户确认校正 MIDI 可用、完整反馈再生成闭环、跨作品音乐价值均未完成。
- 清洁 Windows `clean_machine_acceptance=false`；用户“先不用实机”仍有效。

## 下一 F2-C

先完整读取 `MEMORY.md`、`HANDOFF.md`、本快照、`docs/v0.6/REAL_RECORDING_ACCEPTANCE_F2B.md`、`docs/iterations/v0.6-real-acceptance-F2-B.md`、`work/real-acceptance-F2-B/inputs/inputs.json` 与 `work/real-acceptance-F2-B/human-review/summary.json`。只推进人工参考与用户试听：确认来源，逐一播放九个窗口，建立完整 reviewed reference，记录纠错动作与耗时，再运行冻结评分。不得用模型输出自动填真值，不得移动样本、窗口或门槛；未经用户新授权不外传、不调用云端模型、不恢复 C1。

保留全部未提交改动，不提交或推送。完成 F2-C 前不得宣称准确率或产品验收通过，也不要递归创建额外任务。

唯一 F2-C 接手任务：`01a1913c-671c-7b92-a14b-61180b000a8a`（piano saved project local），标题“钢琴助手：人工参考与用户听验 F2-C”。
