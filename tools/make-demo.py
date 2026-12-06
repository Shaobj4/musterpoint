#!/usr/bin/env python3
"""Build a fake home folder full of made-up AI coding sessions (Claude Code, plus a few from
Codex, Qwen Code and Aider), for screenshots
and for trying Switchboard without touching real data.

    python3 tools/make-demo.py demo-home
    HOME=$PWD/demo-home bin/switchboard

Everything here is fictional. Three sessions are shown as "open" by starting
harmless placeholder processes named "claude" (they just sleep, and stop by
themselves after an hour); `--stop` ends them early.
"""

import json
import os
import subprocess
import sys
import time
import uuid

NOW = time.time()

SESSIONS = [
    # title, folder, hours ago, group, live status (None = closed), phone, conversation, summary
    ("Fix the login redirect loop", "~/code/shopfront", 0.1, "Coding", "busy", True,
     [("user", "Users get stuck in a redirect loop after logging in on Safari. Can you find out why?"),
      ("claude", "Found it: the session cookie is set with `SameSite=Strict`, so Safari drops it on the "
                 "redirect back from the login provider. I'll switch it to `Lax` and add a test."),
      ("tool", "Bash — run the login tests"),
      ("claude", "All 42 login tests pass. **The loop is fixed.** I've also added a regression test that "
                 "simulates the Safari redirect.")],
     {"about": "Fixing a login redirect loop in the shop website that only happened in Safari.",
      "done": ["Found the cause: the session cookie was set to SameSite=Strict",
               "Changed it to Lax and added a regression test", "All 42 login tests pass"],
      "outstanding": ["Deploy the fix to the staging server"],
      "waiting_on_you": ["Decide whether to deploy to staging today or after the weekly review"],
      "status": "in progress", "group": "Coding"}),
    ("Garden watering scheduler", "~/projects/garden-pi", 0.4, "Coding", "waiting", True,
     [("user", "Write a script for my Raspberry Pi that waters the garden at 6am unless it rained."),
      ("claude", "Here's a plan: read tomorrow's rain forecast, check the soil sensor, and only open the "
                 "valve if both say it's dry. Which weather service would you like to use?")],
     {"about": "A Raspberry Pi script that waters the garden each morning unless it has rained.",
      "done": ["Wrote the valve control and soil sensor reading"],
      "outstanding": ["Add the weather forecast check", "Set up the 6am timer"],
      "waiting_on_you": ["Choose a weather service (Met Office or Open-Meteo)"],
      "status": "waiting on you", "group": "Coding"}),
    ("Tidy the family photo library", "~/Pictures", 3, "Data & files", "idle", False,
     [("user", "I have 40,000 photos with messy names. Can you sort them into year/month folders?"),
      ("claude", "Done for 2019–2023: 38,214 photos moved into `Year/Month` folders using the date they "
                 "were taken. 1,786 had no date, so they're in `Unsorted` for you to look at."),
      ("tool", "Bash — count photos per year")],
     {"about": "Sorting about 40,000 family photos into year and month folders.",
      "done": ["Sorted 38,214 photos by the date they were taken", "Found 412 exact duplicates"],
      "outstanding": ["Look at the 1,786 photos with no date"],
      "waiting_on_you": ["Confirm the 412 duplicates can be deleted"],
      "status": "in progress", "group": "Data & files"}),
    ("Blog post: why I switched to Rust", "~/writing/blog", 9, "Writing", None, False,
     [("user", "Help me write a blog post about moving our CLI tool from Python to Rust."),
      ("claude", "Here's a draft with three sections: the speed problem, what the rewrite cost us, and "
                 "what we'd do differently. It's about 1,200 words.")],
     {"about": "Drafting a blog post about rewriting a command-line tool in Rust.",
      "done": ["Wrote a 1,200-word first draft", "Added benchmark charts"],
      "outstanding": ["Shorten the introduction"], "waiting_on_you": [],
      "status": "in progress", "group": "Writing"}),
    ("Home server backups", "~/homelab", 20, "System & setup", None, False,
     [("user", "Set up nightly backups of my home server to the external drive."),
      ("claude", "Backups now run every night at 2am with `restic`, keeping 7 daily, 4 weekly and 6 "
                 "monthly copies. I tested a restore of one folder and it matched exactly.")],
     {"about": "Setting up nightly backups of a home server to an external drive.",
      "done": ["Nightly restic backups at 2am", "Tested a restore: files matched exactly"],
      "outstanding": [], "waiting_on_you": ["Write down the backup password somewhere safe"],
      "status": "finished", "group": "System & setup"}),
    ("Compare laptops under £1000", "~", 26, "Research", None, False,
     [("user", "Which laptop under £1000 is best for programming and battery life?"),
      ("claude", "Three stand out. For battery life the clear winner is the one with the ARM chip, at "
                 "about 18 hours; for Linux support, the ThinkPad.")],
     {"about": "Comparing laptops under £1000 for programming and battery life.",
      "done": ["Shortlisted three laptops with pros and cons"], "outstanding": [],
      "waiting_on_you": [], "status": "finished", "group": "Research"}),
    ("Spanish flashcards app", "~/code/flashcards", 50, "Learning", None, False,
     [("user", "Make me a tiny flashcards app for learning Spanish verbs."),
      ("claude", "Built it: a single web page with 300 common verbs and spaced repetition, so the ones "
                 "you get wrong come back sooner.")],
     {"about": "A small web app for learning Spanish verbs with spaced repetition.",
      "done": ["Built the app with 300 verbs", "Added spaced repetition"],
      "outstanding": ["Add audio for pronunciation"], "waiting_on_you": [],
      "status": "in progress", "group": "Learning"}),
    ("Retro game emulator setup", "~/games", 75, "Games & media", None, False,
     [("user", "Set up an emulator so I can play my old console games with a controller."),
      ("claude", "RetroArch is installed and your controller is mapped. Your games show up in a list "
                 "with box art.")],
     {"about": "Setting up an emulator to play old console games with a controller.",
      "done": ["Installed RetroArch", "Mapped the controller", "Added box art"],
      "outstanding": [], "waiting_on_you": [], "status": "finished", "group": "Games & media"}),
    ("Kitchen renovation budget", "~/Documents/house", 120, "Other", None, False,
     [("user", "Turn these quotes into a budget spreadsheet for the kitchen."),
      ("claude", "Here's the spreadsheet: £14,350 in total, with a 10% contingency line.")],
     {"about": "Turning builders' quotes into a kitchen renovation budget.",
      "done": ["Made the budget spreadsheet: £14,350 including 10% contingency"],
      "outstanding": [], "waiting_on_you": ["Get a third quote for the worktops"],
      "status": "in progress", "group": "Other"}),
    ("Speed up the test suite", "~/code/shopfront", 170, "Coding", None, False,
     [("user", "Our tests take 11 minutes. Can we make them faster?"),
      ("claude", "Down to 2 minutes 40 seconds: the tests now run in parallel and share one database.")],
     {"about": "Making the shop website's test suite faster.",
      "done": ["Cut test time from 11 minutes to 2 min 40 s"], "outstanding": [],
      "waiting_on_you": [], "status": "finished", "group": "Coding"}),
]


