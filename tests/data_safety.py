import os, sys, json, time, subprocess, shutil, sqlite3, errno

H = os.environ["HOME"]
assert H == os.environ["SB_TEST_HOME"]
sys.path.insert(0, os.environ["SB_CODE"])
from switchboard import core, search, family, config, watch

L = lambda **k: json.dumps(k) + "\n"
ss = core.all_sessions()
by = lambda i: [x for x in core.all_sessions() if x["id"] == i][0]
# 1 a move to another drive is on the drive before the original goes
order = []
rs = core._sync_tree
rd = core._drop
core._sync_tree = lambda p: (order.append("sync"), rs(p))
core._drop = lambda p: (order.append("drop"), rd(p))
rn = os.rename


def xdev(a, b):
    if not a.endswith(core.PART):
        raise OSError(errno.EXDEV, "other drive")
    return rn(a, b)


os.rename = xdev
f = H + "/a.txt"
open(f, "w").write("hello")
core._place(f, H + "/b/a.txt", lambda: order.append("placing"))
assert (
    [x for x in order if x != "drop"] == ["sync", "placing"]
    and order[-1] == "drop"
    and open(H + "/b/a.txt").read() == "hello"
    and not os.path.exists(f)
), order
os.rename = rn
core._sync_tree = rs
core._drop = rd
# 2 a session opened while a list of them is moving is left alone; a conversation that has moved is not half-binned
a = ss[4]
assert not core.move_to_bin(a, {a["id"]: {}})[0] and os.path.exists(a["path"])
gone = dict(a, path=a["path"] + ".elsewhere.jsonl")
r = core.move_to_bin(gone, {})
assert not r[0] and "refresh" in r[1] and not os.path.exists(os.path.join(core.BIN, a["id"])), r
# 3 power cut: the record is empty, the files are found again
ok, m = core.move_to_bin(a, {})
assert ok, m
inf = os.path.join(core.BIN, a["id"], "info.json")
open(inf, "w").close()
it = [x for x in core.bin_items() if x["id"] == a["id"]]
assert it and it[0]["partial"], "still shown, never auto-deleted"
assert (
    core.restore(a["id"]) == (True, "restored")
    and os.path.exists(a["path"])
    and not os.path.exists(os.path.dirname(inf))
)
# 4 a refused restore is never deleted later
ok, m = core.move_to_bin(a, {})
open(a["path"], "w").write("new")
r = core.restore(a["id"])
assert not r[0] and "Both are kept" in r[1]
i = json.load(open(inf))
i["deleted_at"] = 1
open(inf, "w").write(json.dumps(i))
assert core.purge_old() == 0 and os.path.exists(inf)
os.unlink(a["path"])
assert core.restore(a["id"])[0]
# 5 half copies and empty folders from a failure don't block it
ok, m = core.move_to_bin(a, {})
rel = json.load(open(inf))["moved"][0]
open(os.path.join(core.BIN, a["id"], "files", rel + core.PART), "w").write("half")
assert core.restore(a["id"])[0]
aw = core.atomic_write


def full(p, *k, **w):
    raise OSError(errno.ENOSPC, "No space left on device")


core.atomic_write = full
r = core.move_to_bin(a, {})
core.atomic_write = aw
assert (
    not r[0]
    and "nothing moved" in r[1]
    and os.path.exists(a["path"])
    and not os.path.exists(os.path.join(core.BIN, a["id"]))
), r
# 6 one that can't be deleted doesn't stop the app opening
ok, m = core.move_to_bin(a, {})
i = json.load(open(inf))
i["deleted_at"] = 1
open(inf, "w").write(json.dumps(i))
rt = shutil.rmtree


def deny(*k, **w):
    raise PermissionError(13, "Permission denied")


shutil.rmtree = deny
assert core.purge_old() == 0
shutil.rmtree = rt
i["deleted_at"] = time.time()
open(inf, "w").write(json.dumps(i))
assert core.restore(a["id"])[0]
# 7 two at once: the second waits its turn or says so
with core._store_lock(core.BIN) as mine:
    assert mine
    assert core.restore(a["id"]) == (False, core.BUSY)
