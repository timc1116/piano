"""Interactive piano roll with safe, versioned edit callbacks."""
from copy import deepcopy
import math
import tkinter as tk
from tkinter import ttk

from .analysis import note_name
from .protection import protected_ids
from .ui_theme import COLORS, rounded_rectangle_points


def selected_notes(notes, start, end, low=0, high=127):
    return [n['id'] for n in notes if n['start'] < end and n['end'] > start and low <= n['pitch'] <= high]


def piece_position(kind, position_ms, excerpt_start, recording_offset):
    return position_ms / 1000 + (excerpt_start if kind == 'midi' else -recording_offset)


class PianoRoll(ttk.Frame):
    def __init__(self, parent, on_select, on_edit=None, on_context=None):
        super().__init__(parent)
        self.on_select = on_select
        self.on_edit = on_edit
        self.on_context = on_context
        self.piece = None
        self.left, self.right = 0., 1.
        self.low, self.high = 48, 84
        self.selected = set()
        self.selection = None
        self.cursor = None
        self.drag = None
        self.rects = {}
        self.velocity_rects = {}
        bar = ttk.Frame(self)
        bar.pack(fill='x')
        for title, call in [('放大', lambda: self.zoom(.5)), ('缩小', lambda: self.zoom(2)),
                            ('全曲视野', self.fit), ('←', lambda: self.pan(-.5)), ('→', lambda: self.pan(.5))]:
            ttk.Button(bar, text=title, command=call, width=9).pack(side='left', padx=2)
        self.info = ttk.Label(bar, text='拖动音符改音高/位置；拖动力度条改力度；右键精确编辑')
        self.info.pack(side='left', padx=6)
        self.canvas = tk.Canvas(self, background=COLORS['canvas'], highlightthickness=0, height=260)
        self.canvas.pack(fill='both', expand=True)
        self.velocity = tk.Canvas(self, background=COLORS['canvas'], highlightthickness=0, height=78)
        self.velocity.pack(fill='x')
        self.canvas.bind('<Configure>', lambda _: self.draw())
        self.canvas.bind('<ButtonPress-1>', self.press)
        self.canvas.bind('<B1-Motion>', self.motion)
        self.canvas.bind('<ButtonRelease-1>', self.release)
        self.canvas.bind('<Button-3>', self.context)
        self.canvas.bind('<MouseWheel>', lambda e: self.zoom(.8 if e.delta > 0 else 1.25))
        self.velocity.bind('<Configure>', lambda _: self.draw())
        self.velocity.bind('<ButtonPress-1>', self.velocity_press)
        self.velocity.bind('<B1-Motion>', self.velocity_motion)
        self.velocity.bind('<ButtonRelease-1>', self.velocity_release)
        self.velocity.bind('<Button-3>', self.velocity_context)

    def destroy(self):
        # Tk destroys child widgets, but Python attributes still retain them.
        # canvas.master points back here; on_select retains the review window.
        # Release both cycles on the UI thread, before a worker can collect them.
        self.on_select = None
        self.on_edit = None
        self.on_context = None
        super().destroy()
        self.canvas = None
        self.velocity = None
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
            c.create_rectangle(x0, y-row/2, x1, y+row/2,
                               fill=COLORS['key_black'] if black else COLORS['key_white'],
                               outline=COLORS['grid'])
            c.create_rectangle(0, y-row/2, x0-3, y+row/2,
                               fill='#202a36' if black else '#1b2430',
                               outline=COLORS['grid'])
            if row >= 10 or p % 12 == 0:
                c.create_text(x0-7, y, text=note_name(p), anchor='e',
                              fill=COLORS['foreground'] if black else COLORS['muted'],
                              font=('Segoe UI', 12))
        span = self.right-self.left
        step = 10**math.floor(math.log10(max(span/8, .001)))
        while span/step > 10:
            step *= 2
        t = math.ceil(self.left/step)*step
        while t <= self.right+1e-9:
            x, _ = self.xy(t, self.low)
            c.create_line(x, y0, x, y1, fill=COLORS['grid'])
            c.create_text(x, 16, text='%.2f s' % t, fill=COLORS['muted'],
                          font=('Consolas', 12))
            t += step
        if self.selection:
            a, b = self.selection
            a, b = max(a, self.left), min(b, self.right)
            if a < b:
                xa, _ = self.xy(a, self.low)
                xb, _ = self.xy(b, self.low)
                c.create_rectangle(xa, y0, xb, y1, fill='#263e49',
                                   stipple='gray50', outline=COLORS['accent'])
        locks = protected_ids(self.piece)
        for n in self.piece['notes']:
            if not (n['start'] < self.right and n['end'] > self.left and self.low <= n['pitch'] <= self.high):
                continue
            xa, y = self.xy(max(self.left, n['start']), n['pitch'])
            xb, _ = self.xy(min(self.right, n['end']), n['pitch'])
            box = (xa, y-row*.39, min(x1, max(xa+2, xb)), y+row*.39)
            self.rects[n['id']] = box
            color = (COLORS['note_selected'] if n['id'] in self.selected else
                     COLORS['note_locked'] if n['id'] in locks else COLORS['note'])
            radius = min(5, (box[3] - box[1]) / 2, (box[2] - box[0]) / 2)
            c.create_polygon(
                *rounded_rectangle_points(*box, radius, steps=4), fill=color,
                outline=COLORS['foreground'] if n['id'] in self.selected else color,
                width=2 if n['id'] in self.selected else 1)
        self.draw_velocity()
        self.draw_cursor()

    def draw_velocity(self):
        c = self.velocity
        c.delete('all')
        self.velocity_rects = {}
        if not self.piece:
            return
        width, height = max(61, c.winfo_width()-8), max(30, c.winfo_height()-6)
        c.create_text(6, 6, text='VELOCITY', anchor='nw', fill=COLORS['muted'],
                      font=('Segoe UI Semibold', 11))
        c.create_line(60, 4, 60, height, fill=COLORS['grid'])
        for value in (32, 64, 96, 127):
            y = height - value / 127 * (height-7)
            c.create_line(60, y, width, y, fill=COLORS['grid'])
            c.create_text(55, y, text=str(value), anchor='e', fill=COLORS['muted'],
                          font=('Consolas', 11))
        x0, _, x1, _ = self.bounds()
        visible_width = x1-x0
        for n in self.piece['notes']:
            if not (n['start'] < self.right and n['end'] > self.left):
                continue
            xa = x0 + (max(self.left, n['start'])-self.left)/(self.right-self.left)*visible_width
            xb = x0 + (min(self.right, n['end'])-self.left)/(self.right-self.left)*visible_width
            top = height - n['velocity']/127*(height-7)
            box = (xa, top, min(x1, max(xa+3, xb)), height)
            self.velocity_rects[n['id']] = box
            color = COLORS['note_selected'] if n['id'] in self.selected else '#657c94'
            radius = min(4, (box[3] - box[1]) / 2, (box[2] - box[0]) / 2)
            c.create_polygon(*rounded_rectangle_points(*box, radius, steps=4),
                             fill=color, outline=color)

    @staticmethod
    def _hit(rects, x, y):
        return [ident for ident, (a, b, c, d) in rects.items() if a <= x <= c and b <= y <= d]

    def _choose_hit(self, hits):
        current = next(iter(self.selected)) if len(self.selected) == 1 else None
        return hits[(hits.index(current)+1) % len(hits)] if current in hits else hits[-1]

    def _note(self, ident):
        return next(n for n in self.piece['notes'] if n['id'] == ident)

    def _select_note(self, ident):
        note = self._note(ident)
        interval = (note['start'], min(note['end'], self.piece['duration_seconds']))
        self.select([ident], interval)
        self.on_select([ident], interval)

    def _submit(self, ident, changes, reason):
        if not self.on_edit:
            return
        note = self._note(ident)
        actual = {key: value for key, value in changes.items() if note[key] != value}
        if actual:
            self.on_edit(ident, actual, reason)

    def set_cursor(self, seconds):
        self.cursor = seconds
        self.draw_cursor()

    def draw_cursor(self):
        self.canvas.delete('cursor')
        if self.cursor is not None and self.left <= self.cursor <= self.right:
            x, _ = self.xy(self.cursor, self.low)
            _, y0, _, y1 = self.bounds()
            self.canvas.create_line(x, y0, x, y1, fill='#e77988', width=2, tags='cursor')

    def press(self, event):
        x0, y0, x1, y1 = self.bounds()
        if x0 <= event.x <= x1 and y0 <= event.y <= y1:
            hits = self._hit(self.rects, event.x, event.y)
            if hits and self.on_edit:
                ident = self._choose_hit(hits)
                self._select_note(ident)
                self.drag = dict(kind='note', ident=ident, origin=(event.x, event.y),
                                 note=deepcopy(self._note(ident)))
            else:
                self.drag = dict(kind='region', origin=(event.x, event.y))

    def motion(self, event):
        if self.drag:
            self.canvas.delete('drag')
            ox, oy = self.drag['origin']
            if self.drag['kind'] == 'note':
                box = self.rects[self.drag['ident']]
                dx, dy = event.x-ox, event.y-oy
                self.canvas.create_rectangle(box[0]+dx, box[1]+dy, box[2]+dx, box[3]+dy,
                                             outline=COLORS['note_selected'], width=2, tags='drag')
            else:
                self.canvas.create_rectangle(ox, oy, event.x, event.y,
                                             outline=COLORS['note_selected'],
                                             width=2, tags='drag')

    def release(self, event):
        if not self.drag or not self.piece:
            return
        drag, self.drag = self.drag, None
        origin = drag['origin']
        self.canvas.delete('drag')
        if drag['kind'] == 'note':
            if abs(event.x-origin[0])+abs(event.y-origin[1]) < 5:
                return
            note = drag['note']
            x0, y0, x1, y1 = self.bounds()
            seconds_per_pixel = (self.right-self.left)/(x1-x0)
            row = (y1-y0)/(self.high-self.low+1)
            duration = note['end']-note['start']
            start = min(max(0., note['start']+(event.x-origin[0])*seconds_per_pixel),
                        max(0., self.piece['duration_seconds']-duration))
            pitch = min(127, max(0, note['pitch']+round((origin[1]-event.y)/row)))
            self._submit(drag['ident'], {'pitch': pitch, 'start': start, 'end': start+duration},
                         '钢琴卷帘拖动音高/位置')
            return
        if abs(event.x-origin[0])+abs(event.y-origin[1]) < 5:
            hits = self._hit(self.rects, event.x, event.y)
            if not hits:
                self.select([], None)
                self.on_select([], None)
                return
            # Repeated clicks cycle overlapping notes rather than hiding a track.
            ident = self._choose_hit(hits)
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

    def context(self, event):
        hits = self._hit(self.rects, event.x, event.y)
        if hits and self.on_context:
            ident = self._choose_hit(hits)
            self._select_note(ident)
            self.on_context(ident)

    def velocity_press(self, event):
        hits = self._hit(self.velocity_rects, event.x, event.y)
        if hits and self.on_edit:
            ident = self._choose_hit(hits)
            self._select_note(ident)
            self.drag = dict(kind='velocity', ident=ident, origin=(event.x, event.y),
                             note=deepcopy(self._note(ident)))

    def velocity_motion(self, event):
        if not self.drag or self.drag['kind'] != 'velocity':
            return
        self.velocity.delete('drag')
        height = max(30, self.velocity.winfo_height()-6)
        value = min(127, max(1, round((height-min(height, max(4, event.y)))/(height-7)*127)))
        box = self.velocity_rects[self.drag['ident']]
        top = height-value/127*(height-7)
        self.velocity.create_rectangle(box[0], top, box[2], height,
                                       outline=COLORS['note_selected'],
                                       width=2, tags='drag')

    def velocity_release(self, event):
        if not self.drag or self.drag['kind'] != 'velocity':
            return
        drag, self.drag = self.drag, None
        self.velocity.delete('drag')
        if abs(event.x-drag['origin'][0])+abs(event.y-drag['origin'][1]) < 5:
            return
        height = max(30, self.velocity.winfo_height()-6)
        value = min(127, max(1, round((height-min(height, max(4, event.y)))/(height-7)*127)))
        self._submit(drag['ident'], {'velocity': value}, '钢琴卷帘拖动力度')

    def velocity_context(self, event):
        hits = self._hit(self.velocity_rects, event.x, event.y)
        if hits and self.on_context:
            ident = self._choose_hit(hits)
            self._select_note(ident)
            self.on_context(ident)
