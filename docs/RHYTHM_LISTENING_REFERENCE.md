# BR3：用户听审后的近似主拍参考与可选 T1 上下文

2026-11-04。本轮保存用户对前段、首次接续及尾段R“大致合适”的反馈；没有改拍或生成编配。

## 当前参考与认可范围

主文件：`C:/Users/29227/Desktop/piano/work/rhythm-reference-20261104-01/reference.json`。

它冻结`work/tail-main-review-20261104-02/R-tail-candidate.sqlite/.json`的revision1/candidate，40点全部不变。新目录的candidate.sqlite/json和reviewed-R.wav是原R的字节副本。原始、B、主拍1/2、全部局部与尾段修正版本保留；没有覆盖它们或把候选改成user_confirmed。

参考schema为`piano-rhythm-listening-reference-1`、revision1，状态为`user_heard_approximately_suitable_candidate`。另存最新feedback，绑定精确候选快照SHA256、来源文件SHA256与source身份。旧候选内部“未听审尾段”等旧反馈保留作历史，当前参考的feedback才是本轮反馈。手工改动该快照或反馈会触发reference_mismatch，必须另建参考，不能继承原认可。

原曲范围 **22.269791666667–40.080208333333秒**；完整试听秒=原曲秒−22.269791666667。登记音频offset0未声学验证；旧7–14秒局部播放器时间＋7=完整试听时间。音频采样取整沿用旧版，不另作对齐。

|来源/听审分段|点数|实际点范围：完整试听秒|听审含义|
|---|---:|---|---|
|原主拍2前段|21|0.239062–8.952604|前约9秒符合心里拍子，非逐点精确确认|
|首次局部接续|9|9.369792–12.900521|有所改善、大致可以|
|R尾段及保留边界/末点|10|13.333854–17.151563|R大致合适；保留位置精度和边界歧义|

整份参考仅适用于本片段；“当前曲子在休止/延音处仍有内在脉搏”作为用户线索保存，不推广为所有作品规则，也不推导出未标拍点的精确位置。B76点仅为可能细分，主拍与细分比例/相位可变化，前三个休止补点的历史反馈仍在B中，不能跨层当成主拍确认。

逐点表在新目录`README.md`与`point-provenance.json`：包括原曲秒、完整试听秒、前后间隔、最早匹配的候选文件、B来源ID/来源类型、原算法状态、所属听审段及点对象哈希。`reference.json`保留完整原候选，因此可以继续追溯休止补点依据。

## 覆盖检查及保留疑点

档案与音频覆盖完整选区；不代表每个内在拍子均被标出。40点严格递增，无重复时刻或35ms点击窗口重叠，中位主拍间隔0.435417秒。

- 三次接续8.952604→9.369792、12.900521→13.333854、13.333854→13.734375的间隔为0.417188、0.433333、0.400521秒。保留原算法断点为位置不确定性，不解释成应该停拍。
- 16.823958→17.151563仅0.327604秒，仍是数值疑点。0.8–1.25倍中位数只是展示异常间隔的启发式，不是音乐判错标准。
- 首点前0.239062秒和末点后0.658854秒没有标点；不自动外推或补齐。
- 所有点精确时刻、拍号、小节首拍、记谱单位/音符谱面时值仍未确认；MIDI120 BPM/PPQ960属于原编码，不当成真实音乐主拍。

详见`coverage-audit.json`。本轮未重新渲染/播放音频，旧渲染审计与用户实际听审属于不同证据；无真实逐拍真值，不报准确率。

## T1 接入边界

检查的实际入口为`piano_assistant/symbolic_m1.py`的make_request、check_request、export_request、compile_proposal及verify_roundtrip。旧T1请求包含原始note/event、tempo_map/meter_map、time_bounds与保存的annotations/time_grid，**没有承载本轮近似反馈/B层的字段**。check_request会完整重建比较，直接加字段会被拒绝。

为避免改变原T1协议/哈希/原轨保护，新增`piano_assistant/rhythm_reference.py`作为外层可选封装，schema为`piano-m1-optional-context-1`：

