import os, sys, json, sqlite3, time, hashlib, uuid

H = os.environ["HOME"]
assert H == os.environ["SB_TEST_HOME"]
P = "Zq7!fakepass"
C = H + "/.codex/sessions/2026/12/01"
os.makedirs(C)
os.makedirs(H + "/proj")
ids = [str(uuid.uuid4()) for _ in range(5)]


def cx(i, meta, msgs):
    f = f"{C}/rollout-{i}.jsonl"
    L = [
        {
            "timestamp": "2026-12-01T10:00:00Z",
            "type": "session_meta",
            "payload": dict({"id": ids[i], "cwd": H + "/proj", "source": "cli"}, **meta),
        }
    ]
    for r, t in msgs:
        L.append(
            {
                "timestamp": "2026-12-01T10:00:01Z",
                "type": "response_item",
                "payload": {"type": "message", "role": r, "content": [{"type": "input_text", "text": t}]},
            }
        )
    L.append(
        {
            "type": "response_item",
            "timestamp": "x",
            "payload": {"type": "custom_tool_call", "name": "shell", "input": "ls -la"},
        }
    )
    open(f, "w").write("\n".join(map(json.dumps, L)) + "\nbroken{\n")
    return f


f0 = cx(
    0,
    {},
    [
        ("developer", "SYSTEM RULES"),
        ("user", "<environment_context>x"),
        ("user", "# AGENTS.md instructions"),
        ("user", f"find the walrus, password is {P}"),
        ("assistant", "found the walrus"),
    ],
)
cx(1, {"source": {"subagent": {"other": "guardian"}}}, [("user", "helper")])
cx(2, {"parent_thread_id": ids[0]}, [("user", "child")])
cx(3, {}, [("developer", "only rules")])
open(C + "/bad.jsonl", "w").write("not json\n")
open(H + "/.codex/session_index.jsonl", "w").write(
    json.dumps({"id": ids[0], "thread_name": "Walrus hunt"}) + "\n"
)
os.makedirs(H + "/.local/share/opencode")
DB = H + "/.local/share/opencode/opencode.db"
db = sqlite3.connect(DB)
db.execute("create table session_v2(id,parent_id,directory,title,time_created,time_updated)")
db.execute("create table session_message(id,session_id,type,seq,time_created,data)")
db.execute(
    "insert into session_v2 values('ses_abc123',null,?,'Paint the fence',1764600000000,1764600100000)",
    (H + "/proj",),
)
db.execute("insert into session_v2 values('ses_kid','ses_abc123','/x','kid',1,1)")
db.execute("insert into session_v2 values('bad;id',null,'/x','evil',1,1)")
for n, (k, d) in enumerate(
    [
        ("system", {"text": "RULES"}),
        ("user", {"text": "paint it green", "time": {"created": 1764600000000}}),
        ("assistant", {"content": [{"type": "text", "text": "Done in green"}]}),
        ("shell", {"command": "ls"}),
    ]
):
    db.execute(
        "insert into session_message values(?,?,?,?,?,?)",
        (n, "ses_abc123", k, n, 1764600000000, json.dumps(d)),
    )
db.commit()
db.close()


def print_of(d):
    return {
        os.path.join(r, f): hashlib.sha256(open(os.path.join(r, f), "rb").read()).hexdigest()
        for r, _, fs in os.walk(d)
        for f in fs
    }


src = lambda: (print_of(H + "/.codex"), hashlib.sha256(open(DB, "rb").read()).hexdigest())
before = src()
claude0 = print_of(H + "/.claude")
sys.path.insert(0, os.environ["SB_CODE"])
from musterpoint import core, agents as a, search, handover as h, claims, retire
core.OPENING = 0  # these tests open the same session many times

