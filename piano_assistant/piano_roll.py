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


# Group the state and operations for piano roll.
class PianoRoll(ttk.Frame):
    # Set up the piano roll state and dependencies.
    def __init__(self, parent, on_select, on_edit=None, on_context=None):
        # Init on super().
        super().__init__(parent)
        self.on_select = on_select
        self.on_edit = on_edit
        self.on_context = on_context
        self.piece = None
        self.left, self.right = 0., 1.
        self.low, self.high = 48, 84
        # Snapshot selected as a set.
        self.selected = set()
        self.selection = None
        self.cursor = None
        self.drag = None
        # Start an empty mapping for rects.
        self.rects = {}
        self.velocity_rects = {}
        # Use frame on ttk to compute bar.
        bar = ttk.Frame(self)
        # Pack on bar.
        bar.pack(fill='x')
        # Process each title, call.
        for title, call in [('放大', lambda: self.zoom(.5)), ('缩小', lambda: self.zoom(2)),
                            ('全曲视野', self.fit), ('←', lambda: self.pan(-.5)), ('→', lambda: self.pan(.5))]:
            # Pack.
            ttk.Button(bar, text=title, command=call, width=9).pack(side='left', padx=2)
        # Use label on ttk to compute info.
        self.info = ttk.Label(bar, text='拖动音符改音高/位置；拖动力度条改力度；右键精确编辑')
        # Pack on info.
        self.info.pack(side='left', padx=6)
        # Prepare canvas for this step.
        self.canvas = tk.Canvas(self, background=COLORS['canvas'], highlightthickness=0, height=260)
        # Pack on canvas.
        self.canvas.pack(fill='both', expand=True)
        # Use canvas on tk to compute velocity.
        self.velocity = tk.Canvas(self, background=COLORS['canvas'], highlightthickness=0, height=78)
        # Pack on velocity.
        self.velocity.pack(fill='x')
        # Bind on canvas.
        self.canvas.bind('<Configure>', lambda _: self.draw())
        # Bind on canvas.
        self.canvas.bind('<ButtonPress-1>', self.press)
        # Bind on canvas.
        self.canvas.bind('<B1-Motion>', self.motion)
        # Bind on canvas.
        self.canvas.bind('<ButtonRelease-1>', self.release)
        # Bind on canvas.
        self.canvas.bind('<Button-3>', self.context)
        # Bind on canvas.
        self.canvas.bind('<MouseWheel>', lambda e: self.zoom(.8 if e.delta > 0 else 1.25))
        # Bind on velocity.
        self.velocity.bind('<Configure>', lambda _: self.draw())
        # Bind on velocity.
        self.velocity.bind('<ButtonPress-1>', self.velocity_press)
        # Bind on velocity.
        self.velocity.bind('<B1-Motion>', self.velocity_motion)
        # Bind on velocity.
        self.velocity.bind('<ButtonRelease-1>', self.velocity_release)
        # Bind on velocity.
        self.velocity.bind('<Button-3>', self.velocity_context)

    def destroy(self):
        # Tk destroys child widgets, but Python attributes still retain them.
        # canvas.master points back here; on_select retains the review window.
        # Release both cycles on the UI thread, before a worker can collect them.
        self.on_select = None
        self.on_edit = None
        self.on_context = None
        # Destroy on super().
        super().destroy()
        self.canvas = None
        self.velocity = None
        self.info = None

    def bounds(self):
        return 60., 25., max(61., self.canvas.winfo_width()-8.), max(26., self.canvas.winfo_height()-8.)

    def xy(self, seconds, pitch):
        # Use bounds to compute x0, y0, x1, y1.
        x0, y0, x1, y1 = self.bounds()
        return x0 + (seconds-self.left)/(self.right-self.left)*(x1-x0), y0 + (self.high-pitch+.5)/(self.high-self.low+1)*(y1-y0)

    def data(self, x, y):
        # Use bounds to compute x0, y0, x1, y1.
        x0, y0, x1, y1 = self.bounds()
        # Combine the values for seconds.
        seconds = self.left + (min(x1, max(x0, x))-x0)/(x1-x0)*(self.right-self.left)
        # Subtract to find pitch.
        pitch = self.high - int((min(y1-.001, max(y0, y))-y0)/(y1-y0)*(self.high-self.low+1))
        return seconds, min(self.high, max(self.low, pitch))

    # Set piece.
    def set_piece(self, piece):
        changed = self.piece is None or self.piece['piece_id'] != piece['piece_id']
        self.piece = piece
        # Snapshot selected as a set.
        self.selected = set()
        self.selection = None
        self.cursor = None
        # Handle the case where changed.
        if changed:
            # Fit.
            self.fit()
        else:
            # Draw.
            self.draw()

    # Fit.
    def fit(self):
        # Exit early when not self.piece.
        if not self.piece:
            return
        # Assemble the tuple for left, right.
        self.left, self.right = 0., max(.001, self.piece['duration_seconds'])
        pitches = [n['pitch'] for n in self.piece['notes']] or [60, 72]
        self.low, self.high = max(0, min(pitches)-2), min(127, max(pitches)+2)
        # Draw.
        self.draw()

    def zoom(self, factor):
        # Exit early when not self.piece.
        if not self.piece:
            return
        # Choose center based on self.selection.
        center = sum(self.selection)/2 if self.selection else (self.left+self.right)/2
        # Take the smallest value for span.
        span = min(max(.05, (self.right-self.left)*factor), max(.001, self.piece['duration_seconds']))
        # Take the largest value for left.
        self.left = max(0, min(self.piece['duration_seconds']-span, center-span/2))
        # Combine the values for right.
        self.right = self.left+span
        # Draw.
        self.draw()

    def pan(self, fraction):
        # Handle the case where self.piece.
        if self.piece:
            # Subtract to find span.
            span = self.right-self.left
            # Take the largest value for left.
            self.left = max(0, min(self.piece['duration_seconds']-span, self.left+span*fraction))
            # Combine the values for right.
            self.right = self.left+span
            # Draw.
            self.draw()

    # Select.
    def select(self, ids, interval=None):
        # Snapshot selected as a set.
        self.selected = set(ids)
        self.selection = interval
        # Draw.
        self.draw()

    # Show interval.
    def show_interval(self, start, end):
        self.left, self.right = start, end
        # Draw.
        self.draw()

    # Draw.
    def draw(self):
        c = self.canvas
        # Delete on c.
        c.delete('all')
        self.rects = {}
        # Exit early when not self.piece.
        if not self.piece:
            return
        # Use bounds to compute x0, y0, x1, y1.
        x0, y0, x1, y1 = self.bounds()
        # Divide to calculate row.
        row = (y1-y0)/(self.high-self.low+1)
        # Process p from range(self.low, self.high + 1).
        for p in range(self.low, self.high+1):
            # Use xy to compute , y.
            _, y = self.xy(self.left, p)
            # Evaluate the condition for black.
            black = p % 12 in (1, 3, 6, 8, 10)
            # Create rectangle on c.
            c.create_rectangle(x0, y-row/2, x1, y+row/2,
                               fill=COLORS['key_black'] if black else COLORS['key_white'],
                               outline=COLORS['grid'])
            # Create rectangle on c.
            c.create_rectangle(0, y-row/2, x0-3, y+row/2,
                               fill='#202a36' if black else '#1b2430',
                               outline=COLORS['grid'])
            # Handle the case where row >= 10 or p % 12 == 0.
            if row >= 10 or p % 12 == 0:
                # Create text on c.
                c.create_text(x0-7, y, text=note_name(p), anchor='e',
                              fill=COLORS['foreground'] if black else COLORS['muted'],
                              font=('Segoe UI', 12))
        # Subtract to find span.
        span = self.right-self.left
        # Compute step.
        step = 10**math.floor(math.log10(max(span/8, .001)))
        # Keep processing while span / step > 10.
        while span/step > 10:
            step *= 2
        # Scale the value for t.
        t = math.ceil(self.left/step)*step
        # Keep processing while t <= self.right + 1e-09.
        while t <= self.right+1e-9:
            # Use xy to compute x, .
            x, _ = self.xy(t, self.low)
            # Create line on c.
            c.create_line(x, y0, x, y1, fill=COLORS['grid'])
            # Create text on c.
            c.create_text(x, 16, text='%.2f s' % t, fill=COLORS['muted'],
                          font=('Consolas', 12))
            t += step
        # Handle the case where self.selection.
        if self.selection:
            a, b = self.selection
            a, b = max(a, self.left), min(b, self.right)
            # Handle the case where a < b.
            if a < b:
                # Use xy to compute xa, .
                xa, _ = self.xy(a, self.low)
                # Use xy to compute xb, .
                xb, _ = self.xy(b, self.low)
                # Create rectangle on c.
                c.create_rectangle(xa, y0, xb, y1, fill='#263e49',
                                   stipple='gray50', outline=COLORS['accent'])
        # Use protected ids to compute locks.
        locks = protected_ids(self.piece)
        # Process n from self.piece['notes'].
        for n in self.piece['notes']:
            if not (n['start'] < self.right and n['end'] > self.left and self.low <= n['pitch'] <= self.high):
                continue
            # Use xy to compute xa, y.
            xa, y = self.xy(max(self.left, n['start']), n['pitch'])
            # Use xy to compute xb, .
            xb, _ = self.xy(min(self.right, n['end']), n['pitch'])
            box = (xa, y-row*.39, min(x1, max(xa+2, xb)), y+row*.39)
            self.rects[n['id']] = box
            # Choose color based on n['id'] in self.selected.
            color = (COLORS['note_selected'] if n['id'] in self.selected else
                     COLORS['note_locked'] if n['id'] in locks else COLORS['note'])
            # Take the smallest value for radius.
            radius = min(5, (box[3] - box[1]) / 2, (box[2] - box[0]) / 2)
            # Create polygon on c.
            c.create_polygon(
                *rounded_rectangle_points(*box, radius, steps=4), fill=color,
                outline=COLORS['foreground'] if n['id'] in self.selected else color,
                width=2 if n['id'] in self.selected else 1)
        # Draw velocity.
        self.draw_velocity()
        # Draw cursor.
        self.draw_cursor()

    # Draw velocity.
    def draw_velocity(self):
        c = self.velocity
        # Delete on c.
        c.delete('all')
        self.velocity_rects = {}
        # Exit early when not self.piece.
        if not self.piece:
            return
        width, height = max(61, c.winfo_width()-8), max(30, c.winfo_height()-6)
        # Create text on c.
        c.create_text(6, 6, text='VELOCITY', anchor='nw', fill=COLORS['muted'],
                      font=('Segoe UI Semibold', 11))
        # Create line on c.
        c.create_line(60, 4, 60, height, fill=COLORS['grid'])
        # Process value from (32, 64, 96, 127).
        for value in (32, 64, 96, 127):
            # Subtract to find y.
            y = height - value / 127 * (height-7)
            # Create line on c.
            c.create_line(60, y, width, y, fill=COLORS['grid'])
            # Create text on c.
            c.create_text(55, y, text=str(value), anchor='e', fill=COLORS['muted'],
                          font=('Consolas', 11))
        # Use bounds to compute x0, , x1, .
        x0, _, x1, _ = self.bounds()
        # Subtract to find visible width.
        visible_width = x1-x0
        # Process n from self.piece['notes'].
        for n in self.piece['notes']:
            # Skip this entry when not (n['start'] < self.right and n['end'] > self.left).
            if not (n['start'] < self.right and n['end'] > self.left):
                continue
            # Combine the values for xa.
            xa = x0 + (max(self.left, n['start'])-self.left)/(self.right-self.left)*visible_width
            # Combine the values for xb.
            xb = x0 + (min(self.right, n['end'])-self.left)/(self.right-self.left)*visible_width
            # Subtract to find top.
            top = height - n['velocity']/127*(height-7)
            box = (xa, top, min(x1, max(xa+3, xb)), height)
            self.velocity_rects[n['id']] = box
            # Choose color based on n['id'] in self.selected.
            color = COLORS['note_selected'] if n['id'] in self.selected else '#657c94'
            # Take the smallest value for radius.
            radius = min(4, (box[3] - box[1]) / 2, (box[2] - box[0]) / 2)
            # Create polygon on c.
            c.create_polygon(*rounded_rectangle_points(*box, radius, steps=4),
                             fill=color, outline=color)

    @staticmethod
    def _hit(rects, x, y):
        return [ident for ident, (a, b, c, d) in rects.items() if a <= x <= c and b <= y <= d]

    # Choose hit.
    def _choose_hit(self, hits):
        # Choose current based on len(self.selected) == 1.
        current = next(iter(self.selected)) if len(self.selected) == 1 else None
        return hits[(hits.index(current)+1) % len(hits)] if current in hits else hits[-1]

    def _note(self, ident):
        return next(n for n in self.piece['notes'] if n['id'] == ident)

    # Select note.
    def _select_note(self, ident):
        # Use note to compute note.
        note = self._note(ident)
        interval = (note['start'], min(note['end'], self.piece['duration_seconds']))
        # Select.
        self.select([ident], interval)
        # On select.
        self.on_select([ident], interval)

    # Submit.
    def _submit(self, ident, changes, reason):
        # Exit early when not self.on_edit.
        if not self.on_edit:
            return
        # Use note to compute note.
        note = self._note(ident)
        # Index the selected entries as actual.
        actual = {key: value for key, value in changes.items() if note[key] != value}
        # Handle the case where actual.
        if actual:
            # On edit.
            self.on_edit(ident, actual, reason)

    # Set cursor.
    def set_cursor(self, seconds):
        self.cursor = seconds
        # Draw cursor.
        self.draw_cursor()

    # Draw cursor.
    def draw_cursor(self):
        # Delete on canvas.
        self.canvas.delete('cursor')
        if self.cursor is not None and self.left <= self.cursor <= self.right:
            # Use xy to compute x, .
            x, _ = self.xy(self.cursor, self.low)
            # Use bounds to compute , y0, , y1.
            _, y0, _, y1 = self.bounds()
            # Create line on canvas.
            self.canvas.create_line(x, y0, x, y1, fill='#e77988', width=2, tags='cursor')

    def press(self, event):
        # Use bounds to compute x0, y0, x1, y1.
        x0, y0, x1, y1 = self.bounds()
        # Handle the case where x0 <= event.x <= x1 and y0 <= event.y <= y1.
        if x0 <= event.x <= x1 and y0 <= event.y <= y1:
            # Use hit to compute hits.
            hits = self._hit(self.rects, event.x, event.y)
            # Handle the case where hits and self.on_edit.
            if hits and self.on_edit:
                # Use choose hit to compute ident.
                ident = self._choose_hit(hits)
                # Select note.
                self._select_note(ident)
                # Snapshot drag as a dict.
                self.drag = dict(kind='note', ident=ident, origin=(event.x, event.y),
                                 note=deepcopy(self._note(ident)))
            else:
                # Snapshot drag as a dict.
                self.drag = dict(kind='region', origin=(event.x, event.y))

    def motion(self, event):
        # Handle the case where self.drag.
        if self.drag:
            # Delete on canvas.
            self.canvas.delete('drag')
            ox, oy = self.drag['origin']
            # Handle the case where self.drag['kind'] == 'note'.
            if self.drag['kind'] == 'note':
                box = self.rects[self.drag['ident']]
                dx, dy = event.x-ox, event.y-oy
                # Create rectangle on canvas.
                self.canvas.create_rectangle(box[0]+dx, box[1]+dy, box[2]+dx, box[3]+dy,
                                             outline=COLORS['note_selected'], width=2, tags='drag')
            else:
                # Create rectangle on canvas.
                self.canvas.create_rectangle(ox, oy, event.x, event.y,
                                             outline=COLORS['note_selected'],
                                             width=2, tags='drag')

    def release(self, event):
        # Exit early when not self.drag or not self.piece.
        if not self.drag or not self.piece:
            return
        # Assemble the tuple for drag, drag.
        drag, self.drag = self.drag, None
        origin = drag['origin']
        # Delete on canvas.
        self.canvas.delete('drag')
        # Handle the case where drag['kind'] == 'note'.
        if drag['kind'] == 'note':
            # Exit early when abs(event.x - origin[0]) + abs(event.y - origin[1]) < 5.
            if abs(event.x-origin[0])+abs(event.y-origin[1]) < 5:
                return
            # Read note from drag['note'].
            note = drag['note']
            # Use bounds to compute x0, y0, x1, y1.
            x0, y0, x1, y1 = self.bounds()
            # Divide to calculate seconds per pixel.
            seconds_per_pixel = (self.right-self.left)/(x1-x0)
            # Divide to calculate row.
            row = (y1-y0)/(self.high-self.low+1)
            # Subtract to find duration.
            duration = note['end']-note['start']
            # Take the smallest value for start.
            start = min(max(0., note['start']+(event.x-origin[0])*seconds_per_pixel),
                        max(0., self.piece['duration_seconds']-duration))
            # Take the smallest value for pitch.
            pitch = min(127, max(0, note['pitch']+round((origin[1]-event.y)/row)))
            # Submit.
            self._submit(drag['ident'], {'pitch': pitch, 'start': start, 'end': start+duration},
                         '钢琴卷帘拖动音高/位置')
            return
        # Handle the case where abs(event.x - origin[0]) + abs(event.y - origin[1]) < 5.
        if abs(event.x-origin[0])+abs(event.y-origin[1]) < 5:
            # Use hit to compute hits.
            hits = self._hit(self.rects, event.x, event.y)
            # Handle the case where no hits.
            if not hits:
                # Select.
                self.select([], None)
                # On select.
                self.on_select([], None)
                return
            # Repeated clicks cycle overlapping notes rather than hiding a track.
            ident = self._choose_hit(hits)
            # Use next to compute n.
            n = next(n for n in self.piece['notes'] if n['id'] == ident)
            interval, ids = (n['start'], min(n['end'], self.piece['duration_seconds'])), [ident]
        else:
            # Use data to compute a, p.
            a, p = self.data(*origin)
            # Use data to compute b, q.
            b, q = self.data(event.x, event.y)
            # Order the entries for a, b.
            a, b = sorted((a,b))
            # Exit early when b - a < 0.001.
            if b-a < .001:
                return
            interval = (a,b)
            # Use selected notes to compute ids.
            ids = selected_notes(self.piece['notes'], a,b,min(p,q),max(p,q))
        # Select.
        self.select(ids, interval)
        # On select.
        self.on_select(ids, interval)

    def context(self, event):
        # Use hit to compute hits.
        hits = self._hit(self.rects, event.x, event.y)
        # Handle the case where hits and self.on_context.
        if hits and self.on_context:
            # Use choose hit to compute ident.
            ident = self._choose_hit(hits)
            # Select note.
            self._select_note(ident)
            # On context.
            self.on_context(ident)

    def velocity_press(self, event):
        # Use hit to compute hits.
        hits = self._hit(self.velocity_rects, event.x, event.y)
        # Handle the case where hits and self.on_edit.
        if hits and self.on_edit:
            # Use choose hit to compute ident.
            ident = self._choose_hit(hits)
            # Select note.
            self._select_note(ident)
            # Snapshot drag as a dict.
            self.drag = dict(kind='velocity', ident=ident, origin=(event.x, event.y),
                             note=deepcopy(self._note(ident)))

    def velocity_motion(self, event):
        # Exit early when not self.drag or self.drag['kind'] != 'velocity'.
        if not self.drag or self.drag['kind'] != 'velocity':
            return
        # Delete on velocity.
        self.velocity.delete('drag')
        # Take the largest value for height.
        height = max(30, self.velocity.winfo_height()-6)
        # Take the smallest value for value.
        value = min(127, max(1, round((height-min(height, max(4, event.y)))/(height-7)*127)))
        box = self.velocity_rects[self.drag['ident']]
        # Subtract to find top.
        top = height-value/127*(height-7)
        # Create rectangle on velocity.
        self.velocity.create_rectangle(box[0], top, box[2], height,
                                       outline=COLORS['note_selected'],
                                       width=2, tags='drag')

    def velocity_release(self, event):
        # Exit early when not self.drag or self.drag['kind'] != 'velocity'.
        if not self.drag or self.drag['kind'] != 'velocity':
            return
        drag, self.drag = self.drag, None
        # Delete on velocity.
        self.velocity.delete('drag')
        if abs(event.x-drag['origin'][0])+abs(event.y-drag['origin'][1]) < 5:
            return
        # Take the largest value for height.
        height = max(30, self.velocity.winfo_height()-6)
        # Take the smallest value for value.
        value = min(127, max(1, round((height-min(height, max(4, event.y)))/(height-7)*127)))
        # Submit.
        self._submit(drag['ident'], {'velocity': value}, '钢琴卷帘拖动力度')

    def velocity_context(self, event):
        # Use hit to compute hits.
        hits = self._hit(self.velocity_rects, event.x, event.y)
        # Handle the case where hits and self.on_context.
        if hits and self.on_context:
            # Use choose hit to compute ident.
            ident = self._choose_hit(hits)
            # Select note.
            self._select_note(ident)
            # On context.
            self.on_context(ident)
