# 指法 F1-A → 逐组候选接受 A1-A（2026-10-30）

## 已完成

- `piano_assistant/fingering.py`：只读、版本绑定的 candidate-only 有限枚举；完整显式用户确认；独立文件入口。
- `fingerings` 只存 user_confirmed 完整逐音1–5手指，hand须与逐音确认一致；候选JSON不能直接冒充确认。
- 项目新增原子`fingering`版本、revision乐观锁、独立重放/恢复和CLI；确认不改音符、踏板或MIDI。
- 音高/起止/增删或手别变化移除旧确认；role变化不自动改写手指。
- 相关128项通过；完整877项通过、唯一既有沙箱DPAPI失败。112音合成谱生成3份candidate-only组合，每份覆盖112音。

契约`docs/v0.6/FINGERING_CONTRACT.md`，审计`docs/audits/2026-10-30-fingering-F1-A.md`，阶段`docs/iterations/v0.6-fingering-F1-A.md`，证据`work/fingering-F1-A`。

## 边界

规则未建模真实手掌、键盘几何、换指、拇指穿越、速度、连奏、踏板、伤病或偏好；不是可靠演奏者建议或可奏性验收。未处理真实工程/账号/模型，未联网安装，未提交推送。

## 下一 A1-A

按用户顺序进入逐组候选接受。先审计`candidate_adoption.py`、`candidate_store.py`、`candidates.py`、`review_session.py`、`review_ui.py`及相应契约/测试，定义组级接受、拒绝和部分采用的原子语义。必须重新校验候选父版、revision、source、完整依赖组、保护范围、锁、路由和MIDI；不得用restore或任意音符子集冒充采用，失败必须完整回滚，候选/父版/反馈/历史保留。首轮仅合成项目/离线候选，不做清洁机验收。

唯一接手任务：`01a18c10-9e77-7182-9c43-6dfae38da6b3`（piano saved project local），标题“钢琴助手：逐组候选接受 A1-A”。
