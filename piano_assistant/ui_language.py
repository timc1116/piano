"""Local presentation-only language settings; never translate stored music or user text."""
import json
from pathlib import Path
import re
import tkinter as tk
import weakref

from .windows_data import data_path

# Use data path to compute settings.
SETTINGS = data_path('.cache/review-ui.json')
MELODY_INTENT = '优先修整旋律线及对应伴奏。先识别可辨认的核心动机、特征节奏和乐句落点，结合曲风判断疑似犹豫、衔接生硬、拖沓或仓促、未妥善解决的张力；区分有意留白、rubato、切分与非预期停顿。允许有依据地调整旋律音高、起止、增删音，并协调伴奏的节奏、音区、疏密和和声，保留动机身份及有效表达，难度接近原版。给出具体音符与秒数、判断的不确定性及预期听感；原版合适时保留，不为流畅而机械量化或填满空隙。'
LABELS = {'中文': 'zh', 'English': 'en'}
EN = {
    '先在音符图选择需要确认左右手的音符': 'Select notes in the piano roll to assign a hand.',
    '右手': 'right hand',
    '左手': 'left hand',
    '将所选 %d 音保存为%s？只修改手别标签，不移动音符。': 'Assign %d selected notes to %s? Only the hand labels will change.',
    '已保存所选音符手别：%s；编配需显式刷新来源。': 'Hand assignment saved: %s. Refresh the arrangement source to use it.',
    '所选钢琴音符的左右手（谱面必需）': 'Hand assignment for selected notes (required for notation)',
    '清除手别确认': 'Clear hand assignment',
    '确认为右手': 'Assign right hand',
    '确认为左手': 'Assign left hand',
    '确认钢琴手别': 'Confirm hand assignment',
    '钢琴和声改善 · 乐句与动机保护': 'Piano harmony and phrase protection',
    '逐拍候选 / 人工确认（试验）': 'Beat candidates / manual confirmation (experimental)',
    '请先明确保存或放弃音符草稿，再核对当前保存版拍点':
        'Save or discard the note draft before reviewing beats in the saved version.',
    '载入弦乐乐句计划': 'Load string phrase plan',
    '高潮多乐器编配': 'Climax arrangement',
    '正在取消后台编配；结束后可关闭窗口。': 'Canceling background arrangement; close the window after it finishes.',
    'Muse · 录音核对': 'Muse · Recording Review',
    'Muse · 开始': 'Muse · Start',
    '开始使用 Muse': 'Get started with Muse',
    '打开项目，或从本地录音开始创作。':
        'Open a project, or start creating from a local recording.',
    '本地创作空间': 'LOCAL STUDIO',
    '当前项目': 'Current project',
    '本地素材 · 拖放或选择文件': 'Local audio · Drop or browse',
    '项目版本': 'Project versions',
    '工作区': 'WORKSPACE',
    '编辑与核对': 'EDIT & REVIEW',
    '创作与分析': 'CREATE & ANALYZE',
    '高潮编配': 'Climax arrangement',
    '候选修改': 'Candidate changes',
    '钢琴卷帘': 'Piano roll',
    '回听建议': 'Review suggestions',
    '录音核对与校正': 'Recording Review & Correction',
    '本地素材导入 · 拖放文件': 'Local sample import · Drop a file',
    '拖入一个 M4A、MP3、WAV、MID 或 MIDI；仅在本机登记，不转录、不上传。':
        'Drop one M4A, MP3, WAV, MID or MIDI file. Local registration only; no transcription or upload.',
    '选择文件…': 'Browse…',
    '松开鼠标以在本机登记此文件；不会转录或上传。':
        'Release to register this file locally. It will not be transcribed or uploaded.',
    '系统文件拖放不可用；可使用“选择文件…”。仍只在本机登记，不转录、不上传：':
        'System file drop is unavailable; use “Browse…”. Registration remains local, with no transcription or upload: ',
    '选择要在本机登记的素材': 'Choose a sample to register locally',
    '钢琴素材（M4A、MP3、WAV、MID、MIDI）': 'Piano samples (M4A, MP3, WAV, MID, MIDI)',
    '所有文件': 'All files',
    '每次只拖入一个文件': 'Drop one file at a time.',
    '正在本机计算哈希并登记；不会转录或上传…':
        'Hashing and registering locally; no transcription or upload…',
    '本地登记失败：': 'Local registration failed: ',
    '已识别重复文件，复用现有本地样本：': 'Duplicate detected; reusing local sample: ',
    '已在本机登记 ': 'Registered locally: ',
    '已识别重复文件，复用现有本地样本：%s · 未转录、未上传':
        'Duplicate detected; reusing local sample: %s · not transcribed or uploaded',
    '已在本机登记 %s：%s · 未转录、未上传':
        'Registered %s locally: %s · not transcribed or uploaded',
    '查看版本': 'Version', '刷新工作版本': 'Refresh', '恢复此历史版本': 'Restore version',
    '导出此版本': 'Export version', '导出 MusicXML': 'Export MusicXML',
    '导出 MusicXML（不会补猜未知拍号、手别或声部）':
        'Export MusicXML (unknown meter, hands, or voices will not be guessed)',
    'MusicXML 乐谱': 'MusicXML score',
    '已导出并往返核验 MusicXML：': 'Exported and roundtrip-verified MusicXML: ',
    '试听选区（秒）': 'Listen to selection (seconds)',
    '从': 'From', '到': 'To', '显示选区音符': 'Show notes', '全段': 'Full piece',
    '听原手机录音': 'Original audio', '听钢琴 MIDI': 'Piano MIDI', '停止': 'Stop',
    '循环当前片段': 'Loop selection', 'A：听候选基准': 'A: Baseline', 'B：听所选候选': 'B: Candidate',
    '先查看一个候选；A/B 均从同一选区起点播放。': 'Select a candidate first. A/B share the same selection start.',
    '原录音独立音色；MIDI 固定同一钢琴音源。局部左边界持续音会重新起音，边界余响不等于完整演奏。':
        'Original audio keeps its own sound; MIDI uses one piano. Held notes restart at the selection boundary; boundary decay differs from full playback.',
    '候选修改说明': 'Candidate changes', '音符图 · 橙色选中 / 灰色锁定': 'Piano roll · Orange: selected / Gray: locked',
    '试听结论': 'Listening verdict', '喜欢并保留': 'Keep', '需要改进': 'Needs changes',
    '不采用': 'Reject', '保存具体试听反馈': 'Save feedback',
    '用反馈准备下一批': 'Prepare next batch', '采用整个候选': 'Adopt whole candidate',
    '选择要完整接受的依赖组；未选组将明确拒绝：':
        'Select complete dependency groups to accept; unselected groups will be rejected:',
    '原子提交分组决定': 'Commit group decisions atomically',
    '接受完整组：': 'Accept complete groups: ', '拒绝完整组：': 'Reject complete groups: ',
    '无': 'None', '已提交分组决定：': 'Saved group decisions:',
    '将重新校验候选父版、当前修订、全部依赖组、范围、锁、路由和 MIDI。决定提交后不可从同一候选再补选；继续？':
        'The candidate parent, current revision, all dependency groups, range, locks, routing, and MIDI will be revalidated. This candidate cannot be supplemented after the decision is committed. Continue?',
    '已原子采用所选完整依赖组；拒绝组、候选、父版、反馈和历史均保留。':
        'Accepted the selected complete dependency groups atomically; rejected groups, candidate, parent, feedback, and history remain preserved.',
    '已明确拒绝候选的全部依赖组；工作版本未改变，决定和历史已保留。':
        'Rejected every candidate dependency group; the working version is unchanged and the decision and history are preserved.',
    '此候选的分组决定已经提交，不能补选或改选':
        'This candidate already has a final group decision; groups cannot be added or changed.',
    '选择一个候选试听后，可保存具体反馈或采用整个候选。':
        'Select and listen to a candidate, then save concrete feedback or adopt the whole candidate.',
    '尚未保存此候选的试听反馈。反馈会绑定候选、基准和当前选区。':
        'No listening feedback has been saved for this candidate. Feedback is bound to the candidate, baseline, and current selection.',
    '已保存 %d 条反馈；最近一条绑定当前候选和生成基准。':
        '%d feedback records saved; the latest is bound to this candidate and its generation baseline.',
    '已保存试听反馈：': 'Saved listening feedback:',
    '音符明细': 'Note details', '音符 ID': 'Note ID', '音名': 'Note', '起音 秒': 'Start (s)',
    '结束 秒': 'End (s)', '力度': 'Velocity', '锁定': 'Locked', '锁': 'Locked',
    '建议回听的位置（不会自动改音）': 'Review suggestions (no auto-edits)',
    '标记问题 · 仅记录疑点，不代表修正或核对完成': 'Flag an issue · A note for review, not a correction or completed review',
    '点击音符或拖框选片段，再描述问题。': 'Click a note or drag a region, then describe the issue.',
    '保存问题标记': 'Save issue', '标记已解决': 'Mark resolved',
    '重新打开标记': 'Reopen issue', '删除问题标记': 'Delete issue',
    '精细校正': 'Note correction', '编辑权限与锁': 'Edit range & locks',
    '全曲核对声明': 'Whole-piece review', 'AI 生成': 'AI generation',
    '代理（直连留空）': 'Proxy (optional)', '生成三个候选': 'Generate 3 candidates', '取消生成': 'Cancel',
    '使用已登录 ChatGPT 套餐 / gpt-6.1-sol；发送音符、分析和要求，原录音不上传。':
        'Uses signed-in ChatGPT plan / gpt-6.1-sol. Sends notes, analysis and intent; no original audio.',
    '从当前工作版本生成；请先保存范围和锁。': 'Generate from the working version. Save the range and locks first.',
    '音符校正 · 保存后自动重新分析': 'Note correction · Reanalyzes after saving',
    'MIDI 音高': 'MIDI pitch', '起音': 'Start', '结束': 'End', '保存修改': 'Save edit',
    '新增音符': 'Add note', '删除所选': 'Delete note', '操作说明': 'Reason',
    '加入修改草稿': 'Stage edit', '加入新增草稿': 'Stage new note',
    '加入删除草稿': 'Stage deletion',
    '编辑范围与锁定 · 显式保存后生效': 'Edit range & locks · Apply when saved',
    'Adjacent 实际允许范围': 'Adjacent range', '保存范围': 'Save range', '锁定音符': 'Lock note',
    '解除此层音符锁': 'Unlock note', '锁定选区': 'Lock region', '清除此层片段锁': 'Clear region locks',
    '人工核对声明（覆盖整个当前版本；局部试听不代表全曲核对）':
        'Human review (whole current version; listening to a selection is not a full review)',
    '核对人': 'Reviewer', '已核对全曲': 'Confirm full review',
    '暂时跳过，保持未核对': 'Skip for now', '重新标为待核对': 'Mark pending',
    '已打开项目；请选择片段，先听原录音，再对照钢琴 MIDI。': 'Project opened. Select a passage, listen to the original, then compare piano MIDI.',
    '处理中…': 'Working…', '操作未完成': 'Action failed', '操作未完成：': 'Action failed: ',
    '请选择作品时长内的有效秒数范围': 'Choose a valid time range within the piece.',
    ' · 待试听，尚未采用': ' · Pending listening; not adopted', '基准：': 'Baseline: ',
    '以下修改组不可拆分；音乐效果仍需试听。': 'Each group is indivisible. Musical results still require listening.',
    '（超出原选区，位于允许范围）': ' (outside selection, within allowed range)',
    '在上方版本列表选择 candidate- 开头的候选，可查看实际变化与理由，并试听或导出。候选不会自动成为工作版本。':
        'Select a candidate- version above to see changes and reasons, listen or export. Candidates do not automatically replace the working version.',
    '用户已声明全曲核对': 'Full review confirmed', '未核对': 'Not reviewed',
    '待试听候选（未采用）': 'Candidate (not adopted)', '当前工作版': 'Working version', '历史只读版': 'Read-only history',
    '%s | %s | %s | %d 个音符 | %.3f 秒': '%s | %s | %s | %d notes | %.3f s',
    '待重新定位': 'Relocate', '疑点': 'Issue', '待处理': 'Open', '已解决': 'Resolved',
    '旧标记位置已失效；请选择新位置重新记录': 'Old locations are stale; select a new location to record an issue.',
    '已保存 %d 个问题标记': '%d saved issues',
    '已保存：%s；选区 %s；允许 %s；单音锁 %d；片段锁 %d。': 'Saved: %s; selection %s; allowed %s; note locks %d; region locks %d.',
    '尚未保存局部范围：请先选择范围并点击“保存范围”，默认 Strict。已有其他层约束始终生效。':
        'No saved range. Select a range and click Save range (default: Strict). Other constraints remain active.',
    '已载入并重新分析；核对流程：': 'Loaded and reanalyzed; review workflow: ',
    '已显示 %.3f–%.3f 秒内音符（含跨界音）。': 'Showing notes within %.3f–%.3f s (including crossing notes).',
    '请先选择一个音符': 'Select a note first.',
    '当前框选多个音符；请点击一个音符再进行单音操作': 'Multiple notes selected. Click one note for single-note actions.',
    '%.3f–%.3f 秒 · %d 个音符 · 当前查看版本（选中不改变编辑权限）': '%.3f–%.3f s · %d notes · Viewed version (selection does not change permissions)',
    '请点击音符或拖框选片段': 'Click a note or drag a region.',
    '请先在音符图上点选或框选问题位置': 'Select the issue location on the piano roll first.',
    '请描述这个位置的问题，例如“这里似乎漏了一个低音”': 'Describe the issue, e.g. “A bass note seems missing here.”',
    '已保存问题位置和描述；音符、编辑权限与全曲核对状态不变。': 'Issue saved. Notes, permissions and whole-piece review status are unchanged.',
    '请先从下拉框选择一个问题标记': 'Select an issue from the list first.',
    '所选问题标记已不在当前版本；请重新选择':
        'The selected issue is no longer in the current version; select it again.',
    '此标记的音符位置已失效；请切换历史版本查看，或在当前版本重新定位':
        'This issue location is stale. View its historical version or relocate it in the current version.',
    '更新问题标记状态': 'update issue status',
    '该标记已是所选状态，没有创建空版本。':
        'The issue already has that status; no empty version was created.',
    '问题标记已设为“%s”；音符、编辑权限与全曲核对状态不变。':
        'Issue marked “%s”. Notes, permissions, and whole-piece review state are unchanged.',
    '删除这条问题标记？新版本不再显示它，旧历史版本仍保留。':
        'Delete this issue? It will disappear from the new version but remain in historical versions.',
    '问题标记已从新工作版本删除；旧历史版本仍保留。':
        'The issue was deleted from the new working version; historical versions retain it.',
    '此标记属于音符变化前的版本，请切换历史版本查看；当前需重新定位：': 'This mark belongs to an earlier version. View it in history or relocate it: ',
    '已停止播放': 'Playback stopped', '正在播放所查看版本的统一钢琴 MIDI': 'Playing piano MIDI for the viewed version',
    '正在解码托管的原手机录音…': 'Decoding the saved original recording…',
    '正在播放原手机录音；位置按已登记的片段映射换算': 'Playing original recording using the saved excerpt mapping',
    '请先选择秒数范围并点击“保存范围”，再校正音符': 'Select a time range and click Save range before correcting notes.',
    '保存音符校正': 'Save correction', '将保存一个新校正版本并重新分析，确认继续？': 'Save a new corrected version and reanalyze?',
    '清除片段锁': 'Clear region locks', '清除本保护层的全部片段锁？其他层的锁仍然生效。': 'Clear all region locks in this layer? Other locks remain active.',
    '是否已对照原录音核对整个当前版本，确认它足以代表实际演奏？这不会清除自动疑点，也不是准确率验收。':
        'Have you reviewed the entire version against the original recording and confirmed it represents the performance? This does not clear flags or certify accuracy.',
    '此版本是待试听候选，不能通过恢复历史来采用。采用流程将在下一阶段提供。': 'This is a candidate awaiting review. History restore cannot adopt it; use the dedicated adoption action.',
    '请先从版本列表查看一个待试听候选': 'Select a candidate awaiting listening first.',
    '将重新校验候选父版、当前修订、完整依赖组、范围、锁和 MIDI，并原子保存为新的采用版本。继续？':
        'Revalidate the parent, current revision, complete dependency groups, range, locks, and MIDI, then atomically save a new adoption version?',
    '整个候选已原子采用为新的工作版本；候选档案和旧工作版均保留。':
        'The whole candidate was atomically adopted as a new working version; the candidate archive and prior working version remain.',
    '请写下具体听感，例如位置、问题和希望怎样变化':
        'Describe the listening result, including location, problem, and desired change.',
    '试听反馈已保存并绑定候选、父版和选区；工作版本未改变。':
        'Feedback was saved with the candidate, parent, and selection; the working version did not change.',
    '请先保存一条具体试听反馈': 'Save concrete listening feedback first.',
    '已把反馈整理为可编辑的新创作要求；尚未联网或调用模型。请核对后再明确点击生成。':
        'Feedback is now an editable creative intent. No network or model call occurred; review it before explicitly generating.',
    '反馈再生成需要新的外传确认': 'Feedback regeneration requires new upload consent',
    '这会发起一次新的模型请求，发送当前工作版的派生音符、分析、范围、锁、创作要求和你保存的文字反馈；不会发送原录音。旧调用许可不会复用。确认本次发送？':
        'This starts a new model request and sends derived notes, analysis, range, locks, creative intent, and your saved text feedback from the current working version. It does not send the original recording. Prior call permission is not reused. Send this time?',
    '恢复历史版本': 'Restore history', '恢复此版本的音符、核对记录和全部保护设置？历史分支仍保留。': 'Restore notes, reviews and all protection settings from this version? History branches will remain.',
    '输入一个尚不存在的导出文件夹名': 'Enter a new export folder name',
    '已导出 piece.json 和 version.mid：': 'Exported piece.json and version.mid: ',
    '原手机录音 · 原始音色': 'Original recording · Original sound',
    '%s · %s · 播放位置 %.2f 秒（软件/设备计时，非声音同步测量）': '%s · %s · Position %.2f s (software/device timing, not measured audio sync)',
    '播放不可用：': 'Playback unavailable: ', '播放状态错误：': 'Playback status error: ',
    '正在取消并等待安全结束，随后关闭窗口。网络等待可能需60秒。': 'Canceling safely before closing. Network waits may take 60 seconds.',
    '请先从版本列表查看一个候选': 'Select a candidate version first.',
    'A：候选生成时的基准': 'A: Generation baseline', 'B：所选候选（未采用）': 'B: Selected candidate (not adopted)',
    '，从同一选区起点播放': ', playing from the same selection start',
    '正在生成；请等待结束或取消后再修改项目': 'Generation in progress. Wait or cancel before editing the project.',
    '请先保存编辑范围和锁，再生成候选': 'Save the edit range and locks before generating.', '请填写创作要求': 'Enter your creative intent.',
    '正在读取基准与准备请求…': 'Reading baseline and preparing request…',
    '已请求取消；等待网络读取或校验结束，未提交结果不会写入项目。': 'Cancellation requested. Waiting for network or validation; uncommitted results will not be saved.',
    '生成结果已保存；请从版本列表选择候选试听。工作版未被替换。': 'Results saved. Select a candidate to listen. The working version is unchanged.',
    '生成已保存，但刷新失败：': 'Generation saved, but refresh failed: ',
    '已取消': 'Canceled', '生成失败': 'Generation failed',
    '打开本地钢琴项目': 'Open local piano project', '钢琴项目': 'Piano project',
    '放大': 'Zoom in', '缩小': 'Zoom out', '全曲视野': 'Fit piece',
    '点击音符；拖框选片段（空白处也可标记漏音）': 'Click notes; drag a region (blank areas can mark missing notes)',
    '拖动音符改音高/位置；拖动力度条改力度；右键精确编辑':
        'Drag notes for pitch/time; drag velocity bars for dynamics; right-click for exact values',
    '精确编辑音符': 'Edit note precisely', '音符 ID：': 'Note ID: ',
    '起音 秒': 'Start (s)', '结束 秒': 'End (s)', '力度拖动': 'Velocity slider',
    '保存为新版本': 'Save as new version',
    '保存全部修改': 'Save all edits', '放弃修改': 'Discard edits',
    '没有未保存的音符修改。': 'No unsaved note edits.',
    '有 %d 个音符的净修改尚未保存；试听使用草稿，分析与版本仍是保存前状态。':
        '%d notes have unsaved net edits. Playback uses the draft; analysis and version identity remain based on the saved version.',
    '没有净变化，不会创建空校正版本。': 'There is no net change, so no empty correction version will be created.',
    '将 %d 个音符的净修改合并为一个校正版本，确认继续？':
        'Combine the net edits to %d notes into one correction version?',
    '全部修改已原子保存为一个校正版本；分析、保护和 MIDI 已重新校验。':
        'All edits were atomically saved as one correction version; analysis, protection and MIDI were revalidated.',
    '放弃全部未保存的音符修改并恢复保存版本？':
        'Discard every unsaved note edit and restore the saved version?',
    '未保存的修改': 'Unsaved edits',
    '执行“%s”前要保存全部修改吗？选择“否”将放弃草稿。':
        'Save all edits before “%s”? Choosing No discards the draft.',
    '修改已加入内存草稿；完成全部调整后点击“保存全部修改”。':
        'The edit is in the in-memory draft. Click “Save all edits” after finishing every adjustment.',
    '已放弃未保存修改并恢复保存版本。': 'Unsaved edits were discarded and the saved version was restored.',
    '正在播放内存修改草稿的统一钢琴 MIDI': 'Playing piano MIDI from the in-memory edit draft',
    '操作说明不能为空': 'The edit reason cannot be empty.',
    '未保存的修改仍保留：': 'Unsaved edits are still retained: ',
    '桌面批量校正': 'Desktop batch correction',
    '切换版本': 'switch versions', '导出版本': 'export the version',
    '修改编辑范围与锁': 'change the edit range or locks',
    '修改全曲核对声明': 'change the whole-piece review declaration',
    '候选 A/B 对比': 'compare candidate A/B', '关闭窗口': 'close the window',
    '启动 AI 生成': 'start AI generation',
    '音高须为 0–127，力度须为 1–127。': 'Pitch must be 0–127 and velocity 1–127.',
    '起音须不小于 0，结束时间须晚于起音。': 'Start must be at least 0 and end must be later than start.',
    '请先选择秒数范围并点击“保存范围”，再直接编辑音符':
        'Select a time range and save it before editing notes directly.',
    '将通过校正版本保存：': 'Save in a new correction version: ',
    '保存卷帘修改': 'Save piano-roll edit',
    '卷帘修改已保存为新的校正版本；分析、保护和 MIDI 已重新校验。':
        'Piano-roll edit saved as a new correction version; analysis, protection and MIDI were revalidated.',
    '卷帘修改未保存：': 'Piano-roll edit was not saved: ',
    '无法打开音符编辑：': 'Could not open note editor: ',
    '钢琴卷帘拖动音高/位置': 'Piano-roll pitch/time drag',
    '钢琴卷帘拖动力度': 'Piano-roll velocity drag',
    '钢琴卷帘右键精确编辑': 'Piano-roll exact edit',
    '正在请求三个候选；当前工作版本保持不变。': 'Requesting three candidates; the working version remains unchanged.',
    '正在独立校验音符、范围、锁定、依赖组和 MIDI。': 'Validating notes, ranges, locks, dependency groups and MIDI.',
    '候选已保存；表达对照报告未生成，不能据此判断音乐质量。': 'Candidates saved; expression report unavailable. Musical quality is not verified.',
    '较低模型激活；先核对录音，不据此判断弹错或自动删除。': 'Low model activation; check the recording before judging or deleting.',
    '未识别到音符；不能据此断言录音没有音乐。': 'No notes detected; this does not establish that the recording contains no music.',
    '1 秒半开窗口内超过 25 个起音，建议核对多音或切片；快速装饰音或密集和弦也可能合理，这不是可演奏性判断。': 'Over 25 attacks in a one-second window. Check for extra notes or slicing; fast ornaments and dense chords may be valid. This is not a playability verdict.',
    '同轨同音高相差不超过 30 ms，且重叠至少占较短音的 80%；可能重复检出，也可能是刻意重奏，需回听确认。': 'Same-track, same-pitch attacks within 30 ms overlap at least 80% of the shorter note. Possible duplicate or intentional repetition; listen to confirm.',
    '长音持续超过 2 秒并跨越至少 3 个后续起音，可能含残响尾音或粘连，也可能是刻意长音或踏板。仅凭音符无法区分，请核对录音，不会自动截短。': 'A note lasts over 2 seconds across at least 3 later attacks. It may contain decay or merged notes, or be intentional sustain. Check the recording; no automatic shortening.',
}
DEFAULT_INTENT = '保留可辨认的旋律动机、演奏感和有效原意，判断伴奏是否支持旋律及乐句发展。可保留和声而调整织体、节奏、音区或留白，也可适度改善和声；难度接近原版，不为变化而变化，原版合适时请明确建议保留。'
EN[DEFAULT_INTENT] = 'Preserve recognizable motifs, performed timing and effective ideas. Assess how accompaniment supports melody and phrasing. Develop texture, rhythm, register or space while retaining harmony, or refine harmony where useful. Keep difficulty close to the original; recommend keeping effective passages.'
# Merge these entries into en.
EN.update({'听辨核对修正': 'Listening-based correction', '本机用户': 'Local user'})
# Merge these entries into en.
EN.update({
    '旋律流畅性与伴奏': 'Melody flow & accompaniment',
    '应用旋律修整要求': 'Use melody refinement intent',
    '将替换当前创作要求为旋律与伴奏修整要求，继续？':
        'Replace the current creative intent with melody and accompaniment refinement?',
    MELODY_INTENT: 'Prioritize melody flow and its accompaniment. Identify recognizable core motifs, characteristic rhythm and phrase arrivals. Within the style, assess possible hesitation, awkward connections, dragging or rushed motion and unresolved tension. Distinguish intentional breath, rubato and syncopation from unintended pauses. Where justified, adjust melodic pitch, timing, duration or note inventory together with accompaniment rhythm, register, density and harmony. Preserve motivic identity and effective expression at similar difficulty. Cite note IDs and seconds, uncertainty and the expected audible effect. Keep effective original passages; avoid mechanical quantization or filling every gap.'
})

