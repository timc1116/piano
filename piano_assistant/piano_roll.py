"""Read-only piano roll: seconds, note picking and rectangular selection."""
import math
import tkinter as tk
from tkinter import ttk

from .analysis import note_name
from .protection import protected_ids


def selected_notes(notes, start, end, low=0, high=127):
    return [n['id'] for n in notes if n['start'] < end and n['end'] > start and low <= n['pitch'] <= high]


def piece_position(kind, position_ms, excerpt_start, recording_offset):
    return position_ms / 1000 + (excerpt_start if kind == 'midi' else -recording_offset)


class PianoRoll(ttk.Frame):
    def __init__(self, parent, on_select):
        super().__init__(parent)
        self.on_select = on_select
        self.piece = None
        self.left, self.right = 0., 1.
        self.low, self.high = 48, 84
        self.selected = set()
        self.selection = None
        self.cursor = None
        self.drag = None
        self.rects = {}
        bar = ttk.Frame(self)
        bar.pack(fill='x')
        for title, call in [('放大', lambda: self.zoom(.5)), ('缩小', lambda: self.zoom(2)),
                            ('全曲视野', self.fit), ('←', lambda: self.pan(-.5)), ('→', lambda: self.pan(.5))]:
            ttk.Button(bar, text=title, command=call, width=9).pack(side='left', padx=2)
        self.info = ttk.Label(bar, text='点击音符；拖框选片段（空白处也可标记漏音）')
        self.info.pack(side='left', padx=6)
        self.canvas = tk.Canvas(self, background='#f6f8fa', highlightthickness=0, height=170)
        self.canvas.pack(fill='both', expand=True)
        self.canvas.bind('<Configure>', lambda _: self.draw())
        self.canvas.bind('<ButtonPress-1>', self.press)
        self.canvas.bind('<B1-Motion>', self.motion)
        self.canvas.bind('<ButtonRelease-1>', self.release)
        self.canvas.bind('<MouseWheel>', lambda e: self.zoom(.8 if e.delta > 0 else 1.25))

    def destroy(self):
        # Tk destroys child widgets, but Python attributes still retain them.
        # canvas.master points back here; on_select retains the review window.
        # Release both cycles on the UI thread, before a worker can collect them.
        self.on_select = None
        super().destroy()
        self.canvas = None
        self.info = None

    def bounds(self):
        return 60., 25., max(61., self.canvas.winfo_width()-8.), max(26., self.canvas.winfo_height()-8.)

    def xy(self, seconds, pitch):
        x0, y0, x1, y1 = self.bounds()
        return x0 + (seconds-self.left)/(self.right-self.left)*(x1-x0), y0 + (self.high-pitch+.5)/(self.high-self.low+1)*(y1-y0)

    def data(self, x, y):
        x0, y0, x1, y1 = self.bounds()
        seconds = self.left + (min(x1, max(x0, x))-x0)/(x1-x0)*(self.right-self.left)
        pitch = self.high - int((min(y1-.001, max(y0, y))-y0)/(y1-y0)*(self.high-self.low+1))
        return seconds, min(self.high, max(self.low, pitch))

    def set_piece(self, piece):
        changed = self.piece is None or self.piece['piece_id'] != piece['piece_id']
        self.piece = piece
        self.selected = set()
        self.selection = None
        self.cursor = None
        if changed:
            self.fit()
        else:
            self.draw()

    def fit(self):
        if not self.piece:
            return
        self.left, self.right = 0., max(.001, self.piece['duration_seconds'])
        pitches = [n['pitch'] for n in self.piece['notes']] or [60, 72]
        self.low, self.high = max(0, min(pitches)-2), min(127, max(pitches)+2)
        self.draw()

    def zoom(self, factor):
        if not self.piece:
            return
        center = sum(self.selection)/2 if self.selection else (self.left+self.right)/2
        span = min(max(.05, (self.right-self.left)*factor), max(.001, self.piece['duration_seconds']))
        self.left = max(0, min(self.piece['duration_seconds']-span, center-span/2))
        self.right = self.left+span
        self.draw()

    def pan(self, fraction):
        if self.piece:
            span = self.right-self.left
            self.left = max(0, min(self.piece['duration_seconds']-span, self.left+span*fraction))
            self.right = self.left+span
            self.draw()

    def select(self, ids, interval=None):
        self.selected = set(ids)
        self.selection = interval
        self.draw()

    def show_interval(self, start, end):
        self.left, self.right = start, end
        self.draw()

    def draw(self):
        c = self.canvas
        c.delete('all')
        self.rects = {}
        if not self.piece:
            return
        x0, y0, x1, y1 = self.bounds()
        row = (y1-y0)/(self.high-self.low+1)
        for p in range(self.low, self.high+1):
            _, y = self.xy(self.left, p)
            black = p % 12 in (1, 3, 6, 8, 10)
            c.create_rectangle(x0, y-row/2, x1, y+row/2, fill='#e9edf2' if black else '#fafbfc', outline='#dde3ea')
            c.create_rectangle(0, y-row/2, x0-3, y+row/2, fill='#344154' if black else '#ffffff', outline='#d6dce4')
            if row >= 10 or p % 12 == 0:
                c.create_text(x0-7, y, text=note_name(p), anchor='e', fill='white' if black else '#344154', font=('Segoe UI', 8))
        span = self.right-self.left
        step = 10**math.floor(math.log10(max(span/8, .001)))
        while span/step > 10:
            step *= 2
        t = math.ceil(self.left/step)*step
        while t <= self.right+1e-9:
            x, _ = self.xy(t, self.low)
            c.create_line(x, y0, x, y1, fill='#cfd7e1')
            c.create_text(x, 12, text='%.2f s' % t, fill='#526173', font=('Segoe UI', 8))
            t += step
        if self.selection:
            a, b = self.selection
            a, b = max(a, self.left), min(b, self.right)
            if a < b:
                xa, _ = self.xy(a, self.low)
                xb, _ = self.xy(b, self.low)
                c.create_rectangle(xa, y0, xb, y1, fill='#d7eaff', stipple='gray50', outline='#76a9db')
        locks = protected_ids(self.piece)
        for n in self.piece['notes']:
            if not (n['start'] < self.right and n['end'] > self.left and self.low <= n['pitch'] <= self.high):
                continue
            xa, y = self.xy(max(self.left, n['start']), n['pitch'])
            xb, _ = self.xy(min(self.right, n['end']), n['pitch'])
            box = (xa, y-row*.39, min(x1, max(xa+2, xb)), y+row*.39)
            self.rects[n['id']] = box
            color = '#e69b28' if n['id'] in self.selected else '#62758a' if n['id'] in locks else '#278b8b'
            c.create_rectangle(*box, fill=color, outline='#26384c' if n['id'] in locks else color, width=2 if n['id'] in self.selected else 1)
        self.draw_cursor()

    def set_cursor(self, seconds):
        self.cursor = seconds
        self.draw_cursor()

    def draw_cursor(self):
        self.canvas.delete('cursor')
        if self.cursor is not None and self.left <= self.cursor <= self.right:
            x, _ = self.xy(self.cursor, self.low)
            _, y0, _, y1 = self.bounds()
            self.canvas.create_line(x, y0, x, y1, fill='#d34848', width=2, tags='cursor')

    def press(self, event):
        x0, y0, x1, y1 = self.bounds()
        if x0 <= event.x <= x1 and y0 <= event.y <= y1:
            self.drag = (event.x, event.y)

    def motion(self, event):
        if self.drag:
            self.canvas.delete('drag')
            self.canvas.create_rectangle(*self.drag, event.x, event.y, outline='#cf8523', width=2, tags='drag')

    def release(self, event):
        if not self.drag or not self.piece:
            return
        origin, self.drag = self.drag, None
        self.canvas.delete('drag')
        if abs(event.x-origin[0])+abs(event.y-origin[1]) < 5:
            hits = [ident for ident, (a,b,c,d) in self.rects.items() if a <= event.x <= c and b <= event.y <= d]
            if not hits:
                self.select([], None)
                self.on_select([], None)
                return
            # Repeated clicks cycle overlapping notes rather than hiding a track.
            current = next(iter(self.selected)) if len(self.selected) == 1 else None
            ident = hits[(hits.index(current)+1) % len(hits)] if current in hits else hits[-1]
            n = next(n for n in self.piece['notes'] if n['id'] == ident)
            interval, ids = (n['start'], min(n['end'], self.piece['duration_seconds'])), [ident]
        else:
            a, p = self.data(*origin)
            b, q = self.data(event.x, event.y)
            a, b = sorted((a,b))
            if b-a < .001:
                return
            interval = (a,b)
            ids = selected_notes(self.piece['notes'], a,b,min(p,q),max(p,q))
        self.select(ids, interval)
        self.on_select(ids, interval)
