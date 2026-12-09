import os, sys, json, time, subprocess, threading, sqlite3

H = os.environ["HOME"]
assert H == os.environ["SB_TEST_HOME"]
sys.path.insert(0, os.environ["SB_CODE"])
from musterpoint import core, claims as c, todo, context, handover as h, retire, search, voice
from musterpoint.redact import redact

P = "Zq7!fakepass"
bad = 0
for t in [
    f"DB_PASSWORD={P}",
    f"POSTGRES_PASSWORD='{P}'",
    f"aws_secret_access_key = {P}",
    f'"client_secret": "{P}"',
    f"GITHUB_TOKEN={P}",
    f"Authorization: Bearer Zq7fakepassabcdef",
    f"cmd --password {P}",
    f"password is: {P}",
    f"redis://:{P}@host",
    f"password: a1,{P}",
    f"my password is {P}",
    f'password: "{P}"',
]:
    if "fakepass" in redact(t):
        bad += 1
        print("SURVIVES", redact(t))
for k in ["sk_live_" + "a1" * 12, "glpat-" + "a1" * 10, "npm_" + "a1" * 18, "ghp_" + "Ab3" * 12]:
    assert redact("x " + k) == "x [hidden]", k
for t in [
    "the password is wrong, try again",
    "Password: \nAuthenticating",
    "token count is 1000000",
    "https://example.com:8080/a@b",
    "sk-learn and task-force",
    "secret: nobody knows",
]:
    if redact(t) != t:
        bad += 1
        print("CHANGED", t, "->", redact(t))
for big in ["A" * 300000, "a.b-" * 40000, "password" * 20000, "http" * 60000, "eyJ" + "a" * 200000]:
    t = time.time()
    redact(big)
    d = time.time() - t
    assert d < 1.5, (big[:8], d)
# to-do
f = H + "/t.md"
open(f, "wb").write(b"## A\r\n- [ ] Type: one \xff\r\n- [ ] Decide: name?\r\n## B\r\n- [ ] Run tests\r\n")
L = todo.load(f)
L[0]["text"].encode()
todo.answer(f, L[0], "ran it")
todo.answer(f, todo.load(f)[1], "Alice")
raw = open(f, "rb").read()
assert b"\xff" in raw and raw.count(b"\r\n") == 5 and b"\n\n" not in raw
L = todo.load(f)
assert [i["unchecked"] for i in L] == [True, False, False], L
todo.reopen(f, L[0], "missing")
b = open(f, "rb").read()
assert b"answered" in b and b"ran it" in b and b"- [ ] Type" in b
g = H + "/w.md"
open(g, "w").write("- [ ] Write 'not checked yet' on it\n")
todo.answer(g, todo.load(g)[0], "ok")
todo.checked(g, todo.load(g)[0], "saw it")
assert "Write 'not checked yet' on it" in open(g).read()
# context
assert (
    context.window_for("claude-opus-5-5") == 1000000
    and context.window_for("claude-sonnet-4-20250514") == 200000
    and context.window_for("claude-opus-4-1") == 200000
    and context.window_for("claude-sonnet-4-6") == 1000000
    and context.window_for("new-model") == 0
)
# claims
s = core.all_sessions()[0]
a = c.add("sid1", "x", "answer", "1")
core.update_state(lambda st: st["claims"][a].update(state="asked"))
assert c.add("sid1", "x", "answer", "2") == a and c.all_claims()[a]["text"] == "1"
it = {"raw": "- [x] Run tests", "section": "A", "text": "Run tests"}
ids, _ = c.ask_about_todo([it, dict(it, section="B"), dict(it)])
assert len(ids) == 2 == len(set(ids))
q = c.add("sid2", "y", "answer", "z")
n = os.stat(core.STATE_FILE).st_mtime_ns
c.deliver({"sid2": {"status": "idle", "tmux": ""}}, None)
m = os.stat(core.STATE_FILE).st_mtime_ns
c.deliver({"sid2": {"status": "idle", "tmux": ""}}, None)
assert "plain terminal" in c.all_claims()[q]["why"] and os.stat(core.STATE_FILE).st_mtime_ns == m != n
# handover
ho = H + "/ho.md"
body = "\n".join("# " + x + "\nok" for x in h.SECTIONS) + "\n" + h.END
open(ho, "w").write(body)
assert not h.ready(ho)[0]
os.utime(ho, (1, time.time() - 60))
assert h.ready(ho)[0]
open(ho, "w").write(
    "\n".join("# " + x for x in h.SECTIONS[:-1]) + "\n```\n# " + h.SECTIONS[-1] + "\n```\n" + h.END
)
os.utime(ho, (1, time.time() - 60))
assert h.SECTIONS[-1] in h.ready(ho)[1]
assert h._inside(os.getpid(), os.getppid()) and not h._inside(os.getpid(), 999999)
# retire: ignored file, linked folder
retire.TEMP = ("/nothing/",)
R = H + "/repo"
os.makedirs(R)
G = lambda *x: subprocess.run(
    ["git", "-C", R, "-c", "user.name=t", "-c", "user.email=t@t", *x], check=True, capture_output=True
)
G("init", "-q")
open(R + "/.gitignore", "w").write(".env\n")
open(R + "/a", "w").write("1")
G("add", ".")
G("commit", "-qm", "x")
open(R + "/.env", "w").write("k")
os.symlink(R, H + "/lnk")
open(R + "/a", "w").write("2")


