# MusicXML 显式导出契约（N1-B）

N1-B 在 N1-A 严格双谱表导出的基础上增加跨小节 ties、用户确认的多音乐声部及确认 tempo/meter 变化。`piece` 中的演奏秒数仍是权威数据；MusicXML 只是由确认网格生成的记谱视图。

## 导出前提

- `time_grid.version=1` 且 `status=user_confirmed`，tempo map 从第 0 四分音符拍开始，meter map 从第 1 小节开始。所有音符起止、速度变化点和小节边界必须落在每四分音符 960 divisions 网格，误差不超过 `1e-6`；不静默量化。
- 每个音符都必须有 `hand.status=user_confirmed`，值为 `left` 或 `right`；不从音高、role 或 continuity candidate 猜手别。
- 没有 `notation_voices` 时，沿用 N1-A 的单手单串流/等时和弦限制。同一手出现其他重叠时，必须先保存完整 `notation_voices`：`version=1`、`status=user_confirmed`，每条声部有稳定字符串 ID、确认手别及音符 ID 清单；每个音符恰好属于一条声部，声部手别必须与逐音确认一致。
- 同一条已确认音乐声部内只允许顺序音或起止完全相同的和弦；有其他重叠须由用户拆成不同声部。技术 `voice` 数字只由这些显式声部确定，不反向创造音乐声部。
- `pedals` 必须为空。CC64 不等于可靠踏板谱号或声学延音，N1-B 仍不输出踏板线。

`confirm-notation-voices` 可生成独立 piece 版本；`project-confirm-notation-voices` 通过项目原子事务保存新版本。音高或时间变更会移除旧声部确认，要求重新核对。

## 输出与核验

- 一个 Piano part、两条 staff；确认右手写 staff 1，确认左手写 staff 2。G/F 谱号只是显示选择，不是自动分手、指法或可奏性结论。
- 跨小节音按小节拆段，连续段输出 `<tie>` 与 `<tied>` 的 start/stop；独立读取器重新合并为原 note ID。
- 每条显式音乐声部有确定技术 voice 编号，稳定 voice ID 连同 note ID、velocity、已确认 role 写入 `other-notation` 元数据。
- 确认 tempo 变化写为带精确 offset 的 direction；确认 meter 变化写在指定小节。弱起仍使用隐式第 0 小节。
- 默认每三个小节给第三方排版器一个 system break 提示，改善首轮可读性；第三方仍可重排。
- 每个音符拆分段和休止符除`duration`外还必须写出与其完全一致的MusicXML `type`及0至3个`dot`。当前严格支持maxima至256th及最多三附点；暂不支持tuplet/time-modification。无法精确表示的视觉时值在创建目标文件前拒绝，不能只保留播放时长或让渲染器猜成四分音符。

临时文件必须独立解析并逐音核对 note ID、音高、拍位/总拍长、手别、velocity、voice ID和拆段数，同时逐个验证音符/休止符的`type`与附点视觉时值等于`duration`，并核对 tempo/meter map。成功后才排他发布；既有文件不覆盖。导出不移动项目头或增加 revision。

## 渲染与产品边界

MuseScore 3 仅用于开发期独立 QA：证明标准 MusicXML 可由外部记谱器读取并提供逐页视觉检查证据。成品不捆绑、不调用、也不要求用户安装 MuseScore；它不是运行依赖或产品渲染层。未来桌面内置五线谱应另立阶段评估许可证、体积、交互与发布方式。

当前不输出 CC64 踏板线、调号/最佳拼写、力度/奏法、分句或指法。结构往返和合成谱视觉通过不等于真实作品的完整排版、分手或可奏性验收。
