"""Shared visual theme and lightweight rounded controls for Muse."""
import base64
import math
import struct
import zlib
import tkinter as tk
from tkinter import ttk


COLORS = {
    'background': '#11161e',
    'sidebar': '#0d1219',
    'surface': '#171e28',
    'field': '#202a36',
    'field_hover': '#293543',
    'foreground': '#f1f5f9',
    'muted': '#a7b3c2',
    'subtle': '#718094',
    'border': '#2b3542',
    'accent': '#72dfcb',
    'primary': '#5969ef',
    'primary_hover': '#6a79f6',
    'primary_pressed': '#4655d8',
    'primary_disabled': '#343d67',
    'canvas': '#141a23',
    'key_white': '#19212c',
    'key_black': '#171e28',
    'note': '#5bd6c3',
    'note_selected': '#f3bd65',
    'note_locked': '#728399',
    'grid': '#293342',
}


def _png_chunk(kind, data):
    payload = kind + data
    return struct.pack('!I', len(data)) + payload + struct.pack('!I', zlib.crc32(payload) & 0xffffffff)


def _rounded_photo(root, fill, edge, size=48, radius=23, outside=COLORS['background']):
    def rgb(value):
        return tuple(int(value[index:index + 2], 16) for index in (1, 3, 5))

    fill_rgb, edge_rgb, outside_rgb = rgb(fill), rgb(edge), rgb(outside)
    pixels = []
    samples = 4
    for y in range(size):
        row = bytearray((0,))
        for x in range(size):
            fill_count = edge_count = 0
            for sy in range(samples):
                for sx in range(samples):
                    px = x + (sx + .5) / samples
                    py = y + (sy + .5) / samples
                    qx = min(size - radius, max(radius, px))
                    qy = min(size - radius, max(radius, py))
                    distance = math.hypot(px - qx, py - qy) - radius
                    if distance <= 0:
                        if distance >= -1.15:
                            edge_count += 1
                        else:
                            fill_count += 1
            count = fill_count + edge_count
            if count:
                alpha = round(255 * count / (samples * samples))
                color = tuple(
                    round((fill_rgb[channel] * fill_count +
                           edge_rgb[channel] * edge_count) / count)
                    for channel in range(3))
                row.extend((*color, alpha))
            else:
                row.extend((*outside_rgb, 255))
        pixels.append(bytes(row))
    png = (b'\x89PNG\r\n\x1a\n' +
           _png_chunk(b'IHDR', struct.pack('!2I5B', size, size, 8, 6, 0, 0, 0)) +
           _png_chunk(b'IDAT', zlib.compress(b''.join(pixels), 6)) +
           _png_chunk(b'IEND', b''))
    return tk.PhotoImage(master=root, data=base64.b64encode(png).decode('ascii'), format='png')


def rounded_rectangle_points(x1, y1, x2, y2, radius, steps=6):
    radius = max(0, min(radius, (x2 - x1) / 2, (y2 - y1) / 2))
    corners = (
        (x2 - radius, y1 + radius, -90, 0),
        (x2 - radius, y2 - radius, 0, 90),
        (x1 + radius, y2 - radius, 90, 180),
        (x1 + radius, y1 + radius, 180, 270),
    )
    points = []
    for cx, cy, start, end in corners:
        for index in range(steps + 1):
            angle = math.radians(start + (end - start) * index / steps)
            points.extend((cx + radius * math.cos(angle), cy + radius * math.sin(angle)))
    return points


class DropZone(tk.Canvas):
    """A rounded, resize-aware file drop target with a live status caption."""
    def __init__(self, master, textvariable, height=116):
        super().__init__(master, height=height, background=COLORS['background'],
                         highlightthickness=0, bd=0)
        self.textvariable = textvariable
        self._surface = self.create_polygon(
            0, 0, 0, 0, fill=COLORS['field'], outline=COLORS['border'], width=1,
            tags='drop-zone')
        self._shaft = self.create_line(
            0, 0, 0, 0, fill=COLORS['accent'], width=3, capstyle='round',
            arrow=tk.LAST, arrowshape=(8, 10, 5), tags='drop-zone')
        self._caption = self.create_text(
            0, 0, text=textvariable.get(), fill=COLORS['muted'],
            font=('Segoe UI', 12), justify='center', tags='drop-zone')
        self._trace_id = textvariable.trace_add('write', self._update_caption)
        self.bind('<Configure>', self._resize, add='+')

    def _resize(self, event):
        width, height = max(1, event.width), max(1, event.height)
        self.coords(self._surface, *rounded_rectangle_points(
            4, 4, width - 4, height - 4, 18))
        center = width / 2
        self.coords(self._shaft, center, 47, center, 25)
        self.coords(self._caption, center, min(height - 25, 82))
        self.itemconfigure(self._caption, width=max(100, width - 56))

    def _update_caption(self, *_):
        if self.winfo_exists():
            self.itemconfigure(self._caption, text=self.textvariable.get())

    def destroy(self):
        try:
            self.textvariable.trace_remove('write', self._trace_id)
        except tk.TclError:
            pass
        super().destroy()


