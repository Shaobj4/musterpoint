import os, sys, json, sqlite3, hashlib, time, shutil, traceback

H = os.environ["HOME"]
assert H == os.environ["SB_TEST_HOME"]
P = "Zq7!fakepass"
proj = H + "/proj"
os.makedirs(proj)
D = H + "/.local/share"
U = "783c0e06-a722-4937-ac8c-e70be95de45d"
C = "f332fd85-cdd8-44e7-a81e-b0a7f2d8cab8"
os.makedirs(D + "/goose/sessions")
g = sqlite3.connect(D + "/goose/sessions/sessions.db")
g.execute("create table sessions(id,name,working_dir,updated_at,parent_session_id,session_type)")
g.execute(
    "create table messages(id integer primary key,session_id,role,content_json,created_timestamp,metadata_json)"
)
g.execute(
    "insert into sessions values('20261203_1','Goose picnic',?,'2026-12-03 21:29:43',null,'user')", (proj,)
)
g.execute(
    "insert into sessions values('20261203_2','sub',?,'2026-12-03 21:29:43','20261203_1','user')", (proj,)
)
g.execute("insert into sessions values('--evil','x','/','2026-12-03 21:29:43',null,'user')")
for r, c, m in (
    ("user", [{"type": "text", "text": "pack the picnic, password is " + P}], {"userVisible": True}),
    (
        "assistant",
        [
            {"type": "text", "text": "packed"},
            {
                "type": "toolRequest",
                "id": "1",
                "toolCall": {"status": "success", "value": {"name": "shell", "arguments": {"command": "ls"}}},
            },
        ],
        {"userVisible": True, "inference": {"requestedModel": "gm-1"}},
    ),
    ("user", [{"type": "text", "text": "HIDDENNOTE"}], {"userVisible": False}),
):
    g.execute(
        "insert into messages(session_id,role,content_json,created_timestamp,metadata_json) values('20261203_1',?,?,1796333355,?)",
        (r, json.dumps(c), json.dumps(m)),
    )
g.commit()
g.close()
q = H + "/.qwen/projects/-x/chats"
os.makedirs(q)
open(f"{q}/{U}.jsonl", "w").write(
    "\n".join(
        json.dumps(x)
        for x in [
            {
                "type": "user",
                "provenance": "real_user",
                "cwd": proj,
                "timestamp": "2026-12-03T21:00:00Z",
                "message": {"role": "user", "parts": [{"text": "qwen riddle"}]},
            },
            {"type": "system", "cwd": proj, "message": {"role": "user", "parts": [{"text": "SYSTEMNOTE"}]}},
            {"type": "user", "provenance": "tool", "cwd": proj, "message": {"parts": [{"text": "TOOLTEXT"}]}},
            {
                "type": "assistant",
                "cwd": proj,
                "timestamp": "2026-12-03T21:00:05Z",
                "model": "/m/qm.gguf",
                "message": {
                    "role": "model",
                    "parts": [
                        {"text": "THOUGHT", "thought": True},
                        {"text": "an answer"},
                        {"functionCall": {"name": "read", "args": {"p": 1}}},
                    ],
                },
            },
        ]
    )
    + "\nbroken{\n"
)
open(q + "/notes.jsonl", "w").write("{}")
os.makedirs(proj + "/.crush")
os.makedirs(D + "/crush")
json.dump(
    {
        "projects": [
            {"path": proj, "data_dir": proj + "/.crush"},
            {"path": "/gone", "data_dir": "/gone/.crush"},
            "odd",
        ]
    },
    open(D + "/crush/projects.json", "w"),
)
k = sqlite3.connect(proj + "/.crush/crush.db")
k.execute("create table sessions(id,parent_session_id,title,updated_at,message_count)")
k.execute("create table messages(id,session_id,role,parts,model,created_at)")
k.execute("insert into sessions values(?,null,'Crush the cans',1796333442,2)", (C,))
for r, p in (
    ("user", [{"type": "text", "data": {"text": "crush cans"}}, {"type": "finish", "data": {}}]),
    (
        "assistant",
        [
            {"type": "text", "data": {"text": "crushed"}},
            {"type": "tool_call", "data": {"name": "bash", "input": "ls"}},
        ],
    ),
    ("tool", [{"type": "tool_result", "data": {"content": "x"}}]),
):
    k.execute("insert into messages values('m',?,?,?,'cm',1796333385)", (C, r, json.dumps(p)))
k.commit()
k.close()
open(proj + "/.aider.chat.history.md", "w").write(
    "\n# aider chat started at 2026-12-01 10:00:00\n\n> Aider v0.86\n> Model: x\n\n#### add a widget\n#### with two parts\n\nDone, **two** parts.\n\n```\ncode\n# not a chat started\n```\n> Tokens: 5\n\n# aider chat started at 2026-12-02 11:00:00\n\n> Aider\n\n# aider chat started at 2026-12-03 12:00:00\n\n#### second chat words\n\nreply two\n"
)


