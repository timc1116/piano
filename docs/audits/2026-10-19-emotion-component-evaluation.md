# 情绪组件实测与通用表达改进检查点

## 后续本地试听准备

独立三作品固定截取0–45秒，423/453/641音全部导出重读通过（起止误差<1ms），源hash不变；未调整/采样挑选片段，也未运行情绪或编配模型。其他控制器不映射的限制已披露，保留完整原MIDI。provenance与冻结生产文件哈希在work/emotion-feasibility/holdout/prepared；A–F人工分类、公开作品外传授权均仍待答复。

增加本地离线试听渲染：FluidSynth2.6.1官方Windows便携包（LGPL）与作者官方仓库固定commit 684543d5e5efaef08d02be50dcda8d552478fa60的GeneralUser GS2.0.3。音源许可允许音乐创作，并披露部分历史采样来源不完全确定；许可原文保留研究目录，不作产品分发决定。仅work目录下载解压，没有改Python依赖、系统音频或现有播放器，没有录制系统声音/麦克风。

Cs327原版+三候选，以及三份独立原版，共7WAV，统一44.1kHz立体声PCM16、gain0.2、关闭混响/合唱、无逐文件归一化。全体非静音、无削波、时长覆盖末音，Cs327约37.12秒（含余响），独立片段约48.2–48.4秒。电平较低，可统一调高播放音量；不能与其他音源候选直接比较。仅信号检查，不是人工音乐听验。证据work/emotion-feasibility/render-verification.json；WAV在feedback-v3/audio和holdout/prepared下。

渲染器来源：https://github.com/FluidSynth/fluidsynth/releases/tag/v2.6.1 ；音源来源及许可：https://github.com/mrbumpy409/GeneralUser-GS 。本轮无生产代码改动、无模型外传，goal仍待完整验收。

2026-10-19；goal仍未完成。本报告区分实测、取舍与待验证，不将分类输出作为审美真值。

## EMOPIA MIDI 分类器

官方权重通过断点续传完成：166868379字节，ZIP CRC通过，本地SHA256为65606ec44706d0fd626437b30768b75a61603fe53d276e100c62e03678f76f50。上游未提供用于对照的发布哈希，因此CRC/本地哈希不等同发布方身份验证。官方链接与固定源码commit见前一日检查点。

仅在work/emotion-feasibility中解出midi_like/ar_va配置和权重；既有隔离转录Python/PyTorch环境执行CPU推理，没有安装、降级依赖或执行转录。torch.load使用weights_only=True并strict加载全部参数，无任意pickle模式。上游分类仓库无明确代码LICENSE，权重许可亦未单独确认，不能据此分发集成。

研究适配器保留上游按音符起音归属踏板区间的策略，修复遗漏尾部与最后踏板处理，未声称精确声学延音。无踏板、尾部、多踏板、末段、同音重击5个完整性检查通过。修复与训练预处理存在差异，必须披露。实际Cs327音数144→144，蒲公英原版上游120、修正版135；候选也保全全部音符。所有导出均绑定候选版本ID，原归档SHA256未变。

八份整段（两作品原版及三候选）及16个固定窗口（8–16、10–18秒）均输出Q4。Q4 softmax是未校准模型输出，不能解释为正确率或用户情绪概率。

| Cs327 | 整段Q4输出 | 8–16秒Q4输出 | 10–18秒Q4输出 |
|---|---:|---:|---:|
| 原版 | 0.9933 | 0.994 | 0.995 |
| 旧Balanced | 0.9941 | 0.996 | 0.994 |
| 用户否定的旧Experimental | 0.9936 | 0.987 | 0.990 |

窗口不是识别出的乐句，边界音被裁剪、CC64状态从窗口前带入。结果不能证明模型完全无用，但没有支持它能检出此次表达失败。不得针对这些数字设置阈值来包装成功。

