"""An open session as a readable chat inside the window, updating as it works, with a
box to reply. The terminal it really runs in is one click away.

The page's own scripts are off (conversations can hold text from web pages); only this
program adds new messages and scrolls.
"""

import json
import os
import threading
import time

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("WebKit2", "4.1")
from gi.repository import Gtk, Gdk, GLib, WebKit2      # noqa: E402

from . import prompts
from . import activity, agents, core, handover, mic, pickup    # noqa: E402
from .reader import Reader, build_html, render, _hex   # noqa: E402

FIRST = 3 * 1024 * 1024           # how much of a long conversation to show at first
KEEP = 400


class Chat(Gtk.Box):

    def __init__(self, win, on_back, on_terminal):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.win, self.s, self.gen, self.busy = win, None, 0, False
        bar = Gtk.Box(spacing=8, margin=8)
        bar.pack_start(win._btn("Back", "go-previous-symbolic", "Back to the list   Esc", on_back),
                       False, False, 0)
        self.title = Gtk.Label(xalign=0, ellipsize=3)
        bar.pack_start(self.title, True, True, 4)
        self.state = Gtk.Label()
        bar.pack_start(self.state, False, False, 4)
        bar.pack_end(win._btn("Terminal", "utilities-terminal-symbolic", "The window it really "
                              "runs in", lambda: on_terminal(self.s["id"])), False, False, 0)
        self.app_btn = win._btn("Claude app", "send-to-symbolic", "Open it in the Claude app "
                                "or claude.ai (needs its phone connection on)",
                                lambda: win.show_in_app(self.s["id"]))
        bar.pack_end(self.app_btn, False, False, 0)
        bar.pack_end(self.view_button(), False, False, 0)
        self.next_btn = win._btn("Next step…", "media-playback-start-symbolic", "Its last message "
                                 "names something to do next: look at it, then say yes or no",
                                 lambda: win.on_pickup(self.s["id"]), "suggested-action")
        self.next_btn.show_all()
        self.next_btn.set_no_show_all(True)
        self.next_btn.hide()
        self.next_sig = None
        self.files_btn = Gtk.ToggleButton(label="Files")
        self.files_btn.set_tooltip_text("What this session made, with a preview")
        self.files_btn.connect("toggled", lambda *_: self.on_files())
        bar.pack_end(self.files_btn, False, False, 0)
        self.pack_start(bar, False, False, 0)
        st = WebKit2.Settings()
        st.set_enable_javascript(True)                # for this program only:
        st.set_enable_javascript_markup(False)        # nothing in the page itself may run
        for name in ("set_enable_webgl", "set_enable_media", "set_enable_hyperlink_auditing",
                     "set_enable_dns_prefetching", "set_enable_webaudio",
                     "set_enable_html5_database", "set_enable_html5_local_storage"):
            if hasattr(st, name):
                getattr(st, name)(False)
        st.set_auto_load_images(False)
        self.web = WebKit2.WebView(settings=st)
        self.web.connect("mouse-target-changed", Reader.show_target)
        self.web.connect("decide-policy", lambda w, d, k: Reader.on_policy(self, w, d, k))
        self.web.connect("load-changed", lambda _w, e: e == WebKit2.LoadEvent.FINISHED
                         and (self.apply_steps(),
                              self.js("window.scrollTo(0, document.body.scrollHeight)")))
        self.split = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
        self.split.pack1(self.web, True, False)
        self.panel = None                             # made the first time it is asked for
        self.pack_start(self.split, True, True, 0)
        self.now = Gtk.Label(xalign=0, margin_start=12, margin_end=12, ellipsize=3)
        self.now.get_style_context().add_class("sb-dim")
        self.now.set_no_show_all(True)               # takes a line only while it has something to say
        self.pack_start(self.now, False, False, 2)
        self.note = Gtk.Label(xalign=0, margin_start=12, margin_end=12)
        self.note.set_line_wrap(True)
        line = Gtk.Box(spacing=6)                     # not in the top bar: the title needs the room
        line.pack_start(self.note, True, True, 0)
        self.next_btn.set_margin_end(8)
        line.pack_end(self.next_btn, False, False, 0)
        self.pack_start(line, False, False, 2)
        self.perm = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, margin_start=8, margin_end=8)
        self.perm_sig, self.perm_reading = None, False
        self.pack_start(self.perm, False, False, 0)   # a permission question, while it asks one
        row = Gtk.Box(spacing=6, margin=8)
        self.text = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, left_margin=8, right_margin=8,
                                 top_margin=6, bottom_margin=6, accepts_tab=False)
        self.text.connect("key-press-event", self.on_key)
        self.text.connect("preedit-changed", lambda _t, s: setattr(self, "composing", s))
        sw = Gtk.ScrolledWindow()
        sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        sw.set_size_request(-1, 64)
        sw.add(self.text)
        frame = Gtk.Frame(shadow_type=Gtk.ShadowType.NONE)
        frame.get_style_context().add_class("sb-reply")
        frame.add(sw)
        row.pack_start(frame, True, True, 0)
        self.mic = win._mic(row, self.text)
        self.send_btn = win._btn("Send", "mail-send-symbolic", "Enter sends, Shift+Enter makes a "
                                 "new line", self.send, "suggested-action")
        self.send_btn.set_valign(Gtk.Align.CENTER)
        row.pack_start(self.send_btn, False, False, 0)
        self.row = row
        self.pack_start(row, False, False, 0)
        GLib.timeout_add_seconds(2, self.poll)

    def view_button(self):
        """One small button for how much of the chat to show."""
        win = self.win
        self.steps = Gtk.ComboBoxText()
        for k, n in (("hide", "Hidden"), ("fold", "Folded"), ("open", "Shown in full")):
            self.steps.append(k, n)
        self.steps.set_active_id(win.ui.get("chat_steps", "fold"))
        if not self.steps.get_active_id():
            self.steps.set_active_id("fold")
        self.steps.connect("changed", lambda *_: self.on_steps())
        b = Gtk.MenuButton()
        row = Gtk.Box(spacing=6)
        row.add(Gtk.Image.new_from_icon_name("view-more-symbolic", Gtk.IconSize.BUTTON))
        row.add(Gtk.Label(label="View"))
        b.add(row)
        b.set_tooltip_text("Steps, minimise and expand")
        pop = Gtk.Popover()
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin=12)
        line = Gtk.Box(spacing=8)
        line.pack_start(Gtk.Label(label="Steps:", xalign=0), False, False, 0)
        line.pack_start(self.steps, True, True, 0)
        box.add(line)
        for text, on in (("Minimise all messages", False), ("Expand all messages", True)):
            def run(on=on):
                pop.popdown()
                self.fold_all(on)
            box.add(win._btn(text, None, "", run))
        box.show_all()
        pop.add(box)
        b.set_popover(pop)
        return b

    def js(self, code):
        if hasattr(self.web, "evaluate_javascript"):
            self.web.evaluate_javascript(code, -1, None, None, None, None, None)
        else:
            self.web.run_javascript(code, None, None, None)

    def on_steps(self):
        self.win.ui["chat_steps"] = self.steps.get_active_id()
        self.win.save_ui()
        self.apply_steps()

    def apply_steps(self):
        m = self.steps.get_active_id()
        self.js("document.body.className=" + json.dumps("nosteps" if m == "hide" else "")
                + ";document.querySelectorAll('details.steps,details.tool').forEach(function(d){d.open="
                + ("true" if m == "open" else "false") + "})")

    def fold_all(self, on):
        self.js("document.querySelectorAll('details.msg').forEach(function(d){d.open="
                + ("true" if on else "false") + "})")

    def get_text(self):
        b = self.text.get_buffer()
        return b.get_text(b.get_start_iter(), b.get_end_iter(), False).strip("\n").rstrip()

    # ---- showing ---------------------------------------------------------------------

    def stop_mic(self):
        if getattr(self, "mic", None) is None or not hasattr(self.mic, "sb_cancel") or not self.s:
            return
        sid, drafts = self.s["id"], self.win.drafts

        def keep(text):                               # into that chat's draft, as if typed there
            old = drafts.get(("chat", sid), "")
            drafts[("chat", sid)] = (old + " " + text).strip() if old else text
        self.mic.sb_cancel(keep)

    def open(self, s):
        if self.s and self.s["id"] != s["id"]:
            self.stop_mic()                           # your words belong to the chat you spoke in
            self.win.drafts[("chat", self.s["id"])] = self.get_text()
        if not self.s or self.s["id"] != s["id"]:
            self.text.get_buffer().set_text(self.win.drafts.pop(("chat", s["id"]), ""))
        self.s, self.sig = s, None
        self.gen += 1
        gen = self.gen
        self.pos, self.known = None, set()
        self.doing = None
        self.title.set_markup(f"<b>{GLib.markup_escape_text(s['title'][:80])}</b>")
        self.title.set_tooltip_text(s["title"])
        self.note.set_text("")
        if self.files_btn.get_active():
            self.panel.load(s)
        self.show_state()
        ctx = self.win.get_style_context()
        okb, bg = ctx.lookup_color("theme_base_color")
        okf, fg = ctx.lookup_color("theme_text_color")
        cols = (_hex(bg) if okb else "#2b2b2f", _hex(fg) if okf else "#e8e8ea", "#a371f7")
        t = getattr(self.win, "theme", None)
        if t:
            cols = (t["bg"], t["fg"], t["accent"])
        path, known = s["path"], self.known

        def work():
            try:
                st = os.stat(path)
                size, seen = st.st_size, (st.st_size, st.st_mtime_ns)
                ent, pos = core.transcript_part(path, max(0, size - FIRST), known)
                page = build_html(s, ent[-KEEP:], *cols, earlier=size > FIRST or len(ent) > KEEP)
            except Exception as e:
                seen = None
                page, pos = "<body>Couldn't read this session: " + \
                    GLib.markup_escape_text(str(e)) + "</body>", None
            GLib.idle_add(lambda: (self.loaded(gen, page, pos, seen), False)[1])
        threading.Thread(target=work, daemon=True).start()

    def loaded(self, gen, page, pos, seen=None):
        if gen == self.gen:
            self.pos, self.seen = pos, seen
            self.web.load_html(page, "about:blank")

    def poll(self):
        try:
            if self.s and self.get_mapped():
                if self.files_btn.get_active() and getattr(self, "beat", 0) % 5 == 0:
                    self.panel.load(self.s)
                self.beat = getattr(self, "beat", 0) + 1
                if self.beat % 10 == 0 and agents.agent_of(self.s) != "claude":
                    threading.Thread(target=agents.sync, daemon=True).start()
                self.show_state()
                self.more()
        except Exception as e:                        # keep polling whatever happens
            self.note.set_text(f"Couldn't update: {e}")
        return True

    def more(self):
        """Add what has been written since. A read that fails is said, and after a few the
        conversation is read again from the start, so the chat never just stops."""
        if self.busy and time.time() - getattr(self, "busy_since", 0) > 20:
            self.busy = False                         # a read that never came back
        if self.pos is None or self.busy:
            return
        s = next((x for x in self.win.sessions if x["id"] == self.s["id"]), self.s)
        st = os.stat(s["path"])
        size, other = st.st_size, agents.agent_of(s) != "claude"
        if size < self.pos or (other and (size, st.st_mtime_ns) != self.seen):
            self.open(s)                              # rewritten: show it afresh
            return
        if size == self.pos:
            return
        self.busy, gen, pos, known = True, self.gen, self.pos, self.known
        self.busy_since = time.time()
        self.read_no = no = getattr(self, "read_no", 0) + 1

        def work():
            err = ""
            try:
                ent, new = core.transcript_part(s["path"], pos, known)
                late = [(e["id"], e["text"]) for e in ent if e["role"] == "result" and e["text"]]
                parts = render(ent, agents.NAMES[agents.agent_of(s)])
            except Exception as e:
                parts, late, new, err = [], [], pos, str(e) or e.__class__.__name__
            GLib.idle_add(lambda: (no == self.read_no and self.add(gen, parts, new, late, err), False)[1])
        threading.Thread(target=work, daemon=True).start()

    def add(self, gen, parts, pos, late=(), err=""):
        self.busy = False
        if gen != self.gen:
            return
        if err:
            self.fails = getattr(self, "fails", 0) + 1
            self.note.set_text(f"Couldn't read the newest messages ({err[:120]})"
                               + ("; reading the whole conversation again…" if self.fails >= 3 else "; trying again"))
            if self.fails >= 3:
                self.fails = 0
                s = next((x for x in self.win.sessions if x["id"] == self.s["id"]), self.s)
                self.open(s)
            return
        if getattr(self, "fails", 0):
            self.fails = 0
            self.sig = None                           # put the usual note back
        self.pos = pos
        for tid, text in late:                        # a slow step has finished
            self.js("(function(){var t=" + json.dumps(text).replace("<", "\\u003c") + ",i="
                    + json.dumps(tid).replace("<", "\\u003c") + ";document.querySelectorAll("
                    "'details.tool').forEach(function(d){if(d.dataset.id===i&&!d.querySelector('.res-h'))"
                    "{var h=document.createElement('div');h.className='res-h';h.textContent='result';"
                    "var p=document.createElement('pre');p.textContent=t;d.append(h,p)}})})()")
        if parts:
            # keep your place if you have scrolled up to read; otherwise follow along
            html_ = json.dumps("".join(parts)).replace("<", "\\u003c")
            opened = "true" if self.steps.get_active_id() == "open" else "false"
            self.js(
                "(function(){var d=document,b=d.documentElement,low=window.innerHeight+window.scrollY"
                ">=b.scrollHeight-120,l=d.getElementById('log');if(!l)return;"
                f"var t=d.createElement('template');t.innerHTML={html_};var c=t.content;"
                f"c.querySelectorAll('details.steps,details.tool').forEach(function(x){{x.open={opened}}});"
                # steps that carry straight on join the fold already there
                "var f=c.firstElementChild,z=l.lastElementChild;"
                "if(f&&z&&f.matches('details.steps')&&z.matches('details.steps')){"
                "Array.from(f.children).forEach(function(x){if(x.matches('details.tool'))z.appendChild(x)});"
                "var n=z.querySelectorAll('details.tool').length;"
                "z.querySelector('summary').innerHTML='\\ud83d\\udd27 <b>'+n+'</b> step'+(n==1?'':'s');"
                "f.remove()}l.appendChild(c);"
                f"while(l.children.length>{KEEP * 2})l.removeChild(l.firstChild);"
                "if(low)window.scrollTo(0,b.scrollHeight)})()")

    def show_doing(self, lv):
        """Above the reply box: the step it is on, for how long, and where."""
        if agents.agent_of(self.s) == "claude":
            text = activity.line(self.s, lv)
        else:
            c = activity.current(self.s) if lv else {"cwd": ""}
            text = "in " + core.short_dir(c["cwd"]) if c["cwd"] else ""
        if text != self.doing:
            self.doing = text
            self.now.set_text(("◐ " if lv and lv.get("status") in core.WORKING else "") + text[:300])
            self.now.set_tooltip_text(text or None)
            self.now.set_visible(bool(text))

    def make_room(self):
        """While Files shows, the details panel steps aside."""
        show = self.win.show_side.get_active()
        here = self.win.pages.get_visible_child_name() == "chat"
        self.win.side.set_visible(show and not (here and self.files_btn.get_active()))

    def on_files(self):
        on = self.files_btn.get_active()
        if on and self.panel is None:
            from .filepanel import FilePanel
            self.panel = FilePanel(self.win)
            self.split.pack2(self.panel, False, False)
            self.panel.show_all()
        if self.panel is not None:
            self.panel.set_visible(on)
        self.make_room()
        if on and self.s:
            self.panel.load(self.s)

    def show_perm(self, lv):
        """While the session asks a permission question: show it here, with Allow once / Deny."""
        asking = bool(lv) and lv.get("status") == "waiting" and "permission" in (lv.get("waitingFor") or "")
        if not asking:
            if self.perm_sig is not None:
                for c in self.perm.get_children():
                    c.destroy()
                self.perm_sig = None
            return
        if self.perm_reading:
            return
        self.perm_reading = True
        sid, path = self.s["id"], self.s.get("path", "")

        def work():
            try:
                p = prompts.read(sid, lv, path, wait=2)
            except Exception:
                p = None
            GLib.idle_add(lambda: (self.put_perm(sid, lv, p), False)[1])
        threading.Thread(target=work, daemon=True).start()

    def put_perm(self, sid, lv, p):
        self.perm_reading = False
        key = (p["seen"], p["can_allow"]) if p else None
        if not self.s or self.s["id"] != sid or (p and key == self.perm_sig):
            return
        for c in self.perm.get_children():
            c.destroy()
        self.perm_sig = key
        if p:
            self.perm.pack_start(self.win.perm_widget(sid, lv, p, lambda ok, msg: self.note.set_text(msg),
                                                      path=self.s.get("path", "")), False, False, 0)
            self.perm.show_all()

    def show_state(self):
        lv = self.win.live.get(self.s["id"])
        self.show_perm(lv)
        claude = agents.agent_of(self.s) == "claude"
        word = "closed" if not lv else "open" if not claude else {
            "busy": "◐ working", "shell": "◐ working", "idle": "● ready",
            "waiting": "⏳ needs you"}.get(lv["status"], "open")
        self.state.set_text(word)
        self.show_doing(lv)
        self.look_next(lv, claude)
        can = bool(lv) and claude
        self.row.set_sensitive(can)
        self.app_btn.set_sensitive(bool(core.claude_link(lv)))
        sig = (word, can)
        if sig == getattr(self, "sig", None):
            return
        self.sig = sig
        self.note.set_text(
            "It is asking you something that can only be answered in its terminal: press Terminal."
            if lv and claude and lv["status"] == "waiting" else
            "It is closed. Open it from the list to reply." if not lv else
            f"You can read it here. Reply in its terminal ({agents.NAMES[agents.agent_of(self.s)]})."
            if not claude else "")

    def look_next(self, lv, claude):
        """Show the Next step button when the last message names one (read once per change)."""
        busy = bool(lv) and lv.get("status") in core.WORKING
        s = next((x for x in self.win.sessions if x["id"] == self.s["id"]), self.s)
        try:
            sig = (s["id"], busy, claude, os.path.getsize(s["path"]))
        except OSError:
            return
        if sig == self.next_sig:
            return
        if not self.next_sig or sig[0] != self.next_sig[0]:
            self.next_btn.hide()
        self.next_sig = sig
        if busy or not claude:
            self.next_btn.hide()
            return

        def work():
            try:
                found = bool(pickup.steps(s))
            except Exception:
                found = False
            GLib.idle_add(lambda: (self.next_sig == sig and self.next_btn.set_visible(found), False)[1])
        threading.Thread(target=work, daemon=True).start()

    # ---- replying ----------------------------------------------------------------------

    def on_key(self, _w, ev):
        if ev.keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter) and not ev.state & Gdk.ModifierType.SHIFT_MASK \
                and not getattr(self, "composing", ""):       # a Chinese or Japanese word half typed
            self.send()
            return True
        return False

    def send(self):
        text, sid = self.get_text(), self.s["id"]
        if not text.strip() or not self.send_btn.get_sensitive():
            return
        self.send_btn.set_sensitive(False)
        self.note.set_text("Sending…")

        def work():
            try:
                lv = core.live_sessions().get(sid)
                ok, msg = handover.type_into(lv, text) if lv else (False, "it is no longer open")
            except Exception as e:
                ok, msg = False, str(e)
            GLib.idle_add(lambda: (self.sent(sid, text, ok, msg), False)[1])
        threading.Thread(target=work, daemon=True).start()

    def sent(self, sid, text, ok, msg):
        self.send_btn.set_sensitive(True)
        if self.s["id"] != sid:
            # you have moved on to another chat: touch its draft only if it is still these words
            if ok and self.win.drafts.get(("chat", sid)) == text:
                self.win.drafts.pop(("chat", sid))
            elif not ok:
                if not self.win.drafts.get(("chat", sid)):
                    self.win.drafts[("chat", sid)] = text
                self.win.say(f"  ⚠ not sent: {msg}. Your words are kept.")
            return
        if ok and self.get_text() == text:
            self.text.get_buffer().set_text("")
        self.note.set_text("Sent." if ok else f"Not sent: {msg}. Your words are still here.")
