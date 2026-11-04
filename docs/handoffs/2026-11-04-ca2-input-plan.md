# CA2局部听审反馈与输入方案交接

2026-11-04，项目 `C:/Users/29227/Desktop/piano`。本轮只本地分析与方案，没有下载、安装、联网、上传、费用、音乐模型调用、新MIDI/音频或原曲修改。最新用户要求等待确认，不自动创建任务。

先读：

- `C:/Users/29227/Desktop/piano/MEMORY.md` 最新条。
- `C:/Users/29227/Desktop/piano/work/ca2-input-plan-20261104-01/REPORT.md`。
- 同目录`feedback.json`、`version-audit.json`、`issue-options.json`、`download-plan.json`、`experiment-plan.json`、`hardware-current.json`、`protected-after.json`。
- 历史网格依据 `C:/Users/29227/Desktop/piano/work/ca2-grid-feasibility-20261104-01/REPORT.md`，初预检 `C:/Users/29227/Desktop/piano/work/other-music-models-preflight-20261104-01/REPORT.md`。

用户本轮原话存feedback.json：两首主拍/工作副本整体很好且符合原曲；严格“局部试听整体认可”，不同分组都合适、无明确选择。第一首23–32.5秒(+23)，Cs3274–11.5(+4)，旧74项manifest/16音频及源身份hash一致。精确点击的播放器子集没日志，不能凭ambient REPORT页面推测。原录音声学对齐未核实。逐点/主拍单位/首拍/拍号/整曲/模型效果均未确认。旧pending反馈不覆盖，新证据另存。Cs自动来源low保留，同时增加本段人工整体认可，不继续称该段完全无人工听审。

第一首两个MIDI75短音44.27/40.10ms：原q1最近端点量化为0，旧试听保留原音。联合正时长最小最大端点误差方案算出52.73/54.26ms、止偏+28.26/+33.82ms，未采用/未听。q1.5/q2可消零但全段假设quarter速度升到185–219/247–293BPM，不能为了数字好改单位。实际duration词表/细端点支持待官方编码器核对；不自动+1tick、拉长或删音。

Cs327 D4原off6.628125、CC释放6.630729、副本off6.646354，门控末延15.625ms；把off强压到释放前合法点会变6.552214，早75.91ms，不推荐。最终原琴直接保留原事件/CC可隔离输出影响；CA note-only上下文缺踏板语义仍未解。不能宣称sidecar等于模型读取踏板。

新增边界计算：若直接裁切当前支持区再量化，第一首额外1零时长边界音，Cs额外2个。没有应用裁切。必须查carry-in/out和切片语义，不能将旧“完整端点坐标表”当现成输入。第一首38音门控上界31.658854超当前支持；不要自动跑训练踏板延长/删CC链。

CA本地代码可显式measure_endpoints及按track-measure mask，允许以假设网格做探索，不要求先判唯一真拍号；但需要确定本次操作坐标，不能默默默认4/4/120。保留A3/B4/C4后移；可提议A作为首个操作假设（15/9个参考间隔完整三组，无末尾外推），非用户选择。B相同范围末尾部分小节待查，C留存。各曲首轮只1版/1次generate，不自动做大矩阵或重抽。准确上下文/目标mask尚未冻结，需先解决边界。方案详细设备/参数/监听/T1失败停止线在experiment-plan.json，不冒充可运行输入包。

推荐下一阶段请求是仅获取7份固定commit官方源码文本静态审查，共73839bytes：containers11459、encoding_functions40364、nn_str_functions7076、unjoined_vocab_tokenizer4203、tokenizer_functions1709、myfunctions3599、midi_inst_to_name5429。来源main commit5bfe5ea735360165446dfe0da23074a1a0cc8b0a，完整raw URL和Git blob hash见download-plan。不得import执行；缺更多文件先报告增量。用户尚未授权获取。

可选另授权small ZIP201092169bytes仅归档检查，sha256/内部config/tokenizer/权重许可和解压大小未知；不得自动补716MB/1.214GB包、安装REAPER或执行权重。源码与release尚未比对。权重/依赖/音源商用权未全面核实，代码MIT不等整包可售。当前不申请整个安装；需读包后锁完整wheel版本/hash/bytes/许可再批准，不能编造精确安装清单。

CPU规划：已有`.runtimes/cpython-3.11.13-windows-x86_64-none/python.exe`新建独立venv，拟`work/model-sandboxes/ca2-v2.1.0-cpu-01/`，未创建。不改两旧venv、PATH、CUDA/系统。暂拟torch2.5.1+cpu，transformers/可选sentencepiece与闭包未锁；总下载0.5–1.2GB、盘6GiB为预算。11:50:18UTC实测RAM15.67GiB/可用3.72GiB、C盘87.47GiB、GPU6144MiB空闲3894。启动规划可用RAM≥6GiB、RSS≤4GiB/系统可用<2GiB停，不是官方最低要求，当前不足。运行耗时/峰值未知，无CA/GPU成功记录。

原琴T1字节/事件保真、只映新声部回秒/tick；same GeneralUser/FluidSynth固定底轨/时长/增益，首曲旧49音violin与新cello差异单列，Cs25/28保留。模型全休止或非法输出留证停，不为T1空轨限制补音。可两首都不好，不稳定/产品集成/训练。

本轮旧结果保护结束见protected-after，原1155清单加旧网格目录去重；无旧音乐/生产代码改动。未重跑旧7测试或模型，只数值方案与hash验证。下一助手先读用户决定：仅源码、源码+small归档、或暂停；没有决定就不获取/安装/试跑。若将来清理，只经授权删经绝对路径核对的sandbox环境/模型/cache，永久保留音乐/历史/证据。