def _button_layout(element):
    return [(element, {
        'sticky': 'nsew',
        'children': [('Button.focus', {
            'sticky': 'nsew',
            'children': [('Button.padding', {
                'sticky': 'nsew',
                'children': [('Button.label', {'sticky': 'nsew'})],
            })],
        })],
    })]


def _install_button_element(root, style, style_name, element_name, colors,
                            outside=COLORS['background']):
    normal, hover, pressed, disabled = colors
    normal_photo = _rounded_photo(root, normal, COLORS['border'], outside=outside)
    hover_photo = _rounded_photo(root, hover, COLORS['border'], outside=outside)
    pressed_photo = _rounded_photo(root, pressed, COLORS['border'], outside=outside)
    disabled_photo = _rounded_photo(root, disabled, COLORS['border'], outside=outside)
    root._muse_style_images.extend((normal_photo, hover_photo, pressed_photo, disabled_photo))
    style.element_create(
        element_name, 'image', normal_photo,
        ('pressed', pressed_photo), ('active', hover_photo), ('disabled', disabled_photo),
        border=(23, 23, 23, 23), sticky='nsew')
    style.layout(style_name, _button_layout(element_name))


def configure_muse_style(root):
    """Apply Muse's shared palette, point-sized type, and rounded control elements."""
    colors = COLORS
    root.configure(background=colors['background'])
    if not hasattr(root, '_muse_style_images'):
        root._muse_style_images = []
    style = ttk.Style(root)
    if 'clam' in style.theme_names():
        style.theme_use('clam')

    _install_button_element(
        root, style, 'TButton', 'Muse.Button.border',
        (colors['field'], colors['field_hover'], '#18212b', '#1b222d'))
    _install_button_element(
        root, style, 'Muse.Accent.TButton', 'Muse.Accent.border',
        (colors['primary'], colors['primary_hover'], colors['primary_pressed'],
         colors['primary_disabled']))
    _install_button_element(
        root, style, 'Muse.Nav.TButton', 'Muse.Nav.border',
        (colors['sidebar'], '#1b2532', '#17212c', colors['sidebar']),
        outside=colors['sidebar'])
    _install_button_element(
        root, style, 'Muse.NavActive.TButton', 'Muse.NavActive.border',
        ('#253b45', '#314c57', '#20343d', '#253b45'),
        outside=colors['sidebar'])

    entry_normal = _rounded_photo(root, colors['field'], colors['border'])
    entry_focus = _rounded_photo(root, '#222d3a', colors['accent'])
    entry_disabled = _rounded_photo(root, '#171e28', '#202a36')
    root._muse_style_images.extend((entry_normal, entry_focus, entry_disabled))
    style.element_create(
        'Muse.Entry.field', 'image', entry_normal,
        ('focus', entry_focus), ('disabled', entry_disabled),
        border=(18, 18, 18, 18), sticky='nsew')
    style.layout('TEntry', [('Muse.Entry.field', {
        'sticky': 'nsew',
        'children': [('Entry.padding', {
            'sticky': 'nsew',
            'children': [('Entry.textarea', {'sticky': 'nsew'})],
        })],
    })])
    combo_normal = _rounded_photo(root, colors['field'], colors['border'])
    combo_focus = _rounded_photo(root, '#222d3a', colors['accent'])
    root._muse_style_images.extend((combo_normal, combo_focus))
    style.element_create(
        'Muse.Combobox.field', 'image', combo_normal,
        ('focus', combo_focus), border=(18, 18, 18, 18), sticky='nsew')
    combo_layout = style.layout('TCombobox')
    for index, (element, options) in enumerate(combo_layout):
        if element == 'Combobox.field':
            combo_layout[index] = ('Muse.Combobox.field', options)
            break
    style.layout('TCombobox', combo_layout)

    body_font = ('Segoe UI', 14)
    metric_font = ('Consolas', 12)
    style.configure('.', font=body_font)
    style.configure('TFrame', background=colors['background'])
    style.configure('Muse.Sidebar.TFrame', background=colors['sidebar'])
    style.configure('TLabel', background=colors['background'], foreground=colors['foreground'])
    style.configure('Muse.Muted.TLabel', background=colors['background'], foreground=colors['muted'])
    style.configure('Muse.SidebarHeading.TLabel', background=colors['sidebar'],
                    foreground=colors['subtle'], font=('Segoe UI Semibold', 11))
    style.configure('Muse.Section.TLabel', background=colors['background'],
                    foreground=colors['foreground'], font=('Segoe UI Semibold', 16))
    style.configure('Muse.Micro.TLabel', background=colors['background'],
                    foreground=colors['muted'], font=('Segoe UI Semibold', 11))
    style.configure('Muse.Drop.TLabel', background=colors['field'],
                    foreground=colors['muted'], font=('Segoe UI', 12))
    style.configure('TButton', background=colors['background'], foreground=colors['foreground'],
                    padding=(18, 10), borderwidth=0, relief='flat', font=body_font)
    style.map('TButton', foreground=[('disabled', '#8995a5')])
    style.configure('Muse.Accent.TButton', background=colors['background'],
                    foreground='#ffffff', padding=(20, 11), borderwidth=0,
                    relief='flat', font=('Segoe UI Semibold', 14))
    style.map('Muse.Accent.TButton', foreground=[('disabled', '#c4c9e8')])
    style.configure('Muse.Nav.TButton', background=colors['sidebar'],
                    foreground='#bac5d2', anchor='w', justify='left',
                    padding=(14, 11), borderwidth=0, relief='flat',
                    font=('Segoe UI Semibold', 13))
    style.map('Muse.Nav.TButton', foreground=[('active', colors['foreground'])])
    style.configure('Muse.NavActive.TButton', background=colors['sidebar'],
                    foreground='#f1fffb', anchor='w', justify='left',
                    padding=(14, 11), borderwidth=0, relief='flat',
                    font=('Segoe UI Semibold', 13))
    style.configure('TEntry', background=colors['background'], fieldbackground=colors['field'],
                    foreground=colors['foreground'], insertcolor=colors['foreground'],
                    padding=(14, 10), borderwidth=0, relief='flat', font=body_font)
    style.configure('Muse.Metric.TEntry', background=colors['background'],
                    fieldbackground=colors['field'],
                    foreground=colors['foreground'], insertcolor=colors['foreground'],
                    padding=(14, 10), borderwidth=0, relief='flat', font=metric_font)
    style.configure('TCombobox', background=colors['background'],
                    fieldbackground=colors['field'],
                    foreground=colors['foreground'], arrowcolor=colors['muted'],
                    padding=(12, 9), borderwidth=0, relief='flat', font=body_font)
    style.configure('Muse.Metric.TCombobox', background=colors['background'],
                    fieldbackground=colors['field'],
                    foreground=colors['foreground'], arrowcolor=colors['muted'],
                    padding=(12, 9), borderwidth=0, relief='flat', font=metric_font)
    style.map('TCombobox', fieldbackground=[('readonly', colors['field'])],
              foreground=[('readonly', colors['foreground'])])
    style.configure('TCheckbutton', background=colors['background'],
                    foreground=colors['foreground'], padding=(6, 5))
    style.map('TCheckbutton', background=[('active', colors['background'])])
    style.configure('TLabelframe', background=colors['background'],
                    foreground=colors['foreground'], bordercolor=colors['background'],
                    borderwidth=0, relief='flat', padding=(18, 14))
    style.configure('TLabelframe.Label', background=colors['background'],
                    foreground=colors['accent'], font=('Segoe UI Semibold', 16))
    style.configure('TNotebook', background=colors['background'], borderwidth=0)
    style.configure('TNotebook.Tab', background=colors['surface'],
                    foreground=colors['muted'], padding=(16, 10))
    style.map('TNotebook.Tab', background=[('selected', colors['field'])],
              foreground=[('selected', colors['foreground'])])
    style.layout('Muse.Hidden.TNotebook', style.layout('TNotebook'))
    style.configure('Muse.Hidden.TNotebook.Tab', padding=0)
    style.layout('Muse.Hidden.TNotebook.Tab', [])
    style.configure('Treeview', background=colors['surface'],
                    fieldbackground=colors['surface'], foreground=colors['foreground'],
                    rowheight=44, borderwidth=0, font=body_font)
    style.configure('Treeview.Heading', background=colors['field'],
                    foreground=colors['foreground'], padding=(12, 10),
                    font=('Segoe UI Semibold', 12))
    style.map('Treeview', background=[('selected', '#31545d')],
              foreground=[('selected', '#ffffff')])
    style.configure('TProgressbar', background=colors['accent'],
                    troughcolor=colors['field'], borderwidth=0)
    return style
