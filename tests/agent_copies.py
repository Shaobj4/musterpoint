import os, sys, json, time, threading, shutil

H = os.environ["HOME"]
assert H == os.environ["SB_TEST_HOME"]
sys.path.insert(0, os.environ["SB_CODE"])
from switchboard import core, search, agents as a, handover as h

# 1 one lock for messages and phone switching
core.live_sessions = lambda *x, **k: {
    "s": {"pid": 1, "status": "idle", "tmux": "t.%9", "remote": False, "kind": "interactive"}
}
seen = []
core._set_remote = lambda sid, on: (time.sleep(0.6), (True, "on"))[1]
r = []
t = threading.Thread(target=lambda: r.append(core.set_remote("s", True)))
t.start()
time.sleep(0.2)
h._type = lambda *x: (seen.append(1), (True, ""))[1]
h.SETTLE = 0
m = h.type_into({"pid": 1, "status": "idle", "tmux": "t.%9"}, "hello")
assert not m[0] and not seen and "being typed" in m[1]
t.join()
assert r[0][0] and h.type_into({"pid": 1, "status": "idle", "tmux": "t.%9"}, "hello")[0]
h._type = lambda *x: (time.sleep(0.6), (True, ""))[1]
t = threading.Thread(target=lambda: h.type_into({"pid": 1, "status": "idle", "tmux": "t.%9"}, "x"))
t.start()
time.sleep(0.2)
assert not core.set_remote("s", True)[0]
t.join()
# 2 rewritten copies are read afresh, even at the same size
d = os.path.join(a.DIR, "codex")
os.makedirs(d)
sid = a.our_id("codex", "r1")
p = a._copy("codex", sid)
json.dump({sid: {"agent": "codex", "real": "r1", "mark": 0}}, open(a.DIR + "/index.json", "w"))
a.sync = lambda *x: None


def put(title, words, when):
    open(p, "w").write(
        json.dumps({"type": "ai-title", "aiTitle": title, "cwd": H})
        + "\n"
        + "".join(
            json.dumps({"type": "user", "timestamp": "2026-12-03T10:00:00Z", "message": {"content": w}})
            + "\n"
            for w in words
        )
    )
    os.utime(p, (when, when))


put("a very long title to begin with indeed", ["walrus one"], 1000)
search.update(core.all_sessions())
assert sid in search.search("walrus")
put("short", ["walrus one", "narwhal two"], 2000)
search.update(core.all_sessions())
assert sid in search.search("narwhal") and search.search("walrus")[sid][0] == 1, search.search("walrus")
put("short", ["walrus one", "dolphin2two"], 3000)
search.update(core.all_sessions())
assert sid in search.search("dolphin2two") and sid not in search.search("narwhal")
# 3 no Claude folder at all
import importlib

shutil.rmtree(H + "/.claude/sessions")
importlib.reload(core)
a.live = lambda: {"x": {"kind": "agent"}}
assert core.live_sessions() == {"x": {"kind": "agent"}}
# 4 links
from switchboard.reader import Reader
import switchboard.reader as rd

got = []
rd.Gtk.show_uri_on_window = lambda w, u, t: got.append((w, u))


class R:
    def get_uri(s):
        return "https://example.com/"


class Act:
    def get_request(s):
        return R()

    def get_navigation_type(s):
        return rd.WebKit2.NavigationType.LINK_CLICKED


class Dec:
    def get_navigation_action(s):
        return Act()

    def ignore(s):
        pass


class Box:
    win = "WINDOW"


assert Reader.on_policy(Box(), None, Dec(), rd.WebKit2.PolicyDecisionType.NAVIGATION_ACTION) and got == [
    ("WINDOW", "https://example.com/")
]
print("ALL PASSED")
