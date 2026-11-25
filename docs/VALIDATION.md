# 0.1 基线验证记录

后续 0.2-C 已完成两后端统一评测（2026-09-24）：22 项成功、32 项测试通过，见 [完整对比报告](research/backend-comparison/report.md) 和 [阶段验收](https://github.com/timc1116/piano/blob/8890f6e9e1b561d9e8c633517fa3838fd00edfda/docs/iterations/0.2-C.md)。以下保留 0.1 原始验证记录。

日期：2026-09-23。环境：Windows / Python 3.9.7 / Basic Pitch 0.4.0 / ONNX Runtime 1.19.2 CPU / music21 8.3.0。完整依赖快照见根目录 lock 文件。

## 已执行

- `pip check`：未发现冲突。
- `pytest -q`：12 项通过，覆盖 MIDI 秒级时序（误差 <1 ms）、CC64 保留、未知拍号、和弦候选、低激活核对标记、静音表示、无效数据、禁止覆盖、分析不变性、修改不变性与锁定音符。
- 真实 Basic Pitch 推理完成十类合成 WAV；不是 mock。每类 13 秒，首次约 5.43 秒，后续本进程约 1.24–1.79 秒；不是跨硬件性能保证。
- MP3 与 M4A：由自制单旋律 WAV 编码后，分别成功解码/转录出 12 音符。只是本机编码样本验证，不代表所有容器/编码参数均兼容。
- 1 秒全零 WAV：输出 0 音符，标记 no_notes，不生成和弦或调性判断。
- 三份明确修改方案成功生成独立版本及 MIDI，原版保留。

## 合成音频指标

参考为生成音频时使用的 MIDI；以 mir_eval 计算 pitch + onset F1，起点容差 50 ms、音高容差 50 cents，不含 offset。音频的衰减尾音与参考 MIDI 松键时间不同，因此不报告不具可比性的 offset 分数。

| 情形 | 参考/转录音符数 | onset F1 |
| --- | --- | --- |
| 单旋律 | 12 / 12 | 1.000 |
| 柱式和弦 | 16 / 30 | 0.696 |
| 琶音 | 16 / 37 | 0.604 |
| 旋律与伴奏 | 16 / 20 | 0.889 |
| 模拟长衰减 | 16 / 33 | 0.653 |
| 不均匀起音间隔 | 12 / 15 | 0.889 |
| 扩展和弦 | 20 / 25 | 0.844 |
| 加入噪声 | 16 / 17 | 0.970 |
| 人为改变一个音 | 12 / 12 | 1.000 |
| 未完成短动机 | 6 / 6 | 1.000 |

机器可读原始结果：[synthetic-benchmark.json](research/synthetic-benchmark.json)。噪声版本分数高于无噪声版本不代表加噪会普遍改善转录，只说明这个小夹具不能代表真实分布。模拟衰减不是实际钢琴踏板，不均匀起音也不是完整的人类 rubato 模型。

柱式示例虽然推断出 C/Am/F/G，仍产生大量额外音符，且全局调性首选为 F major、C major 为次选。候选和弦“看起来对”不足以证明转录或调性准确。这些问题没有通过强制调内音过滤掩盖。

## 公开独奏钢琴样本

用 librosa 官方数据中的 The Piano Lady / Lena Orsa《Pistachio Ice Cream Ragtime》前 15 秒做真实音乐链路测试，成功生成 115 个音符及分析文件。没有参考 MIDI，也没有人工逐音核对，故不报告准确率或“质量通过”。当前 Agent 未进行听觉审查。

来源：[librosa 官方数据](https://github.com/librosa/data/tree/main/audio)、[原作者页面](https://freesound.org/people/lena_orsa/sounds/442789/)。下载 OGG 的 SHA-256 为 `9617c9be55c128177b13c20fbc52178ed482e3545094517efb30a7db2798991e`，与已安装 librosa 数据 registry 一致。处理是截取前 15 秒并转 WAV。

许可元数据的 TXT 标 CC-BY-NC-3.0、TOML 标 CC-BY-NC-4.0，均为非商业；本轮仅在 `work/external` 作本地非商业测试，不将该录音作为项目发布素材。原始文件和派生数据位于 gitignore 的 work 目录。

## 仍未完成的验证

- 用户手机录音、真实踏板密集片段、真实错音与创作意图的区分。
- 与钢琴专用模型的同口径对照、真实参考音符准确率、置信度校准。
- 系统性和声分析人工标注评估、旋律/声部分离、自动建议可演奏性。
- 新 Python 环境、其他平台、MCP、MusicXML 与产品级安装体验。

结论：链路与基础数据约束可运行，当前成果应作为后续迭代基线，而非已完成项目大纲的全部功能。

## v0.3发布验证（2026-10-07）

0.3-A/B/C已验收，版本0.3.0。完整108项测试通过（43.51s）；新增节奏9项通过。保存24音符合成参考的实际CLI网格修正/重读通过，位置更新、JSON一致、原事件与MIDI字节不变；证据docs/research/rhythm/verification.json，详情docs/iterations/0.3-C.md。未重转录或重跑后端矩阵，不外推真实准确率；休止是事件空隙而非可听静音。

## v0.4发布验证（2026-10-09）

0.4-A/B/C已验收，包版本0.4.0。36项新增约束测试通过（2.58s），完整200项通过（47.06s）。保存24音符合成参考实际CLI的19项检查通过：未确认/候选/错源/覆盖拒绝、保存与重读无损、合法编辑、声部/锁/范围保护、双向越界拒绝、连续编辑和明确清除后普通锁仍生效。证据docs/research/constraints/verification.json，产物work/0.4-C/trial-1。没有失败试次、安装、重转录或重跑矩阵；模拟确认不是用户作品授权。真实声部分离及可演奏性仍未验证。

## 0.5-A和声窗口验证（2026-10-09）

包仍0.4.0，v0.5未整体发布。新增35项通过（2.56s），完整235项通过（50.63s）；实际CLI25项通过：柱式/琶音5和弦完整候选集合一致、非和弦音竞争保留、持续音/同轨踏板分离、保存24音符受保护参考piece/源hash/MIDI字节不变且analysis重读一致。证据docs/research/harmony/verification.json，产物work/0.5-A/trial-1；详细边界docs/HARMONY_CONTRACT.md。无失败试次、安装、重转录或矩阵重跑。窗口与词汇未经真实准确率校准，用户歌曲MIDI/WAV对应关系仍未核对；不外推真实和声准确率。

## 0.5-C声部进行验证（2026-10-10）

30项定向通过（1.31s），完整295项通过（66.03s），实际CLI39项通过；两种配对假设、手工运动序列、交叉/多内声部/未知反例及保护参考重读通过。完整piece、源hash、MIDI字节不变，analysis一致；证据docs/research/voice-leading/verification.json，产物work/0.5-C/trial-1。无失败试次、安装、转录、矩阵重跑或用户素材解析。包仍0.4.0，0.5-D待做；配对/半音指标仅为条件证据，未验证真实准确率，详见docs/VOICE_LEADING_CONTRACT.md。

## 0.5-D旋律、节奏与段落验证（2026-10-12）

46项定向通过0.83s，最终完整341项通过26.92s，实际CLI86项通过；v0.5全部阶段已验收，包版本0.5.0。九类手工案例及保存24音符受保护参考验证原piece/源hash/MIDI字节不变，完整analysis重读一致，位置追溯通过。CLI首轮脚本误读原版MIDI文件名，保留trial-1失败日志；修正后trial-2通过。证据docs/research/melodic-structure/verification.json，详细边界docs/MELODIC_STRUCTURE_CONTRACT.md。无安装、重转录、矩阵重跑或用户素材解析；真实准确率/可演奏性未验证，0.6-A未开始。
