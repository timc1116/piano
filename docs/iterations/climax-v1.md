# 高潮多乐器编配 V1：工程落地阶段

日期：2026-11-01。状态：本地工程原型交付；音乐听验未完成，不是商业发布或全曲质量验收。

## 范围与选型

用户最新完整实施指示替代此前只做 MI-A1 微任务的范围。先读 MEMORY、项目栈、MIDI/时间轴/情感证据/生成/播放/编辑/导出，核查实际硬件及 Q&A、AccoMontage、pretty_midi、FluidSynth 的官方材料。使用 computer-use 技能核查已有 Tk 窗口的新页入口和布局，未改用网页框架或第二套卷帘。没有委派子代理。

研究模型的固定节拍/参考轨/重建输出及未独立确认的权重、素材许可不满足此次保真添轨要求，因此选择可替换 CPU 规则生成器。Q&A 作者示例未运行，不能宣称跑通或质量被证伪。没有下载模型、拷贝研究代码、从头训练或外传音乐。

实现：上下文/人工高潮选择、和声与调性候选、踏板竞争解释、旋律候选/动机方向、密度避让、角色先于乐器、进入发展高潮退出、独立添轨、原 MIDI 速度/控制事件保护、版本化编辑、后台生成/取消/失败、分轨渲染、响度匹配 A/B、多轨 MIDI 回读。

## 文件

- 新增 `piano_assistant/climax.py`、`climax_midi.py`、`climax_render.py`、`climax_job.py`、`climax_ui.py`、`climax_cli.py`。
- 原 `review_ui.py` 添加新页、轮询及安全关闭；`ui_language.py` 两条文案映射。原工程/续写流程不重写。
- `tests/test_climax.py`、`tests/test_climax_ui.py`、`scripts/verify_climax_v1.py`。
- 使用/算法/限制：`docs/CLIMAX_V1.md`；代码、权重、数据和采样分别审计：`docs/CLIMAX_COMPONENTS.json`；README/MEMORY/HANDOFF 更新。
- 历史 `ensemble.py` 契约/夹具保留，未声称与新 `piano-climax-1` 自动互通。

## 验证轨迹（包括失败）

1. 新专项与旧 MIDI/编辑回归发现过新增 program-change 回读分支错误，已修复并复验。
2. 误执行不带 `tests` 范围的 pytest，收集了 `work/external` 研究仓库，产生139个缺研究依赖的收集错误。没有为此安装研究依赖；修正为明确 `tests` 目录。
3. 首次全项目有效回归：887通过、3失败。新增界面保存子控件引用导致 Tk 关闭环未释放/后续后台测试超时，另缺2条翻译。修复关闭引用释放、终态线程回收和文案映射。
4. `python -m pytest -q tests -k "not dpapi_and_vault" --junitxml=work/climax-v1/all-tests.xml`：924 passed、1 deselected，84.73秒。没有读取真实凭据，DPAPI测试未运行。
5. 最后补入 CC11 0.25秒渐变和撤销恢复范围/情绪后，核心专项20通过；再执行包含旧后台生成/关闭/语言的最终35项回归，见 `work/climax-v1/final-ui-tests.xml`。
6. compileall 与 `git diff --check` 通过；Git只提示既有LF/CRLF换行警告。大量原有未提交改动保留，没有归零、提交或推送。
7. 真实本地素材全链路验证：源287音、添加1轨26音；保留源轨消息、hash，身份/时间回读通过。A/B 44.1kHz立体声、1,124,550帧（25.5秒）、分轨同零点同长度，响度−20.00/−19.99 LUFS、true peak−7.09/−7.00 dBTP，无削波。差异RMS0.01493仅证明非静音差异，不是音乐价值指标。

## 交付与边界

当前试听 `work/climax-v1/unnamed-v1-delivery/audio/{before,after}.wav`，文档 `arrangement.climax.json`、多轨 `arrangement.mid`、检查 `verification.json`。原录音按22–45秒加2.5秒尾音截取；高潮27–40秒是开发选择，不是用户确认。独立演示工程 `work/climax-v1/unnamed-demo.piano`。

音源为已有 FluidSynth2.6.1 / GeneralUserGS2.0.3。原始预览音量过轻，已加入按基础录音校准、用户轨道增益与最终感知响度匹配；CC11 渐变最后细化。较早的 `unnamed-first` / `unnamed-preview` / `unnamed-v1` / `unnamed-v1-final` 均保留为调试历史，不作为当前交付。

实测 i7-12700H / 约15.67 GiB RAM / RTX3060 Laptop约6 GiB；研究torch2.7.1+cu128可用，但本功能CPU即可。没有新增pip包。GeneralUser采样来源有明确不确定性，FFmpeg现有二进制为带GPL/version3配置，商业构建不能仅看wrapper许可证。没有制作新的可分发构建，没有商用法律保证。

未完成：主观听验/过渡贴合、跨作品质量、清洁Windows部署、研究模型作者示例、完整新页英文与商业分发审计。新阶段只接收、让用户试听，再按具体反馈决定整改，不盲目追加模型/多方案，不恢复旧S14。

阶段收尾额度：10080分钟窗口剩余74%，没有独立五小时窗口信息；未兑换可用重置券。按项目小阶段流程尝试创建同项目local试听接手任务，自动审核以尚未获得用户试听验收为由拒绝。没有创建新任务、没有绕过或重试；固定交接文件已保存。当前任务停止开发，等待用户听验或明确批准提前创建。
