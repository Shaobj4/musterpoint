import os, sys, json, time, traceback

H = os.environ["HOME"]
assert H == os.environ["SB_TEST_HOME"]
os.environ["WEBKIT_DISABLE_COMPOSITING_MODE"] = "1"
sys.path.insert(0, os.environ["SB_CODE"])
sys.excepthook = lambda *a: (traceback.print_exception(*a), os._exit(4))
from gi.repository import GLib
import musterpoint.gui as g
from musterpoint import core, activity as v, filepanel as fp
from gi.repository import Gtk, Gdk, Gio

live = {}
g.live_sessions = lambda *a, **k: dict(live)
core.live_sessions = g.live_sessions
mk = lambda st, since=0: {
    "status": st,
    "remote": False,
    "tmux": "",
    "name": "n",
    "pid": 1,
    "kind": "interactive",
    "cwd": "",
    "waitingFor": "",
    "bridge": "",
    "since": since,
}
iso = lambda t: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
NOW = time.time()
use = (
    lambda i, n, inp, t=NOW, **k: json.dumps(
        dict(
            {
                "type": "assistant",
                "timestamp": iso(t),
                "cwd": H + "/code/shopfront",
                "message": {"content": [{"type": "tool_use", "id": i, "name": n, "input": inp}]},
            },
            **k
        )
    )
    + "\n"
)
res = (
    lambda i: json.dumps(
        {
            "type": "user",
            "timestamp": iso(NOW),
            "message": {"content": [{"type": "tool_result", "tool_use_id": i, "content": "ok"}]},
        }
    )
    + "\n"
)
assert (v.span(5), v.span(80), v.span(3700)) == ("5 s", "1 min 20 s", "1 h 01 min")
W = H + "/code/shopfront"
os.makedirs(W, exist_ok=True)
md = W + "/note <b>.md"
open(md, "w").write(
    "# Hello\n\n**bold** <script>window.BAD=1</script> [x](javascript:alert(1)) <img src=x onerror=1>\n"
)
sh = W + "/run.sh"
open(sh, "w").write("echo hi\n")
png = W + "/p.png"
from gi.repository import GdkPixbuf

GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, False, 8, 20, 20).savev(png, "png", [], [])
open(W + "/b.dat", "wb").write(b"\0" * 50)
open(W + "/bad.png", "w").write("not a picture")
open(W + "/big.txt", "w").write("x" * 700000)
s = core.all_sessions()[0]
open(s["path"], "a").write(
    use("a", "Write", {"file_path": md})
    + res("a")
    + use("b", "Edit", {"file_path": sh})
    + res("b")
    + use("c", "SendUserFile", {"files": ["p.png", 5, None]})
    + res("c")
    + use("d", "Write", {"file_path": W + "/gone.txt"})
    + res("d")
    + use("x", "Write", {"file_path": 7})
    + use("side", "Bash", {"description": "side job"}, isSidechain=True)
    + use("run", "Bash", {"command": "make", "description": "Run the <b>tests"}, NOW - 80)
)
s = [x for x in core.all_sessions() if x["id"] == s["id"]][0]
L = v.line(s, mk("busy", (NOW - 200) * 1000))
assert "Run the <b>tests (1 min 2" in L and "working for 3 min 2" in L and "in ~/code/shopfront" in L, L
assert v.line(s, mk("idle")) == "" and v.line(s, None) == ""
open(s["path"], "a").write(use("old", "Bash", {"description": "Interrupted step"}))
assert "Interrupted" in v.line(s, mk("busy"))
open(s["path"], "a").write(
    json.dumps({"type": "user", "timestamp": iso(NOW), "cwd": W, "message": {"content": "next please"}})
    + "\n"
)
assert "Thinking" in v.line(s, mk("busy")) and "Interrupted" not in v.line(s, mk("busy"))
f = [p for p, _ in v.files(s)]
assert set(f) == {md, sh, png, W + "/gone.txt"}, f
open(s["path"], "a").write(use("z", "Write", {"file_path": W + "/new.md"}))
assert v.files(s)[0][0] in (W + "/new.md", md, sh) and len(v.files(s)) == 5
assert v.files({"path": H + "/none"}) == []
ag = dict(s, agent="codex", path=H + "/copy.jsonl", cwd=W)
open(ag["path"], "w").write(
    use(
        "p",
        "apply_patch",
        {"command": "*** Begin Patch\n*** Add File: src/new.py\n+x\n*** Update File: /abs/old.py\n"},
    )
)
assert {p for p, _ in v.files(ag)} == {W + "/src/new.py", "/abs/old.py"}
# which app
ui = {}
assert fp.choice(ui, sh) is None and fp.choice(ui, W + "/x.desktop") is None
os.chmod(W + "/b.dat", 0o755)
assert fp.choice(ui, W + "/b.dat") is None
apps = [a for a in Gio.AppInfo.get_all() if a.get_id()]
ui["open_with"] = {".sh": apps[0].get_id(), ".md": "not-installed.desktop"}
assert fp.choice(ui, sh).get_id() == apps[0].get_id()
fp.choice(ui, md)
w = g.Sessions()
w.set_accept_focus(False)
w.set_focus_on_map(False)
w.resize(1280, 780)
w.show_all()
said = []
w.say = lambda t: said.append(t)


