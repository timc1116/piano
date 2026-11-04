# CA2完整词表已静态核对；等待一次性CPU最小试听授权

2026-11-04。先读MEMORY及本快照，再读：

- C:/Users/29227/Desktop/piano/work/ca2-tokenizer-trial-plan-20261104-01/REPORT.md
- 同目录single-decision-plan.json（下一次唯一有界提案）、wheel-lock-candidate.json / requirements-candidate.txt / DEPENDENCIES.md。
- 同目录static-audit.json、tokens-1944.json、newline-reconciliation-final.json、download-verification.json、package-metadata.json、final-integrity.json、COMMANDS.md。
- 输入沿用C:/Users/29227/Desktop/piano/work/ca2-small-archive-review-20261104-01/first-song-minimal-plan.json，较长候选/所有原曲保留。

用户本次仅授权4630B固定官方spm_train_functions.py静态核查，并要求一次决定的完整试跑方案。本轮已取得，blob6e018c71c38f30790259af12e758e66667be2c93，SHA256=9f2a122d69ce54d4150883af1ec9f54acc39c0cc109c3a1d8da7868f58a31d8c，实际大小一致。另只读官方包元数据/HEAD/说明，没有下载wheel/其他权重或执行外来代码；无安装/REAPER/推理/作品上传/费用/新音乐。

词表独立按源码顺序重建1944唯一项，特殊0unk/1bos/2eos/3pad与small声明的bos/eos/pad/decoder_start相符（config未声明unk）。I:42=254、d:0=1431、L:24=43、L:72=91、extra_id0/1/2=533/534/535。完整token JSON hash00b24f20dc998646915ad77f1d75bfb2f83d5b70b445abc827745cb1197332cf。证明的是固定源码顺序及config数量/特殊ID一致；checkpoint未附完整训练词表，未加载embedding、未实例化官方tokenizer，不能宣称权重学习语义完全对应或runtime兼容。

源码缺件已消除：所需9模块全在本地（constants/containers/midisong/encoding_functions/preprocessing_functions/spm_train_functions/unjoined_vocab_tokenizer/nn_str_functions/tokenizer_functions）。constants、preprocessing、midisong缓存为LF且多末换行，在内存恢复CRLF再去最后CRLF后精确匹配官方Git blobs，记录不是“源码差异未知”；旧缓存未覆盖。其它模块直接匹配。新增CA源码下载0，已有small不重下；拟“v2.1.0 small权重+5bfe5ea固定源码适配”，不是原发行runtime逐文件已证明一致。REAPER/mymidistuff/多模型server/训练与optimizer不需要；portion/miditoolkit/sentencepiece未选路径，若实际不得不用则停，不自动加包。

为一次决定，已只读官方metadata解析24个固定Windows/Python3.11 wheel，合计244498970B约233.17MiB，逐包版本/文件URL/hash已冻结。主包torch2.6.0+cpu206540444B、transformers4.31.0 7386722B、numpy1.26.4 15811913B、tokenizers0.13.3 3469503B、hub0.23.4 402633B、sympy1.13.1 6189177B，其他18见锁。静态requires约束全满足，不等pip安装或API运行验证。

关键修正旧2.5.1候选：官方GHSA-53q9-r3pm-6pq6标≤2.5.1的weights_only RCE，2.6.0修补，故新独立env用2.6CPU。现有转录env不动。不是宣称2.6无任何漏洞；授权后显式weights_only=True安全加载+严格state_dict/embedding核对，禁止False/陌生globals allowlisting。只T5本地config构造、已下载权重，不远程code/Hub补模型。

待一次批准的完整包：总新增传输≤300MiB（含最多16MiB元数据），只24精确wheel；新env work/model-sandboxes/ca2-v2.1.0-cpu-01，已有Python3.11基座，源码复制/还原hash，展开已有model3文件，写薄适配器；先官方1944全序tokenizer/codec/d0/跨bar/q19 guard/无unk/三mask测试，过后CPU一次generate，再T1/MIDI/三路同条件试听。无换版本/加包/编译/系统DLL安装/大包/备用模型；越界停止，不逐包重复请示。商业许可仍未全清，只个人本地技术试听，若新许可证明确冲突停。

资源：24wheel233.17MiB + 现有ZIP191.78MiB + model展开205.75MiB；全部新环境/缓存/短试听预计4–6GiB、实验增长封顶6GiB、开工空闲盘≥8GiB。模型RSS预计2–4GiB未测，起前可用RAM≥6GiB，过程RSS>4或系统free<2、OOM/600秒超时停。本轮21:55:16只读实测RAMfree4.3646GiB/GPU4629 of6144MiB/C87.2189GiB，仍未达free6GiB门槛；下轮必须重测。CIM拒绝访问的零占位已标为无效，后用Windows GlobalMemoryStatusEx成功。用户释放内存后可继续同授权，不自动结束用户程序或改系统。CPU限定无CUDA/GPUfallback。

输入：第一首A三下/主拍=quarter操作假设，非确认真拍号；45音起音上下文22.955208–29.901042、全键off在原映射内；cello起音目标24.688542–28.582552（三组3.894秒），自然尾音可到31.222396，不裁尾装作严格3.9秒。3个d0（原44/40ms+前文46ms），保音高/量化起音，丢键长，不改原钢琴，不说用户听过该编码；正值备选未采用。原CC/力度/精确rubato/情绪未完整进模型，原T1钢琴603事件原样，新轨才逆映射；不强和弦吸附。B/C/较长phase-break/Cs327保留。

一次generate seed32701/temp1/top_p.85/beams1/one sequence/maxnew512/use_cache false，input≤1024，mono cello42范围36–72实际遵守待检。异常输出保留停报，不重抽/改旋律/裁尾；可修本地机械适配器后重用同一输出做T1/渲染。原琴/49音旧violin/新cello同23–32.5秒，现有GeneralUser/FluidSynth2.6.1/synth.65，琴声部0dB共+6dB，新声部力度64仅渲染策略；越音域/时域/不mono/0长、T1差异或削波停。新旧音色差异单列，技术不证好听，不外推Cs。交付后停等用户，较长片段另由听审决定。

根MEMORY/HANDOFF/阶段记录已更新，原历史保护结束结果见final-integrity。等待用户一次明确决定是否执行方案；此时尚未安装/运行授权，不开新任务。
