import os, sys, json, time, subprocess, traceback

H = os.environ["HOME"]
assert H == os.environ["SB_TEST_HOME"]
sys.path.insert(0, os.environ["SB_CODE"])
from musterpoint import core, handover as h, retire, agents, claims, phone, search, context, activity

h.SETTLE = 0
SOCK = "sbtest56"
real = subprocess.run


def run(a, *k, **w):  # every tmux call goes to a PRIVATE server
    if a and a[0] == "tmux":
        a = ["tmux", "-L", SOCK] + a[1:]
    return real(a, *k, **w)


subprocess.run = run
# 1 messages keep their line breaks, spaces and tabs; Enter comes once, at the end
fake = H + "/fake.py"
rec = H + "/typed.txt"
open(fake, "w").write(f"""
import sys,os,tty,select
sys.stdout.write("\\x1b[?2004h"+"─"*30+"\\r\\n❯ \\r\\n"+"─"*30+"\\x1b[A\\x1b[2C"); sys.stdout.flush(); tty.setraw(0); b=b""
import time; end=time.time()+60
while time.time()<end:
    if select.select([0],[],[],.2)[0]:
        d=os.read(0,65536); b+=d; open({rec!r},"wb").write(b); sys.stdout.write("\\x1b[2K\\r❯ " if d.endswith(b"\\r") else "[Pasted text]"); sys.stdout.flush()
""")


def start():
    run(["tmux", "-f", "/dev/null", "new-session", "-d", "-s", "t", "-x", "120", "-y", "30", "python3", fake])
    time.sleep(1.2)
    pane = real(
        ["tmux", "-L", SOCK, "list-panes", "-t", "t", "-F", "#{pane_id} #{pane_pid}"],
        capture_output=True,
        text=True,
    ).stdout.split()
    me = {"status": "idle", "tmux": "t." + pane[0], "pid": int(pane[1])}
    core.live_sessions = lambda: {"t": dict(me)}      # the pretend session counts as open
    return pane[0], me


try:
    pane, lv = start()
    msg = 'if ok:\n    print("a  b")\n\treturn 1\nreturn 0'
    r = h._type(lv, pane, "\n" + msg + "\n\n")
    time.sleep(0.5)
    got = open(rec, "rb").read()
    assert r[0] and got == b"\x1b[200~" + msg.encode() + b"\x1b[201~\r", (r, got)
    real(["tmux", "-L", SOCK, "kill-session", "-t", "t"])
    os.unlink(rec)
    pane, lv = start()
    assert h._type(lv, pane, 'print("a  b")  ')[0]
    time.sleep(0.5)
    assert open(rec, "rb").read() == b'print("a  b")\r'
    assert not real(
        ["tmux", "-L", SOCK, "list-buffers"], capture_output=True, text=True
    ).stdout.strip(), "no leftover paste"
    real(["tmux", "-L", SOCK, "kill-session", "-t", "t"])
    os.unlink(rec)
    pane, lv = start()
    assert not h._type(lv, pane, "  \n ")[0] and not os.path.exists(rec)
    r = h._type(lv, pane, "one\x1b[201~\rtwo")
    time.sleep(0.5)
    got = open(rec, "rb").read()
    assert got.count(b"\x1b[201~") == 1 and got.count(b"\r") == 1, got
    real(["tmux", "-L", SOCK, "kill-session", "-t", "t"])
    pane, lv = start()
    subprocess.run = lambda a, *k, **w: (
        real(["false"]) if a[:2] == ["tmux", "send-keys"] and a[-1] == "Enter" else run(a, *k, **w)
    )
    r = h._type(lv, pane, "hello")
    assert not r[0] and "Enter" in r[1], r
finally:
    subprocess.run = run
    real(["tmux", "-L", SOCK, "kill-server"], capture_output=True)
