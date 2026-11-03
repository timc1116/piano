# v0.6 发布验收状态归并 F2-E

日期：2026-10-31。

## 结论

F2-E 只归并既有证据，不新增音乐生成或产品功能。F2-D 勘误后，原先并列的“三段真实录音／人工准确率／真实反馈闭环”已经不再是待办：F2-B 冻结协议现有三份手机录音来源、九窗人工参考、事前冻结门槛、纠错负担、三曲可用性和一份真实创作闭环的完整证据。

当前不能把 v0.6 写成发布验收完成。仍有两个彼此独立的阻塞：

1. 清洁 Windows C1 未执行。最新 `0.6.0rc1` 候选只有离线包门禁，`clean_machine_acceptance=false`；用户“先不用实机”继续有效。
2. 跨作品音乐价值未泛化。一首作品完成真实闭环、以及历史上的局部正向试听，均不能证明在独立作品和冻结 A–F 情境中稳定有价值。

## 当前状态矩阵

| 范围 | 当前状态 | 权威证据 |
|---|---|---|
| M01–M13 产品工程实现 | 完成 | `docs/audits/2026-10-30-v06-function-gap-F2-A.md` |
| 三份真实手机录音与人工参考 | 完成 F2-B 冻结协议 | `work/real-acceptance-F2-B/human-review/aggregate-metrics-v4.json` |
| 冻结转录指标与纠错门槛 | Transkun 通过，Basic Pitch 未通过 | 同上；结果如实保留，不把 Basic Pitch 写成通过 |
| 三曲可用性确认 | 完成 | `work/real-acceptance-F2-B/human-review/user-usability-confirmation.json` |
| 真实反馈再生成与采用保存闭环 | 完成 | `creation-loop-evidence.json` 与 MF-C revision 25→26 采用核验 |
| 清洁 Windows C1-01 至 C1-14 | 未执行，用户暂停 | `docs/v0.6/CLEAN_WINDOWS_ACCEPTANCE_CONTRACT.md`；最新门禁仍为 false |
| 跨作品通用音乐价值 | 未证明 | `docs/v0.6/ARRANGEMENT_QUALITY_STANDARD.md` |

## 对旧状态的更正

- `docs/v0.6/STATUS.md` 顶部此前仍把三段真实录音、人工准确率和用户完整流程列为待办；该表述已由本阶段更正。
- `docs/v0.6/IMPLEMENTATION_SPEC.md` 是规范原文，保留未勾选清单，不直接改写为结果文件；完成状态以本结果、F2-A 矩阵和 F2-B/F2-D 权威证据为准。
- `aggregate-metrics-v3.json` 数值仍正确，但闭环与总体状态由 v4 取代。

## 本阶段边界

没有调用模型、没有采用 `recording-290` 候选、没有执行 C1、没有提交或推送。机器可读归并见 `work/release-acceptance-F2-E/release-status.json`。
