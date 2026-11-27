"""Desktop UI catalogs. Only application-owned messages are translated."""
from pathlib import Path
from string import Formatter
import re

from .windows_data import workspace_settings
from PySide6.QtCore import QCoreApplication, QLibraryInfo, QLocale, QSettings, QTranslator

# Use with name on Path(__file__) to compute catalog.
CATALOG = Path(__file__).with_name('translations')
# Assemble the tuple for languages.
LANGUAGES = ('zh_CN', 'zh_TW', 'en')


def tr(source):
    return QCoreApplication.translate('Piano', source)


# These are rendered status messages from existing controllers. Captured values
# (including a user title or a file path) pass through unmodified.
def message_pattern(template):
    # Start an empty list for segments.
    segments = []
    # Process literal, field, ,  from Formatter().parse(template).
    for literal, field, _, _ in Formatter().parse(template):
        # Collect re.escape(literal) in segments.
        segments.append(re.escape(literal))
        # Use the available field.
        if field is not None:
            # Collect '(?P<p' + field + '>.+?)' in segments.
            segments.append('(?P<p' + field + '>.+?)')
    return re.compile(''.join(segments), re.DOTALL)


# Assemble the list for templates.
TEMPLATES = [
    '{0} · 从 {1} 秒试听',
    '五线谱已生成 · {1} 页', '{0} · 从 {2} 秒试听', '正在试听 {1} 完整录音',
    '可用余额 {1} 元 · 账户今日已消费 {3} 元', '全曲有 {1} 段待确认。可先查看标记为草稿的全曲谱。',
    '{0} · {2}–{4} 秒 · 力度 {6} · 松开提交 / Esc 取消',
    '移调后音高 {1} 超出钢琴音域 A0–C8（21–108）。', '声部待核 {1} 音。',
    '拍点须在 {1} 至 {3} 秒内依次递增。', '{0} 秒小节线与上一拍号不符。',
    '{0} 秒附近拍点间隔超出可排版范围。', '{0} 秒 {2} 与同声部前音重叠，请在该段改用独立声部。',
    '谱面对齐至十六分音符，最大移动 {1} 毫秒', '取回音频失败（HTTP {1}）。',
    '余额查询返回 HTTP {1}。','服务商明确拒绝请求（{1}）。'
]
# Collect the selected entries as patterns.
PATTERNS = [(message_pattern(t), t) for t in TEMPLATES]
PREFIXES = ('谱件已导出 · ', '已导出六份文件 · ', '另存成功：', 'MusicXML 已导出 · ',
            'MIDI 已导出 · ', '候选 MIDI 已导出 · ', '正在试听编配 · ', '同琴色试听 · ',
            '未找到本工程的全曲拍点文件：', '此位置无法提交（保护约束或 MIDI 冲突）：')


def status_text(source):
    # Exit early when no source.
    if not source:
        return ''
    # Use tr to compute translated.
    translated = tr(source)
    # Exit early when translated != source.
    if translated != source:
        return translated
    # Process prefix from PREFIXES.
    for prefix in PREFIXES:
        # Exit early when source.startswith(prefix).
        if source.startswith(prefix):
            return tr(prefix) + source[len(prefix):]
    # Process pattern, template from PATTERNS.
    for pattern, template in PATTERNS:
        # Use fullmatch on pattern to compute match.
        match = pattern.fullmatch(source)
        # Handle the case where match.
        if match:
            # Use tr to compute result.
            result = tr(template)
            # Process key, value from match.groupdict().items().
            for key, value in match.groupdict().items():
                # Use replace on result to compute result.
                result = result.replace('{' + key[1:] + '}', value)
            return result
    for scope in ('全曲', '局部'):
        # Process each parts.
        for parts in [('正在从本地双轨识别音符并生成',scope,'三份谱面'), (scope,'双轨谱面已生成')]:
            # Exit early when source == ''.join(parts).
            if source == ''.join(parts):
                return ''.join(tr(p) for p in parts)
    return source


# Score status text.
def score_status_text(source):
    """Translate the dynamic DuET notice without localizing user titles or track names."""
    prefix = 'DuET · 自动制谱，拍号、时值与声部待核对。'
    label = 'DuET 自动记谱，拍号、时值与声部待核对。'
    # Use tr to compute translated.
    translated = tr(label)
    # Exit early when not source.startswith(prefix) or translated == label.
    if not source.startswith(prefix) or translated == label:
        return status_text(source)
    parts = [translated]
    # Use search on re to compute counts.
    counts = re.search(r'谱面起音 (\d+)/(\d+)（([^）]+)）', source)
    # Handle the case where counts.
    if counts:
        # Use group on counts to compute change.
        change = counts.group(3)
        # Use search on re to compute missing.
        missing = re.search(r'少 (\d+)', change)
        # Use search on re to compute extra.
        extra = re.search(r'多 (\d+)', change)
        # Collect this entry in parts.
        parts.append(tr('谱面起音 {0}/{1}（少 {2}、多 {3}），待核对。').format(
            counts.group(1), counts.group(2), missing.group(1) if missing else '0',
            extra.group(1) if extra else '0'))
    if source.endswith('独立奏谱保留 DuET 原生小节。'):
        # Collect this entry in parts.
        parts.append(tr('演奏 MIDI 没有改动；独立谱保留 DuET 原生小节。'))
    return ' '.join(parts)


# Group the state and operations for workspace language.
class WorkspaceLanguage:
    # Set up the workspace language state and dependencies.
    def __init__(self):
        # Use qsettings to compute settings.
        self.settings = workspace_settings('WindowsPiano', 'Workspace')
        # Use value on settings to compute saved.
        saved = self.settings.value('language', 'zh_CN')
        # Choose code based on saved in LANGUAGES.
        self.code = saved if saved in LANGUAGES else 'zh_CN'
        self.translators = []

    # Apply.
    def apply(self, code, engine):
        # Exit early when code not in LANGUAGES.
        if code not in LANGUAGES:
            return
        # Use instance on qcore application to compute app.
        app = QCoreApplication.instance()
        # Process catalog from reversed(self.translators).
        for catalog in reversed(self.translators):
            # Remove translator on app.
            app.removeTranslator(catalog)
        # Clear on translators.
        self.translators.clear()
        # Set default on qlocale.
        QLocale.setDefault(QLocale(code))
        # Use path on qlibrary info to compute qt dir.
        qt_dir = QLibraryInfo.path(QLibraryInfo.TranslationsPath)
        # Process each name, folder.
        for name, folder in [('qtbase_' + code, qt_dir), ('qtdeclarative_' + code, qt_dir), (code,str(CATALOG))]:
            # Use qtranslator to compute catalog.
            catalog = QTranslator()
            # Handle the case where catalog.load(name, folder).
            if catalog.load(name, folder):
                # Install translator on app.
                app.installTranslator(catalog)
                # Collect catalog in translators.
                self.translators.append(catalog)
        self.code = code
        # Set value on settings.
        self.settings.setValue('language',code)
        # Sync on settings.
        self.settings.sync()
        # Handle the case where engine.
        if engine:
            # Retranslate on engine.
            engine.retranslate()
