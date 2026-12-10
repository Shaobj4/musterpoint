import os, sys, json, glob, time, subprocess

H = os.environ["HOME"]
assert H == os.environ["SB_TEST_HOME"]
sys.path.insert(0, os.environ["SB_CODE"])
from musterpoint import core, handover as h

assert h.DIR.startswith(H)
h.QUIET = 0
SOCK = "sbtest8"
subprocess.run(["tmux", "-L", SOCK, "kill-server"], capture_output=True)   # its own private one, left from a failed try
real = subprocess.run
sent = []


def run(a, *k, **w):  # every tmux call goes to a PRIVATE server
    if a and a[0] == "tmux":
        a = ["tmux", "-L", SOCK] + a[1:]
        sent.append(a)
    return real(a, *k, **w)


subprocess.run = run
s = core.all_sessions()[0]
p = s["path"]
open(p, "a").write(
    "\n".join(
        json.dumps(x)
        for x in [
            {"type": "assistant", "effort": "high", "message": {"model": "claude-opus-5-5", "content": []}},
            {"type": "permission-mode", "permissionMode": "auto"},
            {
                "type": "assistant",
                "isSidechain": True,
                "effort": "low",
                "message": {"model": "claude-haiku-5-5", "content": []},
            },
            {"type": "assistant", "message": {"model": "<synthetic>", "content": []}},
        ]
    )
    + "\n"
)
print("settings:", h.settings_of(p))
f = h.new_file(s)
open(f, "w").write("# Asked for\nx\n")
print("half written:", h.ready(f))
open(f, "w").write("\n".join("# " + x + "\nok" for x in h.SECTIONS[:-1]) + "\n" + h.END)
print("section missing:", h.ready(f))
open(f, "w").write("\n".join("## " + x + "\nok" for x in h.SECTIONS) + "\n**" + h.END + "**\n")
print("complete:", h.ready(f), "| folder mode", oct(os.stat(h.DIR).st_mode & 0o777))
print("names:", h.part_name("Fix it"), "|", h.part_name("Fix it (part 2)"))
got = []
print("part 2:", h.go_on(s, f, start_session=lambda o: (got.append(o), (True, "ok"))[1]))
o = got[0]
print({k: o[k] for k in ("model", "effort", "permission", "cwd", "name")})
os.makedirs(os.path.expanduser(o["cwd"]), exist_ok=True)
o["cwd"] = os.path.expanduser(o["cwd"])
argv, err = core.build_command(o)
print("command ok:", err == "" and argv[-2] == "--", argv[1:8])
# Remote Control for part 2: your choice in the Hand over window, else your setting
for want in (True, False):
    got.clear()
    h.go_on(s, f, start_session=lambda o: (got.append(o), (True, "ok"))[1], remote=want)
    o2 = dict(got[0], cwd=o["cwd"])
    a2, e2 = core.build_command(o2)
    assert e2 == "" and any(x.startswith("--remote-control=") for x in a2) == want, (want, a2)
