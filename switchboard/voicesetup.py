"""Voice set-up: find the speech program and model, test the microphone, save."""

import glob
import json
import os
import shutil
import threading
import time

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, GLib            # noqa: E402

from . import voice                            # noqa: E402
from .config import CFG, CONFIG_FILE           # noqa: E402

PLACES = ("~", "~/src", "~/apps", "~/tools", "~/voice-typing", "/opt", "/usr/local")


def find_programs():
    """whisper.cpp's whisper-cli programs in the usual places."""
    out = [shutil.which("whisper-cli")] if shutil.which("whisper-cli") else []
    for p in PLACES:
        out += glob.glob(os.path.join(os.path.expanduser(p), "whisper.cpp", "build*", "bin",
                                      "whisper-cli"))
    return list(dict.fromkeys(p for p in out if os.access(p, os.X_OK)))


def find_models():
    """Speech models, smallest first (smaller is quicker; bigger mishears less)."""
    out = []
    for p in PLACES:
        b = os.path.expanduser(p)
        for d in ("models", os.path.join("whisper.cpp", "models")):
            out += glob.glob(os.path.join(b, d, "ggml-*.bin"))
    out = [p for p in dict.fromkeys(out) if os.path.getsize(p) > 20_000_000]
    return sorted(out, key=os.path.getsize)


def save(program, model, device):
    """Write the three settings and use them straight away. Other settings are kept."""
    from .core import atomic_write
    try:
        with open(CONFIG_FILE) as fh:
            cfg = json.load(fh)
        mode = os.stat(CONFIG_FILE).st_mode & 0o777
    except FileNotFoundError:
        cfg, mode = {}, 0o600
    new = {"whisper_bin": program, "whisper_model": model, "whisper_device": device}
    cfg.update(new)
    atomic_write(CONFIG_FILE, json.dumps(cfg, indent=2), mode)
    CFG.update(new)


