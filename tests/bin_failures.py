import os, sys, json, errno, shutil, time, hashlib, subprocess

H = os.environ["HOME"]
assert H == os.environ["SB_TEST_HOME"]
sys.path.insert(0, os.environ["SB_CODE"])
from musterpoint import core as c

assert c.CLAUDE_DIR.startswith(H) and c.BIN.startswith(H)
core_live = lambda: {}
c.live_sessions = lambda *a, **k: {}


def extra(s):
    for rel, t in (
        ("file-history/%s/a.txt", "A"),
        ("file-history/%s/sub/b.txt", "B"),
        ("session-env/%s/e.txt", "E"),
        ("tasks/%s/t.json", "T"),
    ):
        p = os.path.join(c.CLAUDE_DIR, rel % s["id"])
        os.makedirs(os.path.dirname(p), exist_ok=True)
        open(p, "w").write(t + s["id"])


def snap(s):
    return {
        os.path.relpath(os.path.join(d, f), c.CLAUDE_DIR): hashlib.sha256(
            open(os.path.join(d, f), "rb").read()
        ).hexdigest()
        for r in c.session_files(s)
        for d, _, fs in (
            [(os.path.dirname(r), 0, [os.path.basename(r)])] if os.path.isfile(r) else os.walk(r)
        )
        for f in fs
    }


rn, cp, ct, drop = os.rename, shutil.copy2, shutil.copytree, c._drop


def xdev(a, b, *k, **w):
    if c.PART in str(a) or ".tmp" in str(a) or "/state/" in str(b) or str(b).endswith("info.json"):
        return rn(a, b)
    raise OSError(errno.EXDEV, "other drive")


full = lambda *a, **k: (_ for _ in ()).throw(OSError(errno.ENOSPC, "No space left on device"))
ss = [s for s in c.all_sessions()][:6]
[extra(s) for s in ss]
s = ss[0]
want = snap(s)
assert len(want) >= 5
for mode in ("same drive", "other drive"):
    os.rename = rn if mode == "same drive" else xdev
    ok, m = c.move_to_bin(s, {})
    assert ok, m
    assert not c.session_files(s) or not os.path.exists(s["path"])
    ok, m = c.restore(s["id"])
    assert ok and snap(s) == want, (mode, m)
print("plain moves ok")
# restore stops half way on a full disk, again and again, then works
os.rename = xdev
assert c.move_to_bin(s, {})[0]
n = [0]


def few(a, b, *k, **w):
    n[0] += 1
    if n[0] % 3 == 0:
        open(b, "w").write("half")
        raise OSError(errno.ENOSPC, "No space left on device")
    return cp(a, b, *k, **w)


shutil.copy2 = few
shutil.copytree = lambda a, b, *k, **w: ct(a, b, *k, **w) if k else ct(a, b, **dict(w, copy_function=few))
tries = 0
while True:
    ok, m = c.restore(s["id"])
    tries += 1
    if ok:
        break
    assert "Nothing is lost" in m and tries < 30, m
    i = json.load(open(os.path.join(c.BIN, s["id"], "info.json")))
    i["deleted_at"] = 1
    json.dump(i, open(os.path.join(c.BIN, s["id"], "info.json"), "w"))
    assert c.purge_old() == 0, "half-restored never purged"
assert snap(s) == want and not [f for r, _, fs in os.walk(c.CLAUDE_DIR) for f in fs if c.PART in f]
print("full disk: restored whole after", tries, "tries")
shutil.copy2, shutil.copytree = cp, ct
# binning hits a full disk: everything put back
s = ss[1]
want = snap(s)
n[0] = 1
shutil.copy2 = few
shutil.copytree = lambda a, b, *k, **w: ct(a, b, *k, **w) if k else ct(a, b, **dict(w, copy_function=few))
ok, m = c.move_to_bin(s, {})
shutil.copy2, shutil.copytree = cp, ct
if not ok:
    r = c.restore(s["id"]) if os.path.exists(os.path.join(c.BIN, s["id"])) else (True, "")
    assert snap(s) == want, (m, r)