def prints():
    return {
        p: hashlib.sha256(open(p, "rb").read()).hexdigest()
        for r, _, fs in os.walk(H)
        for p in [os.path.join(r, f) for f in fs]
        if "/state/musterpoint/" not in p
        and any(x in p for x in ("/goose/", "/.qwen/", "/.crush/", "/crush/", ".aider"))
    }


before = prints()
sys.path.insert(0, os.environ["SB_CODE"])
from musterpoint import core, agents as a, search, handover as h
from musterpoint.badges import badge, LOOK

assert a.GOOSE_DB.startswith(H) and a.QWEN.startswith(H)
a.FOLDERS.add(proj)
core.live_sessions = lambda *x, **k: {}
ss = core.all_sessions()
by = {}
for s in ss:
    if s.get("agent"):
        by.setdefault(s["agent"], []).append(s)
assert {k: len(v) for k, v in by.items()} == {"goose": 1, "qwen": 1, "crush": 1, "aider": 2}, {
    k: [x["title"] for x in v] for k, v in by.items()
}
G, Q, K = by["goose"][0], by["qwen"][0], by["crush"][0]
A = sorted(by["aider"], key=lambda s: s["mtime"])
T = lambda s: [(x["role"], x["text"][:30]) for x in core.transcript(s["path"])]
assert (
    G["title"] == "Goose picnic"
    and T(G)[0][0] == "user"
    and T(G)[1] == ("claude", "packed")
    and T(G)[2][0] == "tool"
    and len(T(G)) == 3
), T(G)
assert (
    T(Q) == [("user", "qwen riddle"), ("claude", "an answer"), ("tool", T(Q)[2][1])] and Q["cwd"] == proj
), T(Q)
assert K["title"] == "Crush the cans" and [x[0] for x in T(K)] == ["user", "claude", "tool"], T(K)
assert (
    T(A[0])[0] == ("user", "add a widget\nwith two parts"[:30])
    and "two" in T(A[0])[1][1]
    and len(T(A[0])) == 2
    and T(A[1])[0][1] == "second chat words"
), (T(A[0]), T(A[1]))
allt = "".join(open(s["path"]).read() for v in by.values() for s in v)
assert not any(x in allt for x in ("fakepass", "HIDDENNOTE", "SYSTEMNOTE", "TOOLTEXT", "THOUGHT"))
assert core.model_of(G) == "gm-1" and core.model_of(Q) == "qm.gguf" and core.model_of(K) == "cm"
search.update(ss)
assert all(search.search(w) for w in ("picnic", "riddle", "cans", "widget"))
now = prints()
assert now == before, (
    "their files untouched",
    [k for k in set(now) | set(before) if now.get(k) != before.get(k)],
)
got = []
core._launch = lambda c, *x: (got.append(c), (True, "ok"))[1]
a.program = lambda n: "/x/" + n
for s, e in (
    (G, "/x/goose session --resume --session-id 20261203_1"),
    (Q, f"/x/qwen --resume {U}"),
    (K, f"/x/crush --session {C}"),
    (A[1], "/x/aider --restore-chat-history"),
):
    assert core.open_session(s)[0] and got[-1] == e, got[-1]
for n, e in (
    ("goose", ["/x/goose", "session"]),
    ("qwen", ["/x/qwen"]),
    ("crush", ["/x/crush"]),
    ("aider", ["/x/aider"]),
):
    assert a.command(n)[0] == e
assert a.command("qwen", message="hi; x")[0][-1] == "hi; x" and a.command("goose", message="x")[0] is None
for s in (G, Q, K, A[0]):
    assert not core.move_to_bin(s, {})[0] and not h.start(s, {})[0]
assert len({badge(n).get_pixels() for n in a.NAMES}) == len(a.NAMES) == len(LOOK) == 7
# damaged or changing stores never break the list or lose the copies
x = sqlite3.connect(D + "/goose/sessions/sessions.db")
x.execute("alter table messages rename to m2")
x.commit()
x.close()
open(D + "/crush/projects.json", "w").write("{bad")
a.sync(True)
n = len(core.all_sessions())
assert os.path.exists(G["path"])
assert n >= len(ss) - 1, (n, len(ss))
open(proj + "/.crush/crush.db", "wb").write(b"not a database")
json.dump({"projects": [{"path": proj, "data_dir": proj + "/.crush"}]}, open(D + "/crush/projects.json", "w"))
a.sync(True)
assert core.all_sessions()
open(proj + "/.aider.chat.history.md", "ab").write(b"\n#### more \xff words\n")
a.sync(True)
assert "more" in open(A[1]["path"]).read()
print("ALL PASSED")