**取舍：不将当前EMOPIA分类器接入正式候选判定或排名。** 保留研究参考，当前的实效、粒度与许可不足以支持接入。Essentia因Windows包/本机Linux环境缺失暂缓，未做效果推理，不能宣称效果失败；Beat This!尚未实测，没有把节拍识别冒充情绪理解。

研究脚本与原始结果：work/emotion-feasibility/evaluate_midi.py、check_tokenizer.py、midi-results.json、window-results.json、tokenizer-repaired-tests.json、cases.json。代码审查副本未纳入产品依赖。

## 通用实现

- 新增expression_evidence.py：整体八个等时间窗、局部全音/音区代理/用户已标旋律的实际起音间距。80ms锚定聚合不是节拍，音区不是左右手，窗口不是乐句，没有自动情绪标签或评分。
- composition_context只在versioned evidence中添加expression，不改变历史request.context及归档重放。
- arrangement_judgment_3：先区分明确意图、推断与未知；空隙不是填花许可；比较保留/伴奏发展/旋律装饰；按原步速和踏板检查新手势，仍允许有理由的快音，不设慢歌固定禁令。
- 生成后expression-review.json保存实际增删改与同基准音区的前后起音观察，绑定request哈希、source、candidate版本；不打分、不拒绝、不排名。报告失败不掩盖已经成功保存的候选，测试覆盖此行为。
- 没有增加生成调用轮次、依赖或UI；没有改锁、转录、手动编辑、权限。

上述是表达依据与决策指导的补强，**不是已验证的乐句情感理解或独立审美判定器**。两秒上下文与音区代理有明显边界，仍需真实音乐验证。

## 验证与真实反馈案例

57项候选/上下文/新表达专项通过；完整测试602通过、1沙箱DPAPI失败，正常用户权限下同项通过0.35秒。之后仅新增两项报告验证断言/故障测试，候选与表达53项通过10.14秒。生产代码之后未改。git diff --check退出0（仅既有换行提示）。

Cs327独立副本一次真实调用：gpt-6.1-sol、61.5秒、58595输入+2483输出=61078token。添加了用户“慢歌、不跳脱、不拖沓”的明确意图，故不是提示单变量A/B。三版有效，原归档hash、工作头、资产保持不变，导出MIDI重读通过；没有设备播放或用户听验。

- Conservative：结尾四音力度减弱。
- Balanced：5.50/5.82秒分解原伴奏、22.10秒低音回应，共3个原音时序变化。
- Experimental：12.24/12.55秒A3–D4回应；16.93秒Ab2上移八度并删除相邻短Ab3避免同音重叠。共加2/删1/改1。先前13.73等快速装饰没有再生成，但不能因此宣称审美通过。

证据：work/emotion-feasibility/feedback-v3。当前revision19，未采用候选。试听指南在该目录LISTENING.md。

## 独立材料准备与未完成项

已向用户询问自有新作品还是公开MIDI；尚无回复时先只准备公开本地材料，不外传。MAESTRO v3.0.0 MIDI包官方SHA256/ZIP CRC核验通过，许可CC BY-NC-SA4.0；版权/引用记录在holdout/selection.json。预先按官方test分组中各指定作曲家最短演奏选择肖邦Op10 No9、莫扎特K280第一乐章、德彪西练习曲No7。它们尚未分析音符、生成或调参，只是保留的候选；古典炫技曲不能代表全部目标风格，A–F归类还需听辨确认。不能将数据集test划分理解为对任何预训练模型的训练污染保证。

下一步：用户试听当前三版；补齐更匹配目标风格的独立材料及明确的新作品外传范围；冻结验证要求/调用次数，完成A–F跨作品与留出对照。若依据留出失败修改提示，该作品转入开发集。当前尚无跨作品通用改善结论，goal不完成、不交接。

来源：https://magenta.tensorflow.org/datasets/maestro （Google LLC；Hawthorne等，ICLR2019，v3.0.0）；https://github.com/SeungHeonDoh/EMOPIA_cls；https://essentia.upf.edu/installing.html。
