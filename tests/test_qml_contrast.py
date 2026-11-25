
"""Contrast contracts for the Windows QML light/dark surface palette."""
import re
from pathlib import Path

PALETTE = (Path(__file__).resolve().parents[1] / "piano_assistant/qml/WorkspacePalette.qml").read_text("utf8")

def _pair(role):
    f = re.search(r"^\s*"+re.escape(role)+r': lightTheme \? "(#[a-fA-F0-9]+)" : "(#[a-fA-F0-9]+)"', PALETTE, re.M)
    assert f is not None, role
    return f.groups()

def _luma(colour):
    colour=colour.lstrip("#")
    if len(colour)==3:
        colour="".join(x * 2 for x in colour)
    srgb=[int(colour[i:i+2], 16)/255 for i in (0,2,4)]
    return sum(w*(x/12.92 if x<=.04045 else ((x+.055)/1.055)**2.4) for w,x in zip((.2126,.7152,.0722),srgb))

def ratio(fg,bg):
    lo,hi=sorted((_luma(fg),_luma(bg)))
    return (hi+.05)/(lo+.05)

def test_standard_roles_are_legible_on_real_basic_control_surfaces():
    pairs = [
      ("windowText","window"), ("windowText","base"), ("windowText","button"),
      ("windowText","light"), ("windowText","midlight"), ("windowText","mid"),
      ("highlightedText","highlight"), ("brightText","dark"),
      ("placeholderText","base"), ("placeholderText","window"), ("link","window"),
      ("disabled.buttonText","button"),
    ]
    for name, surface in pairs:
        for fg,bg in zip(_pair(name),_pair(surface)):
            assert ratio(fg,bg)>=4.5,(name,surface,fg,bg,ratio(fg,bg))

def test_highlight_stays_legible_at_pressed_checked_midpoint():
    # Basic Button blends a checked button's palette.dark with palette.mid while down.
    for ink,a,b in zip(_pair("brightText"),_pair("dark"),_pair("mid")):
        blend=lambda col:[int(col[n:n+2],16) for n in (1,3,5)]
        down="#"+"".join(format(round((x+y)/2),"02x") for x,y in zip(blend(a),blend(b)))
        assert ratio(ink,down)>=4.5,(ink,down,ratio(ink,down))
