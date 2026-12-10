<p align="center"><img src="data/musterpoint.svg" width="96" alt=""></p>

<h1 align="center">Musterpoint</h1>

<p align="center"><a href="https://github.com/Shaobj4/musterpoint/actions/workflows/tests.yml"><img src="https://github.com/Shaobj4/musterpoint/actions/workflows/tests.yml/badge.svg" alt="Tests"></a>
<a href="https://github.com/Shaobj4/musterpoint/releases/latest"><img src="https://img.shields.io/github/v/release/Shaobj4/musterpoint" alt="Latest release"></a>
<a href="LICENSE"><img src="https://img.shields.io/badge/licence-MIT-blue" alt="MIT licence"></a></p>

<p align="center"><b>Every AI coding session, mustered in one window.</b><br>
Claude Code, Codex, OpenCode, Goose, Qwen Code, Crush and Aider, side by side.<br>
See which ones need you, what each was doing, and get back to any of them in one click.</p>

<p align="center"><i>A muster point is where everyone gathers to be counted. Musterpoint does that for your AI
coding sessions: all of them in one place, the ones waiting for you called out first, and none left
behind when a session fills up. (It was called Switchboard until version 0.10.)</i></p>

<p align="center"><i>Linux (GTK). Free and open source (MIT). Not made by, or connected with, Anthropic, OpenAI or any
other company whose tools it works with.</i></p>

![Musterpoint in 25 seconds](docs/demo.gif)