def folder_key(path):
    return "".join(c if c.isalnum() else "-" for c in path)


def other_tools(home, state):
    """A few chats from other tools, written the way each tool writes them, with summaries."""
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    import re
    space = re.search(r'^SPACE = uuid\.UUID\("([0-9a-f-]+)"\)', open(os.path.join(
        sys.path[0], "switchboard", "agents.py")).read(), re.M)[1]
    ours = lambda agent, real: str(uuid.uuid5(uuid.UUID(space), f"{agent}:{real}"))

    def summary(sid, about, done, group, t):
        json.dump({"id": sid, "size": 0, "mtime": t, "made_at": t + 60, "model": "local model", "seconds": 6.1,
                   "summary": {"about": about, "done": done, "outstanding": [], "waiting_on_you": [],
                               "status": "finished", "group": group}},
                  open(os.path.join(state, "summaries", sid + ".json"), "w"), indent=1)
    iso = lambda h: time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(NOW - h * 3600))
    # Codex: one file per chat, and a list of names
    cid = "0199a1b2-c3d4-7e5f-8a9b-0c1d2e3f4a5b"
    d = os.path.join(home, ".codex", "sessions", time.strftime("%Y/%m/%d", time.gmtime(NOW)))
    os.makedirs(d, exist_ok=True)
    cwd = os.path.join(home, "code", "weather-api")
    os.makedirs(cwd, exist_ok=True)
    rows = [{"type": "session_meta", "timestamp": iso(2), "payload": {"id": cid, "cwd": cwd, "timestamp": iso(2)}},
            {"type": "turn_context", "timestamp": iso(2), "payload": {"model": "gpt-5.6-codex"}}]
    for role, text in (("user", "Add caching to the weather API so we stop hitting the rate limit."),
                       ("assistant", "Done: responses are cached for 10 minutes per city, and a test checks "
                                     "that a second call within that time makes no request."),
                       ("user", "Can the cache survive a restart?"),
                       ("assistant", "Yes. It now lives in a small SQLite file next to the app.")):
        rows.append({"type": "response_item", "timestamp": iso(1.8), "payload": {
            "type": "message", "role": role,
            "content": [{"type": "input_text" if role == "user" else "output_text", "text": text}]}})
    p = os.path.join(d, f"rollout-{cid}.jsonl")
    open(p, "w").write("".join(json.dumps(r) + "\n" for r in rows))
    os.utime(p, (NOW - 1.8 * 3600,) * 2)
    open(os.path.join(home, ".codex", "session_index.jsonl"), "w").write(
        json.dumps({"id": cid, "thread_name": "Cache the weather API"}) + "\n")
    summary(ours("codex", cid), "Caching the weather API's answers so it stays under the rate limit.",
            ["Cached answers for 10 minutes", "Kept the cache across restarts"], "Coding", NOW - 1.8 * 3600)
    # Qwen Code: one file per chat, in its project's folder
    qid = "5d6e7f80-91a2-4b3c-8d4e-5f6a7b8c9d0e"
    d = os.path.join(home, ".qwen", "projects", "-code-flashcards", "chats")
    os.makedirs(d, exist_ok=True)
    cwd = os.path.join(home, "code", "flashcards")
    rows = [{"type": "user", "cwd": cwd, "timestamp": iso(30), "message": {"parts": [
                {"text": "Add a dark mode to the flashcards app."}]}},
            {"type": "assistant", "cwd": cwd, "timestamp": iso(30), "model": "qwen4-coder", "message": {"parts": [
                {"text": "Added a dark mode that follows the phone's setting, with a switch in Settings."}]}}]
    p = os.path.join(d, qid + ".jsonl")
    open(p, "w").write("".join(json.dumps(r) + "\n" for r in rows))
    os.utime(p, (NOW - 30 * 3600,) * 2)
    summary(ours("qwen", qid), "A dark mode for the flashcards app.", ["Added a dark mode that follows the phone"],
            "Learning", NOW - 30 * 3600)
    # Aider: one history file in the project
    p = os.path.join(home, "projects", "garden-pi", ".aider.chat.history.md")
    open(p, "w").write(f"\n# aider chat started at {time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(NOW - 50 * 3600))}\n\n"
                       "#### Make the watering script log each run to a file.\n\n"
                       "Each run now adds one line to `watering.log`: the time, the forecast and how long "
                       "the valve was open.\n")
    os.utime(p, (NOW - 50 * 3600,) * 2)
    start = time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(NOW - 50 * 3600))
    summary(ours("aider", f"{p}#{start}#0"), "Logging each watering run.", ["Each run adds a line to watering.log"],
            "Coding", NOW - 50 * 3600)


