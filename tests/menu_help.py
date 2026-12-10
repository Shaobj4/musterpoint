"""Every menu choice explains itself when you hover over it (9 Dec: Paul asked for it)."""
import os, sys, traceback

H = os.environ["HOME"]
assert H == os.environ["SB_TEST_HOME"]
sys.path.insert(0, os.environ["SB_CODE"])
sys.excepthook = lambda *a: (traceback.print_exception(*a), os._exit(4))
import musterpoint.gui as g
from gi.repository import GLib, Gtk
from musterpoint import core, help as helptext

g.live_sessions = lambda *a, **k: {}
core.live_sessions = g.live_sessions
w = g.Sessions()
w.set_accept_focus(False)
w.show_all()


def a():
    w.go_to(w.sessions[0]["id"])
    m = w.context_menu()
    top = [i for i in m.get_children() if isinstance(i, Gtk.MenuItem) and i.get_label()]
    bare = [i.get_label() for i in top if not i.get_submenu() and not i.get_tooltip_text()]
    assert not bare, ("right-click choices with no explanation", bare)
    assert len(top) > 15
    for layout in ("clean", "icons"):
        w.layout = layout
        pop = w.build_menu(w)
        btns = []

        def walk(x):
            if isinstance(x, Gtk.Button):
                btns.append(x)
            if isinstance(x, Gtk.Container):
                for k in x.get_children():
                    walk(k)
        walk(pop)
        named = [b for b in btns if b.get_tooltip_text()]
        assert len(named) >= len(w.menu_items()) - 1, (layout, len(named))
    for label, text in helptext.HELP.items():
        assert len(text.split()) >= 6 and text.endswith((".", ")")), (label, text)
    # and the box is easy to read in every theme: one solid rule, strong contrast
    from musterpoint.themes import THEMES, theme_css, contrast
    for name, t in THEMES.items():
        css = theme_css(t)
        assert css.count("tooltip, tooltip.background") == 1, name
        assert contrast(t["fg"], t["bg"]) >= 4.5, name
        prov = Gtk.CssProvider()
        prov.load_from_data(g.CSS + css.encode())     # one unknown word would drop the whole theme
    print("ALL PASSED")
    os._exit(0)


GLib.timeout_add(1500, a)
GLib.timeout_add_seconds(60, lambda: os._exit(3))
Gtk.main()
