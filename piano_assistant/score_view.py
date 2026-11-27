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

# Use path to compute musescore.
MUSESCORE = Path(os.environ.get('PIANO_MUSESCORE', 'C:/Program Files/MuseScore 3/bin/MuseScore3.exe'))


# Render score.
def render_score(document, folder, cancel=None, part_id=None):
    # Use path to compute folder.
    folder = Path(folder)
    # Mkdir on folder.
    folder.mkdir(parents=True, exist_ok=False)
    # Divide to calculate xml.
    xml = folder / 'score.musicxml'
    # Export score.
    export_score(document, xml, part_id)
    return render_musicxml(xml, cancel)


# Render musicxml.
def render_musicxml(xml, cancel=None, dpi=100):
    """Render MusicXML with MuseScore if available, otherwise use the bundled renderer."""
    from .score_renderer import render_pages

    # Preserve the established MuseScore layout on computers that have it.
    from .windows_data import portable
    if not portable() and MUSESCORE.is_file():
        try:
            return _render_musescore(xml, cancel, dpi)
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
            if cancel is not None and cancel.is_set():
                raise
    # Verovio is independent of both the MuseScore executable and the DuET model.
    return render_pages(xml, cancel, dpi)


# Use the native editor renderer only when its executable is available.
def _render_musescore(xml, cancel=None, dpi=100):
    """Engrave an already serialized score in its private working directory."""
    folder = Path(xml).parent
    # Use run process to compute output.
    output = run_process([str(MUSESCORE), '-o', str(folder/'score.png'), '-r', str(dpi), str(xml)], cancel, timeout=60)
    # Write text.
    (folder/'renderer.log').write_text(output, encoding='utf8')
    # Order the entries for pages.
    pages = sorted(folder.glob('score-*.png'), key=lambda p: int(p.stem.rsplit('-', 1)[1]))
    # Handle the case where (folder / 'score.png').exists().
    if (folder/'score.png').exists():
        pages = [folder/'score.png']
    # Reject this input when no pages.
    if not pages:
        raise ValueError('后台排版失败；详情：'+str(folder/'renderer.log'))
    return pages


