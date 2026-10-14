# Codex：钢琴创作分析与辅助 Skill 开发提示词

我想让你为我设计并实现一个「AI Piano Composition Assistant / 钢琴创作助手」，用于分析我自己录制的钢琴创意，并给出具体、可演奏的修改和发展建议。

请先研究现有开源方案，再决定架构，不要从零重复造轮子。优先调查并评估以下 GitHub 项目及其依赖：

- Woodshed AI
- Spotify Basic Pitch
- midi-composer-mcp
- MCP Music Analysis
- Audio-Analysis-MCP
- HumTheory
- docker-audiolla
- 其他你认为更成熟、维护更活跃或效果更好的开源项目

如果这些项目中的某些部分可以直接复用，请优先复用；如果不适合，请说明原因并选择更合适的替代方案。

## 一、我的实际使用场景

我平时弹钢琴时会突然想到一些旋律、和弦、伴奏型或短小片段。

我会直接用手机或其他设备把它录下来。

录音可能只有：

10 秒、20 秒、30 秒或几分钟。

录音质量不一定专业，可能包含：

- 手机麦克风录制
- 环境噪声
- 踏板延音
- rubato
- 不稳定 tempo
- 多声部钢琴
- 左右手同时弹奏
- 偶尔弹错的音
- 不完整的 musical idea

我希望以后能够直接把 MP3 / M4A / WAV 等录音交给这个系统，然后让 AI 理解我弹了什么。

重点不是让 AI 从零替我作曲，而是：

MY IDEA → TRANSCRIBE → UNDERSTAND → ANALYZE → SUGGEST → DEVELOP

必须尽量保留我的原始创作意图。

## 二、第一阶段：Audio → Musical Representation

系统首先分析录音。

优先考虑 Basic Pitch 或其他更适合 polyphonic piano transcription 的模型。

尽可能提取：

- MIDI notes
- pitch
- onset
- duration
- velocity
- tempo
- beat
- key / tonal center
- time signature（能可靠判断时）
- melody
- bass line
- chord candidates
- chord progression
- harmonic rhythm
- rests
- phrase boundaries
- repeated motifs

对于钢琴这种 polyphonic instrument，要特别处理：

- sustain pedal
- overlapping notes
- arpeggios
- broken chords
- ornaments
- rubato
- voicing
- melody note 与 accompaniment note 的区分

不要因为某个 transcription model 给出了结果就假设结果一定正确。

系统应该保存 transcription confidence，并允许 AI 判断：

“这个音可能是录音识别错误，而不是用户真的弹了这个音。”

如果某些信息无法可靠判断，应该标记 uncertainty，而不是伪造精确结果。

## 三、第二阶段：Music Theory Analysis

把 transcription 转换成适合 LLM 理解的结构化音乐信息。

例如：

Key: D minor

Tempo: ~72 BPM

Chord progression:
Dm9 | G13 | Cmaj7 | A7alt

Bass:
D → G → C → A

Melody:
F4 A4 C5 D5 | ...

同时提供 MIDI note / pitch / duration 等详细数据。

分析至少包括：

### Harmony

- chord identification
- chord extensions
- chord inversions
- slash chords
- non-chord tones
- secondary dominants
- modal interchange
- borrowed chords
- chromatic harmony
- tritone substitutions
- reharmonization opportunities
- tension / resolution
- harmonic rhythm

### Voice Leading

分析：

- common tones
- semitone movement
- inner voices
- soprano movement
- bass movement
- unnecessary jumps
- parallel movement
- contrary motion

并判断有没有更自然的 piano voicing。

### Melody

分析：

- motif
- repetition
- sequence
- contour
- interval structure
- tension notes
- target notes
- chord tones / non-chord tones
- rhythmic identity
- phrase length
- melodic development opportunities

### Rhythm

分析：

- groove
- syncopation
- rhythmic repetition
- density
- rubato
- phrase timing
- rhythmic tension/release