def family_part(home, proj, state):
    """An earlier part of "Fix the login redirect loop", handed over to it, so families show."""
    cwd = os.path.join(home, "code", "shopfront")
    d = os.path.join(proj, folder_key(cwd))          # named the way Claude Code names it
    os.makedirs(d, exist_ok=True)
    sid = "6c1f4a2e-9b7d-4e3a-8f21-3d5c7b9a0e14"
    t = NOW - 30 * 3600
    iso = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(t))
    rows = [{"type": "user", "cwd": cwd, "timestamp": iso, "sessionId": sid, "message": {"role": "user",
             "content": "Safari users keep getting logged out. Can you look at the session handling?"}},
            {"type": "assistant", "cwd": cwd, "timestamp": iso, "sessionId": sid, "message": {
                "id": "msg_p1", "role": "assistant", "content": [{"type": "text", "text":
                "The session cookie is set before the redirect. I have written down everything found so far "
                "in a handover, so a fresh session can finish it."}]}},
            {"type": "ai-title", "aiTitle": "Fix the login redirect loop (part 1)", "sessionId": sid}]
    p = os.path.join(d, sid + ".jsonl")
    open(p, "w").write("".join(json.dumps(r) + "\n" for r in rows)
                       + "".join(json.dumps({"type": "padding", "n": n}) + "\n" for n in range(2200)))
    os.utime(p, (t, t))
    json.dump({"id": sid, "size": os.path.getsize(p), "mtime": t, "made_at": t + 60, "model": "local model",
               "seconds": 5.0, "summary": {"about": "First look at Safari logging users out.",
                                           "done": ["Found where the cookie is set"], "outstanding": [],
                                           "waiting_on_you": [], "status": "finished", "group": "Coding"}},
              open(os.path.join(state, "summaries", sid + ".json"), "w"), indent=1)
    st_path = os.path.join(state, "state.json")
    st = json.load(open(st_path))
    child = next(f[:-6] for f in os.listdir(d) if f.endswith(".jsonl") and f[:-6] != sid
                 and "Fix the login redirect loop" in open(os.path.join(d, f)).read() and
                 "(part 1)" not in open(os.path.join(d, f)).read())
    st.setdefault("family", {}).setdefault("links", {})[child] = {"parent": sid, "how": "handover", "when": t + 3600}
    json.dump(st, open(st_path, "w"), indent=1)


