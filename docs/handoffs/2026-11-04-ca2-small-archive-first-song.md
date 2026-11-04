# CA2 small归档已检查；第一首最小范围已收敛，缺件停等用户

2026-11-04。先读根 MEMORY.md，再读本快照及：

- C:/Users/29227/Desktop/piano/work/ca2-small-archive-review-20261104-01/REPORT.md
- 同目录 download.json / archive-inventory.json / member-hashes.json / missing-components.json / hardware-current.json / first-song-minimal-plan.json / status.json / storage-and-integrity.json / COMMANDS.md。
- 上轮 C:/Users/29227/Desktop/piano/work/ca2-codec-static-review-20261104-01/REPORT.md 仍是七源码依据，不重做整轮预检。

用户本次仅授权官方v2.1.0 small归档201092169bytes下载静态检查，加第一首本地输入方案与资源检查。已下载，官方github→release-assets.githubusercontent.com，HTTP200、大小相符，SHA256=2d41b078f33d12638ad705289dcd0c606a16d2544f48f839df2881836d1dc6c4。五成员路径检查/CRC/流式hash全过，未完整解压，未执行内容/加载权重。没有依赖、REAPER、模型、音乐上传、费用、新MIDI或音频。官方发布digest未提供，所记SHA仅身份核对。

包只有config785B、generation_config194B、pytorch_model.bin215745913B、optimizer_state_dict.txt1144864B（二进制）、instructions322B，展开总216892078B。缺运行源码/词表/LICENSE/requirements，已按用户“缺件先停”停止额外获取。不能自动下716MB完整版或1.214GB exe包，不能声称发行源码与main比较无差异。没有源码只能写无法比较。instructions指向models/unjoined/infill/finetuned_epoch_49_0；main缓存默认models_permuted_labels。config历史_name_or_path epoch30不能当实际模型身份/训练轮次证据。

配置实读T5ForConditionalGeneration，384dim、encoder/decoder各10层、8头，float32、vocab1944、bos1/eos2/pad与decoder_start3、use_cache=false，保存元数据transformers4.31.0。特殊ID与固定unjoined源码相符、说明指向unjoined；完整token-ID表仍缺，不能据1944保证d0/I42/L24等可用。权重不torch.load/pickle.load。源码MIT不等权重/依赖/音源及销售商用已清。

第一首：助手按用户新授权选择A三下/每参考拍1quarter作为实验假设，非用户确认真拍号；B/C不动，反馈仍“局部试听整体认可”。较长5组草稿左扩到R22.955208，无左端持续按键/踏板；原左三跨界音和额外D#3起音已完整覆盖，原核心时间映射不动（q整体+4）。右31.222396→31.639583仍有原phase-break，F#4off31.242188与CC释放31.658854未硬映射。

为尽快最小实验，推荐更短方案，不必修上述右桥：模型起音上下文22.955208≤on<29.901042，共45音，每个on/off完整映射，最晚原off31.219271/量化q19；目标cello起音24.688542–28.582552约3.894秒（三完整A组），有1.733秒前/1.318秒后起音上下文。两个原短音都仍包含。输入小节q[0,1,4,7,10,13,16]，cello mask索引[2,3,4]，空mask头True；首个1quarter只是上下文短段非认定弱起。容器另q19/20，q19–20仅哨兵桶，无时间映射、不编码、不允许输出；实际构造器尚未执行验证。较长53音草稿与旧候选均保留，不删源音/裁off/伪造on，原全窗试听钢琴不变。

短音暂选原生d0，理由已知原生端点量化/词表+归档unjoined方向相符；实际1944 ID仍待验证。原44/40ms键长丢失，d3/d2正值候选未采用。新增左文t1-e292约46.35ms也归零，所以45音是3个d0，不是2个。用户未听此编码，不把旧工作副本认可套用。踏板down25.320833/up31.658854原秒完整旁存，输入无CC；无需为该键时值方案跨断点映射释放，不等模型知道踏板。精确rubato、逐音力度、情绪/软和弦也非完整输入。最终原钢琴T1原603事件/两轨/tempo/CC，新增声部才q->原秒->tick。

一次提案：cello42、mono、36–72、seed32701/temp1/top_p.85、输入1024/输出512token/600秒，不重抽/不规则补旋律；输出非法/越映射/OOM停，不裁尾/移八度/静默fallback。原琴/49音violin参考/新cello同23–32.5秒，现有FluidSynth2.6.1/GeneralUser/synth.65、声部钢琴0dB、共+6dB、reverb/chorus off，固定新声部力度64属渲染策略不冒称模型表情；旧小提琴vs大提琴音色差异单列。每曲只一版首轮当前仅第一首，Cs327留泛化，不凭第一首推稳定。

本轮初测20:25:54本地：总RAM15.67GiB/可用3.48GiB，C空闲87.39GiB（下载中），3060Laptop6144MiB/free3903MiB。交付前21:29:32再次实测：RAM可用3.23GiB、GPU free3652MiB、C空闲约87.24GiB，hardware-final.json为最新。CPU small仍首选但待释放RAM≥6GiB保守线，单进程预算2–4GiB估算，RSS>4或系统free<2/超时/OOM停；不是官方最低或实测峰值。GPU总6GB不保证余量，未装CUDA不试跑。已知档案191.78MiB，展开模型205.75MiB，两者合397.53MiB；独立CPU全环境含缓存预留4–6GiB，总下载0.5–1.2GB含已下201MB仍估计。

依赖不能锁成可安装清单：既有Python3.11.13基座新venv（未建）；torch2.5.1+cpu仅已有环境参照、transformers4.31.0仅保存元数据、numpy1.26.4/mido1.3.3候选、psutil7可选；sentencepiece非unjoined必须，miditoolkit/portion按实际导入决定。现有torch dist-info依赖已读，无torch import；transformers传递依赖/安全权重加载/许可证/wheel字节hash均未核。不要给未审pip命令或动转录venv。

最小明确补件建议见missing-components：固定提交spm_train_functions.py 4630B，blob6e018c71c38f30790259af12e758e66667be2c93，可另授权仅静态读取user_defined_symbols，尝试补齐1944表；不保证一文件足够，未下载。可向用户明确实验组合“v2.1.0 small权重+固定提交适配源码”，不能冒称原发行runtime等同。如用户坚持发行源码一致，需要另核获取方式，不能自动拉大包。先补件再锁环境并另授权安装/执行。本轮停止待决定，不开新任务。

失败如实记录：主venv缺psutil改Windows API；optimizer.txt非UTF8改按白名单文本读取（未反序列化）；自产JSON脚本语法笔误修复；只读路径命令误用修复。原曲/历史保护结果见storage-and-integrity，生产代码不改。