**Install:** `curl -fsSL https://raw.githubusercontent.com/Shaobj4/musterpoint/main/get.sh | bash`
([what it does](#install)) · **Try it first with made-up sessions:** `tools/demo.sh`

## Highlights

- 🗂 **Seven tools, one list.** Claude Code, Codex, OpenCode, Goose, Qwen Code, Crush and Aider, with what
  each session is doing right now, which ones need you, and how full they are.
- 🔎 **Find anything, even when you've forgotten the words.** Search every conversation, or just describe
  what you were doing: a small model on your own computer finds the sessions that mean the same.
- 🤝 **Never lose the thread.** A full session hands over to a fresh one with everything written down, and
  the parts of a long piece of work stay together as one family in the list.
- ⏳ **Answer from one place.** Every question your sessions are waiting on, in one page; answer it there,
  or say "I did it" and let the session check.
- 💻 **See what each session is doing to your computer.** Processor, graphics card and memory per
  session, even for background jobs it started, and a Focus mode that pauses them all when you need the computer yourself.
- ⏸ **Stop for the day, carry on tomorrow.** Pause every session cleanly, restart if you like, and reopen
  the lot with one click.
- 📱 **From your phone too**, over your own private network, with a passcode.
- 🔒 **Private by design.** It reads the tools' own files and keeps everything on your computer.

## Why

If you run several AI coding sessions at once, you lose track: which one is waiting for an answer,
which one finished an hour ago, what that session from Tuesday was even about, and how to get back
into it (find the right folder, find its ID, remember each tool's resume command…).

Musterpoint is one window for all of it, plus a small background helper that taps you on the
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
| Bin, archive their files to another drive, move to another folder, fork | ✅ | – |

The tools Musterpoint can't type into yet are read from their own files, so nothing is sent to them.

## What it does

**See everything**
- **Families**: a session's earlier parts (before a handover, or the original of a copy) sit just
  under its newest part, whatever you sort by. Click ▾ beside a title to fold them away, ▸ to show them.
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
- **Plans, limits and billing**: each tool's weekly and 5-hour use, reset times, credits, OpenCode use
  per model, and a countdown to each billing day, read from the tools' own files.
- **Machine**: round gauges for the processor, graphics, memory and fans with a 10-minute line each;
  the power mode, fans and sleep (now, or when your sessions finish) in one click; and what is using
  the computer, grouped by the session that started it, with Pause, Resume and a **Focus mode** (free the computer for a game, video editing or any big job of your own).
- **Usage**: tokens per day and per session, counted from your own files. **Context meter**: how full
  a Claude session is.

**Act on it** (Claude Code sessions)
- **Needs you**: every question your sessions are waiting on, in one place. Answer, or press "I did it"
  and the session checks for proof (a fresh session can give a second opinion).
- **Hand over and continue**: a full session writes everything down, and part 2 opens with the same
  settings, in the Claude app too if you tick it. If it is busy, Musterpoint waits until it is free and
  says what it is waiting for. A session too full to write
  its own handover gets one written by a fresh session from the saved conversation.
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

![Every session in one list, with families](docs/screenshots/main.png)

| Describe it: search by meaning | Needs you |
|---|---|
| ![Describe it](docs/screenshots/describe.png) | ![Needs you](docs/screenshots/needs.png) |
| **Search inside every conversation** | **Today** |
| ![Search](docs/screenshots/search.png) | ![Today](docs/screenshots/today.png) |
| **Pause all** | **Usage** |
| ![Pause all](docs/screenshots/pause.png) | ![Usage](docs/screenshots/usage.png) |

| Chat, with the files it made | Pick up the next step |
|---|---|
| ![Chat](docs/screenshots/chat.png) | ![Pick up the next step](docs/screenshots/next-step.png) |

| New session: where | New session: how |
|---|---|
| ![New session, step 1](docs/screenshots/new-session-where.png) | ![New session, step 2](docs/screenshots/new-session-how.png) |

| Hand over: even a session too full to write | Reader |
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
  small search model (146 MB) is downloaded the first time you use it, after you say yes.

## Install

```bash
curl -fsSL https://raw.githubusercontent.com/Shaobj4/musterpoint/main/get.sh | bash
```

This downloads the newest release and installs it for your user only (no `sudo`). Run it again to
update. Prefer to look first? Read [`get.sh`](get.sh), or do it by hand:

```bash
git clone https://github.com/Shaobj4/musterpoint.git
cd musterpoint
./install.sh               # --no-helper: without alerts and automatic summaries
```

If something is missing, it installs nothing and prints the command you need (for Debian, Ubuntu,
Mint, Fedora or Arch; only Mint has been tested), for example:

```bash
sudo apt install python3-gi python3-gi-cairo gir1.2-gtk-3.0 gir1.2-webkit2-4.1 python3-markdown tmux wmctrl x11-utils libnotify-bin
```

Then open **Musterpoint** from your menu, or run `musterpoint`. Tip: give it a
keyboard shortcut in your desktop settings.

To remove: run `uninstall.sh` (in `~/.local/share/musterpoint/source` or your clone). Sessions in
Claude Code's own folder are never touched. Sessions you put in Musterpoint's Bin or archive stay
in its folder: restore them first if you want them back. `--all` also deletes Musterpoint's data,
including its Bin, after asking.

## Local model (optional)

Musterpoint talks to any **OpenAI-compatible** server on your machine. A small model
is plenty: it was developed with Gemma 4 E4B (Q4, about 4 GB).

**llama.cpp**
```bash
llama-server -m your-model.gguf --port 8080 -c 12288 --jinja
```

**Ollama**: set `"llm_url": "http://127.0.0.1:11434"` and `"llm_model": "gemma3:4b"` (or
any model you've pulled).

**LM Studio**: start its server and set `"llm_url": "http://127.0.0.1:1234"`.

Or let Musterpoint start llama.cpp only when it needs it, and stop it after 10 idle
minutes: set `own_server_bin` and `own_server_model`. Set `own_server_device` to `"cpu"`
(or tick ☰ → *Run my local model in normal memory*) to keep it off the graphics card:
slower, but games and other AI apps keep all the video memory.

## Settings

`~/.config/musterpoint/config.json` is created on first run. After changing it, close and reopen
Musterpoint:

| Key | What it does |
|---|---|
| `user_name` | Your first name, used in summaries ("waiting on Sam"). |
| `llm_url`, `llm_model` | Your local model server, and which model to ask for. |
| `own_server_bin`, `own_server_model`, `own_server_port` | Optional llama-server to start on demand. |
| `own_server_device` | `gpu` (default, fast) or `cpu` (normal memory, leaves the graphics card free). |
| `claude_bin` | Full path of Claude Code's program, if it isn't found (the installer fills it in). |
| `claude_links` | `browser` (default) or `app`: where *Show in the Claude app* opens a phone-connected session. |
| `remote_control` | `true` (default): sessions open with Remote Control on, so they appear in the Claude app. |
| `terminal` | `auto`, or one of gnome-terminal, ptyxis, konsole, xfce4-terminal, kitty, alacritty, wezterm, ghostty, foot, kgx, tilix, mate-terminal. |
| `todo_file` | A Markdown file for "send to my to-do list" (adds `- [ ] item`). |
| `whisper_bin`, `whisper_model` | Optional voice input: a whisper.cpp `whisper-cli` program and a `.bin` model. |
| `phone_port` | Port for the phone page (default 8788; the page is off until you switch it on). |
| `whisper_device` | `cpu` (default, leaves the graphics card alone) or `gpu`. |
| `meaning_model`, `meaning_port` | Search by meaning: where the small model's file is (default: downloaded into `~/.local/share/musterpoint/models`) and the port it runs on while searching (8094). |
| `archive_dir` | Where *Archive and move its files* puts sessions (default `~/.local/share/musterpoint/archive`; can be another drive). |
| `groups` | Topic groups for sorting sessions: name → short hint for the model. |

## Keyboard

Appearance (☰ menu): theme, layout density (compact, comfortable, detailed) and size
(70–150%; Ctrl+= / Ctrl+− / Ctrl+0). Right-click a column heading to show or hide columns.

Ctrl+N new session · Enter open/show · Space read · F2 rename · Ctrl+D favourite · Delete → Bin ·
Ctrl+F search · Ctrl+R refresh · F11 full screen · right-click for everything else.

## How it works

- Each tool keeps its chats in its own files: Claude Code in `~/.claude/projects/`, Codex in
  `~/.codex/sessions/`, OpenCode, Goose and Crush in small databases, Qwen Code in `~/.qwen/`, Aider
  in each project folder. Musterpoint **reads** them, and keeps private copies of the other tools'
  chats so that one list, search and reader work for all. It changes Claude Code's files only when you
  ask: moving a session to its Bin, its archive or another folder.
- Its own data (your names, favourites, summaries, search index, digests) lives in
  `~/.local/state/musterpoint/`, and its Bin in `~/.local/share/musterpoint/bin/`.
- Sessions opened from Musterpoint run inside `tmux`, in a normal-looking terminal
  window. That is what lets **Phone on/off** type `/remote-control` for you. It only
  types when the session is idle and its input box is empty, so it never answers a
  question or adds to something you're typing.
- The background helper (`musterpoint --watch`, started at login) watches session
  status every 2 seconds for alerts, keeps the search index fresh, summarises new sessions,
  and writes the morning digest. An existing summary is kept until you press **Update summary**
  (or tick *Update old summaries by themselves*). Summaries wait while an NVIDIA graphics card is
  busy (a game, say).
- **Search by meaning** turns each piece of each conversation into a list of numbers with a small model
  (nomic-embed-text), so that pieces about the same thing get similar numbers; your description is
  turned into numbers the same way, and the closest win, blended with a plain match on your own words.
  The model runs on the processor at low priority, starts when needed (a third of a second) and closes
  as soon as it has finished. Each session is read once; after that only what is new.

## Privacy and safety

- Sessions open with Claude Code's Remote Control on, so you can reach them from your phone
  through Anthropic. Set `remote_control` to `false` to switch that off.
- **Musterpoint itself sends nothing out.** No telemetry, no accounts. Its only network calls are to the
  local model server you configure and, once and only if you say yes, the download of the small search
  model from Hugging Face (checked against its published fingerprint). What you search for never leaves
  your computer. Messages, answers, checks and handovers you send go to your Claude sessions, and so to
  Anthropic, like anything you type there. (If you point `llm_url` at another computer, conversation text
  is sent there over plain HTTP: keep it on your own network.)
- The reader shows conversations with page scripts off, no images loaded, raw HTML shown
  as text, and links opening in your normal browser, because conversations can contain
  text from web pages.
- Destructive actions ask first and list what they'll affect. The Bin keeps sessions for
  30 days. `--empty-bin` only deletes with `--yes`.

## Limitations

- Musterpoint reads each tool's own files, which aren't a public interface and may change. If an
  update of a tool breaks something, please open an issue.
- Typing into sessions (answers, messages, handovers, phone) works only with Claude Code so far.
- A check of "I did it", even with a second opinion, is useful evidence, not proof.
- Hiding secrets works on recognisable shapes; an ordinary password can be missed.
- Sending messages, answers and handovers needs sessions opened by Musterpoint (in tmux).
- The phone page needs Tailscale and is new; it has had little real-world use.
- Tested on one setup (Linux Mint, Cinnamon, X11). Reports from other desktops are
  very welcome.

## Project status

Young and moving fast: first released on 29 November 2026, and used every day by its author to run a
dozen or so sessions at a time. Every change runs **[the tests](tests/)** (more than 40 scripts, each in
its own made-up home folder) on GitHub, and the code has been reviewed by several AI models from
different companies (Claude, Codex, and Kimi, GPT, Gemini and DeepSeek through OpenCode), each working on
a sealed, read-only copy. Tested on Linux Mint with Cinnamon on X11; other desktops, Wayland and the
Fedora and Arch install commands are untested. Bug reports are very welcome.

## Command line

`musterpoint --help` lists everything: `--list`, `--summarise ID`, `--digest`,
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
terminals, more tools, and fixes when a tool changes its files.

## Licence

[MIT](LICENSE). Built with Claude Code.

"Claude" and "Claude Code" are trademarks of Anthropic, PBC; "Codex" belongs to OpenAI; the other
tools' names belong to their owners. This project is not affiliated with, endorsed by or sponsored by
any of them.
