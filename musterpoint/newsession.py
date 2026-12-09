"""The New session wizard: four short steps (Where, How, Extras, Review), then Start.

Every choice maps to a Claude Code option (see core.build_command). Your last
choices are remembered, and any set of choices can be saved as a named preset.
"""

import os
import shlex
import subprocess
import threading
import time

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, Gdk, GLib, Pango      # noqa: E402

from . import core                            # noqa: E402
from .core import (build_command, start_session, recent_folders, load_presets,   # noqa: E402
                   save_preset, short_dir, ago, MODELS, EFFORTS, HOME)

PERMISSION_TEXT = [
    ("", "Your usual setting", "Whatever your Claude Code settings say."),
    ("manual", "Ask before changes", "Claude asks before editing files or running commands."),
    ("plan", "Plan first", "Claude explores and writes a plan; nothing changes until you approve it."),
    ("acceptEdits", "Accept file edits", "File edits go ahead; commands still ask."),
    ("auto", "Auto mode", "Claude decides what's safe to do without asking."),
    ("dontAsk", "Don't ask", "Anything not already allowed is refused instead of asked."),
    ("bypassPermissions", "Bypass all checks",
     "⚠ Everything runs without asking. Only for throwaway folders you don't mind losing."),
]
EFFORT_TEXT = {"": "Your usual setting", "low": "Low: quick and light", "medium": "Medium",
               "high": "High: thinks harder", "xhigh": "Extra high", "max": "Max: slowest, most thorough"}


def _is_git(path):
    """True inside any git working copy: a repo, a subfolder of one, a worktree or a
    submodule (their .git is a file, not a folder)."""
    if not path or not os.path.isdir(path):
        return False
    try:
        r = subprocess.run(["git", "-C", path, "rev-parse", "--is-inside-work-tree"],
                           capture_output=True, text=True, timeout=3)
        return r.stdout.strip() == "true"
    except (OSError, subprocess.SubprocessError):
        p = os.path.abspath(path)                 # no git program: walk up for .git
        while True:
            if os.path.exists(os.path.join(p, ".git")):
                return True
            if os.path.dirname(p) == p:
                return False
            p = os.path.dirname(p)