# 8 an archive on an unplugged drive is not quietly made again somewhere else
ok, m = core.archive_files(a, {})
assert ok, m
assert core.unarchive_files(a["id"])[0]
assert os.path.exists(core.ARCHIVE + "/" + core.MARK)
shutil.rmtree(core.ARCHIVE)
os.makedirs(core.ARCHIVE)
r = core.archive_files(a, {})
assert not r[0] and "unplugged" in r[1] and os.path.exists(a["path"]), r
# 9 odd files never empty the list
p = ss[2]["path"]
open(p, "a").write(
    L(type="custom-title", customTitle=123)
    + L(type="user", cwd=["x"], message=5)
    + '{"type":"user","message":{"content":"half \\ud83d emoji"},"timestamp":7}\n'
)
n = len(ss)
s = core.all_sessions()
assert len(s) == n
json.dumps(s, ensure_ascii=False).encode()
rm = core.read_meta


def boom(path, before=None):
    if path == p:
        raise TypeError("odd")
    return rm(path, before)


open(p, "a").write("x\n")
core.read_meta = boom
assert len(core.all_sessions()) == n - 1
core.read_meta = rm
core.atomic_write = full
assert len(core.all_sessions()) == n, "a full disk"
core.atomic_write = aw
# 10 search: half an emoji, an empty list, a damaged index, every session counted
s = core.all_sessions()
search.update(s)
c = lambda q="select count(*) from msgs": search.reader().execute(q).fetchone()[0]
n0 = c()
assert n0 > 10 and search.search("half")
search.update([])                       # every session gone (all deleted): so is their text
assert c() == 0
search.update(s)
assert c() == n0
for x in s:
    open(x["path"], "a").write(
        "".join(
            L(type="user", timestamp="2026-12-03T10:00:00Z", message={"content": f"zebra {k}"})
            for k in range(80)
        )
    )
s = core.all_sessions()
search.update(s)
h = search.search("zebra", limit=50)
assert len(h) == len(s) and all(v[0] == 80 for v in h.values()), {k: v[0] for k, v in h.items()}
rx = search._index_file
search._index_file = lambda db, sid, path, off: (
    (_ for _ in ()).throw(UnicodeEncodeError("utf-8", "x", 0, 1, "bad"))
    if sid == s[0]["id"]
    else rx(db, sid, path, off)
)
for x in s[:2]:
    open(x["path"], "a").write(
        L(type="user", timestamp="2026-12-03T10:00:00Z", message={"content": "quagga"})
    )
search.update(core.all_sessions())
search._index_file = rx
assert s[1]["id"] in search.search("quagga") and s[0]["id"] not in search.search("quagga")
search.update(core.all_sessions())
assert s[0]["id"] in search.search("quagga")
open(search.DB, "wb").write(b"rubbish" * 2000)
[os.unlink(search.DB + e) for e in ("-wal", "-shm") if os.path.exists(search.DB + e)]
search.update(core.all_sessions())
assert c() >= n0 and os.path.exists(search.DB + ".bad")
# 11 names and favourites survive a damaged state file
core.update_state(lambda st: st["names"].update(x="Keep me"))
bak = core.STATE_FILE + ".bak"
[os.unlink(bak) for _ in [0] if os.path.exists(bak)]
core.update_state(lambda st: None)
assert os.path.exists(bak)
open(core.STATE_FILE, "w").close()
assert core.load_state()["names"]["x"] == "Keep me"
core.update_state(lambda st: st["fav"].append("f"))
st = core.load_state()
assert st["names"]["x"] == "Keep me" and "f" in st["fav"] and os.path.exists(core.STATE_FILE + ".bad")
for bad in ("[]", "5", '{"lost":null,"names":[],"fav":{}}'):
    open(core.STATE_FILE, "w").write(bad)
    st = core.load_state()
    assert isinstance(st["lost"], dict) and isinstance(st["names"], dict) and isinstance(st["fav"], list)