# Merge these entries into en.
EN.update({
    '角色': 'Role', '确认声部角色': 'Confirm voice roles',
    '所选音符的角色 · 由你听辨确认，不自动猜最高音':
        'Selected-note roles · confirmed by your listening, never guessed from the highest note',
    '确认为旋律': 'Confirm as melody', '确认为低音': 'Confirm as bass',
    '确认为内声部': 'Confirm as inner voice', '清除角色确认': 'Clear role confirmation',
    '旋律': 'Melody', '低音': 'Bass', '内声部': 'Inner voice', '未确认': 'Unknown',
    '（待复核）': ' (review needed)',
    '先在音符图点选单音或拖框选择一组音符。确认只保存角色标签，不改音高、时值、力度、范围或锁；之后若改动这些音符，角色会降为待复核。':
        'Click one note or drag-select a group in the piano roll. Confirmation saves role labels only; it does not change pitch, timing, velocity, scope, or locks. Later note edits mark the role for review.',
    '请先在音符图点选或拖框选择要确认角色的音符':
        'Select the notes whose roles you want to confirm in the piano roll',
    '将所选 %d 个音符的角色保存为“%s”？这不会修改音符本身。':
        'Save the selected %d notes as “%s”? This does not modify the notes.',
    '已保存 %d 个音符的角色为“%s”；音符、编辑范围和锁均未改变。':
        'Saved %d notes as “%s”; notes, editing scope, and locks are unchanged.'
})
# Merge these entries into en.
EN.update({
    '语言已切换，但无法保存偏好；下次启动可能恢复默认语言。': 'Language changed, but the preference could not be saved for next time.',
    '%s，从同一选区起点播放': '%s, playing from the same selection start',
    '已取消：%s': 'Canceled: %s',
    '生成失败：%s': 'Generation failed: %s',
})
# Merge these entries into en.
EN.update({
    '节拍与拍号': 'Beat & meter', '识别节拍与拍号': 'Detect beat & meter',
    '尚未识别。候选只作听辨参考，不会自动修改音符或确认拍号。':
        'Not analyzed yet. Candidates are listening aids only; they do not edit notes or confirm meter.',
    '起拍 秒': 'Grid start (s)', '每小节拍数': 'Beats per bar', '拍号分母': 'Meter denominator',
    '弱起 四分音符': 'Pickup (quarter notes)', '试听强弱拍': 'Preview accented beats',
    '保存我确认的网格': 'Save my confirmed grid',
    '请先点击“识别节拍与拍号”，再试听强弱拍': 'Detect beat and meter before previewing accented beats.',
    '确认保存 %d/%d、%.3f BPM、起拍 %.3f 秒？只保存节拍解释，不会移动、增删或量化任何音符。':
        'Save %d/%d at %.3f BPM with grid start %.3f s? This saves only the beat interpretation; it does not move, add, delete, or quantize notes.',
    '正在识别节拍与拍号；请等待本机分析结束': 'Beat and meter analysis is running locally; please wait.',
    '识别节拍与拍号': 'detect beat and meter', '保存节拍与拍号': 'save beat and meter',
    '正在本机分析起音、速度、强拍位置与拍号候选；不会上传，也不会修改项目…':
        'Analyzing attacks, tempo, downbeat position, and meter locally; nothing is uploaded or edited…',
    '当前版本已确认：%s/%s，%.3f BPM，起拍 %.3f 秒。可重新识别并试听后另存新版本。':
        'Current version confirms %s/%s at %.3f BPM with grid start %.3f s. You may analyze and preview again, then save a new version.',
    '%s脉冲 · %d/%d · %.2f BPM · 第一拍相位%d · 证据差%.2f%s':
        '%s pulse · %d/%d · %.2f BPM · downbeat phase %d · contrast %.2f%s',
    ' · 并列优先': ' · tied preference',
    '已列出 %d 个替代解释。请用“试听强弱拍”判断哪一个符合三拍子的呼吸；3/4 与 3/8 可能仅凭录音无法区分。':
        '%d alternatives are listed. Preview accents to find the triple-meter phrasing; audio alone may not distinguish 3/4 from 3/8.',
    '证据不足': 'insufficient evidence',
    '这次保守拒判：%s。你仍可手动填写三拍子参数并保存，但建议先确定 BPM 和第一拍。':
        'Conservative analysis declined: %s. You may enter triple-meter values manually, but confirm BPM and the downbeat first.',
    '播放不可用': 'Playback unavailable',
    '正在试听原片段叠加的强弱拍；高音是每小节第一拍，低音是其余拍。':
        'Playing the source excerpt with accents: the higher click marks each bar downbeat; lower clicks mark the other beats.',
    '节拍网格已保存为新版本；音符、踏板和声部标记均未改变。':
        'The beat grid was saved as a new version; notes, pedals, and voice labels are unchanged.',
    '本机识别完成；候选尚未确认，也没有修改任何音符。':
        'Local analysis is complete; candidates remain unconfirmed and no notes were changed.',
    '识别未完成：': 'Analysis did not complete: ',
    '正在等待本机识别安全结束，随后关闭窗口。':
        'Waiting for local analysis to finish safely, then the window will close.',
    '固定速度网格不适合这段演奏；已改用跟随 rubato 的拍点。':
        'A fixed-tempo grid does not fit this performance; the candidates now follow its rubato. ',
    '自动修整 hesitation': 'Auto-repair hesitation', '听修整前': 'Before repair',
    '听修整后': 'After repair',
    '只修正孤立的晚到后赶拍；提前推动、呼吸和整体rubato不动。':
        'Repairs only isolated late/catch-up timing; early pushes, breaths, and broad rubato are preserved.',
    '按统一6/8校正确认旋律起音；普通音落八分节点，短促快速音可落十六分节点。':
        'Align confirmed melody attacks to one 6/8 grid; ordinary notes use eighth nodes and short fast notes may use sixteenth nodes.',
    '按统一6/8校正完整和弦与起音组，并保持相邻衔接。':
        'Align complete chords and onset groups to one 6/8 grid while preserving their connections.',
    '检测到 %d 个需要统一的和弦/起音组，涉及 %d 个音符。将全曲时序与衔接修整加入草稿供试听？':
        'Found %d chord/onset groups requiring alignment, affecting %d notes. Stage whole-piece timing and connection repair for listening?',
    '完整起音组已经落在统一6/8节点，或候选因锁/安全检查被排除；没有修改草稿。':
        'Complete onset groups are already on uniform 6/8 nodes, or candidates were excluded by locks/safety checks; no draft changes.',
    '已把 %d 个完整和弦/起音组修整加入未保存草稿：%s。请先用“听修整前/后”比较；不满意可放弃修改。':
        'Staged %d complete chord/onset-group repairs: %s. Compare Before/After first; discard the draft if it is not better.',
    '检测到 %d 组没有落在统一6/8节点的起音，涉及 %d 个音符。将全曲时序修整加入草稿供试听？':
        'Found %d onset groups outside the uniform 6/8 nodes, affecting %d notes. Stage whole-piece timing repair for listening?',
    '确认旋律已经落在统一6/8节点，或候选因锁/安全检查被排除；没有修改草稿。':
        'Confirmed melody is already on uniform 6/8 nodes, or candidates were excluded by locks/safety checks; no draft changes.',
    '当前没有 hesitation 修整草稿': 'There is no staged hesitation repair.',
    '请先保存编辑范围，再自动修整 hesitation': 'Save the editing range before auto-repairing hesitation.',
    '正在播放 hesitation 修整后草稿': 'Playing the staged hesitation repair',
    '正在播放修整前保存版本': 'Playing the saved version before repair',
    '已把 %d 组统一6/8节点修整加入未保存草稿：%s。请先用“听修整前/后”比较；不满意可放弃修改。':
        'Staged %d uniform 6/8 onset-group repairs: %s. Compare Before/After first; discard the draft if it is not better.',
    '；另%d处': '; %d more',
})
# Merge these entries into en.
EN.update({
    '钢琴创作助手 · 开始': 'Piano Assistant · Start',
    '钢琴创作助手': 'Piano Assistant',
    '打开已有项目，或从本地录音创建新项目。整个流程无需 PowerShell。':
        'Open an existing project or create one from a local recording. No PowerShell is needed.',
    '打开项目…': 'Open project…',
    '导入新素材 · 拖放或选择文件': 'Import new material · Drop or choose a file',
    '拖入一个 M4A、MP3 或 WAV；素材只在本机登记，不上传。':
        'Drop one M4A, MP3 or WAV file. It is registered locally and never uploaded.',
    '选择录音…': 'Choose recording…',
    '转录与项目': 'Transcription & project',
    '转录方式': 'Transcription method',
    '项目文件': 'Project file',
    '选择保存位置…': 'Choose save location…',
    '开始转录并创建项目': 'Transcribe & create project',
    '取消': 'Cancel',
    '请选择或拖入一段本地钢琴录音。': 'Choose or drop a local piano recording.',
    '源文件保持只读；失败或取消不会留下可打开的半成品项目。':
        'The source stays read-only. Failure or cancellation leaves no openable partial project.',
    '系统文件拖放不可用；请使用“选择录音…”。素材仍只在本机登记：':
        'System file drop is unavailable; use “Choose recording…”. The file remains local: ',
    '正在导入；请等待结束或先取消': 'An import is running. Wait or cancel it first.',
    '已在本机登记；MID/MIDI 桌面建档尚未开放，不会假装进行转录。':
        'Registered locally. Desktop project creation for MID/MIDI is not available; no transcription is claimed.',
    '已在本机登记 %s · 未上传': 'Registered locally: %s · not uploaded',
    '已识别重复文件，复用现有本地样本：%s · 未上传':
        'Duplicate recognized; reusing the existing local sample: %s · not uploaded',
    '请选择 M4A、MP3 或 WAV 录音来创建项目。':
        'Choose an M4A, MP3 or WAV recording to create a project.',
    ' · 未上传': ' · not uploaded',
    '请选择转录方式和保存位置，然后开始。':
        'Choose a transcription method and save location, then start.',
    '本机没有可用的转录后端。': 'No transcription backend is available locally.',
    '选择新项目保存位置': 'Choose where to save the new project',
    '导入任务已经在运行': 'An import job is already running.',
    '请先选择一段本地录音': 'Choose a local recording first.',
    '请选择项目保存位置': 'Choose a project save location.',
    '正在后台准备本地转录；界面仍可响应。':
        'Preparing local transcription in the background. The window remains responsive.',
    '已请求取消；正在安全停止后台任务并清理临时文件。':
        'Cancellation requested. Stopping the background job and cleaning temporary files.',
    '项目已创建，正在打开…': 'Project created. Opening…',
    '导入失败：': 'Import failed: ',
    '已取消：': 'Canceled: ',
    '可用': 'Available', '不可用': 'Unavailable',
    '主环境已就绪': 'Ready in the main environment',
    '缺少本地组件：': 'Missing local components: ',
    '独立 CPU 环境已就绪': 'Isolated CPU environment ready',
    '尚未安装 Transkun 独立环境': 'The isolated Transkun environment is not installed',
    '；': '; ',
    '：': ': ',
})
# Merge these entries into en.
EN.update({
    'ChatGPT 账号': 'ChatGPT account', '分析与报告': 'Analysis & report',
    '刷新账号状态': 'Refresh account status', '登录 ChatGPT': 'Sign in with ChatGPT',
    '重新授权': 'Reauthorize', '检查可用模型': 'Check available models',
    '退出账号': 'Sign out', '取消账号操作': 'Cancel account action',
    '可读摘要': 'Readable summary', '原始报告': 'Raw report',
    '只支持 ChatGPT 套餐登录；凭据由 Windows DPAPI 加密，不提供 API key 路径。':
        'ChatGPT plan sign-in only. Windows DPAPI encrypts credentials; there is no API-key path.',
    '账号操作不读取项目音符，也不会清除未保存草稿；模型检查只读取目录，不发送作品或测试提示。':
        'Account actions do not read project notes or clear unsaved drafts. Model checks only read the catalog; they send no piece or test prompt.',
    '尚未检查 ChatGPT 套餐账号；不会自动联网、刷新令牌或调用模型。':
        'ChatGPT plan account not checked. The app will not automatically connect, refresh tokens, or call a model.',
    '模型可用性尚未检查。': 'Model availability has not been checked.',
    '退出当前 ChatGPT 套餐账号？本机令牌会清除；若远程撤销失败，界面会如实提示。':
        'Sign out of the current ChatGPT plan account? Local tokens will be cleared; any remote revocation failure will be shown.',
    '账号操作正在进行；请等待或取消': 'An account action is running; wait or cancel it.',
    '正在生成；请等待结束或取消后再管理账号':
        'Generation is running; wait or cancel it before managing the account.',
    '已请求取消；正在等待当前安全步骤结束。':
        'Cancellation requested; waiting for the current safe step to finish.',
    '账号操作正在进行；请等待或取消后再修改项目':
        'An account action is running; wait or cancel it before editing the project.',
    '正在取消账号操作并等待安全结束，随后关闭窗口。':
        'Canceling the account action safely, then closing the window.',
    '正在后台读取本机加密账号状态…': 'Reading the encrypted local account state in the background…',
    '已打开系统浏览器，正在等待 ChatGPT 授权；可取消。':
        'The system browser is open and waiting for ChatGPT authorization; you may cancel.',
    '已打开系统浏览器，正在重新授权当前账号；可取消。':
        'The system browser is open and reauthorizing the current account; you may cancel.',
    '正在后台读取此 ChatGPT 套餐可用模型目录；不会调用模型。':
        'Reading this ChatGPT plan model catalog in the background; no model will be called.',
    '正在退出账号并尝试远程撤销授权…':
        'Signing out and attempting to revoke authorization remotely…',
    '当前套餐可用模型：': 'Models available to the current plan: ',
    '目录为空': 'catalog is empty',
    '模型目录检查完成；未发送作品、提示或推理请求。':
        'Model catalog check complete; no piece, prompt, or inference request was sent.',
    '已登录 ChatGPT 套餐账号：%s；模型目录尚待检查。':
        'Signed in to the ChatGPT plan as %s; the model catalog has not been checked.',
    '邮箱未提供': 'email unavailable',
    '已退出本机账号。': 'Signed out locally.',
    ' 远程撤销已确认。': ' Remote revocation confirmed.',
    '当前已登录 ChatGPT 套餐账号：%s。': 'Current ChatGPT plan account: %s.',
    '当前未登录 ChatGPT 套餐账号。': 'No ChatGPT plan account is currently signed in.',
    '账号操作已取消：': 'Account action canceled: ',
    '账号操作失败：': 'Account action failed: ',
    '【未保存草稿】下方分析和原始报告仍对应保存版本；草稿尚未参与重新分析。\n\n':
        '[Unsaved draft] The analysis and raw report below still describe the saved version; the draft has not been reanalyzed.\n\n',
})
# Merge these entries into en.
EN.update({
    '本机安装与更新状态': 'Local installation and update status',
    '检查本机安装': 'Check local installation',
    '尚未在界面内检查本机安装；启动器已执行离线启动检查。不会在线检查更新。':
        'The launcher completed its offline startup check. No online update check is performed.',
    '本机安装完整 · 版本 %s · 可用转录：%s。启动与检查均未联网；程序更新只通过手动替换完整发布包。':
        'Local installation ready · version %s · transcription: %s. Startup and checks were offline; application updates require manual replacement with a complete release bundle.',
    '需要修复：%s。请关闭程序并双击“诊断钢琴创作助手.vbs”，再运行安装或修复入口。':
        'Repair required: %s. Close the application, run the diagnostics entry, then use Install or Repair.',
    '无': 'none',
})
# Merge these entries into en.
EN.update({
    '%s | %.5f–%.5f 秒 | %s | 源 %s | %s':
        '%s | %.5f–%.5f s | %s | source %s | %s',
    '%s | %.5f–%.5f 秒 | 源 %s | %s | 记录：%s':
        '%s | %.5f–%.5f s | source %s | %s | archive: %s',
    'B 的主拍相位 1': 'B main-pulse phase 1',
    'B 的主拍相位 2': 'B main-pulse phase 2',
    'MIDI + 当前拍点': 'MIDI + current beat markers',
    '不能覆盖源或历史档案': 'Cannot overwrite the source or history archive.',
    '主?': 'Main?',
    '主拍候选 ≠ 四分音符；本轮不设置拍号/小节首拍':
        'Main-pulse candidates are not quarter notes; this review does not set meter or downbeats.',
    '主拍均待听审；下方细线为保留的B细分假设。红色区间缺点/变速/停顿未决；锚点仅修正两端范围，支持撤销/取消。':
        'Main pulses still need listening review. Thin lines below show the retained B subdivision hypothesis. Red intervals have unresolved gaps, tempo changes, or pauses; anchors adjust only the range endpoints and can be undone or canceled.',
    '低可信度启发式候选；无人工参考答案。拖动拍点、设置首拍/局部拍号后明确确认；关闭不会保存未提交修改。':
        'Low-confidence heuristic candidates; no human reference is available. Move beats and set downbeats or local meter before explicitly confirming. Closing discards unsaved edits.',
    '候选 ≠ 整体确认。灰=MIDI起音，蓝=原候选，绿=已试听认为合适的原位置，紫=待听补点，橙=人工首拍。':
        'Candidates are not whole-grid confirmation. Gray = MIDI onset; blue = original candidate; green = original position heard as suitable; purple = inferred fill pending review; orange = manually set downbeat.',
    '先点选拍点': 'Select a beat first.',
    '前方断开/停顿/未知': 'Break, pause, or unknown before this beat',
    '前段合': 'Front segment OK',
    '原 MIDI 全长渲染后截段 + 当前拍点；保留源速度图/演奏时序，不涉及录音对齐。不改源文件。':
        'Renders the full original MIDI before trimming the segment and adding current beats. Preserves the source tempo map and performance timing; does not align the recording or modify source files.',
    '原听审位置已编辑，需重新试听。': 'The previously reviewed position was edited; listen again.',
    '原曲 %.6f / 试听 %.6f 秒；%s；状态 %s。%s %s':
        'Source %.6f / audition %.6f s; %s; status %s. %s %s',
    '原曲秒': 'Source time (s)',
    '取消未保存修改 / 关闭': 'Discard unsaved edits / close',
    '另存候选版本': 'Save candidate version',
    '听原录音': 'Listen to original recording',
    '听合适': 'Heard as suitable',
    '听当前保存版 MIDI': 'Listen to saved MIDI version',
    '导出可选模型上下文': 'Export optional model context',
    '少量锚点：试听秒:相对拍序；例如 0.5:0; 2.5:4（例子不代表本曲）':
        'Sparse anchors: audition seconds:relative beat index; e.g. 0.5:0; 2.5:4 (example is not from this piece)',
    '已保存 %s 版本 %d。原 MIDI 与录音未改动。':
        'Saved %s version %d. The original MIDI and recording are unchanged.',
    '已在内存生成锚点修正。范围外未推断；红色/长停顿保持未知。听当前拍点后可另存候选、撤销或关闭取消。':
        'Anchor adjustment was generated in memory. No inference was made outside the range; red intervals and long pauses remain unknown. Listen to the current beats before saving a candidate, undoing, or closing to cancel.',
    '已导出明确标注 %s 的可选上下文，未调用模型。':
        'Exported optional context explicitly marked %s; no model was called.',
    '已手动修改；原推断仅作历史依据。': 'Manually edited; the original inference is retained only as history.',
    '已过期，禁止试听/保存/导出有效网格：': 'Stale; audition, saving, or exporting a valid grid is disabled: ',
    '应用所选拍点': 'Apply selected beat',
    '当前保存版 MIDI 钢琴试听；保留演奏秒数，片段左边界持续音会重新触发。':
        'Audition the saved piano MIDI; performance timing is preserved, and held notes restart at the segment boundary.',
    '当前拍点隔点保留：偶数位': 'Keep every other current beat: even indices',
    '当前拍点隔点保留：奇数位': 'Keep every other current beat: odd indices',
    '录音 + 当前拍点（登记偏移）': 'Recording + current beats (saved offset)',
    '录音按登记偏移 %.6f 秒对照；对齐尚未声学确认。高点击=人工首拍，低点击=普通/未知拍点。':
        'Recording comparison uses the saved offset of %.6f s; alignment has not been acoustically verified. Loud click = manual downbeat; quiet click = regular or unknown beat.',
    '录音按登记偏移单独对照：尚未声学验证。拍点、首拍、拍号分别设置；未标出的边界保持未知。':
        'Recording is compared using the saved offset; acoustic alignment is unverified. Beats, downbeats, and meter are set separately; unmarked boundaries remain unknown.',
    '恢复此历史为待确认草稿': 'Restore this history as an unconfirmed draft',
    '我已听审：确认当前拍点': 'I listened: confirm current beats',
    '我指定锚点之间持续拍（长停顿仍不补）':
        'I specify continuous beats between anchors (long pauses are still not filled)',
    '所选为原始检测候选或人工点；来源 %s，未包含休止补点推测。是否确认以当前版本状态为准。':
        'Selected point is an original detection candidate or manual point; source %s. No rest-fill inference is included. Confirmation applies to the current version.',
    '拍号（空=未知）': 'Meter (blank = unknown)',
    '拍点候选与人工确认 · 不修改演奏': 'Beat candidates and human confirmation · performance unchanged',
    '拍点操作未完成': 'Beat action failed',
    '按输入秒添加（或双击空处）': 'Add at entered time (or double-click an empty area)',
    '推测补点%s；原建议 %.6f 秒，依据 %s；两侧周期 %.4f→%.4f 秒，低可信度。可拖动、删除、撤销或取消。':
        'Inferred fill%s; original suggestion %.6f s, based on %s; neighboring periods %.4f→%.4f s, low confidence. Move, delete, undo, or cancel.',
    '撤销': 'Undo',
    '明确确认': 'Explicit confirmation',
    '未知': 'Unknown',
    '本点仍待听审。': 'This point still needs listening review.',
    '此主拍位置仍待听审。': 'This main-pulse position still needs listening review.',
    '此原位置已试听认为合适（不代表整体网格确认）。':
        'This original position was heard as suitable (the whole grid is not confirmed).',
    '此来源没有录音；不能猜测录音对应关系':
        'This source has no recording; its correspondence cannot be guessed.',
    '用户认为前段约吻合；不是逐点精确认证。':
        'The user considers the first segment approximately suitable; this is not point-by-point confirmation.',
    '确认你已听审当前拍点？仅保存当前标记，未知首拍/拍号继续未知；不移动音符，不写回原工程。':
        'Confirm that you reviewed the current beats? Only the current marker is saved; unknown downbeats and meter remain unknown. Notes are not moved and the source project is not modified.',
    '脉冲过密可试另一层级（仍为候选，不确定首拍）：':
        'If pulses are too dense, try another level (still candidates; downbeat is uncertain):',
    '补?': 'Fill?',
    '重做': 'Redo',
    '重生成新候选草稿': 'Regenerate candidate draft',
    '重载最新版本': 'Reload latest version',
    '锚': 'Anchor',
    '锚点修正后又编辑了拍点：锚点表仅作原依据，当前点以时间线为准；可撤销或重新预览锚点。':
        'Beats were edited after anchor adjustment. The anchor table is only the original basis; the timeline now takes precedence. Undo or preview the anchors again.',
    '非首拍': 'Not a downbeat',
    '预览锚点修正': 'Preview anchor adjustment',
    '首拍': 'Downbeat',
    '（已人工编辑）': ' (manually edited)',
})
# Merge these entries into en.
EN.update({
    '%s · %d 音 · %s · 原钢琴独立保留；编辑后需重新制作试听。':
        '%s · %d notes · %s · original piano remains separate; render a new audition after editing.',
    'A 原钢琴': 'A · Original piano',
    'A/B 已生成并匹配响度；可试听。文件：': 'A/B previews are level-matched and ready to audition. Files: ',
    'B 编配': 'B · Arrangement',
    '使用主时间轴选区': 'Use main timeline selection',
    '先点击新增声部中的音符': 'Select a note in an added part first.',
    '删音': 'Delete note',
    '制作 A/B 试听': 'Render A/B audition',
    '加音': 'Add note',
    '原录音校验失败，无法制作对比': 'Original recording validation failed; comparison cannot be rendered.',
    '原钢琴': 'Original piano',
    '可检查的高潮编配计划': 'Inspectable climax arrangement plan',
    '基础为原录音片段。': 'The baseline is the original recording excerpt.',
    '基础为当前钢琴 MIDI 合成试听。': 'The baseline is a synthesized audition of the current piano MIDI.',
    '多轨 MIDI': 'Multitrack MIDI',
    '失败，原版本保留：': 'Failed; the original version is retained: ',
    '导入 MIDI': 'Import MIDI',
    '导出多轨 MIDI': 'Export multitrack MIDI',
    '已保存 ': 'Saved ',
    '已加载 MIDI 钢琴来源：': 'Loaded MIDI piano source: ',
    '已导出可回读多轨 MIDI：': 'Exported readable multitrack MIDI: ',
    '已恢复并另存：': 'Restored and saved as: ',
    '已载入 ': 'Loaded ',
    '应用': 'Apply',
    '弦乐乐句计划': 'String phrase plan',
    '当前钢琴已有修改，A/B 使用当前 MIDI 合成；不拿旧录音冒充修改后的钢琴。':
        'The piano has been edited. A/B uses a synthesis of the current MIDI; the old recording is not presented as the edited piano.',
    '悲伤 / 舒缓、克制': 'Tender / calm and restrained',
    '打开编配版本': 'Open arrangement version',
    '撤销': 'Undo',
    '本地规则首版 · 选择高潮范围；生成会保留原钢琴和已有编配版本。':
        'First local rule-based version · select a climax range; generation preserves the original piano and existing arrangements.',
    '本次会话没有可撤销的编配改动；已存版本可通过“打开编配版本”恢复':
        'No arrangement edits can be undone in this session. Restore a saved version with “Open arrangement version”.',
    '正在取消；已有编配和原工程保持可用。':
        'Canceling; existing arrangements and the original project remain available.',
    '正在后台编配：': 'Arranging in background: ',
    '正在播放 ': 'Playing ',
    '温暖、展开': 'Warm and expansive',
    '生成 / 另存新编配': 'Generate arrangement',
    '精确编辑新增音符': 'Precisely edit added note',
    '结果未采用，已有版本保留：': 'Result not adopted; existing versions are retained: ',
    '编配': 'Arrangement',
    '编配基础录音副本校验失败': 'Arrangement recording copy validation failed.',
    '编配版本': 'Arrangement versions',
    '编配计划': 'Arrangement plan',
    '自动（保守）': 'Automatic (conservative)',
    '节奏推进': 'Rhythmic drive',
    '请先制作当前版本 A/B 试听': 'Render an A/B audition for the current version first.',
    '请先生成或打开一份编配': 'Generate or open an arrangement first.',
    '请先等待任务完成或取消；现有音符仍可查看':
        'Wait for the task to finish or cancel it first; existing notes remain viewable.',
    '钢琴版本已变化；结果另存待手动打开：':
        'The piano version changed; the result was saved separately for you to open: ',
    '静音': 'Mute',
    '音量 dB': 'GAIN DB',
    '高潮从': 'Climax from',
    '；A/B 已匹配测量响度。': '; A/B loudness is matched.',
    '；下次只生成一条弦乐。分析状态：': '; the next run will generate one string part. Analysis status: ',
    '；原版本保留。': '; the original version is retained.',
    '；试听尚待评价。': '; audition feedback is pending.',
    '；请指定高潮范围。': '; specify the climax range.',
    '正在后台编配：%s；原版本保留。':
        'Arranging in the background: %s; the original version is retained.',
    '已保存 %s：%s；试听尚待评价。':
        'Saved %s: %s; audition feedback is pending.',
    '已恢复并另存：%s': 'Restored and saved as: %s',
    '正在播放 %s；A/B 已匹配测量响度。%s':
        'Playing %s; A/B loudness is matched. %s',
    '已导出可回读多轨 MIDI：%s': 'Exported readable multitrack MIDI: %s',
    '已加载 MIDI 钢琴来源：%s；请指定高潮范围。':
        'Loaded MIDI piano source: %s; specify the climax range.',
    '已载入 %s；下次只生成一条弦乐。分析状态：%s':
        'Loaded %s; the next run will generate one string part. Analysis status: %s',
    '结果未采用，已有版本保留：%s': 'Result not adopted; existing versions are retained: %s',
    '钢琴版本已变化；结果另存待手动打开：%s':
        'The piano version changed; the result was saved separately for you to open: %s',
    'A/B 已生成并匹配响度；可试听。文件：%s':
        'A/B previews are level-matched and ready to audition. Files: %s',
    '已取消：': 'Canceled: ',
    '编配已取消；已有版本保持可用': 'Arrangement canceled; existing versions remain available.',
    '失败，原版本保留：%s': 'Failed; the original version is retained: %s',
})
# Use compile on re to compute token.
TOKEN = re.compile(r'%[-+0-9.]*[sdf]')


