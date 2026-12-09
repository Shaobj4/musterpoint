"""Settings, in ~/.config/musterpoint/config.json (written with defaults on first run).

Everything is optional. Without a local model, Musterpoint still lists, opens,
searches, reads and organises sessions; summaries, the Needs-you list and the
daily digest need one.
"""

import json
import os

HOME = os.path.expanduser("~")


def _move_old_folders():
    """Musterpoint was called Switchboard until 0.10.0. Its folders move to the new name once,
    and the old name stays behind as a link to the new folder, so a path written down anywhere
    (a handover queue, a launcher, another script) keeps working. Nothing is copied or deleted."""
    cfg = os.environ.get("XDG_CONFIG_HOME", os.path.join(HOME, ".config"))
    for parent in (cfg, os.path.join(HOME, ".local", "state"), os.path.join(HOME, ".local", "share")):
        old, new = os.path.join(parent, "switchboard"), os.path.join(parent, "musterpoint")
        try:
            if not os.path.lexists(old) or os.path.lexists(new):
                continue                              # nothing to move, or done (or both there: left alone)
            os.rename(old, new)                       # (a folder, or a link to one elsewhere)
            try:
                os.symlink(new, old)
            except OSError:
                os.rename(new, old)                   # no link: put it back as it was
        except OSError:
            pass


_move_old_folders()
CONFIG_DIR = os.path.join(os.environ.get("XDG_CONFIG_HOME", os.path.join(HOME, ".config")),
                          "musterpoint")
CONFIG_FILE = os.path.join(CONFIG_DIR, "config.json")

DEFAULT_GROUPS = {
    "Coding": "writing, fixing or reviewing software",
    "Writing": "documents, articles, emails, notes",
    "Research": "questions, comparisons, looking things up, shopping",
    "System & setup": "setting up or fixing a computer, tools, drivers, servers",
    "Data & files": "organising, converting, backing up or analysing files and data",
    "Games & media": "games, emulators, video, music, art",
    "Learning": "courses, explanations, studying a topic",
    "Other": "anything else",
}

DEFAULTS = {
    # Your first name, used in summaries ("waiting on Sam"). Blank = "the user".
    "user_name": "",
    # Any OpenAI-compatible local server: llama.cpp's llama-server, Ollama
    # (http://127.0.0.1:11434), LM Studio (http://127.0.0.1:1234) ...
    "llm_url": "http://127.0.0.1:8080",
    # Model name to ask for (Ollama and LM Studio need one). Blank = server default.
    "llm_model": "",
    # Optional: if nothing answers at llm_url, start this llama-server binary with
    # this .gguf model on own_server_port, and stop it after 10 idle minutes.
    "own_server_bin": "",
    "own_server_model": "",
    "own_server_port": 8091,
    # Where that own server runs: "gpu" (fast, uses graphics memory) or "cpu" (slower,
    # uses normal memory only, so other programs keep the graphics card).
    "own_server_device": "gpu",
    # Terminal to open sessions in: auto, gnome-terminal, konsole, xfce4-terminal,
    # kitty, alacritty, wezterm, ghostty, foot, kgx, ptyxis, tilix, mate-terminal, x-terminal-emulator.
    "terminal": "auto",
    # Where "Archive and move files" puts sessions (blank = ~/.local/share/musterpoint/archive).
    # Can be another drive; archived sessions show in Musterpoint while it's reachable.
    "archive_dir": "",
    # Claude Code's program, when it isn't on the PATH (the installer fills this in).
    "claude_bin": "",
    # Search by meaning: the small model's file (downloaded on first use) and the port it runs on.
    "meaning_model": "",
    "meaning_port": 8094,
    # Open sessions with Remote Control on, so they appear in the Claude app on your phone.
    "remote_control": True,
    # Optional Markdown checklist file: "send to my to-do list" adds "- [ ] item".
    "todo_file": "",
    # Optional voice input: a whisper.cpp "whisper-cli" program and a .bin model. "cpu"
    # (the default) leaves the graphics card alone; "gpu" is faster.
    "whisper_bin": "",
    "whisper_model": "",
    "whisper_device": "cpu",
    # "Show in the Claude app": "browser" opens claude.ai, "app" opens the desktop app.
    "claude_links": "browser",
    # The private phone page (off unless switched on in the menu) listens on this port.
    "phone_port": 8788,
    # Topic groups the local model sorts sessions into: name -> short hint.
    "groups": DEFAULT_GROUPS,
}


PROBLEM = []                    # what is wrong with the settings file, in words


def put(key, value):
    """Save one setting, leaving the rest as they are. Returns a problem or ""."""
    return put_many({key: value})


def put_many(new):
    """Save some settings, leaving the rest as they are. One window at a time, so two can't
    undo each other's changes. Returns a problem or ""."""
    import fcntl
    os.makedirs(CONFIG_DIR, exist_ok=True)
    with open(os.path.join(CONFIG_DIR, ".config.lock"), "w") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        return _put_many(new)


def _put_many(new):
    import tempfile
    try:
        with open(CONFIG_FILE) as fh:
            cfg = json.load(fh)
        if not isinstance(cfg, dict):
            return "the settings file isn't a list of settings"
    except FileNotFoundError:
        cfg = dict(DEFAULTS)
    except (OSError, ValueError) as e:
        return f"the settings file can't be read: {e}"
    if all(cfg.get(k) == v for k, v in new.items()):
        return ""
    cfg.update(new)
    mode = os.stat(CONFIG_FILE).st_mode & 0o777 if os.path.exists(CONFIG_FILE) else 0o600
    real = os.path.realpath(CONFIG_FILE)
    try:
        os.makedirs(os.path.dirname(real), exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".sb-", dir=os.path.dirname(real))
        with os.fdopen(fd, "w") as fh:
            json.dump(cfg, fh, indent=2)
        os.chmod(tmp, mode)
        os.replace(tmp, real)
    except OSError as e:
        return str(e)
    return ""


def load():
    cfg = dict(DEFAULTS)
    try:
        with open(CONFIG_FILE) as fh:
            mine = json.load(fh)
        if not isinstance(mine, dict):
            raise ValueError("it should begin with { and end with }")
        for k, v in mine.items():
            want = DEFAULTS.get(k)
            if want is not None and type(v) is not type(want):
                PROBLEM.append(f"“{k}” should be {({str: 'text in quotes', int: 'a number', bool: 'true or false', dict: 'a list of names and hints'})[type(want)]}")
                continue
            cfg[k] = v
    except FileNotFoundError:
        try:
            os.makedirs(CONFIG_DIR, exist_ok=True)
            with open(CONFIG_FILE, "w") as fh:
                json.dump(DEFAULTS, fh, indent=2)
        except OSError:
            pass
    except (OSError, ValueError) as e:
        PROBLEM.append(f"it can't be read, so the usual settings are used: {e}")
    cfg["llm_url"] = cfg["llm_url"].strip().rstrip("/").removesuffix("/v1")
    if not isinstance(cfg.get("groups"), dict) or not cfg["groups"]:
        cfg["groups"] = DEFAULT_GROUPS
    return cfg


CFG = load()
USER = CFG.get("user_name") or "the user"
