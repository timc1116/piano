# 节奏与位置证据 v1（0.3-C）

`analyze`、`confirm-grid`、`revise` 的新分析都会重新计算这些派生字段，piece schema仍为1.0，原notes/pedals不变。旧analysis需从保存的piece.json重新生成；没有重转录或量化。

## 定位

`location.start/end` 均包含 seconds、beat、position、status。position为`{bar, beat_in_bar}`或null；单位与边界容差沿用TIME_GRID_CONTRACT.md。区间左闭右开，end可能在下一小节，不表示该小节也被区间占用。点事件start=end表示同一位置。

- no_confirmed_grid：无确认网格，beat/position均null。
- before_grid_origin：时间在网格原点之前，beat/position均null。
- meter_unknown：可计算累计四分音符beat，但position为null；人可读报告仍用秒数。
- user_confirmed_grid：位置来自用户确认网格，不表示程序验证了演奏或转录准确率。

`rhythm.note_locations`按start/id排列，以note_id关联原音符；segments、review_flags、outer_voice_candidates与motif_candidates.occurrences也有location。segments.measure为起点的bar或null，不代表整个区间，也不把80ms和弦分组转换成小节。弱起为bar=0，报告明确标注。候选网格仍被拒绝。未知拍号不自动补4/4。

## 休止候选

`rhythm.rest_candidates`为[0,duration_seconds)中所有音符区间并集的补集，包含start/end/duration_seconds/kind/location。重叠或首尾相接音符合并；类型leading/internal/trailing/whole_piece分别为前导/内部/尾部/整段空隙。空作品且时长0时没有空隙。

这是音符事件空隙，未建模踏板/余响、未识别声部、未量化为谱面时值，不是可听静音或谱面休止判断；漏音或释放时间不准也会改变结果。保留所有正长度空隙，无最小休止阈值。事件末端按作品时长裁剪，兼容原校验允许的1ms末端容差。

## 密度

`rhythm.density_windows`从0开始每2秒分窗，左闭右开，最后一个窗口按实际长度计算。音符计入起音所属窗口，不因延音跨窗重复计数；note_ids可追溯。

- note_onset_count / notes_per_second：音符起音数及每秒值，同时和弦多个音符分别计数。
- distinct_onset_count / distinct_onsets_per_second：完全相同的起音秒数合并为一个时刻；近同时的音仍分开，不用80ms分组。

空窗口为0，时长0则无窗口。固定秒窗不随网格修正移动。它们不是复杂度、切分或质量分数，也不同于quality_review的1秒高密度异常启发式。

## 验证与边界

本版不提供量化操作；未来提供时必须另存派生表示，不能改原作品/MIDI时间。网格仍仅通过JSON持久化，MIDI120BPM为秒级编码。小节定位取决于用户网格正确性；真实节拍/转录准确率仍未验证。

复查保存的合成参考链路（不转录）：

```powershell
.\.venv\Scripts\python.exe scripts/verify_rhythm.py --out work/new-rhythm-verification
```

此脚本依赖本地work/0.3-B/trial-1/confirmed参考产物；独立构造测试在tests/test_rhythm.py。保存的证据见docs/research/rhythm/verification.json。
