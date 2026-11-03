# MusicXML N1-B 视觉时值修复 → 指法 F1-A（2026-10-30）

用户指出旧PDF把不同实际时值画成类似四分音符。根因是MusicXML仅有`duration`，缺少决定谱面符形的`type`/`dot`；不同显式音乐声部不合并为chord本身则是正确的。

现`musicxml_io.py`对每个音符tie拆分段和休止符写出精确标准类型与0–3附点，并在独立解析时反向核对视觉时值等于`duration`。支持maxima至256th；tuplet尚未实现，任何不能精确表示的时值在创建目标文件前拒绝，不静默量化或伪造。

新合成证据`work/musicxml-N1-B/final-visual-fixed`含112逻辑音符、12个额外tie段、三条显式音乐声部、whole/half/quarter、37处附点和18个休止；music21读取双谱表124显示音段/18休止。MuseScore 3仅作开发QA，两页经Poppler 160 DPI逐页检查，符头、符干、附点、休止、多声部、ties、速度与拍号均正确可读。旧`final-balanced`PDF永久失效。

验证：相关157项通过；完整872项通过、唯一既有沙箱DPAPI失败；pip check、py_compile、diff check通过。新MusicXML SHA256 `1C63463AAE57ABCD268E0408BE405C7AC266008D60F3F3CF05A9B2133707D72E`；新PDF SHA256 `DB1F725E477F1B19621CB103C335E6E93729DD6AC4D1E25D1DC3E44F9780C2AC`。

MuseScore不进入产品、安装脚本、桌面入口或发布包。下一F1-A任务`01a18a80-fa77-7f11-a477-ec42ef2145af`可恢复；继续按原指法边界，仅合成项目，不联网安装，不处理真实工程/账号/模型，不提交推送。
