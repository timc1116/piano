# v0.6 跨作品音乐价值 F3-A 固定交接快照

日期：2026-10-31。

## 已完成

F3-A 仅做本地只读审计与事前冻结。权威协议为 `docs/v0.6/CROSS_WORK_VALUE_F3A_PROTOCOL.md`，机器计划为 `work/cross-work-value-F3-A/frozen-plan.json`，审计为 `docs/audits/2026-10-31-cross-work-value-F3-A.md`，阶段记录为 `docs/iterations/v0.6-cross-work-value-F3-A.md`。

冻结要求：A–F六案例、至少四部独立作品、同作最多两例、每例最多一次调用、20–45秒上下文／8–16秒Strict编辑范围；总体需至少5/6案例、3/4作品通过，且B与F强制通过，工程硬门禁失败不能由主观喜欢覆盖。

## 材料状态

Cs327、蒲公英、大涌橋路17、recording-290和三份MAESTRO均已成为开发或已用样本，不能再计独立留出。

唯一可能合格的新本地候选是 `Still Breathing（Edited Version）`：

- 源：`work/user-samples/2026-10-28-a4b7cd72daa5/sample.mp3`
- 源SHA256：`A4B7CD72DAA5C4B547A8F07347F43157A2FB65D880CFC05F6B2A084E849F78BA`
- 项目：`work/user-projects/Still-Breathing-Edited-Version-a4b7cd72.piano`
- 项目SHA256：`84B86F16D403D0E5A03F3258E7A3B8D4FEDCF49EA6A1B451BA42FB4D4F90026F`
- 仅revision0/original，798音、34踏板、约232.846秒；未发现历史生成请求。

它仍只有本地测试许可。用户尚未确认来源身份、可用于本次评价、A–F情境或派生符号数据外传；另缺至少三部独立作品。

## 下一 F3-B

只收集并冻结：

1. Still Breathing 的来源／演奏身份和私下评价权；
2. 是否允许只发送指定范围的派生符号音符、节拍、踏板和分析摘要，默认不发送原始音频、路径、身份或哈希；
3. 至少三部新的独立作品；
4. 用户实际听辨确认的A–F类别、20–45秒上下文和8–16秒编辑范围。

材料未齐前不构建最终请求。任何模型调用前必须逐案例重新说明作品、派生数据、范围、调用次数、服务、模型与账户路径，并取得新的明确授权。不得复用旧许可，不得用旧开发样本补数。

实际生产请求版本为`melody_flow_judgment_2`，不是历史`arrangement_judgment_4`；代码hash已冻结。继续暂停C1，不采用recording-290候选，不提交或推送。

唯一F3-B接手任务：`01a191fa-a9aa-7e20-85d9-bd7c01bad06f`（piano saved project local），标题“钢琴助手：跨作品材料确认 F3-B”。接手任务只确认并等待用户材料，不自动生成或递归交接。