- `t1_context`：现有T1请求完整不变。本次复用`work/T2-exploration-unnamed-phrase-20261103-01/request/context.json`，目标选区一致，读取上下文18.5–43秒，源MIDI版本吻合。历史角色/情绪配置不代表本轮重新授权生成。
- `optional_context.rhythm_reference`：显式附加时才出现，包含主拍、反馈、逐点来源、参考版本/hash、源版本/音频hash、时间映射、不确定区间与未知拍号/首拍/记谱时值。
- `subdivisions`：默认null；显式include_subdivisions才附B76点、来源及历史点审信息，不设固定比例。
- `generation_authorized=false`：本轮仅准备读取上下文，没有模型调用、自动生成或播放。

交付`model-context.json`含B，`model-context-main-only.json`不含B；`t1-context-original.json`为旧请求字节副本。模型可以读取外层JSON；**它不是旧T1 import命令直接接受的request**。未来使用前须调用validate_bundle(bundle, reference)，它重新检查原T1请求、来源、参考内容与封装哈希，然后返回未变的t1_context用于既有T1提案校验。不能把封装直接替换旧请求，不能省略新鲜度检查。

源MIDI/工程head/revision/音频内容或映射变化会拒绝；源版本相同但其他文件路径/选区的参考也拒绝，不静默混用。项目路径仍要求真实编辑器probe，不编造“无草稿”；当前真实参考绑定独立MIDI/录音，其他进程的编辑草稿未知。外层导出在源锁内检查和写出，原T1流程本身未改。

无参考时optional_context为空，原T1请求字节语义与request_id完全相同。没有自动把参考接入现有GUI、provider或模型发送流程；没有扩展MusicXML、拍号推断或量化。

## 命令与验证

```powershell
# 输出目录必须不存在；反馈内容为本轮明确听审，不能将此脚本泛用于新曲目。
.venv/Scripts/python.exe scripts/freeze_rhythm_reference.py --out work/rhythm-reference-NEW

# 通用离线封装，输出文件必须不存在；删去include-subdivisions可只附主拍。
.venv/Scripts/python.exe -m piano_assistant.rhythm_reference --request work/rhythm-reference-20261104-01/t1-context-original.json --reference work/rhythm-reference-20261104-01/reference.json --include-subdivisions --out work/rhythm-reference-new-context.json

.venv/Scripts/python.exe -m pytest tests/test_rhythm_reference.py tests/test_symbolic_m1.py tests/test_t1_review_fixes.py tests/test_beat_review.py tests/test_main_pulse.py tests/test_main_reconnection.py -q -p no:cacheprovider --junitxml=work/rhythm-reference-tests-final-20261104.xml
```

最终**188通过，7.01秒**。其中新文件15项涵盖参考/封装回读、非零试听起点、音频映射变化、音频/MIDI/工程版本过期、源/选区错配、内容被改、无网格兼容、B可选开关以及走原T1编译/原轨逐事件回读（合成mock音符）。其余173项为原T1及拍点相关回归。未复跑全仓库测试。

首次测试13通过/1失败，发现工程源上嵌套BEGIN IMMEDIATE造成自锁。改为复用外层工程writer reservation，内层只读；最终原T1真实SQLite竞争保存与新工程过期测试均通过。首次失败、修复后的187项及最终188项XML全部留存，不隐去失败。

真实交付检查：R候选SQLite/JSON回读一致；4份副本逐字节相同；参考JSON/模型封装保存回读及T1验证通过；283原保护项加最新R/报告等共**303文件SHA256不变**；源MIDI287音/603事件、字节内容与录音不变；T1验收记录未改。无音乐生成、安装、模型下载、音乐上传或付费API。实际物理播放/声学对齐/真实拍点精度不在本轮验证范围。

实际新增代码为`piano_assistant/rhythm_reference.py`、`scripts/freeze_rhythm_reference.py`、`tests/test_rhythm_reference.py`；没有改旧T1或旧拍点业务代码。测试/验证/变更文件清单都在交付目录。

固定交接：`docs/handoffs/2026-11-04-rhythm-reference-BR3.md`；下一阶段提示词见`work/rhythm-reference-20261104-01/NEXT_PROMPT.md`。本轮完成后停止，下一次编配生成由用户另行决定。
