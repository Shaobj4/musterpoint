"""Search by description, and summaries that are kept until you ask for an update."""
import json, os, sys, time, traceback

H = os.environ["HOME"]
assert H == os.environ["SB_TEST_HOME"]
sys.path.insert(0, os.environ["SB_CODE"])
sys.excepthook = lambda *a: (traceback.print_exception(*a), os._exit(4))
from gi.repository import GLib
import switchboard.gui as g
from switchboard import core, search, watch
from gi.repository import Gtk

g.live_sessions = lambda *a, **k: {}
core.live_sessions = g.live_sessions
ss = core.all_sessions()
search.update(ss)
# the search words: your own important words first, then the model's
core.ensure_llm = lambda *a, **k: (None, "no model")
terms, how = core.gist_terms("the one where we sorted my holiday photos into folders by year")
assert "photos" in terms and "holiday" in terms and "the" not in terms and "one" not in terms and "own words" in how
photos = next(x for x in ss if "photo" in x["title"].lower())
found = search.search_any(["photos", "folders", "year", "duplicates", "nonsense-word"])
assert found and found[0][0] == photos["id"] and "photos" in found[0][1], found[:3]
assert search.search_any(["zzzz-nothing"]) == []
# with a model: its words are added after yours
import urllib.request


class Answer:
    def __init__(self, terms):
        self.b = json.dumps({"choices": [{"message": {"content": json.dumps({"terms": terms})}}]}).encode()

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self, *a):
        return self.b


core.ensure_llm = lambda *a, **k: ("http://127.0.0.1:1", "test model")
urllib.request.urlopen = lambda req, timeout=0: Answer(["exif", "rename", "Photos", "the"])
terms, how = core.gist_terms("sorting pictures")
assert terms[:2] == ["sorting", "pictures"] and "exif" in terms and terms.count("photos") == 1 and "the" not in terms
# summaries: a session that has moved on keeps its summary, with an Update button; no model is asked
asked = []
g.summarise = lambda s, timeout=600: (asked.append(s["id"]), (False, "not in this test"))[1]
s = photos
with open(s["path"], "a") as fh:
    fh.write(json.dumps({"type": "user", "timestamp": "2026-12-05T10:00:00Z", "message": {"content": "more"}}) + "\n")
s = next(x for x in core.all_sessions() if x["id"] == s["id"])
assert core.cached_summary(s)[1] and not core.missing_summary(s), "an old summary, not a missing one"
assert not core.update_by_itself()
w = g.Sessions()
w.set_accept_focus(False)
w.set_focus_on_map(False)
w.show_all()


def labels(x, out):
    if isinstance(x, Gtk.Label):
        out.append(x.get_text())
    if isinstance(x, Gtk.Container):
        for k in x.get_children():
            labels(k, out)
    return out


def go():
    w.go_to(s["id"])
    GLib.timeout_add(2500, check)


def check():
    assert s["id"] not in asked, "selecting it does not summarise it again"
    words = " ".join(labels(w.d_sum, []))
    assert "Update summary" in words and "Again" not in words, words
    fresh = next(x for x in w.sessions if x["id"] != s["id"] and not core.cached_summary(x)[1])
    w.go_to(fresh["id"])
    GLib.timeout_add(800, lambda: (check2(fresh), False)[1])


def check2(fresh):
    assert "Update summary" not in " ".join(labels(w.d_sum, [])), "up to date: no button"
    # the helper only fills missing summaries unless you choose otherwise
    wt = watch.Watcher()
    wt.refresh_sessions(force=True)
    wt.want_summary(s["id"])
    assert wt.jobs.empty()
    core.update_state(lambda st: st.__setitem__("auto_update_summaries", True))
    wt.want_summary(s["id"])
    assert not wt.jobs.empty()
    # describing in the window: nothing filters while typing; Enter asks and ranks
    w.gist_ai.set_active(False)                   # this test is about the word search
    w.gist.set_active(True)
    w.search_btn.set_active(True)
    w.search.set_text("sorting the holiday photos")
    assert all(r[g.C_ID] for r in w.sort) and len(list(w.sort)) == len(w.sessions)
    g.gist_terms = lambda q: (["photos", "folders", "year"], "test words")
    w.run_gist()
    GLib.timeout_add(1500, check3)


def check3():
    order = [r[g.C_ID] for r in w.sort]
    assert order and order[0] == s["id"], "the best match first"
    assert "of the words" in next(r[g.C_TITLE_MK] for r in w.store if r[g.C_ID] == s["id"])
    assert "best first" in w.index_lbl.get_text()
    print("ALL PASSED")
    os._exit(0)


GLib.timeout_add(2500, go)
GLib.timeout_add_seconds(40, lambda: os._exit(3))
Gtk.main()
