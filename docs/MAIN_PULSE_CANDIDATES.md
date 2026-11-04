# BR2 主拍与细分候选最小版

2026-11-04。实现和本地验证完成，等待用户选择主拍相位或提供少量锚点。原始候选、BR1.1三个补点、BR1.2 B/C与旧交接全部保留。用户偏好B、此前三个点听起来合适，只记录相应范围的反馈，不确认B全部76点，更不确认主拍、拍号、首拍或谱面时值。

## 实际输入与已有能力

已阅读MEMORY、HANDOFF、BR1/BR1.1/BR1.2报告与交接、T1修复交接、T2暂停诊断；复查`beat_review.py`、`beat_review_ui.py`、`beat_gap_suggestions.py`、`time_grid.py`。旧编辑器已有隔点奇偶相位按钮、逐点拖动/添加/删除、撤销、SQLite历史、源指纹与音频播放，本轮扩展这些入口，没有重写软件。

旧`time_grid.TimeGrid`要求已确认四分音符单位，并可依拍号换算小节；它不适合承载本轮不确定层级和局部缺点。新层保持在`beat-review-1`旁路档案，不转换为旧time_grid、不写原工程，不自动接乐谱/MusicXML/T1请求。

- 冻结B：`work/beat-rest-review-20261104-01/B-four-cycles.sqlite`，revision1/candidate，与其JSON一致，共76点。70点为MIDI起音筛选脉冲，不是已确定主拍；6点是休止推测。`point_reviews`只支持此前三个点的原内容，新的三个点只有本轮“B比C好”的方案相对偏好。
- 原MIDI：`work/cross-work-value-F3-B/transcription/unnamed/transcription.mid`，287音。当前磁盘工程`work/climax-v1/unnamed-demo.piano`仍head original/revision0，验证过的保存MIDI hash与B来源相同。未观察其他进程未保存草稿；本轮推断绑定独立MIDI，而不是声称获取了实时编辑器状态。
- 原录音：`work/cross-work-value-F3-B/sources/holdout-work-5-unnamed.m4a`重新用既有解码器解码。采样裁剪和旧原录音试听逐字节一致。登记offset=0，未做新的声学对齐；没有混合音频/MIDI特征估计。
- 原曲范围22.269791666667–40.080208333333秒；**试听秒=原曲秒−22.269791666667**。音频实际帧长17.810430839秒（22050Hz取整）。编码120BPM/PPQ960仅用于还原秒数，不作为主拍或四分音符证据；拍号仍未知。
- 没有确认旋律/伴奏/左右手声部标签。只将本片段音高上35%且时长不低于中位数的音归为“可能上声部持续音”；低于音高阈值且短于时长中位数的是另一弱线索，其余不分配。该规则可能误取琶音顶音、内声部或切分，不是声部分离，不强迫一个音等于一拍。

机器核查：`work/main-pulse-review-20261104-01/source-audit.json`、`user-feedback.json`。

## 本轮候选与依据

主拍候选1取冻结B第1、3、5…点；候选2取第2、4、6…点。各38点。两倍只是试听假设；既有点时间不移动，也不强制恒速。B完整对象嵌入`pulse_layers.dense_document`并绑定文档SHA256、原revision、源MIDI/录音SHA，角色明确为possible_subdivision/candidate。两路新的主拍ID与B原ID分开，通过`main_basis.dense_id`追溯，听审支持不跨层自动继承。

| 候选 | 前六个试听秒 | 拍间隔最小/中位/最大秒 |
|---|---|---|
| 1 | 0.009635、0.453125、0.907292、1.366146、1.766254、2.166146 | 0.399891 / 0.442769 / 0.833854 |
| 2 | 0.239062、0.685417、1.089583、1.572867、1.959597、2.418750 | 0.386730 / 0.441667 / 0.699479 |

26个可能上声部持续音的起音，在60ms内接近候选1的有18个，接近候选2的有7个；到最近主拍的距离中位数约7ms与199ms。这给候选1一些辅助支持，建议先听1、再对比2；**不是18/26准确率，不是独立拍点真值，也不确认声部或相位**。相同代理组的MIDI按键时长中位数约0.510秒；36个低区短音仅约0.047秒，不能用这个代理时长比来证明用户所说的二倍关系，转录音尾与真实织体时值可能不同。

