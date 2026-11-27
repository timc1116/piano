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
    # Combine the values for payload.
    payload = kind + data
    return struct.pack('!I', len(data)) + payload + struct.pack('!I', zlib.crc32(payload) & 0xffffffff)


def _rounded_photo(root, fill, edge, size=48, radius=23, outside=COLORS['background']):
    def rgb(value):
        return tuple(int(value[index:index + 2], 16) for index in (1, 3, 5))

    fill_rgb, edge_rgb, outside_rgb = rgb(fill), rgb(edge), rgb(outside)
    pixels = []
    samples = 4
    # Process y from range(size).
    for y in range(size):
        # Use bytearray to compute row.
        row = bytearray((0,))
        # Process x from range(size).
        for x in range(size):
            fill_count = edge_count = 0
            # Process sy from range(samples).
            for sy in range(samples):
                # Process sx from range(samples).
                for sx in range(samples):
                    # Combine the values for px.
                    px = x + (sx + .5) / samples
                    # Combine the values for py.
                    py = y + (sy + .5) / samples
                    # Take the smallest value for qx.
                    qx = min(size - radius, max(radius, px))
                    # Take the smallest value for qy.
                    qy = min(size - radius, max(radius, py))
                    # Subtract to find distance.
                    distance = math.hypot(px - qx, py - qy) - radius
                    # Handle the case where distance <= 0.
                    if distance <= 0:
                        # Handle the case where distance >= -1.15.
                        if distance >= -1.15:
                            edge_count += 1
                        else:
                            fill_count += 1
            # Combine the values for count.
            count = fill_count + edge_count
            # Handle the case where count.
            if count:
                # Round the computed alpha.
                alpha = round(255 * count / (samples * samples))
                # Snapshot color as a tuple.
                color = tuple(
                    round((fill_rgb[channel] * fill_count +
                           edge_rgb[channel] * edge_count) / count)
                    for channel in range(3))
                # Merge these entries into row.
                row.extend((*color, alpha))
            else:
                # Merge these entries into row.
                row.extend((*outside_rgb, 255))
        # Collect bytes(row) in pixels.
        pixels.append(bytes(row))
    # Combine the values for png.
    png = (b'\x89PNG\r\n\x1a\n' +
           _png_chunk(b'IHDR', struct.pack('!2I5B', size, size, 8, 6, 0, 0, 0)) +
           _png_chunk(b'IDAT', zlib.compress(b''.join(pixels), 6)) +
           _png_chunk(b'IEND', b''))
    return tk.PhotoImage(master=root, data=base64.b64encode(png).decode('ascii'), format='png')


def rounded_rectangle_points(x1, y1, x2, y2, radius, steps=6):
    # Take the largest value for radius.
    radius = max(0, min(radius, (x2 - x1) / 2, (y2 - y1) / 2))
    corners = (
        (x2 - radius, y1 + radius, -90, 0),
        (x2 - radius, y2 - radius, 0, 90),
        (x1 + radius, y2 - radius, 90, 180),
        (x1 + radius, y1 + radius, 180, 270),
    )
    points = []
    # Process cx, cy, start, end from corners.
    for cx, cy, start, end in corners:
        # Process index from range(steps + 1).
        for index in range(steps + 1):
            # Use radians on math to compute angle.
            angle = math.radians(start + (end - start) * index / steps)
            # Merge these entries into points.
            points.extend((cx + radius * math.cos(angle), cy + radius * math.sin(angle)))
    return points


