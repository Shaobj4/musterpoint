<p align="center"><img src="data/switchboard.svg" width="96" alt=""></p>

<h1 align="center">Switchboard</h1>

<p align="center"><b>A desktop switchboard for all your Claude Code sessions.</b><br>
See which ones need you, what each was doing, and get back to any of them in one click.<br>
Answer them in place, hand a full one over to a fresh session, and open any of them from your phone.<br>
Summaries come from a local model on your own machine.</p>

<p align="center"><i>Unofficial community tool. Not affiliated with or endorsed by Anthropic.</i></p>

![Switchboard in 21 seconds](docs/demo.gif)

**Install:** `curl -fsSL https://raw.githubusercontent.com/Shaobj4/switchboard/main/get.sh | bash`
([what it does](#install)) · **Try it with made-up sessions:** `tools/demo.sh`

![Switchboard main window](docs/screenshots/main.png)

## Why

If you run several Claude Code sessions at once, you lose track: which one is waiting
for an answer, which one finished an hour ago, what that session from Tuesday was even
about, and how to get back into it (`claude --resume`, find the ID, `cd` to the right
folder, turn Remote Control back on…).

Switchboard is one window for all of it, plus a small background helper that taps you
on the shoulder when a session needs you.

## Features

- **Every session in one list** (very short ones are hidden until you ask): title, status (working / needs you / open / on your
  phone), folder, last active, size. Sort by any column, search, group, favourite,
  rename, archive.
- **Needs-you alerts**: a desktop notification the moment a session asks you something,
  or finishes a long job while you're in another window, with a **Show** button that
  brings its window forward.
- **Needs you page**: sessions asking you something now and, with a local model, every unanswered
  question from every session, plus your to-do file.
  Answer in place, take the default, or press "I did it" and the session looks for proof.
- **Context meter** and **Hand over and continue**: see how full a session is; one click
  has it write everything down and opens part 2 with the same settings. If it is busy,
  Switchboard waits and asks when it is free.
- **Next message** suggestions you edit and send, and **one message to many** sessions.
- **Voice input** (optional): offline speech-to-text with whisper.cpp.
- **Pick up the next step** a session's last message names, after you say yes. Commands other
  than `claude` are only typed into a terminal for you, never run.
- **Codex, OpenCode, Goose, Qwen Code, Crush and Aider too**: their chats in the same list,
  search and reader.
- **Chat view**: follow and answer an open session inside the window, see what it is doing now,
  and preview the files it made.
- **Family tree**: see which sessions continue older ones.
- **Phone page** (off by default): see your sessions and open them from your phone, over your
  own Tailscale network, with a passcode. It can't type into or delete anything.
- **Safe to retire?**: files, git state and open questions of an old session at a glance.
- **Summaries by your local model**: what each session is about, what got done, what's
  still to do, what's waiting on you, plus a topic group. Kept fresh automatically.
- **Today**: a daily digest across all sessions, written each morning.
- **Search inside every conversation** (SQLite full-text search), matching line
  highlighted.
- **Reader**: read any conversation as a chat without opening the session, with tool
  steps folded away. Export to Markdown.
- **Start a new session** with a short wizard (Ctrl+N): pick a recent folder or a new
  one, the model, effort, permission mode (including *plan first*), Remote Control,
  ultracode, a first message, extra folders, a git worktree, Claude in Chrome, an
  agent and extra instructions. It shows the exact command, remembers your last
  choices and saves presets.
- **One-click resume** in the right folder, in its own window, with **Remote Control**
  on so it appears in the Claude mobile app. **Phone on/off** for sessions already
  running.
- **Fork** a session to try another direction; the original stays untouched.
- **Move a session to another folder**, a **Bin** with 30-day restore, and **Pause &
  reboot**: close everything cleanly, reboot, and reopen it all after you log in.
- **Usage**: tokens written and read per day and per session, counted from your own
  session files.
- **51 themes**, some like paper, from the most popular editor themes (GitHub, One Dark, Dracula,
  Catppuccin, Tokyo Night, Nord, Gruvbox, Solarized, Monokai, Rosé Pine, Everforest,
  Kanagawa, Night Owl, Ayu, Synthwave '84, High Contrast…), or follow your desktop.

| Needs you | Today |
|---|---|
| ![Needs you](docs/screenshots/needs.png) | ![Today](docs/screenshots/today.png) |
| **Search** | **Usage** |
| ![Search](docs/screenshots/search.png) | ![Usage](docs/screenshots/usage.png) |

| Chat, with the files it made | Pick up the next step |
|---|---|
| ![Chat](docs/screenshots/chat.png) | ![Pick up the next step](docs/screenshots/next-step.png) |

| New session: where | New session: how |
|---|---|
| ![New session, step 1](docs/screenshots/new-session-where.png) | ![New session, step 2](docs/screenshots/new-session-how.png) |

![Reader](docs/screenshots/reader.png)

![Themes](docs/screenshots/themes.png)

## Requirements

- Linux with an X11 desktop. Tested on **Linux Mint (Cinnamon)**; other desktops
  should work but are untested. On Wayland it can't bring other windows to the front, or tell
  which one you are looking at (so "has finished" alerts also come for that one).
- Python 3.10+, GTK 3, WebKit2GTK 4.1, `tmux`, `wmctrl`, `xprop`, `notify-send`
- [Claude Code](https://docs.anthropic.com/en/docs/claude-code) (`claude` on your PATH)
- Optional: a local model server for summaries, the Needs-you list and the digest
  (see below). Everything else works without one.

## Install

```bash
curl -fsSL https://raw.githubusercontent.com/Shaobj4/switchboard/main/get.sh | bash
```

This downloads the newest release and installs it for your user only (no `sudo`). Run it again to
update. Prefer to look first? Read [`get.sh`](get.sh), or do it by hand:

```bash
git clone https://github.com/Shaobj4/switchboard.git
cd switchboard
./install.sh               # --no-helper: without alerts and automatic summaries
```

If something is missing, it installs nothing and prints the command you need (for Debian, Ubuntu,
Mint, Fedora or Arch; only Mint has been tested), for example:

```bash
sudo apt install python3-gi python3-gi-cairo gir1.2-gtk-3.0 gir1.2-webkit2-4.1 python3-markdown tmux wmctrl x11-utils libnotify-bin
```

Then open **Switchboard** from your menu, or run `switchboard`. Tip: give it a
keyboard shortcut in your desktop settings.

To remove: run `uninstall.sh` (in `~/.local/share/switchboard/source` or your clone). Sessions in
Claude Code's own folder are never touched. Sessions you put in Switchboard's Bin or archive stay
in its folder: restore them first if you want them back. `--all` also deletes Switchboard's data,
including its Bin, after asking.

## Local model (optional)

Switchboard talks to any **OpenAI-compatible** server on your machine. A small model
is plenty: it was developed with Gemma 4 E4B (Q4, about 4 GB).

**llama.cpp**
```bash
llama-server -m your-model.gguf --port 8080 -c 12288 --jinja
```

**Ollama**: set `"llm_url": "http://127.0.0.1:11434"` and `"llm_model": "gemma3:4b"` (or
any model you've pulled).

**LM Studio**: start its server and set `"llm_url": "http://127.0.0.1:1234"`.

Or let Switchboard start llama.cpp only when it needs it, and stop it after 10 idle
minutes: set `own_server_bin` and `own_server_model`. Set `own_server_device` to `"cpu"`
(or tick ☰ → *Run my local model in normal memory*) to keep it off the graphics card:
slower, but games and other AI apps keep all the video memory.

## Settings

`~/.config/switchboard/config.json` is created on first run. After changing it, close and reopen
Switchboard:

| Key | What it does |
|---|---|
| `user_name` | Your first name, used in summaries ("waiting on Sam"). |
| `llm_url`, `llm_model` | Your local model server, and which model to ask for. |
| `own_server_bin`, `own_server_model`, `own_server_port` | Optional llama-server to start on demand. |
| `own_server_device` | `gpu` (default, fast) or `cpu` (normal memory, leaves the graphics card free). |
| `claude_bin` | Full path of Claude Code's program, if it isn't found (the installer fills it in). |
| `remote_control` | `true` (default): sessions open with Remote Control on, so they appear in the Claude app. |
| `terminal` | `auto`, or one of gnome-terminal, ptyxis, konsole, xfce4-terminal, kitty, alacritty, wezterm, ghostty, foot, kgx, tilix, mate-terminal. |
| `todo_file` | A Markdown file for "send to my to-do list" (adds `- [ ] item`). |
| `whisper_bin`, `whisper_model` | Optional voice input: a whisper.cpp `whisper-cli` program and a `.bin` model. |
| `phone_port` | Port for the phone page (default 8788; the page is off until you switch it on). |
| `whisper_device` | `cpu` (default, leaves the graphics card alone) or `gpu`. |
| `archive_dir` | Where *Archive and move its files* puts sessions (default `~/.local/share/switchboard/archive`; can be another drive). |
| `groups` | Topic groups for sorting sessions: name → short hint for the model. |

## Keyboard

Appearance (☰ menu): theme, layout density (compact, comfortable, spacious) and size
(70–150%; Ctrl+= / Ctrl+− / Ctrl+0). Right-click a column heading to show or hide columns.

Ctrl+N new session · Enter open/show · Space read · F2 rename · Ctrl+D favourite · Delete → Bin ·
Ctrl+F search · Ctrl+R refresh · F11 full screen · right-click for everything else.

## How it works

- Claude Code keeps each conversation in `~/.claude/projects/<folder>/<id>.jsonl` and
  each running session's status in `~/.claude/sessions/<pid>.json`. Switchboard
  **reads** these files. The only changes it makes are the ones you ask for: moving a
  session to its Bin or to another folder.
- Its own data (your names, favourites, summaries, search index, digests) lives in
  `~/.local/state/switchboard/`, and its Bin in `~/.local/share/switchboard/bin/`.
- Sessions opened from Switchboard run inside `tmux`, in a normal-looking terminal
  window. That is what lets **Phone on/off** type `/remote-control` for you. It only
  types when the session is idle and its input box is empty, so it never answers a
  question or adds to something you're typing.
- The background helper (`switchboard --watch`, started at login) watches session
  status every 2 seconds for alerts, keeps summaries and the search index fresh, and
  writes the morning digest. Automatic summaries pause while an NVIDIA graphics card is
  busy (a game, say).

## Privacy and safety

- Sessions open with Claude Code's Remote Control on, so you can reach them from your phone
  through Anthropic. Set `remote_control` to `false` to switch that off.
- **Switchboard itself sends nothing out.** No telemetry, no accounts, no network calls except
  to the local model server you configure. Messages, answers, checks and handovers you send go to
  your Claude sessions, and so to Anthropic, like anything you type there. (If you point `llm_url` at another computer,
  conversation text is sent there over plain HTTP: keep it on your own network.)
- The reader shows conversations with page scripts off, no images loaded, raw HTML shown
  as text, and links opening in your normal browser, because conversations can contain
  text from web pages.
- Destructive actions ask first and list what they'll affect. The Bin keeps sessions for
  30 days. `--empty-bin` only deletes with `--yes`.

## Limitations

- Switchboard depends on Claude Code's internal files, which aren't a public API and may
  change. If an update breaks something, please open an issue.
- A check of "I did it", even with a second opinion, is useful evidence, not proof.
- Hiding secrets works on recognisable shapes; an ordinary password can be missed.
- Sending messages, answers and handovers needs sessions opened by Switchboard (in tmux).
- The phone page needs Tailscale and is new; it has had little real-world use.
- Tested on one setup (Linux Mint, Cinnamon, X11). Reports from other desktops are
  very welcome.

## Command line

`switchboard --help` lists everything: `--list`, `--summarise ID`, `--digest`,
`--reopen`, `--delete/--restore ID`, `--move ID FOLDER`, `--phone-on/--phone-off ID`,
`--watch/--stop-watch`, `--phone-page/--stop-phone-page` and more.

Try it without touching your own sessions:

```bash
tools/demo.sh
```

It uses made-up sessions and can't open sessions or restart the computer.

## Tests

```bash
python3 tests/run.py            # or: xvfb-run -a python3 tests/run.py
```

Each test gets its own made-up home folder. Your sessions, settings and tmux are never touched.

## Contributing

Issues and pull requests are welcome, especially support for other desktops and
terminals, and fixes when Claude Code changes its files.

## Licence

[MIT](LICENSE). Built with Claude Code.

"Claude" and "Claude Code" are trademarks of Anthropic, PBC. This project is not
affiliated with, endorsed by or sponsored by Anthropic.
