"""Plans, limits and billing on the Usage page (10 Dec): Codex readings from its session files,
Claude limit hits from conversations, OpenCode use per model, billing-day countdowns."""
import json, os, sqlite3, sys, time, traceback

H = os.environ["HOME"]
assert H == os.environ["SB_TEST_HOME"]
sys.path.insert(0, os.environ["SB_CODE"])
sys.excepthook = lambda *a: (traceback.print_exception(*a), os._exit(4))
from musterpoint import limits, core, config
import datetime as dt

now = time.time()
iso = lambda t: time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(t))
# Codex: two readings, the newest wins; a window that has already reset is said, not shown
d = os.path.join(H, ".codex", "sessions", "2026", "12", "10")
os.makedirs(d, exist_ok=True)
with open(os.path.join(d, "rollout-a.jsonl"), "w") as fh:
    for t, pct, resets in ((now - 7200, 40.0, now + 86400), (now - 60, 55.0, now + 86400)):
        fh.write(json.dumps({"timestamp": iso(t), "type": "event_msg", "payload": {"type": "token_count", "rate_limits": {
            "limit_id": "codex", "primary": {"used_percent": pct, "window_minutes": 10080, "resets_at": int(resets)},
            "secondary": {"used_percent": 99.0, "window_minutes": 300, "resets_at": int(now - 10)},
            "credits": {"has_credits": True, "unlimited": False, "balance": "500"}, "plan_type": "plus"}}}) + "\n")
c = limits.codex()
assert c["plan"] == "Plus" and c["credits"] == "credits: 500", c
assert c["windows"][0]["name"] == "Weekly" and c["windows"][0]["percent"] == 55.0, c["windows"]
five = [w for w in c["windows"] if w["name"] == "5-hour"]
assert five and five[0]["percent"] is None and five[0]["resets"] > now, "a new window: shown, but never guessed"
assert any("5-hour: a new one began" in n for n in c["notes"]), c["notes"]
# Claude: limit hits from conversations, newest of each kind
ss = core.all_sessions()
with open(ss[0]["path"], "a") as fh:
    for t, text in ((now - 3600, "You've hit your Fable limit · resets Dec 9, 12pm (Europe/London). /model to switch models."),
                    (now - 600, "You've hit your weekly limit · resets 12pm (Europe/London)")):
        fh.write(json.dumps({"type": "assistant", "timestamp": iso(t), "error": "rate_limit", "isApiErrorMessage": True,
                             "message": {"model": "<synthetic>", "content": [{"type": "text", "text": text}]}}) + "\n")
os.utime(ss[0]["path"])
ss = core.all_sessions()
cl = limits.claude(ss)
kinds = [h["kind"] for h in cl["hits"]]
assert kinds[:2] == ["Weekly limit", "Fable limit"], cl["hits"]
assert cl["hits"][1]["resets"] == "Dec 9, 12pm (Europe/London)", cl["hits"][1]
# Claude live numbers, once the status line script writes them
core._private_dir(core.STATE)
json.dump({"captured_at": now, "rate_limits": {"seven_day": {"used_percentage": 34, "resets_at": int(now + 3600)},
           "five_hour": {"used_percentage": 80, "resets_at": int(now - 5)}}}, open(limits.CLAUDE_LIVE, "w"))
cl = limits.claude(ss)
assert [w["name"] for w in cl["windows"]] == ["Weekly"] and cl["windows"][0]["percent"] == 34, cl["windows"]
# OpenCode: use per model from its database (read only)
os.makedirs(os.path.dirname(limits.OC_DB), exist_ok=True)
db = sqlite3.connect(limits.OC_DB)
db.execute("create table session_message (id text, session_id text, type text, seq int, time_created int, time_updated int, data text)")
for i, (model, cost) in enumerate((("kimi-k3.1-pro", 0.5), ("kimi-k3.1-pro", 0.25), ("big-pickle", 0))):
    db.execute("insert into session_message values (?,?,?,?,?,?,?)", (f"m{i}", "s", "assistant", i, int(now * 1000), int(now * 1000),
               json.dumps({"model": {"providerID": "opencode-go", "id": model}, "cost": cost, "tokens": {"input": 1000, "output": 500}})))
db.commit()
db.close()
oc = limits.opencode()
assert oc["models"][0][0] == "opencode-go/kimi-k3.1-pro" and oc["models"][0][3] == 2 and abs(oc["models"][0][2] - 0.75) < 1e-9, oc["models"]
# every token counts (cached and reasoning too); an odd row is skipped, not fatal
db = sqlite3.connect(limits.OC_DB)
db.execute("insert into session_message values ('x','s','assistant',9,?,?,'null')", (int(now * 1000), int(now * 1000)))
db.execute("insert into session_message values ('y','s','assistant',10,?,?,?)", (int(now * 1000), int(now * 1000),
           json.dumps({"model": {"providerID": "opencode-go", "id": "glm"}, "cost": 0, "tokens": {"input": 100, "output": 50,
                       "reasoning": 40, "cache": {"read": 10000, "write": 0}}})))
