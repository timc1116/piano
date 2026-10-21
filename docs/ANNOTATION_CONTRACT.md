# 音符标签与持久化锁定 v1（0.4-A）

2026-10-14 v0.6 3-B覆盖说明：锁定音符现在同时保护role/hand的值及确认状态，必须先另一次操作解除对应锁；同一更新中解锁加改标签也拒绝。片段锁、protection音锁与preserved voice均参与检查，annotate的普通解锁不解除其他层。以下0.4-A关于“锁定仍可更正标签”的表述为历史，现按docs/v0.6/PROTECTION_CONTRACT.md执行。revise计划必须绑定source；不可安全导出的元数据版本仅保留分析，状态analysis_only。

piece schema仍为1.0，可选增加 `annotations={"version":"1","notes":[...]}`。旧文件不增加默认标签、不推断旋律或手；未列出的音符视为标签未知且未锁定。JSON是持久化载体，导出/重新导入MIDI不恢复标签或锁定。

## 保存格式

每条完整记录包含 `note_id`、`role`、`hand`、`locked`：

```json
{
  "note_id": "n000003",
  "role": {"value": "melody", "status": "user_confirmed"},
  "hand": {"value": "right", "status": "candidate"},
  "locked": true
}
```

role取melody（旋律）、bass（低音）或inner（内声部）；hand取left或right。二者独立，不从音高/手自动推断声部。每维暂存一个标签；交叉、双手共享或多重角色不能表达为单一值时，保留未知/候选，后续候选分离另行设计。

每维status取unknown、candidate或user_confirmed。unknown必须value=null，其余必须是合法值；用户确认只表示标注意见，不是转录准确率或可演奏性认证。标注层不提供置信度或自动写标签；0.4-B另提供独立连续性候选及待确认草稿，见VOICE_CANDIDATES.md。记录不能重复、引用不存在音符或包含额外字段；locked只能是布尔值。

## 明确标注与解锁

`annotate <piece.json> <plan.json> --out <新目录>` 接受局部更新：

```json
{
  "version": "1",
  "status": "user_confirmed",
  "updates": [
    {"note_id": "n000003", "role": {"value": "melody", "status": "user_confirmed"}, "locked": true},
    {"note_id": "n000000", "role": {"value": "bass", "status": "candidate"}, "hand": {"value": "left", "status": "user_confirmed"}}
  ]
}
```

计划顶层status表示本次操作经过用户明确同意，不会将内部candidate自动提升为确认。Agent不能替用户确认标签、锁定或解锁；例子只是格式演示。程序校验声明，不能验证声明者身份。

updates须非空，每个note_id仅出现一次且至少更新一个字段。未指定字段保留；首次出现的音符其他字段默认未知/未锁。改变role/hand时需提供完整value/status。清除标签用unknown/null；解锁必须显式提供 `locked:false`。标签确认与锁定独立：可以锁定角色未知的音符，也可保留已确认但未锁定的标签。锁定音符仍允许用户更正标签，标签更正不会隐式解锁。

输出子版本piece/analysis、report、critique_context、revised.mid和comparison。父版本与源文件保持不变；同输入和计划产生相同版本ID。标注仅修改annotations与版本关系，不改变音符、踏板、来源、时间网格或秒级时序。所有更新先验证，错误计划不产生部分标注结果；已有输出目录拒绝覆盖。

## 修改时的约束

- revise自动读取保存的locked=true，与当次plan.locked_note_ids取并集。空/省略列表不能清除已有锁；任何对锁定音符的编辑均拒绝，包括同值编辑。
- 兼容旧plan.locked_note_ids，但现在成功修改后也将这些ID持久化；新增锁仍不能同时编辑该音符。该列表必须是无重复字符串列表且ID存在。
- 锁保护现有编辑支持的pitch/start/end/velocity；不锁全曲速度网格或标签。0.4-A不新增音符删除/复制等操作。
- 未锁定音符实际改变pitch/start/end时，已有非空role/hand标签退回candidate，保留原值供核对；其他音符不变。仅力度或同值编辑保留标签状态。重新确认仍用annotate。
- 保存/加载、analyze、confirm-grid及后续revise保留并校验annotations。analysis与Agent上下文包含标签，report显示状态与锁；自动外声部候选仍是未确认候选。compare用annotations_change单独报告变更，音符变化仍在changes。

这是一套应用层编辑约束，不是防篡改系统。手工改写JSON或重新导入MIDI会绕过/丢失元数据；继续编辑应使用最新子版本piece.json。旧版本不会追溯增加新锁。0.4-C已提供“保留旋律/低音、只改某段”的约束映射，见CONSTRAINT_CONTRACT.md；普通解锁或更正标签不会解除独立的声部保护。