### Form

如果录音足够长：

识别可能的：

A
A'
B
intro
verse
chorus
bridge
transition
ending

但不要强行套流行音乐结构。

## 四、第三阶段：AI Critique

这是整个系统最重要的部分。

不要只是告诉我：

“这是 Cmaj7。”

我要的是创作层面的反馈。

例如：

“0:13–0:17 这一句旋律本身很好，建议保留。”

“第二次重复与第一次过于相似，可以只改变 bass note，同时保留上方 melody。”

“这里从 Am7 到 Dm7 的移动比较平，可以尝试 A7(b9) → Dm9 增加 dominant tension。”

“右手最高音跳跃比较大，如果把 voicing 改成 E–A–C–D，可以保持 melody 不变，同时让 inner voice 更顺。”

“这个 motif 已经出现两次，第三次可以 sequence 上移，而不是完全重复。”

反馈必须尽可能关联具体：

- timestamp
- measure
- chord
- note
- voice
- motif

不要只给抽象建议。

## 五、非常重要：Preserve My Idea

默认原则：

不要直接重写我的作品。

首先区分：

KEEP
MODIFY
OPTIONAL EXPERIMENT

如果某个 musical idea 很有辨识度，优先告诉我：

“这里建议保留。”

所有修改建议尽量解释：

1. 原本是什么
2. 为什么可能存在问题
3. 可以怎么改
4. 改完会产生什么听觉效果

AI 应该是 composition partner，而不是 replacement composer。

## 六、提供多个修改方向

对于重要片段，不要只生成一个“正确答案”。

例如可以给：

Option A — Conservative
尽量保留原曲，只优化 voice leading。

Option B — Rich Harmony
增加 7th / 9th / 11th / 13th、secondary dominant、borrowed chord 等。

Option C — More Emotional
通过 bass、register、tension、spacing、rhythm 改变情绪。

Option D — Experimental
允许 reharmonization、chromatic movement、unexpected resolution 等。

不同方案必须保持我的核心 motif 可以辨认。

## 七、钢琴可演奏性

所有建议必须考虑真实钢琴演奏。

如果推荐 chord voicing，尽可能输出：

Chord:
Dm9

LH:
D2 A2

RH:
C4 E4 F4 A4

或者：

LH: 1 – 5
RH: b7 – 9 – b3 – 5

并考虑：

- hand span
- register
- muddy low register
- melody on top
- voice leading
- pedal
- fingering（只有有把握时）
- realistic human performance

不要生成理论上成立但实际非常难弹或者听起来浑浊的 voicing。

## 八、修改前后比较

对于建议修改的片段，尽量提供：

ORIGINAL

vs.

SUGGESTED

例如：

Original:
Dm7 → G7 → Cmaj7

Suggested:
Dm9 → G13sus → G7(b9) → Cmaj9

并解释变化。

如果技术允许，分别生成 MIDI：

original.mid
suggestion_A.mid
suggestion_B.mid
suggestion_C.mid

让我可以直接 A/B 比较。

## 九、MIDI 输出

最终应该能够：

Audio
↓
Transcription
↓
MIDI
↓
Analysis
↓
Modification
↓
New MIDI

需要支持导出：

- original transcription MIDI
- revised MIDI
- MusicXML（如果合理）
- structured JSON analysis

如果方便，也生成 piano-roll preview。

## 十、对话式修改

系统必须支持 iterative workflow。

例如第一次分析完成后，我可以继续说：

“0:24 那里我不喜欢。”

“不要改变旋律，只改和弦。”

“第二遍更 Jazz 一点。”

“左手太复杂了。”

“保持原来的 bass。”

“这个 chord 太俗了。”

“不要那么 Jazz。”

“帮我把这个 15 秒发展到 45 秒。”

系统应该记住当前作品的 musical representation，而不需要每次重新分析整个 audio。

## 十一、风格

不要默认所有作品都是 Classical 或 Pop。

