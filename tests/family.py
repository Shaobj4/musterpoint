import os, sys, json, time, traceback

H = os.environ["HOME"]
assert H == os.environ["SB_TEST_HOME"]
sys.path.insert(0, os.environ["SB_CODE"])
sys.excepthook = lambda *a: (traceback.print_exception(*a), os._exit(4))
from gi.repository import GLib
import musterpoint.gui as g
from musterpoint import core, handover as h, family as f, themes, nextmsg
from gi.repository import Gtk, Gdk

live = {}
g.live_sessions = lambda *a, **k: dict(live)
core.live_sessions = g.live_sessions
h.QUIET = 0
mk = lambda st="idle", b="": {
    "status": st,
    "remote": bool(b),
    "tmux": "",
    "name": "n",
    "pid": 1,
    "kind": "interactive",
    "cwd": "",
    "waitingFor": "",
    "bridge": b,
}
# --- claude link
assert core.claude_link(mk(b="session_01ABCdef2345")) == "https://claude.ai/code/session_01ABCdef2345"
for bad in ("", "session_", "x", "session_01AB/../evil", "session_01ABCdef2345;rm"):
    assert core.claude_link(mk(b=bad)) == "", bad
got = []
P = core.subprocess.Popen
core.subprocess.Popen = lambda a, **k: got.append(a) if a[0] == "xdg-open" else P(a, **k)
core.CFG["claude_links"] = "browser"
core.open_claude_link("https://claude.ai/code/session_01ABCdef2345")
assert got[-1] == ["xdg-open", "https://claude.ai/code/session_01ABCdef2345"]
core.CFG["claude_links"] = "app"
core.open_claude_link("https://claude.ai/code/session_01ABCdef2345")
assert got[-1][1].startswith(("claude://claude.ai/code/", "https://claude.ai/code/"))
core.subprocess.Popen = P
# --- paper themes are between bright and dark
for n in ("Newspaper", "Parchment", "Sepia", "Kraft Paper", "Evening Linen", "Stone"):
    t = themes.THEMES[n]
    assert 0.3 < themes._lum(t["bg"]) < 0.78 and themes.contrast(t["fg"], t["bg2"]) >= 4.5, (
        n,
        themes._lum(t["bg"]),
    )
# --- family rules
ids = ["%08d-0000-4000-8000-000000000000" % i for i in range(6)]
assert (
    f.link(ids[1], ids[0]) == ""
    and f.link(ids[2], ids[1]) == ""
    and "loop" in f.link(ids[0], ids[2])
    and "itself" in f.link(ids[3], ids[3])
)
assert f.ancestors(ids[2]) == [ids[1], ids[0]] and f.tree(ids[1]) == [(0, ids[0]), (1, ids[1]), (2, ids[2])]
f.link(ids[3], ids[0])
assert len(f.tree(ids[0])) == 4
core.update_state(lambda st: st["family"]["links"].update({ids[0]: {"parent": ids[2]}}))
f.ancestors(ids[0])
f.tree(ids[0])
core.update_state(lambda st: st.__setitem__("family", {}))
assert f.parent("x") == ""
# --- part 2 and forks are recognised
ss = core.all_sessions()
A = ss[0]
proj = os.path.dirname(A["path"])
L = lambda **k: json.dumps(k) + "\n"


def new(i, text, cwd, n=40000, ts="2026-12-03T12:00:00Z", title=""):
    p = os.path.join(proj, ids[i] + ".jsonl")
    open(p, "w").write(
        L(type="user", timestamp=ts, cwd=cwd, message={"content": text})
        + (L(type="ai-title", aiTitle=title) if title else "")
        + L(type="system", pad="x" * n)
    )
    return p


HO = H + "/ho/HANDOVER-2026-12-03-long-name-for-the-garden-project-part-one-of-many.md"
os.makedirs(H + "/ho")
f.expect(A["id"], "handover", ss, HO)
assert f.match(ss) == []
new(4, f"You are continuing an earlier session. Read all of {HO} first. " + "z" * 300, A["cwd"])
new(5, "unrelated words", A["cwd"])
m = f.match(core.all_sessions())
assert (
    m == [(ids[4], A["id"])]
    and f.match(core.all_sessions()) == []
    and f._data()["links"][ids[4]]["how"] == "handover"
), m
os.unlink(os.path.join(proj, ids[5] + ".jsonl"))
ss = core.all_sessions()
f.expect(A["id"], "fork", ss)
pf = new(5, A["first_prompt"], A["cwd"])
assert f.match(core.all_sessions()) == [], "same first words alone are no proof"
rid = L(type="assistant", message={"id": "msg_x1", "content": []})
open(A["path"], "a").write(rid)
t5 = open(pf).read().split("\n", 1)
open(pf, "w").write(t5[0] + "\n" + rid + t5[1])
m = f.match(core.all_sessions())
assert m == [(ids[5], A["id"])], m
f.unlink(ids[5])
f.unlink(ids[4])
# --- suggestions
B = ss[1]
open(B["path"], "a").write(
    L(
        type="assistant",
        timestamp="2026-12-01T09:00:00Z",
        message={"content": [{"type": "tool_use", "name": "Write", "input": {"file_path": HO}}]},
    )
)
s0 = open(B["path"]).read()
open(B["path"], "w").write(L(type="system", timestamp="2026-11-01T09:00:00Z") + s0)
sg = f.suggest(core.all_sessions())
hit = [x for x in sg if x[0] == ids[4] and x[1] == B["id"]]
assert hit and "names HANDOVER" in hit[0][2], sg[:4]
f.refuse(ids[4], B["id"])
assert not [x for x in f.suggest(core.all_sessions()) if x[0] == ids[4] and x[1] == B["id"]]
assert all(x[0] != x[1] for x in sg)
# --- checked handover, in the window
w = g.Sessions()
w.set_accept_focus(False)
w.set_focus_on_map(False)
w.resize(1280, 780)
w.show_all()
w.confirm = lambda *a, **k: True
w.ask_handover = lambda *a: {"file": "", "check": True, "notes": ""}
said = []
w.say = lambda t: said.append(t)
part2 = []
checks = []
h.go_on = (lambda real: lambda s, p, extra="", **k: (part2.append((p, k)), (True, "ok"))[1])(h.go_on)
h.start_check = lambda s, p, **k: (checks.append(p), (True, "ok"))[1]


