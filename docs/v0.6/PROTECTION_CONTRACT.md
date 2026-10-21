# 编辑保护契约 v1（v0.6 3-B）

2026-10-14。秒级音符与原件不变；新配置作为独立版本保存。此子阶段提供保护与安全导出基础，核对状态、播放器、真实Provider及产品验收仍待后续。

## 用户配置

`protect` / `project-protect`接受完整对象，所有字段必需，source用constraints.source_reference当前完整piece生成（不是文件字节hash）：

```json
{
  "version": "1", "status": "user_confirmed",
  "source": {"piece_id": "实际ID", "version_id": "当前版本", "sha256": "实际完整内容指纹"},
  "mode": "Strict",
  "selection": {"start": 1, "end": 4},
  "allowed_range": {"start": 1, "end": 4},
  "included_notes": [],
  "locked_note_ids": [],
  "locked_ranges": [{"start": 2, "end": 3}]
}
```

新局部请求默认应选择Strict；配置必须明确给出mode和范围，省略不自动扩大。旧未配置protection的作品保留整个当前作品为操作范围，已有constraints仍生效；局部请求必须先保存明确范围。Strict允许范围等于selection；Adjacent允许范围必须包含selection并明确给出前后扩展端点；Free等于[0,duration_seconds)。报告/analysis/Agent上下文展示配置，compare在每项音符差异标outside_selection（前或后完整区间越出选区即true）。界面应在生成前显示实际范围。

区间为半开[start,end)，音符可在左端起音或右端结束，右端起音不在范围内。检查原位置和新位置；新增只检查新位置，删除只检查原位置。跨界音符默认不能修改。用户显式纳入时included_notes记`{"id":"音符ID","start":0.5,"end":1.5}`，必须是当前真实跨界区间；其允许区间只扩展至该保存边界，不能连续编辑逐步扩大。该例外仅属于那个已有音符，不授权其他音符或新增音符；删除后重用ID也不能继承插音越界许可。删除后保留跨界授权快照供追溯。

locked_note_ids保护音高、起止、力度、声部和手标签（含确认状态），locked_ranges保护所有与之有正长度交集的音符，包括跨界持续音及新增/移入音符。触碰端点但无交集不算占用。所有模式都受锁约束。保护层、annotations普通锁、constraints冻结声部/旧范围同时生效，替换protect不能清除其他层，Free不能突破旧editable_range。

annotate不能改受任何层保护音符的role/hand；须先单独解除对应锁，不能同一更新解锁并改标签。冻结声部的音符禁止删除；当前新增纠错音符没有已确认归属，因此preserve_roles非空时保守拒绝新增。暂不提供从音区推断归属或AI自报角色绕过保护；用户可明确清除声部约束、纠错、核对新角色，再保存约束。此限制应在后续最小界面解释。

protect是用户配置操作，可以显式替换该层配置，不能由生成候选自动调用。程序核对声明和来源，不能证明操作人的身份。手工改JSON不是受控工作流。旧版本恢复会恢复该版本全部保护，这是明确恢复动作。

## 独立差异验证与入口

correct与revise在产生副本后调用validate_transition，按实际前后音符与标签差异再次检查保护，冻结piece/source/时长、tempo/meter/time_grid、pedals、constraints/protection；禁止改变已有音符路由。当前音符编辑协议没有全局速度或踏板写入字段，不能用参数变化绕锁。confirm-grid只改变分析用定位映射，不重定时音符/MIDI，仍是独立人工元数据操作。

revise现在要求source和edits，允许附带description及locked_note_ids；拒绝其他顶层字段和edit/set未知字段，数值拒绝bool/NaN。缺失或过期source零落盘失败。旧例子与脚本已迁移绑定；历史已保存输出不重新生成。correct原严格source/operation协议不变，保存计划可以重放。

project-protect采用和纠错相同的revision、事务、原件保护及恢复机制；保存kind=protection，打开时从父版本重放protect并比较完整内容。没有任意metadata/piece替换接口。源和revision须均最新。旧.piano的initial/correction仍可读取。

## MIDI与分析状态

export_midi统一在触碰文件前预检同轨同音重叠及量化为零tick的短音。固定120BPM/960PPQ编码，tick比较不改变JSON，重奏可相接。同轨同音重叠明确拒绝；不静默缩短、拆轨或删音。

analyze及人工元数据保存允许保留不可导出的JSON、分析、报告，status为analysis_only且midi.state=unavailable并附原因，没有MIDI文件；CLI可返回0表示符号分析成功，调用者必须检查midi/state。支持导出时state=complete且midi.state=available。correct/revise文件入口预检失败零落盘，project编辑失败事务回滚；不得将analysis_only作为成功候选。未来候选入口还必须做导出重读/播放验证，不能仅凭save_artifacts成功。

已有质量/节奏的分析验收继续保留：同音重叠样本的符号分析与网格重算仍正确，但不再要求生成已知损坏的MIDI。可导出样本继续验证原件字节与时序不变。真实准确率、人工纠错、独立核对状态和统一音源试听不由本契约证明。
