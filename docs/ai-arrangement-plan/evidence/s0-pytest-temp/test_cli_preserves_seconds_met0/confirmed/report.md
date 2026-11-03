# 钢琴片段分析

这是程序计算的证据报告，尚不是 AI 创作评论。

- 作品：`70b25ef01302f68e` / `grid-3a783c99c4ea`
- 时长：1.38 秒；音符数：1
- 风格：中性，根据录音判断。
- 时间网格：用户确认；原点 0.5 秒，2 段速度，2 段拍号，弱起 1 四分音符拍。原始秒级音符未量化；网格见下方配置，导出 MIDI 仍用120 BPM编码，不携带确认网格。

## 用户确认的时间网格

```json
{
  "version": "1",
  "status": "user_confirmed",
  "origin_seconds": 0.5,
  "tempo_map": [
    {
      "beat": 0,
      "bpm": 120
    },
    {
      "beat": 5,
      "bpm": 60
    }
  ],
  "meter_map": [
    {
      "bar": 1,
      "numerator": 4,
      "denominator": 4
    },
    {
      "bar": 3,
      "numerator": 6,
      "denominator": 8
    }
  ],
  "pickup_quarters": 1
}
```

## 音符标签与锁定

未列出的音符标签未知；锁定还须查看片段及声部保护。锁定保护音高、起止、力度及声部/手标签，不认证转录或可演奏性。
标签与锁定通过作品 JSON 保存，重新导入 MIDI 不会恢复。

尚未保存音符标签或持久化锁定。

## 声部连续性候选

仅供核对，不自动确认角色或左右手，也不更改已保存标签与锁。

| 线条 | 时间（秒） | 音符 ID | 角色候选 / 原因 | 手候选 / 原因 |
| --- | --- | --- | --- | --- |
| voice-0000 | 0.1875–1.25 | n000000 | 未知 / insufficient_continuity | 未知 / insufficient_continuity |

- 连续性线条不是已确认旋律、低音或手分配；最高音不自动视为旋律。
- 代价不是概率，confidence未知；阈值未经真实钢琴录音校准。
- 交错起音、长音/踏板、大跳和隐含交叉可能误连或断连；未知不代表没有声部。
- 无确认锚点的多声部角色及左右手保持未知；单线条也可能是伴奏。
- 候选不修改作品、已保存标签或锁；用户确认后才通过annotate保存。


## 调性候选

证据不足，暂不判断。

## 局部和弦候选

| 时间（秒） | 起点位置 | 新起音音符 ID | 候选 |
| --- | --- | --- | --- |
| 0.19–1.25 | 仅秒级位置 | n000000 | 未形成可靠和弦候选 |

## 和声窗口与竞争解释

两种秒级窗口均为候选，不自动选择。斜线低音是证据集合最低音，不等于已确认低音声部；琶音中的音可能并未同时发声。
持续音与踏板可能属于前一和声；未解释音可能是扩展音、非和弦音或转录问题，不据此自动删改。完整证据与全部候选见 analysis.json 的 harmony。

### 起音跨度上限 0.6 秒

| 窗口 / 秒 | 证据 | 候选（最多展示12个） |
| --- | --- | --- |
| h6_0000 / 0.188–1.250 | onsets: n000000 | 未知（词汇/证据不足） |
| h6_0000 / 0.188–1.250 | onsets_plus_held: n000000 | 未知（词汇/证据不足） |
| h6_0000 / 0.188–1.250 | onsets_plus_held_plus_pedal: n000000 | 未知（词汇/证据不足） |

和声节奏仅比较相邻窗口的新起音完整音级候选，变化时间尚未确认：
- 没有足够的相邻窗口。

### 起音跨度上限 1.2 秒

| 窗口 / 秒 | 证据 | 候选（最多展示12个） |
| --- | --- | --- |
| h12_0000 / 0.188–1.250 | onsets: n000000 | 未知（词汇/证据不足） |
| h12_0000 / 0.188–1.250 | onsets_plus_held: n000000 | 未知（词汇/证据不足） |
| h12_0000 / 0.188–1.250 | onsets_plus_held_plus_pedal: n000000 | 未知（词汇/证据不足） |

和声节奏仅比较相邻窗口的新起音完整音级候选，变化时间尚未确认：
- 没有足够的相邻窗口。

