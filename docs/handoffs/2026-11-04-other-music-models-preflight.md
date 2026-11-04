# 其他音乐模型预检交接：停止等用户决定

2026-11-04；本轮仅预检，没有下载权重、安装／升级依赖、改系统设置、上传作品或运行新音乐模型。不是独立开发小版本交付，不自动创建任务；后续实验完成再提供新对话接续。用户当前明确要求先停在预检等待许可。

先读：
- `C:/Users/29227/Desktop/piano/MEMORY.md` 最新条。
- `C:/Users/29227/Desktop/piano/work/other-music-models-preflight-20261104-01/REPORT.md`（完整官方来源、代码审查、机器实测、预算、许可、映射与退出方案）。
- 同目录 `status.json`、`local-audit.json`、`hardware.json`、`protected-after.json`及`evidence/`。

推荐唯一条件候选CA2 v2.1.0 small，CPU隔离环境优先。官方small ZIP201092169bytes；标准ZIP716231513；Windows exe ZIP1213521313。总下载small+CPU依赖粗估0.5–1.2GB、预留4–6GB，尚未锁定、解压或验证完整性；缺件不自动下载大包。当前GPU3060Laptop6GB/空闲3809MiB，RAM15.67GiB/可用3.76GiB，磁盘87.58GiB空闲；主项目Python3.9.7无torch，Transkun3.11.13为torch2.5.1+cpu且cuda_available=False，严禁冒称GPU可用。

CA2支持已有钢琴上下文＋轨道小节补写及violin40/cello42，但无情绪文字、软和弦候选或乐句标签接口。依赖确认的音乐小节与混合量化网格；两曲都无完整确认网格，源MIDI只有编码tempo=500000、PPQ960，无拍号。不能默认4/4/120。拟Cs32712–22秒（context10–24）和未名22.27–34（context20–38），尚未确认句界。必须先给出锚点、工作副本试听及逐音量化/逆映射误差，再由用户确认。无法映射即停。

原琴最终用T1直保，只新增模型轨；不能拿CA2处理过的琴代替。CA2核心有localhost XML-RPC，但无官方MIDI文件CLI，我们的薄适配器尚未实现。官方REAPER路线需REAPER及Python；NN可独立运行但不等于现成可用。main源码commit5bfe5ea735360165446dfe0da23074a1a0cc8b0a，与v2.1.0 tag不等同：tag没有src，release内实际代码/config/hash须授权下载后核查。

重要执行限制：server自动选CPU/GPU、可能加载两模型并路由、重复请求最多内部9次；输入1650token只警告。官方写出会移八度／去重／改重叠和派生力度。后续须单次实际generate、固定模型、保存原token和转换差分，禁止自动修音后称模型原样输出。T1不接受整轨零音符且无模型CC；全休止结果原样记录，不能补音或偷偷改契约。

本次实际重跑当前T1回读：Cs32725/28音及未名49音全部通过；源323/603事件、源bytes和新增tick/身份保全。保护474个相关结果/生产代码/tests文件hash无改动，非全项目总数。新审计脚本首次漏用capture上下文管理器TypeError，已修正后通过，生产代码未改。

用户本轮新反馈：Cs327两处和弦辅助接话自然，整体仍缺弦乐灵动；原25音好版/28音回应版/旧35音失败/未名49音相对好版/全部历史保留。不标music_acceptance=true/T2通过。未来每曲仅1个新声部、1版，用户可都不满意，完成即停等听审，不训练或集成。

备选：AMT10ms绝对时间、1024token，条件补写MIDI但单cello输出限制待审；ACE Base Lego strings输出音频而非原生MIDI；Suno2026Studio2.0确有MIDI功能，Premier收费、云上传和现行条款独立审查，不沿用旧“只有音频／无限下载／付费即可任意商用”说法。详情/许可边界在REPORT。

给新对话的可复制接续说明：
“接手 piano 其他音乐模型预检。先读上列绝对路径，核对用户新回复；尚无下载、安装、生成或上传许可。先回应网格/候选选择，未经明确同意不要执行安装或模型。不复用以前Codex单次云许可，不覆盖任何音乐文件，不自动创建后续任务。”
