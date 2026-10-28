# 节拍、拍号与第一拍候选 v2

0.3-B 用已有 librosa 0.10.2.post1 的动态规划节拍跟踪器，保留半速/跟踪速度/倍速三种解释。现会在每种脉冲层级上比较3/4、3/8、6/8、2/4、4/4及第一拍相位，但只按起音显著度排序，不把分数冒充正确率。方法参见 [librosa 官方说明](https://librosa.org/doc/0.10.2/generated/librosa.beat.beat_track.html)。不自动确认任何作品网格，不重转录。

```powershell
.\.venv\Scripts\python.exe -m piano_assistant estimate-grid '你的录音.wav' --out work/beat-review
```

也可以明确指定已有分析目录的 decoded.wav；必须使用与作品相同录音和相同时间起点。来源 hash 对应本次输入文件，指定 decoded.wav 时不等于原压缩音频 hash。命令不推断文件与某作品的绑定关系。

## 输出与边界

- 新目录保存 decoded.wav、beat_candidates.json、report.md、status.json。JSON/MIDI 输入被拒绝，目录不得已存在。
- 候选文件 schema_version=1，status 为 candidate 或 unknown。unknown 是成功完成的拒判；解码/文件/算法错误写 failed 并退出1，不伪装成未知。
- source 保存绝对路径/hash；method 保存库版本、采样率22050、hop256、初始速度120、tightness100、trim及策略版本/阈值。
- evidence 保存检测起音、原跟踪节拍（秒）、原跟踪 BPM、起音/拍间隔变异系数、拍对起音的对齐比例，以及恒速拟合最大残差。每个拍号假设另存强拍/其余拍显著度、第一拍相位和并列解释。3/4与3/8可共享相同声学分组，必须由用户结合拍单位判断。
- confidence=null，没有校准准确率；三个速度假设没有概率排名。先对跟踪拍序列线性拟合得到恒速和暂定原点，减少帧量化产生的累计漂移，再给半速/倍速。拟合 BPM 和原跟踪 BPM 可能略有不同。
- 三个 grid_draft 均带 status=candidate，因此被 TimeGrid/confirm-grid 拒绝。meter_map=[] 保持未知；pickup_quarters=0 只是待修正占位，不表示已经排除弱起。原点是暂定脉冲相位，不是已知小节起点。半速的另一种相位没有穷举。

## 策略1的拒判条件

静音峰值≤1e-5；时长<4秒；起音<6个；跟踪拍<4个或无有效速度；起音间隔变异系数>0.18；拍间隔变异系数>0.12；拍与最近起音在70ms以内的比例<0.75；恒速拟合最大残差>70ms。触发任一条件时 candidates=[]，保存原因。

这些是保守启发式，不是自由节奏、rubato或静音的分类器。固定网格因rubato或混合节奏拒判、但跟踪拍点自身稳定且对齐时，会额外列出`exploratory_candidates`：其tempo map逐拍跟随演奏，只为节拍点击试听，不量化音符。原跟踪节拍只覆盖检测区域，片段前后均需试听核对。

## 用户修正与确认

1. 试听核对速度层级（半速/倍速）、原点、拍号、弱起及是否变速。Agent只提出候选，不能替用户确认。
2. 桌面“节拍与拍号”页签可运行完全离线识别、切换候选并试听：高音点击是候选第一拍，低音点击是其余拍。用户也可修改BPM、起拍、拍号和弱起。
3. “保存我确认的网格”才创建`grid`项目版本；项目事务独立重放，音符、踏板、声部标签及MIDI不变。
2. 将选定 grid_draft 对象单独另存为配置，按用户意见修改 origin_seconds、tempo_map、meter_map、pickup_quarters。未知结果也允许用户从示例手工提供配置。
3. 用户明确确认后将 status 改为 user_confirmed，再运行已有命令：

```powershell
.\.venv\Scripts\python.exe -m piano_assistant confirm-grid work/my-piece/piece.json my-confirmed-grid.json --out work/my-grid-version
```

不能把整个 beat_candidates.json 当作网格配置，也不能把候选原点当作第一小节。完整坐标定义见 [确认网格契约](TIME_GRID_CONTRACT.md)。原notes/pedals及音符秒数不变，网格通过JSON持久化，MIDI仍使用既有120BPM秒级编码。0.3-C已实现确认网格下的小节批量定位，见RHYTHM_CONTRACT.md。

## 复查

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_beat_candidates.py -q
.\.venv\Scripts\python.exe scripts/verify_beat_candidates.py --out work/new-beat-verification
```

脚本运行四类合成脉冲实际CLI，以及同源合成音符参考的模拟用户修正、确认与重新读取，保存日志/hash/不变量证据。这里只验证链路和构造条件，不能外推真实钢琴节拍准确率。
