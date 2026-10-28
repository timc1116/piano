# 音乐编配开源资源适配研究与实施提案

日期：2026-10-22。范围：用户列出的十个仓库、现有编配链路、可借鉴的方法与实施顺序。结论基于 README、目录、许可证、依赖清单及下列关键源码静态阅读；没有运行第三方项目、下载权重、安装依赖、训练模型或进行音乐生成。算法效果与运行兼容性未经实测。少量参考源码位于 `work/arrangement-resource-audit/`，不接入生产、不随项目发布。

## 1. 核心结论

建议在现有系统上增加“结构化编配计划 → 有界候选搜索 → 音型实现”的中间层，优先解决流行钢琴伴奏组织与声部连接，再扩大爵士重配和声。当前已有音符增删、完整上下文、权限保护和事件编译器，继续扩充提示里的技法名称不足以确保技法真正落实。

最有价值的组合是：

1. 借鉴 AccoMontage 的乐句级选择与过渡约束；早期用自行编写的小型音型库，不先引入其模型与曲库。
2. 借鉴 Impro-Visor 的音符功能、节奏规则、和弦音优先级和手部音域约束；自行实现适合独奏钢琴的规则。
3. 借鉴 MusicLang 的相对音高/节奏表示、固定声部与移动代价；继续使用已有 music21 做音名、音程、和弦构成核验。
4. 参考 GenreGrid 的配置分层，但把随机概率改为有前提、目标、保护条件和失败结果的规则。
5. POP909 优先作为流行音乐结构与评测设计参考，实际数据使用另行核对；Jazz Corpus 适合作为和声上下文统计参考，不是旋律兼容或钢琴可奏性的答案。

这次用户明确要求先研究，因此 R6 发送、预检修复与生成继续暂停。研究报告完成不等于实施批准，也不构成开发小阶段验收。

## 2. 现有系统：可复用基础与真正缺口

| 当前文件 | 已有能力 | 本提案要补的部分 |
|---|---|---|
| `piano_assistant/harmonic_windows.py`、`functional_harmony.py` | 和弦竞争解释、条件调性/功能判断；允许未知 | 从多个解释中产生带旋律兼容条件的重配候选，保留解释来源 |
| `voice_candidates.py`、`voice_leading.py` | 条件声部线条、共同音/移动等分析 | 生成用的全声部配对、跨和弦路径优化与手部负担检查；不能把推断线条当用户确认 |
| `composition_context.py`、`expression_evidence.py` | 局部/全局密度、音区、动机、空隙和起音间距；证据精简 | 功能层音型、段落目标、可执行织体语法；当前密度是所有音符统计，不等于伴奏密度或情绪 |
| `candidates.py`、`candidate_provider.py` | 已明确区分和声/织体，支持 add/update/delete、128操作限制 | 输出目前仍主要靠模型直接决定事件，缺可核验的规则选择、排列路径和音型实例化 |
| `arrangement_plan.py::compile_phrase` | 研究入口：选定源层 → 完整目标事件 → 一个原子依赖组；锚点/未选音保护 | 在其前面增加结构化规划与实现器。它尚未接入默认 Provider；不能误称产品已具备计划层 |
| `time_grid.py`、`protection.py`、`project_store.py` | 确认网格、秒级事件、范围/锁、原件及历史 | 为拍级音型提供显式时间映射，保持原件和授权边界 |

当前环境为 Python 3.9.7、music21 8.3.0、mido 1.3.3、NumPy 1.26.4、pretty_midi 0.2.10。依赖以本项目 requirements 为准。研究中同时读取了 music21 **v8.3.0** 的相关源码，避免直接套用主分支接口。

R4 的正向听验说明一次流行织体发展可行；R5 的“听不出来”和材料不合适说明该案例没有可感知改进证据。二者都不能单独定位模型、提示或实现器的因果，更不能证明跨作品能力。

## 3. 十个资源的具体适配判断

### 3.1 Illustrated Harmony：适合作技法展示，不作为严谨替代引擎

