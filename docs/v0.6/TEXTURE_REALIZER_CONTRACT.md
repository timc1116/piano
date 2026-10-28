# 慢速流行织体实现契约 P0-B

2026-10-26。实现：`piano_assistant/texture_realizer.py` 与
`piano_assistant/rules/textures/*.json`。这是显式调用的离线研究接口；默认
Provider/UI 不加载这些规则，不推断和声、声部、拍号或编辑权限，也不调用模型。

## 项目原创模板

首批规则均为4个四分音符周期，使用 `texture_rule_1` 严格契约，并只实现调用方已经明确给出的
`bass_pitch` 与升序 `voicing`：

- `pop_block`：每槽一个持续低音与一个三音柱式起音。
- `pop_bass_chord`：低音在第1、3拍起音，内声部和弦在第2、4拍回应。
- `pop_slow_broken`：低音后依次展开三个明确排列音，不自动扩展和弦。
- 三个同名 `_ending` 变体只在全片最后一个槽省略最后一组 inner 起音；低音、此前各槽及其他
  inner 起音不省略。柱式结尾因此只保留最后槽低音，属于可听验的开放收束方案，不是默认审美结论。

规则的 `project_authored` 与 license 字段是来源记录，不自动证明用户素材或未来分发获得授权。
模板没有移植调研仓库源码或配置。

## 加载与实现

- `available_texture_rules()` 返回固定目录中的精确规则ID；`load_texture_rule(id)` 只接受清单内ID，
  使用P0-A的严格JSON解析与规则校验，不能用路径穿越加载任意文件。
- `realize_texture(piece, request, rule, texture_plan)` 先完整执行P0-A规则/计划校验，再用已有、已确认的
  `TimeGrid` 将绝对拍位置映射为秒。它返回严格 `phrase_target_1` 与独立
  `texture_realization_1` 审计，不改变任何输入。
- 每个目标音的审计记录 `rule_id/rule_sha256`、slot、layer、规则事件、音高位置及音高来源。
  bass只取当前槽 `bass_pitch`；inner只取当前槽 `voicing[pitch_index]`。
- 所有目标音作为新增事件，所有已选源音由现有完整替换语义删除。P0-A在句尾省略前按“全部源删除+
  全部目标新增”保守计算128操作预算，不能用变体折扣绕过上限。
- `compile_texture(...)` 把实现结果交给现有 `compile_phrase`。最终仍由既有候选应用链独立检查请求绑定、
  编辑范围、所有锁、未选音、同轨同音重叠、最短MIDI tick、单组操作上限和MIDI可导出性。

## 明确边界

实现器不选择模板、不判断旋律/伴奏、不生成排列、不判断和声正确性或手部可奏性，不修改踏板、速度、
拍号、路由、锁或项目。`candidate_hypothesis` 仍是假设而非用户确认。编译与MIDI往返通过只证明事件及
安全边界成立；“慢速流行”、句尾收束、音色平衡、演奏负担和音乐价值仍需真实素材上的人工核对与听验。

用户于2026-10-26允许本地使用 `大涌橋路 17.m4a` 作为sample。当前只保全了哈希一致的工作副本及
授权边界，未转录、未确认网格/角色/和声、未实现该录音的候选，也未获外部上传或公开分发授权；因此
不能把该文件直接送入本接口或声称已在真实音乐上验证模板。