# 2 retire looks at every file, however many
R = H + "/repo"
os.makedirs(R)
G = lambda *a: real(
    ["git", "-C", R, "-c", "user.name=t", "-c", "user.email=t@t", *a],
    capture_output=True,
    text=True,
    check=True,
).stdout
G("init", "-q", "-b", "main")
names = [f"{R}/f{i:03}.txt" for i in range(205)]
for n in names:
    open(n, "w").write("x")
G("add", ".")
G("commit", "-qm", "x")
real(["git", "init", "-q", "--bare", H + "/bare"], check=True)
G("remote", "add", "o", H + "/bare")
G("push", "-qu", "o", "main")
s = dict(core.all_sessions()[0], cwd=R)


def wrote(ns):
    open(s["path"], "a").write(
        "".join(
            json.dumps(
                {
                    "type": "assistant",
                    "message": {
                        "content": [{"type": "tool_use", "name": "Write", "input": {"file_path": n}}]
                    },
                }
            )
            + "\n"
            for n in ns
        )
    )


wrote(names)
retire.TEMP = ()
f = dict((t, m) for m, t in retire.check(s, [], {})["facts"])
assert any("committed and pushed" in t for t in f), f
open(R + "/zz.txt", "w").write("new")
wrote([R + "/zz.txt"])
c = retire.check(s, [], {})
assert c["verdict"] == "not yet" and any("aren't in git" in t and "zz.txt" in t for _m, t in c["facts"]), c
open(names[203], "a").write("y")
assert any("aren't committed" in t for _m, t in retire.check(s, [], {})["facts"])
# 3 a message that begins with "<" is yours; Claude Code's own notes are not
U = lambda t, **k: dict({"type": "user", "message": {"content": t}}, **k)
for t in ("<b>Make this bold</b>", "<pasted_content id=1>x</pasted_content>", "<3 thanks"):
    assert core._prompt_text(U(t)) == t
for t in (
    "<task-notification>x",
    "<command-name>/clear</command-name>",
    "<local-command-stdout>",
    "<system-reminder>\nx",
    "<bash-input>ls</bash-input>",
):
    assert core._prompt_text(U(t)) == "", t
assert (
    core._prompt_text({"type": "user", "message": []}) == ""
    and core._prompt_text({"type": "user"}) == ""
    and core._prompt_text(U(5)) == ""
)
# 4 lines that are JSON but not records break nothing
p = s["path"]
open(p, "a").write(
    "".join(
        x + "\n"
        for x in (
            "[]",
            "5",
            '"user"',
            "null",
            '{"type":"user","message":[]}',
            '["tool_use","user","assistant"]',
            '{"type":"assistant","message":"x"}',
            '{"type":"assistant","message":{"content":[{"type":"text","text":null}]}}',
            '{"type":"user","message":{"content":[{"type":"tool_result","tool_use_id":"q","content":7}]}}',
            '["compact_boundary","usage","model","assistant"]',
        )
    )
)
ss = core.all_sessions()
assert any(x["id"] == s["id"] for x in ss)
core.transcript(p)
search.update(ss)
context.read(p)
activity.line(s, {"status": "busy", "since": 0})
activity.files(s)
core.model_of(s) if hasattr(core, "model_of") else 0
retire.check(s, [], {})
# 5 an older Aider chat is never opened as if it were the newest
A = H + "/aid"
os.makedirs(A)
af = A + "/" + agents.AIDER_FILE
open(af, "w").write(
    "\n# aider chat started at 2026-11-01 10:00:00\n\n#### one\n\nyes\n\n# aider chat started at 2026-11-02 10:00:00\n\n#### two\n\nok\n"
)
agents.program = lambda a: "/bin/aider"
ch = agents._aider_chats(open(af).read())
assert len(ch) == 2, ch
old, new = [f"{af}#{ch[n][0]}#{n}" for n in (0, 1)]
assert (
    agents.command("aider", old)[0] is None
    and "older" in agents.command("aider", old)[1]
    and agents.command("aider", new)[0] == ["/bin/aider", "--restore-chat-history"]
)


# 6 one odd chat does not stop the others from being read
def two():
    yield "good", [1], time.time(), (lambda: iter([agents._user("hello", "2026-12-01T00:00:00Z", "/tmp")]))


