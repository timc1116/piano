# CA2完整词表静态核查与一次性试跑决策

2026-11-04。本轮取得获准的单份4,630字节源码，仅静态阅读；另只读官方依赖元数据/说明与wheel HEAD，不下载依赖包。没有执行下载源码、安装、加载权重、运行模型、上传作品、付费或生成音乐。

## 结论

**可以把下一步合并成一次有明确边界的授权，不需要再逐件申请源码。** 固定提交的完整duration词表已重建：1,944个不同token，特殊ID与small config一致；所需9个官方模块已有本地副本，其内容可核对到固定提交。仍需授权后执行实际tokenizer/codec/权重加载与一次生成，才能检查该组合的运行可用性。

这不等于证明训练权重的每个embedding行语义与源码完全一致：small包只给vocab_size和特殊ID，没有完整训练词表manifest；固定源码也不能冒称原发行运行包完全相同。拟用身份明确为 **“官方v2.1.0 small权重 + 固定提交源码适配器”**，原样记录这个限制。

单次决策清单在 `single-decision-plan.json`；人工可读依赖表在 `DEPENDENCIES.md`。建议第一首一次约3.9秒目标，先做技术及初步听感验证，之后停等用户；不自动做更长片段或Cs327。

## 1. 本次源码与完整token顺序