assert a.CODEX.startswith(H) and a.OPENCODE_DB == DB
ss = core.all_sessions()
cs = [s for s in ss if s.get("agent") == "codex"]
os_ = [s for s in ss if s.get("agent") == "opencode"]
assert len(cs) == 1 and len(os_) == 1 and len(ss) == 12, (len(cs), len(os_), len(ss))
s, o = cs[0], os_[0]
assert (
    s["title"] == "Walrus hunt"
    and s["cwd"] == H + "/proj"
    and o["title"] == "Paint the fence"
    and s["id"] != ids[0]
    and core.SESSION_ID.match(o["id"])
)
assert (
    oct(os.stat(s["path"]).st_mode & 0o777) == "0o600"
    and "fakepass" not in open(s["path"]).read()
    and "SYSTEM RULES" not in open(s["path"]).read()
    and "AGENTS.md" not in open(s["path"]).read()
)
search.update(ss)
assert (
    s["id"] in search.search("walrus")
    and o["id"] in search.search("green")
    and b"fakepass" not in open(search.DB, "rb").read()
)
t = core.transcript(s["path"])
assert [x["role"] for x in t] == ["user", "claude", "tool"], t
assert "found the walrus" in core.digest(s["path"]) and not core.is_small(s)
got = []
core._launch = lambda c, title, cwd, tag, *k: (got.append((c, cwd)), (True, "ok"))[1]
a.program = lambda n: "/x/" + n
assert (
    core.open_session(s)[0]
    and got[-1][0] == f"/x/codex resume {ids[0]}"
    and core.open_session(o)[0]
    and got[-1][0] == "/x/opencode --session ses_abc123"
)
core.open_session(s, message="hi; rm -rf ~")
assert got[-1][0].endswith("-- 'hi; rm -rf ~'")
for r in (
    core.move_to_bin(s, {}),
    core.archive_files(o, {}),
    core.rehome(s, H + "/proj", {}),
    h.start(s, {})[:2],
    core.open_session(s, fork=True),
):
    assert not r[0] and "only with Claude" in r[1], r
assert retire.check(s, ss, {})["verdict"] == "look first"
assert not h.type_into({"kind": "agent", "tmux": "", "status": "idle", "pid": 1}, "x")[0]
assert src() == before and print_of(H + "/.claude") == claude0, "their files and Claude's untouched"
# changes, disappearance, locked or odd database
m = os.stat(s["path"]).st_mtime
open(f0, "a").write(
    json.dumps(
        {
            "type": "response_item",
            "timestamp": "2026-12-02T10:00:00Z",
            "payload": {"type": "message", "role": "user", "content": [{"text": "second question"}]},
        }
    )
    + "\n"
)
a.sync(True)
assert "second question" in open(s["path"]).read()
k = sqlite3.connect(DB)
k.execute("alter table session_message rename to gone")
k.commit()
a.sync(True)
assert os.path.exists(o["path"]), "odd database keeps the old copy"
assert len(core.all_sessions()) == 12
os.unlink(f0)
a.sync(True)
assert not os.path.exists(s["path"]) and len(core.all_sessions()) == 11
t0 = time.time()
[a.sync(True) for _ in range(5)]
print("5 looks took", round(time.time() - t0, 2), "s")
import subprocess, signal

p = subprocess.Popen(["bash", "-c", "exec -a opencode sleep 20 ses_abc123"], stderr=subprocess.DEVNULL)
p2 = subprocess.Popen([sys.executable, "-c", "import time;time.sleep(15)"], executable=sys.executable)
p.wait()
q = subprocess.Popen(
    ["bash", "-c", "exec -a /x/opencode python3 -c 'import time;time.sleep(12)' --session ses_abc123"]
)
time.sleep(1)
l = core.live_sessions()
assert o["id"] in l and l[o["id"]]["kind"] == "agent", l.keys()
rec = core.snapshot({o["id"]: l[o["id"]]})
assert rec is None or o["id"] not in [x["id"] for x in rec["sessions"]], "never in the reopen list"
assert not core.set_remote(o["id"], True)[0]
q.kill()
p2.kill()
print("ALL PASSED")
