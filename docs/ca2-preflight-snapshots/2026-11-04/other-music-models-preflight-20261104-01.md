# 和声与乐句辅助的其他音乐模型：预检

2026-11-04；状态：有条件候选，尚未获准下载／安装／生成。此报告不表示音乐效果通过，不替换现有实现。

## 结论

优先保留 **Composer’s Assistant 2，官方发布 v2.1.0 的 small 模型**为唯一待试候选，先解决两个短片段的节拍／小节映射，再考虑隔离的 CPU 最小运行。理由是它确实支持多轨符号补写、GM violin 40 / cello 42 和单声部控制；下载规模也较小。但它没有情绪文字、概率和弦候选或乐句标签接口，且需要量化的小节上下文。现阶段不能称为开箱即用、稳定自然或已经满足完整需求。

“原钢琴原样＋新增可编辑声部”在架构上可实现：只取模型新增音符，经映射写入现有 T1；最终钢琴仍取原始 MIDI。**不把模型处理过的钢琴导出作为新底轨。** 这种适配器尚未实现／试跑，输入网格未确认，当前结论是 conditional-go，不是 run-ready。

不建议先花时间安装再发现网格无法成立。若两首中任一短片段无法可靠映射，停止 CA2 实验；下一候选可评估按绝对时间编码的 Anticipatory Music Transformer（AMT），但不自动切换。

## 本地依据与历史保留

已读根 MEMORY、HANDOFF，以及最新 T1 修复／试听交接、Cs327 cello／response／harmony review、未名 full-piece-final-gpt 交接，核对实际 symbolic_m1.py、symbolic_source.py、climax_midi.py、和声审查及原输出。

|对象|本次实查|保留与评价|
|---|---|---|
|Cs327 原钢琴|144 音、2 轨、323 事件、30 CC64；33.749479 秒|用户已认可该转录；原录音另保留|
|Cs327 cello|25 音与 28 音修订都通过当前 T1 verify_roundtrip|25 音比旧小提琴好很多；用户本轮确认两处回应自然，整体仍缺灵动；不是整体验收|
|第一首“未名”|287 音、2 轨、603 事件、24 CC；48.842188 秒；49 音版 T1 通过|用户此前“比之前好、没有明显问题”；旧43音失败和全部历史仍保留|

三份结果均逐事件核对原轨的消息、顺序、delta 和绝对 tick，并比较嵌入原始 MIDI 字节及新增轨 id/pitch/velocity/tick。证据 local-audit.json。两首均 PPQ=960，tick0 tempo=500000，**没有 time_signature 事件**。1920 tick/s 是文件编码，不是确认音乐为120 BPM或4/4。

未名仅22.269792–40.080208秒有局部近似R参考，不能外推小节；Cs327的57个候选拍点均low。旧和声审查83窗/198候选、304事件段仍是软线索：R1真正门控空档约16.590–16.863；R2/R3有踏板尾，G9/D聚合窗不代表同刻完整和弦。不得把unknown解释为无调性，或把模型音符吸附至标签。

本次保护清单覆盖5个相关结果目录及生产代码／tests共474个非缓存文件；最终检查见 protected-after.json。此数字不是全部项目文件总数，旧991文件历史保护证据不冒称本次重跑。另实查Cs327回应目录与未名最终目录共6份WAV，其SHA256与原verification记录一致、各组三路帧数一致，均44.1kHz/双声道/PCM24，见audio-recheck.json；未听音或重渲染。没有改音符或重跑转录。本次重跑T1回读，不重报旧1103/65测试为新结果。

实际存在Git仓库和既有未提交变更，旧“不属Git仓库”的协作文字已过时；未reset/commit/push。当前是预检等待许可，不自动创建接手任务；实验完成再按最新用户指示交接。

## CA2：版本、实际接口与限制

