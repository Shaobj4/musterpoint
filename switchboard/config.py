"""Settings, in ~/.config/switchboard/config.json (written with defaults on first run).

Everything is optional. Without a local model, Switchboard still lists, opens,
searches, reads and organises sessions; summaries, the Needs-you list and the
daily digest need one.
"""

import json
import os

HOME = os.path.expanduser("~")
CONFIG_DIR = os.path.join(os.environ.get("XDG_CONFIG_HOME", os.path.join(HOME, ".config")),
                          "switchboard")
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
    # kitty, alacritty, wezterm, tilix, mate-terminal, x-terminal-emulator.
    "terminal": "auto",
    # Where "Archive and move files" puts sessions (blank = ~/.local/share/switchboard/archive).
    # Can be another drive; archived sessions show in Switchboard while it's reachable.
    "archive_dir": "",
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


def load():
    cfg = dict(DEFAULTS)
    try:
        with open(CONFIG_FILE) as fh:
            cfg.update(json.load(fh))
    except FileNotFoundError:
        try:
            os.makedirs(CONFIG_DIR, exist_ok=True)
            with open(CONFIG_FILE, "w") as fh:
                json.dump(DEFAULTS, fh, indent=2)
        except OSError:
            pass
    except (OSError, ValueError):
        pass
    if not isinstance(cfg.get("groups"), dict) or not cfg["groups"]:
        cfg["groups"] = DEFAULT_GROUPS
    return cfg


CFG = load()
USER = CFG.get("user_name") or "the user"
