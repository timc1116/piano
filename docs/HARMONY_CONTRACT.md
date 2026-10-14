# 和声窗口证据 v1（0.5-A）

analysis.harmony 为只读派生证据；piece schema仍为1.0，包暂为0.4.0。重新analyze已有piece.json，无须重转录。原segments的80ms局部和弦候选兼容保留；harmony另提供琶音聚合及竞争解释，不能把旧segments当作已确认和声节奏。

## 窗口与位置

两套未校准、未排名的假设：起音跨度上限0.6秒、1.2秒，selected_hypothesis=null。先按首起音80ms容差形成起音组，按时间/音高/ID稳定排列。依次收集整组；加入下一组将使首末起音跨度超出上限、前后起音间隙大于0.5秒，或新组含至少3个不同音级时另开窗口。上限与间隙均含等号；不跨拆80ms组，不用和弦识别结果反推切分。

每套窗口的note_ids恰好覆盖所有起音一次。start为首起音；end为本窗口音符最大结束、下窗口起音和作品时长的较小值，最后窗无下一起音限制。这是分析区间，参与解释的长音可超过该end，note_ids可回溯完整事件；跨度上限限制起音聚合，不限制长音时值。间隔足够大时保留空隙，不把空隙认定为可听静音。不同尺度可合并或拆散和声，长琶音、快速换和弦、rubato都可能失败，须核对。

location遵循TIME_GRID_CONTRACT/RHYTHM_CONTRACT，仅已确认网格提供拍/小节。无网格、未知拍号和原点之前保留秒级位置；网格更正只改位置，不改变窗口秒数。所有窗口仍为candidate，空作品为unknown。

## 三种证据视图

每窗口interpretations保留三种视图，即使内容相同也明确列出：

- onsets：本窗口全部新起音，含先后发声的琶音。
- onsets_plus_held：再加入窗口开始前起音且原end晚于start的音符。
- onsets_plus_held_plus_pedal：再加入已结束、但同轨CC64可能延续到窗口开始的音符。

held_note_ids与pedal_note_ids独立列出。CC64>=64视为踩下；原音符释放时踏板踩下，则可能延续至后续同轨首次<64，缺少抬起时最多延续到作品末尾。默认track=0，与已有MIDI导出一致；同一时间CC64按原数组先后，末事件决定该刻状态，恰好抬起的时间不算延续。只建模释放时已踩下，不猜测再踩捕捉；不建模半踏板、音量衰减或真实共鸣。缺CC64不证明无踏板，原end可能已经含残响。视图是音级证据并集，不保证所有音在同一时刻实际发声；不修改源end或踏板事件。

## 和弦词汇与竞争解释

遍历12个根音，完整匹配显式模板；所有模板音级必须出现，最多允许一个额外音级。词汇见harmonic_windows.py的TEMPLATES：大小/减增三和弦、sus2/sus4、大小六、属七/大七/小七/小大七/半减七/减七、add9/madd9、9/maj9/m9、11/m11、完整13。未覆盖的变化音、无根音、缺音和弦及多余音级可能未知；不把未知硬塞成最近和弦，也不补虚构音。

每个candidate含symbol、root_pc、quality、chord_pitch_classes、extra_pitch_classes、supporting_note_ids、unexplained_note_ids、fit、bass_pitch/bass_pc、inversion、nonchord_bass。所有匹配保留，无分数/排名，confidence=null；序列只按根音和词汇表稳定枚举。

fit=exact_pitch_classes或one_extra_pitch_class。C/E/G/D可同时解释为Cadd9，或C三和弦加待解释D；unexplained不代表错音，也不证明是经过音/倚音。相对根音、对称和弦保留多个根音，如C6与Am7/C，不强选一个。倍频/重复音保留各ID，音级只用于匹配。

低音为该视图所有证据中的最低音，包括不同时间起音及可能前和声残留；不借用或确认声部标签。低音不是根音则symbol加斜线；在模板内时inversion为模板根/三/五/七/扩展音的从0开始位置（扩展音沿模板顺序），不在模板内则inversion=null、nonchord_bass=true。命名采用固定常用升降号拼写，不恢复原谱等音拼写或调性功能。

## 和声节奏与报告

每套hypothesis的harmonic_rhythm_candidates比较相邻窗口onsets视图的完整音级匹配(root_pc,quality)集合，忽略转位：任一无完整匹配为unknown；相同集合为same_candidate_set；有交集为overlapping_candidates；非空且无交集为change_candidate。保存窗口引用、当前起点、两起点秒间隔、location。它们全是candidate，不是确定变化时间、实际和声时值或每小节和弦数；长音/踏板视图与另一尺度可能反对该解释。第一窗没有变化事件；不引入功能和声（0.5-B）。

report按尺度/窗口/证据列候选及未解释ID，每格最多展示12个，超出会明确提示，JSON与Agent上下文保留全部；显示顺序不代表优先级。可引用窗口ID/秒数/音符ID，需回听核对，不据未解释音自动删改。

## 不变量与验证边界

原音符、踏板、来源、网格、标签、锁、意图约束均不写回；保存/重读MIDI字节保持。真实和声准确率、踏板声学、用户提供歌曲MIDI/WAV对应关系未验证。新增测试和实际CLI验证详见阶段记录docs/iterations/0.5-A.md。
