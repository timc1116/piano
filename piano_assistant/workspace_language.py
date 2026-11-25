"""Desktop UI catalogs. Only application-owned messages are translated."""
from pathlib import Path
from string import Formatter
import re

from PySide6.QtCore import QCoreApplication, QLibraryInfo, QLocale, QSettings, QTranslator

CATALOG = Path(__file__).with_name('translations')
LANGUAGES = ('zh_CN', 'zh_TW', 'en')


def tr(source):
    return QCoreApplication.translate('Piano', source)


# These are rendered status messages from existing controllers. Captured values
# (including a user title or a file path) pass through unmodified.
def message_pattern(template):
    segments = []
    for literal, field, _, _ in Formatter().parse(template):
        segments.append(re.escape(literal))
        if field is not None:
            segments.append('(?P<p' + field + '>.+?)')
    return re.compile(''.join(segments), re.DOTALL)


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
PATTERNS = [(message_pattern(t), t) for t in TEMPLATES]
PREFIXES = ('谱件已导出 · ', '已导出六份文件 · ', '另存成功：', 'MusicXML 已导出 · ',
            'MIDI 已导出 · ', '候选 MIDI 已导出 · ', '正在试听编配 · ', '同琴色试听 · ',
            '未找到本工程的全曲拍点文件：', '此位置无法提交（保护约束或 MIDI 冲突）：')


def status_text(source):
    if not source:
        return ''
    translated = tr(source)
    if translated != source:
        return translated
    for prefix in PREFIXES:
        if source.startswith(prefix):
            return tr(prefix) + source[len(prefix):]
    for pattern, template in PATTERNS:
        match = pattern.fullmatch(source)
        if match:
            result = tr(template)
            for key, value in match.groupdict().items():
                result = result.replace('{' + key[1:] + '}', value)
            return result
    for scope in ('全曲', '局部'):
        for parts in [('正在从本地双轨识别音符并生成',scope,'三份谱面'), (scope,'双轨谱面已生成')]:
            if source == ''.join(parts):
                return ''.join(tr(p) for p in parts)
    return source


def score_status_text(source):
    """Translate the dynamic DuET notice without localizing user titles or track names."""
    prefix = 'DuET · 自动制谱，拍号、时值与声部待核对。'
    label = 'DuET 自动记谱，拍号、时值与声部待核对。'
    translated = tr(label)
    if not source.startswith(prefix) or translated == label:
        return status_text(source)
    parts = [translated]
    counts = re.search(r'谱面起音 (\d+)/(\d+)（([^）]+)）', source)
    if counts:
        change = counts.group(3)
        missing = re.search(r'少 (\d+)', change)
        extra = re.search(r'多 (\d+)', change)
        parts.append(tr('谱面起音 {0}/{1}（少 {2}、多 {3}），待核对。').format(
            counts.group(1), counts.group(2), missing.group(1) if missing else '0',
            extra.group(1) if extra else '0'))
    if source.endswith('独立奏谱保留 DuET 原生小节。'):
        parts.append(tr('演奏 MIDI 没有改动；独立谱保留 DuET 原生小节。'))
    return ' '.join(parts)


class WorkspaceLanguage:
    def __init__(self):
        self.settings = QSettings('WindowsPiano', 'Workspace')
        saved = self.settings.value('language', 'zh_CN')
        self.code = saved if saved in LANGUAGES else 'zh_CN'
        self.translators = []

    def apply(self, code, engine):
        if code not in LANGUAGES:
            return
        app = QCoreApplication.instance()
        for catalog in reversed(self.translators):
            app.removeTranslator(catalog)
        self.translators.clear()
        QLocale.setDefault(QLocale(code))
        qt_dir = QLibraryInfo.path(QLibraryInfo.TranslationsPath)
        for name, folder in [('qtbase_' + code, qt_dir), ('qtdeclarative_' + code, qt_dir), (code,str(CATALOG))]:
            catalog = QTranslator()
            if catalog.load(name, folder):
                app.installTranslator(catalog)
                self.translators.append(catalog)
        self.code = code
        self.settings.setValue('language',code)
        self.settings.sync()
        if engine:
            engine.retranslate()