应该能够根据音乐本身分析，也允许我指定参考方向，例如：

Jazz
Neo-Soul
R&B
Pop
Classical
Film Score
Japanese Pop
Bossa Nova
Fusion
Ballad
Minimalist

风格只作为 musical vocabulary / analysis context。

不要简单复制某位艺术家的作品。

## 十二、技术架构

请你自行判断最合理的实现方式。

可以考虑：

Audio Input
↓
Preprocessing
↓
Polyphonic Piano Transcription
↓
MIDI
↓
Music Information Retrieval
↓
Structured Music Representation
↓
LLM Composition Analysis
↓
Music Theory Tools / MCP
↓
Revision Engine
↓
MIDI / MusicXML Output

重点研究：

Basic Pitch
librosa
pretty_midi
music21
mido
madmom
Essentia

以及你找到的其他更适合当前任务的库。

对于确定性音乐理论计算，例如：

- chord construction
- scale membership
- intervals
- voice leading distance
- transposition
- reharmonization candidates

优先使用程序计算，而不是让 LLM 猜。

LLM 主要负责：

- musical interpretation
- critique
- creative alternatives
- explanation
- development strategy

## 十三、Skill / MCP

最终我希望这个项目可以方便地被 Codex / AI Agent 调用。

请根据实际情况决定：

- 做成 Skill
- MCP Server
- Skill + MCP
- standalone Python backend + Skill wrapper

如果 Skill + MCP 是最合理的，就这样实现。

我希望最终可以使用类似：

analyze_piano_recording(file)

transcribe_piano(file)

analyze_harmony(piece)

analyze_melody(piece)

analyze_voice_leading(piece)

suggest_improvements(piece)

reharmonize(section, style, intensity)

generate_variations(section)

export_midi(piece)

compare_versions(original, revised)

之类的接口。

具体 API 由你根据架构优化，不必机械照搬这些名称。

## 十四、测试

不要只确认代码能运行。

请准备几类测试：

1. 单旋律钢琴
2. block chords
3. broken chords / arpeggio
4. melody + accompaniment
5. sustain pedal 很多
6. rubato
7. Jazz extended chords
8. 手机录音、有轻微环境噪声
9. 故意弹错一个音
10. 10–20 秒 incomplete musical idea

检查 transcription 和 analysis 是否合理。

尤其检查：

“AI 有没有把 transcription error 当成 composition problem。”

## 十五、最终交付

请最终给我：

1. 项目架构
2. GitHub 项目/库选择及理由
3. 完整可运行代码
4. requirements / dependencies
5. 安装脚本
6. README
7. Skill / MCP 配置
8. 示例输入
9. 示例分析输出
10. MIDI 输出示例
11. 测试
12. 已知限制

README 中给出最简单的使用方式。

理想状态是我以后只需要：

上传一段钢琴录音

然后说：

“分析一下这段创意，先不要大改。告诉我哪些地方值得保留，哪些地方可以改善，并给我三个修改方案。”

系统就可以自动完成后面的 transcription、analysis 和 composition feedback。

## 十六、实施顺序

不要一开始就写大量代码。

按照以下顺序执行：

第一步：
调查上述 GitHub 项目以及其他相关开源方案，检查维护状态、license、功能、兼容性和可复用代码。

第二步：
提出技术架构，并说明为什么这样选择。

第三步：
建立最小可用版本 MVP：

Audio → transcription → structured notes/chords → AI-readable analysis → critique

先确保这一条链真正工作。

第四步：
加入：

voice leading
reharmonization
variation
MIDI export

第五步：
封装成 Skill / MCP。

第六步：
用真实或测试钢琴录音完整跑一次 end-to-end pipeline，并根据结果修复问题。

不要只做一个 demo UI。

优先把底层音乐分析和创作辅助能力做好。

最终目标不是“AI Music Generator”。

最终目标是：

A musician records an idea → AI understands the idea → AI helps the musician make it better.
