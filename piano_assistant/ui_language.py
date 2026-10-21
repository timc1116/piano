"""Local presentation-only language settings; never translate stored music or user text."""
import json
from pathlib import Path
import re
import tkinter as tk

SETTINGS = Path(__file__).resolve().parent.parent / '.cache' / 'review-ui.json'
LABELS = {'中文': 'zh', 'English': 'en'}
EN = {
    '钢琴创作助手 · 录音核对': 'Piano Assistant · Recording Review',
    '录音核对与校正': 'Recording Review & Correction',
    '查看版本': 'Version', '刷新工作版本': 'Refresh', '恢复此历史版本': 'Restore version',
    '导出此版本': 'Export version', '试听选区（秒）': 'Listen to selection (seconds)',
    '从': 'From', '到': 'To', '显示选区音符': 'Show notes', '全段': 'Full piece',
    '听原手机录音': 'Original audio', '听钢琴 MIDI': 'Piano MIDI', '停止': 'Stop',
    '循环当前片段': 'Loop selection', 'A：听候选基准': 'A: Baseline', 'B：听所选候选': 'B: Candidate',
    '先查看一个候选；A/B 均从同一选区起点播放。': 'Select a candidate first. A/B share the same selection start.',
    '原录音独立音色；MIDI 固定同一钢琴音源。局部左边界持续音会重新起音，边界余响不等于完整演奏。':
        'Original audio keeps its own sound; MIDI uses one piano. Held notes restart at the selection boundary; boundary decay differs from full playback.',
    '候选修改说明': 'Candidate changes', '音符图 · 橙色选中 / 灰色锁定': 'Piano roll · Orange: selected / Gray: locked',
    '音符明细': 'Note details', '音符 ID': 'Note ID', '音名': 'Note', '起音 秒': 'Start (s)',
    '结束 秒': 'End (s)', '力度': 'Velocity', '锁定': 'Locked', '锁': 'Locked',
    '建议回听的位置（不会自动改音）': 'Review suggestions (no auto-edits)',
    '标记问题 · 仅记录疑点，不代表修正或核对完成': 'Flag an issue · A note for review, not a correction or completed review',
    '点击音符或拖框选片段，再描述问题。': 'Click a note or drag a region, then describe the issue.',
    '保存问题标记': 'Save issue', '精细校正': 'Note correction', '编辑权限与锁': 'Edit range & locks',
    '全曲核对声明': 'Whole-piece review', 'AI 生成': 'AI generation',
    '代理（直连留空）': 'Proxy (optional)', '生成三个候选': 'Generate 3 candidates', '取消生成': 'Cancel',
    '使用已登录 ChatGPT 套餐 / gpt-6.1-sol；发送音符、分析和要求，原录音不上传。':
        'Uses signed-in ChatGPT plan / gpt-6.1-sol. Sends notes, analysis and intent; no original audio.',
    '从当前工作版本生成；请先保存范围和锁。': 'Generate from the working version. Save the range and locks first.',
    '音符校正 · 保存后自动重新分析': 'Note correction · Reanalyzes after saving',
    'MIDI 音高': 'MIDI pitch', '起音': 'Start', '结束': 'End', '保存修改': 'Save edit',
    '新增音符': 'Add note', '删除所选': 'Delete note', '操作说明': 'Reason',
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
    '待重新定位': 'Relocate', '疑点': 'Issue',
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
    '此标记属于音符变化前的版本，请切换历史版本查看；当前需重新定位：': 'This mark belongs to an earlier version. View it in history or relocate it: ',
    '已停止播放': 'Playback stopped', '正在播放所查看版本的统一钢琴 MIDI': 'Playing piano MIDI for the viewed version',
    '正在解码托管的原手机录音…': 'Decoding the saved original recording…',
    '正在播放原手机录音；位置按已登记的片段映射换算': 'Playing original recording using the saved excerpt mapping',
    '请先选择秒数范围并点击“保存范围”，再校正音符': 'Select a time range and click Save range before correcting notes.',
    '保存音符校正': 'Save correction', '将保存一个新校正版本并重新分析，确认继续？': 'Save a new corrected version and reanalyze?',
    '清除片段锁': 'Clear region locks', '清除本保护层的全部片段锁？其他层的锁仍然生效。': 'Clear all region locks in this layer? Other locks remain active.',
    '是否已对照原录音核对整个当前版本，确认它足以代表实际演奏？这不会清除自动疑点，也不是准确率验收。':
        'Have you reviewed the entire version against the original recording and confirmed it represents the performance? This does not clear flags or certify accuracy.',
    '此版本是待试听候选，不能通过恢复历史来采用。采用流程将在下一阶段提供。': 'This is a candidate awaiting review. History restore cannot adopt it; adoption is planned for a later stage.',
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
EN.update({'听辨核对修正': 'Listening-based correction', '本机用户': 'Local user'})
EN.update({
    '语言已切换，但无法保存偏好；下次启动可能恢复默认语言。': 'Language changed, but the preference could not be saved for next time.',
    '%s，从同一选区起点播放': '%s, playing from the same selection start',
    '已取消：%s': 'Canceled: %s',
    '生成失败：%s': 'Generation failed: %s',
})
TOKEN = re.compile(r'%[-+0-9.]*[sdf]')


def load_language(path=SETTINGS):
    try:
        value = json.loads(Path(path).read_text('utf-8'))['language']
        return value if value in LABELS.values() else 'zh'
    except (OSError, ValueError, KeyError, TypeError):
        return 'zh'


class Language:
    def __init__(self, language='zh'):
        if language not in LABELS.values():
            raise ValueError('Unknown UI language')
        self.language = language
        self.bindings = {}
        self.patterns = []
        for source, target in EN.items():
            if TOKEN.search(source):
                parts = TOKEN.split(source)
                self.patterns.append((re.compile('^' + '(.*?)'.join(map(re.escape, parts)) + '$', re.S), target))

    def text(self, source):
        if self.language == 'zh' or not isinstance(source, str):
            return source
        if source in EN:
            return EN[source]
        for pattern, target in self.patterns:
            match = pattern.fullmatch(source)
            if match:
                values = iter(match.groups())
                return TOKEN.sub(lambda _: self.text(next(values)), target)
        # Prefix/suffix messages preserve arbitrary user/model payload verbatim.
        for key in sorted(EN, key=len, reverse=True):
            if key.endswith(('：', ' · ')) and source.startswith(key):
                return EN[key] + source[len(key):]
        return source

    def bind(self, key, setter, source):
        self.bindings[key] = (setter, source)
        setter(self.text(source))

    def variable(self, master, value=''):
        return DisplayVariable(master, self, value)

    def set(self, language):
        if language not in LABELS.values():
            raise ValueError('Unknown UI language')
        self.language = language
        for setter, source in list(self.bindings.values()):
            setter(self.text(source))

    def widgets(self, parent):
        """Bind captions once, keeping widgets, geometry, selection and edits intact."""
        from tkinter import ttk
        for widget in parent.winfo_children():
            if isinstance(widget, (ttk.Label, ttk.Button, ttk.Checkbutton, ttk.LabelFrame)):
                if 'textvariable' not in widget.keys() or not widget.cget('textvariable'):
                    source = widget.cget('text')
                    self.bind((str(widget), 'text'), lambda text, w=widget: w.configure(text=text), source)
            if isinstance(widget, ttk.Notebook):
                for tab in widget.tabs():
                    self.bind((str(widget), tab), lambda text, w=widget, t=tab: w.tab(t, text=text), widget.tab(tab, 'text'))
            if isinstance(widget, ttk.Treeview):
                for column in ('#0', *widget.cget('columns')):
                    self.bind((str(widget), column), lambda text, w=widget, c=column: w.heading(c, text=text), widget.heading(column, 'text'))
            self.widgets(widget)


class DisplayVariable(tk.StringVar):
    """Read-only display text with its original template retained across switches."""
    def __init__(self, master, language, value):
        self.language = language
        super().__init__(master)
        self.set(value)

    def set(self, value):
        self.language.bind(str(self), lambda text: tk.StringVar.set(self, text), value)


def save_language(language, path=SETTINGS):
    if language not in LABELS.values():
        raise ValueError('Unknown UI language')
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps({'language': language}), encoding='utf-8')
    temporary.replace(path)
