"""Found by the DeepSeek and big-pickle reviews of 0.9.7."""
import json, os, shutil, sqlite3, sys, time

H = os.environ["HOME"]
assert H == os.environ["SB_TEST_HOME"]
sys.path.insert(0, os.environ["SB_CODE"])
import numpy as np
from switchboard import core, family, meaning, search

ss = core.all_sessions()
closed = [x for x in ss if x["id"] not in core.live_sessions()]
# a refused move leaves the folder record as it was
s = closed[0]
a, b = H + "/fa", H + "/fb"
os.makedirs(a)
os.makedirs(b)
assert core.rehome(s, a, {})[0]
s = next(x for x in core.all_sessions() if x["id"] == s["id"])
clash = os.path.join(core.PROJECTS, core.folder_key(b))
os.makedirs(clash, exist_ok=True)
open(os.path.join(clash, os.path.basename(s["path"])), "w").write("{}\n")
r = core.rehome(s, b, {})
assert not r[0] and core.load_homes()[s["id"]] == a, (r, core.load_homes().get(s["id"]))
os.unlink(os.path.join(clash, os.path.basename(s["path"])))
# a folder that can't be read: nothing is forgotten from search
search.update(core.all_sessions())
n0 = search.reader().execute("select count(*) from files").fetchone()[0]
real_listdir = os.listdir
victim = os.path.dirname(closed[1]["path"])
os.listdir = lambda p: (_ for _ in ()).throw(PermissionError(13, "no")) if p == victim else real_listdir(p)
part = core.all_sessions()
assert core.partial[0] and len(part) < len(ss)
search.update(part)
os.listdir = real_listdir
assert search.reader().execute("select count(*) from files").fetchone()[0] == n0, "nothing forgotten"
core.all_sessions()
assert not core.partial[0]
# odd nested state never stops the list
core.update_state(lambda st: st.update(claims={"x": 5, "y": {"sid": 1}}, family={"links": [], "expect": [3]}))
st = core.load_state()
assert st["claims"] == {} and family._data()["links"] == {} and len(core.all_sessions()) == len(ss)
core.waiting_items(ss[0], st)
# a damaged reopen note reopens what it can
json.dump({"boot": "earlier", "sessions": [{"title": "no id"}, 5, {"id": "x" * 36}]}, open(core.REOPEN_FLAG, "w"))
got = core.autoreopen(dry=True)
assert "no id" not in got and isinstance(got, str)
os.unlink(core.REOPEN_FLAG)
# numbers from another model are not mixed with these
meaning.embed = lambda texts, query=False: np.ones((len(texts), 8), dtype="float32") / np.sqrt(8)
meaning.refresh(core.all_sessions())
assert meaning.waiting(core.all_sessions()) == 0
meaning.MODEL = "/elsewhere/another-model.gguf"
meaning.embed = lambda texts, query=False: np.ones((len(texts), 16), dtype="float32") / 4
assert meaning.waiting(core.all_sessions()) == len(core.all_sessions()), "a new model reads everything again"
meaning.refresh(core.all_sessions())
assert meaning.find("anything"), "no mix of sizes"
open(meaning.DB, "wb").write(b"rubbish" * 1000)
assert meaning.waiting(core.all_sessions()) == len(core.all_sessions()) and os.path.exists(meaning.DB + ".bad")
# whole words only in summaries
assert search.search_any(["api"], {ss[0]["id"]: "a rapid fix"}) == []
assert search.search_any(["api"], {ss[0]["id"]: "the api changed"})[0][0] == ss[0]["id"]
# a damaged search index: Usage shows nothing instead of failing
open(search.DB, "wb").write(b"rubbish" * 1000)
for e in ("-wal", "-shm"):
    if os.path.exists(search.DB + e):
        os.unlink(search.DB + e)
assert search.usage_by_day() == [] and search.usage_by_session() == {}
print("ALL PASSED")
