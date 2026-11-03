# MusicXML N1-B → 指法 F1-A（2026-10-30）

## 视觉时值补充修复

原`final-balanced`PDF因只写`duration`、缺少MusicXML `type`/`dot`而视觉错误，旧视觉证据作废。修复后音符tie拆分段和休止均要求严格标准类型与0–3附点；暂不支持tuplet，不可表示时写前拒绝。新证据`work/musicxml-N1-B/final-visual-fixed`覆盖whole/half/quarter、37附点、18休止、三显式声部及12个tie续段；两页逐页复核通过。相关157项、完整872项通过/唯一既有沙箱DPAPI失败。MusicXML SHA256 `1C63463AAE57ABCD268E0408BE405C7AC266008D60F3F3CF05A9B2133707D72E`，PDF SHA256 `DB1F725E477F1B19621CB103C335E6E93729DD6AC4D1E25D1DC3E44F9780C2AC`。不同显式音乐声部继续独立；只有同声部同起止音才写为chord。MuseScore仍仅开发QA、非产品依赖。

## N1-B 已完成

- `piano_assistant/musicxml_io.py`支持跨小节ties、确认tempo/meter变化和显式确认多音乐声部。
- 新增`piano_assistant/notation_voices.py`、`confirm-notation-voices`与`project-confirm-notation-voices`；每音必须恰属一条确认声部，声部手别须与逐音确认一致，音高/时间或音符集合变化会移除旧确认。
- 独立往返核对112逻辑音符、12个额外tie续段、voice ID、手别、力度、tempo/meter；music21读取为双谱表。
- 合成24小节三声部谱由本机MuseScore 3作开发期独立QA，生成A4两页PDF；两页逐页视觉检查无裁切、重叠、黑块或不可读符号。
- MuseScore绝不进入成品依赖：未接安装脚本、桌面入口或发布包，软件运行与MusicXML导出均不调用它，用户无需安装。桌面内置五线谱查看仍后续。

## 验证与证据

- 相关148项通过：`work/musicxml-N1-B/validation/related-final.xml`。
- 完整863项通过、1项既有沙箱DPAPI失败：`work/musicxml-N1-B/validation/full.xml`。
- 最终结构证据：`work/musicxml-N1-B/final-balanced/verification.json`。
- 最终MusicXML SHA256：`5751023F5CB58907453C4A07293C5AB10E440E62750FF0611A9794B8E34FB868`。
- 两页QA PDF SHA256：`8A74B23D4A3EDBA37FE83422CA71B110D3EDE63CE760CF485C5D94E757F17188`。
- `pip check`、`py_compile`、`git diff --check`通过；仅既有换行提示。

## 下一 F1-A

按用户顺序进入指法，不回到MusicXML扩展。先完整读取`MEMORY.md`、`HANDOFF.md`、本快照、MusicXML契约/阶段/审计，以及手别、显式音乐声部、可奏性与标注相关实现。先审计项目是否已有独立指法数据模型；若没有，定义显式用户确认与候选分离的契约，再做严格合成闭环。不得从音高、左右手、role或技术voice编号直接确认指法，不把规则建议称为对真实演奏者可靠，不提前做逐组候选接受或清洁机验收。

继续仅用合成项目，不处理真实工程/账号/模型，不联网安装下载，不提交/推送，保留全部未提交改动。阶段完成后按AGENTS只创建一个下一接手任务。

唯一F1-A接手任务：`01a18a80-fa77-7f11-a477-ec42ef2145af`（piano saved project local），标题“钢琴助手：指法 F1-A”。N1-B任务停止开发。