def odd():
    yield "bad", [1], time.time(), (lambda: (_ for _ in ()).throw(AttributeError("list")))


agents.SOURCES = {"codex": lambda: list(odd()) + list(two())}
agents.sync(force=True)
assert [r for _a, _i, r, _c in agents.places()] == ["good"]
# 7 answers are never stranded by a crash, and finished ones keep no secrets
live = {s["id"]: {"status": "idle", "tmux": "t.%1", "pid": 1, "kind": "interactive"}}
core._pane = lambda lv: "%1"
cid = claims.add(s["id"], "Give me the key", "answer", "token sk-ant-api03-" + "a" * 60)


class Boom(BaseException):
    pass


def crash(lv, t):
    raise Boom()


try:
    claims.deliver(live, crash)
except Boom:
    pass
assert claims.all_claims()[cid]["state"] == "sending" and claims.deliver(live, crash) == []
core.update_state(lambda st: st["claims"][cid].update(asked=time.time() - 999))
assert (
    claims.deliver(live, lambda lv, t: (True, "asked")) == [(s["id"], 1)]
    and claims.all_claims()[cid]["state"] == "asked"
)
open(claims.file_of(cid), "w").write('{"verdict":"received","evidence":"it changes the settings file"}')
claims.collect()
c = claims.all_claims()[cid]
assert c["state"] == "received" and "aaaaaaaa" not in json.dumps(c), c
# 8 a first message is not kept in the saved settings
core.atomic_write(core.PRESETS, json.dumps({"_last": {"message": "secret", "cwd": "/x"}}))
o = {"message": "private", "cwd": "/tmp"}
core.save_preset("mine", o)
assert (
    "secret" not in open(core.PRESETS).read()
    and "private" not in open(core.PRESETS).read()
    and o["message"] == "private"
    and core.load_presets()["mine"] == {"cwd": "/tmp"}
)
# 9 one device guessing wrongly does not lock out another, but guessing is still limited
phone.set_passcode("long enough")
site = phone.Site(local=True)
bad = [site.sign_in("x", f"100.64.0.1")[1] for _ in range(phone.TRIES + 2)]
assert (
    "Too many" in bad[-1]
    and site.sign_in("long enough", "100.64.0.2")[0]
    and "Too many" in site.sign_in("long enough", "100.64.0.1")[1]
)
for n in range(60):
    site.sign_in("x", f"100.64.1.{n}")
assert (
    "Too many" in site.sign_in("x", "100.64.9.9")[1] and sum(map(len, site.wrong.values())) <= phone.TRIES_ALL
)
t0 = time.time
time.time = lambda: t0() + phone.LOCK_SECS + 5
assert site.sign_in("long enough", "100.64.0.1")[0]
time.time = t0
# 10 search keeps what it has read, also after a clean; an older index is read again once, counts kept
cnt = lambda q="select count(*) from msgs": search.connect().execute(q).fetchone()[0]
ss = core.all_sessions()
search.update(ss)
n = cnt()
u = cnt("select sum(output) from usage")
assert n > 10
search.update(ss, clean=True)
assert cnt() == n and cnt() == n and search.update(ss)[0] == 0
d = search.connect()
d.execute("PRAGMA user_version = 3")
d.commit()
d.close()
assert cnt() == 0
search.update(ss)
assert cnt() == n and cnt("select sum(output) from usage") == u and cnt("PRAGMA user_version") == 5
d = search.connect()
d.execute("PRAGMA user_version = 2")
d.commit()
d.close()
search.update(ss)
search.update(ss)
assert cnt() == n, cnt()
open(ss[0]["path"], "a").write(
    json.dumps(U("<pasted_content>zebrafish</pasted_content>", timestamp="2026-12-03T12:00:00Z")) + "\n"
)
search.update(core.all_sessions())
assert cnt("select count(*) from msgs where text like '%zebrafish%'") == 1
print("ALL PASSED")