def main():
    if "--stop" in sys.argv:
        subprocess.run(["pkill", "-f", "^claude 3600$"])
        return
    if len(sys.argv) > 1 and sys.argv[1].startswith("-"):
        print(__doc__)
        return
    home = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else "demo-home")
    proj = os.path.join(home, ".claude", "projects")
    live = os.path.join(home, ".claude", "sessions")
    state = os.path.join(home, ".local", "state", "switchboard")
    for d in (proj, live, os.path.join(state, "summaries"), os.path.join(state, "digests"),
              os.path.join(home, ".config", "switchboard")):
        os.makedirs(d, exist_ok=True)
    todo = os.path.join(home, "todo.md")
    open(todo, "w").write("# To do\n\n")
    json.dump({"user_name": "Sam", "llm_url": "http://127.0.0.1:59999", "todo_file": todo,
               "demo": os.environ.get("SB_TESTS") is None},
              open(os.path.join(home, ".config", "switchboard", "config.json"), "w"), indent=2)
    st = {"names": {}, "fav": [], "archived": [], "group": {}, "dismissed": {},
          "alerts": {"needs": True, "finished": True}}
    digest_done, digest_wait = [], []
    for i, (title, folder, hours, group, status, phone, convo, summary) in enumerate(SESSIONS):
        sid = str(uuid.UUID(int=0x5b00 + i * 7919, version=4))
        cwd = folder.replace("~", home, 1)
        os.makedirs(cwd, exist_ok=True)
        d = os.path.join(proj, folder_key(cwd))
        os.makedirs(d, exist_ok=True)
        t = NOW - hours * 3600
        lines = []
        for k, (role, text) in enumerate(convo):
            ts = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(t - (len(convo) - k) * 90))
            if role == "user":
                lines.append({"type": "user", "cwd": cwd, "timestamp": ts, "sessionId": sid,
                              "message": {"role": "user", "content": text}})
            elif role == "claude":
                lines.append({"type": "assistant", "cwd": cwd, "timestamp": ts, "sessionId": sid,
                              "message": {"id": f"msg_{i}_{k}", "role": "assistant",
                                          "content": [{"type": "text", "text": text}],
                                          "usage": {"input_tokens": 1200 + 300 * k,
                                                    "output_tokens": 900 + 2000 * (i % 4) + 400 * k,
                                                    "cache_read_input_tokens": 40000 + 9000 * k,
                                                    "cache_creation_input_tokens": 3000}}})
            else:
                name, _, desc = text.partition(" — ")
                lines.append({"type": "assistant", "cwd": cwd, "timestamp": ts, "sessionId": sid,
                              "message": {"id": f"msg_{i}_{k}", "role": "assistant", "content": [
                                  {"type": "tool_use", "id": f"tu_{i}_{k}", "name": name,
                                   "input": {"description": desc, "command": "…"}}]}})
        lines.append({"type": "ai-title", "aiTitle": title, "sessionId": sid})
        lines.append({"type": "last-prompt", "lastPrompt": convo[0][1], "sessionId": sid})
        body = "\n".join(json.dumps(x, separators=(",", ":")) for x in lines) + "\n"
        body += "\n".join(json.dumps({"type": "padding", "n": n}) for n in range(1500 + 900 * (i % 5))) + "\n"
        path = os.path.join(d, sid + ".jsonl")
        open(path, "w").write(body)
        os.utime(path, (t, t))
        json.dump({"id": sid, "size": os.path.getsize(path), "mtime": t, "made_at": t + 120,
                   "model": "local model", "seconds": 9.4, "digest_chars": len(body),
                   "summary": summary},
                  open(os.path.join(state, "summaries", sid + ".json"), "w"), indent=1)
        if i in (0, 3):
            st["fav"].append(sid)
        if hours < 30:
            digest_done += [f"[{title}] {x}" for x in summary["done"][:1]]
            digest_wait += [f"[{title}] {x}" for x in summary["waiting_on_you"]]
        if status:
            p = subprocess.Popen(["bash", "-c", "exec -a claude sleep 3600"],
                                 start_new_session=True)
            info = {"pid": p.pid, "sessionId": sid, "cwd": cwd, "kind": "interactive",
                    "name": title, "status": status, "updatedAt": int(NOW * 1000)}
            if status == "waiting":
                info["waitingFor"] = "input needed"
            if phone:
                info["bridgeSessionId"] = "session_demo_" + str(i)
            json.dump(info, open(os.path.join(live, f"{p.pid}.json"), "w"))
    json.dump(st, open(os.path.join(state, "state.json"), "w"), indent=1)
    day = time.strftime("%Y-%m-%d")
    json.dump({"day": day, "made_at": NOW - 3 * 3600, "model": "local model", "seconds": 12.1,
               "sessions": [], "digest": {
                   "headline": "A productive day: the Safari login bug is fixed and the photo "
                               "library is almost sorted.",
                   "done": digest_done, "waiting_on_you": digest_wait,
                   "suggestions": ["Pick a weather service so the garden script can be finished",
                                   "Check the photo duplicates before deleting them"]}},
              open(os.path.join(state, "digests", day + ".json"), "w"), indent=1)
    json.dump({"w": 1500, "h": 900, "view": "all", "col": 7, "order": 1, "hpane": 0,
               "sidew": 430, "logh": 110},
              open(os.path.join(state, "ui.json"), "w"))
    if not os.environ.get("SB_TESTS"):            # the tests count the Claude sessions only
        other_tools(home, state)
        family_part(home, proj, state)
    print(f"Demo home ready: {home}")


if __name__ == "__main__":
    main()