逐点表在LISTEN.html及两份JSON；note_evidence保留逐音ID、起止、音高与代理类别；verification.json保留贴近统计。原始起音与推测补点来源分开显示，用户三个认可位置只在B层标绿；主拍全部标候选。

B中这些间隔超过周围四个前/后间隔中位数的1.55倍，标未知：

| 试听区间（秒） | 原曲区间（秒） | 间隔（秒） |
|---|---|---:|
| 8.952604–9.369792 | 31.222396–31.639583 | 0.417188 |
| 12.900521–13.333854 | 35.170313–35.603646 | 0.433333 |
| 13.333854–13.734375 | 35.603646–36.004167 | 0.400521 |
| 16.823958–17.151563 | 39.093750–39.421354 | 0.327604 |

也检查过小间隔（低于周围0.60倍）及长空隙（>1.5秒）。阈值是保守报警规则，不是节奏分类模型；最后一处临界情况可能只是自然渐慢。缺细分或多起音都可能改变后续奇偶相位，因此首次异常后主拍标unknown，不假装后续隔点必然正确。既有B休止补点继续参与两种试听；旧break_before仍在冻结B内保留，不能将其一律当作真停拍。

## 试听、编辑与少量锚点

入口：`C:/Users/29227/Desktop/piano/work/main-pulse-review-20261104-01/LISTEN.html`。

四路同条件：A-recording.wav原录音、B-dense.wav密集点击、M1-main.wav、M2-main.wav。B音频与此前B逐字节一致；全部同原录音、裁剪、22050Hz单声道PCM24、880Hz/0.18增益/35ms点击，未分别归一化。页面支持原位置切换、指定试听起点、显示原曲/试听双时间，及“记录当前时间为锚点”的临时草稿。浏览器设备延迟未校准，不将按钮时间当精确标注；本轮没有自动跟拍估计。

在项目根目录启动现有编辑器：

```powershell
.venv/Scripts/python.exe -m piano_assistant.beat_review_ui --archive work/main-pulse-review-20261104-01/M1-main.sqlite
.venv/Scripts/python.exe -m piano_assistant.beat_review_ui --archive work/main-pulse-review-20261104-01/M2-main.sqlite
```

1. 先听1、2；选点显示原曲秒、试听秒与B来源。拖动或输入原曲秒，双击添加，删除、撤销、重做均沿用已有操作。下方细线是B，红底是可疑间隔。
2. 可以只提供两个或几个锚点：`试听秒:相对拍序; 试听秒:相对拍序`。例如`0.5:0; 2.5:4`表示两个锚点之间跨4个主拍间隔；这是格式例子，**不是本曲建议位置**。拍序不是小节号，第一锚点不自动是首拍。页面记录后把“待填拍序”改成整数，复制到Tk输入框。
3. “预览锚点修正”只在首末锚点之间生成待听草稿。正常区段把用户主拍序映射到B连续索引坐标，再映射回不均匀的演奏秒数；锚点可以不落在B上，局部比值可为3或非整数，不限定2。不同锚点区段可指定不同拍数，保留变速；外部相位不外推。
4. 如果区段含缺点/多点嫌疑，默认只保留锚点，内部未知。只有手动勾选“我指定锚点之间持续拍”，才给该段低可信秒数插值建议；此时局部等秒间隔仅是一种明确的候选，不写演奏。跨>1.5秒的单个B空隙始终不补，即使勾选；该保守门槛可能拒绝极慢但连续的音乐，需手工局部标注。程序不能仅凭空隙区别自由停拍和延长。
5. “录音＋当前拍点”试听当前内存内容；“另存候选版本”追加历史；关闭取消未保存修改。历史恢复成候选。保存锚点后重新打开会显示其内容；后续手动移动拍点时，原锚点依据不冒充新拟合结果。相位按钮从冻结B重新派生，不反复减半，也可撤销。
6. HTML、WAV和JSON是本轮冻结快照，不随Tk编辑刷新。修改后以SQLite/Tk试听为准。显式确认按钮保留，但没有任何自动确认；本轮主拍模式隐藏拍号/谱面单位设置。B档案勿作为主拍编辑目标；新M1/M2与旧B各自独立。

