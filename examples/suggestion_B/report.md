# 钢琴片段分析

这是程序计算的证据报告，尚不是 AI 创作评论。

- 作品：`7673f417d740bba6` / `revision-673dfa366559`
- 时长：9.80 秒；音符数：16
- 风格：中性，根据录音判断。
- 速度与小节：未据转录强行推断；导出 MIDI 的 120 BPM 仅用于时间编码。

## 调性候选

- C major（轮廓相关系数 0.874，不是正确概率）
- a minor（轮廓相关系数 0.774，不是正确概率）
- F major（轮廓相关系数 0.744，不是正确概率）

## 局部和弦候选

| 时间（秒） | 新起音音符 ID | 候选 |
| --- | --- | --- |
| 0.50–3.00 | n000000, n000001, n000002, n000003 | C (new_onsets) |
| 3.00–5.50 | n000004, n000005, n000006, n000007 | Am (new_onsets) |
| 5.50–8.00 | n000008, n000009, n000010, n000011 | Chord Symbol Cannot Be Identified (new_onsets) |
| 8.00–9.80 | n000012, n000013, n000014, n000015 | G (new_onsets) |

## 优先核对

未触发当前检查规则；不代表转录已验证准确。

## 限制

- MIDI tempo metadata is not an audio tempo estimate; source MIDI accuracy is not independently verified
- Explicit note edits applied; playability and preservation of unconfirmed voices require review
- Onset groups use an 80 ms tolerance; not measures or confirmed harmonic rhythm
- Highest/lowest notes are outer-voice candidates, not confirmed melody/bass or hand assignments
- Sustained notes can reflect pedal resonance; arpeggio harmony and phrase/form detection are not resolved
- Chord names are symbolic candidates; spelling may be enharmonically ambiguous

## 下一步

结合原录音和 critique_context.md，由 AI 给出 KEEP / MODIFY / OPTIONAL EXPERIMENT 评论。