def go():
    s = w.S = [x for x in w.sessions if x["id"] == A["id"]][0]
    F = H + "/ho.md"
    body = "\n".join("# " + q + "\nok" for q in h.SECTIONS) + "\n" + h.END
    open(F, "w").write(body)
    t = h.check_text(s, F)
    assert (
        s["path"] in t
        and h.END in t
        and '"verdict":"complete" or "added"' in t
        and "}}" not in t
        and "\n" not in t
    ), t[-300:]
    core.update_state(lambda st: st["handovers"].__setitem__(s["id"], {"path": F, "asked": 1, "check": True}))
    for _ in range(3):
        w.check_handovers({})
    assert len(checks) == 1 and not part2 and core.load_state()["handovers"][s["id"]]["phase"] == "checking"
    for bad in ('{"verdict":"added"}', '{"verdict":"maybe","evidence":"long enough words"}', "x"):
        open(h.checked_file(F), "w").write(bad)
        w.check_handovers({})
        assert not part2, bad
    open(F, "w").write("# only this")
    open(h.checked_file(F), "w").write(
        json.dumps({"verdict": "added", "evidence": "compared all of it, added two requests"})
    )
    w.check_handovers({})
    assert not part2, "a broken handover is never used"
    open(F, "w").write(body)
    w.check_handovers({})
    w.check_handovers({})
    assert (
        len(part2) == 1 and "things added" in " ".join(said) and f._data()["expect"][-1]["how"] == "handover"
    )
    core.update_state(
        lambda st: st["handovers"].__setitem__(
            s["id"], {"path": F, "asked": 1, "check": True, "phase": "checking"}
        )
    )
    os.unlink(h.checked_file(F))
    sel = w.view.get_selection()
    sel.unselect_all()
    for r in w.sort:
        if r[g.C_ID] == s["id"]:
            sel.select_iter(r.iter)
    w.on_handover()
    w.check_handovers({})
    assert len(part2) == 2, "open now without the check"
    h.start_check = lambda *a, **k: (False, "no terminal")
    core.update_state(lambda st: st["handovers"].__setitem__(s["id"], {"path": F, "asked": 1, "check": True}))
    w.check_handovers({})
    w.check_handovers({})
    assert len(part2) == 3, "a check that can't start never blocks"
    own = H + "/own.md"
    open(own, "w").write("word " * 50)
    w.continue_from(s, own)
    assert part2[-1][1].get("mine") and len(part2) == 4
    open(own, "w").write("hi")
    w.continue_from(s, own)
    assert len(part2) == 4 and "nearly empty" in said[-1]
    assert h.usable(H + "/none")
    # tree on screen
    f.link(ids[4], s["id"], "handover")
    w._dst = (0, None)
    w.show_family()
    lab = lambda x: [l.get_text() for l in find(x, Gtk.Label, [])]
    assert any("Continued in" in x for x in lab(w.d_family))
    w.go_to(ids[4])
    assert w.selected_ids() == [ids[4]] and any("Part 2 of" in x for x in lab(w.d_family))
    w._dst = (0, None)
    w.find_families()
    t4 = w.title_markup(w.by_id[ids[4]])
    assert "parts" in t4 or t4.startswith("    ↳"), "shown as one family: leading it, or under it"
    d = w.on_family()
    d.set_accept_focus(False)
    assert any("Part" in x or "↳" in x for x in lab(d))
    d.destroy()
    x = w.show_suggestions([(ids[5], s["id"], "because <b>")])
    x.set_accept_focus(False)
    [b for b in find(x, Gtk.Button, []) if "Yes" in lab(b)][0].emit("clicked")
    assert f.parent(ids[5]) == s["id"]
    x.destroy()
    w.go_to("gone")
    assert "isn't here" in said[-1]
    # Detailed rows
    w.set_density("spacious")
    m = w.title_markup(w.by_id[[q for q in w.by_id if core.waiting_items(w.by_id[q], core.load_state())][0]])
    assert "<b>Waiting on you" in m and m.count("\n") == 2, m
    live[s["id"]] = mk(b="session_01ABCdef2345")
    w.live = dict(live)
    w.go_to(s["id"])
    m = w.context_menu()
    L2 = {i.get_label(): i.get_sensitive() for i in m.get_children() if i.get_label()}
    assert L2.get("✳ Show in the Claude app") is True
    assert any("Hand over and continue" in k for k in L2) and not any("handover file" in k for k in L2)
    w.set_theme("Newspaper")
    GLib.timeout_add(900, fin)


def find(x, t, o):
    if isinstance(x, t):
        o.append(x)
    if isinstance(x, Gtk.Container):
        x.forall(lambda k: find(k, t, o))
    return o


def fin():
    win = w.get_window()
    Gdk.pixbuf_get_from_window(win, 0, 0, win.get_width(), win.get_height()).savev(
        H + "/paper.png", "png", [], []
    )
    print("ALL PASSED")
    os._exit(0)


GLib.timeout_add(3000, go)
GLib.timeout_add_seconds(50, lambda: os._exit(3))
Gtk.main()
