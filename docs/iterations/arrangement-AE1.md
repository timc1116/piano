# AE1 / AE1.1 自动编配实验与跨作品开发验收

2026-11-02。状态：工程通路/对照完成；音乐质量提升未证实，默认生成器未替换，不交接新任务。

用户反馈CM-V1有呼吸但太明亮，本曲需史诗感、克制悲伤与强烈顶点；用户要求不再单曲修补，改做跨曲目自动编配。该诊断仅绑定该作品旧选段，不成为全局风格，也不做时间戳/和弦特例。

审计确认旧emotion_result只记录不影响生成，auto仍以密度选warm/tender；CM-V1为单曲人工谱、B5顶点人为选择；EMOPIA只在隔离研究运行、效用/许可不足未接正式生成。详见 `docs/ARRANGEMENT_AE1.md` 的逐层数据流和固定假设。

本轮新增四个arrangement_*模块，拆开证据/规划/整句片段检索编译/评测，保留旧生成器与编辑链。新增显式CLI实验入口及已有计划入口分派；无新默认、无训练或模型推理。源绑定三维情绪证据实际改变检索资格/优先级；whole-piece活动只作观察，不转为情绪。未知结构顶点保持null，原音频不冒称已被理解。没有新的自动情绪识别能力。

冻结四首既有授权作品为development：未名、C269、D404、D770。后3首固定中间三分之一仅工程覆盖，不叫自动高潮；没有未见holdout（0），没有把移调/邻片算新曲。缺少独立留出与明亮/紧张/平静确认标签。协议锁源/实现hash，家族跨split和已调参holdout拒绝，盲序seed固定，评分有无改善/不加更好/无法判断。

实际三轮执行：第一次Windows临时目录rename失败；第二次work1/work2完成后D404清单超过mido单事件1MB上限；保留两目录不覆盖。修复为32MiB总上限内400k分块+序号/SHA校验，兼容旧小清单；发布目录最多4次短重试不覆盖、可取消；样本错误独立记录。冻结AE1.1并完整跑四曲。作曲参数未按输出调优。

权威输出 `work/arrangement-AE1.1-development`，入口LISTEN.html，protocol/summary/audit-verification；每work-*有原钢琴、旧/新合奏、新独奏、多轨MIDI、生成前analysis/plan、编辑文档和固定音高/起止的expression-only对照。同一录音、同一GM40与固定velocity60/CC11=70/+23dB校准/−7dB推子，LUFS匹配。旧版是受控作曲基线，不冒充旧原样音频。没有改音源。

结果不支持推广：未名2个回应8音，排序把最高音推到87，比旧CM最高83更高，显示碰撞优先的高音区偏置，不能据此宣称听感退步但有明显机制风险；C269两片段待听；D404只3音，不足以证明完整乐句；D770候选0明确留白。未知情绪没有被改成悲伤。未进行主观听验，没有任何曲目证实改善。明确停止追加单曲规则，不替换默认模型/算法。

工程证据：4曲原轨与tempo/CC不变、MIDI回读<2ms、重建notes/CC相同、表达臂音高/起止固定、同长度/采样率/无削波；未名移除情绪证据的消融改变实际生成notes，证明数据流生效而非情绪质量。全tests962 passed/1凭据测试未运行，69.09s；之后CLI实调加入，管线12 passed。报告和源码哈希见权威输出；测试数不是音乐质量证据。

新文件：arrangement_analysis/planner/generation/evaluation.py、scripts/evaluate_arrangement.py、scripts/verify_arrangement_evaluation.py、tests/test_arrangement_pipeline.py、审计/本阶段/检查点；修改climax_countermelody分派、climax_cli实验入口、climax_midi清单、climax_render发布重试、组件清单、MEMORY/HANDOFF。

本机查询20逻辑CPU、15.668GiB RAM、RTX3060 Laptop6144MiB，生产venv无torch；CIM权限不足以其他只读途径核对，无提权。实验CPU运行，无新依赖/音源/权重、外传、付费、凭据、推送/部署。Q&A/AccoMontage/EMOPIA官方来源复查，不复制、不接入，不声称已跑模型；现有许可限制不变。

下一步：先对冻结开发对照进行五维听评并补齐独立授权样本；再检验结构规划/生成路线。当前片段自检索、碰撞排序和不确定主旋律不是成熟自动编配器，未满足用户本轮“可证实质量提升”成功标准，不能记为完成或开启小版本交接任务。
