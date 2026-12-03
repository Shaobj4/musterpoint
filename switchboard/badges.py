"""A small coloured badge for each tool, drawn here (no company logos)."""

import math

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
import cairo                                        # noqa: E402
from gi.repository import Gdk                       # noqa: E402

LOOK = {"claude": ("#c8643c", "star"), "codex": ("#16876b", "hex"), "opencode": ("#3c6fd0", "code")}
_made = {}


def badge(agent, size=18):
    """A square picture: an orange star (Claude), a green hexagon (Codex), blue angle
    brackets (OpenCode)."""
    if (agent, size) in _made:
        return _made[(agent, size)]
    colour, shape = LOOK.get(agent, ("#777777", ""))
    px = size * 2                                    # drawn at double size, then scaled: smooth
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, px, px)
    c = cairo.Context(surf)
    c.scale(px / 20, px / 20)
    r = 5
    for x, y, a in ((20 - r, r, -90), (20 - r, 20 - r, 0), (r, 20 - r, 90), (r, r, 180)):
        c.arc(x, y, r, math.radians(a), math.radians(a + 90))
    c.close_path()
    c.set_source_rgb(*(int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5)))
    c.fill()
    c.set_source_rgb(1, 1, 1)
    c.set_line_width(1.9)
    c.set_line_cap(cairo.LINE_CAP_ROUND)
    c.set_line_join(cairo.LINE_JOIN_ROUND)
    if shape == "star":
        for k in range(4):
            a = math.radians(45 * k)
            c.move_to(10 - 5.4 * math.cos(a), 10 - 5.4 * math.sin(a))
            c.line_to(10 + 5.4 * math.cos(a), 10 + 5.4 * math.sin(a))
    elif shape == "hex":
        for k in range(6):
            a = math.radians(60 * k - 90)
            (c.line_to if k else c.move_to)(10 + 5.6 * math.cos(a), 10 + 5.6 * math.sin(a))
        c.close_path()
    elif shape == "code":
        for pts in (((7.6, 6), (4, 10), (7.6, 14)), ((12.4, 6), (16, 10), (12.4, 14))):
            c.move_to(*pts[0])
            c.line_to(*pts[1])
            c.line_to(*pts[2])
    c.stroke()
    pb = Gdk.pixbuf_get_from_surface(surf, 0, 0, px, px).scale_simple(size, size, 2)
    _made[(agent, size)] = pb
    return pb
