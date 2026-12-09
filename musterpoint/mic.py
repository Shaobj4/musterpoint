"""The microphone button: click to record, click again to turn speech into text."""

import threading

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, GLib            # noqa: E402

from . import voice                            # noqa: E402


def add_text(widget, text):
    """Put text at the cursor of an Entry or TextView."""
    if isinstance(widget, Gtk.Entry):
        i = widget.get_position()
        old = widget.get_text()
        gap = " " if old[:i] and not old[:i].endswith(" ") else ""
        widget.set_text(old[:i] + gap + text + old[i:])
        widget.set_position(i + len(gap) + len(text))
    else:
        b = widget.get_buffer()
        it = b.get_iter_at_mark(b.get_insert())
        back = it.copy()
        gap = " " if back.backward_char() and not back.get_char().isspace() else ""
        b.insert(it, gap + text)


def button(widget, say):
    """A 🎤 button that types into widget, or None if voice input isn't set up."""
    if not voice.available():
        return None
    b = Gtk.Button(label="🎤")
    b.set_tooltip_text("Speak: click to start, click again to stop (offline)")
    st = {"rec": None, "gone": False, "busy": False}

    def done(ok, text):
        st["busy"] = False
        if st["gone"]:
            return
        b.set_label("🎤")
        b.set_sensitive(True)
        keep, st["keep"] = st.get("keep"), None
        if ok and keep:
            keep(text)
            say("🎤 your words went to the chat you spoke in")
            return
        if ok:
            add_text(widget, text)
            widget.grab_focus()
        else:
            say(f"🎤 {text}")

    def watch(rec):
        """Say so if the recording ends by itself (the limit, or the microphone went)."""
        if st["gone"] or st["rec"] is not rec:
            return False
        if rec.proc.poll() is None:
            return True
        say(f"🎤 recording stopped by itself (the limit is {voice.LIMIT // 60} minutes)")
        click(b)
        return False

    def click(_b):
        if st["rec"] is None:
            try:
                st["rec"] = voice.Recording()
            except OSError as e:
                say(f"🎤 couldn't record: {e}")
                return
            b.set_label("⏹ Stop")
            GLib.timeout_add_seconds(1, watch, st["rec"])
            return
        rec, st["rec"] = st["rec"], None
        st["busy"] = True
        b.set_label("…")
        b.set_sensitive(False)
        threading.Thread(target=lambda: GLib.idle_add(done, *rec.stop()), daemon=True).start()

    def gone(_b):
        st["gone"] = True
        if st["rec"]:
            st["rec"].cancel()                  # closing the window stops the microphone
            st["rec"] = None
    b.sb_active = lambda: bool(st["rec"] or st["busy"])

    def stop_now(keep=None):
        """You moved to another chat. Stop listening; words still being written down go to
        keep(text), the chat you spoke in, not into the box in front of you now."""
        if st["rec"]:
            st["rec"].cancel()
            st["rec"] = None
            b.set_label("🎤")
        st["keep"] = keep if st["busy"] else None
    b.sb_cancel = stop_now
    b.connect("clicked", click)
    b.connect("destroy", gone)
    return b
