import os, sys, json, time, subprocess, shutil

H = os.environ["HOME"]
assert H == os.environ["SB_TEST_HOME"]
sys.path.insert(0, os.environ["SB_CODE"])
from musterpoint import core

# 1 the projects folder is a link to another place: Bin, archive and restore all work
P = core.PROJECTS
assert P.startswith(H)
real = H + "/otherdrive/projects"
os.makedirs(os.path.dirname(real))
shutil.move(P, real)
os.symlink(real, P)
s = core.all_sessions()[4]
before = open(s["path"]).read()
ok, msg = core.move_to_bin(s, {})
assert ok, msg
assert not os.path.exists(s["path"])
ok, msg = core.restore(s["id"])
assert ok, msg
assert open(s["path"]).read() == before and os.path.exists(real + "/" + os.path.relpath(s["path"], P))
ok, msg = core.archive_files(s, {})
assert ok, msg
ok, msg = core.unarchive_files(s["id"])
assert ok and open(s["path"]).read() == before, msg
# 2 one session's own folder is a link out: refused before anything moves
d = os.path.dirname(s["path"])
out = H + "/elsewhere"
shutil.move(os.path.realpath(d), out)
os.symlink(out, os.path.join(real, os.path.basename(d)))
ok, msg = core.move_to_bin(s, {})
assert not ok and "link" in msg and "nothing moved" in msg, msg
assert open(s["path"]).read() == before and not os.path.exists(os.path.join(core.BIN, s["id"]))
os.unlink(os.path.join(real, os.path.basename(d)))
shutil.move(out, os.path.join(real, os.path.basename(d)))
# 3 a record that points elsewhere is still refused
for bad in ("../x", "projects/../../x", "/etc/passwd", "projects", "projects//x", "", "."):
    assert not core._belongs(bad), bad
ok, _ = core.move_to_bin(s, {})
assert ok
inf = os.path.join(core.BIN, s["id"], "info.json")
i = json.load(open(inf))
good = i["moved"]
for bad in (["../../x"], ["projects/../../x"], [5], ["/etc/passwd"]):
    i["moved"] = bad
    open(inf, "w").write(json.dumps(i))
    r = core.restore(s["id"])
    assert not r[0] and "outside" in r[1], r
i["moved"] = good
open(inf, "w").write(json.dumps(i))
assert core.restore(s["id"])[0] and open(s["path"]).read() == before
# 4 many moves at once: every one is remembered
ss = [x for x in core.all_sessions() if os.path.exists(x["path"])]
code = "import sys;sys.path.insert(0,__import__('os').environ['SB_CODE'])\nfrom musterpoint import core\nimport time\nL=core.load_homes\ndef slow():\n    h=L(); time.sleep(.15); return h\ncore.load_homes=slow\ns=[x for x in core.all_sessions() if x['id']==sys.argv[1]][0]\nprint(core.rehome(s,sys.argv[2],{}))"
tgt = H + "/newhome"
os.makedirs(tgt)
ps = [
    subprocess.Popen([sys.executable, "-B", "-c", code, x["id"], tgt], stdout=subprocess.PIPE, text=True)
    for x in ss
]
o = [p.communicate()[0] for p in ps]
assert all("True" in x for x in o), o
h = core.load_homes()
assert all(h.get(x["id"]) == tgt for x in ss), (len(h), len(ss))
print("ALL PASSED")
