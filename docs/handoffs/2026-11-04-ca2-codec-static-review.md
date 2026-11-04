# CA2 七源码静态核查完成；等待阶段决定

2026-11-04。先读根 MEMORY.md 与本快照，再读：

- C:/Users/29227/Desktop/piano/work/ca2-codec-static-review-20261104-01/REPORT.md
- 同目录 download-verification.json、data-static-audit.json、STATIC_TRACES.md、status.json、protected-after.json、COMMANDS.md。
- 上轮 C:/Users/29227/Desktop/piano/work/ca2-input-plan-20261104-01/feedback.json、download-plan.json（原下载计划保持历史；七文本本轮已获授权并完成，其他部分仍未授权）。
- 原试听 C:/Users/29227/Desktop/piano/work/ca2-grid-feasibility-20261104-01/LISTEN.html 与逐音/映射记录。

本次用户仅授权下载清单内7份固定提交官方源码文本、静态核查。全部HTTP200、73839字节、Git blob哈希及SHA256核对，无下载代码执行/import、权重、依赖、REAPER、音乐上传、付费、模型、新MIDI/音频。自写下载/数值审计脚本运行不等于执行下载代码。

关键修正：固定提交duration词表明确含d:0..192，w:1..192。两个短音不是语法上必然不可编码；可保留N:75及量化起音，但d0丢44.27/40.10ms键长。独立原时值round到CPQ24可得到d3/d2（52.73/36.18ms；第二个off离默认混合端点格），仅计算未采用、未获用户选择。不得删除/机械加1tick；原副本试听保留原短音，不能把该听感当新编码已通过。

Cs327量化松键超踏板释放15.625ms；原琴T1直保能隔离最终钢琴误差，但模型duration路径无CC64语义。不要强推松键早75.91ms。未把踏板延音改成键长，第一首38个门控上界超出支持区。

跨小节时长由全对象noteidx计算，duration在起音小节写一次，正常N解码可跨小节，>192tick截断。slice只遍历内部note_on：前方carry-in不会自动编码；裁掉off变None→d0。片段边界配对/guard/量化移动与去重必须专项查。第一首4、Cs5跨界音尚未解决；包含其键事件的最低包络第一首23.621875–31.242188、Cs3.845313–10.738021秒，不是现成可靠网格。Cs左端越已听范围。建议依据候选证据扩上下文并少量补听；不能删跨界低音/伪造起音或固定速度外推。

核心JSON复算43/19音、2/0零值、最长120/48ticks，无超过192或同音高同起音冲突。新空cello轨必须include_heads_for_empty_masked_measures=True，正常生成路径有此证据。M力度、B速度、L小节长度，非M拍号。CPQ24不意味着默认每1/24端点；默认(8,6)混合格。主拍单位/首拍/拍号未确认，A/B/C全保留，A仅可提议操作假设，不是用户已选择。

版本未知：七文件属于5bfe5ea735360165446dfe0da23074a1a0cc8b0a；v2.1.0 tag无src，target_commitish=main不证明发行包内部相同。spm_train_functions词表前缀及mymidistuff正常REAPER后处理正文未下载，实际token ID/模型embedding兼容未知。普通midisong dump加1click不是输入要求，不能混淆。

结论：两曲均有值得一次最小试听的有损输入方案，但尚未run-ready；优先第一首，Cs网格/踏板/低音边界风险更高。用户只给予第一首23–32.5、Cs4–11.5的“局部试听整体认可”，不是逐拍/全曲/模型通过，未选分组。每曲一次、一条cello、原琴T1原事件保存、q逆映射新增轨、同条件试听仍为提案。

距离试跑：确认实验输入近似/操作分组；完成边界上下文网格与无模型codec核对；另授权small ZIP201092169字节仅归档检查（未下载、内部完整性未知，缺件停，禁止自动下大包）；核对发行代码/词表/权重许可，锁定隔离CPU依赖版本hash字节；重新测RAM后另获安装/实际一次生成授权。现机器数据是上轮历史而非本轮测量。MIT代码不等所有商业权利确定。

原曲/录音/全部旧编配/候选/阶段记录保留；新目录独立，生产代码不改。结束保护结果见protected-after.json。根MEMORY/HANDOFF和阶段记录已更新，完成停止，不自动创建新任务，不下载第八文件，不启动安装/模型。新对话只接续检查，先看用户新授权。
