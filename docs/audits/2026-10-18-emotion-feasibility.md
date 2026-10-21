# 音乐情绪模块隔离验证：检查点

最新goal续行：用户将停止线改为五小时15%，覆盖下文历史20%。首次续行实查剩余12%，仅归档，未继续测试或下载；goal保持未完成。goal现已授权必要的通用实现，但组件是否接入仍以隔离验证证据为准。

用户已批准先隔离评估，再决定是否接入。当前未完成模型效果验证，未修改生产代码、安装依赖、上传用户音乐或调用生成模型。不属于阶段验收，不创建交接任务。

## 本机与来源

- 主环境 Python 3.9.7，无 torch/TensorFlow/Essentia；既有转录隔离环境 Python 3.11.13，有 torch/torchaudio 2.5.1 CPU、pretty_midi，无 omegaconf/miditoolkit/yaml。本轮只查询、未修改两个环境。
- Essentia 官方安装说明要求 Windows 从 Linux/macOS 交叉编译。本次 PyPI essentia-tensorflow 发布文件列表无 Windows wheel；正常用户权限运行 `wsl --list --quiet` 成功且无发行版输出，未发现 Docker 命令。因此不是现环境可直接 pip 接入的方案；未安装 WSL/Docker。
- EMOPIA_cls 上游 commit `a1fff7c9392d38c4fe0ad3405c9c511f1728bdc0`，递归目录无 LICENSE 文件，README 数据集许可不能自动作为分类代码/权重授权。已下载少量源码供本地审查，不纳入产品或分发；正式复用许可仍待核实。
- 权重官方 Google Drive 页面可访问，下载请求成功返回二进制后读超时，保留 `best_weight.zip.partial`，不得按完整权重加载。未解压、反序列化或推理。

## 复现的输入完整性问题

上游 `midi_cls/midi_helper/magenta/processor.py` 的 `_note_preprocess` 在有踏板时未把最后踏板之后的剩余音符追加到输出。

最小输入：C4 0.2–0.4秒、D4 1.2–1.4秒、E4 3.0–3.5秒；踏板1–2秒。调用上游 `encode_midi` 实际 note_on 为 `[60,62]`，预期 `[60,62,64]`。证据 `work/emotion-feasibility/tokenizer-probe.json` 和 `pedal-tail-probe.mid`。这是预处理缺陷复现，不是情绪模型评价，也不能推断实际作品有多少音符丢失。

另见上游 inference.py：计算了 CPU 回退变量却仍多处使用 args.cuda；音频切片数量公式减去一段，可能遗漏结尾。后两项仅源码观察，未运行复现，不作为已测结果。

## 续做

1. 先重新检查五小时额度；本轮32%开始、18%触及用户20%停止线，已停止开发/测试。无后台下载或测试仍运行。
2. 重试官方权重完整下载并校验 ZIP 和哈希；保留来源及许可状态。不可把 `.partial` 当完整文件；模型读取优先安全的 weights_only 模式，失败需查明，不能直接改为任意反序列化。
3. 解决预处理尾部丢音及设备选择问题后，先核验音符覆盖、踏板、时间单位；修正版预测须注明与上游基线差异。仅使用研究目录，勿改生产环境或替换转录。
4. 从既有归档明确绑定源版本与用户批次，导出本地对照副本；不要误用同目录旧版导出。先跑完整曲段，再探索有上下文的窗口；窗口分类不是乐句情感真值。
5. 用户已拒绝的13–14.5秒加花用于开发诊断，另需跨作品与独立留出验证。若模型不能识别此次偏移，报告失败，不能调整阈值只让这两曲通过。用户试听为最终评价。
6. Essentia 暂缓；未来如采用 Linux 独立环境，再核验模型/代码许可及同音源音频对照。不要为了可安装而擅自重写预处理，避免改变模型输入分布。

## 官方来源

- https://github.com/SeungHeonDoh/EMOPIA_cls
- https://raw.githubusercontent.com/SeungHeonDoh/EMOPIA_cls/a1fff7c9392d38c4fe0ad3405c9c511f1728bdc0/midi_cls/midi_helper/magenta/processor.py
- https://drive.google.com/file/d/1L_NOVKCElwcYUEAKp1-FZj_G6Hcq2g2c/view
- https://essentia.upf.edu/installing.html
- https://pypi.org/pypi/essentia-tensorflow/json

本地下载的公开元数据/源码审查副本均位于 `work/emotion-feasibility`，没有发送用户音符或录音。
