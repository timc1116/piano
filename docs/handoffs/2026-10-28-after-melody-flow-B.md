# MF-B → MF-C 固定交接（2026-10-28）

MF-B可解释旋律角色与联合诊断工程阶段完成；真实作品听验尚未开始。

- `melody_role_hypotheses_1`对未标注多声部保留全部替代、证据族及反证；绝对音高/最高音/最长音/力度不计分，证据接近时弃权，确认非旋律角色排除线条。领先假设不写回标签。
- `joint_melody_diagnosis_1`输出hesitation、有意呼吸、rubato、切分、经过/邻音、倚音或张力、表现性跳进的竞争解释，并列同一连接期间其他声部交集；所有结果为`context_required`，不自动判错或编辑。
- MF-A flow可显式使用MF-B领先假设且标明来源；角色歧义时不做hesitation诊断。
- 请求新增`melody_roles`和`melody_diagnosis`，提示升级`melody_flow_judgment_2`；旧MF-A请求、context、响应协议和档案验证兼容。source/revision、范围/锁、MIDI、原版/候选未采用、桌面草稿守卫不变。
- 独立合成评价8项；相关138项通过14.34秒；完整788项中787通过，唯一既有沙箱DPAPI失败，91.71秒。`pip check`、`py_compile`、`git diff --check`通过。证据`work/melody-flow-B/{targeted,full}.xml`。
- 只使用合成音符和离线假Provider；未登录、调用模型、处理真实样本或进行真实A/B，也未提交/推送。

MF-C首先核对授权，不得直接生成：当前没有覆盖新一轮真实模型外传/生成的明确授权；旧耗尽授权不可复用，本地sample许可不等于外传许可，新功能需求也不构成授权。若用户明确授权，再冻结最小范围、原版和请求，做单轮原版/候选A/B并记录听感；若未授权，只能继续本地合成/离线评价或等待。不能把MF-B通过宣称为真实主流审美可靠。

必读绝对路径：

- `C:\Users\29227\Desktop\piano\MEMORY.md`
- `C:\Users\29227\Desktop\piano\HANDOFF.md`
- `C:\Users\29227\Desktop\piano\docs\handoffs\2026-10-28-after-melody-flow-B.md`
- `C:\Users\29227\Desktop\piano\docs\iterations\v0.6-melody-flow-B.md`
- `C:\Users\29227\Desktop\piano\docs\v0.6\MELODY_FLOW_B_CONTRACT.md`
- `C:\Users\29227\Desktop\piano\piano_assistant\melody_judgment.py`
- `C:\Users\29227\Desktop\piano\piano_assistant\melody_flow.py`
- `C:\Users\29227\Desktop\piano\piano_assistant\candidates.py`
- `C:\Users\29227\Desktop\piano\tests\test_melody_judgment.py`
- `C:\Users\29227\Desktop\piano\tests\test_melody_flow.py`
- `C:\Users\29227\Desktop\piano\docs\v0.6\MELODY_FLOW_CONTRACT.md`
- `C:\Users\29227\Desktop\piano\docs\v0.6\PIANO_ROLL_CONTRACT.md`

UI-U2/P1-B继续后移，R6暂停。实际是Git仓库，但按约定使用saved project local，保留全部未提交改动，不提交/推送。每次恢复先查五小时额度，低于15%停止、不重置。完成下一独立阶段时只创建一个后续接手任务。

唯一MF-C接手任务：`01a1817d-513d-75c0-bf7e-dd90ed88e14a`（piano/saved project local），标题“钢琴助手：MF-C真实旋律A/B授权与听验”。
