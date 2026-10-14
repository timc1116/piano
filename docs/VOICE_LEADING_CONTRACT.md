# 声部进行条件证据 v1（0.5-C）

只读analysis.voice_leading，不改piece schema或包版本。两个假设独立保存，不排名、不合并计数，selected_hypothesis=null、confirmed=false、confidence=null。角色确认仅来自已有annotations，不替用户确认配对。

## 配对规则

全体起音按首音80ms容差分组，按时间/音高/ID稳定枚举，ID不打破音乐歧义。

- confirmed_role_condition：只考察相邻全局起音组。两组所有音符的role必须user_confirmed；某角色在两端各有且仅有一个新音、两端无其他仍持续的同角色音，且目标起音减源结束在[-0.08,1.0]秒（边界容差1e-9）内，才给candidate边。无音高距离上限，可记录大跳。缺角色不跨组跳过；多音角色、未确认成员、其他同角色持续或时间门槛失败保留歧义及诊断。inner等角色不等于单一声部，即使通过门槛仍仅条件配对。hand不参与。
- continuity_condition：重新从同一piece计算0.4-B图，保留所有连接及原始状态/代价/线条ID、端点原role。connected且两端无歧义为candidate；原ambiguous或接触歧义为ambiguous；非近优为alternative，不删除。两音即可计算一条条件运动，不能因此把0.4-B不足三音的角色候选提升为已确认。原算法12半音上限等仍生效。

未知标签不参与角色配对，但仍可存在独立连续性假设。两个假设可以冲突，不据用户role倒推修正0.4-B图。每假设列unpaired_note_ids（未参与任何candidate边，不等于无声部）。空作品、单音、无可用配对保持unknown。

## 指标与双线运动

每条边可回溯两端ID/音高/实际起音秒数、原end计算的间隙和确认网格位置。signed_semitones=目标MIDI音高减源音高，绝对距离0为common_pitch，1为semitone，2为whole_tone，>=3为leap_semitones；另列same_pitch_class，八度移动不算共同音。共同音表示两个独立起音同音高，不证明连续保持或听觉解决，不计算两个和弦音级交集来替代声部配对。

双线运动只在同一假设内比较同一源组/目标组的两条candidate边，四个ID必须不同，不枚举互斥歧义边组合。列两条边引用、四音ID、两个有向位移、两端绝对垂直半音距：

- 两线均不动stationary；一线不动oblique；反向contrary。
- 同向且位移半音相等parallel_semitone，否则similar_semitone。
- 两端音高顺序反转为crossing，任一端同音为unison_boundary；保留上述conditional_motion算术值，但motion=unknown、status=ambiguous，避免宣布恢复交叉身份。

这里的parallel_semitone仅为半音层面的严格子集；未恢复音名拼写，无法判断通用音程或所有谱面平行（例如大小三度交替）。>=3半音的跳进同样是工程距离分组，不声称覆盖增二度等谱面拼写。不存在平行五八度禁则、审美判错、手分配或自动改音。未起音的持续声部、踏板延续和异步线条不补虚拟音来计算斜向运动。

起音组不是和声窗口、节拍或和声变化；双线比较不保证四音精确同时，80ms阈值未经校准。配对/大跳/长间隙、交错节奏与隐藏交叉可能误配或拒判。报告每假设最多80条边及80项双线关系，明确展示/总数，JSON与Agent保留全部，不排名。小节只沿用已确认网格，未知仍用秒数。

## 保护与验证

原事件、踏板、来源、网格、标签、锁及constraints不写回。验证状态见docs/iterations/0.5-C.md；真实声部准确率、用户素材对应关系与可演奏性未验证。0.5-D不在本阶段范围。

理论参考：[Open Music Theory — Types of contrapuntal motion](https://open-musictheory.github.io/docs/fundamentals/motion-types/)（2026-10-10读取）。教材以通用音程定义平行，并区分同向、反向与斜向；本项目保留半音计量的限制。教材不提供本项目的身份推断、时间阈值或准确率保证。