class NewSessionDialog(Gtk.Dialog):

    def __init__(self, parent, folder=None):
        super().__init__(title="New session", transient_for=parent, modal=True,
                         use_header_bar=True)
        self.parent_win = parent
        self.set_default_size(780, 640)
        self.opts = dict(load_presets().get("_last") or {})
        self.opts.setdefault("remote", core.remote_default())
        self.opts.pop("message", None)
        if folder:
            self.opts["cwd"] = folder                 # "New session here"

        hb = self.get_header_bar()
        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.NONE)
        sw = Gtk.StackSwitcher(stack=self.stack)
        hb.set_custom_title(sw)

        # presets row
        area = self.get_content_area()
        top = Gtk.Box(spacing=8, margin_start=16, margin_end=16, margin_top=10)
        top.pack_start(Gtk.Label(label="Start from:"), False, False, 0)
        self.preset_box = Gtk.ComboBoxText()
        self.preset_box.append("", "Your last choices")
        for n in sorted(k for k in load_presets() if k != "_last"):
            self.preset_box.append(n, n)
        self.preset_box.set_active_id("")
        self.preset_box.connect("changed", self.on_preset)
        top.pack_start(self.preset_box, False, False, 0)
        area.pack_start(top, False, False, 0)

        self.stack.add_titled(self.page_where(), "where", "1  Where")
        self.stack.add_titled(self.page_how(), "how", "2  How")
        self.stack.add_titled(self.page_extras(), "extras", "3  Extras")
        self.stack.add_titled(self.page_review(), "review", "4  Review")
        self.stack.connect("notify::visible-child", lambda *_: self.on_page())
        area.pack_start(self.stack, True, True, 0)

        bar = Gtk.Box(spacing=8, margin=12)
        self.back = Gtk.Button(label="Back")
        self.back.connect("clicked", lambda *_: self.step(-1))
        self.next = Gtk.Button(label="Next")
        self.next.connect("clicked", lambda *_: self.step(1))
        self.start = Gtk.Button(label="Start session")
        self.start.get_style_context().add_class("suggested-action")
        self.start.connect("clicked", lambda *_: self.on_start())
        self.problem = Gtk.Label(xalign=0)
        self.problem.set_line_wrap(True)
        bar.pack_start(self.problem, True, True, 0)
        for b in (self.start, self.next, self.back):    # reads: Back · Next · Start
            bar.pack_end(b, False, False, 0)
        area.pack_start(bar, False, False, 0)

        self.load_into_widgets()
        self.on_page()

    # ---- pages ---------------------------------------------------------------

    def _page(self):
        sw = Gtk.ScrolledWindow()
        sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin=18)
        sw.add(box)
        return sw, box

    def _h(self, box, text, sub=""):
        l = Gtk.Label(xalign=0)
        l.set_line_wrap(True)
        l.set_markup(f"<b>{GLib.markup_escape_text(text)}</b>" +
                     (f"\n<small>{GLib.markup_escape_text(sub)}</small>" if sub else ""))
        box.pack_start(l, False, False, 0)

    def page_where(self):
        sw, box = self._page()
        from . import agents
        self.tool = Gtk.ComboBoxText()
        for a in agents.available():
            self.tool.append(a, agents.NAMES[a])
        self.tool.set_active_id("claude")
        self.tool.connect("changed", lambda *_: self.on_tool())
        self.tool_note = Gtk.Label(xalign=0)
        self.tool_note.set_line_wrap(True)
        self.tool_note.get_style_context().add_class("dim-label")
        if len(agents.available()) > 1:
            self._h(box, "Which tool?")
            row = Gtk.Box(spacing=10)
            row.pack_start(self.tool, False, False, 0)
            row.pack_start(self.tool_note, True, True, 0)
            box.pack_start(row, False, False, 0)
        self._h(box, "Which folder should it work in?",
                "Your recent project folders, or choose (or create) another.")
        self.folders = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE)
        self.folders.get_style_context().add_class("frame")
        sessions = getattr(self.parent_win, "sessions", [])
        last_used = {}
        for s in sessions:
            c = s.get("cwd")
            if c and s["mtime"] > last_used.get(c, 0):
                last_used[c] = s["mtime"]
        for c in recent_folders(sessions):
            r = Gtk.ListBoxRow()
            r.path = c
            b = Gtk.Box(spacing=8, margin=6)
            b.pack_start(Gtk.Label(label=short_dir(c), xalign=0,
                                   ellipsize=Pango.EllipsizeMode.MIDDLE), True, True, 0)
            n = Gtk.Label(label=("git · " if _is_git(c) else "") + ago(last_used.get(c, 0)))
            n.get_style_context().add_class("dim-label")
            b.pack_end(n, False, False, 0)
            r.add(b)
            self.folders.add(r)
        self.folders.connect("row-selected", self.on_folder_row)
        box.pack_start(self.folders, False, False, 0)
        row = Gtk.Box(spacing=8)
        b = Gtk.Button(label="Choose or create a folder…")
        b.connect("clicked", lambda *_: self.choose_folder())
        row.pack_start(b, False, False, 0)
        self.folder_lbl = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.MIDDLE)
        row.pack_start(self.folder_lbl, True, True, 0)
        box.pack_start(row, False, False, 0)
        self._h(box, "Session name (optional)",
                "Shown in Musterpoint, in Claude's /resume list and on your phone.")
        self.name = Gtk.Entry(placeholder_text="e.g. Garden watering script")
        box.pack_start(self.name, False, False, 0)
        return sw

    def page_how(self):
        sw, box = self._page()
        self._h(box, "Model")
        self.model = Gtk.ComboBoxText()
        self.model.append("", "Your usual setting")
        for m in MODELS:
            self.model.append(m, m.capitalize())
        self.model.append("other", "Other (type a model name)…")
        self.model.connect("changed", lambda *_: self.model_other.set_visible(
            self.model.get_active_id() == "other"))
        box.pack_start(self.model, False, False, 0)
        self.model_other = Gtk.Entry(placeholder_text="full model name, e.g. claude-opus-5-5")
        self.model_other.set_no_show_all(True)
        box.pack_start(self.model_other, False, False, 0)

        self._h(box, "Effort", "How hard Claude thinks before answering. Higher is slower "
                               "and uses more of your plan.")
        self.effort = Gtk.ComboBoxText()
        for e in [""] + EFFORTS:
            self.effort.append(e, EFFORT_TEXT[e])
        box.pack_start(self.effort, False, False, 0)

        self._h(box, "Permissions", "What Claude may do without asking you first.")
        self.perm_buttons = {}
        group = None
        for key, label, desc in PERMISSION_TEXT:
            rb = Gtk.RadioButton.new_from_widget(group)
            group = group or rb
            lab = Gtk.Label(xalign=0)
            lab.set_line_wrap(True)
            lab.set_markup(f"<b>{GLib.markup_escape_text(label)}</b>  "
                           f"<small>{GLib.markup_escape_text(desc)}</small>")
            rb.add(lab)
            self.perm_buttons[key] = rb
            box.pack_start(rb, False, False, 0)

        self._h(box, "Phone and power")
        self.remote = Gtk.CheckButton(label="Show it on my phone (Remote Control)")
        box.pack_start(self.remote, False, False, 0)
        self.ultra = Gtk.CheckButton()
        ul = Gtk.Label(xalign=0)
        ul.set_line_wrap(True)
        ul.set_markup("<b>Ultracode</b>  <small>Let Claude run large multi-agent workflows "
                      "for this job. Much more thorough, and uses much more of your plan. "
                      "Needs a first message (step 3).</small>")
        self.ultra.add(ul)
        box.pack_start(self.ultra, False, False, 0)
        return sw

    def page_extras(self):
        sw, box = self._page()
        self._h(box, "First message (optional)",
                "What to ask straight away. Leave empty to start with a blank session.")
        self.message = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, left_margin=6,
                                    top_margin=4, bottom_margin=4)
        f = Gtk.Frame()
        f.add(self.message)
        f.set_size_request(-1, 90)
        box.pack_start(f, False, False, 0)
        from . import mic
        b = mic.button(self.message, getattr(self.parent_win, "say", lambda t: None))
        if b:
            row = Gtk.Box()
            row.pack_start(b, False, False, 0)
            box.pack_start(row, False, False, 0)

        self._h(box, "Extra folders Claude may use",
                "Besides the main folder, e.g. a shared assets or notes folder.")
        self.dirs = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE)
        self.dirs.get_style_context().add_class("frame")
        box.pack_start(self.dirs, False, False, 0)
        row = Gtk.Box(spacing=6)
        b = Gtk.Button(label="Add folder…")
        b.connect("clicked", lambda *_: self.add_dir())
        row.pack_start(b, False, False, 0)
        b = Gtk.Button(label="Remove")
        b.connect("clicked", lambda *_: self.remove_dir())
        row.pack_start(b, False, False, 0)
        box.pack_start(row, False, False, 0)

        self._h(box, "More")
        wt = Gtk.Box(spacing=8)
        self.worktree = Gtk.CheckButton(label="Work in a separate git worktree")
        self.worktree.set_tooltip_text("A parallel copy of a git project on its own branch, "
                                       "so this session can't disturb your main copy. "
                                       "Good for trying an idea, or running two sessions at once.")
        wt.pack_start(self.worktree, False, False, 0)
        self.worktree_name = Gtk.Entry(placeholder_text="name (optional)")
        wt.pack_start(self.worktree_name, False, False, 0)
        box.pack_start(wt, False, False, 0)
        self.chrome = Gtk.CheckButton(label="Claude in Chrome (let Claude use your Chrome browser)")
        box.pack_start(self.chrome, False, False, 0)
        ag = Gtk.Box(spacing=8)
        ag.pack_start(Gtk.Label(label="Agent (optional)"), False, False, 0)
        self.agent = Gtk.Entry(placeholder_text="name of a custom agent")
        ag.pack_start(self.agent, True, True, 0)
        box.pack_start(ag, False, False, 0)
        self._h(box, "Extra instructions (optional)",
                "Added to Claude's instructions for this session only, e.g. "
                "\"explain everything in plain English\".")
        self.extra = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, left_margin=6,
                                  top_margin=4, bottom_margin=4)
        f = Gtk.Frame()
        f.add(self.extra)
        f.set_size_request(-1, 60)
        box.pack_start(f, False, False, 0)
        return sw

    def page_review(self):
        sw, box = self._page()
        self._h(box, "Ready to start")
        self.summary = Gtk.Label(xalign=0, selectable=True)
        self.summary.set_line_wrap(True)
        box.pack_start(self.summary, False, False, 0)
        self._h(box, "The exact command", "For the curious: this is what Musterpoint will run.")
        self.cmd = Gtk.Label(xalign=0, selectable=True)
        self.cmd.set_line_wrap(True)
        self.cmd.set_line_wrap_mode(Pango.WrapMode.CHAR)
        self.cmd.get_style_context().add_class("monospace")
        box.pack_start(self.cmd, False, False, 0)
        row = Gtk.Box(spacing=8)
        b = Gtk.Button(label="Copy command")
        b.connect("clicked", lambda *_: self.copy_cmd())
        row.pack_start(b, False, False, 0)
        b = Gtk.Button(label="Save these choices as a preset…")
        b.connect("clicked", lambda *_: self.save_as_preset())
        row.pack_start(b, False, False, 0)
        box.pack_start(row, False, False, 0)
        return sw

    # ---- data <-> widgets -------------------------------------------------------

    def on_tool(self):
        t = self.tool.get_active_id()
        passed = ["the folder"] + (["a model typed under “other”"] if t in ("codex", "opencode", "qwen", "aider")
                                   else []) + (["the first message"] if t in ("codex", "qwen") else [])
        self.tool_note.set_text("" if t == "claude" else "Uses its own settings. Only "
                                + " and ".join([", ".join(passed[:-1]), passed[-1]] if len(passed) > 1 else passed)
                                + (" is" if len(passed) == 1 else " are") + " passed on.")
        self.validate()

    def _text(self, tv):
        b = tv.get_buffer()
        return b.get_text(b.get_start_iter(), b.get_end_iter(), False)

    def collect(self):
        mid = self.model.get_active_id() or ""
        o = {"cwd": self.opts.get("cwd", ""), "tool": self.tool.get_active_id() or "claude",
             "name": self.name.get_text().strip(),
             "model": self.model_other.get_text().strip() if mid == "other" else mid,
             "effort": self.effort.get_active_id() or "",
             "permission": next((k for k, b in self.perm_buttons.items() if b.get_active()), ""),
             "remote": self.remote.get_active(),
             "ultracode": self.ultra.get_active(),
             "message": self._text(self.message).strip(),
             "add_dirs": [r.path for r in self.dirs.get_children()],
             "worktree": self.worktree.get_active() and self.worktree.get_sensitive(),
             "worktree_name": self.worktree_name.get_text().strip(),
             "chrome": self.chrome.get_active(),
             "agent": self.agent.get_text().strip(),
             "append_prompt": self._text(self.extra).strip()}
        self.opts = o
        return o

    def load_into_widgets(self):
        o = self.opts
        if not self.tool.set_active_id(o.get("tool") or "claude"):
            self.tool.set_active_id("claude")
        self.set_folder(o.get("cwd", ""))
        self.name.set_text("")
        m = o.get("model", "")
        if m in [""] + MODELS:
            self.model.set_active_id(m)
        else:
            self.model.set_active_id("other")
            self.model_other.set_text(m)
        self.effort.set_active_id(o.get("effort", "") if o.get("effort", "") in EFFORT_TEXT else "")
        self.perm_buttons.get(o.get("permission", ""), self.perm_buttons[""]).set_active(True)
        self.remote.set_active(o.get("remote", core.remote_default()))
        self.ultra.set_active(bool(o.get("ultracode")))
        for c in self.dirs.get_children():
            self.dirs.remove(c)
        for d in o.get("add_dirs") or []:
            self._add_dir_row(d)
        self.worktree.set_active(bool(o.get("worktree")))
        self.worktree_name.set_text(o.get("worktree_name", ""))
        self.chrome.set_active(bool(o.get("chrome")))
        self.agent.set_text(o.get("agent", ""))
        self.extra.get_buffer().set_text(o.get("append_prompt", ""))

    def set_folder(self, path):
        self.opts["cwd"] = path
        self.folder_lbl.set_markup(f"<b>{GLib.markup_escape_text(short_dir(path))}</b>"
                                   if path else "<i>no folder chosen yet</i>")
        git = _is_git(path)
        self.worktree.set_sensitive(git)
        self.worktree_name.set_sensitive(git)
        self.worktree.set_tooltip_text(None if git else "Only for git projects")
        self.validate()

    # ---- actions ---------------------------------------------------------------

    def on_folder_row(self, _lb, row):
        if row is not None:
            self.set_folder(row.path)

    def choose_folder(self):
        d = Gtk.FileChooserDialog(title="Choose or create a folder", transient_for=self,
                                  action=Gtk.FileChooserAction.SELECT_FOLDER)
        d.set_create_folders(True)
        d.add_button("Cancel", Gtk.ResponseType.CANCEL)
        d.add_button("Use this folder", Gtk.ResponseType.OK)
        d.set_current_folder(self.opts.get("cwd") or HOME)
        path = d.get_filename() if d.run() == Gtk.ResponseType.OK else None
        d.destroy()
        if path:
            self.folders.unselect_all()
            self.set_folder(path)

    def _add_dir_row(self, path):
        r = Gtk.ListBoxRow()
        r.path = path
        r.add(Gtk.Label(label=short_dir(path), xalign=0, margin=6))
        self.dirs.add(r)
        r.show_all()

    def add_dir(self):
        d = Gtk.FileChooserDialog(title="Extra folder Claude may use", transient_for=self,
                                  action=Gtk.FileChooserAction.SELECT_FOLDER)
        d.add_button("Cancel", Gtk.ResponseType.CANCEL)
        d.add_button("Add", Gtk.ResponseType.OK)
        d.set_current_folder(HOME)
        path = d.get_filename() if d.run() == Gtk.ResponseType.OK else None
        d.destroy()
        if path:
            self._add_dir_row(path)

    def remove_dir(self):
        r = self.dirs.get_selected_row()
        if r:
            self.dirs.remove(r)

    def on_preset(self, combo):
        key = combo.get_active_id()
        p = load_presets().get(key or "_last") or {}
        cwd = self.opts.get("cwd") if not p.get("cwd") else p["cwd"]
        self.opts = dict(p, cwd=cwd)
        self.load_into_widgets()
        self.on_page()

    def step(self, d):
        pages = ["where", "how", "extras", "review"]
        i = pages.index(self.stack.get_visible_child_name())
        self.stack.set_visible_child_name(pages[max(0, min(3, i + d))])

    def on_page(self):
        name = self.stack.get_visible_child_name()
        self.back.set_sensitive(name != "where")
        self.next.set_visible(name != "review")
        if name == "review":
            self.fill_review()
        self.validate()

    def validate(self):
        if not hasattr(self, "start"):
            return
        argv, problem = build_command(self.collect())
        self.start.set_sensitive(not problem)
        self.problem.set_markup(f"<small>{GLib.markup_escape_text(problem)}</small>"
                                if problem else "")
        return argv

    def fill_review(self):
        o = self.collect()
        perm = next((l for k, l, _ in PERMISSION_TEXT if k == o["permission"]), "")
        lines = [f"• Tool: {self.tool.get_active_text()}",
                 f"• Folder: {short_dir(o['cwd']) or '(none yet)'}",
                 f"• Name: {o['name'] or '(automatic)'}",
                 f"• Model: {o['model'] or 'your usual'}  ·  Effort: {EFFORT_TEXT.get(o['effort'], o['effort'])}",
                 f"• Permissions: {perm}",
                 f"• On your phone: {'yes' if o['remote'] else 'no'}"
                 + ("  ·  Ultracode: yes" if o["ultracode"] else "")]
        if o["add_dirs"]:
            lines.append("• Extra folders: " + ", ".join(short_dir(d) for d in o["add_dirs"]))
        extras = [x for x, on in (("separate worktree", o["worktree"]), ("Claude in Chrome", o["chrome"]),
                                  (f"agent {o['agent']}", o["agent"]),
                                  ("extra instructions", o["append_prompt"])) if on]
        if extras:
            lines.append("• Also: " + ", ".join(extras))
        lines.append("• First message: " + (o["message"][:120] + ("…" if len(o["message"]) > 120 else "")
                                            if o["message"] else "(none: start blank)"))
        if o["tool"] != "claude":                     # say only what will really be passed on
            lines = [l for l in lines if l.startswith(("• Tool", "• Folder", "• First", "• Model"))]
        self.summary.set_text("\n".join(lines))
        argv, problem = build_command(o)
        self.cmd.set_text(shlex.join(argv) if argv else f"(not ready: {problem})")

    def copy_cmd(self):
        argv, _ = build_command(self.collect())
        if argv:
            cb = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
            cb.set_text(f"cd {shlex.quote(self.opts['cwd'])} && {shlex.join(argv)}", -1)
            cb.store()

    def save_as_preset(self):
        d = Gtk.Dialog(title="Save as preset", transient_for=self, modal=True, use_header_bar=True)
        e = Gtk.Entry(placeholder_text="e.g. Game project, Quick question", activates_default=True,
                      width_chars=36, margin=14)
        d.get_content_area().add(e)
        d.add_button("Cancel", Gtk.ResponseType.CANCEL)
        ok = d.add_button("Save", Gtk.ResponseType.OK)
        ok.get_style_context().add_class("suggested-action")
        d.set_default_response(Gtk.ResponseType.OK)
        d.show_all()
        name = e.get_text().strip() if d.run() == Gtk.ResponseType.OK else ""
        d.destroy()
        if name and name != "_last":
            save_preset(name, self.collect())
            if name not in [r[1] for r in self.preset_box.get_model()]:
                self.preset_box.append(name, name)
            self.problem.set_markup(f"<small>Saved preset “{GLib.markup_escape_text(name)}”.</small>")

    def on_start(self):
        o = self.collect()
        argv, problem = build_command(o)
        if problem:
            self.problem.set_markup(f"<small>{GLib.markup_escape_text(problem)}</small>")
            return
        if o["tool"] == "claude" and o["permission"] == "bypassPermissions":
            m = Gtk.MessageDialog(transient_for=self, modal=True,
                                  message_type=Gtk.MessageType.WARNING,
                                  buttons=Gtk.ButtonsType.NONE)
            m.set_markup("<b>Bypass all checks?</b>\n\nClaude will run every command and edit "
                         "every file without asking. Only do this in a throwaway folder.")
            m.add_button("Cancel", Gtk.ResponseType.CANCEL)
            go = m.add_button("Start anyway", Gtk.ResponseType.OK)
            go.get_style_context().add_class("destructive-action")
            ok = m.run() == Gtk.ResponseType.OK
            m.destroy()
            if not ok:
                return
        save_preset("_last", o)
        ok, msg = start_session(o)
        if not ok:                                    # stay open: nothing you wrote is lost
            self.problem.set_markup(f"<small>Didn't start: {GLib.markup_escape_text(msg)}</small>")
            return
        self.result = (ok, msg)
        self.response(Gtk.ResponseType.OK)