class VoiceSetup(Gtk.Dialog):

    def __init__(self, parent):
        super().__init__(title="Voice set-up", transient_for=parent, modal=False,
                         use_header_bar=True)
        self.set_default_size(600, 440)
        self.rec, self.busy, self.gone = None, False, False
        self.say = getattr(parent, "say", lambda t: None)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin=16)
        self.get_content_area().pack_start(box, True, True, 0)

        def label(text, dim=False):
            l = Gtk.Label(xalign=0)
            l.set_line_wrap(True)
            l.set_markup(text)
            if dim:
                l.get_style_context().add_class("sb-dim")
            box.pack_start(l, False, False, 0)
            return l
        label("Speak instead of typing. Everything happens on this computer, and each recording "
              "is deleted as soon as it has been read.")
        self.program = self._pick(box, "1. Speech program", find_programs(),
                                  voice.paths()[0], "Choose whisper-cli")
        self.model = self._pick(box, "2. Speech model", find_models(), voice.paths()[1],
                                "Choose a ggml .bin model", True)
        label("Smaller models are quicker; bigger ones mishear less.", True)
        self.gpu = Gtk.CheckButton(label="Use the graphics card (quicker, but shares its memory)")
        self.gpu.set_active(str(CFG.get("whisper_device", "cpu")).lower() == "gpu")
        self.gpu.connect("toggled", lambda *_: self.changed())
        box.pack_start(self.gpu, False, False, 0)
        row = Gtk.Box(spacing=8)
        self.test = Gtk.Button(label="🎤 Test the microphone")
        self.test.connect("clicked", self.on_test)
        row.pack_start(self.test, False, False, 0)
        box.pack_start(row, False, False, 0)
        self.result = label("")
        self.result.set_selectable(True)
        self.add_button("Close", Gtk.ResponseType.CLOSE)
        self.connect("response", lambda *_: self.destroy())
        self.connect("destroy", self.on_destroy)
        self.show_all()
        self.changed(first=True)

    def _pick(self, box, title, found, current, choose, sizes=False):
        l = Gtk.Label(xalign=0)
        l.set_markup(f"<b>{title}</b>")
        box.pack_start(l, False, False, 0)
        row = Gtk.Box(spacing=6)
        c = Gtk.ComboBoxText(hexpand=True)

        def add(p):
            n = f"{os.path.basename(p)}  ({os.path.getsize(p) / 1e6:,.0f} MB)" if sizes else p
            c.append(p, n)
        names = list(dict.fromkeys(([current] if current and os.path.isfile(current) else []) + found))
        for p in names:
            add(p)
        c.set_active_id(current if current in names else names[0] if names else None)
        c.connect("changed", lambda *_: self.changed())
        row.pack_start(c, True, True, 0)
        b = Gtk.Button(label="Choose…")

        def browse(_b):
            d = Gtk.FileChooserDialog(title=choose, transient_for=self,
                                      action=Gtk.FileChooserAction.OPEN)
            d.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Choose", Gtk.ResponseType.OK)
            p = d.get_filename() if d.run() == Gtk.ResponseType.OK else None
            d.destroy()
            if p:
                add(p)
                c.set_active_id(p)
        b.connect("clicked", browse)
        row.pack_start(b, False, False, 0)
        box.pack_start(row, False, False, 0)
        return c

    def problem(self):
        if not voice._recorder("x"):
            return "No recorder found. Install one: sudo apt install pipewire-bin (or alsa-utils)"
        if not self.program.get_active_id():
            return "No speech program found. Build whisper.cpp, then press Choose…"
        if not os.access(self.program.get_active_id(), os.X_OK):
            return "That speech program can't be run. Pick another."
        if not self.model.get_active_id():
            return "No speech model found. Download one with whisper.cpp's models script, then press Choose…"
        return ""

    def changed(self, first=False):
        if not hasattr(self, "result"):
            return
        bad = self.problem()
        self.test.set_sensitive(not bad and not self.busy)
        if bad:
            self.result.set_text(bad)
            return
        new = (self.program.get_active_id(), self.model.get_active_id(),
               "gpu" if self.gpu.get_active() else "cpu")
        if first and not voice.available():
            self.result.set_text("Found what's needed. Press Test to try it; that also saves it.")
        elif not first:
            self._save(new)

    def _save(self, new):
        try:
            save(*new)
            self.result.set_text("Saved. New message boxes now have a 🎤 button.")
            return True
        except (OSError, ValueError) as e:
            self.result.set_text(f"Not saved: {e}")
            return False

    def on_test(self, _b):
        if self.rec is None:
            if not self._save((self.program.get_active_id(), self.model.get_active_id(),
                               "gpu" if self.gpu.get_active() else "cpu")):
                return
            try:
                self.rec = voice.Recording()
            except OSError as e:
                self.result.set_text(f"Couldn't record: {e}")
                return
            self.test.set_label("⏹ Stop")
            self.result.set_text("Recording. Say a sentence, then press Stop.")
            return
        rec, self.rec, self.busy = self.rec, None, True
        self.test.set_label("…")
        self.test.set_sensitive(False)
        self.result.set_text("Working out what you said…")

        def work():
            t = time.time()
            ok, text = rec.stop()
            GLib.idle_add(lambda: (self.done(ok, text, time.time() - t, rec.loudness), False)[1])
        threading.Thread(target=work, daemon=True).start()

    def done(self, ok, text, secs, loud):
        if self.gone:
            return
        self.busy = False
        self.test.set_label("🎤 Test the microphone")
        self.test.set_sensitive(True)
        hint = ("" if loud is None else "\nThe recording is almost silent: check the microphone "
                "is chosen and not muted in your sound settings." if loud < 0.005 else "")
        self.result.set_text((f"✅ Heard: {text}\n(took {secs:.0f} seconds)" if ok
                              else f"❌ {text}") + hint)

    def on_destroy(self, *_):
        self.gone = True
        if self.rec:
            self.rec.cancel()
            self.rec = None
