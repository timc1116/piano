# 确认时间网格 v1（0.3-A）

`piece.schema_version=1.0` 可选增加 `time_grid`，网格自身 `version="1"`。不存在时保持旧行为；不能用 null、不完整对象或候选状态冒充已确认网格。`tempo`/`meter` 继续保留源元数据，确认网格独立保存，发生差异时定位使用 time_grid。旧源 MIDI 的120 BPM可能只是编码值，不能自动视为用户演奏速度。

## 配置与操作

完整例子在 `examples/time-grid.json`，只作演示，不能未经用户确认套用到作品：

```json
{
  "version": "1",
  "status": "user_confirmed",
  "origin_seconds": 0.5,
  "tempo_map": [{"beat": 0, "bpm": 120}, {"beat": 5, "bpm": 60}],
  "meter_map": [{"bar": 1, "numerator": 4, "denominator": 4}, {"bar": 3, "numerator": 6, "denominator": 8}],
  "pickup_quarters": 1
}
```

用户确认配置后调用 `confirm-grid <piece.json> <grid.json> --out <新目录>`。另存grid版本、父版本、analysis、report、Agent上下文、revised.mid、comparison.json；源文件不变。确认内容变更可再次调用产生子版本。版本比较单独报告 time_grid_change，音符变更仍在 changes。状态字符串是调用方的显式确认声明，程序不能验证谁填写了它；Agent不得替用户确认推测值。

## 坐标定义

- `origin_seconds`：非负有限数，累计 beat=0 对应的录音秒数。此前无网格，转换抛ValueError，不把前导静音计成虚构小节。原点可在音符之后，未覆盖音符仍保留秒级分析。
- `tempo_map`：非空数组；首项beat=0，其后严格递增。beat是累计四分音符拍；bpm是每分钟四分音符数，为正有限数。每项从该拍起生效，分段恒速，末段向后延续。rubato须由显式多段近似，本阶段无连续插值或自动估计。
- `meter_map`：空数组表示未知拍号，此时只能秒↔拍。非空时首项bar=1，其后严格递增整数；拍号只在完整小节起点改变。分子1..255，分母支持1/2/4/8/16/32/64/128。最后拍号延续，不支持小节中途切换。
- `pickup_quarters`：0表示无弱起，第一完整小节从beat=0开始。正值需已知拍号且小于首小节长度；弱起编号bar=0，第一完整小节从beat=pickup_quarters开始。单纯前导静音用origin_seconds，不用弱起。
- `beat_in_bar`：从1开始，单位为拍号分母音符；6/8的1..7（右端不含）是八分音符拍，不是复拍子的两大拍。弱起也从1起计数，不补齐缺失的前几拍。小节区间左闭右开，末端写为下一小节第1拍。
- 所有输入数值有限，布尔值不当作数值；不接受重复点、未排序点、缺失或多余配置字段。不默默排序/纠正，避免掩盖用户配置错误。

例子中0.5秒是弱起开始，1秒是第1小节第1拍，3秒是第2小节第1拍并切换到60 BPM，7秒是第3小节6/8的第1拍，7.5秒是其第2拍。

## Python API 与误差

```python
from piano_assistant.model import read_json
from piano_assistant.time_grid import TimeGrid
clock = TimeGrid(read_json("examples/time-grid.json"))
clock.seconds_to_beat(7.5)               # 9.5个四分音符拍
clock.seconds_to_position(7.5)           # {'bar': 3, 'beat_in_bar': 2.0}
clock.position_to_seconds(3, 2)         # 7.5
clock.beat_to_seconds(9.5)               # 7.5
clock.position_to_beat(3, 2)            # 9.5
clock.beat_to_position(9.5)             # 同上位置
```

固定/变速测试中秒↔拍往返误差<1e-9（各自单位）；小节归属在小节边界±1e-9四分音符拍内吸附边界，避免浮点误差误归前一小节。位置往返容差2e-9四分音符拍；远离该容差的边界前后保持左闭右开。不宣称任意极端数值均有同等精度；构造时不可表示的速度/拍号区间拒绝。

## 不变量与范围

确认不改变notes/pedals/duration_seconds/source/tempo/meter，不量化、不重转录。旧schema1.0数据可直接读，新的 time_grid 通过验证后才参与转换。后续显式音符编辑保留网格，不随音符移动网格原点。

导出MIDI仍以固定120 BPM编码绝对时间，保留既有源拍号写出策略，不输出已确认 tempo/meter 网格。JSON是确认网格的持久化载体；重新导入MIDI不会恢复它。验证要求确认前后MIDI字节相同，导出再导入音符和CC64误差<1ms；不能把此结果称为网格MIDI往返。完整tempo map导出另行安排。

analysis保存time_grid，report显示配置，Agent上下文包含完整网格。0.3-C已增加批量节奏/休止/小节标注，segments.measure为可信起点小节或null，详见RHYTHM_CONTRACT.md；0.3-B提供独立自动节拍候选。