主拍档案source绑定外部MIDI和原录音；变化会提示过期并禁止有效试听/保存/上下文导出。独立MIDI入口无法观察其他窗口草稿，磁盘工程对应关系只代表检查时的保存版本。候选模型上下文导出标main_pulse_candidate与subdivision_status=candidate，默认不包含未确认拍点；没有自动调用模型。

## 测试与可复核结果

- 首轮相关61项通过（2.86秒）；最终扩展回归 **237 passed / 29.18秒**，包括main_pulse、BR1/1.1/1.2、time_grid、beat_candidates、MusicXML、symbolic_m1/UI、project_store。没有跑全项目测试。JUnit：`work/main-pulse-tests-20261104-final.xml`，交付内另有副本。
- 新增16项测试覆盖两种相位、二/三次细分、切分旋律、渐快/渐慢、缺点/多点、普通休止、自由停顿、空数据、不同/非整数比例与离开B点的锚点、非法锚点、源变化/嵌入快照变化拒绝、保存回读/历史、撤销/重做/取消。真实Tk控件处理器调用，声音设备mock；不是人工听验。
- 合成明细：`synthetic-results.json`。手写主拍真值下，二细分/渐快/渐慢/普通休止案例相位1时间误差0ms（从已给密集时刻取子集，不代表检测器达到0ms）。相位2错相；三细分时两条隔点候选最大到最近真值误差200ms，分别仅覆盖6/11与5/11个50ms内参考点；给两个人工编号锚点后3:1例子0ms。缺点/多点纯隔点最多250ms且部分漏拍；算法报警、没有宣布成功。自由停顿无真值，未知段不填。切分测试只验证有密集伴奏线索时不会被偏拍的旋律强行拖走，不证明能从纯切分中恢复主拍。
- 实际四路音频同长度392720帧，无削波。主拍音频逐采样与独立“不归一化叠加”计算比较误差<1e-7；点击窗口外与原录音PCM差0。全部点击来自明确候选时刻，不隐式补拍。
- 实际两份新档均revision1/candidate；保存回读一致、移动/删除后撤销一致、取消不写盘。220个受保护文件（旧三轮试听、源MIDI/录音/工程、T1计划目录）SHA256全部一致。已有B JSON/SQLite/WAV另存副本保持原字节。
- 首次准备脚本试图用工程capture做保存版对照，被既有“缺实时草稿状态”检查拒绝（产物目录尚未创建）；改用`inspect_project`验证的磁盘head/hash作只读对照，不再声称capture实时工程，未绕过保护为生成提供工程来源。后续生成成功。

真实曲目没有逐拍主拍真值，不能报告主拍准确率。弱声部统计与用户偏好只作为试听依据。尚不支持可靠自动声部分离、自动三连音/局部比例识别、自由停拍判定、长空隙续拍、声学对齐、设备延迟校准、编辑后静态WAV自动更新、自动记谱或小节识别。

## 改动与复现

新增：`piano_assistant/main_pulse.py`、`scripts/prepare_main_pulse_review.py`、`tests/test_main_pulse.py`。修改：`beat_review.py`增加可撤销文档替换、层级绑定验证、上下文角色；`beat_review_ui.py`在主拍档案模式加入B背景层、异常显示、锚点输入和候选相位切换。旧候选生成器、休止算法和点击渲染器不改。

```powershell
.venv/Scripts/python.exe -m pytest tests/test_main_pulse.py tests/test_beat_rest_continuation.py tests/test_beat_gap_suggestions.py tests/test_beat_review.py tests/test_time_grid.py tests/test_beat_candidates.py tests/test_musicxml_io.py tests/test_symbolic_m1.py tests/test_symbolic_m1_ui.py tests/test_project_store.py -q -p no:cacheprovider
.venv/Scripts/python.exe scripts/prepare_main_pulse_review.py --previous work/beat-rest-review-20261104-01 --original work/beat-review-unnamed-20261103-01 --gap-review work/beat-gap-review-20261103-01 --project work/climax-v1/unnamed-demo.piano --out work/main-pulse-review-new-run
```

输出目录必须不存在。全部使用现有环境，无安装、模型下载、外部音乐服务/付费API调用。原MIDI/录音/钢琴音符及T1状态不改，不生成旋律，不确认主拍、谱面单位、拍号或小节首拍。更新当前状态和独立交接后停止，等用户选主拍，不自动开新任务。
