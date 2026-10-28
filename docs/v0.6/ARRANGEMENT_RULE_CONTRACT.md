# 编配规则基础契约 P0-A

2026-10-26。实现：`piano_assistant/arrangement_rules.py`。这是显式调用的研究接口，默认 Provider/UI 不使用它；不生成目标音符、不写项目、不请求模型。研究报告中的 `arrangement_rule_proposal_1` 只是草案，**不接受为可执行规则**。

## 规则 texture_rule_1

完整字段如下，所有层级拒绝额外或缺失字段：

- `version`: `texture_rule_1`；`id`: 1–64 位小写字母开头的字母/数字/下划线。
- `provenance`: `kind=project_authored`、非空 `reference`、非空 `license`。这是作者声明和追溯字段，非自动许可审核；`project_policy_pending` 不等于获准对外分发。
- `requires`: 固定 `time_basis=confirmed_beats`、`editable_role=accompaniment`。role 描述音乐用途，不授予编辑权。
- `harmony_policy`: 仅 `preserve_explicit_pitches`。保持本次明确给出的和声槽音高，不声称自动识别了原曲和声；不支持自动扩展/副属/借用。
- `cycle_quarters`: 大于 0、不超过 16 个四分音符。
- `layers`: 1–2 层；`role` 为互不重复的 `bass` 或 `inner`；每层 `events` 1–32 项。
- 每事件：`onset_quarters`、正值 `duration_quarters`、`pitch_indices`、整数 `velocity` (1–127)。同层起音严格递增，同时音写入同一事件的索引列表；起音加时值不能超过周期。
- `pitch_indices`: 1–6 个不重复整数；bass 只能 `[0]`，inner 为 0–5，执行计划须有相应排列。每个索引都计一个目标音。
- `ending`: `unchanged` 或 `omit_last_inner_attack`（后者要求 inner 层）。后续实现器只在整段最后一槽省略 inner 最后一个起音组，不省略其他槽或低音；P0-A 只校验声明。
- `on_unmet_requirements`: 仅 `unavailable`，不猜默认 C 和弦/速度/角色。

节拍数值统一为字符串 `整数` 或 `分子/分母`，非负、无空白/正负号/小数/指数/前导零；分子及分母最多四位，分母不超过 960，值不超过 256。允许 `4/4` 等价分数，禁止 eval。总规则 JSON 上限 32,000 UTF-8 字节；一个周期最多 128 个音。

## 计划 texture_plan_1

完整字段：`version`、`request_sha256`、`source`、`rule_id`、`rule_sha256`、`grid_sha256`、`span`、`source_note_ids`、`anchor_note_ids`、`role_basis`、`harmony_basis`、`slots`。

- 请求先通过现有 `validate_request`；source/request 哈希必须一致。规则 ID 与完整内容哈希同时绑定；网格哈希绑定 piece 中已有的 user_confirmed time_grid，计划不能带入替代网格或确认网格。
- `span={start_quarters,end_quarters}` 为**相对既有网格原点的绝对四分音符位置**，非相对本片段的偏移。映回秒后跨度 ≤64 秒，严格在 protection.allowed_range 及已有 constraints.editable_range 内，不跨 locked_ranges。支持既有分段速度，不量化/改写旋律时刻。
- source/anchor IDs 各 1–128 个已存在、唯一、互不交叉的音符。所有 source 完整处于 span 内，不可包含任一既有保护层锁定的音符；不使用低音阈值猜可删除伴奏。anchors 可在片段外，后续编译器须保留它们及所有未选音。
- `role_basis={status,evidence}`：status 为 `explicit_selection` 或 `candidate_hypothesis`。`harmony_basis` 同样两字段，status 为 `explicit_pitches` 或 `candidate_hypothesis`。evidence 为 1–350 字非空说明。这是可追溯主张，不升级为 user_confirmed 标签或权限；模型可以提出假设，原始锁和编辑范围仍最高优先。
- `slots` 为 1–16 个连续的和声槽。每槽严格字段 `id,start_quarters,bass_pitch,voicing`；ID 非空唯一且 ≤80 字；每槽恰好一个规则周期，槽串准确填满 span，不隐式补齐/截断。
- `bass_pitch` 为 0–127 整数；`voicing` 为 1–6 个严格升序 MIDI 整数。槽没有和弦名解析、默认根音或独立低音抽样；bass 与 inner 共用同一槽。显式音高未自动验证和声、旋律兼容、手跨度或审美。
- 首版后续实现采用完整替换选定伴奏层：删除所选源音 + 新增目标音。预算保守按 `所选源音数 + 槽数 × 每周期目标音数`，不得超过 128，句尾省略也不提前折扣；不拆组绕过。存在 preserve_roles 时直接不可用，因新增音角色未知。
- 计划 JSON 上限 64,000 字节；规则与计划校验返回深副本，不改变传入对象。

## 接口与下游责任

`parse_rule(text)`、`parse_texture_plan(text,piece,request,rule)` 用于外部 JSON，拒绝重复键/NaN/Infinity。`validate_rule(dict)`、`validate_texture_plan(piece,request,rule,dict)` 用于已解析的内部对象；内部对象无法追溯已丢失的 JSON 重复键。不存在从文件名/未知 ID 自动加载规则的后门；调用者提供明确规则并核对完整哈希。

P0-B 才实现 `texture_realizer.py` 与三个项目原创慢速流行模板，将规则映为 `phrase_target_1`，每个目标音留 rule/layer/event/slot 来源，交给现有 `compile_phrase` 再次执行锁、权限、事件/MIDI合法性与单组操作预算验证。本层通过**不代表音符已实现或最终候选有效**：音符重叠、最短时值、MIDI精度、旋律冲突及实际可奏性仍须下游检验；没有确认网格时本接口不可用，未来源起音锚点模式需独立契约。

本阶段无新增依赖；标准库 Fraction + 现有项目校验器。未移植 GPL/BSD/MIT 仓库代码或配置。自动测试只证明基础契约，不证明音乐更好听；真实流行素材试听留待模板实现与权限核对之后。