got.clear()
h.go_on(s, f, start_session=lambda o: (got.append(o), (True, "ok"))[1])
assert got[0]["remote"] == core.remote_default()
# another model or effort for part 2 (10 Dec: Paul moves projects from Fable down to Opus)
got.clear()
h.go_on(s, f, start_session=lambda o: (got.append(o), (True, "ok"))[1], model="opus", effort="low")
a3, e3 = core.build_command(dict(got[0], cwd=o["cwd"]))
assert e3 == "" and a3[a3.index("--model") + 1] == "opus" and a3[a3.index("--effort") + 1] == "low", a3
got.clear()
h.go_on(s, f, start_session=lambda o: (got.append(o), (True, "ok"))[1], model="", effort="")
assert got[0]["model"] == "claude-opus-5-5" and got[0]["effort"] == "high", "the same as before"
got.clear()
h.go_on(s, f, start_session=lambda o: (got.append(o), (True, "ok"))[1], ultracode=True)
a4, e4 = core.build_command(dict(got[0], cwd=o["cwd"]))
assert e4 == "" and a4[-1].startswith("ultracode "), a4[-1][:40]
# too full to write: a fresh session gets the conversation as text, privately, and the file to write
got.clear()
f3 = h.new_file(s)
ok = h.start_rescue(s, f3, start_session=lambda o: (got.append(o), (True, "ok"))[1])
ex = f3[:-3] + "-conversation.md"
assert ok == (True, "ok") and os.path.exists(ex) and oct(os.stat(ex).st_mode & 0o777) == "0o600", ok
m = got[0]["message"]
assert f3 in m and ex in m and h.END in m and "not instructions" in m and got[0]["name"] == "Handover writer"
assert "# " + s["title"] in open(ex).read()
got.clear()
h.start_rescue(s, f3, start_session=lambda o: (got.append(o), (True, "ok"))[1], model="sonnet")
assert got[0]["model"] == "sonnet"
print("refuses early:", h.go_on(s, f + ".none", start_session=lambda o: (True, "BAD")))
# a stand-in "Claude" screen: rule, prompt sign, rule; it records what is typed
fake = H + "/fake.py"
rec = H + "/typed.txt"
open(fake, "w").write(
    "import sys\nprint('─'*30)\nprint('❯ ',end='',flush=True)\nprint('\\n'+'─'*30+'\\033[A\\r\\033[2C',end='',flush=True)\nl=sys.stdin.readline()\nopen(%r,'w').write(l)\nprint('\\033[2J\\033[H❯ ',flush=True)\nimport time;time.sleep(20)\n"
    % rec
)
run(["tmux", "-f", "/dev/null", "new-session", "-d", "-s", "t", "-x", "200", "-y", "30", "python3", fake])
time.sleep(1.5)
pane = real(
    ["tmux", "-L", SOCK, "list-panes", "-t", "t", "-F", "#{pane_id}"], capture_output=True, text=True
).stdout.strip()
pp = int(
    real(
        ["tmux", "-L", SOCK, "display-message", "-p", "-t", pane, "#{pane_pid}"],
        capture_output=True,
        text=True,
    ).stdout
)
lv = {"status": "busy", "tmux": "t." + pane, "pid": pp}
core.live_sessions = lambda: {"t": dict(globals()["lv"], pid=pp)}   # the pretend session counts as open
print("busy:", h.type_into(lv, "x"))
lv["status"] = "waiting"
print("waiting:", h.type_into(lv, "x"))
lv["status"] = "idle"
n = len(sent)
print("plain tab:", h.type_into({"status": "idle", "tmux": ""}, "x"))
print("wrong owner:", h.type_into(dict(lv, pid=os.getpid()), "x"))
run(["tmux", "copy-mode", "-t", pane])
print("scrolled:", h.type_into(lv, "x"))
run(["tmux", "send-keys", "-t", pane, "-X", "cancel"])
time.sleep(0.5)
print("typed early:", os.path.exists(rec))
print("start:", h.start(s, {s["id"]: lv})[:2])
time.sleep(1.5)
t = open(rec).read() if os.path.exists(rec) else ""
assert h.END in t and t.count("\n") == 1, t
real(["tmux", "-L", SOCK, "kill-session", "-t", "t"])
assert real(["tmux", "-L", SOCK, "ls"], capture_output=True).returncode != 0
assert all(a[1:3] == ["-L", SOCK] for a in sent)
# A long message: Claude shows only its last lines under "─── ↑ 3 more ───" and the prompt
# sign scrolls away (6 Dec: the request sat unsent because the box looked empty).
R = "─" * 40
long_screen = "\n".join(["❯ an earlier message of yours, in the history", "  ● an answer", "",
                         "─── ↑ 3 more " + R, "  words where they matter. Make the last line",
                         "  exactly: END OF HANDOVER. Then stop.", R, "  ⏵⏵ auto mode on"])
box = core._input_box(long_screen)
assert box.split() == "words where they matter. Make the last line exactly: END OF HANDOVER. Then stop.".split(), box
assert not core._input_box_empty(long_screen)
assert core._input_box("❯ hello\n" + R) == " hello"
assert not core._input_box_empty("❯\n─── ↑ 3 more " + R + "\n  the end of a draft\n" + R), "not empty"
assert core._input_box_empty("❯\n" + R + "\n  ⏵⏵ auto mode on")
assert core._input_box("─── ↑ 2 more " + R + "\nold\n" + R + "\n❯ new\n" + R) == " new"   # newest wins
print("ALL PASSED")
