# 修改意图约束 v1（0.4-C）

2026-10-14 v0.6 3-B覆盖说明：冻结声部ID的音符现在禁止删除及role/hand重分配；未知归属新增音符在preserve_roles非空时拒绝。先明确解除声部保护再重新核对配置。correct已支持受限增删改，revise须source绑定，两者独立检查实际差异。新protection与旧editable_range取交集，Free或跨界授权不能解除旧范围；详见docs/v0.6/PROTECTION_CONTRACT.md。以下旧“不支持增删”和“可改受保护音标签”不再代表当前行为。

`piece.schema_version=1.0` 可选保存 `constraints`。旧作品不自动增加约束；约束独立于annotations和普通音符锁。`constrain <piece.json> <plan.json> --out <新目录>`另存子版本、分析、报告、Agent上下文、MIDI和比较，不改变音符、踏板、标签、锁、网格或来源。

## 从用户意图到计划

- “保留旋律/低音”：preserve_roles为melody/bass。保存时必须先核对全曲每个音符的role为user_confirmed；unknown、candidate或未列出的音符会返回待核对ID，不能依据最高音、音区、手标签或voice_candidates自动确认。全曲检查采用保守策略，避免未知音符中遗漏旋律；手标签不要求确认。每个要求保留的角色必须至少有一个确认音符。
- “只改某段”：editable_range保存以秒为单位的start/end。允许范围不要求声部标签；若同时要求保留声部，两类限制同时生效。未知网格时仍可使用秒数；小节/拍范围必须先用已确认TimeGrid换算并向用户核对秒级端点，接口不直接接受小节对象。不能用MIDI默认120BPM推断用户小节。
- 没有明确范围时使用null；没有保留角色时使用空列表。所有字段必须显式提供，不将省略当成清除。用户指示有歧义时先核对，Agent不能代替用户确认。

计划格式（source必须由实际当前作品生成，不能复制此占位符）：

```json
{
  "version": "1",
  "status": "user_confirmed",
  "source": {"piece_id": "实际作品ID", "version_id": "当前版本ID", "sha256": "当前完整作品的规范化指纹"},
  "preserve_roles": ["melody", "bass"],
  "editable_range": {"start": 2.0, "end": 8.0}
}
```

依据用户明确意见准备计划的Python示例：

```python
from piano_assistant.model import read_json, write_json
from piano_assistant.constraints import source_reference
piece = read_json("work/my-idea-labeled/piece.json")
# 以下角色与秒级范围仅为示例，必须换成用户实际确认内容。
write_json("constraints-plan.json", {
    "version": "1", "status": "user_confirmed", "source": source_reference(piece),
    "preserve_roles": ["melody"], "editable_range": {"start": 2.0, "end": 8.0}
})
```

source_reference使用完整piece的 `json.dumps(sort_keys=True, allow_nan=False)` 默认ASCII序列化、UTF-8编码与SHA256；不是piece文件原始字节hash。任何内容变更（即使版本ID未变）都会拒绝旧计划。失败前不创建输出目录；已存在目录拒绝覆盖。status只声明操作已被用户授权，程序不能验证声明者身份。

## 持久化和执行

保存层在计划字段之外增加`protected_notes`，每项为`{"note_id":"n000001","role":"melody"}`，按ID排序。这是保存时确认标签的快照：后续改标签不重算也不解除保护，报告保留保存时角色，不声称当前标签仍相同。相同源作品和计划产生相同版本ID；原版本保持不变。

revise检查普通持久化锁、当次plan锁以及protected_notes；任一命中即拒绝该音符的pitch/start/end/velocity编辑，包括同值编辑。范围内可编辑音符的原区间和修改后区间都必须完整落在范围内：`range.start <= note.start < note.end <= range.end`。左端可起音、右端可结束，右端不能起音；跨边界长音、从外部移入及向外移出均拒绝。端点精确比较，不通过容差放宽保护；浮点换算端点需核对。不修改踏板、网格或全曲时长。

保存/加载、analyze、annotate、confirm-grid和连续revise均校验并保留约束；网格更正不漂移已保存秒范围。受保护ID保持固定；允许修改的内声部音高/时间变化仍按0.4-A退回candidate，不使旧保护失效。未来新增/删除/复制音符时必须扩展此契约，当前不支持这些操作。

替换或解除约束必须依据用户明确意见，对最新piece重新调用constrain并提交完整新计划。`preserve_roles:[]`配合`editable_range:null`显式清除意图限制，保留一个可追溯的空约束记录；普通音符锁仍生效。annotate的locked:false只解除普通锁；revise中的空锁列表不解除任何保存约束。revise直接包含constraints/preserve_roles/editable_range会报错，防止忽略用户意图；必须先保存约束再修改。

analysis包含完整constraints；report和Agent上下文解释冻结ID和范围含义；compare用constraints_change单独呈现约束变化，音符差异仍在changes。JSON是持久化载体，MIDI不携带约束，重新导入会丢失。必须用最新子版本piece.json继续；手工篡改JSON或回到旧版本可绕过应用层保护，这不是防篡改系统。

## 验证边界

约束正确执行不代表声部标注真实准确或修改可演奏。CLI验证使用保存的24音符合成参考与模拟用户确认，不代表替真实用户批准标签。真实声部分离准确率仍未验证；没有自动自然语言理解器，意图由Agent按本契约转成显式计划。