# Load language.
def load_language(path=SETTINGS):
    try:
        value = json.loads(Path(path).read_text('utf-8'))['language']
        return value if value in LABELS.values() else 'zh'
    except (OSError, ValueError, KeyError, TypeError):
        return 'zh'


# Group the state and operations for language.
class Language:
    # Set up the language state and dependencies.
    def __init__(self, language='zh'):
        # Reject this input when language not in LABELS.values().
        if language not in LABELS.values():
            raise ValueError('Unknown UI language')
        self.language = language
        # Start an empty mapping for bindings.
        self.bindings = {}
        self.patterns = []
        # Process source, target from EN.items().
        for source, target in EN.items():
            # Handle the case where TOKEN.search(source).
            if TOKEN.search(source):
                # Use split on token to compute parts.
                parts = TOKEN.split(source)
                # Collect , target in patterns.
                self.patterns.append((re.compile('^' + '(.*?)'.join(map(re.escape, parts)) + '$', re.S), target))

    def text(self, source, preserve_values=False):
        # Exit early when self.language == 'zh' or not isinstance(source, str).
        if self.language == 'zh' or not isinstance(source, str):
            return source
        # Exit early when source in EN.
        if source in EN:
            return EN[source]
        # Process pattern, target from self.patterns.
        for pattern, target in self.patterns:
            # Use fullmatch on pattern to compute match.
            match = pattern.fullmatch(source)
            # Handle the case where match.
            if match:
                # Use iter to compute values.
                values = iter(match.groups())
                return TOKEN.sub(
                    lambda _: next(values) if preserve_values else self.text(next(values)),
                    target)
        # Prefix/suffix messages preserve arbitrary user/model payload verbatim.
        for key in sorted(EN, key=len, reverse=True):
            if key.endswith(('：', ' · ')) and source.startswith(key):
                return EN[key] + source[len(key):]
        return source

    def bind(self, key, setter, source, preserve_values=False):
        self.bindings[key] = (setter, source, preserve_values)
        # Setter.
        setter(self.text(source, preserve_values))

    def variable(self, master, value=''):
        return DisplayVariable(master, self, value)

    # Set.
    def set(self, language):
        # Reject this input when language not in LABELS.values().
        if language not in LABELS.values():
            raise ValueError('Unknown UI language')
        self.language = language
        # Process setter, source, preserve values from list(self.bindings.values()).
        for setter, source, preserve_values in list(self.bindings.values()):
            # Setter.
            setter(self.text(source, preserve_values))

    def widgets(self, parent):
        """Bind captions once, keeping widgets, geometry, selection and edits intact."""
        from tkinter import ttk
        # Process widget from parent.winfo_children().
        for widget in parent.winfo_children():
            if isinstance(widget, (ttk.Label, ttk.Button, ttk.Checkbutton, ttk.LabelFrame)):
                if 'textvariable' not in widget.keys() or not widget.cget('textvariable'):
                    # Use cget on widget to compute source.
                    source = widget.cget('text')
                    # Bind.
                    self.bind((str(widget), 'text'), lambda text, w=widget: w.configure(text=text), source)
            # Handle the case where isinstance(widget, ttk.Notebook).
            if isinstance(widget, ttk.Notebook):
                # Process tab from widget.tabs().
                for tab in widget.tabs():
                    # Bind.
                    self.bind((str(widget), tab), lambda text, w=widget, t=tab: w.tab(t, text=text), widget.tab(tab, 'text'))
            # Handle the case where isinstance(widget, ttk.Treeview).
            if isinstance(widget, ttk.Treeview):
                # Process column from ('#0', *widget.cget('columns')).
                for column in ('#0', *widget.cget('columns')):
                    # Bind.
                    self.bind((str(widget), column), lambda text, w=widget, c=column: w.heading(c, text=text), widget.heading(column, 'text'))
            # Widgets.
            self.widgets(widget)


