import os, sys, json

H = os.environ["HOME"]
assert H == os.environ["SB_TEST_HOME"]
sys.path.insert(0, os.environ["SB_CODE"])
from switchboard import core, claims as c

assert c.DIR.startswith(H)
ss = {s["id"]: s for s in core.all_sessions()}
st = core.load_state()
s = next(x for x in ss.values() if core.waiting_items(x, st))
sid = s["id"]
item = core.waiting_items(s, st)[0]
w = lambda: core.waiting_items(s, core.load_state())
a = c.add(sid, item, "did", "ran it\x1b[A\x03 ok")
assert item not in w(), "hidden while waiting"
assert "\x1b" not in c.all_claims()[a]["text"] and "\x03" not in c.all_claims()[a]["text"]
sent = []
ok = lambda lv, t: (sent.append(t), (True, ""))[1]
no = lambda lv, t: (False, "busy")
lv = lambda x: {sid: {"status": x, "tmux": "t.%1"}}
assert (
    c.deliver({}, ok) == []
    and c.deliver(lv("busy"), ok) == []
    and c.deliver(lv("waiting"), ok) == []
    and not sent
)
assert (
    c.deliver(lv("idle"), no) == [] and c.all_claims()[a]["state"] == "queued"
), "goes back in the queue if typing is refused"
assert (
    c.deliver(lv("idle"), ok) == [(sid, 1)] and c.deliver(lv("idle"), ok) == [] and len(sent) == 1
), "sent once only"
assert "\n" not in sent[0] and c.file_of(a) in sent[0] and "Don't take my word" in sent[0]
f = c.file_of(a)
for bad in [
    "",
    "{",
    "[]",
    '{"verdict":"yes"}',
    '{"verdict":"confirmed"}',
    '{"verdict":"confirmed","evidence":"ok"}',
    '{"verdict":"received","evidence":"sure thing"}',
    "x" * 30000,
]:
    open(f, "w").write(bad)
    assert c.collect() == [], bad[:40]
open(f, "w").write(json.dumps({"verdict": "not_done", "evidence": "file is missing"}))
r = c.collect()
assert r and r[0][2] == "not_done" and item in w(), "not done: comes back on the list"
b = c.add(sid, item, "did")
assert a not in c.all_claims(), "a new claim replaces the old one"
c.deliver(lv("idle"), ok)
open(c.file_of(b), "w").write(json.dumps({"verdict": "confirmed", "evidence": "saw <b>file</b> dated today"}))
assert c.collect()[0][2] == "confirmed" and item not in w()
d = c.add(sid, "other item", "answer", "Open-Meteo")
c.deliver(lv("idle"), ok)
assert "My answer" in sent[-1] and "Open-Meteo" in sent[-1]
os.symlink("/etc/hostname", c.file_of(d))
assert c.collect() == [], "links ignored"
os.unlink(c.file_of(d))
open(c.file_of(d), "w").write('{"verdict":"received","evidence":"will use it"}')
assert c.collect()[0][2] == "received"
for n in range(7):
    c.add(sid, f"i{n}", "answer", "x")
assert c.deliver(lv("idle"), ok) == [(sid, 5)] and c.deliver(lv("idle"), ok) == [(sid, 2)], "in batches"
e = c.add(sid, "k", "did")
c.my_word(e)
assert c.all_claims()[e]["state"] == "my_word" and c.deliver(lv("idle"), ok) == []
try:
    c.file_of("../../etc/x")
    raise SystemExit("bad id allowed")
except ValueError:
    pass
print(
    "ALL PASSED; message length for 5:", len(c.message([(x, y) for x, y in list(c.all_claims().items())[:5]]))
)