print("bin on full disk:", ok, m[:80])


# a crash after each single step, both directions
class Crash(BaseException):
    pass


for direction in ("in", "out"):
    for step in range(1, 40):
        s = ss[2 + step % 4]
        want = snap(s)
        cnt = [0]

        def tick():
            cnt[0] += 1
            if cnt[0] == step:
                raise Crash

        def rn2(a, b, *k, **w):
            r = xdev(a, b, *k, **w)
            tick()
            return r

        def dr2(p):
            if os.path.isdir(p) and not os.path.islink(p):  # one file at a time: a crash can land half way
                for d, _, fs in os.walk(p, topdown=False):
                    for f in fs:
                        os.unlink(os.path.join(d, f))
                        tick()
                    os.rmdir(d)
            else:
                drop(p)
            tick()

        def cp2(a, b, *k, **w):
            r = cp(a, b, *k, **w)
            tick()
            return r

        if direction == "out":
            os.rename = xdev
            assert c.move_to_bin(s, {})[0]
        os.rename, c._drop, shutil.copy2 = rn2, dr2, cp2
        shutil.copytree = lambda a, b, *k, **w: (
            ct(a, b, *k, **w) if k else ct(a, b, **dict(w, copy_function=cp2))
        )
        done = False
        try:
            (c.move_to_bin(s, {}) if direction == "in" else c.restore(s["id"]))
            done = True
        except Crash:
            pass
        os.rename, c._drop, shutil.copy2, shutil.copytree = xdev, drop, cp, ct
        if os.path.exists(os.path.join(c.BIN, s["id"])):
            r = c.restore(s["id"])
            assert r[0] or "not in the Bin" in r[1], (direction, step, r)
        if os.path.isdir(os.path.join(c.BIN, s["id"])):
            assert not any(f for _, _, f in os.walk(os.path.join(c.BIN, s["id"], "files")))
            drop(os.path.join(c.BIN, s["id"]))
        got = snap(s)
        assert got == want, (direction, step, set(want) - set(got), [k for k in got if want.get(k) != got[k]])
        if done:
            break
    print("crash at every step,", direction, ": nothing lost over", step, "steps")
os.rename = rn
# a real clash is still refused
s = ss[0]
assert c.move_to_bin(s, {})[0]
os.makedirs(os.path.dirname(s["path"]), exist_ok=True)
open(s["path"], "w").write("new")
ok, m = c.restore(s["id"])
assert not ok and "already exists" in m and open(s["path"]).read() == "new"
# both places hold different text after a crash: neither is removed
c._drop(s["path"])
assert c.restore(s["id"])[0]
s = ss[1]
assert c.move_to_bin(s, {})[0]
ip = os.path.join(c.BIN, s["id"], "info.json")
i = json.load(open(ip))
rel = os.path.relpath(s["path"], c.CLAUDE_DIR)
i["placing"] = rel
json.dump(i, open(ip, "w"))
os.makedirs(os.path.dirname(s["path"]), exist_ok=True)
open(s["path"], "w").write("grown since")
ok, m = c.restore(s["id"])
assert (
    not ok
    and open(s["path"]).read() == "grown since"
    and os.path.getsize(os.path.join(c.BIN, s["id"], "files", rel)) > 20
)
# Show attaches to the session's own window
got = []
c.run_in_terminal = lambda t, cwd, argv: (got.append(argv), (True, ""))[1]
c._windows = lambda: []
rr = subprocess.run
subprocess.run = lambda a, *k, **w: (
    subprocess.CompletedProcess(a, 0, "", "") if a[0] == "tmux" else rr(a, *k, **w)
)
c.focus_session({"title": "x"}, {"tmux": "musterpoint:@2.%5", "name": "n"})
assert got[-1][-1] == "musterpoint:@2.%5", got
subprocess.run = rr
print("ALL PASSED")