- Both seconds-window scales are uncalibrated hypotheses; neither is selected or a confirmed harmonic segmentation
- Complete templates only: missing chord tones, rootless voicings, altered chords and more than one extra pitch class may remain unknown
- No ranking or probability: all matches remain competitors; a listed extra note is not an error or proven nonchord tone
- Bass is the lowest pitch across evidence, possibly non-simultaneous; spelling is conventional, not inferred notation
- CC64 >=64 extends possible release to next same-track pedal-up; no decay, half-pedal, repedaling or acoustic validation; absent CC64 does not prove no pedal
- Harmonic rhythm uses adjacent exact onset candidate sets only; held/pedal alternatives and window scales can disagree; no functional harmony claim
- Source events, grid, labels, locks and constraints are unchanged; positions use only a confirmed grid


## 功能和声候选

局部调性通过未校准门槛后才列解释；通过不等于确认，相关系数不作为正确率。所有调性/和弦解释并列保留。
半音连接及张力解决仅说明前后音级存在，不证明同一声部实际移动或听感已解决。完整证据见 functional_harmony。

### span_0.6

| 窗口 / 秒 | 局部调性状态 | 证据视图 / 解释（最多12条） |
| --- | --- | --- |
| h6_0000 / 0.188 | unknown: 未知 | onsets / tonality_gate_failed |
| h6_0000 / 0.188 | unknown: 未知 | onsets_plus_held / tonality_gate_failed |
| h6_0000 / 0.188 | unknown: 未知 | onsets_plus_held_plus_pedal / tonality_gate_failed |

### span_1.2

| 窗口 / 秒 | 局部调性状态 | 证据视图 / 解释（最多12条） |
| --- | --- | --- |
| h12_0000 / 0.188 | unknown: 未知 | onsets / tonality_gate_failed |
| h12_0000 / 0.188 | unknown: 未知 | onsets_plus_held / tonality_gate_failed |
| h12_0000 / 0.188 | unknown: 未知 | onsets_plus_held_plus_pedal / tonality_gate_failed |

- Local gates are uncalibrated eligibility rules, not key accuracy or user confirmation; music21 key correlation is not used
- Up to nine onset windows per context; two exact V-I/i arrivals required; modes, sparse or incomplete harmony often remain unknown
- Each key is evaluated independently; multiple passing keys remain conditional alternatives, not diagnosed modulation or polytonality
- Tonality uses onsets only; held/pedal readings remain conditional on that context and may disagree
- Secondary dominants require a matching immediately following major/minor target; deceptive, delayed and rootless resolutions may be omitted
- Borrowing is restricted to parallel natural-mode triads/sevenths; minor support includes natural and harmonic forms, not melodic minor
- Semitone and tension-resolution evidence is pitch-class presence across windows, not paired voices, actual motion, a cadence or audible resolution
- All chord competitors and extra notes remain; no ranking, probability, automatic edits or confirmed functional interpretation


## 声部进行条件候选（voice_leading）

配对未获用户确认；所有数值仅在列出的配对条件下成立。

### confirmed_role_condition

状态：unknown；可用候选边 0；未配对音符：n000000。

| 配对音符 | 起音秒数 | 半音位移 | 类型 | 状态 / 歧义 |
| --- | --- | --- | --- | --- |

双线运动（仅比较同一组转换的可用候选边）：
- 无可比较配对，保持未知；不代表没有声部运动。
展示边 0/0、双线运动 0/0；完整证据和缺失/多音角色诊断见JSON，顺序不代表排名。
### continuity_condition

状态：unknown；可用候选边 0；未配对音符：n000000。

| 配对音符 | 起音秒数 | 半音位移 | 类型 | 状态 / 歧义 |
| --- | --- | --- | --- | --- |

双线运动（仅比较同一组转换的可用候选边）：
- 无可比较配对，保持未知；不代表没有声部运动。
展示边 0/0、双线运动 0/0；完整证据和缺失/多音角色诊断见JSON，顺序不代表排名。

- 所有配对与运动均为条件候选，角色确认不等于线条身份确认；confidence未知。
- 确认角色视图只比较相邻起音组，要求两组全部角色已确认且该角色各有一个音，无其他同角色持续音。
- 连续性视图沿用0.4-B图；歧义与非近优连接保留，不当作已选定运动；不同视图不合并或排名。
- 共同音仅指配对的两个起音音高相同，不证明连续保持、同一手或听觉解决；八度位移不是共同音。
- 跳进为绝对距离至少3半音的工程分组；缺少音名拼写，不能可靠恢复谱面级进、跳进或通用音程。
- parallel_semitone仅指同向等半音移动；同向不等半音不能排除谱面平行三度或六度。
- 双线运动只比较相同起止组、四个不同音符且无配对歧义的两条边；交叉/同音另标未知，不据此判错。
- 长音、交错节奏、踏板残响及隐含交叉可能漏配或误配；不推断持续音斜向运动、不确认功能解决。
- 阈值未经真实录音校准，不写回事件、网格、标签、锁或约束；没有自动修改或风格优劣判断。