db.commit()
db.close()
glm = next(m for m in limits.opencode()["models"] if m[0].endswith("glm"))
assert glm[1] == 10190 and glm[4] == 10000, glm
# billing days: a countdown to the next one, short months handled
assert limits.next_billing(31, time.mktime(dt.date(2027, 2, 10).timetuple())) == dt.date(2027, 2, 28)
assert limits.next_billing(12, time.mktime(dt.date(2026, 12, 12).timetuple())) == dt.date(2026, 12, 12), "the day itself"
assert limits.next_billing(12, time.mktime(dt.date(2026, 12, 13).timetuple())) == dt.date(2027, 1, 12)
assert limits.set_billing_day("claude", 12) == "" and limits.billing_day("claude") == 12
assert json.load(open(config.CONFIG_FILE))["billing_days"]["claude"] == 12
real_codex = limits.codex
limits.codex = lambda: 1 / 0                          # one tool's trouble stays on its own card
tools = limits.all_tools(ss)
assert [x["name"] for x in tools] == ["Claude Code", "Codex", "OpenCode"] and "couldn't be read" in tools[1]["notes"][0]
limits.codex = real_codex
tools = limits.all_tools(ss)
assert tools[0]["billing_from"] == "you" and tools[0]["billing"] > now
limits.set_billing_day("claude", None)
assert limits.billing_day("claude") is None

# Live Claude limits: added to Claude's settings with a backup, never over someone else's, removed cleanly
os.makedirs(os.path.dirname(limits.CLAUDE_SETTINGS), exist_ok=True)
json.dump({"model": "opus", "hooks": {"x": 1}}, open(limits.CLAUDE_SETTINGS, "w"))
assert limits.set_statusline(True) == "" and limits.statusline_state() == "ours"
d = json.load(open(limits.CLAUDE_SETTINGS))
assert d["model"] == "opus" and d["hooks"] == {"x": 1} and "musterpoint-statusline" in d["statusLine"]["command"]
assert json.load(open(limits.CLAUDE_SETTINGS + ".before-musterpoint")) == {"model": "opus", "hooks": {"x": 1}}
assert limits.set_statusline(False) == "" and "statusLine" not in json.load(open(limits.CLAUDE_SETTINGS))
json.dump({"statusLine": {"type": "command", "command": "my-own-line"}}, open(limits.CLAUDE_SETTINGS, "w"))
assert "another status line" in limits.set_statusline(True)
assert json.load(open(limits.CLAUDE_SETTINGS))["statusLine"]["command"] == "my-own-line", "never replaced"
assert limits.set_statusline(False) == "" and limits.statusline_state() == "other", "and never removed"
import subprocess
out = subprocess.run([sys.executable, os.path.join(os.environ["SB_CODE"], "bin", "musterpoint-statusline")],
                     input=json.dumps({"model": {"display_name": "Opus 5.5"}, "rate_limits": {"seven_day": {
                         "used_percentage": 21, "resets_at": int(now + 9999)}}}), capture_output=True, text=True,
                     env=dict(os.environ, HOME=H)).stdout
assert out.startswith("Opus 5.5 · week 21%"), out
assert json.load(open(limits.CLAUDE_LIVE))["rate_limits"]["seven_day"]["used_percentage"] == 21

# the permission hook joins Claude's other hooks and leaves them exactly as they were
json.dump({"hooks": {"PostToolUse": [{"hooks": [{"type": "command", "command": "pause-check"}]}],
                     "PermissionRequest": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "theirs"}]}]}},
          open(limits.CLAUDE_SETTINGS, "w"))
before = json.load(open(limits.CLAUDE_SETTINGS))
assert limits.set_permission_hook(True) == "" and limits.permission_hook_state()
d = json.load(open(limits.CLAUDE_SETTINGS))
assert d["hooks"]["PostToolUse"] == before["hooks"]["PostToolUse"] and d["hooks"]["PermissionRequest"][0] == \
    before["hooks"]["PermissionRequest"][0] and len(d["hooks"]["PermissionRequest"]) == 2
assert limits.set_permission_hook(True) == "" and len(json.load(open(limits.CLAUDE_SETTINGS))["hooks"]["PermissionRequest"]) == 2
assert os.path.exists(os.path.join(core.STATE, "permissions.on")), "on: the hook may note questions"
assert limits.set_permission_hook(False) == "" and json.load(open(limits.CLAUDE_SETTINGS)) == before, "back exactly"
assert not limits.permission_hook_state() and not os.path.exists(os.path.join(core.STATE, "permissions.on"))

# the Usage page shows a card per tool
import musterpoint.gui as g
from gi.repository import GLib, Gtk
g.live_sessions = lambda *a, **k: {}
core.live_sessions = g.live_sessions
w = g.Sessions()
w.set_accept_focus(False)
w.show_all()


def a():
    for r in w.nav.get_children():
        if r.key == "usage":
            w.nav.select_row(r)
    GLib.timeout_add(2500, b)
    return False


def b():
    texts = []

    def walk(x):
        if isinstance(x, Gtk.Label):
            texts.append(x.get_text())
        if isinstance(x, Gtk.Container):
            for k in x.get_children():
                walk(k)
    walk(w._limits_box)
    j = " ".join(texts)
    assert "Plans, limits and billing" in j and "Claude Code" in j and "Codex" in j and "OpenCode" in j, j[:600]
    gauges = []

    def find(x):
        if isinstance(x, g.Gauge):
            gauges.append(x)
        if isinstance(x, Gtk.Container):
            for k in x.get_children():
                find(k)
    find(w._limits_box)
    assert any(x.big == "55%" and x.pct == 55.0 for x in gauges), [(x.title, x.big) for x in gauges]
    assert "Hit the weekly limit" in j and "kimi-k3.1-pro" in j, j[:900]
    print("ALL PASSED")
    os._exit(0)


GLib.timeout_add(1500, a)
GLib.timeout_add_seconds(60, lambda: os._exit(3))
Gtk.main()