def wrote(x):
    open(s["path"], "a").write(
        json.dumps(
            {
                "type": "assistant",
                "message": {"content": [{"type": "tool_use", "name": "Write", "input": {"file_path": x}}]},
            }
        )
        + "\n"
    )


wrote(R + "/.env")
wrote(H + "/lnk/a")
t = " ".join(x for _, x in retire.check(s, [s], {})["facts"])
assert "aren't in git at all" in t and "aren't committed" in t and "committed and pushed" not in t, t
# index clean-up while another process writes; search doesn't clean
search.update(core.all_sessions())
db = sqlite3.connect(search.DB)
db.execute("INSERT INTO msgs(sid,role,ts,text) VALUES(?,'user','x',?)", (s["id"], f"yak password is {P}"))
db.execute("PRAGMA user_version=2")
db.commit()
db.close()
search.search("yak")
assert (
    b"fakepass" in open(search.DB, "rb").read() + open(search.DB + "-wal", "rb").read()
    if os.path.exists(search.DB + "-wal")
    else True
)
search.update(core.all_sessions())
r = b"".join(open(search.DB + x, "rb").read() for x in ("", "-wal") if os.path.exists(search.DB + x))
assert b"fakepass" not in r
# titles and old copies
q = s["path"]
open(q, "a").write(json.dumps({"type": "ai-title", "aiTitle": f"password is {P}"}) + "\n")
assert "fakepass" not in str([x for x in core.all_sessions()])
sp = core.summary_path(s["id"])
d = json.load(open(sp))
d["summary"]["about"] = f"password is {P}"
json.dump(d, open(sp, "w"))
assert core.scrub_old_copies() == 1 and "fakepass" not in open(sp).read() and core.scrub_old_copies() == 0
# lost: reopened then closed normally
mk = {"kind": "interactive"}
core.note_lost({"a": mk, "b": mk}, {})
assert set(core.lost_sessions({})) == {"a", "b"}
core.note_lost({}, {"a": mk, "b": mk})
core.note_lost({"a": mk, "b": mk}, {"b": mk})
assert core.lost_sessions({"b": mk}) == []
# microphone: recorder dies with its parent, and is started under a limit
code = "import sys,os,time;sys.path.insert(0,__import__('os').environ['SB_CODE'])\nfrom musterpoint import voice\nvoice._recorder=lambda p:['sleep','300.25']\nr=voice.Recording();print(r.proc.pid,flush=True);time.sleep(60)"
p = subprocess.Popen([sys.executable, "-B", "-c", code], stdout=subprocess.PIPE, text=True)
pid = int(p.stdout.readline())
time.sleep(0.5)
kids = open(f"/proc/{pid}/task/{pid}/children").read().split()
assert kids
p.kill()
p.wait()
time.sleep(1.5)
print(
    "recorder stopped with parent:",
    not os.path.exists(f"/proc/{pid}"),
    not os.path.exists(f"/proc/{kids[0]}"),
    "| limit in command:",
    voice._guarded(["x"])[:7],
)
assert not os.path.exists(f"/proc/{kids[0]}")
print("bad:", bad)
assert not bad
print("ALL PASSED")