## 旋律、节奏与段落条件候选

melodic_structure：全部未确认，角色不等于线条身份。

搜索覆盖：完整（仅声明窗口范围）；保留片段 0 / 0；关系检查 0；截断原因 无。

动机关系：显示0 / 0项。
无候选或证据不足；不表示不存在。

线条轮廓：显示1 / 1项。
- voice-0000：0.1875–1.25秒；unknown；音程[]；轮廓[]；原因['fewer_than_three_notes']

严格半音模进：显示0 / 0项。
无候选或证据不足；不表示不存在。

切分检查：显示1 / 1项。
- n000000：0.1875–1.25秒；unknown / unusable_strand

乐句边界：显示0 / 0项。
无候选或证据不足；不表示不存在。

乐句跨度：显示0 / 0项。
无候选或证据不足；不表示不存在。

段落边界：显示0 / 0项。
无候选或证据不足；不表示不存在。

段落跨度：显示0 / 0项。
无候选或证据不足；不表示不存在。

- 线条来自未确认连续性图；角色不是线条身份，未知角色不自动称旋律，真实准确率未验证。
- 3/4/6音滑窗只是片段假设；半音音程相同不证明核心动机或作曲意图，跨线条关系不证明同一声部。
- exact_repeat仅指音高、起音间隔及原音符时长特征；不含力度、踏板、重音和听觉身份。秒级相同不证明谱面节奏相同。
- 模进仅识别同线条三个连续片段的等半音移调，不覆盖调内模进、倒影或逆行。
- 切分只检查指定主拍层次的弱位起音跨主拍延续；不涵盖所有切分、swing、重音或踏板听感。
- 乐句/段落仅由原音符空隙提出，无终止/可听静音或正式曲式保证，不强制verse/chorus。
- 长音、踏板、交错起音及隐藏交叉可导致误连/断连；阈值未校准，截断后不能声称完整搜索。



## 休止候选与节奏密度

休止候选仅表示全体音符事件的空隙；踏板、余响与转录漏音可能影响听感，不能据此认定实际静音或谱面休止。
小节位置仅依据用户确认网格；区间右端不含，可能标为下一小节。拍号未知或原点之前保留秒级位置。

| 空隙（秒） | 类型 | 起点位置 | 终点位置（不含） |
| --- | --- | --- | --- |
| 0–0.1875 | leading | 仅秒级位置 | 仅秒级位置 |
| 1.25–1.375 | trailing | 第1小节第 1.5 拍 | 第1小节第 1.75 拍 |

密度按固定2秒窗口计算，末窗按实际长度；不同起音时刻只合并时间完全相同的起音。数值不代表复杂度或质量。

| 时间（秒） | 音符起音数 | 不同起音时刻数 | 音符/秒 | 起音时刻/秒 |
| --- | --- | --- | --- | --- |
| 0–1.375 | 1 | 1 | 0.727273 | 0.727273 |

## 优先核对

人工听辨核对：not_verified；流程：pending。用户声明不等于人工真值或准确率验收，疑点继续显示。

规则版本：0.6-3C.1；适用音符：0；状态：not_applicable。

- 规则阈值未经真实录音校准；不输出质量分数或正确概率。
- 未触发不代表准确；漏音、真实踏板和残响均需原录音核对。
- 规则检查仍保留音频转录来源的音符；标签、锁定或版本名不消除疑点。已编辑、MIDI和未知来源音符不作为声学证据，局部编辑后覆盖不完整。
- 低激活仅复述已有 activation_score；残响规则仅适用于 Basic Pitch 的声学结束语义。

未触发当前检查规则；不代表转录已验证准确。

## 限制

- MIDI tempo metadata is not an audio tempo estimate; source MIDI accuracy is not independently verified
- Onset groups use an 80 ms tolerance; not measures or confirmed harmonic rhythm
- Highest/lowest notes are outer-voice candidates, not confirmed melody/bass or hand assignments
- Sustained notes can reflect pedal resonance; harmonic windows and gap-based phrase/section boundaries are unconfirmed hypotheses; formal labels remain unknown
- Chord names are symbolic candidates; spelling may be enharmonically ambiguous

## 下一步

结合原录音和 critique_context.md，由 AI 给出 KEEP / MODIFY / OPTIONAL EXPERIMENT 评论。
