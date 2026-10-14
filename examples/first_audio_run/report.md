# 钢琴片段分析

这是程序计算的证据报告，尚不是 AI 创作评论。

- 作品：`1c16b4221771acd3` / `original`
- 时长：13.00 秒；音符数：30
- 风格：中性，根据录音判断。
- 速度与小节：未据转录强行推断；导出 MIDI 的 120 BPM 仅用于时间编码。

## 调性候选

- F major（轮廓相关系数 0.853，不是正确概率）
- C major（轮廓相关系数 0.812，不是正确概率）
- d minor（轮廓相关系数 0.632，不是正确概率）

## 局部和弦候选

| 时间（秒） | 新起音音符 ID | 候选 |
| --- | --- | --- |
| 0.49–3.00 | n000000, n000001, n000002, n000003, n000004 | C (new_onsets) |
| 3.00–5.49 | n000005, n000006, n000007, n000008, n000009, n000010, n000011 | Am (new_onsets) |
| 5.49–6.47 | n000012, n000013, n000014, n000015, n000016, n000017, n000018, n000019 | F (new_onsets) |
| 6.47–7.98 | n000020 | F (onsets_plus_sustained) |
| 7.98–9.63 | n000021, n000022, n000023, n000024, n000025, n000026, n000027 | G (new_onsets) |
| 9.63–9.85 | n000028 | G (onsets_plus_sustained) |
| 9.85–9.97 | n000029 | G (onsets_plus_sustained) |

## 优先核对

- 0.49–0.72：n000000 较低模型激活；先核对录音，不据此判断弹错或自动改音。
- 3.00–3.14：n000006 较低模型激活；先核对录音，不据此判断弹错或自动改音。
- 3.00–3.54：n000009 较低模型激活；先核对录音，不据此判断弹错或自动改音。
- 3.01–4.14：n000011 较低模型激活；先核对录音，不据此判断弹错或自动改音。
- 5.49–5.81：n000012 较低模型激活；先核对录音，不据此判断弹错或自动改音。
- 5.51–5.99：n000014 较低模型激活；先核对录音，不据此判断弹错或自动改音。
- 5.51–6.48：n000018 较低模型激活；先核对录音，不据此判断弹错或自动改音。
- 5.51–6.18：n000019 较低模型激活；先核对录音，不据此判断弹错或自动改音。
- 6.47–6.73：n000020 较低模型激活；先核对录音，不据此判断弹错或自动改音。
- 7.98–8.70：n000022 较低模型激活；先核对录音，不据此判断弹错或自动改音。
- 7.98–8.16：n000023 较低模型激活；先核对录音，不据此判断弹错或自动改音。
- 7.99–9.20：n000024 较低模型激活；先核对录音，不据此判断弹错或自动改音。
- 9.63–9.85：n000028 较低模型激活；先核对录音，不据此判断弹错或自动改音。

## 限制

- Activation scores are uncalibrated model evidence, not probabilities of correct notes
- Velocity is an activation proxy, not measured keyboard velocity
- Pedal was not estimated; note ends may include resonance; no quantization applied
- Basic Pitch analyzes 88 pitches; higher-level analysis must not treat transcription as ground truth
- Onset groups use an 80 ms tolerance; not measures or confirmed harmonic rhythm
- Highest/lowest notes are outer-voice candidates, not confirmed melody/bass or hand assignments
- Sustained notes can reflect pedal resonance; arpeggio harmony and phrase/form detection are not resolved
- Chord names are symbolic candidates; spelling may be enharmonically ambiguous

## 下一步

结合原录音和 critique_context.md，由 AI 给出 KEEP / MODIFY / OPTIONAL EXPERIMENT 评论。