- 实际结构：单文件浏览器应用；React CDN、Web Audio、手写 MIDI 导出。README 所称 AI 引擎在这条路径是本地算法，不调用模型。
- 已读：`README.md`、`LICENSE`、`index.html` 的 `voiceLead`、`applyJazzExtensions`、`applyTritoneSubs`、`applyModalInterchange`、`applySecondaryDominants`。
- 借鉴：技法分组、替代前后解释、每个和弦保留功能信息。
- 源码限制：`applyTritoneSubs` 用 `chord.includes('7') && quality !== 'dim'` 判断，并未严格限定属七性质；`Cmaj7` 等可进入错误替代分支。`voiceLead` 为每个新音分别找最近旧音，缺一对一配对；副属替换没有验证原旋律和解决时刻。这些是静态逻辑发现，未运行演示。
- 依赖与许可：浏览器 JS，MIT；无需引入 React 到本项目。优先级 P2，只借鉴组织方式。
- [源码定位](https://github.com/surigadu/illustratedharmony/blob/77a804494b195d5453efaeec29c4205a0170087c/index.html#L559)、[许可证](https://github.com/surigadu/illustratedharmony/blob/77a804494b195d5453efaeec29c4205a0170087c/LICENSE)。

### 3.2 Impro-Visor：爵士排列与伴奏语法的重要参考

- 已读：`README.txt`、`LICENSE.txt`、`styles/ballad.sty`、`styles/swing.sty`、`src/imp/voicing/VoicingGenerator.java`，以及 GuideLineGenerator、HandManager、Substitution 的相关源码。
- 规则结构：style 中独立保存 bass/chord/drum patterns、规则序列、权重、swing 和音域；可参考其分层方式建立自己的节奏事件语法。
- `VoicingGenerator.calculate` 根据和弦优先音、色彩音、前一排列及半音/全音邻接加权选择；支持 rootless 和左右手范围。它包含随机选择，不保证全曲最优或本项目的旋律锁。
- `src/imp/guidetone/GuideLineGenerator.java` 将线条方向、起始级数、音域、时值与和弦进行结合；可用于设计导向音目标。`HandManager.java` 提供手部区间管理思路。
- 适配：独奏钢琴须在旋律占用后分配伴奏；不能直接照搬乐队伴奏的双手排列。无根排列也需明确由低音层承担根音或允许省略。
- 依赖与许可：Java，README 推荐 Java 1.8；根许可证 GPL-2.0，具体文件头仍须逐项核对。P1 方法参考；暂不嵌入 Java 或复制 GPL 实现。
- [排列算法](https://github.com/Impro-Visor/Impro-Visor/blob/550bbb554962249aceb0e82a72142e3e5b3c0d4a/src/imp/voicing/VoicingGenerator.java)、[伴奏样式](https://github.com/Impro-Visor/Impro-Visor/blob/550bbb554962249aceb0e82a72142e3e5b3c0d4a/styles/ballad.sty)、[许可](https://github.com/Impro-Visor/Impro-Visor/blob/550bbb554962249aceb0e82a72142e3e5b3c0d4a/LICENSE.txt)。

### 3.3 Jazz Chord Progressions Corpus：统计先验，许可未明

- README 描述约2612首、134182个和弦，来源包括 Impro-Visor 的 Imaginary Book；同曲可能有不同和声版本。
- 已读 `Code_Contrafact_Experiment/ChordProgUtils.py` 中解析/罗马数字/移调路径，以及 `ChordVecUtils.py` 的共现与膜面积距离实现。`SongDB/` 是逐曲文本，和弦在小节内平分时值；不能当原演奏节奏。
- 借鉴：把进行移到相对调性，保留 chord quality、低音、时值与上下文；共现矩阵可作候选先验，膜面积方法可研究进行相似性。共现高不等于当前旋律下好听，也不直接生成钢琴织体。
- 依赖：NumPy、pandas、SciPy、gensim、texttable 等；其旧固定依赖不宜混装现环境。
- 许可：GitHub 元数据无可识别许可证，已查目录无独立 LICENSE；README 要求引用论文，引用要求不等同代码/数据再利用授权。P3；先参考方法，复制代码、导入或分发语料前补许可确认。
- [README](https://github.com/carey-bunks/Jazz-Chord-Progressions-Corpus/blob/11479913082ec803819335f269051ea19890b091/README.md)、[共现实现](https://github.com/carey-bunks/Jazz-Chord-Progressions-Corpus/blob/11479913082ec803819335f269051ea19890b091/Code_Contrafact_Experiment/ChordVecUtils.py)。

### 3.4 AccoMontage2：和声规划与织体生成分层，方法高度相关

- 已读 `docs/README.md`、`requirements.txt`、`chorderator/utils/models/DP.py` 的 solve、旋律匹配与过渡评分，以及 `PostProcessor.py` 的候选筛选入口。
- DP 把旋律与和弦的局部匹配、模板信息、相邻乐句过渡结合。适合参考“局部能成立 + 整段能连接”的候选搜索，而非逐和弦独立选择。
- 文档的 `set_meta` 要求调性；支持4/4，分句接口限4/8小节。`set_texture_prefilter` 分别控制水平节奏密度与垂直声部数量；风格标签包括 pop_standard/pop_complex/r&b/dark，并不等于完整爵士技法系统。
- 依赖：torch、NumPy、pandas、pretty_midi 等，以及外部二进制资料；和声数据来自 Niko 整理集。根 MIT 不能自动代表第三方数据与所有权重权利。
- P1 借鉴分层和动态规划；P3 隔离验证完整模型。当前未知网格、混合声部和自由速度输入不能直接适配其标准接口。
- [接口文档](https://github.com/billyblu2000/AccoMontage2/blob/39184ae5cd8be1de289d116d12b69892a034f1b6/docs/README.md)、[DP](https://github.com/billyblu2000/AccoMontage2/blob/39184ae5cd8be1de289d116d12b69892a034f1b6/chorderator/utils/models/DP.py)。

### 3.5 AccoMontage：最值得借鉴的乐句织体方法

- 已读 `readme.md`、`AccoMontage/AccoMontage.py` 中 `set_premises`、`dp_search`、`re_harmonization`、`get_texture_filter`，以及 `acc_utils.py` 的特征与相似度。
- 核心：按句长检索伴奏参考，结合旋律节奏相似度、和声 TIV 相似度和跨句边权进行 DP，再将选中织体适配到目标和声。HD 是网格起音占比，VD 是节拍位置的同时音数统计，并分五档；这些是代理特征，不是确认声部数。
- 新版 README 支持1–16小节、指定旋律轨、复杂和弦与力度/踏板；仍有拍级和弦量化。不要把 AccoMontage2 的4/8小节限制反套给新版 AccoMontage。
- `set_premises` 和实现路径显式使用 CUDA、外部 checkpoint/npz；有 `allow_pickle=True`/`torch.load`，不可把未知下载文件直接在主环境反序列化。
- 根 MIT；外部权重、POP909参考库、嵌套模块分别检查。P1 借鉴“乐句路径 + 密度双轴”；P3 做模型隔离实验。现有 RTX3060 6GB 是否足够未实测。
- [主算法](https://github.com/zhaojw1998/AccoMontage/blob/9630afe08eb2e90b0b94fcf97154d9385fda5e4c/AccoMontage/AccoMontage.py)、[新版说明](https://github.com/zhaojw1998/AccoMontage/blob/9630afe08eb2e90b0b94fcf97154d9385fda5e4c/readme.md)。

### 3.6 GenreGrid：配置方式值得借鉴，随机风格参数不能替代音乐约束

- 已读 `backend/app/styles/jazz.json`、`services/style_loader.py`、`generators/chords.py` 的排列/替代/和声共享路径及 `generators/bass.py` 的 walking 相关路径。
- JSON 独立配置进行、扩展音、切分、伴奏模式、音区与低音；`resolve_progression` 让不同声部使用同一已解析和声。`apply_chromatic_color` 会观察下一目标和弦并保留末尾落点；值得借鉴这一共享计划。
- `_voice_lead` 与 `_movement_score` 考虑多个音的移动；但许多选择仍概率触发。现有 `_apply_substitution` 中将小调 v→V 注释成副属不严谨；这可只是小调自身属和弦。不能把注释当乐理真值。
- `style_loader` 对缺字段主要记录 warning，不能承担本项目严格规则验证。目标是多乐器生成，不能直接合并各轨当作两只手可奏的钢琴。
- 依赖：Python 后端/FastAPI/Pydantic/mido，源码使用3.10风格类型语法；前端 Vue。GPL-3.0，已读文件头为3或以后版本。P1 配置设计参考，暂不直接引入。
- [配置](https://github.com/TwDover/GenreGrid/blob/3b086c0c0277e0fd9b7665ff0f435f585f0c29da/backend/app/styles/jazz.json)、[生成器](https://github.com/TwDover/GenreGrid/blob/3b086c0c0277e0fd9b7665ff0f435f585f0c29da/backend/app/generators/chords.py)、[数据许可说明](https://github.com/TwDover/GenreGrid/blob/3b086c0c0277e0fd9b7665ff0f435f585f0c29da/DATA_LICENSES.md)。

### 3.7 music21：沿用现有版本作符号工具

- 实读 v8.3.0 的 `music21/harmony.py::ChordSymbol/chordSymbolFromChord`、`roman.py::RomanNumeral/romanNumeralFromChord`、`voiceLeading.py::VoiceLeadingQuartet` 相关位置。
- 可用来构造带拼写的扩展/变化音、解释罗马数字、检查已明确配对的声部交叉与平行关系。它不能替代可靠旋律识别、自动审美选择或两手演奏验证。
- 爵士与流行不应统一禁止平行五八度；这些应是风格相关软代价，用户锁与音域边界才是硬约束。MIDI半音编号不足以唯一恢复 C# / Db 的功能拼写，须在候选和声中保留 spelling。
- BSD-3-Clause；附带 corpus 另有权利说明。项目已经安装8.3.0，P0复用，无需为了本提案升级Python或music21。
- [和弦源码](https://github.com/cuthbertLab/music21/blob/v8.3.0/music21/harmony.py)、[声部关系](https://github.com/cuthbertLab/music21/blob/v8.3.0/music21/voiceLeading.py)、[实际许可文件](https://github.com/cuthbertLab/music21/blob/v8.3.0/music21/license.txt)（根LICENSE指向该文件）。

### 3.8 MusicLang：相对表示与模式迁移比整包依赖更适合

- 已读 `musiclang/transform/composing/pattern.py`、`voice_leading.py`，并检查 `analyze/pattern_analyzer.py`；README 明确预测模型另拆为 musiclang_predict。
- Pattern 用相对音符、分数时值和声部字典表示，可序列化并投射到不同和弦。VoiceLeading 支持 fixed_voices、种子及移动/交叉/平行规则的优化。
- 重要边界：该 voice-leading 实现以每个和弦内各声部的首音建立优化数组，不能据此宣称检查了所有分解音型；`change_octave_fixed` 默认可允许固定声部八度变化，不能等同本项目硬锁。
- 依赖清单含 music21==8.1.0、mido==1.2.10、TensorFlow、partitura、miditok 等，与当前环境有版本冲突。P1 自行实现小型相对模式结构，P3 隔离运行整包。
- 许可有冲突：README称BSD-3-Clause，实际 `LICENSE.md` 为BSD-2-Clause，GitHub识别也为BSD-2-Clause。复制前应确认固定版本许可边界；嵌套组件及独立预测模型另查，不能把基库许可外推到模型。
- [模式](https://github.com/MusicLang/musiclang/blob/6d1f4afc88cdbc7be3635862cafd980e41e77f67/musiclang/transform/composing/pattern.py)、[优化器](https://github.com/MusicLang/musiclang/blob/6d1f4afc88cdbc7be3635862cafd980e41e77f67/musiclang/transform/composing/voice_leading.py)、[许可证](https://github.com/MusicLang/musiclang/blob/6d1f4afc88cdbc7be3635862cafd980e41e77f67/LICENSE.md)。

### 3.9 Tonal.js：轻量排列字典参考，Python端无需再加JS运行时

- 已读 `packages/voicing/index.ts` 的 search/get/sequence、`voicing-dictionary/data.ts`、`voice-leading/index.ts`。
- 相对音程字典展开到指定音域得到多个排列；left-hand 字典含无根形式。可借鉴“和弦质量 → 相对音程组 → 音域候选”的数据设计。
- 默认 `topNoteDiff` 仅按最高音距离排序，不能代表全部声部平滑。字典项也须逐项核对音程拼写，不能视为通用权威；无匹配时 search 返回空列表，适配器应明确处理。
- JS/TypeScript 与 @tonaljs 子模块；MIT。P2，未来Web界面可评估直接依赖；当前Python项目使用已有music21实现相同确定性需求。
- [排列枚举](https://github.com/tonaljs/tonal/blob/e555422aef910daa87cb924028f71f0a013f3ed7/packages/voicing/index.ts)、[默认连接](https://github.com/tonaljs/tonal/blob/e555422aef910daa87cb924028f71f0a013f3ed7/packages/voice-leading/index.ts)。

### 3.10 POP909：最贴合流行场景的数据参考，导入应尊重真实标注

- README说明 MIDI含 MELODY、BRIDGE（副旋律）、PIANO（伴奏）轨；另有和弦、节拍、调性文件与同曲版本。
- 已核对 `POP909/001/chord_midi.txt`、`beat_midi.txt` 和根 LICENSE；README还提供 `data_process.ipynb` 入口，本次未运行或审查完整notebook。
- 一个具体导入陷阱：README节拍字段描述与001样本不完全一致，实际样本有三列，不能直接把第二列当连续拍序号；须核对论文/生成代码后定义解析器。和弦 `N` 应保留未知/无和弦，不能补成C大调。
- 借鉴：按旋律活跃度、伴奏起音密度、垂直音数和音域跨度提取特征；同曲不同版本必须留在同一评测分组。BRIDGE轨名不表示歌曲“桥段”。
- 仓库根MIT已核实，但其歌曲、改编、演奏及外部数据的权利不能仅凭仓库标签推定。GenreGrid称其research/academic，不是POP909官方许可替代证据；本报告不将POP909断言为明确“仅学术”许可。实际下载、外传和产品分发分别确认用途。
- 数据格式研究P1，许可确认后流行作品评测P2；不需要为读取MIDI引入Magenta/TensorFlow。
- [README](https://github.com/music-x-lab/POP909-Dataset/blob/d83e6edba6872a704f5d3b8b32f5cb540088dae6/README.md)、[样本](https://github.com/music-x-lab/POP909-Dataset/tree/d83e6edba6872a704f5d3b8b32f5cb540088dae6/POP909/001)、[LICENSE](https://github.com/music-x-lab/POP909-Dataset/blob/d83e6edba6872a704f5d3b8b32f5cb540088dae6/LICENSE)。

## 4. 拟议技术方案（尚未实施）

流程：已保护的源事件与证据 → 乐句/角色假设 → 和声候选与织体候选 → 联合搜索排列路径 → 实现目标事件 → 原有编译/权限校验 → 同音源试听。

模型负责选表达方向、解释取舍、选择或提出候选计划。程序负责构造合法音高/时值、展开音型、计算移动和负担、校验锁与真实改动。不要求模型凭文字自称“已爵士化”就视为成功。

### 4.1 可执行重配规则

| 技法 | 实现所需条件 | 生成方式 | 必须检查 |
|---|---|---|---|
| 7/9/11/13扩展 | 原和弦质量及旋律持续音有解释 | 保持功能，枚举兼容扩展与可省略音 | 三音/七音的身份、旋律半音冲突、低音浑浊；不能把所有和弦加七音 |
| 副属 V/x | 下一目标x及其到达时间明确 | 目标根音上方纯五度构成属和弦；例C调A7→Dm | 目标确实出现、导向音解决、旋律允许C#等变化音；不是单纯升高任意音 |
| 副ii–V | 目标和声及可分配时值足够 | 在原权限内展开指向x的ii–V | 不挤压旋律、不越界、不改变未授权落点 |
| 三全音替代 | 属七功能及解决方向明确 | 例G7→Db7→C，保留导向音关系并调整低音 | 属七性质、旋律与Db7扩展兼容、半音低音解决；排除maj7/m7一概替换 |
| 调式借用 | 主调与平行调假设足够可靠 | 如C大调借Fm、Ab或Bb，保留来源调式 | E/Eb、A/Ab等旋律冲突；借用不必构成转调 |
| 减七经过/半音连接 | 前后和弦和至少一条可追踪声部 | 枚举共同音与半音趋近路径 | 不能只因相邻根音差半音就判适用 |
| 暂时离调与转调 | 前者有回归目标，后者需更长段落证据与用户意图 | 在计划里记录目标调、期限、回归/落点 | 不把副属或一次借和弦误报为整段转调 |

以上是拟议规则，不宣称任一仓库已完整正确实现。每条必须有 requires、target、allowed transforms、hard checks、soft costs、fallback 和来源；保留“不改”的合法候选。

### 4.2 织体词汇与实现语法

| 织体 | 必备字段与生成重点 | 与旋律、可奏性的关系 |
|---|---|---|
| 柱式 | 起音组、和弦音集合、排列、时值/重音 | 同时音数与手跨度；长音仍需看踏板残响 |
| 分解和弦 | 相对声部索引序列、节奏槽、重音、句尾变体 | 不自动变快；保留重复音型身份 |
| 琶音 | 音级/排列路径、方向、转折、跨八度范围 | 限跳跃和运动速度，不能仅循环根三五 |
| 切分comping | 拍位、预先起音/延续、休止、每次排列 | 须确认节拍映射，旋律活跃时可减少攻击 |
| Walking bass | 每拍目标、和弦音/音阶音/半音趋近、下一根音 | 必须考虑右手旋律与和弦同时占用；并非所有流行曲默认适用 |
| Countermelody | 动机来源、轮廓、节奏互补、音域与解决 | 不覆盖主旋律，不把旋律所有空隙填满；身份不明时禁用或缩小范围 |
| 低音+和弦/持续音/混合 | 各功能层独立起音与密度，跨句切换规则 | 固定低音音符与CC64踏板事件分别处理 |

“水平密度”和“垂直厚度”分开调节：少量起音也能有宽排列，多起音也可以是单线。低音频率、和声更替率、扩展复杂度、音域跨度、力度和切分程度也分别控制。

### 4.3 结构化规则示意

以下为本项目自行设计的草案，不是现有接口，也不包含待执行的真实作品请求。数字仅示范单位；生产默认值须试听校准。分数字符串只允许受限解析，不使用eval。

```json
{
  "schema": "arrangement_rule_proposal_1",
  "id": "pop_broken_chord_soft",
  "provenance": {"kind": "project_authored", "license": "project_policy_pending"},
  "requires": {
    "time_basis": "confirmed_beats",
    "editable_role": "accompaniment",
    "harmony_status": ["user_confirmed", "explicit_candidate_branch"]
  },
  "harmony_policy": {
    "mode": "preserve_path",
    "extensions": ["7", "9"],
    "reharmonization": [],
    "preserve_arrivals": true
  },
  "cycle_quarters": "4",
  "layers": [
    {"role": "bass", "events": [
      {"onset_quarters": "0", "duration_quarters": "1", "pitch_role": "root"}
    ]},
    {"role": "inner", "events": [
      {"onset_quarters": "1/2", "duration_quarters": "1/2", "voicing_index": 0},
      {"onset_quarters": "3/2", "duration_quarters": "1/2", "voicing_index": 1},
      {"onset_quarters": "5/2", "duration_quarters": "1/2", "voicing_index": 2}
    ]}
  ],
  "voicing": {
    "family": "shell_plus_optional_color",
    "register_profile": "user_playability_profile",
    "rootless_requires": "bass_support_or_explicit_permission",
    "optimize": ["voice_motion", "guide_tone_resolution", "melody_clearance", "hand_load"]
  },
  "phrase_variants": {"ending": "omit_last_inner_attack", "repeat": "preserve_identity"},
  "hard_checks": ["source_binding", "locks", "range", "midi_roundtrip"],
  "on_unmet_requirements": "unavailable"
}
```

另设每次执行的 `arrangement_plan`：源指纹、选定源ID、旋律锚点、片段起止、角色依据、和声假设ID、规则ID/版本、各句目标、时间映射ID、种子、目标事件与执行审计。规则库与用户权限分开，规则中的 role 不能自行授予编辑权。

校验要求：严格字段白名单、枚举、分数上下界、音符数和时长上限；未知ID/未知和弦不能静默默认C；每个生成事件能追溯到规则与和声槽。仅给模型检索当前相关的少量规则，完整库由本地执行器读取，避免再次扩大请求体。

### 4.4 和声、排列、织体联合搜索

候选状态可写成 `(和声解释, 低音, 排列, 音型, 音区, 密度)`。先用硬约束排除越界、锁冲突、无效MIDI及明显不可奏组合，再用有界beam search或动态规划选择路径。

软代价分项记录：旋律冲突、导向音未解决、声部移动、手部跳跃/跨度、低音混浊风险、过渡突变、过度重复、偏离用户意图。所有权重是可解释的工程启发，不是音乐质量真值。共同音与近距离移动可奖励，但不得使所有声音停滞；全声部需一对一匹配，并显式允许声部进入/退出，不能让几个新音都“占用”同一个旧音。

重配和声与音型实现共享一个计划；不能和弦轨用替代后的Db7，低音或副旋律仍按旧G7独立抽样。保留原旋律作为条件，兼容判断包括长音、重音、非和弦音的进入与解决，不强迫所有旋律音都成为和弦音。

短片段首批限定在现有128操作预算内，先估算删除+更新+新增；超限就报告不可实现。将来扩展预算须独立审查，不能拆成多个组绕过限制。

### 4.5 自由速度、段落与情绪

- 已确认网格：音型在拍域展开，再映回秒；保留源旋律的演奏时序。当前TimeGrid能表达已确认分段速度，但不自动拥有准确rubato网格。
- 无确认网格：允许保留原起音、按现有事件锚点安排明确的局部手势；不自动启用Walking Bass或强切分模板，也不声称识别了拍号。未来可加入带来源的候选网格，但不能静默写成用户确认。
- 角色不明：先缩小可替换层/提供核对，不能按“低于某MIDI音高”删除全部伴奏。
- 情绪是用户意图与有不确定性的音乐判断；不把密度、调式或力度直接映成悲伤/快乐标签。
- 段落计划以可解释目标表示，如“保持疏、扩大音域、句尾收束”；只在用户标签或充分证据下使用主歌/副歌。高潮也可由音域、排列和和声张力产生，不必增加攻击密度。
- 相邻句设置变化惩罚，重复句允许受控变体；情绪目标与实际输出特征分别记录，用户听验决定价值。

## 5. 实施优先级与验收

以下均为提案，须用户后续指示才实施。

| 阶段 | 建议新增位置 | 具体交付 | 验收与边界 |
|---|---|---|---|
| P0-A 契约/基础 | `docs/v0.6/ARRANGEMENT_RULE_CONTRACT.md`；拟议 `arrangement_rules.py` | 严格规则/计划格式、来源和角色/网格前提；复用music21 | 未知与不适用能拒绝；不改保护语义 |
| P0-B 织体实现 | 拟议 `texture_realizer.py`、`rules/textures/` | 先自行编写柱式、低音+和弦、慢速分解三类与句尾变体 | 在固定和声/旋律下真实改变伴奏组织；锁、源hash、MIDI及操作预算通过 |
| P1-A 排列连接 | 拟议 `voicing_search.py` | shell/open/rootless候选，跨和弦全声部路径，手部负担提示 | 固定旋律不动；无根有低音依据；受限跨度与句间连接可核验 |
| P1-B 爵士重配 | 拟议 `reharm_rules.py`、`rules/harmony/` | 先扩展、副属、借用，再三全音/经过减七；每条含不适用反例 | 合成反例覆盖maj7被误替代、错误目标、旋律冲突、未解决；人工听验独立 |
| P2 段落与流行评测 | 拟议 `phrase_arrangement.py`、数据适配研究目录 | 不同句的密度/音区/和声目标；许可确认后的流行作品集 | 同曲及版本同组，开发/留出分离；盲听比较可感知性、自然度、情绪与可奏性 |
| P3 高成本方法 | 独立环境与研究目录 | AccoMontage模型、语料统计及相似度实验 | 模型/数据许可、设备开销和相比规则基线的实际收益确认后再考虑集成 |

首个音乐试验建议采用一段已确认慢速流行钢琴素材，控制在约8–16秒连贯句；实际权限不足时缩短，绝不扩大既有范围。先固定和声比较织体，再固定织体比较排列，最后启用重配和声，便于判断改善来自哪里。R6仍仅允许原2–12秒，不能把该建议当扩权。

测试分四层：规则合法性/反例；音符及时间保护；可解释的织体/和声实现核验；同音源等长音频的真实试听。自动指标用于排错和核验承诺，不能合成“审美达标分”。每次预先限制生成次数，不重抽挑好样本。

## 6. 许可与引入边界

这是固定版本的工程选型核查，不是完整法律审查。MIT/BSD复制时保留版权与许可；GPL代码或其改编进入分发产品可能带来源码提供等义务，应先确定整合/分发方式。参考音乐方法后独立实现，不等于逐行翻译后可以移除原许可。外部进程也不是自动规避许可的办法。

代码、配置、权重、语料、曲谱/歌曲和音源分别登记。尤其不要把 AccoMontage 的MIT当作Niko/POP909/所有checkpoint的通行许可；也不要把GenreGrid对别家数据的说明当权利人的授权。

推荐近期依赖变化为零：Python标准库 + 已有NumPy/music21/mido/pretty_midi足够验证规则方案。MusicLang/AccoMontage模型完整运行需要独立环境，不直接覆盖当前依赖。

## 7. 可复查版本与未完成核查

GitHub API在本次读取到的默认分支树对应SHA：Illustrated Harmony `77a804494b195d5453efaeec29c4205a0170087c`；Impro-Visor `550bbb554962249aceb0e82a72142e3e5b3c0d4a`；Jazz Corpus `11479913082ec803819335f269051ea19890b091`；AccoMontage2 `39184ae5cd8be1de289d116d12b69892a034f1b6`；AccoMontage `9630afe08eb2e90b0b94fcf97154d9385fda5e4c`；GenreGrid `3b086c0c0277e0fd9b7665ff0f435f585f0c29da`；MusicLang `6d1f4afc88cdbc7be3635862cafd980e41e77f67`；Tonal `e555422aef910daa87cb924028f71f0a013f3ed7`；POP909 `d83e6edba6872a704f5d3b8b32f5cb540088dae6`。music21实现核对使用tag `v8.3.0`；主分支元数据仅作现状参考。这里记录的是tree API返回的sha，不擅自称为commit SHA。

未核查：十仓库全部源码、所有第三方文件的完整许可链、外部权重真实性和具体许可、实际模型显存与速度、POP909全量标注误差、新方法音乐效果。关键源码路径已核实，报告中的拟议模块均未创建，生产代码未修改。
