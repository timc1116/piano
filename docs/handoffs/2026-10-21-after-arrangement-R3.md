# R3 → R4 交接（2026-10-21）

项目：C:\Users\29227\Desktop\piano。R3限定原型试验已交付；整体音乐目标未完成。用户已授权按同目录local拆小阶段交接，不fork。实际有Git及大量历史未提交，保留所有改动，不reset/清理/提交。

## 必读

1. MEMORY.md、docs/iterations/v0.6-arrangement-R3.md。
2. work/arrangement-R3/cs327-once/LISTENING.md、proposal.json、mapping.json、realization-review.json、status.json、render-verification.json。
3. docs/audits/2026-10-21-arrangement-realization.md、docs/v0.6/ARRANGEMENT_QUALITY_STANDARD.md。
4. piano_assistant/arrangement_plan.py、scripts/try_phrase_arrangement.py、tests/test_arrangement_plan.py；旧candidates.py与candidate_provider.py及R2记录。

## R3交付及边界

研究编译器phrase_target_1明确源ID、锚点、目标事件和简短音乐决策，确定性映射为一个旧add/update/delete依赖组；默认Provider/UI未接入。128操作上限不变，禁止拆组规避；计划允许保留/减法，不以数量判断审美。75专项通过，手写完整伴奏替换36操作/MIDI/8锚点通过，旧5批重放/hash通过。

用户补充明确“允许”后Cs327一次真实试验成功，39.937秒/47473token。模型选23.09–28.79秒，19源音→13目标事件，13更新6删除0新增；9锚点和全部未选音不变，原hash/目标映射/MIDI重读通过。仍偏长低音及稀疏回应，不宣称解决实质重编不足。

已发现说明不一致：“保留n000099至n000101”包含实际删除n000100；结构化锚点列表未含该音。原response/proposal保留，不修改掩盖。源材料声部归属、保留和声/旋律的语义、可演奏性及美感仍未验证。

audio下Original.wav、Experimental.wav为完整同音色版本；Original-21-31s.wav、Experimental-21-31s.wav是相同21–31秒裁切，改动在裁切内2.09–7.79秒。固定音色/gain，无混响/合唱/归一化，信号验证通过。用户尚未实际反馈，不能把渲染当听验。

## 接手立即停止线

先阅读确认交接，然后等待用户对此试听的真实反馈；不要自动开发、调提示、重试或生成。这不是新纯接收阶段，不递归创建任务。旧任务在最终交付中请用户听对照：是否有意义的伴奏组织变化，还是仍像减音/拖长，是否损害推动力/旋律/情绪。没有收到反馈不能替用户判定。

R3一次明确许可已用完，attempted.txt已存在，不再运行--run，不重复抽样。肖邦/莫扎特各一次已用；德彪西未用，继续保留独立留出，不能自动消耗。后续是否采用/冻结/修正原型，依真实反馈与通用证据决定，不先把默认流程换成此原型，也不以新音数量验收。

启动查实时五小时额度，低于15%停止，不重置、忽略周额度；本轮42%→31%。无运行中的生成或测试。R3旧任务交接后停止开发。
