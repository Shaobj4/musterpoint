"""The window that sets the phone page's passcode and switches it on or off."""

import threading

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, GLib            # noqa: E402

from . import phone                            # noqa: E402
from .config import CFG                        # noqa: E402


class PhoneSetup(Gtk.Dialog):

    def __init__(self, parent):
        super().__init__(title="Phone page", transient_for=parent, modal=False,
                         use_header_bar=True)
        self.set_default_size(520, 380)
        self.gone = False
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin=16)
        self.get_content_area().pack_start(box, True, True, 0)

        def label(text):
            l = Gtk.Label(xalign=0)
            l.set_line_wrap(True)
            l.set_markup(text)
            box.pack_start(l, False, False, 0)
            return l
        label("See your sessions and open them from your phone's browser. Only devices on your own "
              "Tailscale network can reach it, and it asks for a passcode. Anyone with both can "
              "open your sessions.")
        label("<b>Passcode</b> (at least 8 characters). Changing it signs every phone out.")
        self.one = Gtk.Entry(visibility=False, placeholder_text="New passcode")
        self.two = Gtk.Entry(visibility=False, placeholder_text="The same again")
        for e in (self.one, self.two):
            e.set_input_purpose(Gtk.InputPurpose.PASSWORD)
            box.pack_start(e, False, False, 0)
        b = Gtk.Button(label="Save passcode")
        b.connect("clicked", self.on_save)
        box.pack_start(b, False, False, 0)
        row = Gtk.Box(spacing=10)
        row.pack_start(Gtk.Label(label="Phone page on"), False, False, 0)
        self.sw = Gtk.Switch(active=bool(phone.settings().get("on")))
        self.sw.connect("state-set", self.on_switch)
        row.pack_start(self.sw, False, False, 0)
        box.pack_start(row, False, False, 0)
        self.note = label("")
        self.note.set_selectable(True)
        self.add_button("Close", Gtk.ResponseType.CLOSE)
        self.connect("response", lambda *_: self.destroy())
        self.connect("destroy", lambda *_: setattr(self, "gone", True))
        self.show_all()
        self.refresh()

    def on_save(self, _b):
        if self.one.get_text() != self.two.get_text():
            self.note.set_text("The two passcodes are different.")
            return
        bad = phone.set_passcode(self.one.get_text())
        self.one.set_text("")
        self.two.set_text("")
        self.note.set_text(("Not saved: " + bad) if bad else "Passcode saved.")

    def on_switch(self, _sw, on):
        if on and not phone.settings().get("hash"):
            self.note.set_text("Save a passcode first.")
            GLib.idle_add(lambda: (_sw.set_active(False), False)[1])
            return True                               # the switch stays off
        phone.switch(on)
        phone.start_at_login(on)
        if on:
            phone.launch()
        self.refresh()
        return False

    def refresh(self):
        if not phone.settings().get("on"):
            self.note.set_text("The phone page is off.")
            return
        self.note.set_text("Finding this computer's private address…")

        def work():
            a = phone.private_address()
            GLib.idle_add(lambda: (self.show_address(a), False)[1])
        threading.Thread(target=work, daemon=True).start()

    def show_address(self, a):
        if not self.gone:
            self.note.set_text(f"On your phone, with Tailscale on, open:\nhttp://{a}:"
                               f"{int(CFG.get('phone_port') or 8788)}/" if a else
                               "On, but Tailscale isn't connected on this computer, so it can't "
                               "be reached yet.")
