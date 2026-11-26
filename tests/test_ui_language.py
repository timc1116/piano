from copy import deepcopy
import ast
from pathlib import Path

import pytest
from tkinter import font
from tkinter import ttk

from test_project_store import inputs, project
from test_candidates import baseline, response, CALL, request_for
from test_generation_ui import Player, Provider, finish
from piano_assistant import project_store as store
from piano_assistant.candidate_store import save_batch
from piano_assistant.review_ui import ReviewWindow, create_root
from piano_assistant.ui_theme import COLORS, _rounded_photo
from piano_assistant.ui_language import EN, MELODY_INTENT, Language, load_language, save_language


def walk(widget):
    for child in widget.winfo_children():
        yield child
        yield from walk(child)


def test_templates_and_preferences(tmp_path):
    t = Language('en')
    assert t.text('已显示 1.250–3.000 秒内音符（含跨界音）。') == 'Showing notes within 1.250–3.000 s (including crossing notes).'
    assert t.text('x | 当前工作版 | 未核对 | 12 个音符 | 3.500 秒') == 'x | Working version | Not reviewed | 12 notes | 3.500 s'
    assert t.text('x | 喜欢并保留 | user text | 12 个音符 | 3.500 秒',
                  preserve_values=True) == 'x | 喜欢并保留 | user text | 12 notes | 3.500 s'
    assert t.text('已导出 piece.json 和 version.mid：C:/用户/文件') == 'Exported piece.json and version.mid: C:/用户/文件'
    assert t.text('用户自由输入，不应翻译') == '用户自由输入，不应翻译'
    assert t.text(MELODY_INTENT).startswith('Prioritize melody flow')
    path = tmp_path/'ui.json'
    assert load_language(path) == 'zh'
    save_language('en', path)
    assert load_language(path) == 'en'
    path.write_text('[]')
    assert load_language(path) == 'zh'
    path.write_text('{broken')
    assert load_language(path) == 'zh'
    with pytest.raises(ValueError): save_language('invalid', path)


def test_all_owned_chinese_captions_have_translations():
    for filename in ('review_ui.py', 'piano_roll.py', 'beat_review_ui.py', 'climax_ui.py'):
        tree = ast.parse((Path(__file__).parents[1]/'piano_assistant'/filename).read_text('utf-8'))
        missing = {node.value for node in ast.walk(tree)
                   if isinstance(node, ast.Constant) and isinstance(node.value, str)
                   and any('\u4e00' <= char <= '\u9fff' for char in node.value)
                   and node.value not in EN and node.value != '语言 / Language'}
        assert not missing, missing


def test_default_window_uses_english_and_shared_typography(project, tmp_path):
    settings = tmp_path/'legacy-language.json'
    save_language('zh', settings)
    root = create_root()
    root.withdraw()
    window = ReviewWindow(root, project, Player, settings_path=settings)
    try:
        assert window.i18n.language == 'en'
        assert not hasattr(window, 'language_box')
        assert window.feedback_verdict.get() == 'Needs changes'
        assert tuple(window.feedback_verdict_box.cget('values')) == ('Keep', 'Needs changes', 'Reject')
        assert tuple(window.climax_panel.mood_box.cget('values')) == (
            'Automatic (conservative)', 'Warm and expansive',
            'Tender / calm and restrained', 'Rhythmic drive')
        assert 'Working version' in window.overview.get()
        assert 'Not reviewed' in window.overview.get()
        style = ttk.Style(root)
        normalize = lambda value: value.replace('{', '').replace('}', '')
        assert normalize(style.lookup('TLabel', 'font')) == 'Segoe UI 14'
        assert normalize(style.lookup('TLabelframe.Label', 'font')) == 'Segoe UI Semibold 16'
        assert normalize(style.lookup('Muse.Nav.TButton', 'font')) == 'Segoe UI Semibold 13'
        assert 'Segoe UI Semibold' in font.families(root)
        assert normalize(style.lookup('Muse.Metric.TEntry', 'font')) == 'Consolas 12'
        assert normalize(style.lookup('Treeview', 'font')) == 'Segoe UI 14'
        assert font.Font(root=root, name='TkTextFont', exists=True).cget('size') == 14
        assert style.layout('TButton')[0][0] == 'Muse.Button.border'
        assert style.layout('Muse.Accent.TButton')[0][0] == 'Muse.Accent.border'
        assert style.layout('TEntry')[0][0] == 'Muse.Entry.field'
        assert any(element == 'Muse.Combobox.field' for element, _ in style.layout('TCombobox'))
        assert style.lookup('Muse.Accent.TButton', 'foreground') == '#ffffff'
        assert style.lookup('TButton', 'background') == COLORS['background']
        assert style.lookup('Muse.Accent.TButton', 'background') == COLORS['background']
        assert style.lookup('Muse.Nav.TButton', 'background') == COLORS['sidebar']
        assert style.lookup('TEntry', 'background') == COLORS['background']
        assert style.lookup('TCombobox', 'background') == COLORS['background']
        photo = _rounded_photo(root, COLORS['primary'], COLORS['border'])
        assert photo.get(0, 0) == (17, 22, 30)
        assert photo.get(24, 24) == (89, 105, 239)
        assert all(widget.cget('text') != '语言 / Language'
                   for widget in walk(root) if 'text' in widget.keys())
    finally:
        window.close()