官方固定URL：[spm_train_functions.py](https://raw.githubusercontent.com/m-malandro/composers-assistant-REAPER/5bfe5ea735360165446dfe0da23074a1a0cc8b0a/src/Scripts/composers_assistant_v2/spm_train_functions.py)。HTTP200，无重定向，实际4,630字节；Git blob SHA1 `6e018c71c38f30790259af12e758e66667be2c93` 与之前官方tree相符；SHA256 `9f2a122d69ce54d4150883af1ec9f54acc39c0cc109c3a1d8da7868f58a31d8c`。

只阅读get_user_defined_symbols的追加顺序，结合此前unjoined duration分支，使用自写范围算术独立重建，**未调用、import、eval/exec该函数或tokenizer**。完整逐ID清单 `tokens-1944.json` / `tokens-1944.txt`，JSON SHA256 `00b24f20dc998646915ad77f1d75bfb2f83d5b70b445abc827745cb1197332cf`。

|ID范围|token类别与顺序|
|---|---|
|0–3|unk、bos、eos、pad|
|4–11|B:0–7（速度档）|
|12–19|M:0–7（力度档）|
|20–211|L:1–192（小节长度）|
|212–469|I:0–257（乐器）|
|470–532|R:1–63（同乐器重复轨）|
|533–788|extra_id_0–255|
|789–790|mono、poly|
|791–1302|instruction_0–511|
|1303–1430|N:0–127|
|1431–1623|d:0–192|
|1624–1751|D:0–127（鼓）|
|1752–1943|w:1–192|

关键ID：钢琴I:0=212，violin I:40=252，cello I:42=254，L:24=43，L:72=91，d:0=1431，d:2=1433，d:3=1434，三个目标占位符为533/534/535，mono=789。共1944项且无重复。

small JSON声明vocab_size=1944、bos=1/eos=2/pad=3/decoder_start=3，逐项相符；config未声明unk_id，不能把unk=0说成另有模型配置证明。当前能确定的是**固定源码词表顺序 + config维度/特殊ID一致**；没有加载checkpoint张量、实例化官方tokenizer或做模型试跑。以后即便加载成功，也不能单凭尺寸匹配证明原训练token语义，需结合发行证据及实际结果谨慎评价。

## 2. 运行源码是否还缺

拟用9个模块：constants、containers、midisong、encoding_functions、preprocessing_functions、spm_train_functions、unjoined_vocab_tokenizer、nn_str_functions、tokenizer_functions，均已在本地。静态导入关系已查，详细哈希和路径见 `static-audit.json` / `single-decision-plan.json`。

三个早期缓存的字节哈希与官方不同，已定位为**LF规范化并多了末尾换行**。仅在内存中恢复CRLF并去掉新增末尾CRLF后，constants（42,265B）、preprocessing（11,231B）、midisong（100,310B）的Git blob全部精确匹配官方tree。其他所需模块原始字节直接匹配。此轮没有覆盖旧缓存或制作可执行源码副本；获准后才复制/恢复进独立目录并再验hash。

因此下一步**新增CA源码下载量为0**。不需要REAPER脚本、mymidistuff、官方多模型server或训练/优化器程序。训练helper只因词表函数依赖而导入，不运行其数据遍历/训练辅助函数。miditoolkit/portion/sentencepiece是未选路径中的可选/延迟导入；最小适配器直接用内存音符容器，原MIDI/T1/渲染由既有环境处理。如果实际导入或调用仍要求额外组件，停止报告，不自动安装。

本地薄适配器还需编写并测试。这属于下一次同一授权内的实现工作，不是已经完成。不得启动旧server的自动选模/重试链路。

## 3. 一次授权的准确下载与安装范围

新建隔离环境：`C:/Users/29227/Desktop/piano/work/model-sandboxes/ca2-v2.1.0-cpu-01`，使用已有Python3.11.13基座，不共享system-site-packages，不改主venv/转录venv，不改PATH/驱动/系统设置。

**仅允许wheel-lock-candidate.json中的24个固定wheel**，均已有官方元数据URL、精确文件名、版本、大小、SHA256及Windows/Python3.11活动依赖条件；当前全部未下载。自写静态依赖闭包检查通过，尚不是pip解析或运行测试。安装前须再核wheel内部METADATA与锁一致，不允许版本替换、源码编译或额外包。

|主要组件|候选版本|已核metadata/HEAD的wheel大小|
|---|---|---:|
|torch CPU|2.6.0+cpu，cp311 win_amd64|206,540,444B|
|transformers|4.31.0|7,386,722B|
|numpy|1.26.4|15,811,913B|
|tokenizers|0.13.3|3,469,503B|
|huggingface-hub|0.23.4|402,633B|
|sympy|1.13.1|6,189,177B|
|其他18个声明依赖|详DEPENDENCIES.md与逐文件锁|合计4,698,578B|
|**24包合计**||**244,498,970B，约233.17MiB**|

其他依赖具体为certifi、charset-normalizer、colorama、filelock、fsspec、idna、jinja2、markupsafe、mpmath、networkx、packaging、pyyaml、regex、requests、safetensors、tqdm、typing-extensions、urllib3。不安装torchvision/torchaudio/CUDA/accelerate或其他extras。mido、T1及FluidSynth使用现有项目环境，不向模型venv搬入整个项目依赖树。

源仅限官方PyTorch CPU分发与PyPI发布的文件：download.pytorch.org、download-r2.pytorch.org、pypi.org、files.pythonhosted.org。总新增传输硬上限 **300MiB（314,572,800B）**，其中后续元数据/文本最多16MiB；每个wheel必须等于清单大小及hash。不是授权任意300MiB内容。额外权重/大型CA发行包/备用模型均为0字节。模型直接复用已下载small ZIP，只展开model的3个文件，不取optimizer。

本轮检查发现旧候选torch2.5.1存在与weights_only加载直接相关的已公开漏洞，官方标记≤2.5.1受影响、2.6.0修补该项，故本方案排除旧候选，采用隔离2.6.0 CPU。不是改动既有转录环境，也不声称2.6.0无任何其他问题。[PyTorch官方公告](https://github.com/pytorch/pytorch/security/advisories/GHSA-53q9-r3pm-6pq6)

transformers4.31.0保留与模型保存元数据相同的版本作为兼容性候选；其声明的基础依赖已读取。二者联合运行仍待测试，不等作者保证。[官方PyPI元数据](https://pypi.org/pypi/transformers/4.31.0/json)

获准后的加载方式：用明确的T5配置构造模型，PyTorch显式 `weights_only=True`、CPU加载，严格核对state_dict键、形状与1944行embedding；不用可能隐含其他加载行为的旧server。不回退weights_only=False、不追加陌生反序列化globals，不联网自动补模型；安全加载不支持就停。优化器状态绝不读取。

完整锁已具体到文件，授权后只要条件都满足，就从校验、下载安装、codec测试走到一次生成和试听交付，**不用逐包再请示**；越出条件才停。

## 4. 磁盘、内存与许可边界

已核：small ZIP201,092,169B已在本地；需展开模型215,746,892B；新的24wheel共244,498,970B。wheel的展开后安装空间尚未读取，整个隔离环境、缓存、模型及短试听**预计4–6GiB**，本实验目录增长硬上限6GiB，开始前磁盘可用至少8GiB。已有原曲、旧env和成果不计入可清理对象。

运行内存仍是估算2–4GiB/单small进程；启动前重新实测系统可用RAM≥6GiB，生成中进程RSS>4GiB或可用RAM<2GiB停止，600秒超时/OOM也停止。这些是保守本地控制线，不是官方最低配置或运行保证。本轮21:55:16实测：RAM总15.67GiB、可用4.3646GiB，显存空闲4629/6144MiB，C盘空闲87.2189GiB；**仍低于本地RAM启动门槛**。CIM查询被拒绝，其零值仅失败占位；改用Windows只读内存接口取得上述数值，失败记录也已保留。首次CPU，不安装CUDA，不自动切GPU。资源不够先报告，用户自行关闭不用程序后可在同一授权范围继续，不自动结束用户程序或改系统。

许可依据：缓存官方仓库MIT文本及输出免责声明已读；作者表示不主张生成输出权利，但仍保留第三方版权条件。small ZIP没有独立权重许可证/NOTICE，权重打包再分发/销售软件的覆盖仍未知。包元数据列torch BSD-3-Clause、transformers/hub Apache-2.0等，但具体wheel附带第三方条款还须获准下载后保存核对；numpy等分发包含额外组件，不能只看顶层简称。现有音源/FluidSynth许可材料沿用，商业分发仍不自动通过。

本次拟仅个人本地技术/试听研究；这不是商业许可认证或法律结论。如新看到的明确条款与本实验相冲突，则停报。安装授权不包括公开作品、销售/再分发、训练或产品集成。没有作品上传、付费API或按次费；依赖下载服务器只得到普通请求信息，模型离线运行。

## 5. 第一首的固定最小输入与试听

沿用已保存且冻结hash的 `work/ca2-small-archive-review-20261104-01/first-song-minimal-plan.json`，不重做拍点预检：

- A三下、每参考拍暂作1quarter，为助手选择的操作假设；用户认可仍仅局部整体，未确认每拍/首拍/唯一拍号，B/C原候选保留。
- 输入起音上下文22.955208–29.901042秒，45音；所选每个音完整松键均有映射，最远原off31.219271，量化可到31.222396。原钢琴/CC事件不删、不截、不重新起音。
- cello42新增起音目标24.688542–28.582552秒，共3.894秒、三组；前/后起音上下文约1.733/1.318秒。自然音尾可延续到原31.222396映射边界，所以“3.9秒”指起音目标窗口，不强裁音尾凑长度。最终试听仍23–32.5秒，播放器+23=原MIDI秒。
- 左侧1quarter上下文短小节、末端q19–20结构桶是输入组织，非认定原曲弱起或添加演奏拍；实际codec必须验证末端off和跨小节持续。较长片段右phase-break问题原样保留，本次不跨它。Cs327不运行。
- 三个短音保留原生d:0（原关注44/40ms两音，加前文46ms一音），不删音/硬加1tick。源码词表ID1431明确存在，实际官方tokenizer/权重使用待测；丢失原短时值，不把用户旧副本听感套用到新编码。d3/d2正时值备选未采用。
- CC64、声学尾音、逐音力度、精确速度变化及情绪信息未完整送入模型；精确时间只保留于逆映射，原琴最终继续使用原MIDI/原底轨。无软和弦文字接口保证，不逐音强吸附和弦。

获准后的无生成前置检查：官方tokenizer的**每一个ID**与冻结1944表相同；所有输入无unk且ID合法；钢琴不mask、恰3个cello mask、空目标头保留；d0、跨小节、缺off拒绝、q19末端桶及时间往返检查通过；实际输入≤1024token，否则停，不截上下文来凑长度。

一次生成：CPU、单small、seed32701、temperature1、top_p0.85、num_beams1、num_return_sequences1、max_new_tokens512、use_cache=false，600秒上限。提议单声部cello范围36–72，模型是否遵守待实际检查。只调用一次generate；允许自然休止，不规则写旋律、不重抽、不备用模型。若输出零/负时值、越域/越目标起音/不单声部、非法token或未支持尾音，记录原输出并停止有效性判定，不修音后声称成功。

输出若有效，用T1保留原603事件、两轨、tempo/CC顺序，仅新增可编辑弦乐轨，逐事件验证。固定三路原琴/现49音violin参考/新cello，现有FluidSynth2.6.1、GeneralUser GS、synth0.65、44.1kHz、reverb/chorus off、琴与声部附加0dB、共同+6dB、同9.5秒底轨；新声部力度64是渲染策略，不称模型表情。削波/底轨差异就停报，不逐版归一化。violin/cello音色差异单列，技术通过不证旋律好听或理解情绪。

允许在同次授权中修复自己的机械转换/日志代码并对**同一原始模型输出**重新验证/渲染；不因此再调用模型或修改其旋律。完成就停，等用户决定是否做更长片段；可评价不好，不能由此宣称Cs327也行。

## 6. 一次性决策及停止条件

可一次批准 `single-decision-plan.json`：**24个固定wheel、总新增传输≤300MiB；隔离CPU环境；复用已取得small权重和固定源码；先做技术验证，通过后第一首一次生成并交付固定条件试听**。当前尚未获该许可，所有安装/执行/推理仍为0。

以下任一项不满足即停并说明，不扩大下载或自动换方案：新包/新版本/新权重、需要源码编译或系统DLL安装、hash/尺寸/内部依赖不符、超下载/磁盘预算、资源不足、许可明确冲突、安全加载失败、tokenizer/codec/state_dict不符、OOM/超时、输出非法、原琴T1变化或固定混音削波。配置匹配仍不等真实训练词表语义已证明，这个残余不确定性将贯穿一次探索并保存。

清理仅可针对新实验venv/wheel缓存/临时渲染文件，先校验绝对路径，保留归档身份、报告、原始输入输出及全部音乐历史；不自动清理用户旧文件。报告、MEMORY、HANDOFF、阶段交接已更新，等待一次决定。

## 操作证据

新源码下载及hash见download-verification；完整token/导入链见static-audit；旧缓存换行还原证据见newline-reconciliation-final；官方依赖元数据见package-metadata / torch METADATA；24文件锁见wheel-lock-candidate / requirements-candidate；最终保护结果见final-integrity。自写脚本仅下载授权文本、读取公开元数据、解析AST/JSON和算术，未执行外来源码。详COMMANDS.md。
