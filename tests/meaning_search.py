"""Search by meaning: the numbers are made once and only again for what changed; the closest session
comes first; the window uses it by default and the word search when the box is not ticked.
The model is a stand-in here: texts that share words get close numbers."""
import hashlib, json, os, re, sys, time, traceback

H = os.environ["HOME"]
assert H == os.environ["SB_TEST_HOME"]
sys.path.insert(0, os.environ["SB_CODE"])
sys.excepthook = lambda *a: (traceback.print_exception(*a), os._exit(4))
import numpy as np
from gi.repository import GLib
import switchboard.gui as g
from switchboard import core, meaning, search
from gi.repository import Gtk

g.live_sessions = lambda *a, **k: {}
core.live_sessions = g.live_sessions
SAME = {"pictures": "photos", "images": "photos", "snaps": "photos", "album": "photos"}
sent = []


def fake_embed(texts, query=False):
    sent.extend(texts)
    out = []
    for t in texts:
        v = np.zeros(256, dtype="float32")
        for w in re.findall(r"[a-z]+", t.lower()):
            w = SAME.get(w, w)
            v[int(hashlib.md5(w.encode()).hexdigest(), 16) % 256] += 1
        out.append(v / max(np.linalg.norm(v), 1e-9))
    return np.array(out)


meaning.embed = fake_embed
meaning.ensure = lambda wait=60: ""
real_missing = meaning.missing
assert "llama-server" in real_missing() or "downloaded" in real_missing()
meaning.missing = lambda: ""
ss = core.all_sessions()
search.update(ss)
n = meaning.refresh(ss)
assert n == len(ss) and sent, "every session read once"
first = len(sent)
assert meaning.refresh(ss) == 0 and len(sent) == first, "nothing changed: nothing sent again"
photos = next(x for x in ss if "photo" in x["title"].lower())
with open(photos["path"], "a") as fh:
    fh.write(json.dumps({"type": "user", "timestamp": "2026-12-05T10:00:00Z", "message": {"content": "one more line"}}) + "\n")
ss = core.all_sessions()
search.update(ss)
before = len(sent)
assert meaning.refresh(ss) == 1 and 0 < len(sent) - before <= 3, "only that session, only its new pieces"
found = meaning.find("sorting my holiday pictures and images into albums")
assert found[0][0] == photos["id"], [(x[0][:8], round(x[1], 2)) for x in found[:3]]
gone = ss[-1]["id"]
meaning.refresh([x for x in ss if x["id"] != gone])
assert gone not in [x[0] for x in meaning.find("anything at all")], "a binned session leaves the search"
meaning.refresh(ss)
w = g.Sessions()
w.set_accept_focus(False)
w.set_focus_on_map(False)
w.show_all()


def go():
    assert w.gist_ai.get_active(), "the search model is the usual choice"
    w.gist.set_active(True)
    assert w.gist_ai.get_visible()
    w.search_btn.set_active(True)
    w.search.set_text("sorting my holiday pictures and images into albums")
    w.run_gist()
    GLib.timeout_add(1500, check)


def check():
    order = [r[g.C_ID] for r in w.sort]
    assert order[0] == photos["id"], "the closest in meaning first"
    t = next(r[g.C_TITLE_MK] for r in w.store if r[g.C_ID] == photos["id"])
    assert "% match" in t and "closest in meaning" in w.index_lbl.get_text(), (t, w.index_lbl.get_text())
    used = []
    g.gist_terms = lambda q: (used.append(q), (["photos"], "test"))[1]
    w.gist_ai.set_active(False)
    w.run_gist()
    GLib.timeout_add(1200, lambda: check2(used))


def check2(used):
    assert used, "not ticked: the word search"
    assert json.load(open(g.UI))["gist_ai"] is False, "the choice is remembered"
    print("ALL PASSED")
    os._exit(0)


GLib.timeout_add(2500, go)
GLib.timeout_add_seconds(40, lambda: os._exit(3))
Gtk.main()