# Group the state and operations for score window.
class ScoreWindow(tk.Toplevel):
    # Set up the score window state and dependencies.
    def __init__(self, parent, document, folder):
        # Init on super().
        super().__init__(parent)
        # Title.
        self.title('Piano — 软件内多音轨总谱')
        # Geometry.
        self.geometry('980x820')
        # Pack.
        ttk.Label(self, text='当前谱对应编配事件快照；尚未核验为用户选定的模型改善成品。原钢琴/固定样例仅作组件验证。',
                  wraplength=920, foreground='#9c3500').pack(fill='x')
        # Use path to compute folder.
        self.folder = Path(folder)
        # Use queue on queue to compute results.
        self.results = queue.Queue()
        self.serial = 0
        self.worker = None
        # Use event on threading to compute cancel event.
        self.cancel_event = threading.Event()
        self.pending = None
        self.closed = False
        self.after_id = None
        self.part_id = None
        # Use string var on tk to compute source notice.
        self.source_notice = tk.StringVar(self)
        # Pack.
        ttk.Label(self, textvariable=self.source_notice, foreground='#9c3500', wraplength=920).pack(fill='x')
        # Pack.
        ttk.Label(self, text=PEDAL_NOTICE, wraplength=920).pack(fill='x')
        # Use combobox on ttk to compute part box.
        self.part_box = ttk.Combobox(self, state='readonly')
        # Pack on part box.
        self.part_box.pack(fill='x')
        # Bind on part box.
        self.part_box.bind('<<ComboboxSelected>>', self.select_part)
        self.photos = []
        # Use string var on tk to compute status.
        self.status = tk.StringVar(self)
        # Pack.
        ttk.Label(self, textvariable=self.status, wraplength=920).pack(fill='x')
        # Pack.
        ttk.Label(self, text='本地 MuseScore 3 后台排版 · 无上传/费用 · 严格网格不量化 · 吉他实音谱 · 版面声部为自动分配').pack()
        # Pack.
        ttk.Button(self, text='导出当前总谱 / 分谱 MusicXML', command=self.export).pack()
        # Prepare frame for this step.
        frame = ttk.Frame(self); frame.pack(fill='both', expand=True)
        # Prepare canvas for this step.
        self.canvas = tk.Canvas(frame, background='white')
        # Use scrollbar on ttk to compute y.
        y = ttk.Scrollbar(frame, orient='vertical', command=self.canvas.yview)
        # Use scrollbar on ttk to compute x.
        x = ttk.Scrollbar(frame, orient='horizontal', command=self.canvas.xview)
        # Configure on canvas.
        self.canvas.configure(yscrollcommand=y.set, xscrollcommand=x.set)
        # Pack on y.
        y.pack(side='right', fill='y'); x.pack(side='bottom', fill='x')
        # Pack on canvas.
        self.canvas.pack(fill='both', expand=True)
        # Set document.
        self.set_document(document)
        # Use after to compute after id.
        self.after_id = self.after(100, self.poll)

    # Set document.
    def set_document(self, document):
        self.serial += 1
        serial = self.serial
        # Set on cancel event.
        self.cancel_event.set()
        self.pending = None
        # Use deepcopy on copy to compute document.
        self.document = copy.deepcopy(document)
        # Use available parts to compute parts.
        parts = available_parts(document)
        # Combine the values for part ids.
        self.part_ids = [None] + [p[0] for p in parts]
        # Handle the case where self.part_id not in self.part_ids.
        if self.part_id not in self.part_ids: self.part_id = None
        # Combine the values for self.part_box['values'].
        self.part_box['values'] = ['总谱'] + [p[1] + ' [' + p[0] + ']' for p in parts]
        # Current on part box.
        self.part_box.current(self.part_ids.index(self.part_id))
        # Delete on canvas.
        self.canvas.delete('all'); self.photos = []
        if not document['source']['piece']['notes'] and not any(t['notes'] for t in document['tracks']):
            # Set on status.
            self.status.set('当前作品全曲无音符；不显示空乐器谱表。')
            return
        # Set on status.
        self.status.set('正在生成当前版本谱面…')
        self.pending = (serial, copy.deepcopy(document), self.part_id)

    # Select part.
    def select_part(self, _=None):
        self.part_id = self.part_ids[self.part_box.current()]
        # Set document.
        self.set_document(self.document)

    # Start pending.
    def start_pending(self):
        if self.closed or self.pending is None or (self.worker and self.worker.is_alive()):
            return
        serial, snapshot, part_id = self.pending
        self.pending = None
        # Use event on threading to compute cancel event.
        self.cancel_event = threading.Event()
        cancel = self.cancel_event
        # Divide to calculate folder.
        folder = self.folder / uuid.uuid4().hex
        results = self.results
        def work():
            try:
                # Use render score to compute result.
                result = render_score(snapshot, folder, cancel, part_id)
            except Exception as exc:
                # Normalize result to text.
                result = str(exc)
            # Put on results.
            results.put((serial, result))
        # Use thread on threading to compute worker.
        self.worker = threading.Thread(target=work, daemon=True)
        # Start on worker.
        self.worker.start()

    def destroy(self):
        self.closed = True
        self.serial += 1
        self.pending = None
        # Set on cancel event.
        self.cancel_event.set()
        # Handle the case where self.after_id.
        if self.after_id:
            # After cancel.
            self.after_cancel(self.after_id)
            self.after_id = None
        # Destroy on super().
        super().destroy()

    def poll(self):
        # Exit early when self.closed.
        if self.closed: return
        # Handle the case where self.after_id.
        if self.after_id:
            # After cancel.
            self.after_cancel(self.after_id)
            self.after_id = None
        # Start pending.
        self.start_pending()
        try:
            # Keep processing while True.
            while True:
                # Use get nowait on results to compute serial, result.
                serial, result = self.results.get_nowait()
                # Skip this entry when serial != self.serial.
                if serial != self.serial: continue
                # Handle the case where isinstance(result, str).
                if isinstance(result, str):
                    # Set on status.
                    self.status.set('当前版本未显示：'+result)
                    continue
                # Delete on canvas.
                self.canvas.delete('all'); self.photos = []
                try:
                    # Collect the selected entries as photos.
                    photos = [tk.PhotoImage(data=base64.b64encode(path.read_bytes()), master=self)
                              for path in result]
                except (OSError, tk.TclError) as exc:
                    # Set on status.
                    self.status.set('谱页读取失败；未显示不完整谱面：'+str(exc))
                    continue
                self.photos = photos
                y = 10
                # Process photo from photos.
                for photo in photos:
                    # Create image on canvas.
                    self.canvas.create_image(10, y, image=photo, anchor='nw')
                    # Accumulate y for this step.
                    y += photo.height()+15
                # Configure on canvas.
                self.canvas.configure(scrollregion=self.canvas.bbox('all'))
                # Set on status.
                self.status.set('当前版本 '+self.document['id']+' / '+str(self.document['revision'])+' · '+str(len(result))+' 页；音符来自保存版本，播放沿用原事件。')
        except queue.Empty:
            pass
        # Use after to compute after id.
        self.after_id = self.after(100, self.poll)

    # Export.
    def export(self):
        # Use asksaveasfilename on filedialog to compute path.
        path = filedialog.asksaveasfilename(parent=self, defaultextension='.musicxml', filetypes=[('MusicXML', '*.musicxml')])
        # Handle the case where path.
        if path:
            try:
                # Export score.
                export_score(self.document, path, self.part_id)
            except Exception as exc:
                # Showerror on messagebox.
                messagebox.showerror('总谱导出', str(exc), parent=self)
