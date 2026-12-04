import os, sys, json, traceback

H = os.environ["HOME"]
assert H == os.environ["SB_TEST_HOME"]
sys.path.insert(0, os.environ["SB_CODE"])
sys.excepthook = lambda *a: (traceback.print_exception(*a), os._exit(4))
from gi.repository import GLib
import switchboard.gui as g
from switchboard.themes import THEMES, contrast
from gi.repository import Gtk, Gdk

for n, t in THEMES.items():
    assert (
        min(contrast(t["fg"], t["bg"]), contrast(t["fg"], t["bg2"])) >= 4.5
        and min(
            contrast(t[k], t[b]) for k in ("dim", "green", "amber", "purple", "red") for b in ("bg", "bg2")
        )
        >= 2.8
    ), n
calls = []
for m in (
    "on_open",
    "on_next",
    "on_handover",
    "on_move",
    "on_bin",
    "show_bin",
    "on_reopen",
    "on_summarise_all",
    "on_pause_reboot",
    "show_appearance",
    "show_voice",
    "show_phone",
    "on_new",
):
    setattr(g.Sessions, m, (lambda m: lambda self, *a: calls.append(m))(m))
g.Sessions.on_remote = lambda self, on: calls.append("phone " + str(on))
w = g.Sessions()
w.set_accept_focus(False)
w.set_focus_on_map(False)
w.resize(1280, 780)
w.show_all()


def find(x, t, o):
    if isinstance(x, t):
        o.append(x)
    if isinstance(x, Gtk.MenuButton) and x.get_popover():
        find(x.get_popover(), t, o)
    if isinstance(x, Gtk.Container):
        x.forall(lambda k: find(k, t, o))
    return o


def labels(x):
    return [l.get_text() for l in find(x, Gtk.Label, [])]


def shot(n):
    win = w.get_window()
    Gdk.pixbuf_get_from_window(win, 0, 0, win.get_width(), win.get_height()).savev(
        H + "/" + n + ".png", "png", [], []
    )


def go():
    assert w.layout == "clean"
    w.show_small.set_active(True)
    w.auto_sum.set_active(False)
    sel = w.view.get_selection()
    sel.unselect_all()
    w.update_actions()
    assert not w.actions.get_reveal_child()
    sel.select_iter(w.sort[1].iter)
    assert w.actions.get_reveal_child() and w.act_count.get_text() == "1 selected"
    for lay in ("icons", "sidebar", "clean", "icons", "clean", "sidebar", "clean"):
        w.set_layout(lay)
        assert json.load(open(g.UI))["layout"] == lay
        assert (
            w.show_small.get_active()
            and not w.auto_sum.get_active()
            and len([t for t in w.toggles if t.get_parent()]) == len(w.toggles)
        ), lay
        everything = labels(w.header) + labels(w.side_tools)
        assert not any("Bin (" in x for x in everything)
        assert len(w.bin_imgs) == 1, (lay, len(w.bin_imgs))
        assert w.actions.get_reveal_child() == (lay != "icons") and w.side_tools.get_visible() == (
            lay == "sidebar"
        )
        w.update_bin_icon(True)
        assert w.bin_imgs[0].get_icon_name()[0] == "user-trash-full-symbolic"
        w.update_bin_icon(False)
        assert w.bin_imgs[0].get_icon_name()[0] == "user-trash-symbolic"
        del calls[:]
        root = w.side_tools if lay == "sidebar" else w.header
        for b in find(root, Gtk.Button, []):
            if (
                not isinstance(b, (Gtk.ToggleButton,))
                and b.get_style_context().has_class("sb-menurow")
                or b.get_style_context().has_class("sb-tile")
            ):
                b.emit("clicked")
        need = {
            "show_bin",
            "on_reopen",
            "on_summarise_all",
            "on_pause_reboot",
            "show_appearance",
            "show_voice",
            "show_phone",
        }
        assert need <= set(calls), (lay, need - set(calls))
    del calls[:]
    [b.emit("clicked") for k, b in w.act.items()]
    assert {"on_open", "on_next", "on_move", "on_bin", "phone True", "phone False"} <= set(calls), calls
    from switchboard.appearance import AppearanceDialog

    d = AppearanceDialog(w)
    d.set_accept_focus(False)
    d.show_all()
    r = [x for x in find(d, Gtk.RadioButton, []) if "Icons" in " ".join(labels(x))][0]
    r.set_active(True)
    assert w.layout == "icons"
    d.destroy()
    GLib.timeout_add(700, s1)


def s1():
    shot("icons")
    w.set_layout("sidebar")
    GLib.timeout_add(700, s2)


def menu(n, lay):
    w.set_layout(lay)
    b = [x for x in find(w.header, Gtk.MenuButton, [])][0]
    pop = b.get_popover()
    st = pop.get_child()
    for page in ("main", "settings"):
        st.set_visible_child_full(page, Gtk.StackTransitionType.NONE)
        pop.remove(st)
        o = Gtk.OffscreenWindow()
        o.get_style_context().add_class("sb-side")
        o.add(st)
        o.show_all()
        while Gtk.events_pending():
            Gtk.main_iteration()
        o.get_pixbuf().savev(H + "/menu-" + n + "-" + page + ".png", "png", [], [])
        o.remove(st)
        pop.add(st)
        st.show_all()


tries = [0]


def s2():
    k = w.side_tools.get_children()
    tries[0] += 1
    if tries[0] < 12 and not (
        len(k) == 10 and all(c.get_mapped() and c.get_allocated_height() > 15 for c in k)
    ):
        GLib.timeout_add(400, s2)
        return
    assert len(k) == 10 and all(
        c.get_visible() and c.get_mapped() and c.get_allocated_height() > 15 for c in k
    ), "sidebar menu really shown"
    shot("sidebar")
    menu("clean", "clean")
    menu("icons", "icons")
    w.set_layout("sidebar")
    w.set_layout("clean")
    GLib.timeout_add(700, s3)


def s3():
    shot("clean")
    w.set_theme("Shades of Purple")
    GLib.timeout_add(600, s4)


def s4():
    shot("purple")
    print("ALL PASSED", len(THEMES), "themes")
    os._exit(0)


GLib.timeout_add(3000, go)
GLib.timeout_add_seconds(50, lambda: os._exit(3))
Gtk.main()
