# 跨作品音乐价值 F3-A 本地审计

日期：2026-10-31。结论：协议已冻结，材料尚不足，未调用模型。

## 审计结论

现有历史证据不能直接完成跨作品泛化：Cs327、蒲公英、三份 MAESTRO 片段均参与过编配提示／事件计划评价；《大涌橋路 17》完成 MF-C 真实反馈采用闭环；`recording-290` 已发生 F2-D 生成。换时间段、复制项目或使用候选版本都不恢复独立性。

本地发现一份尚未进入生成请求的候选材料 `Still Breathing（Edited Version）.mp3`。其 manifest 只授权本地登记和测试；对应 `.piano` 项目只有 revision 0，项目数据库中无候选、反馈或采用历史。对 `work/user-projects/generation-*` 的请求清单核对只发现 `bb53c2c6...` 与 `cd03b23...` 两组作品身份，没有 `a4b7cd72...` 源哈希；仓库文本中该哈希只存在于原 manifest。由此只能判定它“可能具备独立留出资格”，不能推断作品来源、演奏者、版权授权、A–F 类别或适合外传。

`pistachio` 仅有外部音频文件且缺少来源、作品身份和用户听辨记录，不作为补充留出。当前没有四部可确认的独立作品，也没有经用户听辨冻结的六个 A–F 案例，因此 F3-A 不生成请求。

## 冻结结果

- 六案例、至少四部作品、同作最多两案例；A–F 各一次。
- 每案例一次调用，无重试；上下文 20–45 秒、Strict 编辑 8–16 秒。
- 总体通过线为 5／6 案例、至少 3／4 作品，并强制 B 与 F 通过；任一工程硬门禁失败则总体失败。
- 生产代码当前请求版本实际为 `melody_flow_judgment_2`；`ARRANGEMENT_QUALITY_STANDARD.md` 中 `arrangement_judgment_4` 是历史状态，不能冒充当前冻结版本。
- `Still Breathing` 暂列 `provisional_local_only`；其余三个作品槽及六个类别映射均待用户确认／补充。

权威协议：`docs/v0.6/CROSS_WORK_VALUE_F3A_PROTOCOL.md`。机器计划：`work/cross-work-value-F3-A/frozen-plan.json`。

## 本阶段没有做的事

没有发送派生符号数据或音频，没有构建最终请求，没有调用模型，没有采用候选，没有修改真实项目，没有恢复 C1，没有提交或推送。
