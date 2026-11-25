"""Offline PNG score viewer hosted by the existing Tk application."""
import os
import copy
import base64
from pathlib import Path
import queue
import subprocess
import threading
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import uuid

from .ensemble_score import export_score, available_parts, PEDAL_NOTICE
from .climax_render import run_process

MUSESCORE = Path(os.environ.get('PIANO_MUSESCORE', 'C:/Program Files/MuseScore 3/bin/MuseScore3.exe'))


def render_score(document, folder, cancel=None, part_id=None):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=False)
    xml = folder / 'score.musicxml'
    export_score(document, xml, part_id)
    return render_musicxml(xml, cancel)


def render_musicxml(xml, cancel=None, dpi=100):
    """Engrave an already serialized score in its private working directory."""
    folder = Path(xml).parent
    if not MUSESCORE.is_file():
        raise ValueError('未找到已有 MuseScore 3 后台排版组件；MusicXML 可独立导出。不会自动安装。')
    output = run_process([str(MUSESCORE), '-o', str(folder/'score.png'), '-r', str(dpi), str(xml)], cancel, timeout=60)
    (folder/'renderer.log').write_text(output, encoding='utf8')
    pages = sorted(folder.glob('score-*.png'), key=lambda p: int(p.stem.rsplit('-', 1)[1]))
    if (folder/'score.png').exists():
        pages = [folder/'score.png']
    if not pages:
        raise ValueError('后台排版失败；详情：'+str(folder/'renderer.log'))
    return pages


class ScoreWindow(tk.Toplevel):
    def __init__(self, parent, document, folder):
        super().__init__(parent)
        self.title('Piano — 软件内多音轨总谱')
        self.geometry('980x820')
        ttk.Label(self, text='当前谱对应编配事件快照；尚未核验为用户选定的模型改善成品。原钢琴/固定样例仅作组件验证。',
                  wraplength=920, foreground='#9c3500').pack(fill='x')
        self.folder = Path(folder)
        self.results = queue.Queue()
        self.serial = 0
        self.worker = None
        self.cancel_event = threading.Event()
        self.pending = None
        self.closed = False
        self.after_id = None
        self.part_id = None
        self.source_notice = tk.StringVar(self)
        ttk.Label(self, textvariable=self.source_notice, foreground='#9c3500', wraplength=920).pack(fill='x')
        ttk.Label(self, text=PEDAL_NOTICE, wraplength=920).pack(fill='x')
        self.part_box = ttk.Combobox(self, state='readonly')
        self.part_box.pack(fill='x')
        self.part_box.bind('<<ComboboxSelected>>', self.select_part)
        self.photos = []
        self.status = tk.StringVar(self)
        ttk.Label(self, textvariable=self.status, wraplength=920).pack(fill='x')
        ttk.Label(self, text='本地 MuseScore 3 后台排版 · 无上传/费用 · 严格网格不量化 · 吉他实音谱 · 版面声部为自动分配').pack()
        ttk.Button(self, text='导出当前总谱 / 分谱 MusicXML', command=self.export).pack()
        frame = ttk.Frame(self); frame.pack(fill='both', expand=True)
        self.canvas = tk.Canvas(frame, background='white')
        y = ttk.Scrollbar(frame, orient='vertical', command=self.canvas.yview)
        x = ttk.Scrollbar(frame, orient='horizontal', command=self.canvas.xview)
        self.canvas.configure(yscrollcommand=y.set, xscrollcommand=x.set)
        y.pack(side='right', fill='y'); x.pack(side='bottom', fill='x')
        self.canvas.pack(fill='both', expand=True)
        self.set_document(document)
        self.after_id = self.after(100, self.poll)

    def set_document(self, document):
        self.serial += 1
        serial = self.serial
        self.cancel_event.set()
        self.pending = None
        self.document = copy.deepcopy(document)
        parts = available_parts(document)
        self.part_ids = [None] + [p[0] for p in parts]
        if self.part_id not in self.part_ids: self.part_id = None
        self.part_box['values'] = ['总谱'] + [p[1] + ' [' + p[0] + ']' for p in parts]
        self.part_box.current(self.part_ids.index(self.part_id))
        self.canvas.delete('all'); self.photos = []
        if not document['source']['piece']['notes'] and not any(t['notes'] for t in document['tracks']):
            self.status.set('当前作品全曲无音符；不显示空乐器谱表。')
            return
        self.status.set('正在生成当前版本谱面…')
        self.pending = (serial, copy.deepcopy(document), self.part_id)

    def select_part(self, _=None):
        self.part_id = self.part_ids[self.part_box.current()]
        self.set_document(self.document)

    def start_pending(self):
        if self.closed or self.pending is None or (self.worker and self.worker.is_alive()):
            return
        serial, snapshot, part_id = self.pending
        self.pending = None
        self.cancel_event = threading.Event()
        cancel = self.cancel_event
        folder = self.folder / uuid.uuid4().hex
        results = self.results
        def work():
            try:
                result = render_score(snapshot, folder, cancel, part_id)
            except Exception as exc:
                result = str(exc)
            results.put((serial, result))
        self.worker = threading.Thread(target=work, daemon=True)
        self.worker.start()

    def destroy(self):
        self.closed = True
        self.serial += 1
        self.pending = None
        self.cancel_event.set()
        if self.after_id:
            self.after_cancel(self.after_id)
            self.after_id = None
        super().destroy()

    def poll(self):
        if self.closed: return
        if self.after_id:
            self.after_cancel(self.after_id)
            self.after_id = None
        self.start_pending()
        try:
            while True:
                serial, result = self.results.get_nowait()
                if serial != self.serial: continue
                if isinstance(result, str):
                    self.status.set('当前版本未显示：'+result)
                    continue
                self.canvas.delete('all'); self.photos = []
                try:
                    photos = [tk.PhotoImage(data=base64.b64encode(path.read_bytes()), master=self)
                              for path in result]
                except (OSError, tk.TclError) as exc:
                    self.status.set('谱页读取失败；未显示不完整谱面：'+str(exc))
                    continue
                self.photos = photos
                y = 10
                for photo in photos:
                    self.canvas.create_image(10, y, image=photo, anchor='nw')
                    y += photo.height()+15
                self.canvas.configure(scrollregion=self.canvas.bbox('all'))
                self.status.set('当前版本 '+self.document['id']+' / '+str(self.document['revision'])+' · '+str(len(result))+' 页；音符来自保存版本，播放沿用原事件。')
        except queue.Empty:
            pass
        self.after_id = self.after(100, self.poll)

    def export(self):
        path = filedialog.asksaveasfilename(parent=self, defaultextension='.musicxml', filetypes=[('MusicXML', '*.musicxml')])
        if path:
            try:
                export_score(self.document, path, self.part_id)
            except Exception as exc:
                messagebox.showerror('总谱导出', str(exc), parent=self)
