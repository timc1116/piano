# MusicXML N1-A → 完整五线谱 N1-B（2026-10-30）

## N1-A 已完成

- `piano_assistant/musicxml_io.py` 实现首个严格 MusicXML 4.0 双谱表导出与独立往返核验。
- 只接受确认恒速/单拍号、逐音确认左右手、960 divisions精确拍位、同手单串流或等时和弦、单小节内音符及无pedals；不满足时写文件前拒绝。
- 输出保留note ID、音高、拍位/拍长、确认手别、velocity与已确认role元数据；秒级原演奏仍以项目JSON为权威。
- 新增项目只读导出、CLI `project-musicxml`、桌面“导出 MusicXML”及中英文指南。
- 临时文件核验后排他发布，既有目标不覆盖；导出不移动项目头或增加revision。

## 验证

- `work/musicxml-N1-A/targeted.xml`：11 passed。
- `work/musicxml-N1-A/related.xml`：57 passed。
- `work/musicxml-N1-A/full.xml`：857 passed, 1 failed；唯一失败为既有沙箱DPAPI。
- `work/musicxml-N1-A/synthetic-grand-staff.musicxml`由独立读取器与music21成功读取。
- pip、py_compile、diff通过。仅合成项目；未联网/安装/下载/处理真实样本/账号/模型/提交推送。

## 下一 N1-B

继续用户已确认的 MusicXML／完整五线谱方向，不进入指法。先完整读取`MEMORY.md`、`HANDOFF.md`、本快照、`docs/v0.6/MUSICXML_CONTRACT.md`、`docs/audits/2026-10-30-musicxml-N1-A.md`、`docs/iterations/v0.6-musicxml-N1-A.md`、`piano_assistant/musicxml_io.py`、相关测试与时间网格/标注契约。

优先扩展仍有明确数据依据的结构：跨小节长音拆分与ties、确认的多音乐声部表示、确认tempo/meter变化；同时建立实际乐谱渲染与逐页视觉检查证据。不得从音高猜手别/声部，不把CC64直接升级为可靠踏板谱号，不把自动谱号/拼写/布局当用户确认。若项目当前没有独立声部ID模型，先定义显式确认契约，不用技术voice编号冒充音乐声部。

N1-B完成前仍不得宣称完整排版、分手或可奏性验收；指法、逐组候选接受、清洁机发布验收按用户顺序继续后排。仅合成项目，不处理真实工程，不联网安装下载，不提交/推送，保留全部未提交改动。阶段完成后按AGENTS只创建一个下一接手任务。

唯一N1-B接手任务：`01a18a70-2d18-7c73-a6a1-27726cf508ba`（piano saved project local），标题“钢琴助手：完整五线谱 N1-B”。旧任务停止开发。
