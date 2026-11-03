# v0.6 真实录音人工参考与听验 F2-C 固定交接快照

日期：2026-10-31。

## 已完成

- 三份冻结样本均由用户明确确认是本人演奏、手机录制。
- 九窗逐一完成原音与双后端回放核对；最终 263 个 reviewed reference 起音、零未决，offset／力度／踏板不作为真值。
- 后续完整回放推翻 `recording-290` 开头首次确认；旧 1.0 汇总已失效，v2 删除五个用户确认的额外 C5 并重算。
- 当前 `aggregate-metrics-v3.json`：Basic Pitch 宏 P/R/F1=0.5519/0.8450/0.6666，未通过；Transkun=0.9823/1.0000/0.9909，5 误检、0 漏音，通过冻结数值门槛。v2 数值相同但尾部两个状态字段过时，已由 v3 取代。
- 八窗 0 次纠错、一窗 5 次删除，满足至少 8/9 且每曲至少两窗 0–2 次的冻结门槛。
- 用户逐曲确认 `cs327`、`大涌橋路 17` 和修正后的 `recording-290` 可代表演奏并作为修改起点。
- 源和冻结片段 hash 不变；13 项指标测试、94 项完整性检查、脚本编译、JSON 和 diff 检查通过。
- 全程未联网、未调用云端模型、未恢复 C1、未提交推送。

## 重要证据

- `docs/v0.6/REAL_RECORDING_ACCEPTANCE_F2C_RESULT.md`
- `work/real-acceptance-F2-B/human-review/f2c-acceptance-summary.json`
- `work/real-acceptance-F2-B/human-review/aggregate-metrics-v3.json`
- `work/real-acceptance-F2-B/human-review/aggregate-metrics-status.json`
- `work/real-acceptance-F2-B/human-review/review-session.json`
- `work/real-acceptance-F2-B/human-review/user-usability-confirmation.json`
- `work/real-acceptance-F2-B/human-review/recording-290/reference-0.reviewed-v2.json`
- `work/real-acceptance-F2-B/human-review/recording-290/dispute-2/manifest.json`

## 下一 F2-D

整个 v0.6 仍未完成，因为冻结协议要求至少一份真实“校正→局部生成→A/B→反馈再生成→采用保存”闭环。F2-D 开始前完整读取 `MEMORY.md`、`HANDOFF.md`、本快照、F2-B冻结协议、F2-C结果及机器可读汇总。

只选择一份用户已确认可用的修正 MIDI 做最小真实闭环。先明确本地／云端路径；任何云端生成、派生音乐数据外传或套餐调用必须取得新的明确用户授权，旧许可不得复用。保留原版、范围、锁、请求、响应、A/B、用户反馈、再生成、采用及原子保存证据；不得把准备、单次生成或用户试听冒充完整闭环。用户“先不用实机”继续有效，不恢复 C1。保留全部未提交改动，不提交或推送。

完成 F2-D 前不得宣称整个 v0.6 产品验收通过，也不要递归创建额外任务。

唯一 F2-D 接手任务：`01a191d0-04ae-7ea0-814e-cc3fa3fe1422`（piano saved project local），标题“钢琴助手：真实创作闭环 F2-D”。
