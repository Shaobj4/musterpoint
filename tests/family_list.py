"""Families in the list: grouped under the newest part, hidden, or off; and the Family tree window."""
import json, os, sys, time, traceback

H = os.environ["HOME"]
assert H == os.environ["SB_TEST_HOME"]
sys.path.insert(0, os.environ["SB_CODE"])
sys.excepthook = lambda *a: (traceback.print_exception(*a), os._exit(4))
from gi.repository import GLib
import switchboard.gui as g
from switchboard import core, family
from gi.repository import Gtk, Gdk

g.live_sessions = lambda *a, **k: {}
core.live_sessions = g.live_sessions
ss = sorted(core.all_sessions(), key=lambda x: -x["mtime"])
new, old, oldest = ss[0], ss[5], ss[8]                  # a newest part with two earlier parts
assert family.link(new["id"], old["id"]) == "" and family.link(old["id"], oldest["id"]) == ""
w = g.Sessions()
w.set_accept_focus(False)
w.set_focus_on_map(False)
w.resize(1300, 820)
w.show_all()
order = lambda: [r[g.C_ID] for r in w.sort]
title = lambda i: next(r[g.C_TITLE_MK] for r in w.store if r[g.C_ID] == i)


def shot(name, win=None):
    x = (win or w).get_window()
    Gdk.pixbuf_get_from_window(x, 0, 0, x.get_width(), x.get_height()).savev(H + "/" + name, "png", [], [])


def pump():
    while Gtk.events_pending():
        Gtk.main_iteration()


def a():
    w.sort.set_sort_column_id(g.C_MTIME, Gtk.SortType.DESCENDING)
    o = order()
    i = o.index(new["id"])
    assert o[i:i + 3] == [new["id"], old["id"], oldest["id"]], "the family sits together, newest first"
    assert "3 parts" in title(new["id"]) and "↳" in title(old["id"]) and 'size="smaller"' in title(old["id"])
    assert 'alpha="70%"' in title(old["id"]) and "italic" not in title(old["id"]), "the usual look: faded"
    shot("grouped.png")
    assert title(new["id"]).startswith("▾ ")
    # whatever the list is sorted by, a family stays together under its newest part
    for col, way in ((g.C_STATUS, 0), (g.C_TITLE, 0), (g.C_TITLE, 1), (g.C_BYTES, 1), (g.C_BYTES, 0),
                     (g.C_DIR, 0), (g.C_MTIME, 0)):
        w.sort.set_sort_column_id(col, Gtk.SortType(way))
        o = order()
        i = o.index(new["id"])
        assert o[i:i + 3] == [new["id"], old["id"], oldest["id"]], (col, way, o)
        assert o.count(new["id"]) == 1 and len(o) == len(set(o))
    w.sort.set_sort_column_id(g.C_STATUS, Gtk.SortType.ASCENDING)
    # fold one family away and back: remembered, and the ▸ beside its title does it too
    w.fam_toggle(old["id"])
    assert old["id"] not in order() and oldest["id"] not in order(), order()
    assert title(new["id"]).startswith("▸ ") and "+2 earlier parts" in title(new["id"])
    assert True in json.load(open(g.UI))["fam_fold"].values()
    pump()
    path = next(r.path for r in w.sort if r[g.C_ID] == new["id"])
    area = w.view.get_cell_area(path, w.title_col)
    whole = Gdk.Event.new(Gdk.EventType.BUTTON_PRESS)
    ev = whole.button                                          # as the window hands it over
    ev.button, ev.x, ev.y = 1, float(area.x + 8), float(area.y + area.height // 2)
    assert w.on_list_click(w.view, ev) is True
    o = order()
    assert o[o.index(new["id"]):o.index(new["id"]) + 3] == [new["id"], old["id"], oldest["id"]], o
    assert title(new["id"]).startswith("▾ ")
    ev.x = float(area.x + area.width - 20)
    assert w.on_list_click(w.view, ev) is False, "elsewhere on the row: a normal click"
    w.sort.set_sort_column_id(g.C_MTIME, Gtk.SortType.DESCENDING)
    pump()
    shot("folding.png")
    w.set_family_view(look="italic")
    assert 'style="italic"' in title(oldest["id"])
    w.set_family_view(look="small")
    assert '↳ <span size="smaller">' in title(oldest["id"]), "Smaller: not faded, not italic"
    w.set_family_view(mode="hide")
    assert old["id"] not in order() and oldest["id"] not in order() and "+2 earlier parts" in title(new["id"])
    w.search_btn.set_active(True)
    w.search.set_text(old["title"][:12])
    GLib.timeout_add(900, b)


def b():
    assert old["id"] in order(), "search still finds an earlier part"
    w.search.set_text("")
    w.search_btn.set_active(False)
    w.set_family_view(mode="off")
    o = order()
    assert o == sorted(o, key=lambda i: -w.by_id[i]["mtime"]), "off: by time only"
    assert not title(old["id"]).startswith("    ↳"), "off: not drawn as an earlier part"
    assert json.load(open(g.UI))["fam_mode"] == "off"
    w.set_family_view(mode="group", look="faded")
    # the Appearance window offers the choices
    w.show_appearance()
    GLib.timeout_add(900, c)


def c():
    d = w._appearance if hasattr(w, "_appearance") else [x for x in Gtk.Window.list_toplevels()
                                                          if x.get_title() == "Appearance"][0]
    labels = []

    def walk(x):
        if isinstance(x, Gtk.Label):
            labels.append(x.get_text())
        if isinstance(x, Gtk.Container):
            for k in x.get_children():
                walk(k)
    walk(d)
    assert any("Families in the list" in t for t in labels) and any("Earlier parts look" in t for t in labels)
    d.destroy()
    # the Family tree window: plain words, a list without empty space, and choosing links
    w.go_to(oldest["id"])
    fd = w.on_family()
    GLib.timeout_add(900, lambda: e(fd))


def e(fd):
    assert not [x for x in all_widgets(fd) if isinstance(x, Gtk.ComboBox)], "no drop-down list"
    lst = [x for x in all_widgets(fd) if isinstance(x, Gtk.ListBox)][0]
    find = [x for x in all_widgets(fd) if isinstance(x, Gtk.SearchEntry)][0]
    words = " ".join(x.get_text() for x in all_widgets(fd) if isinstance(x, Gtk.Label))
    assert "later part of another session" in words and "continues:" not in words
    shot("family-window.png", fd)
    pick = [r for r in lst.get_children() if r.pid == ss[9]["id"]][0]
    find.set_text(ss[9]["title"][:10])
    GLib.timeout_add(600, lambda: f(fd, lst, pick))


def f(fd, lst, pick):
    seen = [r for r in lst.get_children() if r.get_child_visible() and r.get_mapped()]
    assert pick in seen and len(seen) < len(lst.get_children()), "searching narrows the list"
    pick.emit("activate")
    lst.emit("row-activated", pick)
    assert family.parent(oldest["id"]) == ss[9]["id"]
    o = order()
    assert o.index(ss[9]["id"]) == o.index(oldest["id"]) + 1, "the list follows at once"
    nothing = lst.get_children()[0]
    lst.emit("row-activated", nothing)
    assert family.parent(oldest["id"]) == ""
    fd.destroy()
    print("ALL PASSED")
    os._exit(0)


def all_widgets(x, out=None):
    out = [] if out is None else out
    out.append(x)
    if isinstance(x, Gtk.Container):
        for k in x.get_children():
            all_widgets(k, out)
    return out


GLib.timeout_add(2500, a)
GLib.timeout_add_seconds(40, lambda: os._exit(3))
Gtk.main()
