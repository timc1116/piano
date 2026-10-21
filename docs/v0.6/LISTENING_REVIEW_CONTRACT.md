# 核对状态与本地钢琴试听（3-C）

2026-10-17播放修复：用户Cs327五处“显示有音但无声”已定位。MCI sequencer在本机合成密集/同时三和弦中产生全静音，展开状态字节无改善；同文件的单音与20ms间隔和弦有声。新增midi_output.py，MIDI试听改用WinMM midiOutShortMsg逐事件发送至相同GS钢琴，保留编码时刻、音高、力度、踏板和尾部静音，不合并/错开事件。停止/完成reset并关闭端口，发送错误向界面报告。原录音仍用MCI waveaudio。MIDI光标为软件单调时钟位置，含设备输出延迟，不是声音精确同步。下文MCI sequencer描述属于历史。

实际回环输出已证明合成和弦恢复三音；五处真实标记在完整/删除五音的诊断副本中呈现对应频率能量差异，原归档hash/标记未改。证据work/v0.6-stage5A/missing-notes/audio-verification.json；用户复听仍待，不能仅依据频谱宣布音乐验收。接口依据：[逐条MIDI输出](https://learn.microsoft.com/en-us/windows/win32/api/mmeapi/nf-mmeapi-midioutshortmsg)、[输出回环采集](https://learn.microsoft.com/windows/win32/coreaudio/loopback-recording)。回环是本地诊断工具，不进入日常运行、不使用麦克风、不上传。

2026-10-15。工程功能与 Windows 接口已验证；用户听辨、准确率、音乐价值及阶段3整体验收未完成。

## 核对声明

`listening_review.py`提供独立记录，CLI `project-review <项目> <计划> --expected-revision <整数>`，桌面按钮调用同一事务入口。计划严格要求：

```json
{
  "version": "1",
  "kind": "listening_review",
  "source": {"piece_id": "实际ID", "version_id": "当前版本", "sha256": "当前完整内容指纹"},
  "decision": "skipped",
  "scope": "whole_piece",
  "reviewer": "实际核对人",
  "recorded_at": "2026-10-15T10:00:00+08:00",
  "comment": "本次操作说明"
}
```

decision只接受pending、skipped、user_confirmed。未保存声明时默认pending/not_verified；跳过仍为not_verified。确认是用户对整个所选版本的声明，不能从一次局部试听自动确认全曲。软件不能验证听辨人的身份或结论，不能代替HUMAN_REFERENCE_PROTOCOL人工参考、准确率测量或产品验收。

每次声明生成review版本，保存父版本和原计划；source绑定完整父piece，revision防过期和ABA。打开项目从父版本独立重放，检查完整结果、历史动作与版本类型/父链；失败回滚。原始四份资产不变，没有任意piece/metadata替换入口。旧initial/correction/protection归档继续读取。

记录另绑定content_sha256：piece/source/engine身份、时长、全部音符（按ID排序）、踏板、tempo、meter。标签、time_grid定位、锁定/范围及版本名不影响该指纹。任何音符编辑或演奏数据变化使状态成为not_verified/needs_review_after_edit；保留旧声明供追溯。恢复历史版本恢复其声明及保护。音符修改的独立校验器禁止改写声明本身。

分析、报告、Agent上下文及project-open显示独立核对状态；compare给出状态变化。自动质量提示不会被user_confirmed隐藏。规则版本0.6-3C.1按单音origin筛选仍来自audio_transcription的音符，不再要求version_id=original。已编辑音符不作为原始声学证据，编辑后覆盖可能不完整；未触发规则不能证明没有错误。annotate、confirm-grid、protect均已回归验证疑点保留。

## 桌面入口

项目根目录：

```powershell
.\.venv\Scripts\python.exe -m piano_assistant review-ui
# 或直接打开已有项目：
.\.venv\Scripts\python.exe -m piano_assistant review-ui work/v0.6-stage3C/real-cs327-3/review.piano
# 启动脚本：
.\scripts\start-review.ps1
```

窗口使用Python标准Tk，不启动服务器。当前打开已有.piano项目；音频导入/转录/项目初始化仍使用既有CLI，尚未形成全图形化首次导入流程。

1. 选择工作版或历史版，设置秒数区间，点击“显示选区音符”，或点击自动疑点定位。
2. 分别播放原手机录音与当前所查看版本的钢琴MIDI。原录音取数据库托管原件，按audio_binding.start_seconds换算，不使用过期source.path。
3. 修改前显式“保存范围”，默认Strict；Adjacent必须填写实际范围，Free仍遵守全部锁。跨界音默认受保护，当前窗口不提供额外跨界授权控件；既有JSON协议可显式授权。
4. 选音符后修改MIDI音高、起音、结束、力度；新增填四值，删除选中音符。每次保存生成版本、重新分析。错误弹窗显示原因；修改不会自动解除锁。
5. 支持此protection层单音锁/解锁及片段锁/清除。旧annotations/constraints层的锁仍需通过对应入口显式处理，窗口会保守拒绝。
6. 历史版本只读；“恢复此历史版本”明确恢复其音符、核对和全部保护。导出到新目录保留piece.json和version.mid。
7. 全曲实际核对后才使用“已核对全曲”；可跳过或重新标待核对。校正与核对声明分别保存。

窗口控制器从同一SQLite事务获取piece/revision，避免读到不匹配快照；操作期间外部任务修改后，旧窗口写入会拒绝，须刷新。播放或切换/修改之前关闭上一播放设备。UI暂时同步执行分析/原音解码，显示真实处理中提示；长录音响应速度和后台取消留后续。

## 钢琴播放设置与限制

使用本机Microsoft GS Wavetable Synth，固定设备ID，所有试听MIDI轨道使用GM program 0（Acoustic Grand Piano）。不调用默认外接MIDI端口，不下载音源、不分发Windows音源。播放实现是Windows MCI，官方接口依据：[MCI set](https://learn.microsoft.com/en-us/windows/win32/multimedia/mci-set)、[打开设备](https://learn.microsoft.com/en-us/windows/win32/multimedia/opening-a-device)。

试听临时副本保留秒级时序/力度/CC64，原项目和原导出MIDI不改；局部持续音在左边界重新起音，携带当前踏板状态，末端截断并保留静音尾部。已在左边界前抬键、仅由踏板保持的余响不重建；无音符轨的控制器不进入试听片段。边界声音不能视为完整演奏的精确截取，须结合全段和原录音核对。子tick边界拒绝，不静默删音。

每份试听MIDI均独立重读核验音符/踏板；轨号仅在临时片段中连续重排。原手机M4A/WAV由既有FFmpeg解码到独立PCM16 WAV，保留原件。MCI原音与MIDI均采用毫秒格式，但MIDI位置随事件更新，有静音起始延迟和设备计时粒度，不能当作精确同步光标；完整循环比较仍属阶段5。

缺少Windows/GS音源时界面报告播放不可用；现版本此情况下原录音播放也不可用，仍可读/编辑项目。设备支持范围限当前Windows实测，不承诺所有设备。API返回播放和位置推进只证明接口工作；本轮没有人工听验/回环采集，不声称声音质量或音频设备实际外放已验收。

原始音频绑定仍是declared_not_acoustically_verified。工程脚本中的增删改是诊断，不是人工纠错工作量；真实归档副本仅保存skipped声明，仍未核对。Provider、三候选、循环比较与反馈采用依后续阶段实现。
