# MF-A → MF-B 固定交接（2026-10-28）

MF-A工程完成，整体旋律审美目标未完成。用户要求先识别核心动机，再修整hesitation、不流畅的旋律连接及对应伴奏；UI-U2/P1-B后移。

新增melody_flow.py生成有界只读证据：旋律角色/连续性假设、局部间隔及确认变速归一、动机对照、旋律持续期间其他声部交集。未知不补确认；不把间隔比、半音或力度差当错误。新生成请求evidence包含melody_flow_1，提示升级melody_flow_judgment_1；旧context/响应/重放不变。桌面AI生成新增中英文“旋律流畅性与伴奏”意图按钮；不发请求、不改草稿，实际生成仍走原守卫。

81相关项通过19.59秒，完整780项779通过、1个既有沙箱DPAPI失败101.81秒；pip check/diff check通过。证据work/melody-flow/{targeted,full}.xml。只有合成测试与假Provider联合修改/MIDI往返；未真实登录、生成、处理样本或听验。

下一MF-B应优先解决未标注多声部旋律身份及连续性歧义，建立hesitation与有意停顿/rubato/切分/张力反例和独立评价，再进行范围内获授权真实A/B听验。唯一接手任务已创建：`01a1816f-fa38-7c63-a4ba-07ce21b52b55`（piano/saved project local），标题“钢琴助手：MF-B旋律假设与流畅性评价”。无需重复完成本阶段，也不递归创建任务。恢复先读MEMORY/HANDOFF并查额度，低于15%停止、不重置。

## 必读绝对路径

- C:\Users\29227\Desktop\piano\MEMORY.md
- C:\Users\29227\Desktop\piano\HANDOFF.md
- C:\Users\29227\Desktop\piano\docs\iterations\v0.6-melody-flow-A.md
- C:\Users\29227\Desktop\piano\docs\v0.6\MELODY_FLOW_CONTRACT.md
- C:\Users\29227\Desktop\piano\piano_assistant\melody_flow.py
- C:\Users\29227\Desktop\piano\piano_assistant\melodic_structure.py
- C:\Users\29227\Desktop\piano\piano_assistant\voice_candidates.py
- C:\Users\29227\Desktop\piano\piano_assistant\composition_context.py
- C:\Users\29227\Desktop\piano\piano_assistant\candidates.py
- C:\Users\29227\Desktop\piano\piano_assistant\review_ui.py
- C:\Users\29227\Desktop\piano\piano_assistant\ui_language.py
- C:\Users\29227\Desktop\piano\tests\test_melody_flow.py
- C:\Users\29227\Desktop\piano\docs\v0.6\PIANO_ROLL_CONTRACT.md

保留保存/放弃/取消草稿契约、全部范围/锁/source/revision及MIDI检查；不自动采用候选。R6暂停、旧耗尽授权不重跑；不得将新功能需求推定为新增真实素材外传授权。实际是Git仓库，按约定用saved project local，保留未提交改动，不提交/推送。
