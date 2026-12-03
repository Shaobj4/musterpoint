import os, sys, json, traceback

H = os.environ["HOME"]
assert H == os.environ["SB_TEST_HOME"]
sys.path.insert(0, os.environ["SB_CODE"])
sys.excepthook = lambda *a: (traceback.print_exception(*a), os._exit(4))
from gi.repository import GLib
import switchboard.gui as g
from switchboard import claims as c, core
from gi.repository import Gtk

g.live_sessions = lambda *a, **k: {}
started = []
res = [(True, "ok")]
g.start_session = lambda o: (started.append(o), res[0])[1]
w = g.Sessions()
w.set_accept_focus(False)
w.set_focus_on_map(False)
w.confirm = lambda *a, **k: True


def find(x, t, o):
    if isinstance(x, t):
        o.append(x)
    if isinstance(x, Gtk.Container):
        for k in x.get_children():
            find(k, t, o)
    return o


texts = lambda: " | ".join(l.get_text() for l in find(w.needs_box, Gtk.Label, []))


def go():
    w.view_key = "needs"
    s = next(x for x in w.sessions if core.waiting_items(x, core.load_state()))
    item = core.waiting_items(s, core.load_state())[0]
    a = c.add(s["id"], item, "did", "I did <b>it</b>")
    assert not c.can_second(c.all_claims()[a]), "not before a first result"
    core.update_state(
        lambda st: st["claims"][a].update(state="confirmed", evidence="FIRST-VERDICT-TEXT seen")
    )
    w.render_needs()
    assert "Second opinion…" in texts()
    w.on_second(a, c.all_claims()[a])
    w.on_second(a, c.all_claims()[a])
    assert len(started) == 1 and started[0]["cwd"]
    req = open([os.path.join(c.DIR, f) for f in os.listdir(c.DIR) if f.startswith("second-")][0]).read()
    assert (
        item[:30] in req and "FIRST-VERDICT-TEXT" not in req and "I did" in req and s["path"] in req
    ), "first verdict kept out"
    assert item not in core.waiting_items(s, core.load_state())
    two = c.all_claims()[a]["second"]["id"]
    f = c.file_of(two)
    open(f, "w").write('{"verdict":"confirmed","evidence":"ok"}')
    w.tick()
    assert c.all_claims()[a]["second"]["state"] == "asked", "thin proof refused"
    open(f, "w").write(json.dumps({"verdict": "not_done", "evidence": "looked in <i>x</i>, nothing"}))
    w.tick()
    assert (
        item in core.waiting_items(s, core.load_state())
        and "Second opinion: ❌ not done" in texts()
        and "<i>x</i>" in texts()
    ), "disagreement brings it back"
    b = c.add("sess", "other", "did")
    core.update_state(lambda st: st["claims"][b].update(state="cannot_check"))
    r = c.ask_second(b, "/t", "/c")
    assert r and c.ask_second(b, "/t", "/c") is None
    open(c.file_of(r[0]), "w").write(
        json.dumps({"verdict": "confirmed", "evidence": "saw the file dated 3 Dec"})
    )
    w.tick()
    assert (
        c.all_claims()[b]["state"] == "cannot_check" and c.all_claims()[b]["second"]["state"] == "confirmed"
    )
    d = c.add(s["id"], "third", "did")
    core.update_state(lambda st: st["claims"][d].update(state="confirmed"))
    res[0] = (False, "no terminal")
    w.on_second(d, c.all_claims()[d])
    assert not c.all_claims()[d].get("second"), "failed start can be tried again"
    e = c.add(c.TODO, "raw", "did")
    core.update_state(lambda st: st["claims"][e].update(state="confirmed"))
    assert not c.can_second(c.all_claims()[e])
    print("ALL PASSED")
    os._exit(0)


GLib.timeout_add(2500, go)
GLib.timeout_add_seconds(30, lambda: os._exit(3))
Gtk.main()