def test_switch_preserves_state_and_layout(project, baseline, tmp_path):
    settings = tmp_path/'language.json'
    root = create_root()
    w = ReviewWindow(root, project, Player, language='zh', settings_path=settings)
    original = project.read_bytes()
    try:
        root.update()
        w.roll_selected(['a'], (.25, 1.))
        w.roll.zoom(.5)
        w.problem.set('这里的力度 / my own words')
        w.intent.set('保留我的中文创作要求')
        w.reason.set('User-authored reason')
        w.reviewer.set('Tester')
        w.play_midi()
        snapshot = (deepcopy(w.session.piece), w.session.revision, w.interval(),
                    w.roll.left, w.roll.right, list(w.selected_note_ids), w.player.mode,
                    deepcopy(w.player.calls), w.loop_target)
        widgets = tuple(map(str, walk(root)))
        notebooks = [v for v in walk(root) if isinstance(v, ttk.Notebook)]
        for language in ('en', 'zh', 'en'):
            w.set_language(language)
            root.update_idletasks()
            assert tuple(map(str, walk(root))) == widgets
            assert snapshot == (w.session.piece, w.session.revision, w.interval(),
                w.roll.left, w.roll.right, w.selected_note_ids, w.player.mode, w.player.calls, w.loop_target)
            assert w.problem.get() == '这里的力度 / my own words'
            assert w.intent.get() == '保留我的中文创作要求'
            assert w.reason.get() == 'User-authored reason'
            assert w.reviewer.get() == 'Tester'
            assert w.notes.heading('locked', 'text') == ('Locked' if language == 'en' else '锁定')
            if 'b' in w.notes.get_children():
                assert w.notes.set('b', 'locked') == ('Locked' if language == 'en' else '锁')
            for notebook in notebooks:
                for tab in notebook.tabs():
                    notebook.select(tab)
                    root.update_idletasks()
                    for widget in walk(root):
                        if widget.winfo_ismapped() and isinstance(widget, (ttk.Button, ttk.Entry, ttk.Combobox)):
                            assert widget.winfo_width() >= widget.winfo_reqwidth()-2, (
                                language, str(widget), widget.cget('text') if 'text' in widget.keys() else '')
                            assert widget.winfo_rootx()+widget.winfo_width() <= root.winfo_rootx()+root.winfo_width()+2
                            assert widget.winfo_rooty()+widget.winfo_height() <= root.winfo_rooty()+root.winfo_height()+2
        assert 'Muse' in root.title()
        assert load_language(settings) == 'en'
        assert project.read_bytes() == original
    finally:
        w.close()
    root = create_root()
    reopened = ReviewWindow(root, project, Player, settings_path=settings)
    try:
        assert reopened.i18n.language == 'en'
        assert reopened.generate_button.cget('text') == 'Generate 3 candidates'
    finally:
        reopened.close()


def test_sidebar_navigation_reaches_every_project_area(project, tmp_path):
    root = create_root()
    window = ReviewWindow(root, project, Player, language='zh', settings_path=tmp_path/'ui.json')
    try:
        assert len(window.nav_buttons) == 13
        tab_layout = ttk.Style(root).layout('Muse.Hidden.TNotebook.Tab')
        assert all(element == 'null' for element, _options in tab_layout)
        assert window.visual.cget('style') == 'Muse.Hidden.TNotebook'
        assert window.advanced.cget('style') == 'Muse.Hidden.TNotebook'
        for label, (notebook, frame) in window.page_targets.items():
            window.show_page(label)
            root.update_idletasks()
            assert window.current_page == label
            assert window.nav_buttons[label].cget('style') == 'Muse.NavActive.TButton'
            assert notebook.select() == str(frame)
        window.set_language('en')
        assert window.nav_buttons['音符明细'].cget('text') == 'Note details'
        assert 'Muse' in root.title()
    finally:
        window.close()


def test_candidate_content_and_error_dialog(project, baseline, tmp_path, monkeypatch):
    request = request_for(baseline)
    reply = response(request)
    reply['candidates'][0]['reason'] = '模型理由原文，不能替用户重写'
    result = save_batch(project, request, reply, CALL, 1)
    root = create_root()
    w = ReviewWindow(root, project, Player, language='zh', settings_path=tmp_path/'ui.json')
    try:
        w.version.set(result['slots'][0]['version_id'])
        w.select_version()
        w.set_language('en')
        body = w.candidate_text.get('1.0', 'end')
        assert 'Pending listening' in body and '模型理由原文，不能替用户重写' in body
        seen = []
        monkeypatch.setattr('piano_assistant.review_ui.messagebox.showerror', lambda *args, **kw: seen.append(args))
        w.action(w.selected_id)()
        assert seen == [('Action failed', 'Select a note first.')]
        w.set_language('zh')
        assert '待试听' in w.candidate_text.get('1.0', 'end')
    finally:
        w.close()


def test_switch_during_generation(project, baseline, tmp_path):
    root = create_root()
    w = ReviewWindow(root, project, Player, language='zh', settings_path=tmp_path/'ui.json')
    provider = Provider()
    try:
        w.start_generation(provider=provider, output=tmp_path/'call')
        assert provider.entered.wait(5)
        job = w.generation
        w.set_language('en')
        assert w.generation is job and str(w.generate_button.cget('state')) == 'disabled'
        assert w.generation_status.get() == 'Reading baseline and preparing request…'
        w.cancel_generation()
        assert w.generation_status.get().startswith('Cancellation requested.')
        provider.release.set()
        finish(w)
        assert w.generation is None
        assert w.generation_status.get().startswith('Canceled')
    finally:
        provider.release.set()
        if w.generation is not None: finish(w)
        w.close()