# Group the state and operations for drop zone.
class DropZone(tk.Canvas):
    """A rounded, resize-aware file drop target with a live status caption."""
    # Set up the drop zone state and dependencies.
    def __init__(self, master, textvariable, height=116):
        # Init on super().
        super().__init__(master, height=height, background=COLORS['background'],
                         highlightthickness=0, bd=0)
        self.textvariable = textvariable
        # Use create polygon to compute surface.
        self._surface = self.create_polygon(
            0, 0, 0, 0, fill=COLORS['field'], outline=COLORS['border'], width=1,
            tags='drop-zone')
        # Use create line to compute shaft.
        self._shaft = self.create_line(
            0, 0, 0, 0, fill=COLORS['accent'], width=3, capstyle='round',
            arrow=tk.LAST, arrowshape=(8, 10, 5), tags='drop-zone')
        # Use create text to compute caption.
        self._caption = self.create_text(
            0, 0, text=textvariable.get(), fill=COLORS['muted'],
            font=('Segoe UI', 12), justify='center', tags='drop-zone')
        # Use trace add on textvariable to compute trace id.
        self._trace_id = textvariable.trace_add('write', self._update_caption)
        # Bind.
        self.bind('<Configure>', self._resize, add='+')

    def _resize(self, event):
        # Assemble the tuple for width, height.
        width, height = max(1, event.width), max(1, event.height)
        # Coords.
        self.coords(self._surface, *rounded_rectangle_points(
            4, 4, width - 4, height - 4, 18))
        # Divide to calculate center.
        center = width / 2
        # Coords.
        self.coords(self._shaft, center, 47, center, 25)
        # Coords.
        self.coords(self._caption, center, min(height - 25, 82))
        # Itemconfigure.
        self.itemconfigure(self._caption, width=max(100, width - 56))

    # Update caption.
    def _update_caption(self, *_):
        # Handle the case where self.winfo_exists().
        if self.winfo_exists():
            # Itemconfigure.
            self.itemconfigure(self._caption, text=self.textvariable.get())

    def destroy(self):
        try:
            # Trace remove on textvariable.
            self.textvariable.trace_remove('write', self._trace_id)
        except tk.TclError:
            pass
        # Destroy on super().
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


# Install button element.
def _install_button_element(root, style, style_name, element_name, colors,
                            outside=COLORS['background']):
    normal, hover, pressed, disabled = colors
    # Use rounded photo to compute normal photo.
    normal_photo = _rounded_photo(root, normal, COLORS['border'], outside=outside)
    # Use rounded photo to compute hover photo.
    hover_photo = _rounded_photo(root, hover, COLORS['border'], outside=outside)
    # Use rounded photo to compute pressed photo.
    pressed_photo = _rounded_photo(root, pressed, COLORS['border'], outside=outside)
    # Use rounded photo to compute disabled photo.
    disabled_photo = _rounded_photo(root, disabled, COLORS['border'], outside=outside)
    # Merge these entries into muse style images.
    root._muse_style_images.extend((normal_photo, hover_photo, pressed_photo, disabled_photo))
    # Element create on style.
    style.element_create(
        element_name, 'image', normal_photo,
        ('pressed', pressed_photo), ('active', hover_photo), ('disabled', disabled_photo),
        border=(23, 23, 23, 23), sticky='nsew')
    # Layout on style.
    style.layout(style_name, _button_layout(element_name))


