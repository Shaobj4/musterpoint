<p align="center"><img src="data/switchboard.svg" width="96" alt=""></p>

<h1 align="center">Switchboard</h1>

<p align="center"><a href="https://github.com/Shaobj4/switchboard/actions/workflows/tests.yml"><img src="https://github.com/Shaobj4/switchboard/actions/workflows/tests.yml/badge.svg" alt="Tests"></a>
<a href="https://github.com/Shaobj4/switchboard/releases/latest"><img src="https://img.shields.io/github/v/release/Shaobj4/switchboard" alt="Latest release"></a>
<a href="LICENSE"><img src="https://img.shields.io/badge/licence-MIT-blue" alt="MIT licence"></a></p>

<p align="center"><b>One window for all your AI coding sessions.</b><br>
Claude Code, Codex, OpenCode, Goose, Qwen Code, Crush and Aider, side by side.<br>
See which ones need you, what each was doing, and get back to any of them in one click.</p>

<p align="center"><i>Linux (GTK). Free and open source (MIT). Not made by, or connected with, Anthropic, OpenAI or any
other company whose tools it works with.</i></p>

![Switchboard in 21 seconds](docs/demo.gif)

**Install:** `curl -fsSL https://raw.githubusercontent.com/Shaobj4/switchboard/main/get.sh | bash`
([what it does](#install)) · **Try it first with made-up sessions:** `tools/demo.sh`

## Why

If you run several AI coding sessions at once, you lose track: which one is waiting for an answer,
which one finished an hour ago, what that session from Tuesday was even about, and how to get back
into it (find the right folder, find its ID, remember each tool's resume command…).

Switchboard is one window for all of it, plus a small background helper that taps you on the
shoulder when a session needs you. It only reads each tool's own files: it never changes them.

## Which tools, and what works with each

| | Claude Code | Codex, OpenCode, Goose, Qwen Code, Crush, Aider |
|---|:-:|:-:|
| Listed, searched, read, summarised, grouped, favourited | ✅ | ✅ |
| Open again in the right folder, or start a new one | ✅ | ✅ (Aider: only its newest chat) |
| Live chat view | ✅ follow and reply | ✅ follow |
| Alerts when it needs you or has finished | ✅ | – |
| Answer in place, send a message, hand over to a fresh session | ✅ | – |
| Phone page and Remote Control | ✅ | – |
| Bin, archive, move to another folder, fork | ✅ | – |

The tools Switchboard can't type into yet are read from their own files, so nothing is sent to them.

## What it does

**See everything**
- **Families**: a session's earlier parts (before a handover, or the original of a copy) sit just
  under its newest part, smaller, or hidden if you prefer.
- **Every session in one list**, from every tool, with a badge for each: status (working, needs you,
  open, on your phone), folder, last active, size and model. Sort, search, group, favourite, rename,
  archive. Very short sessions are hidden until you ask.
- **Search inside every conversation**, with the matching line highlighted, or **describe it** in your
  own words: a small search model finds the conversations that mean the same, whatever words they used.
- **Read** any conversation as a chat without opening it, with tool steps folded away; export it as
  Markdown. **Chat view**: follow an open session live, see what it is doing right now, and preview the
  files it made.
- **Summaries by a local model** on your own computer (optional): what each session is about, what got
  done, what is left, what is waiting on you. **Today**: a short daily digest.
- **Usage**: tokens per day and per session, counted from your own files. **Context meter**: how full
  a Claude session is.

**Act on it** (Claude Code sessions)
- **Needs you**: every question your sessions are waiting on, in one place. Answer, or press "I did it"
  and the session checks for proof (a fresh session can give a second opinion).
- **Hand over and continue**: a full session writes everything down, and part 2 opens with the same
  settings. If it is busy, Switchboard waits until it is free.
- **Pick up the next step** a session's last message names, after you say yes. Any command other than
  `claude` is typed into a terminal for you, never run.
- **Next message** suggestions, **one message to many** sessions, and **voice input** (offline, with
  whisper.cpp).
- **Phone page** (off until you switch it on): see your sessions and open them from your phone, over
  your own Tailscale network, with a passcode.
- **Safe to retire?**: files, git state and open questions of an old session at a glance.
- **Bin** with 30-day restore, **archive** to another drive, **move** to another folder, **fork**,
  **pause all** (close everything cleanly; reopen it later with one click) and **pause and reboot**
  (restart, then reopen everything after you log in, or leave it closed).

**Start new ones**
- A short wizard (Ctrl+N) for any installed tool: folder, model, effort, permission mode (including
  *plan first*), Remote Control, a first message and more. It shows the exact command.

**Make it yours**
- 51 themes, some like paper, three layouts, three sizes of text.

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

| Hand over: waits until the session is free | Reader |
|---|---|
| ![Handover](docs/screenshots/handover.png) | ![Reader](docs/screenshots/reader.png) |

![Themes](docs/screenshots/themes.png)

## Requirements

- Linux with an X11 desktop. Tested on **Linux Mint (Cinnamon)**; other desktops
  should work but are untested. On Wayland it can't bring other windows to the front, or tell
  which one you are looking at (so "has finished" alerts also come for that one).
- Python 3.10+, GTK 3, WebKit2GTK 4.1, `tmux`, `wmctrl`, `xprop`, `notify-send`
- At least one of the tools it works with: [Claude Code](https://docs.anthropic.com/en/docs/claude-code),
  Codex, OpenCode, Goose, Qwen Code, Crush or Aider. It finds the chats of every one you use.
- Optional: a local model server for summaries, the Needs-you list and the digest
  (see below). Everything else works without one.
- Optional, for search by meaning: llama.cpp's `llama-server` and Python's numpy (`python3-numpy`). The
  small search model itself is downloaded the first time you use it.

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

Appearance (☰ menu): theme, layout density (compact, comfortable, detailed) and size
(70–150%; Ctrl+= / Ctrl+− / Ctrl+0). Right-click a column heading to show or hide columns.

Ctrl+N new session · Enter open/show · Space read · F2 rename · Ctrl+D favourite · Delete → Bin ·
Ctrl+F search · Ctrl+R refresh · F11 full screen · right-click for everything else.

## How it works

- Each tool keeps its chats in its own files: Claude Code in `~/.claude/projects/`, Codex in
  `~/.codex/sessions/`, OpenCode, Goose and Crush in small databases, Qwen Code in `~/.qwen/`, Aider
  in each project folder. Switchboard **reads** them, and keeps private copies of the other tools'
  chats so that one list, search and reader work for all. It changes Claude Code's files only when you
  ask: moving a session to its Bin, its archive or another folder.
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

- Switchboard reads each tool's own files, which aren't a public interface and may change. If an
  update of a tool breaks something, please open an issue.
- Typing into sessions (answers, messages, handovers, phone) works only with Claude Code so far.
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
