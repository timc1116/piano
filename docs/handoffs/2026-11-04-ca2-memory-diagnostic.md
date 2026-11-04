# 当前：只读内存诊断完成，较低门槛待用户确认

用户最新指令暂停安装和模型；旧有界一次授权仍记录有效，但不能自动恢复或降低原6 GiB门槛。
当前报告 C:/Users/29227/Desktop/piano/work/ca2-memory-diagnostic-20261104-01/REPORT.md。
新候选同目录lower-memory-proposal.json（未批准/未实现），完整实测、进程路径、存储目录、保护证据均在该目录。
freeRAM3.447–3.469GiB，commit约20.2/26.668GiB；pagefile11GiB已用.209，C87.19GiB。
66node与68node_repl全部为Codex cua_node运行时，未判泄漏或结束。正常系统/应用背景解释见报告，工作集不可直接相加。
权重存储205.67MiB；6GiB是本地粗估保守线，非官方最低要求，模型峰值未测。

待决定提案：3.25GiB稳定30秒、commit余4GiB、盘8；本实验子进程Job提交硬2GiB、工作集/私有提交软1.75，
系统free<1.5或commit余<2即停，仅终止自己的未来实验子进程；加载后free≥2、余commit≥3、worker≤1.25才生成。
先验证小型合成守护（本轮未做），守护不能建立就停。不能保证物理内存保留或桌面不卡顿。
CPU2线程、600秒、原24包/300MiB/一次generate/安全加载/A/d0/T1保持；不改虚拟内存或系统，不新增依赖。
另一台可控宽内存电脑可候选；云GPU需另批上传、预算和不同Linux/CUDA包，不在旧授权内。
等待用户选择，先不要安装/运行/压力测试/结束进程，不创建新任务。下列为历史。

---


- 2026-11-04 用户暂停安装/模型，要求只读内存诊断；已完成work/ca2-memory-diagnostic-20261104-01/REPORT.md及lower-memory-proposal.json，交接docs/handoffs/2026-11-04-ca2-memory-diagnostic.md。23:26:53–23:27:03三次freeRAM3.447–3.469GiB，总15.668；commit20.19–20.23/limit26.668GiB，pagefile11GiB已用.209/峰1.007，C87.19GiB；无实时换页率证据。66node(WS2.683GiB)+68node_repl(.855)全部Codex cua_node路径；ChatGPT12个WS2.495部分Codex已证，Edge17个1.457、MemoryCompression1.292、svchost96个1.180。工作集含共享，不能直接相加；未判泄漏/未结束进程。内层ZIP目录235storage共215664640B=205.67MiB，标准T5算53916160参数×4相符；未读pickle/加载模型。6GiB仅旧2–4粗估+2余量，非官方/实测。提案3.25GiB稳定30秒+commit余4/盘8，自建子进程Job提交硬2GiB/WS与private软1.75，系统free<1.5或commit余<2即停；500ms监督，加载后free≥2/commit余≥3/workerWS和private≤1.25才准唯一generate，CPU2线程600秒。守护未实现/测试；仅将来获准后用≤64MiB合成子进程验证，不保证物理保留或系统不卡顿。不自动降门槛；旧一次批准保留但当前暂停，等用户确认新提案，24包/300MiB/原加载/单次/A/d0/T1不变。若不愿承受风险优先其他可控内存较宽电脑，云需另批符号上传/新LinuxCUDA依赖/费用；官方A5000示例$0.27h非最终报价。1335保护文件全同，未安装/模型/上传/付费/改系统/结束进程，不开新任务。


详见本轮REPORT、status和integrity；原方案与历史快照不覆盖。