def go():
    live[s["id"]] = mk("busy", (time.time() - 95) * 1000)
    w.live = dict(live)
    w.go_to(s["id"])
    w.tick()
    assert "working for 1 min" in w.d_fields["Now"].get_text(), w.d_fields["Now"].get_text()
    w.show_chat(s["id"])
    c = w.chat
    assert c.panel is None
    c.files_btn.set_active(True)
    GLib.timeout_add(2500, one)


def one():
    c = w.chat
    p = c.panel
    rows = [r for r in p.list.get_children() if hasattr(r, "path")]
    assert len(rows) == 5 and sum(not r.there for r in rows) == 2, [(r.path, r.there) for r in rows]
    assert (
        "working for" in c.now.get_text()
        and c.now.get_visible()
        and "new.md" in c.now.get_text()
        and "/tmp" not in c.now.get_text().split(" · ")[0]
        and not w.side.get_visible()
        and not p.b_open.get_sensitive()
    )
    launched = []
    p._launch = lambda a, x: launched.append((a.get_id(), x))
    asked = []
    p.open_with = lambda: asked.append(p.path)
    p.open(sh)
    assert asked == [sh] and not launched, "a script is never just run"
    p.path = sh
    p.remember(apps[0])
    assert json.load(open(g.UI))["open_with"][".sh"] == apps[0].get_id()
    p.open(sh)
    assert launched == [(apps[0].get_id(), sh)]
    p.open(W + "/gone.txt")
    assert len(launched) == 1
    pages = []
    P = p.page
    p.page = lambda b, c="": (pages.append(b), P(b, c))[1]
    p.show(md)
    assert (
        "<strong>bold" in pages[-1]
        and "<script" not in pages[-1]
        and "javascript:" not in pages[-1]
        and "<img" not in pages[-1]
    ), pages[-1]
    p.show(png)
    assert p.stack.get_visible_child_name() == "pic"
    p.show(W + "/bad.png")
    assert "Couldn't show" in pages[-1]
    p.show(W + "/b.dat")
    assert "No preview" in pages[-1]
    p.show(W + "/big.txt")
    assert "first part" in pages[-1]
    p.show(W + "/gone.txt")
    assert "no longer there" in pages[-1]
    p.page = P
    [p.list.select_row(r) for r in rows if r.path == md]
    assert p.path == md
    p.load(s)
    GLib.timeout_add(1500, two)


def two():
    c = w.chat
    assert c.panel.path == md, "choice kept when the list refreshes"
    win = w.get_window()
    Gdk.pixbuf_get_from_window(win, 0, 0, win.get_width(), win.get_height()).savev(
        H + "/files.png", "png", [], []
    )
    c.files_btn.set_active(False)
    assert not c.panel.get_visible() and w.side.get_visible()
    c.files_btn.set_active(True)
    w.hide_chat()
    assert w.side.get_visible(), "details come back with the list"
    w.show_chat(s["id"])
    live.clear()
    w.live = {}
    c.poll()
    assert not c.now.get_visible()
    print("ALL PASSED")
    os._exit(0)


GLib.timeout_add(3000, go)
GLib.timeout_add_seconds(45, lambda: os._exit(3))
Gtk.main()