# Group the state and operations for display variable.
class DisplayVariable(tk.StringVar):
    """Read-only display text with its original template retained across switches."""
    # Set up the display variable state and dependencies.
    def __init__(self, master, language, value):
        self.language = language
        # Init on super().
        super().__init__(master)
        # Set.
        self.set(value)

    # Set.
    def set(self, value):
        # Use ref on weakref to compute variable.
        variable = weakref.ref(self)

        def display(text):
            # Use variable to compute target.
            target = variable()
            # Use the available target.
            if target is not None:
                # Set on string var.
                tk.StringVar.set(target, text)

        # Bind on language.
        self.language.bind(str(self), display, value, preserve_values=True)


# Save language.
def save_language(language, path=SETTINGS):
    # Reject this input when language not in LABELS.values().
    if language not in LABELS.values():
        raise ValueError('Unknown UI language')
    # Use path to compute path.
    path = Path(path)
    # Mkdir on parent.
    path.parent.mkdir(parents=True, exist_ok=True)
    # Use with suffix on path to compute temporary.
    temporary = path.with_suffix('.tmp')
    # Write text on temporary.
    temporary.write_text(json.dumps({'language': language}), encoding='utf-8')
    # Replace on temporary.
    temporary.replace(path)


# Controls and status for the merged score / arrangement history tools.
EN.update({
    '原钢琴组件验证 / 建谱': 'Verify original piano / build score',
    '导出所选轨 MIDI': 'Export selected part MIDI',
    '模型成品工作区': 'Model results workspace',
    '软件内总谱': 'Score preview',
    '分轨 MIDI': 'Part MIDI',
    '先生成或打开编配版本（可仅包含钢琴）': 'Generate or open an arrangement first (piano-only is supported).',
    '请先打开编配或当前钢琴谱': 'Open an arrangement or the current piano score first.',
    '请先在软件内总谱窗口选择一个乐器分谱': 'Select an instrument part in the score preview first.',
    '当前会话没有可恢复的编配步骤；历史文件可通过打开编配版本恢复':
        'There is no arrangement edit to restore in this session. Open a saved arrangement to restore an earlier version.',
    '独立导入来源；未绑定当前钢琴工程。': 'Separate imported source; not linked to this piano project.',
    '编配来源与当前已保存钢琴版本一致。': 'The arrangement uses the current saved piano version.',
    '钢琴来源已变化或属于其他工程；当前谱与播放仍使用编配保存的旧来源。原钢琴组件验证可另建纯琴版本；新源编配请先使用主时间轴选区再生成。':
        'The piano source has changed or belongs to another project. The score and playback still use the saved arrangement source. Build a piano-only score or select a range on the main timeline to arrange the new source.',
    '%s 主编辑器有未保存修改，尚未进入编配。': '%s Unsaved editor changes are not included in the arrangement.',
    '已导出所选乐器演奏 MIDI（独立文件不含编配编辑清单）：%s':
        'Selected part MIDI exported (without the editable arrangement manifest): %s',
})
