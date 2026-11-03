# v1 → v2 安全迁移

## 原则
新包不是用户本机进度的替代品。不要直接覆盖整个目录。先查看本机 git status／现有文件，保护未提交修改；在项目可控位置备份本次将修改的计划文件，不触碰应用源码。

## 合并步骤
1. 读取本机 CURRENT_STATE.json、DECISIONS.md、LISTENING_EVAL.csv 和 handoffs/ 最新记录。不存在时再使用 v2 初始模板。
2. 逐文件比较新版 START_HERE、ROADMAP、GOALS、提示词与本机版本；保留用户补充内容。加入 SCORE_FIRST_PILOT.md、COURSE_DEADLINE.md 和 T1–T3 提示词。
3. CURRENT_STATE.json 原位合并：保留全部原阶段结果、证据、授权原话、最新交接与本机信息；plan_version 改为 2.0，新增 T1/T2/T3 为 pending，新增 route_selection。不能将原状态统一重置 pending。
4. 默认 route_selection.preferred_trial="source_conditioned_symbolic_first"，selected_product_backend="undecided"。若原 S0 尚未完成，current_stage 保留 S0；若已完成并有证据，设下一阶段 T1。若已有真实新试验，由实际证据决定，不能覆盖它。
5. 原 S1–S3 已有成果保留，未完成项暂停后续推进；不要删除权重、虚拟环境或实验。大型模型路线仍是备选，未因本计划获得下载或推理授权。
6. 将 v2 新决策追加进现有 DECISIONS.md，避免重复编号。评分 CSV 有数据时保留原行，新增列仅作兼容扩展，不能清空或伪造评分。
7. 写 handoffs/MIGRATION-v2-日期时间.md，记录合并、冲突、保留进度和下一提示词。验证 JSON 可解析、所有提示词路径存在。只迁移计划，随后停止。

## 分支状态
新增状态 not_applicable 仅用于用户确认未选的路线，必须带决定及证据。符号模型路线通过后，若无需音频模型，S1–S3 标为 not_applicable，而不是 passed。已实际完成的历史阶段不抹掉；在备注里说明未用于当前产品路线。

## 已有 AGENTS.md
不覆盖。OPTIONAL_AGENTS_APPEND.md 仅是建议片段，需用户同意后合并，并与已有项目规则保持一致。