# Configure muse style.
def configure_muse_style(root):
    """Apply Muse's shared palette, point-sized type, and rounded control elements."""
    colors = COLORS
    # Configure on root.
    root.configure(background=colors['background'])
    # Handle the case where not hasattr(root, '_muse_style_images').
    if not hasattr(root, '_muse_style_images'):
        root._muse_style_images = []
    # Prepare style for this step.
    style = ttk.Style(root)
    # Handle the case where 'clam' in style.theme_names().
    if 'clam' in style.theme_names():
        # Theme use on style.
        style.theme_use('clam')

    # Install button element.
    _install_button_element(
        root, style, 'TButton', 'Muse.Button.border',
        (colors['field'], colors['field_hover'], '#18212b', '#1b222d'))
    # Install button element.
    _install_button_element(
        root, style, 'Muse.Accent.TButton', 'Muse.Accent.border',
        (colors['primary'], colors['primary_hover'], colors['primary_pressed'],
         colors['primary_disabled']))
    # Install button element.
    _install_button_element(
        root, style, 'Muse.Nav.TButton', 'Muse.Nav.border',
        (colors['sidebar'], '#1b2532', '#17212c', colors['sidebar']),
        outside=colors['sidebar'])
    # Install button element.
    _install_button_element(
        root, style, 'Muse.NavActive.TButton', 'Muse.NavActive.border',
        ('#253b45', '#314c57', '#20343d', '#253b45'),
        outside=colors['sidebar'])

    # Use rounded photo to compute entry normal.
    entry_normal = _rounded_photo(root, colors['field'], colors['border'])
    # Use rounded photo to compute entry focus.
    entry_focus = _rounded_photo(root, '#222d3a', colors['accent'])
    # Use rounded photo to compute entry disabled.
    entry_disabled = _rounded_photo(root, '#171e28', '#202a36')
    # Merge these entries into muse style images.
    root._muse_style_images.extend((entry_normal, entry_focus, entry_disabled))
    # Element create on style.
    style.element_create(
        'Muse.Entry.field', 'image', entry_normal,
        ('focus', entry_focus), ('disabled', entry_disabled),
        border=(18, 18, 18, 18), sticky='nsew')
    # Layout on style.
    style.layout('TEntry', [('Muse.Entry.field', {
        'sticky': 'nsew',
        'children': [('Entry.padding', {
            'sticky': 'nsew',
            'children': [('Entry.textarea', {'sticky': 'nsew'})],
        })],
    })])
    # Use rounded photo to compute combo normal.
    combo_normal = _rounded_photo(root, colors['field'], colors['border'])
    # Use rounded photo to compute combo focus.
    combo_focus = _rounded_photo(root, '#222d3a', colors['accent'])
    # Merge these entries into muse style images.
    root._muse_style_images.extend((combo_normal, combo_focus))
    # Element create on style.
    style.element_create(
        'Muse.Combobox.field', 'image', combo_normal,
        ('focus', combo_focus), border=(18, 18, 18, 18), sticky='nsew')
    # Use layout on style to compute combo layout.
    combo_layout = style.layout('TCombobox')
    # Process index, element, options from enumerate(combo_layout).
    for index, (element, options) in enumerate(combo_layout):
        # Handle the case where element == 'Combobox.field'.
        if element == 'Combobox.field':
            # Assemble the tuple for combo_layout[index].
            combo_layout[index] = ('Muse.Combobox.field', options)
            break
    # Layout on style.
    style.layout('TCombobox', combo_layout)

    body_font = ('Segoe UI', 14)
    metric_font = ('Consolas', 12)
    # Configure on style.
    style.configure('.', font=body_font)
    # Configure on style.
    style.configure('TFrame', background=colors['background'])
    # Configure on style.
    style.configure('Muse.Sidebar.TFrame', background=colors['sidebar'])
    # Configure on style.
    style.configure('TLabel', background=colors['background'], foreground=colors['foreground'])
    # Configure on style.
    style.configure('Muse.Muted.TLabel', background=colors['background'], foreground=colors['muted'])
    # Configure on style.
    style.configure('Muse.SidebarHeading.TLabel', background=colors['sidebar'],
                    foreground=colors['subtle'], font=('Segoe UI Semibold', 11))
    # Configure on style.
    style.configure('Muse.Section.TLabel', background=colors['background'],
                    foreground=colors['foreground'], font=('Segoe UI Semibold', 16))
    # Configure on style.
    style.configure('Muse.Micro.TLabel', background=colors['background'],
                    foreground=colors['muted'], font=('Segoe UI Semibold', 11))
    # Configure on style.
    style.configure('Muse.Drop.TLabel', background=colors['field'],
                    foreground=colors['muted'], font=('Segoe UI', 12))
    # Configure on style.
    style.configure('TButton', background=colors['background'], foreground=colors['foreground'],
                    padding=(18, 10), borderwidth=0, relief='flat', font=body_font)
    # Map on style.
    style.map('TButton', foreground=[('disabled', '#8995a5')])
    # Configure on style.
    style.configure('Muse.Accent.TButton', background=colors['background'],
                    foreground='#ffffff', padding=(20, 11), borderwidth=0,
                    relief='flat', font=('Segoe UI Semibold', 14))
    # Map on style.
    style.map('Muse.Accent.TButton', foreground=[('disabled', '#c4c9e8')])
    # Configure on style.
    style.configure('Muse.Nav.TButton', background=colors['sidebar'],
                    foreground='#bac5d2', anchor='w', justify='left',
                    padding=(14, 11), borderwidth=0, relief='flat',
                    font=('Segoe UI Semibold', 13))
    # Map on style.
    style.map('Muse.Nav.TButton', foreground=[('active', colors['foreground'])])
    # Configure on style.
    style.configure('Muse.NavActive.TButton', background=colors['sidebar'],
                    foreground='#f1fffb', anchor='w', justify='left',
                    padding=(14, 11), borderwidth=0, relief='flat',
                    font=('Segoe UI Semibold', 13))
    # Configure on style.
    style.configure('TEntry', background=colors['background'], fieldbackground=colors['field'],
                    foreground=colors['foreground'], insertcolor=colors['foreground'],
                    padding=(14, 10), borderwidth=0, relief='flat', font=body_font)
    # Configure on style.
    style.configure('Muse.Metric.TEntry', background=colors['background'],
                    fieldbackground=colors['field'],
                    foreground=colors['foreground'], insertcolor=colors['foreground'],
                    padding=(14, 10), borderwidth=0, relief='flat', font=metric_font)
    # Configure on style.
    style.configure('TCombobox', background=colors['background'],
                    fieldbackground=colors['field'],
                    foreground=colors['foreground'], arrowcolor=colors['muted'],
                    padding=(12, 9), borderwidth=0, relief='flat', font=body_font)
    # Configure on style.
    style.configure('Muse.Metric.TCombobox', background=colors['background'],
                    fieldbackground=colors['field'],
                    foreground=colors['foreground'], arrowcolor=colors['muted'],
                    padding=(12, 9), borderwidth=0, relief='flat', font=metric_font)
    # Map on style.
    style.map('TCombobox', fieldbackground=[('readonly', colors['field'])],
              foreground=[('readonly', colors['foreground'])])
    # Configure on style.
    style.configure('TCheckbutton', background=colors['background'],
                    foreground=colors['foreground'], padding=(6, 5))
    # Map on style.
    style.map('TCheckbutton', background=[('active', colors['background'])])
    # Configure on style.
    style.configure('TLabelframe', background=colors['background'],
                    foreground=colors['foreground'], bordercolor=colors['background'],
                    borderwidth=0, relief='flat', padding=(18, 14))
    # Configure on style.
    style.configure('TLabelframe.Label', background=colors['background'],
                    foreground=colors['accent'], font=('Segoe UI Semibold', 16))
    # Configure on style.
    style.configure('TNotebook', background=colors['background'], borderwidth=0)
    # Configure on style.
    style.configure('TNotebook.Tab', background=colors['surface'],
                    foreground=colors['muted'], padding=(16, 10))
    # Map on style.
    style.map('TNotebook.Tab', background=[('selected', colors['field'])],
              foreground=[('selected', colors['foreground'])])
    # Layout on style.
    style.layout('Muse.Hidden.TNotebook', style.layout('TNotebook'))
    # Configure on style.
    style.configure('Muse.Hidden.TNotebook.Tab', padding=0)
    # Layout on style.
    style.layout('Muse.Hidden.TNotebook.Tab', [])
    # Configure on style.
    style.configure('Treeview', background=colors['surface'],
                    fieldbackground=colors['surface'], foreground=colors['foreground'],
                    rowheight=44, borderwidth=0, font=body_font)
    # Configure on style.
    style.configure('Treeview.Heading', background=colors['field'],
                    foreground=colors['foreground'], padding=(12, 10),
                    font=('Segoe UI Semibold', 12))
    # Map on style.
    style.map('Treeview', background=[('selected', '#31545d')],
              foreground=[('selected', '#ffffff')])
    # Configure on style.
    style.configure('TProgressbar', background=colors['accent'],
                    troughcolor=colors['field'], borderwidth=0)
    return style