- [官方仓库](https://github.com/m-malandro/composers-assistant-REAPER)，[最新release](https://github.com/m-malandro/composers-assistant-REAPER/releases/tag/v2.1.0)：API实查最新为v2.1.0，发布2024-10-09。官方称重复问题有所缓解但未消除，不保证输出自然。
- **版本追溯陷阱**：v2.1.0 Git tag 的tree只有README/LICENSE/disclaimer等，没有src；可审查src位于main commit `5bfe5ea735360165446dfe0da23074a1a0cc8b0a`。因此本次代码审查不能证明与release ZIP内部逐字节相同。后续下载获准后须先比较归档代码、config、tokenizer和权重并计算SHA256。GitHub release资产digest目前null，不伪造权重hash。
- 官方使用流程需要64位REAPER＋64位Python≥3.9、ReaScript、JSFX设置及本地NN server；Windows exe包可省去手动安装torch/transformers。常见REAPER安装位置及PATH未发现，不能排除其他便携目录。
- **推理核心不依赖REAPER**：已审的server加载本地T5权重，绑定`127.0.0.1:3456`，注册`call_nn_infill(s, S, use_sampling, min_length, enc_no_repeat_ngram_size, has_fully_masked_inst, temperature)`。真实输入是编码token串＋MidiSongByMeasure结构，输出是带masked位置的音符指令串；不是公开的“任意MIDI路径→MIDI”命令。无REAPER路线需要我们实现与验证薄适配器，不能假称已有官方CLI。
- 支持读取未遮盖钢琴作为上下文、遮盖目标轨的小节补写；乐器表40=violin、42=cello，存在mono/poly、密度、rhythmic interest、级进／跳进、音域、避免八度复制及保留既有节奏等控制。它们主要是学习到的条件，不保证严格服从。轨道命名或GM程序也不等于真实独奏弓法。
- 不支持已证实的自然语言情绪／叙事、概率和弦列表、踏板不确定性标签、乐句／段落语义标签输入；这些只留在实验记录和听审，不会谎称送入模型。钢琴音符可隐式提供和声／动机。不得将竞争和弦变成假设的“和弦轨”冒充事实。节奏、风格、和弦、段落组织可借鉴[iReal Pro公开功能](https://www.irealpro.com/learn/backing-track-styles/)，不声称复刻内部算法。
- [CA2论文](https://zenodo.org/record/14877367/files/000047.pdf)给出large 512维/16编码+16解码层，small 384维/10+10层；small与large均有细控制。公开源码constants的训练默认512/6不能当作发行权重配置。准确参数总量／dtype／解压权重大小待查实际config；不以ZIP大小冒称参数量。模型允许不同拍号，单小节最多8个四分音符单位，不是只支持4/4。
- 量化为32分音符与16分三连音的混合网格，24 ticks/quarter仅12个有效起音位置；源码`QUANTIZE=(8,6)`。不等于均匀1/24拍全部可用。
- 源码MAX_LEN=1650；超长只警告，不自动可靠拒绝。server可能同时加载joined/unjoined权重；输入短且整轨masked时有自动路由。后续固定一个模型、记录实际路由；上限在外层明确拒绝，禁止静默裁掉上下文。
- server对重复请求可内部重试最多9次并增大长度；官方REAPER写出还会八度移位、同起音去重、重叠修正，并按拍位/邻近上下文赋力度。实验须保存原始token串，在外层限定一次实际generate、限制输出长度，不走自动修音路径；若不合格就记录失败，不后改旋律。力度若不是模型逐音输出，明确标注固定或官方派生策略，绝不说成模型表情。具体力度策略需与试听条件一并冻结。
- 本地M1提案仅显式音符，controllers=[]；GM无音内CC/弓法。T1当前还拒绝整轨零音符：如果模型整段选择休止，保留原始输出并报告M1无法导入，不捏造一音或擅改T1契约。

关键源码证据以`.review.txt`保存于evidence，仅静态审查文本，没有装成可运行包、clone仓库或执行外部源码。

## 不动原演奏的映射方案（未实施、未确认）

拟核对的有上下文片段：Cs327目标12–22秒、上下文10–24秒；未名目标22.27–34秒、上下文20–38秒。均为MIDI/既有合成播放器秒，不是原录音声学坐标；不是已确认句界或小节边界。最终边界须随用户确认的网格调整，调整前说明。

1. 原始MIDI/录音/当前好版冻结hash。工作副本单独保存。只在副本中建立音乐四分音符坐标q、实际秒t的单调锚点`(q_i,t_i)`，包括首拍、弱起、拍号变更；附来源、置信度与用户确认。不能自动补默认4/4/120。
2. 各锚点间以分段线性`q(t)`/`t(q)`转换；它是实验时间变形，不是声学真实速度推断。钢琴输入副本量化到模型混合网格，原音高/源ID及未量化时间保留sidecar。踏板门控可作单独证据；任何延长音长输入方案需披露，禁止直接调用会删空小节/CC/重排轨道的训练清洗链处理原文件。
3. 对每个钢琴起止计算`t(Q(q(t)))-t`；报告median/p95/max、合并/消失音符、越小节、锚点残差和原ID映射。缺证据的慢速rubato区、重复起音合并或句界误差不得悄悄接受。容差必须在试听该工作副本后确认，不能只因数值小就判音乐可靠。
4. 网格量化理论误差依局部速度而变。混合网格最大相邻间距为1/8四分音符，最近点理想上限1/16四分音符；例如60–120 BPM约62.5–31.25ms，**这只是示例，不是两曲实测**，也未包括锚点假设错误、重复音删除或边界处理。
5. 仅把新增声部通过`t(q)`还原秒，再用源MidiClock.to_tick映回原tick。两曲原tick约0.520833ms，最近tick舍入上限约0.260417ms；这与模型量化/网格误差分开报告。原钢琴不走逆量化，最终原事件零改动。
6. 无法获得可靠单调网格、无法确认拍号／首拍、上下文token超限或映回发生非法重叠／越界时停止；不修旋律、不删音、不强套网格。

目前没有锚点映射、量化误差实测或生成授权，因此不能进入模型输入阶段。

## 机器实测与资源预算

hardware.json：2026-11-04 10:57 UTC（18:57北京时间）快照；前后数值会浮动。

|项目|实测|
|---|---|
|GPU|RTX 3060 Laptop，6144MiB；driver616.56；已用2186MiB，空闲3809MiB（首查3778）|
|CPU|i7-12700H，14物理/20逻辑核；注册表名称读取有额外类型警告，型号字符串成功返回|
|RAM|16,823,717,888 bytes≈15.67GiB；可用4,040,908,800≈3.76GiB，已用76%|
|C盘|可用94,038,487,040 bytes≈87.58GiB|
|主项目环境|.venv Python3.9.7，numpy1.26.4/mido1.3.3；无torch/transformers/sentencepiece|
|转录环境|.venv-transkun Python3.11.13，torch2.5.1+cpu；torch.version.cuda=null、cuda_available=False；无transformers|

CIM系统查询被拒，RAM改由已有psutil读取；不是历史配置抄录。没有运行CA2或GPU压力试验，不能保证CPU耗时或6GB显卡可运行。

建议初次用独立Python3.11环境的**CPU small**，在不动现有两个venv的前提下验证。CPU省CUDA依赖但不省RAM，当前仅约3.8GiB可用仍有风险；先检查空闲内存，用户手动关闭不用的程序后再测。可规划至少4–6GiB可用RAM作为保守启动条件，非官方最低配置。单次峰值待实测。GPU路线需新CUDA版torch和额外空间，当前不纳入首批，不能静默CPU回退后称GPU成功。

|官方资产|下载精确字节／十进制近似|本轮状态|
|---|---|---|
|small optional ZIP|201,092,169 / 201MB|推荐先核查这一权重包；未下载|
|标准v2.1.0 ZIP|716,231,513 / 716MB|备选完整包，不与small一并自动下载|
|Windows exe ZIP|1,213,521,313 / 1.214GB|官方省依赖路线；内置依赖/CUDA能力/展开尺寸未知|

推荐小包＋固定源码＋隔离CPU依赖总下载规划约0.5–1.2GB、预留4–6GB磁盘；这是预算，非解析安装锁后的实测。small资产仅标optional，未核其内部config/tokenizer是否齐备；若缺件，停止列明缺失和增量下载，不能自动抓716MB或1.214GB包。完整包解压空间同样未知。源码路径推理主要torch、transformers；SentencePiece用于joined tokenizer（unjoined可不需）；文件MIDI读写可能需miditoolkit/numpy/mido，portion是部分预处理函数的可选依赖。官方未提供已核实完整锁定清单，不能直接安装“最新版”并称兼容。

若采用官方GUI，另需REAPER64位（当前官网7.84；约十几MB，实际下载前再查），Python与ReaScript配置。REAPER可60天评估，之后符合条件$60折扣或$225商业许可；不购买、不修改现有设置。[官方许可／价格](https://www.reaper.fm/purchase.php?l=1)。本轮推荐核心适配路线，**不把REAPER安装作为已授权事项**。

## 许可：演示、生成内容、销售软件分开

|对象|已见依据|尚未覆盖|
|---|---|---|
|CA2代码|仓库MIT允许含商业使用，须保留声明|发行ZIP代码与依赖版本未逐项核实|
|CA2权重／输出|官方README称训练为公共领域／宽松许可；disclaimer涵盖所发模型，作者不主张生成输出权利，使用者须尊重第三方版权|未打开完整权重包与全部训练授权条目，权重再分发的明确覆盖、完整依赖许可集合待核；不据MIT代码许可直接判未来软件整包可售|
|PyTorch/Transformers/SentencePiece|官方LICENSE：PyTorch BSD式许可及第三方条款，后二者Apache2.0|最终wheel/CUDA/传递依赖及冻结版本完整notice待安装方案核查|
|GeneralUser GS2.0.3|本地LICENSE与官方一致，允许私人／商业音乐创作和软件使用|许可原文说明部分旧采样来源无法100%追溯，商业软件捆绑仍需审查|
|FluidSynth2.6.1|官方tag LICENSE为LGPL2.1|发布二进制、DLL与依赖须各自履行分发条款；合成录音不是程序再分发|
|REAPER|专有评估／付费许可|课程使用与软件捆绑销售不能混同，不默认允许随piano再分发|

课程演示可按相应条款使用本地程序及自有作品，但收费课程不能自动当作“非商业”。生成MIDI/试听音频的使用权、版权独创性和销售含模型/音源的软件是三个不同问题。没有给出“全部商业许可已清”的结论。许可原文见evidence；完整归档未下载属于明确未确认项。

## 备选简核（不安装、不调用）

|方案|输入与输出／适配性|资源／权利／费用|
|---|---|---|
|[AMT作者仓库](https://github.com/jthickstun/anticipation)|官方generate提供inputs历史与controls既有音符，可条件补写并转MIDI。10ms绝对时间编码，不必先按音乐小节量化；保留钢琴仍应靠T1。1024 token窗口，3 token/event，代码341事件槽；历史＋控制＋生成共享窗口，不能固定称可理解整曲。公开generate无目标cello专用参数；默认可多乐器，单乐器限制需进一步审查采样器，禁止事后筛走别的轨再宣称独奏成功。无情绪文本/软和弦接口。|[small-800k](https://huggingface.co/stanford-crfm/music-small-800k/tree/main)权重约512MB；代码和模型卡Apache2.0；Lakh训练数据，输出版权仍须审查。requirements含torch≥2.0.1、transformers4.29.2、mido1.2.10，需隔离。CPU/GPU未测；本地无按次费，不自动用Colab上传。|
|[ACE-Step1.5 Base Lego](https://github.com/ace-step/ACE-Step-1.5/blob/main/docs/en/INFERENCE.md)|task_type=lego，src_audio＋指定track instruction；支持strings这一类，输出音频stem，不是独奏cello/violin的原生可编辑MIDI。可叠在原钢琴音频，若转MIDI则是另一套有误差的转录；不能声称源钢琴事件可由模型保全。自然语言音色／情绪描述存在，但不能保证独奏／弓法或乐句效果。|必须Base，不能拿Turbo的Lego能力作保证。[Base权重](https://huggingface.co/ACE-Step/acestep-v15-base/tree/main)约4.79GB，另有VAE/text encoder/可选LM；代码及该权重MIT，完整组件和训练来源待审。当前RAM/VRAM不足以据宣传“<4GB”保证此路径；XL不适合先试。本地无按次费；托管版另需上传及条款授权。|
|Suno|截至本次[Studio2.0官方说明](https://help.suno.com/en/articles/13670529)，Premier已有MIDI片段生成/编辑、音频生成与stem处理，不能再笼统说只有音频；但“音频stem→MIDI转录”和原生MIDI片段生成必须区分。未验证保留输入所有tempo/CC及独奏补写准确性，不能代替T1。|云端，必须另授权上传音乐。Free $0/50日credits；Pro月付$10、年付折合$8/月/2500月credits；Premier$30/$24/10000；税另计。非每次固定美元价格，额外credits/downloads可收费，用户实际套餐未读。|

Suno当前价格来源：[pricing](https://suno.com/pricing)、[官方价格说明](https://suno.com/hub/ai-music-software)。当前Pro每月20首下载、Premier60；Studio工作流不受此下载限额，[2026-09帮助页](https://help.suno.com/en/articles/13926209)。不引用旧“无限下载”说法。

[Suno现行条款](https://suno.com/terms)2026-08-10修订、09-03生效：上传须有必要权利，并授予平台广泛使用（含模型改进）权利；付费权利仍受条款及允许下载渠道约束，免费输出非商业，Remix另有限制。条款禁止借服务/输出开发竞争产品或训练其他AI；因此课程试听、发行音乐与未来销售piano软件的接入必须分别评估。未上传、未登录、未开凭据或付费API，未推测个人套餐。

## 授权后才可执行的最小实验

1. 先确认两首目标片段与小节/拍号/弱起锚点，试听工作副本并接受具体误差；不要求用户逐音作曲。无法可靠映射则停。
2. 明确批准下载资产、依赖与隔离目录后，先核归档许可／config／hash，再固定环境锁。一次只装一个候选；不升级主项目或Transkun环境。选择CPU就明确标CPU；选GPU则验证参数与张量设备、记录显存，不成功就停。
3. 每曲只生成一条大提琴、各一版，给整句前后文而非逐空白填充。关闭强制节奏模板，不手写旋律；允许休止、连句、动机发展。谱外音不按和弦候选强修。Cs327使用28音回应版作最新参照并保留25音；未名保留49音小提琴参照——这里乐器不同，必须单独披露，不把音色差异归因于新模型。若要严格同乐器比较，先由用户确认另一个比较方案。
4. 保存原始输入（量化钢琴、mask、token串、结构）、原始输出、解析后音符、全部转换差分、seed/采样参数、模型实际选择、code/weight/tokenizer hash、环境锁、设备/RAM/VRAM峰值、耗时、失败和许可。不合格输出原样留存，不重抽/补音/移八度。OOM／系统内存低于预设停止线则结束子进程，禁止自动扩下载、加分页文件或关其他程序。
5. T1逐事件保护原轨及tempo/控制；新增轨重新导入核对。原钢琴／当前较好版／新模型版同片段同底轨、GeneralUser/FluidSynth、声部0dB、共同母线+6dB与共同安全衰减，不逐版响度归一化；时长与余响统一。沿用既有原钢琴stem而非重建钢琴。若模型力度不同，注明并冻结，不用后期音量掩盖问题。
6. 每曲输出可编辑合奏MIDI、独立轨MIDI、原始输出及同条件试听；用户分开评旋律连贯灵动、互补、情绪/句感、高潮/留白、音源真实性。允许“两版都不好”。两首均好也只是最小试验，不能宣称稳定、Suno水平或T2整体通过。完成即停，保存失败开销和下一备选，等待反馈；不训练/集成。

## 退出、清理与当前停止线

建议将获准的环境/模型/cache放`work/model-sandboxes/ca2-v2.1.0/`，实验输入输出放新独立run目录。设本地cache、离线推理、loopback绑定；不覆盖PATH/全局Python，不改系统设置。退出关闭本次server/子进程。清理时先核对绝对路径在该目录内，只删除后续明确批准清理的环境/模型/cache；原作品、全部历史、输出、hash、许可和失败日志始终保留。无需系统卸载或凭据撤销，因为当前没有安装或新凭据。

当前请求只授权预检；下载、安装／升级、系统改动、上传、付费均未获准。推荐先核网格，再单独批准small/CPU隔离试装。后续如果包不完整或依赖不兼容，报告明确缺件和新预算，不自动改路线。

## 本次命令、失败与证据

- `nvidia-smi --query-gpu=name,driver_version,memory.total,memory.used,memory.free --format=csv`
- `Get-PSDrive -PSProvider FileSystem`；已有Python/psutil读取RAM、disk、torch；详hardware.json。
- `.venv/Scripts/python.exe work/other-music-models-preflight-20261104-01/audit_local.py`：当前T1回读3份结果通过。
- 同命令加`--final`核对474文件hash；首次审计包装漏用capture上下文管理器导致TypeError，修正审计脚本后成功；生产代码未改。
- GitHub只读GET latest release、main/tree与tag/tree、src和LICENSE；检索CA2论文、AMT、ACE、Suno、REAPER、iReal官方资料。release/tag找不到src的404已定位为tag本身不含src；Suno旧about地址502改官方suno.com/terms；论文初次解析失败后重开成功。未把失败当作成功。
- `evidence/`为只读调研内容归档，`local-audit.json`为本次实测；模型运行数0、模型权重下载0、依赖安装0、付费调用0、作品对第三方上传0。