# 12 settings that can't be read are never written over
open(config.CONFIG_FILE, "w").write('{"todo_file": "x",}')
assert (
    "can't be read" in core.set_own_device("cpu") and open(config.CONFIG_FILE).read() == '{"todo_file": "x",}'
)
open(config.CONFIG_FILE, "w").write('{"todo_file": "x"}')
assert core.set_own_device("cpu") == "" and json.load(open(config.CONFIG_FILE)) == {
    "todo_file": "x",
    "own_server_device": "cpu",
}
# 13 whatever the local model answers
sid = s[0]["id"]
os.makedirs(core.SUMMARY_DIR, exist_ok=True)
for bad in (
    [],
    "text",
    None,
    {"group": ["x"], "waiting_on_you": "Reply to Sam"},
    {"waiting_on_you": [{"a": 1}, "real"], "group": 5},
):
    open(core.summary_path(sid), "w").write(json.dumps({"size": 1, "summary": bad}))
    assert len(core.all_sessions()) == len(s)
    core.waiting_items(by(sid), core.load_state())
    core.needs_summary(by(sid))
open(core.summary_path(sid), "w").write(
    json.dumps({"size": 1, "summary": {"waiting_on_you": "Reply to Sam"}})
)
assert core.waiting_items(by(sid), core.load_state()) == ["Reply to Sam"]
# 14 a name given long ago is kept, however much is written after it
t = ss[6]["path"]
open(t, "a").write(L(type="custom-title", customTitle="My old name"))
assert by(ss[6]["id"])["title"] == "My old name"
open(t, "a").write((L(type="system", pad="y" * 900) * 5200))
assert by(ss[6]["id"])["title"] == "My old name"
os.unlink(core.INDEX)
assert by(ss[6]["id"])["title"] == "My old name"
# 15 who is open: an odd record, a version path, a clock change
os.makedirs(core.LIVE_DIR, exist_ok=True)
for k, bad in enumerate(("null", "[]", '{"pid":null}', '{"pid":1,"sessionId":[]}', "")):
    open(f"{core.LIVE_DIR}/9{k}.json", "w").write(bad)
core.live_sessions()
pr = subprocess.Popen(["bash", "-c", "exec -a /x/claude/versions/2.1.50 sleep 30"])
time.sleep(0.4)
assert core._is_claude(pr.pid)
core._last_live["98.json"] = ("live1", {"pid": pr.pid, "kind": "interactive", "status": "idle"})
open(core.LIVE_DIR + "/98.json", "w").write('{"pid":')
assert "live1" in core.live_sessions(), "half-written: still counts as open"
pr.kill()
pr.wait()
assert "live1" not in core.live_sessions()
assert (
    core.this_boot(core.boot_id())
    and core.this_boot(core.boot_time())
    and not core.this_boot(core.boot_time() - 9999)
    and not core.this_boot("other")
)
# 16 closing one by one before a restart keeps the full list
lv = lambda *i: {k: {"kind": "interactive", "cwd": "/", "name": k} for k in i}
real_live = core.live_sessions
core.live_sessions = lambda: lv("a", "b", "c")
core.snapshot(lv("a", "b", "c"), [])
core.expect_closed()
core.live_sessions = lambda: lv("a")
core.snapshot(lv("a"), [])
core.live_sessions = real_live
assert len(json.load(open(core.OPEN_SET))["sessions"]) == 3
# 17 the family scan: one odd file, and no slower for many sessions
open(ss[3]["path"], "a").write('["tool_use","HANDOVER"]\n')
loads = [0]
ls = core.load_state
core.load_state = lambda: (loads.__setitem__(0, loads[0] + 1), ls())[1]
family.suggest(core.all_sessions())
assert loads[0] < 12, loads
core.load_state = ls
assert (
    core.short_dir(H + "2/x") == H + "2/x" and core.short_dir(H + "/x") == "~/x" and core.short_dir(H) == "~"
)
# 18 an alert on an older system goes out without its button
calls = []


class R:
    def __init__(s, c):
        s.returncode, s.stdout, s.stderr = c, "", ""


wr = watch.subprocess.run
watch.subprocess.run = lambda a, **k: (calls.append(a), R(1 if "-A" in a else 0))[1]
watch.notify("t", "b", {"id": "x", "title": "t"}, {})
time.sleep(0.6)
watch.subprocess.run = wr
assert len(calls) == 2 and "-A" not in calls[1] and "show=Show" not in calls[1], calls
print("ALL PASSED")
